"""
Unit tests for notifier.py - SNS and Slack notifications.
"""

import json
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

from notifier import (
    build_message,
    get_transition_message,
    handler,
    send_slack,
    send_sns,
    send_transition_alert,
)


class TestBuildMessage:
    """Tests for build_message function."""

    def test_build_basic_message(self):
        message = build_message("Test Title", "Test message", None, None)

        assert "*Test Title*" in message
        assert "Test message" in message

    def test_build_message_with_pet_state(self):
        pet_state = {
            "name": "Fluffy",
            "stage": "teen",
            "hunger": 80,
            "happiness": 70,
            "health": 90,
        }

        message = build_message("Title", "Message", pet_state, None)

        assert "Fluffy" in message
        assert "teen" in message
        assert "80%" in message
        assert "70%" in message
        assert "90%" in message

    def test_build_message_with_sick_pet(self):
        pet_state = {
            "name": "Fluffy",
            "stage": "baby",
            "hunger": 50,
            "happiness": 50,
            "health": 50,
            "is_sick": True,
            "illness_type": "syntax_flu",
        }

        message = build_message("Title", "Message", pet_state, None)

        assert "Sick" in message
        assert "syntax_flu" in message

    def test_build_message_with_dead_pet(self):
        pet_state = {
            "name": "Fluffy",
            "stage": "adult",
            "is_alive": False,
        }

        message = build_message("Title", "Message", pet_state, None)

        assert "Deceased" in message

    def test_build_message_with_details(self):
        details = {"key": "value", "number": 42}
        message = build_message("Title", "Message", None, details)

        assert "key" in message
        assert "value" in message
        assert "42" in message


class TestSendSns:
    """Tests for send_sns function."""

    def test_send_sns_success(self):
        with (
            patch("notifier.sns") as mock_sns,
            patch("notifier.ALERT_TOPIC_ARN", "arn:aws:sns:...:test"),
        ):
            result = send_sns("Test Subject", "Test message")

        assert result is True
        mock_sns.publish.assert_called_once_with(
            TopicArn="arn:aws:sns:...:test",
            Subject="Test Subject",
            Message="Test message",
        )

    def test_send_sns_truncates_long_subject(self):
        long_subject = "A" * 150

        with (
            patch("notifier.sns") as mock_sns,
            patch("notifier.ALERT_TOPIC_ARN", "arn:..."),
        ):
            send_sns(long_subject, "Message")

        call_args = mock_sns.publish.call_args
        assert len(call_args.kwargs["Subject"]) <= 100

    def test_send_sns_handles_error(self):
        with (
            patch("notifier.sns") as mock_sns,
            patch("notifier.ALERT_TOPIC_ARN", "arn:..."),
        ):
            mock_sns.publish.side_effect = ClientError(
                {"Error": {"Code": "NotFound"}}, "Publish"
            )

            result = send_sns("Subject", "Message")

        assert result is False

    def test_send_sns_returns_false_when_no_topic(self):
        with patch("notifier.sns") as mock_sns, patch("notifier.ALERT_TOPIC_ARN", ""):
            result = send_sns("Subject", "Message")

        assert result is False
        mock_sns.publish.assert_not_called()


class TestSendSlack:
    """Tests for send_slack function."""

    def test_send_slack_success(self):
        with (
            patch("notifier.urllib.request.urlopen") as mock_urlopen,
            patch("notifier.SLACK_WEBHOOK_URL", "https://hooks.slack.com/test"),
        ):
            mock_response = MagicMock()
            mock_response.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_response

            result = send_slack("Title", "Message", "info", None, None)

        assert result is True
        mock_urlopen.assert_called_once()

    def test_send_slack_failure_status(self):
        with (
            patch("notifier.urllib.request.urlopen") as mock_urlopen,
            patch("notifier.SLACK_WEBHOOK_URL", "https://hooks.slack.com/test"),
        ):
            mock_response = MagicMock()
            mock_response.status = 500
            mock_urlopen.return_value.__enter__.return_value = mock_response

            result = send_slack("Title", "Message", "info", None, None)

        assert result is False

    def test_send_slack_exception_handled(self):
        with (
            patch("notifier.urllib.request.urlopen") as mock_urlopen,
            patch("notifier.SLACK_WEBHOOK_URL", "https://hooks.slack.com/test"),
        ):
            mock_urlopen.side_effect = Exception("Network error")

            result = send_slack("Title", "Message", "info", None, None)

        assert result is False

    def test_send_slack_returns_false_when_no_webhook(self):
        with (
            patch("notifier.urllib.request.urlopen") as mock_urlopen,
            patch("notifier.SLACK_WEBHOOK_URL", ""),
        ):
            result = send_slack("Title", "Message", "info", None, None)

        assert result is False
        mock_urlopen.assert_not_called()

    def test_send_slack_payload_structure(self):
        pet_state = {
            "name": "Fluffy",
            "stage": "teen",
            "hunger": 80,
            "happiness": 70,
            "health": 90,
        }

        with (
            patch("notifier.urllib.request.urlopen") as mock_urlopen,
            patch("notifier.SLACK_WEBHOOK_URL", "https://hooks.slack.com/test"),
        ):
            mock_response = MagicMock()
            mock_response.status = 200
            mock_urlopen.return_value.__enter__.return_value = mock_response

            send_slack("Test", "Message", "achievement", pet_state, {"detail": "value"})

        # Check the request data
        call_args = mock_urlopen.call_args
        request = call_args[0][0]
        assert request.get_method() == "POST"
        data = json.loads(request.data.decode("utf-8"))
        assert "attachments" in data
        assert len(data["attachments"]) == 1
        attachment = data["attachments"][0]
        assert attachment["title"] == "Test"
        assert attachment["color"] == "#F1C40F"  # Achievement gold
        # Pet name should be in fields
        field_values = [f["value"] for f in attachment["fields"]]
        assert "Fluffy" in field_values


class TestSendTransitionAlert:
    """Tests for send_transition_alert function."""

    def test_sends_sickness_alert(self):
        pet = {"name": "Fluffy", "stage": "baby"}

        with patch("notifier.handler") as mock_handler:
            send_transition_alert("sickness", pet, None, "syntax_flu")

        mock_handler.assert_called_once()
        event = mock_handler.call_args[0][0]
        assert event["type"] == "warning"
        assert "sickness" in event["title"].lower()
        assert "syntax_flu" in event["message"]

    def test_sends_evolution_alert(self):
        pet = {"name": "Fluffy"}

        with patch("notifier.handler") as mock_handler:
            send_transition_alert("evolution", pet, "baby", "teen")

        event = mock_handler.call_args[0][0]
        assert event["type"] == "info"
        assert "evolution" in event["title"].lower()
        assert "baby" in event["message"]
        assert "teen" in event["message"]

    def test_sends_death_alert(self):
        pet = {"name": "Fluffy"}

        with patch("notifier.handler") as mock_handler:
            send_transition_alert("death", pet)

        event = mock_handler.call_args[0][0]
        assert event["type"] == "warning"
        assert "death" in event["title"].lower()
        assert "passed away" in event["message"]


class TestGetTransitionMessage:
    """Tests for get_transition_message function."""

    def test_sickness_message(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("sickness", pet, None, "syntax_flu")
        assert "Fluffy" in msg
        assert "syntax_flu" in msg
        assert "ill" in msg.lower()

    def test_recovery_message(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("recovery", pet, None, None)
        assert "recovered" in msg.lower()

    def test_evolution_message(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("evolution", pet, "baby", "teen")
        assert "evolved" in msg.lower()
        assert "baby" in msg
        assert "teen" in msg

    def test_critical_hunger_message(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("critical_hunger", pet, None, 20)
        assert "hunger" in msg.lower()
        assert "20" in msg
        assert "critical" in msg.lower()

    def test_achievement_message(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("achievement", pet, None, "First Meal 🍽️")
        assert "achievement" in msg.lower()
        assert "First Meal" in msg

    def test_unknown_type_fallback(self):
        pet = {"name": "Fluffy"}
        msg = get_transition_message("unknown_type", pet, None, "value")
        assert "Fluffy" in msg
        assert "unknown_type" in msg


class TestMainHandler:
    """Tests for main notifier handler."""

    def test_handler_sends_both_sns_and_slack(self):
        event = {
            "type": "info",
            "title": "Test",
            "message": "Test message",
            "pet_state": {"name": "Fluffy", "stage": "teen"},
        }

        with (
            patch("notifier.send_sns", return_value=True) as mock_sns,
            patch("notifier.send_slack", return_value=True) as mock_slack,
            patch("notifier.ALERT_TOPIC_ARN", "arn:..."),
            patch("notifier.SLACK_WEBHOOK_URL", "https://hooks.slack.com/test"),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["status"] == "success"
        assert result["sns_sent"] is True
        assert result["slack_sent"] is True
        mock_sns.assert_called_once()
        mock_slack.assert_called_once()

    def test_handler_handles_errors(self):
        event = {"type": "info", "title": "Test", "message": "Test"}

        with (
            patch("notifier.send_sns", side_effect=Exception("Error")),
            patch("notifier.send_slack", return_value=True),
            patch.dict(
                "os.environ",
                {
                    "ALERT_TOPIC_ARN": "arn:...",
                    "SLACK_WEBHOOK_URL": "https://hooks.slack.com/test",
                },
            ),
        ):
            result = handler(event, MagicMock(aws_request_id="test"))

        assert result["status"] == "error"
