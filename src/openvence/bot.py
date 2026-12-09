"""Telegram bot application factory and polling entry point."""

import asyncio
import logging

from aiogram import Bot, Dispatcher

from openvence.config import get_settings
from openvence.handlers import commands, intake


def create_dispatcher() -> Dispatcher:
    """Create and configure the Telegram dispatcher."""
    dispatcher = Dispatcher()
    dispatcher.include_router(commands.router)
    dispatcher.include_router(intake.router)
    return dispatcher


async def main() -> None:
    """Start long polling."""
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    bot = Bot(token=settings.telegram_bot_token.get_secret_value())
    dispatcher = create_dispatcher()
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
