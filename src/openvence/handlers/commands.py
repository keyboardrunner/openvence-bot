"""Basic Telegram commands."""

from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="commands")

START_TEXT = (
    "<b>Openvence — бот для проверки фактов.</b>\n\n"
    "<b>Быстрый фактчекинг прямо в общем чате</b>\n\n"
    "Добавь Openvence в групповой чат, чтобы проверять новости, утверждения и ссылки "
    "прямо в обсуждении.\n\n"
    "Бот найдёт источники, проанализирует информацию и покажет, что подтверждается "
    "доказательствами, а что вызывает сомнения.\n\n"
    "<b>Меньше мнений. Больше доказательств.</b>"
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
    await message.answer(START_TEXT, parse_mode=ParseMode.HTML)


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    """Explain how to use the MVP."""
    await message.answer(HELP_TEXT)
