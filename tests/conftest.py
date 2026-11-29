"""
Pytest configuration and fixtures.
"""

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# Set required environment variables before importing modules
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_REGION", "us-east-1")
os.environ.setdefault("PET_TABLE_NAME", "test-tamagotchi-pet")
os.environ.setdefault("PET_ID", "test-pet-1")
os.environ.setdefault("PET_NAME", "TestPet")
os.environ.setdefault(
    "ALERT_TOPIC_ARN", "arn:aws:sns:us-east-1:123456789012:test-alerts"
)
os.environ.setdefault("SLACK_WEBHOOK_URL", "")
os.environ.setdefault(
    "STATE_MACHINE_ARN", "arn:aws:states:us-east-1:123456789012:stateMachine:test"
)
os.environ.setdefault("CHAOS_PROBABILITY", "0.075")


@pytest.fixture(autouse=True)
def reset_env():
    """Reset environment variables for each test."""
    # Store originals
    originals = dict(os.environ)
    yield
    # Restore
    os.environ.clear()
    os.environ.update(originals)


@pytest.fixture
def mock_dynamodb_table():
    """Mock DynamoDB table."""
    with patch("db.get_table") as mock:
        table = MagicMock()
        mock.return_value = table
        yield table


@pytest.fixture
def sample_pet_state():
    """Create a sample pet state for testing."""
    from models import create_default_pet

    pet = create_default_pet("test-pet-1", "TestPet")
    pet.hunger = 80
    pet.happiness = 80
    pet.health = 80
    pet.stage = "baby"
    pet.age_ticks = 10
    return pet


@pytest.fixture
def sample_pet_dict(sample_pet_state):
    """Sample pet as DynamoDB item."""
    return sample_pet_state.to_dynamodb_item()


@pytest.fixture
def mock_boto3_clients():
    """Mock all boto3 clients."""
    with patch("boto3.client") as mock_client, patch("boto3.resource") as mock_resource:
        # Create mock clients
        sns_mock = MagicMock()
        stepfunctions_mock = MagicMock()
        dynamodb_mock = MagicMock()

        def client_factory(service, **kwargs):
            if service == "sns":
                return sns_mock
            elif service == "stepfunctions":
                return stepfunctions_mock
            return MagicMock()

        def resource_factory(service, **kwargs):
            if service == "dynamodb":
                return dynamodb_mock
            return MagicMock()

        mock_client.side_effect = client_factory
        mock_resource.side_effect = resource_factory

        yield {
            "sns": sns_mock,
            "stepfunctions": stepfunctions_mock,
            "dynamodb": dynamodb_mock,
        }


@pytest.fixture
def mock_time():
    """Mock time for consistent timestamps."""
    with patch("time.time", return_value=1000000.0):
        yield
