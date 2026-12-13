"""Basic Telegram commands."""

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="commands")

START_TEXT = (
    "Привет! Я Openvence — помощник по проверке утверждений и поиску доказательств.\n\n"
    "Пришли текст или публичную ссылку в личном чате — я найду материалы и "
    "попробую сопоставить утверждения с источниками. Если доказательств недостаточно, "
    "я прямо об этом скажу."
)

HELP_TEXT = (
    "Как пользоваться Openvence\n\n"
    "• В личном чате отправь текст или публичную ссылку.\n"
    "• В группе ответь командой /check на конкретное сообщение.\n\n"
    "Я ищу открытые источники и анализирую найденные материалы. "
    "Вердикт не будет вынесен, если подтверждающих данных недостаточно."
)


@router.message(Command("start"))
async def start_handler(message: Message) -> None:
    """Welcome a user to the bot."""
    await message.answer(START_TEXT)


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    """Explain how to use the MVP."""
    await message.answer(HELP_TEXT)
