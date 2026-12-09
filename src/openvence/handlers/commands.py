"""Basic Telegram commands."""

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="commands")

START_TEXT = (
    "Привет! Я Openvence — помощник по проверке утверждений и поиску доказательств.\n\n"
    "Пока я нахожусь в разработке: уже могу принимать сообщения, "
    "а исследовательский модуль появится на следующем этапе."
)

HELP_TEXT = (
    "Как пользоваться Openvence\n\n"
    "• В личном чате отправь текст, который хочешь проверить.\n"
    "• В группе ответь на сообщение командой /check.\n\n"
    "Пока доступен только технический прототип — без фактчекинга."
)


@router.message(Command("start"))
async def start_handler(message: Message) -> None:
    """Welcome a user to the bot."""
    await message.answer(START_TEXT)


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    """Explain the current prototype capabilities."""
    await message.answer(HELP_TEXT)
