"""
Unit tests for db.py - DynamoDB repository with optimistic locking.
"""


import pytest
from botocore.exceptions import ClientError

from db import (
    ConcurrencyError,
    PetNotFoundError,
    add_event,
    get_pet,
    initialize_pet,
    merge_events,
    merge_pet_state,
    put_pet,
    reset_pet,
    update_pet_atomic,
)
from models import PetEvent, create_default_pet


class TestGetPet:
    """Tests for get_pet function."""

    def test_get_pet_success(self, mock_dynamodb_table, sample_pet_dict):
        mock_dynamodb_table.get_item.return_value = {"Item": sample_pet_dict}

        pet = get_pet("test-pet-1")

        assert pet.pet_id == "test-pet-1"
        assert pet.name == "TestPet"
        mock_dynamodb_table.get_item.assert_called_once_with(
            Key={"pet_id": "test-pet-1"}
        )

    def test_get_pet_not_found(self, mock_dynamodb_table):
        mock_dynamodb_table.get_item.return_value = {}

        with pytest.raises(PetNotFoundError):
            get_pet("nonexistent")

    def test_get_pet_client_error(self, mock_dynamodb_table):
        mock_dynamodb_table.get_item.side_effect = ClientError(
            {
                "Error": {
                    "Code": "ResourceNotFoundException",
                    "Message": "Table not found",
                }
            },
            "GetItem",
        )

        with pytest.raises(ClientError):
            get_pet("test-pet-1")


class TestPutPet:
    """Tests for put_pet function with optimistic locking."""

    def test_put_pet_first_write(self, mock_dynamodb_table, sample_pet_state):
        mock_dynamodb_table.put_item.return_value = {}

        result = put_pet(sample_pet_state)

        assert result == sample_pet_state
        # Should use attribute_not_exists for first write
        call_args = mock_dynamodb_table.put_item.call_args
        assert "ConditionExpression" in call_args.kwargs

    def test_put_pet_with_version(self, mock_dynamodb_table, sample_pet_state):
        sample_pet_state.version = 5
        mock_dynamodb_table.put_item.return_value = {}

        result = put_pet(sample_pet_state, expected_version=5)

        assert result == sample_pet_state
        call_args = mock_dynamodb_table.put_item.call_args
        # Should check version = 5 - ConditionExpression should be set
        assert "ConditionExpression" in call_args.kwargs
        cond = call_args.kwargs["ConditionExpression"]
        # The condition should be an Equals object checking version
        # Check it has the right operator and values
        assert hasattr(cond, "expression_operator")
        assert cond.expression_operator == "="
        # The _values should contain the version value
        assert cond._values[1] == 5

    def test_put_pet_concurrency_retry_success(
        self, mock_dynamodb_table, sample_pet_state
    ):
        """Test retry on ConditionalCheckFailedException succeeds."""
        # First call fails, second succeeds
        mock_dynamodb_table.put_item.side_effect = [
            ClientError(
                {
                    "Error": {
                        "Code": "ConditionalCheckFailedException",
                        "Message": "Version mismatch",
                    }
                },
                "PutItem",
            ),
            {},  # Second call succeeds
        ]
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }

        result = put_pet(sample_pet_state, expected_version=1)

        assert result.version == 2  # Version incremented after merge
        assert mock_dynamodb_table.put_item.call_count == 2

    def test_put_pet_concurrency_max_retries_exceeded(
        self, mock_dynamodb_table, sample_pet_state
    ):
        """Test ConcurrencyError raised after max retries."""
        mock_dynamodb_table.put_item.side_effect = ClientError(
            {
                "Error": {
                    "Code": "ConditionalCheckFailedException",
                    "Message": "Version mismatch",
                }
            },
            "PutItem",
        )
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }

        with pytest.raises(ConcurrencyError):
            put_pet(sample_pet_state, expected_version=1)

        # Should retry MAX_RETRIES times (5)
        assert mock_dynamodb_table.put_item.call_count == 5


class TestUpdatePetAtomic:
    """Tests for update_pet_atomic function."""

    def test_update_atomic_success(self, mock_dynamodb_table):
        mock_dynamodb_table.update_item.return_value = {
            "Attributes": {"pet_id": "test", "hunger": 80, "version": 2}
        }

        result = update_pet_atomic(
            "test",
            "SET hunger = :val",
            {":val": 80},
            expected_version=1,
        )

        assert result["hunger"] == 80
        assert result["version"] == 2

    def test_update_atomic_concurrency_retry(self, mock_dynamodb_table):
        mock_dynamodb_table.update_item.side_effect = [
            ClientError(
                {"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem"
            ),
            {"Attributes": {"hunger": 80, "version": 2}},
        ]

        result = update_pet_atomic(
            "test",
            "SET hunger = :val",
            {":val": 80},
            expected_version=1,
        )

        assert result["hunger"] == 80


class TestAddEvent:
    """Tests for add_event function."""

    def test_add_event_success(self, mock_dynamodb_table, sample_pet_state):
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}

        event = PetEvent.create("fed", "Fed pet", {"amount": 25})
        result = add_event("test-pet-1", event, 1)

        assert len(result.recent_events) >= 1
        assert result.recent_events[-1]["type"] == "fed"

    def test_add_event_keeps_last_10(self, mock_dynamodb_table, sample_pet_state):
        # Create pet with 10 existing events
        sample_pet_state.recent_events = [
            PetEvent.create("fed", f"Event {i}").to_dict() for i in range(10)
        ]
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}

        event = PetEvent.create("fed", "New event")
        result = add_event("test-pet-1", event, 1)

        assert len(result.recent_events) == 10  # Still 10
        assert result.recent_events[-1]["message"] == "New event"


class TestInitializePet:
    """Tests for initialize_pet function."""

    def test_initialize_new_pet(self, mock_dynamodb_table):
        mock_dynamodb_table.put_item.return_value = {}

        pet = initialize_pet("new-pet", "NewPet")

        assert pet.pet_id == "new-pet"
        assert pet.name == "NewPet"
        assert pet.stage == "egg"
        mock_dynamodb_table.put_item.assert_called_once()

    def test_initialize_existing_pet_returns_existing(
        self, mock_dynamodb_table, sample_pet_dict
    ):
        # First put_item fails with ConditionalCheckFailedException (already exists)
        mock_dynamodb_table.put_item.side_effect = ClientError(
            {"Error": {"Code": "ConditionalCheckFailedException"}}, "PutItem"
        )
        # Then get_item returns existing
        mock_dynamodb_table.get_item.return_value = {"Item": sample_pet_dict}

        pet = initialize_pet("test-pet-1", "DifferentName")

        assert pet.name == "TestPet"  # Original name preserved
        assert pet.pet_id == "test-pet-1"


class TestResetPet:
    """Tests for reset_pet function."""

    def test_reset_pet_preserves_achievements(
        self, mock_dynamodb_table, sample_pet_state
    ):
        sample_pet_state.achievements = ["first_meal", "century_feeder"]
        sample_pet_state.revival_count = 2
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}

        pet = reset_pet("test-pet-1", "TestPet", preserve_achievements=True)

        assert pet.stage == "egg"
        assert pet.hunger == 100
        assert pet.health == 100
        assert pet.is_alive is True
        assert pet.revival_count == 3  # Incremented
        assert "first_meal" in pet.achievements
        assert "century_feeder" in pet.achievements

    def test_reset_pet_clears_achievements_when_not_preserving(
        self, mock_dynamodb_table, sample_pet_state
    ):
        sample_pet_state.achievements = ["first_meal"]
        mock_dynamodb_table.get_item.return_value = {
            "Item": sample_pet_state.to_dynamodb_item()
        }
        mock_dynamodb_table.put_item.return_value = {}

        pet = reset_pet("test-pet-1", "TestPet", preserve_achievements=False)

        assert pet.achievements == []


class TestMergePetState:
    """Tests for merge_pet_state function."""

    def test_merge_preserves_local_action_counts(self):
        local = create_default_pet("test", "Test")
        local.feed_count = 10
        local.play_count = 5
        local.hunger = 50
        local.version = 3

        remote = create_default_pet("test", "Test")
        remote.feed_count = 8
        remote.play_count = 7
        remote.hunger = 80
        remote.version = 5

        merged = merge_pet_state(local, remote)

        # Should keep higher action counts
        assert merged.feed_count == 10  # max(10, 8)
        assert merged.play_count == 7  # max(5, 7)
        # Should adopt remote stats
        assert merged.hunger == 80
        # Version should be remote + 1
        assert merged.version == 6

    def test_merge_union_achievements(self):
        local = create_default_pet("test", "Test")
        local.achievements = ["first_meal", "hatched"]

        remote = create_default_pet("test", "Test")
        remote.achievements = ["hatched", "best_friend"]

        merged = merge_pet_state(local, remote)

        assert set(merged.achievements) == {"first_meal", "hatched", "best_friend"}

    def test_merge_events_deduplicates(self):
        local = create_default_pet("test", "Test")
        ts = "2024-01-01T00:00:00Z"
        local.recent_events = [
            {
                "timestamp": ts,
                "type": "fed",
                "message": "Event 1",
                "details": {"id": 1},
            },
            {
                "timestamp": "2024-01-01T00:01:00Z",
                "type": "played",
                "message": "Event 2",
                "details": {},
            },
        ]

        remote = create_default_pet("test", "Test")
        remote.recent_events = [
            {
                "timestamp": ts,
                "type": "fed",
                "message": "Event 1",
                "details": {"id": 1},
            },  # Duplicate (same timestamp + type)
            {
                "timestamp": "2024-01-01T00:02:00Z",
                "type": "medicated",
                "message": "Event 3",
                "details": {},
            },
        ]

        merged = merge_pet_state(local, remote)

        # Should have 3 unique events
        assert len(merged.recent_events) == 3
        types = [e["type"] for e in merged.recent_events]
        assert "fed" in types
        assert "played" in types
        assert "medicated" in types


class TestMergeEvents:
    """Tests for merge_events function."""

    def test_merge_deduplicates_by_timestamp_and_type(self):
        local = [
            {"timestamp": "2024-01-01T00:00:00Z", "type": "fed", "message": "A"},
            {"timestamp": "2024-01-01T00:01:00Z", "type": "played", "message": "B"},
        ]
        remote = [
            {
                "timestamp": "2024-01-01T00:00:00Z",
                "type": "fed",
                "message": "A",
            },  # Duplicate
            {"timestamp": "2024-01-01T00:02:00Z", "type": "medicated", "message": "C"},
        ]

        merged = merge_events(local, remote)

        assert len(merged) == 3

    def test_merge_sorts_by_timestamp(self):
        local = [
            {"timestamp": "2024-01-01T00:02:00Z", "type": "fed"},
        ]
        remote = [
            {"timestamp": "2024-01-01T00:01:00Z", "type": "played"},
        ]

        merged = merge_events(local, remote)

        assert merged[0]["timestamp"] == "2024-01-01T00:01:00Z"
        assert merged[1]["timestamp"] == "2024-01-01T00:02:00Z"

    def test_merge_limits_to_20(self):
        local = [
            {"timestamp": f"2024-01-01T00:{i:02d}:00Z", "type": "fed"}
            for i in range(15)
        ]
        remote = [
            {"timestamp": f"2024-01-01T00:{i + 15:02d}:00Z", "type": "played"}
            for i in range(10)
        ]

        merged = merge_events(local, remote)

        assert len(merged) == 20
