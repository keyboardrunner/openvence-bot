"""Telegram bot application factory and polling entry point."""

import asyncio
import logging

from aiogram import Bot, Dispatcher

from openvence.application.research import ResearchService
from openvence.config import get_settings
from openvence.handlers import commands
from openvence.handlers.intake import create_intake_router
from openvence.providers.search.freenewsapi import FreeNewsApiSearch
from openvence.providers.search.google_news import GoogleNewsSearch
from openvence.providers.search.publisher_rss import PublisherRSSSearch
from openvence.providers.search.tavily import TavilyWebSearch
from openvence.providers.web.page_fetcher import SafePageFetcher


def create_dispatcher(research_service: ResearchService | None = None) -> Dispatcher:
    """Create and configure the Telegram dispatcher."""
    dispatcher = Dispatcher()
    dispatcher.include_router(commands.router)
    dispatcher.include_router(create_intake_router(research_service or ResearchService(None)))
    return dispatcher


async def main() -> None:
    """Start long polling."""
    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    search = (
        TavilyWebSearch(api_key=settings.tavily_api_key)
        if settings.tavily_api_key is not None
        else None
    )
    secondary_search = (
        FreeNewsApiSearch(api_key=settings.free_news_api_key)
        if settings.free_news_api_key is not None
        else None
    )
    google_news_search = (
        GoogleNewsSearch(
            language=settings.google_news_language,
            country=settings.google_news_country,
        )
        if settings.google_news_enabled
        else None
    )
    publisher_rss_search = PublisherRSSSearch() if settings.publisher_rss_enabled else None
    research_service = ResearchService(
        search=search,
        secondary_search=secondary_search,
        tertiary_search=google_news_search,
        quaternary_search=publisher_rss_search,
        max_results=settings.tavily_max_results,
        search_depth=settings.tavily_search_depth,
        page_fetcher=SafePageFetcher(),
    )
    bot = Bot(token=settings.telegram_bot_token.get_secret_value())
    dispatcher = create_dispatcher(research_service)
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
