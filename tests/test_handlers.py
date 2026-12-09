"""Small regression tests for user-facing copy."""

from openvence.handlers.commands import HELP_TEXT, START_TEXT
from openvence.handlers.intake import GROUP_USAGE, PRIVATE_ACK


def test_start_and_help_are_not_empty() -> None:
    assert "Openvence" in START_TEXT
    assert "/check" in HELP_TEXT


def test_intake_messages_set_correct_expectations() -> None:
    assert "разработке" in PRIVATE_ACK
    assert "/check" in GROUP_USAGE
