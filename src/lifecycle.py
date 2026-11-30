"""
Step Functions task functions for lifecycle management.

Handles: stage evolution, milestone achievements, death, and revival.
Each function is a separate Lambda invoked by the state machine.
"""

import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

from db import (
    PetNotFoundError,
    add_event,
    get_pet,
    put_pet,
    reset_pet,
)
from models import (
    ACHIEVEMENT_CATALOG,
    PetEvent,
    PetState,
    get_next_stage,
)

# Structured logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Configuration
PET_ID = os.environ.get("PET_ID", "tamagotchi-1")
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN")
PET_TABLE_NAME = os.environ.get("PET_TABLE_NAME")

# AWS clients
sns = boto3.client("sns")
dynamodb = boto3.resource("dynamodb")
table = dynamodb.Table(PET_TABLE_NAME)


def evolve_stage_handler(event: dict, context) -> dict:
    """
    Handle stage evolution.
    Called by Step Functions when pet reaches evolution threshold.
    """
    request_id = context.aws_request_id if context else "local"
    pet_id = event.get("pet_id", PET_ID)

    logger.info(
        "Evolve stage started", extra={"request_id": request_id, "pet_id": pet_id}
    )

    try:
        pet = get_pet(pet_id)
        expected_version = pet.version

        # Determine next stage
        next_stage = get_next_stage(pet.stage)
        if not next_stage:
            logger.info(
                "Already at max stage", extra={"pet_id": pet_id, "stage": pet.stage}
            )
            return {"status": "no_evolution", "stage": pet.stage}

        old_stage = pet.stage
        pet.stage = next_stage
        pet.version += 1

        # Save with retry
        pet = put_pet(pet, expected_version)

        # Add evolution event
        evolve_event = PetEvent.create(
            "evolved",
            f"Evolved to {next_stage}! 🎉",
            {"old_stage": old_stage, "new_stage": next_stage},
        )
        add_event(pet_id, evolve_event, pet.version - 1)

        # Send notification
        send_lifecycle_notification(
            f"🎉 {pet.name} evolved from {old_stage} to {next_stage}!",
            "evolution",
            pet,
        )

        logger.info(
            "Evolve stage completed",
            extra={
                "request_id": request_id,
                "pet_id": pet_id,
                "old_stage": old_stage,
                "new_stage": next_stage,
            },
        )

        return {"status": "evolved", "old_stage": old_stage, "new_stage": next_stage}

    except PetNotFoundError:
        logger.error("Pet not found for evolution", extra={"pet_id": pet_id})
        return {"status": "error", "reason": "pet_not_found"}
    except Exception as e:
        logger.exception("Evolve stage failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def check_milestones_handler(event: dict, context) -> dict:
    """
    Check and unlock milestone achievements.
    Called after evolution or on significant events.
    """
    request_id = context.aws_request_id if context else "local"
    pet_id = event.get("pet_id", PET_ID)

    logger.info(
        "Check milestones started", extra={"request_id": request_id, "pet_id": pet_id}
    )

    try:
        pet = get_pet(pet_id)
        expected_version = pet.version

        new_achievements = []

        # Check all achievements
        current_achievements = set(pet.achievements)
        for ach in ACHIEVEMENT_CATALOG:
            if ach["id"] in current_achievements:
                continue

            if evaluate_condition(ach["condition"], pet):
                new_achievements.append(ach["id"])
                pet.achievements.append(ach["id"])
                logger.info(
                    "Milestone achievement unlocked",
                    extra={
                        "pet_id": pet_id,
                        "achievement": ach["id"],
                    },
                )

        if new_achievements:
            pet.version += 1
            pet = put_pet(pet, expected_version)

            # Add achievement events
            for ach_id in new_achievements:
                ach = next(a for a in ACHIEVEMENT_CATALOG if a["id"] == ach_id)
                ach_event = PetEvent.create(
                    "achievement_unlocked",
                    f"Achievement unlocked: {ach['name']} {ach['icon']}",
                    {"achievement_id": ach_id},
                )
                add_event(pet_id, ach_event, pet.version - 1)

                # Send notification
                send_lifecycle_notification(
                    f"🏆 Achievement unlocked: {ach['name']} {ach['icon']}",
                    "achievement",
                    pet,
                    {"achievement": ach},
                )

        logger.info(
            "Check milestones completed",
            extra={
                "request_id": request_id,
                "pet_id": pet_id,
                "new_achievements": new_achievements,
            },
        )

        return {"status": "checked", "new_achievements": new_achievements}

    except Exception as e:
        logger.exception("Check milestones failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def handle_death_handler(event: dict, context) -> dict:
    """
    Handle pet death.
    Called by Step Functions when health reaches 0.
    """
    request_id = context.aws_request_id if context else "local"
    pet_id = event.get("pet_id", PET_ID)

    logger.info(
        "Handle death started", extra={"request_id": request_id, "pet_id": pet_id}
    )

    try:
        pet = get_pet(pet_id)
        expected_version = pet.version

        if not pet.is_alive:
            logger.info("Already dead", extra={"pet_id": pet_id})
            return {"status": "already_dead"}

        # Mark dead
        pet.is_alive = False
        pet.health = 0
        pet.version += 1

        pet = put_pet(pet, expected_version)

        # Add death event
        death_event = PetEvent.create(
            "died",
            f"{pet.name} has passed away 💀",
            {"age_ticks": pet.age_ticks, "stage": pet.stage},
        )
        add_event(pet_id, death_event, pet.version - 1)

        # Send notification
        send_lifecycle_notification(
            f"💀 {pet.name} has passed away after {pet.age_ticks * 15} minutes of life.",
            "death",
            pet,
        )

        logger.info(
            "Handle death completed",
            extra={
                "request_id": request_id,
                "pet_id": pet_id,
            },
        )

        return {"status": "dead", "age_ticks": pet.age_ticks}

    except Exception as e:
        logger.exception("Handle death failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def handle_revival_handler(event: dict, context) -> dict:
    """
    Handle pet revival.
    Resets pet to egg stage while preserving achievements and revival count.
    """
    request_id = context.aws_request_id if context else "local"
    pet_id = event.get("pet_id", PET_ID)

    logger.info(
        "Handle revival started", extra={"request_id": request_id, "pet_id": pet_id}
    )

    try:
        # Get current pet for name and achievements
        try:
            old_pet = get_pet(pet_id)
            pet_name = old_pet.name
            achievements = old_pet.achievements
            revival_count = old_pet.revival_count + 1
        except PetNotFoundError:
            pet_name = "Tamagotchi"
            achievements = []
            revival_count = 1

        # Reset to egg
        pet = reset_pet(pet_id, pet_name, preserve_achievements=True)
        pet.achievements = achievements
        pet.revival_count = revival_count

        # Add revival event - use pet.version (not pet.version - 1) because reset_pet writes version=1
        revive_event = PetEvent.create(
            "revived", f"{pet_name} was revived! 🔥", {"revival_count": revival_count}
        )
        add_event(pet_id, revive_event, pet.version)

        # Check for Phoenix/Immortal achievements
        new_achievements = []
        for ach in ACHIEVEMENT_CATALOG:
            if (
                ach["id"] in ("phoenix", "immortal")
                and ach["id"] not in pet.achievements
            ):
                if evaluate_condition(ach["condition"], pet):
                    new_achievements.append(ach["id"])
                    pet.achievements.append(ach["id"])

        if new_achievements:
            expected_version = pet.version
            pet.version += 1
            # Update in DB with optimistic locking
            pet = put_pet(pet, expected_version)

            for ach_id in new_achievements:
                ach = next(a for a in ACHIEVEMENT_CATALOG if a["id"] == ach_id)
                ach_event = PetEvent.create(
                    "achievement_unlocked",
                    f"Achievement unlocked: {ach['name']} {ach['icon']}",
                    {"achievement_id": ach_id},
                )
                # Use pet.version (not -1) because put_pet just wrote the new version
                add_event(pet_id, ach_event, pet.version)

        # Send notification
        send_lifecycle_notification(
            f"🔥 {pet_name} has been revived! This is revival #{revival_count}.",
            "revival",
            pet,
            {"revival_count": revival_count},
        )

        logger.info(
            "Handle revival completed",
            extra={
                "request_id": request_id,
                "pet_id": pet_id,
                "revival_count": revival_count,
            },
        )

        return {
            "status": "revived",
            "revival_count": revival_count,
            "new_achievements": new_achievements,
        }

    except Exception as e:
        logger.exception("Handle revival failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def evaluate_condition(condition: str, pet: PetState) -> bool:
    """Safely evaluate achievement condition."""
    try:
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
        return eval(condition, {"__builtins__": {}}, namespace)
    except Exception:
        return False


def send_lifecycle_notification(
    message: str,
    notification_type: str,
    pet: PetState,
    extra: dict = None,
) -> None:
    """Send notification via SNS."""
    if not ALERT_TOPIC_ARN:
        return

    try:
        subject = f"Tamagotchi: {notification_type.title()}"
        full_message = f"{message}\n\nPet: {pet.name}\nStage: {pet.stage}\nAge: {pet.age_ticks * 15} minutes"
        if extra:
            full_message += f"\nDetails: {json.dumps(extra)}"

        sns.publish(
            TopicArn=ALERT_TOPIC_ARN,
            Subject=subject,
            Message=full_message,
        )
        logger.info(
            "Lifecycle notification sent",
            extra={
                "type": notification_type,
                "pet_id": pet.pet_id,
            },
        )
    except ClientError as e:
        logger.error("Failed to send SNS notification", extra={"error": str(e)})
    except Exception:
        logger.exception("Unexpected error sending notification")
