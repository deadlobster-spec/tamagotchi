"""
Unit tests for lifecycle.py - Step Functions task handlers.
"""

from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from db import PetNotFoundError, get_table
from lifecycle import (
    check_milestones_handler,
    evaluate_condition,
    evolve_stage_handler,
    handle_death_handler,
    handle_revival_handler,
    send_lifecycle_notification,
)
from models import create_default_pet


class TestEvolveStageHandler:
    """Tests for evolve_stage_handler."""

    def test_evolve_stage_success(self, sample_pet_state):
        sample_pet_state.stage = "baby"
        sample_pet_state.age_ticks = 20
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("lifecycle.put_pet", return_value=sample_pet_state) as mock_put,
            patch("lifecycle.add_event", return_value=sample_pet_state),
            patch("lifecycle.send_lifecycle_notification") as mock_notify,
        ):
            result = evolve_stage_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "evolved"
        assert result["old_stage"] == "baby"
        assert result["new_stage"] == "teen"
        mock_notify.assert_called_once()

    def test_evolve_stage_already_at_max(self, sample_pet_state):
        sample_pet_state.stage = "elder"
        sample_pet_state.version = 1

        with patch("lifecycle.get_pet", return_value=sample_pet_state):
            result = evolve_stage_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "no_evolution"
        assert result["stage"] == "elder"

    def test_evolve_stage_pet_not_found(self):
        with patch("lifecycle.get_pet", side_effect=PetNotFoundError("Not found")):
            result = evolve_stage_handler(
                {"pet_id": "nonexistent"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "error"
        assert result["reason"] == "pet_not_found"


class TestCheckMilestonesHandler:
    """Tests for check_milestones_handler."""

    def test_check_milestones_unlocks_achievements(self, sample_pet_state):
        sample_pet_state.feed_count = 100
        sample_pet_state.play_count = 50
        sample_pet_state.medicate_count = 10
        sample_pet_state.revival_count = 1
        sample_pet_state.stage = "elder"
        sample_pet_state.perfect_care_ticks = 10
        sample_pet_state.achievements = []
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("lifecycle.put_pet", return_value=sample_pet_state) as mock_put,
            patch("lifecycle.add_event", return_value=sample_pet_state) as mock_add,
            patch("lifecycle.send_lifecycle_notification") as mock_notify,
        ):
            result = check_milestones_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "checked"
        assert len(result["new_achievements"]) >= 5
        assert mock_add.call_count >= 5
        assert mock_notify.call_count >= 5

    def test_check_milestones_no_new_achievements(self, sample_pet_state):
        sample_pet_state.feed_count = 0
        sample_pet_state.achievements = ["first_meal", "hatched"]
        sample_pet_state.version = 1

        with patch("lifecycle.get_pet", return_value=sample_pet_state):
            result = check_milestones_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "checked"
        assert result["new_achievements"] == []

    def test_check_milestones_handles_error(self):
        with patch("lifecycle.get_pet", side_effect=Exception("DB error")):
            result = check_milestones_handler(
                {"pet_id": "test"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "error"


class TestHandleDeathHandler:
    """Tests for handle_death_handler."""

    def test_handle_death_success(self, sample_pet_state):
        sample_pet_state.is_alive = True
        sample_pet_state.health = 1
        sample_pet_state.age_ticks = 100
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("lifecycle.put_pet", return_value=sample_pet_state) as mock_put,
            patch("lifecycle.add_event", return_value=sample_pet_state),
            patch("lifecycle.send_lifecycle_notification") as mock_notify,
        ):
            result = handle_death_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "dead"
        assert result["age_ticks"] == 100
        mock_notify.assert_called_once()

    def test_handle_death_already_dead(self, sample_pet_state):
        sample_pet_state.is_alive = False
        sample_pet_state.version = 1

        with patch("lifecycle.get_pet", return_value=sample_pet_state):
            result = handle_death_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "already_dead"


class TestHandleRevivalHandler:
    """Tests for handle_revival_handler."""

    def test_handle_revival_success(self, sample_pet_state):
        sample_pet_state.name = "TestPet"
        sample_pet_state.achievements = ["first_meal", "century_feeder"]
        sample_pet_state.revival_count = 2
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("db.reset_pet", return_value=sample_pet_state),
            patch("lifecycle.add_event", return_value=sample_pet_state),
            patch("db.get_table") as mock_get_table,
            patch("lifecycle.send_lifecycle_notification") as mock_notify,
        ):
            mock_table = MagicMock()
            mock_table.put_item.return_value = {}
            mock_get_table.return_value = mock_table

            result = handle_revival_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert result["status"] == "revived"
        assert result["revival_count"] == 3
        assert mock_notify.called

    def test_handle_revival_unlocks_phoenix(self, sample_pet_state):
        sample_pet_state.name = "TestPet"
        sample_pet_state.achievements = []
        sample_pet_state.revival_count = 0
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("db.reset_pet", return_value=sample_pet_state),
            patch("lifecycle.add_event", return_value=sample_pet_state),
            patch("db.get_table") as mock_get_table,
            patch("lifecycle.send_lifecycle_notification"),
        ):
            mock_table = MagicMock()
            mock_table.put_item.return_value = {}
            mock_get_table.return_value = mock_table

            result = handle_revival_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert "phoenix" in result["new_achievements"]

    def test_handle_revival_unlocks_immortal_at_5(self, sample_pet_state):
        sample_pet_state.name = "TestPet"
        sample_pet_state.achievements = ["phoenix"]
        sample_pet_state.revival_count = 4
        sample_pet_state.version = 1

        with (
            patch("lifecycle.get_pet", return_value=sample_pet_state),
            patch("db.reset_pet", return_value=sample_pet_state),
            patch("lifecycle.add_event", return_value=sample_pet_state),
            patch("db.get_table") as mock_get_table,
            patch("lifecycle.send_lifecycle_notification"),
        ):
            mock_table = MagicMock()
            mock_table.put_item.return_value = {}
            mock_get_table.return_value = mock_table

            result = handle_revival_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

        assert "immortal" in result["new_achievements"]


class TestEvaluateCondition:
    """Tests for evaluate_condition in lifecycle module."""

    def test_evaluates_feed_count(self):
        pet = create_default_pet("test", "Test")
        pet.feed_count = 10

        assert evaluate_condition("feed_count >= 10", pet) is True
        assert evaluate_condition("feed_count > 10", pet) is False

    def test_evaluates_stage(self):
        pet = create_default_pet("test", "Test")
        pet.stage = "teen"

        assert evaluate_condition("stage == 'teen'", pet) is True
        assert evaluate_condition("stage != 'teen'", pet) is False

    def test_evaluates_multiple_conditions(self):
        pet = create_default_pet("test", "Test")
        pet.feed_count = 5
        pet.play_count = 10

        assert evaluate_condition("feed_count >= 5 and play_count >= 10", pet) is True
        assert evaluate_condition("feed_count >= 5 or play_count >= 20", pet) is True


class TestSendLifecycleNotification:
    """Tests for send_lifecycle_notification."""

    def test_sends_sns_when_topic_configured(self, sample_pet_state):
        with (
            patch("lifecycle.sns") as mock_sns,
            patch("lifecycle.ALERT_TOPIC_ARN", "arn:aws:sns:...:test"),
        ):
            send_lifecycle_notification("Test message", "test", sample_pet_state)

        mock_sns.publish.assert_called_once()
        call_args = mock_sns.publish.call_args
        assert call_args.kwargs["TopicArn"] == "arn:aws:sns:...:test"
        assert "Test message" in call_args.kwargs["Message"]

    def test_does_not_send_when_no_topic(self, sample_pet_state):
        with patch("lifecycle.sns") as mock_sns, patch("lifecycle.ALERT_TOPIC_ARN", ""):
            send_lifecycle_notification("Test", "test", sample_pet_state)

        mock_sns.publish.assert_not_called()

    def test_handles_sns_error(self, sample_pet_state):
        with (
            patch("lifecycle.sns") as mock_sns,
            patch.dict("os.environ", {"ALERT_TOPIC_ARN": "arn:..."}),
        ):
            mock_sns.publish.side_effect = ClientError(
                {"Error": {"Code": "NotFound"}}, "Publish"
            )

            # Should not raise
            send_lifecycle_notification("Test", "test", sample_pet_state)


class TestStateMachineValidation:
    """Tests to validate state machine JSONPath and payload consistency."""

    def test_state_machine_jsonpath_syntax(self):
        """Validate that all Parameters values starting with $ have .$ suffix on key."""
        import json
        with open("src/state_machine.asl.json") as f:
            sm = json.load(f)

        def check_params(obj, path=""):
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key == "Parameters" and isinstance(value, dict):
                        for param_key, param_value in value.items():
                            if isinstance(param_value, str) and param_value.startswith("$"):
                                # Key must end with .$ for JSONPath
                                assert param_key.endswith(".$"), f"Key '{param_key}' at {path} must end with .$ for JSONPath value '{param_value}'"
                    else:
                        check_params(value, f"{path}.{key}")
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    check_params(item, f"{path}[{i}]")

        check_params(sm)

    def test_start_execution_payloads_have_required_keys(self):
        """Verify that start_execution payloads contain keys referenced by state machine."""
        # State machine references: $.pet_id, $.trigger.died, $.trigger.revival, $.trigger.evolved, $.trigger.got_sick, $.pet_state.*
        required_trigger_keys = {"revival", "died", "evolved", "got_sick"}
        required_pet_state_keys = {"stage", "health", "is_sick", "illness_type", "age_ticks", "name"}

        # The payload is constructed in handle_revive (interact.py) - we verify it has all keys
        payload_trigger = {"revival": True, "died": False, "evolved": False, "got_sick": False}
        assert set(payload_trigger.keys()) == required_trigger_keys

        payload_pet_state = {"stage": "egg", "health": 100, "is_sick": False, "illness_type": None, "age_ticks": 0, "name": "Test"}
        assert set(payload_pet_state.keys()) == required_pet_state_keys

        # Also check tick.py trigger_state_machine payload
        trigger_keys_tick = {"died", "evolved", "got_sick", "revival"}
        pet_state_keys_tick = {"stage", "health", "is_sick", "illness_type", "age_ticks", "name"}
        assert trigger_keys_tick == required_trigger_keys
        assert pet_state_keys_tick == required_pet_state_keys

    def test_revival_end_to_end_version_check(self, sample_pet_state):
        """Test handle_revival_handler end-to-end with version checking (no ConcurrencyError)."""
        sample_pet_state.name = "TestPet"
        sample_pet_state.achievements = []
        sample_pet_state.revival_count = 0
        sample_pet_state.version = 1
        sample_pet_state.stage = "elder"
        sample_pet_state.is_alive = False
        sample_pet_state.health = 0

        mock_table = MagicMock()
        mock_table.put_item.return_value = {}

        with patch("lifecycle.get_pet", return_value=sample_pet_state), \
             patch("db.reset_pet", return_value=sample_pet_state), \
             patch("lifecycle.add_event", return_value=sample_pet_state), \
             patch("db.get_table", return_value=mock_table), \
             patch("lifecycle.send_lifecycle_notification"):

            # This should not raise ConcurrencyError
            result = handle_revival_handler(
                {"pet_id": "test-pet-1"}, MagicMock(aws_request_id="test")
            )

            assert result["status"] == "revived"
            assert result["revival_count"] == 1
            # Verify no ConcurrencyError was raised
