"""Regression tests for user-facing Telegram copy."""

from openvence.handlers.commands import HELP_TEXT, START_TEXT
from openvence.handlers.intake import GROUP_USAGE, PRIVATE_USAGE


def test_start_and_help_describe_group_fact_checking() -> None:
    assert "Openvence" in START_TEXT
    assert "Быстрый фактчекинг прямо в общем чате" in START_TEXT
    assert "Меньше мнений. Больше доказательств." in START_TEXT
    assert "/check" in HELP_TEXT
    assert "Добавить в группу" in HELP_TEXT
    assert "ссылками на доказательства" in HELP_TEXT
    assert "личном чате" not in HELP_TEXT
    command_lines = [
        line
        for line in HELP_TEXT.splitlines()
        if line.startswith(("/start —", "/help —", "/check —"))
    ]
    assert command_lines == [
        "/start — информация об Openvence.",
        "/help — эта инструкция.",
        "/check — проверить сообщение в ответ на него.",
    ]


def test_group_intake_requires_explicit_reply() -> None:
    assert "/check" in GROUP_USAGE
    assert "конкретное сообщение" in GROUP_USAGE


def test_private_messages_show_placeholder_instead_of_fact_checking() -> None:
    assert "глубокую проверку фактов и в личном чате" in PRIVATE_USAGE
    assert "присоединяй бота к группе" in PRIVATE_USAGE
