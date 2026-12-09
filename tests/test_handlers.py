"""Regression tests for user-facing Telegram copy."""

from openvence.handlers.commands import HELP_TEXT, START_TEXT
from openvence.handlers.intake import GROUP_USAGE


def test_start_and_help_describe_current_search_only_capability() -> None:
    assert "Openvence" in START_TEXT
    assert "источники" in START_TEXT
    assert "/check" in HELP_TEXT
    assert "не определяю" in HELP_TEXT


def test_group_intake_requires_explicit_reply() -> None:
    assert "/check" in GROUP_USAGE
    assert "конкретное сообщение" in GROUP_USAGE
