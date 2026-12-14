"""Basic Telegram commands."""

from aiogram.enums import ParseMode
from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="commands")

START_TEXT = (
    "<b>Openvence — бот для проверки фактов.</b>\n\n"
    "<b>Быстрый фактчекинг прямо в общем чате</b>\n\n"
    "Добавь Openvence в групповой чат, чтобы проверять новости, утверждения, "
    "тексты и ссылки прямо в обсуждении.\n\n"
    "Бот найдёт источники, проанализирует информацию и покажет, что подтверждается "
    "доказательствами, а что вызывает сомнения.\n\n"
    "<b>Меньше мнений. Больше доказательств.</b>"
)

HELP_TEXT = (
    "<b>Как пользоваться Openvence?</b>\n\n"
    "Добавь Openvence в группу. Чтобы проверить новость, утверждение или ссылку, "
    "ответь командой /check на сообщение, которое хочешь проверить.\n\n"
    "<b>Как добавить бота?</b>\n\n"
    "Открой профиль Openvence, нажми «Добавить в группу» и выбери нужный чат. "
    "Убедись, что у бота есть разрешение читать сообщения.\n\n"
    "<b>Что ты получишь?</b>\n\n"
    "Я найду источники, сопоставлю информацию и подготовлю отчёт с выводами и "
    "ссылками на доказательства. Если данных недостаточно, честно об этом сообщу.\n\n"
    "<b>Команды</b>\n\n"
    "/start — информация об Openvence.\n"
    "/help — эта инструкция.\n"
    "/check — проверить сообщение в ответ на него."
)


@router.message(Command("start"))
async def start_handler(message: Message) -> None:
    """Welcome a user to the bot."""
    await message.answer(START_TEXT, parse_mode=ParseMode.HTML)


@router.message(Command("help"))
async def help_handler(message: Message) -> None:
    """Explain how to use the MVP."""
    await message.answer(HELP_TEXT, parse_mode=ParseMode.HTML)
