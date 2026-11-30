"""
DynamoDB repository with optimistic concurrency control.

Provides conditional writes using version attribute to prevent
race conditions between tick handler and user interactions.
"""

import logging
import os
import time

import boto3
from boto3.dynamodb.conditions import Attr
from botocore.exceptions import ClientError

from models import PetEvent, PetState, create_default_pet, _convert_decimal

# Structured logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Configuration
PET_TABLE_NAME = os.environ.get("PET_TABLE_NAME", "tamagotchi-pet")
PET_ID = os.environ.get("PET_ID", "tamagotchi-1")
MAX_RETRIES = 5
BASE_BACKOFF_MS = 50


class ConcurrencyError(Exception):
    """Raised when optimistic locking fails after max retries."""



class PetNotFoundError(Exception):
    """Raised when pet doesn't exist."""



def get_table():
    """Get DynamoDB table resource."""
    dynamodb = boto3.resource("dynamodb")
    return dynamodb.Table(PET_TABLE_NAME)


def get_pet(pet_id: str = None) -> PetState:
    """
    Get pet state from DynamoDB.
    Raises PetNotFoundError if not found.
    """
    table = get_table()
    pid = pet_id or PET_ID

    try:
        response = table.get_item(Key={"pet_id": pid})
    except ClientError as e:
        logger.error("DynamoDB get_item failed", extra={"error": str(e), "pet_id": pid})
        raise

    if "Item" not in response:
        raise PetNotFoundError(f"Pet {pid} not found")

    return PetState.from_dynamodb_item(response["Item"])


def put_pet(pet: PetState, expected_version: int = None) -> PetState:
    """
    Put pet with optimistic locking.
    If expected_version provided, uses ConditionExpression to prevent overwrites.
    Retries on ConditionalCheckFailedException.
    """
    table = get_table()
    item = pet.to_dynamodb_item()

    # Build condition expression
    if expected_version is not None:
        condition_expression = Attr("version").eq(expected_version)
    else:
        # First write - only succeed if not exists
        condition_expression = Attr("pet_id").not_exists()

    for attempt in range(MAX_RETRIES):
        try:
            table.put_item(
                Item=item,
                ConditionExpression=condition_expression,
            )
            logger.info(
                "Pet saved successfully",
                extra={
                    "pet_id": pet.pet_id,
                    "version": pet.version,
                    "attempt": attempt + 1,
                },
            )
            return pet
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                if attempt == MAX_RETRIES - 1:
                    logger.error(
                        "Optimistic lock failed after max retries",
                        extra={
                            "pet_id": pet.pet_id,
                            "expected_version": expected_version,
                            "attempts": MAX_RETRIES,
                        },
                    )
                    raise ConcurrencyError(
                        f"Failed to save pet after {MAX_RETRIES} retries due to concurrent modifications"
                    )
                # Exponential backoff with jitter
                backoff = BASE_BACKOFF_MS * (2**attempt) + (time.time() % 10)
                time.sleep(backoff / 1000)
                # Re-fetch latest version and merge
                latest = get_pet(pet.pet_id)
                pet = merge_pet_state(pet, latest)
                item = pet.to_dynamodb_item()
                condition_expression = Attr("version").eq(latest.version)
            else:
                logger.error(
                    "DynamoDB put_item failed",
                    extra={
                        "error": str(e),
                        "pet_id": pet.pet_id,
                    },
                )
                raise

    raise ConcurrencyError("Max retries exceeded")


def update_pet_atomic(
    pet_id: str,
    update_expression: str,
    expression_attribute_values: dict,
    expression_attribute_names: dict = None,
    condition_expression: str = None,
    expected_version: int = None,
) -> dict:
    """
    Atomic update with optimistic locking.
    Returns updated attributes.
    """
    table = get_table()

    # Build condition expression for version
    if expected_version is not None:
        version_condition = "version = :expected_version"
        expression_attribute_values[":expected_version"] = expected_version
        if condition_expression:
            condition_expression = f"{condition_expression} AND {version_condition}"
        else:
            condition_expression = version_condition

    for attempt in range(MAX_RETRIES):
        try:
            kwargs = {
                "Key": {"pet_id": pet_id},
                "UpdateExpression": update_expression,
                "ExpressionAttributeValues": expression_attribute_values,
                "ReturnValues": "ALL_NEW",
                "ConditionExpression": condition_expression,
            }
            if expression_attribute_names:
                kwargs["ExpressionAttributeNames"] = expression_attribute_names

            response = table.update_item(**kwargs)
            logger.info(
                "Atomic update successful",
                extra={
                    "pet_id": pet_id,
                    "attempt": attempt + 1,
                },
            )
            return response["Attributes"]
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                if attempt == MAX_RETRIES - 1:
                    logger.error(
                        "Atomic update failed after max retries",
                        extra={
                            "pet_id": pet_id,
                            "expected_version": expected_version,
                        },
                    )
                    raise ConcurrencyError("Concurrent modification detected")
                backoff = BASE_BACKOFF_MS * (2**attempt) + (time.time() % 10)
                time.sleep(backoff / 1000)
            else:
                logger.error(
                    "DynamoDB update_item failed",
                    extra={
                        "error": str(e),
                        "pet_id": pet_id,
                    },
                )
                raise

    raise ConcurrencyError("Max retries exceeded")


def merge_pet_state(local: PetState, remote: PetState) -> PetState:
    """
    Merge local changes with remote state.
    Preserves local action counts and achievements, adopts remote stats.
    """
    # Start with remote (authoritative for stats)
    merged = PetState(
        pet_id=remote.pet_id,
        name=remote.name,
        stage=remote.stage,
        hunger=remote.hunger,
        happiness=remote.happiness,
        health=remote.health,
        age_ticks=remote.age_ticks,
        is_sick=remote.is_sick,
        illness_type=remote.illness_type,
        is_alive=remote.is_alive,
        # Preserve local action counts (they're additive)
        feed_count=max(local.feed_count, remote.feed_count),
        play_count=max(local.play_count, remote.play_count),
        medicate_count=max(local.medicate_count, remote.medicate_count),
        revival_count=max(local.revival_count, remote.revival_count),
        perfect_care_ticks=max(local.perfect_care_ticks, remote.perfect_care_ticks),
        # Merge achievements (union)
        achievements=list(set(local.achievements) | set(remote.achievements)),
        version=remote.version + 1,
        created_at=remote.created_at,
        last_fed_at=remote.last_fed_at or local.last_fed_at,
        last_tick_at=remote.last_tick_at,
        # Merge events (keep both, deduplicate by timestamp+type)
        recent_events=merge_events(local.recent_events, remote.recent_events),
    )
    return merged


def merge_events(local_events: list[dict], remote_events: list[dict]) -> list[dict]:
    """Merge two event lists, deduplicating by timestamp and type."""
    seen = set()
    merged = []
    for event in local_events + remote_events:
        key = (event.get("timestamp"), event.get("type"))
        if key not in seen:
            seen.add(key)
            merged.append(event)
    # Sort by timestamp, keep last 20
    merged.sort(key=lambda e: e.get("timestamp", ""))
    return merged[-20:]


def add_event(pet_id: str, event: PetEvent, expected_version: int) -> PetState:
    """Add an event to the pet's recent events log atomically."""
    table = get_table()

    event_dict = event.to_dict()

    # Use list_append with condition - DynamoDB doesn't support list_append in condition easily
    # So we do a read-modify-write with optimistic locking
    for attempt in range(MAX_RETRIES):
        try:
            pet = get_pet(pet_id)
            if pet.version != expected_version:
                raise ConcurrencyError("Version mismatch")

            # Add event, keep last 10
            pet.recent_events.append(event_dict)
            pet.recent_events = pet.recent_events[-10:]
            pet.version += 1

            return put_pet(pet, expected_version)
        except ConcurrencyError:
            if attempt == MAX_RETRIES - 1:
                raise
            time.sleep(BASE_BACKOFF_MS * (2**attempt) / 1000)

    raise ConcurrencyError("Max retries exceeded")


def initialize_pet(pet_id: str, name: str) -> PetState:
    """Create initial pet if not exists."""
    table = get_table()
    pet = create_default_pet(pet_id, name)

    try:
        table.put_item(
            Item=pet.to_dynamodb_item(),
            ConditionExpression=Attr("pet_id").not_exists(),
        )
        logger.info("Pet initialized", extra={"pet_id": pet_id, "pet_name": name})
        return pet
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            # Already exists, return existing
            return get_pet(pet_id)
        raise


def reset_pet(pet_id: str, name: str, preserve_achievements: bool = False) -> PetState:
    """Reset pet to egg stage (for revival)."""
    table = get_table()

    # Get existing for achievements
    existing_achievements = []
    existing_revival_count = 0
    try:
        existing = get_pet(pet_id)
        if preserve_achievements:
            existing_achievements = existing.achievements
        existing_revival_count = existing.revival_count
    except PetNotFoundError:
        pass

    pet = create_default_pet(pet_id, name)
    pet.achievements = existing_achievements
    pet.revival_count = existing_revival_count + 1
    pet.recent_events = [
        PetEvent.create(
            "revived", f"{name} was revived! 🔥", {"revival_count": pet.revival_count}
        ).to_dict()
    ]

    # Unconditional put for reset
    table.put_item(Item=pet.to_dynamodb_item())
    logger.info(
        "Pet reset", extra={"pet_id": pet_id, "revival_count": pet.revival_count}
    )
    return pet


# Helper for batch operations (used by tick handler)
def batch_get_pets(pet_ids: list[str]) -> dict[str, PetState]:
    """Get multiple pets in one call."""
    if not pet_ids:
        return {}

    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(PET_TABLE_NAME)

    keys = [{"pet_id": pid} for pid in pet_ids]
    response = dynamodb.batch_get_item(RequestItems={PET_TABLE_NAME: {"Keys": keys}})

    result = {}
    for item in response.get("Responses", {}).get(PET_TABLE_NAME, []):
        pet = PetState.from_dynamodb_item(item)
        result[pet.pet_id] = pet

    return result
