"""Telegram bot application factory and polling entry point."""

import asyncio
import logging

from aiogram import Bot, Dispatcher

from openvence.application.research import ResearchService
from openvence.config import get_settings
from openvence.handlers import commands
from openvence.handlers.intake import create_intake_router
from openvence.providers.llm.claim_analyzer import PolzaClaimAnalyzer
from openvence.providers.llm.polza import PolzaClient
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
    claim_analyzer = None
    if settings.polza_claim_analysis_enabled and settings.polza_api_key is not None:
        polza_client = PolzaClient(
            api_key=settings.polza_api_key,
            base_url=settings.polza_base_url,
            timeout=settings.polza_timeout_seconds,
        )
        claim_analyzer = PolzaClaimAnalyzer(
            client=polza_client,
            model=settings.polza_fast_model,
        )
    research_service = ResearchService(
        search=search,
        secondary_search=secondary_search,
        tertiary_search=google_news_search,
        quaternary_search=publisher_rss_search,
        max_results=settings.tavily_max_results,
        search_depth=settings.tavily_search_depth,
        page_fetcher=SafePageFetcher(),
        claim_analyzer=claim_analyzer,
    )
    bot = Bot(token=settings.telegram_bot_token.get_secret_value())
    dispatcher = create_dispatcher(research_service)
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
