"""
Notification handler for SNS and Slack webhook alerts.

Invoked directly or via Step Functions for sending alerts
on state transitions (sickness, critical stats, death, etc.).
"""

import json
import logging
import os
import urllib.request

import boto3
from botocore.exceptions import ClientError

from models import DecimalEncoder

# Structured logging
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

# Configuration
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN")
SLACK_WEBHOOK_URL = os.environ.get("SLACK_WEBHOOK_URL")

# AWS clients
sns = boto3.client("sns")


def handler(event: dict, context) -> dict:
    """
    Main notifier handler.
    Can be invoked directly or via Step Functions.

    Event format:
    {
        "type": "alert|info|warning",
        "title": "Alert title",
        "message": "Alert message",
        "pet_state": {...},  # optional
        "details": {...}     # optional
    }
    """
    request_id = context.aws_request_id if context else "local"
    logger.info("Notifier invoked", extra={"request_id": request_id, "event": event})

    try:
        notification_type = event.get("type", "info")
        title = event.get("title", "Tamagotchi Notification")
        message = event.get("message", "")
        pet_state = event.get("pet_state")
        details = event.get("details")

        # Build full message
        full_message = build_message(title, message, pet_state, details)

        # Send via SNS
        sns_sent = False
        if ALERT_TOPIC_ARN:
            sns_sent = send_sns(title, full_message)

        # Send via Slack
        slack_sent = False
        if SLACK_WEBHOOK_URL:
            slack_sent = send_slack(
                title, full_message, notification_type, pet_state, details
            )

        logger.info(
            "Notifier completed",
            extra={
                "request_id": request_id,
                "sns_sent": sns_sent,
                "slack_sent": slack_sent,
            },
        )

        return {
            "status": "success",
            "sns_sent": sns_sent,
            "slack_sent": slack_sent,
        }

    except Exception as e:
        logger.exception("Notifier failed", extra={"request_id": request_id})
        return {"status": "error", "reason": str(e)}


def build_message(
    title: str,
    message: str,
    pet_state: dict = None,
    details: dict = None,
) -> str:
    """Build formatted notification message."""
    lines = [f"*{title}*", "", message]

    if pet_state:
        lines.extend(
            [
                "",
                f"*Pet:* {pet_state.get('name', 'Unknown')}",
                f"*Stage:* {pet_state.get('stage', 'unknown')}",
                f"*Stats:* Hunger {pet_state.get('hunger', 0)}% | Happiness {pet_state.get('happiness', 0)}% | Health {pet_state.get('health', 0)}%",
            ]
        )
        if pet_state.get("is_sick"):
            lines.append(
                f"*Status:* 🤒 Sick ({pet_state.get('illness_type', 'unknown')})"
            )
        elif not pet_state.get("is_alive"):
            lines.append("*Status:* 💀 Deceased")

    if details:
        lines.extend(["", f"*Details:* ```{json.dumps(details, indent=2, cls=DecimalEncoder)}```"])

    return "\n".join(lines)


def send_sns(subject: str, message: str) -> bool:
    """Send notification via SNS."""
    if not ALERT_TOPIC_ARN:
        return False
    try:
        sns.publish(
            TopicArn=ALERT_TOPIC_ARN,
            Subject=subject[:100],  # SNS subject max 100 chars
            Message=message,
        )
        logger.info("SNS notification sent")
        return True
    except ClientError as e:
        logger.error("Failed to send SNS", extra={"error": str(e)})
        return False


def send_slack(
    title: str,
    message: str,
    notification_type: str,
    pet_state: dict = None,
    details: dict = None,
) -> bool:
    """Send notification via Slack Incoming Webhook."""
    if not SLACK_WEBHOOK_URL:
        return False

    # Color coding by type
    colors = {
        "alert": "#FF0000",  # Red
        "warning": "#FFA500",  # Orange
        "info": "#36A64F",  # Green
        "evolution": "#9B59B6",  # Purple
        "achievement": "#F1C40F",  # Gold
        "death": "#000000",  # Black
        "revival": "#E74C3C",  # Red
    }
    color = colors.get(notification_type, "#36A64F")

    # Build Slack payload
    fields = []
    if pet_state:
        fields.extend(
            [
                {
                    "title": "Pet",
                    "value": pet_state.get("name", "Unknown"),
                    "short": True,
                },
                {
                    "title": "Stage",
                    "value": pet_state.get("stage", "unknown"),
                    "short": True,
                },
                {
                    "title": "Hunger",
                    "value": f"{pet_state.get('hunger', 0)}%",
                    "short": True,
                },
                {
                    "title": "Happiness",
                    "value": f"{pet_state.get('happiness', 0)}%",
                    "short": True,
                },
                {
                    "title": "Health",
                    "value": f"{pet_state.get('health', 0)}%",
                    "short": True,
                },
            ]
        )
        if pet_state.get("is_sick"):
            fields.append(
                {
                    "title": "Status",
                    "value": f"🤒 Sick ({pet_state.get('illness_type')})",
                    "short": True,
                }
            )
        elif not pet_state.get("is_alive"):
            fields.append({"title": "Status", "value": "💀 Deceased", "short": True})

    payload = {
        "attachments": [
            {
                "color": color,
                "title": title,
                "text": message,
                "fields": fields,
                "footer": "Tamagotchi Monitor",
                "ts": int(__import__("time").time()),
            }
        ]
    }

    if details:
        payload["attachments"][0]["text"] += (
            f"\n\n*Details:*\n```{json.dumps(details, indent=2, cls=DecimalEncoder)}```"
        )

    try:
        data = json.dumps(payload, cls=DecimalEncoder).encode("utf-8")
        req = urllib.request.Request(
            SLACK_WEBHOOK_URL,
            data=data,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            if response.status == 200:
                logger.info("Slack notification sent")
                return True
            else:
                logger.error(
                    "Slack webhook returned error", extra={"status": response.status}
                )
                return False
    except Exception as e:
        logger.error("Failed to send Slack notification", extra={"error": str(e)})
        return False


def send_transition_alert(
    transition_type: str,
    pet: dict,
    old_value: any = None,
    new_value: any = None,
) -> dict:
    """
    Convenience function for sending transition alerts.
    Used by tick.py and interact.py for state changes.
    """
    warning_types = (
        "sickness",
        "critical",
        "critical_hunger",
        "critical_happiness",
        "death",
    )
    event = {
        "type": "warning" if transition_type in warning_types else "info",
        "title": f"Tamagotchi: {transition_type.title()}",
        "message": get_transition_message(transition_type, pet, old_value, new_value),
        "pet_state": pet,
        "details": {
            "transition": transition_type,
            "old_value": old_value,
            "new_value": new_value,
        },
    }
    return handler(event, None)


def get_transition_message(
    transition_type: str,
    pet: dict,
    old_value: any,
    new_value: any,
) -> str:
    """Get human-readable message for transition."""
    name = pet.get("name", "Your pet")

    messages = {
        "sickness": f"🤒 {name} has fallen ill with {new_value}!",
        "recovery": f"💊 {name} has recovered!",
        "evolution": f"🎉 {name} evolved from {old_value} to {new_value}!",
        "critical_hunger": f"⚠️ {name}'s hunger is critically low ({new_value}%)!",
        "critical_happiness": f"⚠️ {name}'s happiness is critically low ({new_value}%)!",
        "death": f"💀 {name} has passed away...",
        "revival": f"🔥 {name} has been revived!",
        "achievement": f"🏆 Achievement unlocked: {new_value}!",
    }

    return messages.get(transition_type, f"{name}: {transition_type}")
