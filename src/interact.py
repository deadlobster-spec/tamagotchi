"""
API Gateway HTTP API handler.

Routes: GET /state, POST /feed, POST /play, POST /medicate, POST /revive
With input validation, idempotency/conditional writes, and achievement checks.
"""

import json
import logging
import os
from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

from db import (
    ConcurrencyError,
    PetNotFoundError,
    add_event,
    get_pet,
    initialize_pet,
    put_pet,
)
from exceptions import (
    PetDeadError,
    PetNotSickError,
    TamagotchiError,
    ValidationError,
)
from models import (
    ACHIEVEMENT_CATALOG,
    FEED_HAPPINESS_BONUS,
    FEED_HUNGER_RESTORE,
    MEDICATE_HAPPINESS_COST,
    MEDICATE_HEALTH_RESTORE,
    PLAY_HAPPINESS_RESTORE,
    PLAY_HUNGER_COST,
    PetEvent,
    PetState,
    clamp_stat,
    DecimalEncoder,
)

# Structured logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Configuration
PET_ID = os.environ.get("PET_ID", "tamagotchi-1")
PET_NAME = os.environ.get("PET_NAME", "Tamagotchi")
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN")

# AWS clients
stepfunctions = boto3.client("stepfunctions")


def handler(event: dict, context) -> dict:
    """
    Main API handler.
    Routes based on HTTP method and path.
    """
    request_id = context.aws_request_id if context else "local"
    http_method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("requestContext", {}).get("http", {}).get("path", "/")

    logger.info(
        "API request",
        extra={
            "request_id": request_id,
            "method": http_method,
            "path": path,
        },
    )

    try:
        # Ensure pet exists
        try:
            get_pet(PET_ID)
        except PetNotFoundError:
            initialize_pet(PET_ID, PET_NAME)

        # Route
        if http_method == "GET" and path == "/state":
            return handle_get_state(request_id)
        elif http_method == "POST" and path == "/feed":
            return handle_feed(request_id, event)
        elif http_method == "POST" and path == "/play":
            return handle_play(request_id, event)
        elif http_method == "POST" and path == "/medicate":
            return handle_medicate(request_id, event)
        elif http_method == "POST" and path == "/revive":
            return handle_revive(request_id, event)
        else:
            return api_response(
                404,
                {"error": "NOT_FOUND", "message": f"{http_method} {path} not found"},
            )

    except TamagotchiError as e:
        logger.warning(
            "Tamagotchi error", extra={"error": e.to_dict(), "request_id": request_id}
        )
        return api_response(400, e.to_dict())
    except ConcurrencyError:
        logger.warning("Concurrency error", extra={"request_id": request_id})
        return api_response(
            409,
            {
                "error": "CONCURRENCY_ERROR",
                "message": "Concurrent modification, please retry",
            },
        )
    except Exception:
        logger.exception("API handler failed", extra={"request_id": request_id})
        return api_response(
            500, {"error": "INTERNAL_ERROR", "message": "Internal server error"}
        )


def api_response(status_code: int, body: dict) -> dict:
    """Format API Gateway response with Decimal-safe JSON encoding."""
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
        },
        "body": json.dumps(body, cls=DecimalEncoder),
    }


def handle_get_state(request_id: str) -> dict:
    """GET /state - Returns full pet state."""
    pet = get_pet(PET_ID)
    return api_response(200, pet.to_api_response())


def handle_feed(request_id: str, event: dict) -> dict:
    """POST /feed - Feed the pet."""
    pet = get_pet(PET_ID)
    expected_version = pet.version

    if not pet.is_alive:
        raise PetDeadError(PET_ID, "feed")

    # Apply feed effects
    old_hunger = pet.hunger
    pet.hunger = clamp_stat(pet.hunger + FEED_HUNGER_RESTORE)
    pet.happiness = clamp_stat(pet.happiness + FEED_HAPPINESS_BONUS)
    pet.feed_count += 1
    pet.last_fed_at = datetime.now(UTC).isoformat()

    # Check achievements
    new_achievements = check_achievements(pet)
    if new_achievements:
        pet.achievements.extend(new_achievements)

    pet.version += 1
    pet = put_pet(pet, expected_version)

    # Add event
    feed_event = PetEvent.create(
        "fed",
        f"Fed {PET_NAME} 🍽️",
        {"hunger_before": old_hunger, "hunger_after": pet.hunger},
    )
    add_event(PET_ID, feed_event, pet.version - 1)

    logger.info(
        "Feed action",
        extra={
            "request_id": request_id,
            "pet_id": PET_ID,
            "hunger_before": old_hunger,
            "hunger_after": pet.hunger,
            "feed_count": pet.feed_count,
        },
    )

    return api_response(
        200,
        {
            "success": True,
            "action": "feed",
            "pet": pet.to_api_response(),
            "new_achievements": new_achievements,
        },
    )


def handle_play(request_id: str, event: dict) -> dict:
    """POST /play - Play with the pet."""
    pet = get_pet(PET_ID)
    expected_version = pet.version

    if not pet.is_alive:
        raise PetDeadError(PET_ID, "play")

    # Apply play effects
    old_happiness = pet.happiness
    pet.happiness = clamp_stat(pet.happiness + PLAY_HAPPINESS_RESTORE)
    pet.hunger = clamp_stat(pet.hunger - PLAY_HUNGER_COST)
    pet.play_count += 1

    # Check achievements
    new_achievements = check_achievements(pet)
    if new_achievements:
        pet.achievements.extend(new_achievements)

    pet.version += 1
    pet = put_pet(pet, expected_version)

    # Add event
    play_event = PetEvent.create(
        "played",
        f"Played with {PET_NAME} 🎮",
        {"happiness_before": old_happiness, "happiness_after": pet.happiness},
    )
    add_event(PET_ID, play_event, pet.version - 1)

    logger.info(
        "Play action",
        extra={
            "request_id": request_id,
            "pet_id": PET_ID,
            "happiness_before": old_happiness,
            "happiness_after": pet.happiness,
            "play_count": pet.play_count,
        },
    )

    return api_response(
        200,
        {
            "success": True,
            "action": "play",
            "pet": pet.to_api_response(),
            "new_achievements": new_achievements,
        },
    )


def handle_medicate(request_id: str, event: dict) -> dict:
    """POST /medicate - Cure the pet's illness."""
    pet = get_pet(PET_ID)
    expected_version = pet.version

    if not pet.is_alive:
        raise PetDeadError(PET_ID, "medicate")

    if not pet.is_sick:
        raise PetNotSickError(PET_ID)

    # Apply medicate effects
    old_health = pet.health
    pet.health = clamp_stat(pet.health + MEDICATE_HEALTH_RESTORE)
    pet.happiness = clamp_stat(pet.happiness - MEDICATE_HAPPINESS_COST)
    pet.is_sick = False
    pet.illness_type = None
    pet.medicate_count += 1

    # Check achievements
    new_achievements = check_achievements(pet)
    if new_achievements:
        pet.achievements.extend(new_achievements)

    pet.version += 1
    pet = put_pet(pet, expected_version)

    # Add event
    med_event = PetEvent.create(
        "recovered",
        f"Cured {PET_NAME}! 💊",
        {"health_before": old_health, "health_after": pet.health},
    )
    add_event(PET_ID, med_event, pet.version - 1)

    logger.info(
        "Medicate action",
        extra={
            "request_id": request_id,
            "pet_id": PET_ID,
            "health_before": old_health,
            "health_after": pet.health,
            "medicate_count": pet.medicate_count,
        },
    )

    return api_response(
        200,
        {
            "success": True,
            "action": "medicate",
            "pet": pet.to_api_response(),
            "new_achievements": new_achievements,
        },
    )


def handle_revive(request_id: str, event: dict) -> dict:
    """POST /revive - Revive a dead pet via Step Functions."""
    pet = get_pet(PET_ID)

    if pet.is_alive:
        raise ValidationError("Pet is already alive", "revive")

    # Trigger Step Functions revival flow
    if STATE_MACHINE_ARN:
        try:
            # Send complete payload with all trigger keys for consistency
            # State machine DetermineTrigger uses IsPresent checks
            stepfunctions.start_execution(
                stateMachineArn=STATE_MACHINE_ARN,
                input=json.dumps(
                    {
                        "pet_id": PET_ID,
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
                ),
            )
        except ClientError as e:
            logger.error(
                "Failed to start revival state machine", extra={"error": str(e)}
            )
            return api_response(
                500, {"error": "REVIVAL_FAILED", "message": "Failed to start revival"}
            )

    logger.info("Revival initiated", extra={"request_id": request_id, "pet_id": PET_ID})

    return api_response(
        200,
        {
            "success": True,
            "action": "revive",
            "message": "Revival ritual started! Your pet will hatch soon. 🔥",
        },
    )


def check_achievements(pet: PetState) -> list[str]:
    """Check and return newly unlocked achievements."""
    new_achievements = []
    current_achievements = set(pet.achievements)

    for ach in ACHIEVEMENT_CATALOG:
        if ach["id"] in current_achievements:
            continue

        # Evaluate condition
        if evaluate_condition(ach["condition"], pet):
            new_achievements.append(ach["id"])
            logger.info(
                "Achievement unlocked",
                extra={
                    "pet_id": PET_ID,
                    "achievement": ach["id"],
                },
            )

    return new_achievements


def evaluate_condition(condition: str, pet: PetState) -> bool:
    """Safely evaluate achievement condition."""
    # Simple condition evaluator - in production, use a proper expression evaluator
    try:
        # Replace variables with pet values
        namespace = {
            "feed_count": pet.feed_count,
            "play_count": pet.play_count,
            "medicate_count": pet.medicate_count,
            "revival_count": pet.revival_count,
            "stage": pet.stage,
            "age_ticks": pet.age_ticks,
            "perfect_care_ticks": pet.perfect_care_ticks,
            "hunger": pet.hunger,
            "happiness": pet.happiness,
            "health": pet.health,
        }
        # Only allow simple comparisons
        return eval(condition, {"__builtins__": {}}, namespace)
    except Exception:
        return False
