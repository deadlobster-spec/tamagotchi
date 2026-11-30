"""
EventBridge scheduled tick handler.

Decays stats, rolls random chaos events (illness/injury),
checks death, triggers SNS/Slack alerts, and invokes
Step Functions only when a lifecycle transition occurs.
"""

import json
import logging
import os
import random
from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

from db import (
    ConcurrencyError,
    PetNotFoundError,
    add_event,
    get_pet,
    put_pet,
)
from models import (
    CHAOS_BASE_PROBABILITY,
    CRITICAL_THRESHOLD,
    ILLNESS_CATALOG,
    PetEvent,
    PetState,
    calculate_stat_decay,
    clamp_stat,
    get_next_stage,
    should_evolve,
)

# Structured logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Configuration
PET_ID = os.environ.get("PET_ID", "tamagotchi-1")
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN")
CHAOS_PROBABILITY = float(
    os.environ.get("CHAOS_PROBABILITY", str(CHAOS_BASE_PROBABILITY))
)

# AWS clients
stepfunctions = boto3.client("stepfunctions")


def handler(event: dict, context) -> dict:
    """
    Main tick handler.
    Triggered by EventBridge Scheduler every N minutes.
    """
    request_id = context.aws_request_id if context else "local"
    logger.info("Tick started", extra={"request_id": request_id, "event": event})

    try:
        # Get current pet state
        pet = get_pet(PET_ID)
        expected_version = pet.version

        # Skip if dead (death handled by Step Functions)
        if not pet.is_alive:
            logger.info("Pet is dead, skipping tick", extra={"pet_id": PET_ID})
            return {"status": "skipped", "reason": "pet_dead"}

        # Track state changes for alerts
        was_sick = pet.is_sick
        was_critical_hunger = pet.hunger <= CRITICAL_THRESHOLD
        was_critical_happiness = pet.happiness <= CRITICAL_THRESHOLD
        old_stage = pet.stage

        # Calculate stat decay
        hunger_delta, happiness_delta, health_delta = calculate_stat_decay(pet)

        # Apply decay
        pet.hunger = clamp_stat(pet.hunger + hunger_delta)
        pet.happiness = clamp_stat(pet.happiness + happiness_delta)
        pet.health = clamp_stat(pet.health + health_delta)

        # Increment age
        pet.age_ticks += 1
        pet.last_tick_at = datetime.now(UTC).isoformat()

        # Check for chaos event (illness)
        illness_triggered = False
        if not pet.is_sick and pet.is_alive and pet.health > 0:
            if random.random() < CHAOS_PROBABILITY:
                illness = random.choice(ILLNESS_CATALOG)
                pet.is_sick = True
                pet.illness_type = illness["id"]
                illness_triggered = True
                logger.info(
                    "Chaos event triggered",
                    extra={
                        "pet_id": PET_ID,
                        "illness": illness["id"],
                        "severity": illness["severity"],
                    },
                )

        # Check for death
        died = False
        if pet.health <= 0:
            pet.health = 0
            pet.is_alive = False
            died = True
            logger.warning("Pet died", extra={"pet_id": PET_ID})

        # Check for evolution
        evolved = False
        new_stage = None
        if should_evolve(pet):
            new_stage = get_next_stage(pet.stage)
            if new_stage:
                pet.stage = new_stage
                evolved = True
                logger.info(
                    "Pet evolved",
                    extra={
                        "pet_id": PET_ID,
                        "old_stage": old_stage,
                        "new_stage": new_stage,
                    },
                )

        # Update perfect care streak
        if (
            pet.hunger > 80
            and pet.happiness > 80
            and pet.health > 80
            and not pet.is_sick
        ):
            pet.perfect_care_ticks += 1
        else:
            pet.perfect_care_ticks = 0

        # Increment version for optimistic lock
        pet.version += 1

        # Save with retry
        try:
            pet = put_pet(pet, expected_version)
        except ConcurrencyError as e:
            logger.error("Failed to save pet after retries", extra={"error": str(e)})
            return {"status": "error", "reason": "concurrency_failure"}

        # Determine if we need to trigger Step Functions
        needs_state_machine = died or evolved or illness_triggered

        # Add events to log
        events_to_add = []

        if illness_triggered:
            illness_name = next(
                (i["name"] for i in ILLNESS_CATALOG if i["id"] == pet.illness_type),
                "illness",
            )
            events_to_add.append(
                PetEvent.create(
                    "got_sick",
                    f"Got sick: {illness_name} 🤒",
                    {"illness": pet.illness_type},
                )
            )

        if pet.hunger <= CRITICAL_THRESHOLD and not was_critical_hunger:
            events_to_add.append(
                PetEvent.create(
                    "stat_critical",
                    "Hunger is critically low! ⚠️",
                    {"stat": "hunger", "value": pet.hunger},
                )
            )

        if pet.happiness <= CRITICAL_THRESHOLD and not was_critical_happiness:
            events_to_add.append(
                PetEvent.create(
                    "stat_critical",
                    "Happiness is critically low! ⚠️",
                    {"stat": "happiness", "value": pet.happiness},
                )
            )

        if evolved:
            events_to_add.append(
                PetEvent.create(
                    "evolved",
                    f"Evolved to {new_stage}! 🎉",
                    {"old_stage": old_stage, "new_stage": new_stage},
                )
            )

        if died:
            events_to_add.append(
                PetEvent.create(
                    "died", "Your pet has passed away 💀", {"age_ticks": pet.age_ticks}
                )
            )

        # Add events atomically
        for event_obj in events_to_add:
            try:
                pet = add_event(PET_ID, event_obj, pet.version - 1)
            except ConcurrencyError:
                logger.warning(
                    "Failed to add event, continuing",
                    extra={"event_type": event_obj.type},
                )

        # Trigger Step Functions for lifecycle events
        if needs_state_machine and STATE_MACHINE_ARN:
            trigger_state_machine(pet, died, evolved, illness_triggered)

        logger.info(
            "Tick completed",
            extra={
                "request_id": request_id,
                "pet_id": PET_ID,
                "stage": pet.stage,
                "hunger": pet.hunger,
                "happiness": pet.happiness,
                "health": pet.health,
                "is_sick": pet.is_sick,
                "is_alive": pet.is_alive,
                "evolved": evolved,
                "died": died,
                "illness_triggered": illness_triggered,
            },
        )

        return {
            "status": "success",
            "pet_id": PET_ID,
            "stage": pet.stage,
            "stats": {
                "hunger": pet.hunger,
                "happiness": pet.happiness,
                "health": pet.health,
            },
            "is_sick": pet.is_sick,
            "illness_type": pet.illness_type,
            "is_alive": pet.is_alive,
            "events": len(events_to_add),
        }

    except PetNotFoundError:
        logger.error("Pet not found", extra={"pet_id": PET_ID})
        return {"status": "error", "reason": "pet_not_found"}
    except Exception as e:
        logger.exception("Tick handler failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def trigger_state_machine(
    pet: PetState, died: bool, evolved: bool, got_sick: bool
) -> None:
    """Start Step Functions execution for lifecycle events."""
    try:
        input_data = {
            "pet_id": PET_ID,
            "trigger": {
                "died": died,
                "evolved": evolved,
                "got_sick": got_sick,
                "revival": False,
            },
            "pet_state": {
                "stage": pet.stage,
                "health": pet.health,
                "is_sick": pet.is_sick,
                "illness_type": pet.illness_type,
                "age_ticks": pet.age_ticks,
                "name": pet.name,
            },
        }

        response = stepfunctions.start_execution(
            stateMachineArn=STATE_MACHINE_ARN,
            input=json.dumps(input_data),
        )

        logger.info(
            "State machine started",
            extra={
                "execution_arn": response["executionArn"],
                "pet_id": PET_ID,
            },
        )

    except ClientError as e:
        logger.error(
            "Failed to start state machine",
            extra={
                "error": str(e),
                "pet_id": PET_ID,
            },
        )
    except Exception:
        logger.exception("Unexpected error starting state machine")
