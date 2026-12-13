"""Explicit text intake for private chats and group replies."""

import logging
from collections.abc import Awaitable, Callable

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

from openvence.application.research import ResearchReport, ResearchService, format_report

GROUP_USAGE = "В группе ответь командой /check на конкретное сообщение."


def create_intake_router(
    research_service: ResearchService,
    report_formatter: Callable[[ResearchReport], Awaitable[str]] | None = None,
) -> Router:
    """Create intake handlers bound to the configured research service."""
    router = Router(name="intake")

    async def run_check(
        message: Message,
        submitted_text: str,
        source_message: Message | None = None,
    ) -> None:
        try:
            source_message_at = None
            source_message_date_basis = None
            if source_message is not None:
                forward_origin = source_message.forward_origin
                if forward_origin is not None:
                    source_message_at = forward_origin.date
                    source_message_date_basis = "telegram_forward_origin"
                elif source_message is not message:
                    source_message_at = source_message.date
                    source_message_date_basis = "telegram_message_date"
            if source_message_at is not None:
                report = await research_service.check(
                    submitted_text,
                    source_message_at=source_message_at,
                    source_message_date_basis=source_message_date_basis,
                )
            else:
                report = await research_service.check(submitted_text)
            rendered = (
                await report_formatter(report)
                if report_formatter
                else format_report(report)
            )
        except ValueError as exc:
            await message.answer(str(exc))
            return
        except Exception as exc:
            logging.getLogger(__name__).warning(
                "Check request failed (%s)", type(exc).__name__
            )
            await message.answer(
                "Не удалось завершить проверку из-за временной технической ошибки. "
                "Попробуй ещё раз позже."
            )
            return
        await message.answer(
            rendered,
            disable_web_page_preview=True,
            parse_mode=ParseMode.HTML if report_formatter else None,
        )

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
        await run_check(message, target_text, message.reply_to_message)

    @router.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
    async def private_text_handler(message: Message) -> None:
        """Check ordinary text explicitly sent to the bot in a private chat."""
        if message.text:
            await run_check(message, message.text, message)

    return router
