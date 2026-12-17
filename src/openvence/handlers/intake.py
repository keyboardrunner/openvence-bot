"""Explicit group-reply intake."""

import logging
from collections.abc import Awaitable, Callable

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message

from openvence.application.ai_report import format_ai_report
from openvence.application.research import ResearchReport, ResearchService

GROUP_USAGE = "В группе ответь командой /check на конкретное сообщение."
PRIVATE_USAGE = (
    "Совсем скоро Openvence сможет проводить глубокую проверку фактов и в личном чате. "
    "А пока присоединяй бота к группе и проверяй сообщения прямо в обсуждениях."
)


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
            if report_formatter is not None:
                rendered = await report_formatter(report)
            else:
                rendered = await format_ai_report(report, None)
        except ValueError as exc:
            await message.answer(str(exc))
            return
        except Exception as exc:
            logging.getLogger(__name__).warning("Check request failed (%s)", type(exc).__name__)
            await message.answer(
                "Не удалось завершить проверку из-за временной технической ошибки. "
                "Попробуй ещё раз позже."
            )
            return
        await message.answer(
            rendered,
            disable_web_page_preview=True,
            parse_mode=ParseMode.HTML,
        )

    @router.message(Command("check"))
    async def check_reply_handler(message: Message) -> None:
        """Check only the message explicitly selected by a group reply."""
        reply_related_fields = sorted(
            field
            for field in message.model_fields_set
            if "reply" in field or "quote" in field or "thread" in field
        )
        logging.getLogger(__name__).info(
            "Received /check: chat_type=%s message_id=%s reply_to_message_id=%s "
            "reply_related_fields=%s",
            message.chat.type,
            message.message_id,
            message.reply_to_message.message_id if message.reply_to_message else None,
            reply_related_fields,
        )
        if message.chat.type == "private":
            await message.answer(PRIVATE_USAGE)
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
    async def private_message_placeholder(message: Message) -> None:
        """Explain that private-message functionality is not available yet."""
        await message.answer(PRIVATE_USAGE)

    return router
