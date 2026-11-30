"""
Unit tests for interact.py - API Gateway handler.
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from db import ConcurrencyError
from exceptions import PetDeadError, PetNotSickError, ValidationError
from interact import (
    check_achievements,
    evaluate_condition,
    handle_feed,
    handle_get_state,
    handle_medicate,
    handle_play,
    handle_revive,
    handler,
)
from models import create_default_pet


class TestHandleGetState:
    """Tests for GET /state handler."""

    def test_get_state_returns_pet(self, sample_pet_state):
        with patch("interact.get_pet", return_value=sample_pet_state):
            result = handle_get_state("req-123")

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["pet_id"] == "test-pet-1"
        assert body["name"] == "TestPet"


class TestHandleFeed:
    """Tests for POST /feed handler."""

    def test_feed_success(self, sample_pet_state):
        sample_pet_state.hunger = 50
        sample_pet_state.happiness = 50
        sample_pet_state.feed_count = 0
        sample_pet_state.version = 1

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state) as mock_put,
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_feed("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True
        assert body["action"] == "feed"
        assert body["pet"]["hunger"] == 75  # 50 + 25
        assert body["pet"]["happiness"] == 52  # 50 + 2
        assert body["pet"]["feed_count"] == 1

    def test_feed_dead_pet_raises_error(self, sample_pet_state):
        sample_pet_state.is_alive = False

        with patch("interact.get_pet", return_value=sample_pet_state):
            with pytest.raises(PetDeadError):
                handle_feed("req-123", {})

    def test_feed_clamped_at_max(self, sample_pet_state):
        sample_pet_state.hunger = 95
        sample_pet_state.happiness = 98

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_feed("req-123", {})

        body = json.loads(result["body"])
        assert body["pet"]["hunger"] == 100  # Clamped at MAX (95 + 25 = 120 -> 100)
        assert body["pet"]["happiness"] == 100  # Clamped at MAX (98 + 2 = 100)

    def test_feed_unlocks_first_meal_achievement(self, sample_pet_state):
        sample_pet_state.hunger = 50
        sample_pet_state.feed_count = 0
        sample_pet_state.achievements = []

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_feed("req-123", {})

        body = json.loads(result["body"])
        assert "first_meal" in body["new_achievements"]

    def test_feed_unlocks_century_feeder_at_100(self, sample_pet_state):
        sample_pet_state.hunger = 50
        sample_pet_state.feed_count = 99
        sample_pet_state.achievements = ["first_meal"]

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_feed("req-123", {})

        body = json.loads(result["body"])
        assert "century_feeder" in body["new_achievements"]


class TestHandlePlay:
    """Tests for POST /play handler."""

    def test_play_success(self, sample_pet_state):
        sample_pet_state.happiness = 50
        sample_pet_state.hunger = 50
        sample_pet_state.play_count = 0

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_play("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["pet"]["happiness"] == 70  # 50 + 20
        assert body["pet"]["hunger"] == 45  # 50 - 5
        assert body["pet"]["play_count"] == 1

    def test_play_dead_pet_raises_error(self, sample_pet_state):
        sample_pet_state.is_alive = False

        with patch("interact.get_pet", return_value=sample_pet_state):
            with pytest.raises(PetDeadError):
                handle_play("req-123", {})

    def test_play_unlocks_best_friend_at_50(self, sample_pet_state):
        sample_pet_state.happiness = 50
        sample_pet_state.play_count = 49
        sample_pet_state.achievements = []

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_play("req-123", {})

        body = json.loads(result["body"])
        assert "best_friend" in body["new_achievements"]


class TestHandleMedicate:
    """Tests for POST /medicate handler."""

    def test_medicate_success(self, sample_pet_state):
        sample_pet_state.is_sick = True
        sample_pet_state.illness_type = "syntax_flu"
        sample_pet_state.health = 50
        sample_pet_state.happiness = 50
        sample_pet_state.medicate_count = 0

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_medicate("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["pet"]["health"] == 80  # 50 + 30
        assert body["pet"]["happiness"] == 45  # 50 - 5
        assert body["pet"]["is_sick"] is False
        assert body["pet"]["illness_type"] is None
        assert body["pet"]["medicate_count"] == 1

    def test_medicate_dead_pet_raises_error(self, sample_pet_state):
        sample_pet_state.is_alive = False

        with patch("interact.get_pet", return_value=sample_pet_state):
            with pytest.raises(PetDeadError):
                handle_medicate("req-123", {})

    def test_medicate_healthy_pet_raises_error(self, sample_pet_state):
        sample_pet_state.is_sick = False

        with patch("interact.get_pet", return_value=sample_pet_state):
            with pytest.raises(PetNotSickError):
                handle_medicate("req-123", {})

    def test_medicate_unlocks_cloud_medic_at_10(self, sample_pet_state):
        sample_pet_state.is_sick = True
        sample_pet_state.health = 50
        sample_pet_state.medicate_count = 9
        sample_pet_state.achievements = []

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", return_value=sample_pet_state),
            patch("interact.add_event", return_value=sample_pet_state),
        ):
            result = handle_medicate("req-123", {})

        body = json.loads(result["body"])
        assert "cloud_medic" in body["new_achievements"]


class TestHandleRevive:
    """Tests for POST /revive handler."""

    def test_revive_dead_pet_triggers_state_machine(self, sample_pet_state):
        sample_pet_state.is_alive = False

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.stepfunctions") as mock_sf,
        ):
            mock_sf.start_execution.return_value = {"executionArn": "arn:..."}

            result = handle_revive("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True
        assert "revival ritual started" in body["message"].lower()
        mock_sf.start_execution.assert_called_once()

    def test_revive_alive_pet_raises_error(self, sample_pet_state):
        sample_pet_state.is_alive = True

        with patch("interact.get_pet", return_value=sample_pet_state):
            with pytest.raises(ValidationError):
                handle_revive("req-123", {})


class TestCheckAchievements:
    """Tests for check_achievements function."""

    def test_check_achievements_returns_new_only(self, sample_pet_state):
        sample_pet_state.feed_count = 1
        sample_pet_state.achievements = ["first_meal"]  # Already have this

        new = check_achievements(sample_pet_state)

        assert "first_meal" not in new  # Already unlocked
        assert "century_feeder" not in new  # Not enough feeds

    def test_check_achievements_multiple(self, sample_pet_state):
        sample_pet_state.feed_count = 100
        sample_pet_state.play_count = 50
        sample_pet_state.medicate_count = 10
        sample_pet_state.revival_count = 1
        sample_pet_state.stage = "elder"
        sample_pet_state.perfect_care_ticks = 10
        sample_pet_state.achievements = []

        new = check_achievements(sample_pet_state)

        assert len(new) >= 5  # Multiple achievements
        assert "first_meal" in new
        assert "century_feeder" in new
        assert "best_friend" in new
        assert "cloud_medic" in new
        assert "phoenix" in new
        assert "survivor" in new
        assert "perfect_care" in new


class TestEvaluateCondition:
    """Tests for evaluate_condition function."""

    def test_simple_comparison(self):
        pet = create_default_pet("test", "Test")
        pet.feed_count = 5

        assert evaluate_condition("feed_count >= 5", pet) is True
        assert evaluate_condition("feed_count >= 6", pet) is False

    def test_stage_comparison(self):
        pet = create_default_pet("test", "Test")
        pet.stage = "adult"

        assert evaluate_condition("stage == 'adult'", pet) is True
        assert evaluate_condition("stage == 'elder'", pet) is False

    def test_invalid_condition_returns_false(self):
        pet = create_default_pet("test", "Test")

        assert evaluate_condition("invalid_syntax", pet) is False
        assert (
            evaluate_condition("__import__('os').system('ls')", pet) is False
        )  # Security


class TestMainHandler:
    """Tests for main handler routing."""

    def test_get_state_route(self, sample_pet_state):
        event = {"requestContext": {"http": {"method": "GET", "path": "/state"}}}

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch(
                "interact.handle_get_state",
                return_value={"statusCode": 200, "body": "{}"},
            ),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["statusCode"] == 200

    def test_post_feed_route(self, sample_pet_state):
        event = {"requestContext": {"http": {"method": "POST", "path": "/feed"}}}

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch(
                "interact.handle_feed", return_value={"statusCode": 200, "body": "{}"}
            ),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["statusCode"] == 200

    def test_unknown_route_returns_404(self, sample_pet_state):
        event = {"requestContext": {"http": {"method": "GET", "path": "/unknown"}}}

        with patch("interact.get_pet", return_value=sample_pet_state):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["statusCode"] == 404
        body = json.loads(result["body"])
        assert body["error"] == "NOT_FOUND"

    def test_concurrency_error_returns_409(self, sample_pet_state):
        event = {"requestContext": {"http": {"method": "POST", "path": "/feed"}}}

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", side_effect=ConcurrencyError("Conflict")),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["statusCode"] == 409
        body = json.loads(result["body"])
        assert body["error"] == "CONCURRENCY_ERROR"

    def test_tamagotchi_error_returns_400(self, sample_pet_state):
        event = {"requestContext": {"http": {"method": "POST", "path": "/feed"}}}

        with (
            patch("interact.get_pet", return_value=sample_pet_state),
            patch("interact.put_pet", side_effect=PetDeadError("test", "feed")),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["statusCode"] == 400
        body = json.loads(result["body"])
        assert body["error"] == "PET_DEAD"


class TestAchievementUnlocking:
    """Tests to verify achievements unlock correctly on interactions."""

    def test_feed_unlocks_first_meal_achievement(self, sample_pet_state):
        """Test that first feed unlocks 'first_meal' achievement."""
        sample_pet_state.hunger = 50
        sample_pet_state.happiness = 50
        sample_pet_state.feed_count = 0
        sample_pet_state.achievements = []
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", return_value=sample_pet_state), \
             patch("interact.add_event", return_value=sample_pet_state):

            result = handle_feed("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True
        assert "first_meal" in body["new_achievements"]
        # API returns achievements as detail objects with 'unlocked' property
        unlocked_ids = [a["id"] for a in body["pet"]["achievements"] if a["unlocked"]]
        assert "first_meal" in unlocked_ids

    def test_feed_does_not_duplicate_first_meal(self, sample_pet_state):
        """Test that subsequent feeds don't duplicate first_meal achievement."""
        sample_pet_state.hunger = 50
        sample_pet_state.happiness = 50
        sample_pet_state.feed_count = 1
        sample_pet_state.achievements = ["first_meal"]
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", return_value=sample_pet_state), \
             patch("interact.add_event", return_value=sample_pet_state):

            result = handle_feed("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "first_meal" not in body["new_achievements"]
        unlocked_ids = [a["id"] for a in body["pet"]["achievements"] if a["unlocked"]]
        assert unlocked_ids.count("first_meal") == 1

    def test_play_unlocks_best_friend_achievement(self, sample_pet_state):
        """Test that 50 plays unlocks 'best_friend' achievement."""
        sample_pet_state.happiness = 50
        sample_pet_state.hunger = 50
        sample_pet_state.play_count = 49
        sample_pet_state.achievements = []
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", return_value=sample_pet_state), \
             patch("interact.add_event", return_value=sample_pet_state):

            result = handle_play("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "best_friend" in body["new_achievements"]
        unlocked_ids = [a["id"] for a in body["pet"]["achievements"] if a["unlocked"]]
        assert "best_friend" in unlocked_ids

    def test_medicate_unlocks_cloud_medic_achievement(self, sample_pet_state):
        """Test that 10 medicates unlocks 'cloud_medic' achievement."""
        sample_pet_state.is_sick = True
        sample_pet_state.health = 50
        sample_pet_state.medicate_count = 9
        sample_pet_state.achievements = []
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", return_value=sample_pet_state), \
             patch("interact.add_event", return_value=sample_pet_state):

            result = handle_medicate("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert "cloud_medic" in body["new_achievements"]
        unlocked_ids = [a["id"] for a in body["pet"]["achievements"] if a["unlocked"]]
        assert "cloud_medic" in unlocked_ids


class TestActionHandlerVersionHandling:
    """Tests to verify action handlers handle version correctly without concurrency errors."""

    def test_feed_action_version_handling(self, sample_pet_state):
        """Test that feed action correctly handles version without concurrency error."""
        sample_pet_state.hunger = 50
        sample_pet_state.happiness = 50
        sample_pet_state.feed_count = 0
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        def mock_put_pet(pet, expected_version):
            # Simulate put_pet behavior: expects version, increments pet.version, returns pet
            assert expected_version == pet.version - 1  # caller increments before calling
            return pet

        def mock_add_event(pet_id, event, expected_version):
            # add_event should be called with pet.version (after put_pet)
            assert expected_version == 2  # version after put_pet increment
            return sample_pet_state

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", side_effect=mock_put_pet), \
             patch("interact.add_event", side_effect=mock_add_event) as mock_add:

            result = handle_feed("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True

    def test_play_action_version_handling(self, sample_pet_state):
        """Test that play action correctly handles version without concurrency error."""
        sample_pet_state.happiness = 50
        sample_pet_state.hunger = 50
        sample_pet_state.play_count = 0
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        def mock_put_pet(pet, expected_version):
            assert expected_version == pet.version - 1
            return pet

        def mock_add_event(pet_id, event, expected_version):
            assert expected_version == 2
            return sample_pet_state

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", side_effect=mock_put_pet), \
             patch("interact.add_event", side_effect=mock_add_event):

            result = handle_play("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True

    def test_medicate_action_version_handling(self, sample_pet_state):
        """Test that medicate action correctly handles version without concurrency error."""
        sample_pet_state.is_sick = True
        sample_pet_state.health = 50
        sample_pet_state.medicate_count = 0
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        def mock_put_pet(pet, expected_version):
            assert expected_version == pet.version - 1
            return pet

        def mock_add_event(pet_id, event, expected_version):
            assert expected_version == 2
            return sample_pet_state

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", side_effect=mock_put_pet), \
             patch("interact.add_event", side_effect=mock_add_event):

            result = handle_medicate("req-123", {})

        assert result["statusCode"] == 200
        body = json.loads(result["body"])
        assert body["success"] is True

    def test_feed_play_sequence_no_concurrency_error(self, sample_pet_state):
        """Test that sequential feed and play actions don't cause concurrency errors."""
        sample_pet_state.hunger = 50
        sample_pet_state.happiness = 50
        sample_pet_state.feed_count = 0
        sample_pet_state.play_count = 0
        sample_pet_state.version = 1
        sample_pet_state.is_alive = True

        # Track version through sequence
        versions = []

        def mock_put_pet(pet, expected_version):
            versions.append(("put_pet", expected_version, pet.version))
            return pet

        def mock_add_event(pet_id, event, expected_version):
            versions.append(("add_event", expected_version))
            return sample_pet_state

        with patch("interact.get_pet", return_value=sample_pet_state), \
             patch("interact.put_pet", side_effect=mock_put_pet), \
             patch("interact.add_event", side_effect=mock_add_event):

            handle_feed("req-1", {})
            handle_play("req-2", {})

        # Verify no concurrency errors would occur
        # Each put_pet should be called with the version before increment
        # Each add_event should be called with the version after put_pet
        assert len(versions) == 4  # 2 put_pet + 2 add_event
        assert versions[0] == ("put_pet", 1, 2)  # feed put_pet expects version 1, pet.version becomes 2
        assert versions[1] == ("add_event", 2)   # feed add_event expects version 2
        assert versions[2] == ("put_pet", 2, 3)  # play put_pet expects version 2, pet.version becomes 3
        assert versions[3] == ("add_event", 3)   # play add_event expects version 3
