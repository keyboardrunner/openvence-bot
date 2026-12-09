"""Explicit text intake for private chats and group replies."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

router = Router(name="intake")

PRIVATE_ACK = (
    "Получил сообщение. Сейчас я умею только принимать текст — "
    "проверка утверждений и поиск источников ещё в разработке."
)
GROUP_REPLY_ACK = (
    "Получил сообщение для проверки. Исследовательский модуль пока в разработке."
)
GROUP_USAGE = "В группе ответь командой /check на конкретное сообщение."


@router.message(Command("check"))
async def check_reply_handler(message: Message) -> None:
    """Accept only the message explicitly selected with /check in a group."""
    if message.chat.type == "private":
        text = message.text or ""
        payload = text.partition(" ")[2].strip()
        if payload:
            await message.answer(PRIVATE_ACK)
            return
        await message.answer("Отправь /check текст или ответь /check на сообщение.")
        return

    if message.reply_to_message is None:
        await message.answer(GROUP_USAGE)
        return

    await message.answer(GROUP_REPLY_ACK)


@router.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
async def private_text_handler(message: Message) -> None:
    """Acknowledge ordinary text sent directly to the bot."""
    await message.answer(PRIVATE_ACK)
