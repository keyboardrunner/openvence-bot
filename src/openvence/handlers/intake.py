"""Explicit text intake for private chats and group replies."""

from collections.abc import Awaitable, Callable

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.enums import ParseMode\nfrom aiogram.types import Message

from openvence.application.research import ResearchReport, ResearchService, format_report

GROUP_USAGE = "В группе ответь командой /check на конкретное сообщение."


def create_intake_router(
    research_service: ResearchService,
    report_formatter: Callable[[ResearchReport], Awaitable[str]] | None = None,
) -> Router:
    """Create intake handlers bound to the configured research service."""
    router = Router(name="intake")

    async def run_check(message: Message, submitted_text: str) -> None:
        try:
            report = await research_service.check(submitted_text)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        rendered = await report_formatter(report) if report_formatter else format_report(report)
        await message.answer(\n            rendered,\n            disable_web_page_preview=True,\n            parse_mode=ParseMode.HTML if report_formatter else None,\n        )

    @router.message(Command("check"))
    async def check_reply_handler(message: Message) -> None:
        """Check only explicit text or the message selected by a reply."""
        if message.chat.type == "private":
            command_text = message.text or ""
            payload = command_text.partition(" ")[2].strip()
            if payload:
                await run_check(message, payload)
                return
            await message.answer("Отправь /check текст или пришли текст обычным сообщением.")
            return

        if message.reply_to_message is None:
            await message.answer(GROUP_USAGE)
            return
        target_text = message.reply_to_message.text or message.reply_to_message.caption or ""
        if not target_text.strip():
            await message.answer("В выбранном сообщении нет текста для проверки.")
            return
        await run_check(message, target_text)

    @router.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
    async def private_text_handler(message: Message) -> None:
        """Check ordinary text explicitly sent to the bot in a private chat."""
        if message.text:
            await run_check(message, message.text)

    return router
