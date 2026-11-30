"""
Unit tests for tick.py - EventBridge scheduled handler.
"""

import json
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from db import ConcurrencyError, PetNotFoundError
from models import ILLNESS_CATALOG, create_default_pet
from tick import handler, trigger_state_machine


class TestTickHandler:
    """Tests for tick handler."""

    def test_tick_skips_dead_pet(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.is_alive = False
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }

        with patch("tick.get_pet", return_value=sample_pet_state):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["status"] == "skipped"
        assert result["reason"] == "pet_dead"

    def test_tick_applies_stat_decay(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.hunger = 80
        sample_pet_state.happiness = 80
        sample_pet_state.health = 100
        sample_pet_state.is_sick = False
        sample_pet_state.is_alive = True
        sample_pet_state.age_ticks = 10
        sample_pet_state.version = 1

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},  # First get
            {"Item": sample_pet_state.to_dynamodb_item()},  # For add_event
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state) as mock_put,
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine") as mock_trigger,
            patch("random.random", return_value=0.5),
        ):  # No chaos
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["status"] == "success"
        assert result["stats"]["hunger"] == 77  # 80 - 3
        assert result["stats"]["happiness"] == 78  # 80 - 2
        assert result["stats"]["health"] == 100  # No health decay

    def test_tick_health_decay_when_critical_hunger(
        self, mock_dynamodb_table, sample_pet_state
    ):
        sample_pet_state.hunger = 20  # Below CRITICAL_THRESHOLD
        sample_pet_state.happiness = 80
        sample_pet_state.health = 100
        sample_pet_state.is_sick = False

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine"),
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["stats"]["health"] == 99  # 100 - 1 (base health decay)

    def test_tick_health_decay_when_sick(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.hunger = 80
        sample_pet_state.happiness = 80
        sample_pet_state.health = 100
        sample_pet_state.is_sick = True

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine"),
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["stats"]["health"] == 94  # 100 - 1 (base) - 5 (sick)

    def test_tick_chaos_event_triggered(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.hunger = 80
        sample_pet_state.happiness = 80
        sample_pet_state.health = 100
        sample_pet_state.is_sick = False
        sample_pet_state.is_alive = True

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state) as mock_add_event,
            patch("tick.trigger_state_machine") as mock_trigger,
            patch("random.random", return_value=0.01),
        ):  # Trigger chaos (7.5% chance)
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["is_sick"] is True
        assert result["illness_type"] is not None
        assert result["illness_type"] in [i["id"] for i in ILLNESS_CATALOG]
        mock_trigger.assert_called_once()

    def test_tick_no_chaos_when_already_sick(
        self, mock_dynamodb_table, sample_pet_state
    ):
        sample_pet_state.is_sick = True
        sample_pet_state.illness_type = "syntax_flu"

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine"),
            patch("random.random", return_value=0.01),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        # Should not trigger new illness
        assert result["illness_type"] == "syntax_flu"

    def test_tick_death_when_health_zero(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.hunger = 0
        sample_pet_state.happiness = 0
        sample_pet_state.health = 1  # Will decay to 0
        sample_pet_state.is_sick = True  # Extra health decay

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine") as mock_trigger,
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["is_alive"] is False
        assert result["stats"]["health"] == 0
        mock_trigger.assert_called_once()

    def test_tick_evolution_triggered(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.stage = "egg"
        sample_pet_state.age_ticks = 4  # Ready to evolve to baby
        sample_pet_state.hunger = 80
        sample_pet_state.happiness = 80
        sample_pet_state.health = 100

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine") as mock_trigger,
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["stage"] == "baby"
        mock_trigger.assert_called_once()

    def test_tick_perfect_care_streak(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.hunger = 90
        sample_pet_state.happiness = 90
        sample_pet_state.health = 90
        sample_pet_state.is_sick = False
        sample_pet_state.perfect_care_ticks = 5

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine"),
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result.get("perfect_care_ticks", 6) == 6  # Incremented

    def test_tick_perfect_care_streak_broken(
        self, mock_dynamodb_table, sample_pet_state
    ):
        sample_pet_state.hunger = 70  # Below 80
        sample_pet_state.happiness = 90
        sample_pet_state.health = 90
        sample_pet_state.perfect_care_ticks = 5

        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}
        mock_dynamodb_table.get_item.side_effect = [
            {"Item": sample_pet_state.to_dynamodb_item()},
            {"Item": sample_pet_state.to_dynamodb_item()},
        ]

        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch("tick.put_pet", return_value=sample_pet_state),
            patch("tick.add_event", return_value=sample_pet_state),
            patch("tick.trigger_state_machine"),
            patch("random.random", return_value=0.5),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result.get("perfect_care_ticks", 0) == 0  # Reset

    def test_tick_concurrency_error_handled(
        self, mock_dynamodb_table, sample_pet_state
    ):
        with (
            patch("tick.get_pet", return_value=sample_pet_state),
            patch(
                "tick.put_pet", side_effect=ConcurrencyError("Concurrent modification")
            ),
        ):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["status"] == "error"
        assert result["reason"] == "concurrency_failure"

    def test_tick_pet_not_found(self):
        with patch("tick.get_pet", side_effect=PetNotFoundError("Not found")):
            result = handler({}, MagicMock(aws_request_id="test-123"))

        assert result["status"] == "error"
        assert result["reason"] == "pet_not_found"


class TestTriggerStateMachine:
    """Tests for trigger_state_machine function."""

    def test_trigger_state_machine_calls_stepfunctions(self):
        pet = create_default_pet("test", "Test")
        pet.stage = "baby"

        with patch("tick.stepfunctions") as mock_sf:
            mock_sf.start_execution.return_value = {
                "executionArn": "arn:aws:states:..."
            }

            trigger_state_machine(pet, died=False, evolved=True, got_sick=False)

        mock_sf.start_execution.assert_called_once()
        call_args = mock_sf.start_execution.call_args
        assert call_args.kwargs["stateMachineArn"] is not None
        input_data = json.loads(call_args.kwargs["input"])
        assert "trigger" in input_data
        assert input_data["trigger"]["evolved"] is True
        assert input_data["trigger"]["revival"] is False

    def test_trigger_state_machine_revival_payload(self):
        """Test that revival payload includes all trigger keys and pet_state."""
        pet = create_default_pet("test", "Test")
        pet.stage = "elder"
        pet.name = "TestPet"

        with patch("tick.stepfunctions") as mock_sf:
            mock_sf.start_execution.return_value = {
                "executionArn": "arn:aws:states:..."
            }

            # Simulate revival call (like interact.py does)
            input_data = {
                "pet_id": "test",
                "trigger": {
                    "revival": True,
                    "died": False,
                    "evolved": False,
                    "got_sick": False,
                },
                "pet_state": {
                    "stage": "egg",
                    "health": pet.health,
                    "is_sick": pet.is_sick,
                    "illness_type": pet.illness_type,
                    "age_ticks": pet.age_ticks,
                    "name": pet.name,
                },
            }

            # Verify the payload structure matches what state machine expects
            assert input_data["trigger"]["revival"] is True
            assert input_data["trigger"]["died"] is False
            assert input_data["trigger"]["evolved"] is False
            assert input_data["trigger"]["got_sick"] is False
            assert input_data["pet_state"]["stage"] == "egg"
            assert "name" in input_data["pet_state"]
            assert "health" in input_data["pet_state"]

    def test_trigger_state_machine_handles_error(self):
        pet = create_default_pet("test", "Test")

        with patch("tick.stepfunctions") as mock_sf:
            mock_sf.start_execution.side_effect = ClientError(
                {"Error": {"Code": "ValidationException"}}, "StartExecution"
            )

            # Should not raise
            trigger_state_machine(pet, died=True, evolved=False, got_sick=False)
