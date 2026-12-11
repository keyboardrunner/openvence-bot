"""Tests for the LLM-free search-first research flow."""

import pytest

from openvence.application.research import ResearchService, format_report
from openvence.processing.causal_assessment import (
    CausalFinding,
    CausalPassageAssessment,
    ConfoundingAssessment,
    IdentificationStrategy,
    StudyDesign,
    TemporalOrder,
)
from openvence.processing.evidence import CandidatePassage
from openvence.processing.semantic_assessment import SemanticLabel, SemanticPassageAssessment
from openvence.providers.search.tavily import SearchResult
from openvence.providers.web.page_fetcher import ArticleCitation, PageDocument, PageFetchError


class FakeSearch:
    def __init__(self, results: list[SearchResult]) -> None:
        self.results = results
        self.queries: list[str] = []

    async def search(
        self,
        query: str,
        max_results: int = 5,
        search_depth: str = "basic",
    ) -> list[SearchResult]:
        self.queries.append(query)
        return self.results[:max_results]


@pytest.mark.asyncio
async def test_research_returns_search_leads_without_verdict() -> None:
    search = FakeSearch(
        [SearchResult(title="Public data", url="https://example.org/data", content="A result")]
    )
    report = await ResearchService(search).check("A factual statement")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    rendered = format_report(report)
    assert "предварительная эвристика" in rendered
    assert "вердикт" in rendered.lower()
    assert "https://example.org/data" in rendered


@pytest.mark.asyncio
async def test_research_filters_non_http_source_urls() -> None:
    search = FakeSearch(
        [SearchResult(title="Unsafe", url="javascript:alert(1)", content="Untrusted content")]
    )
    report = await ResearchService(search).check("A statement")
    assert report.status == "no_results"


@pytest.mark.asyncio
async def test_research_uses_bounded_query() -> None:
    search = FakeSearch([])
    report = await ResearchService(search).check("x" * 700)
    assert len(search.queries[0]) == 500
    assert report.query_was_truncated is True
    assert "ограничен первыми 500 символами" in format_report(report)


@pytest.mark.asyncio
async def test_research_without_provider_does_not_fail() -> None:
    report = await ResearchService(None).check("A statement")
    assert report.status == "search_unavailable"
    assert "поисковый API key" in format_report(report)


@pytest.mark.asyncio
async def test_research_combines_and_deduplicates_secondary_sources() -> None:
    primary = FakeSearch(
        [SearchResult(title="Primary", url="https://example.org/story", content="Lead")]
    )
    secondary = FakeSearch(
        [
            SearchResult(
                title="Duplicate",
                url="https://example.org/story",
                content="Other lead",
                provider="FreeNewsAPI",
            ),
            SearchResult(
                title="Additional",
                url="https://news.example/story",
                content="News lead",
                provider="FreeNewsAPI",
            ),
        ]
    )
    report = await ResearchService(primary, secondary_search=secondary).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 2
    assert report.sources[0].provider == "Tavily"
    assert report.sources[1].provider == "FreeNewsAPI"
    assert "[FreeNewsAPI]" in format_report(report)


@pytest.mark.asyncio
async def test_research_rejects_empty_and_oversized_input() -> None:
    service = ResearchService(None)
    with pytest.raises(ValueError, match="must not be empty"):
        await service.check("  ")
    with pytest.raises(ValueError, match="at most 2000"):
        await service.check("x" * 2001)


@pytest.mark.asyncio
async def test_research_combines_google_news_as_third_provider() -> None:
    primary = FakeSearch([])
    secondary = FakeSearch([])
    tertiary = FakeSearch(
        [
            SearchResult(
                title="Google News lead",
                url="https://news.google.com/rss/articles/story",
                content="Publisher snippet",
                provider="Google News",
                publisher="Example Publisher",
            )
        ]
    )
    report = await ResearchService(
        primary,
        secondary_search=secondary,
        tertiary_search=tertiary,
    ).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    assert report.sources[0].provider == "Google News"
    assert "Example Publisher" in format_report(report)


@pytest.mark.asyncio
async def test_research_continues_when_google_news_fails() -> None:
    from openvence.providers.search.google_news import GoogleNewsError

    class BrokenSearch(FakeSearch):
        async def search(
            self,
            query: str,
            max_results: int = 5,
            search_depth: str = "basic",
        ) -> list[SearchResult]:
            raise GoogleNewsError("offline")

    primary = FakeSearch(
        [SearchResult(title="Primary", url="https://example.org/primary", content="Lead")]
    )
    report = await ResearchService(
        primary,
        tertiary_search=BrokenSearch([]),
    ).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    assert report.sources[0].provider == "Tavily"


@pytest.mark.asyncio
async def test_research_ranks_sources_and_groups_related_publications() -> None:
    primary = FakeSearch(
        [
            SearchResult(
                title="Central bank raises interest rates by 0.5 percent",
                url="https://example.org/rates-a",
                content="Central bank announces interest rate increase.",
                publisher="Publisher A",
            ),
            SearchResult(
                title="Central bank raises interest rates by half a percentage point",
                url="https://news.example/rates-b",
                content="The central bank increased rates.",
                publisher="Publisher B",
            ),
            SearchResult(
                title="National team wins the football championship",
                url="https://sports.example/final",
                content="A football final took place.",
            ),
        ]
    )
    report = await ResearchService(primary).check("Central bank interest rate increase")

    assert len(report.ranked_sources) == 3
    assert report.ranked_sources[0].method == "bm25"
    assert len(report.story_groups) == 2
    assert sorted(len(group.sources) for group in report.story_groups) == [1, 2]
    rendered = format_report(report)
    assert "ВОЗМОЖНО ОДНИ И ТЕ ЖЕ СОБЫТИЯ" in rendered
    assert "Релевантность (BM25)" in rendered
    assert "а не достоверность" in rendered


@pytest.mark.asyncio
async def test_research_supports_tfidf_ranking_mode() -> None:
    primary = FakeSearch(
        [
            SearchResult(
                title="Election commission publishes results",
                url="https://example.org/election",
                content="Official election results",
            ),
            SearchResult(
                title="Film festival announces lineup",
                url="https://example.org/film",
                content="Cinema news",
            ),
        ]
    )
    report = await ResearchService(primary, ranking_method="tfidf").check(
        "election commission results"
    )
    assert report.ranked_sources[0].method == "tfidf"
    assert "TFIDF" in format_report(report)


@pytest.mark.asyncio
async def test_research_report_includes_tentative_claims_without_verdict() -> None:
    search = FakeSearch([])
    report = await ResearchService(search).check(
        "Москва — столица России. Я думаю, этот город прекрасный."
    )

    assert len(report.claims) == 2
    rendered = format_report(report)
    assert "ПРЕДВАРИТЕЛЬНО ВЫДЕЛЕННЫЕ ТЕЗИСЫ" in rendered
    assert "кандидат на проверку" in rendered
    assert "нужна интерпретация" in rendered
    assert "Вердикт: не установлен" in rendered


@pytest.mark.asyncio
async def test_research_runs_neutral_and_counter_queries_per_claim() -> None:
    search = FakeSearch(
        [
            SearchResult(
                title="A result",
                url="https://example.org/result",
                content="A search lead",
            )
        ]
    )
    report = await ResearchService(search).check(
        "The central bank raised interest rates yesterday."
    )

    assert len(search.queries) == 2
    assert search.queries[0] == "The central bank raised interest rates yesterday."
    assert "correction" in search.queries[1]
    assert [trace.direction for trace in report.search_traces] == ["neutral", "counter"]
    assert all(len(trace.sources) == 1 for trace in report.search_traces)
    rendered = format_report(report)
    assert "нейтральный" in rendered
    assert "поиск возможного опровержения" in rendered


@pytest.mark.asyncio
async def test_research_combines_publisher_rss_as_fourth_provider() -> None:
    primary = FakeSearch([])
    secondary = FakeSearch([])
    tertiary = FakeSearch([])
    publisher_rss = FakeSearch(
        [
            SearchResult(
                title="Publisher RSS result",
                url="https://zona.media/article/123",
                content="Publisher supplied feed description",
                provider="Publisher RSS",
                publisher="Медиазона",
            )
        ]
    )
    report = await ResearchService(
        primary,
        secondary_search=secondary,
        tertiary_search=tertiary,
        quaternary_search=publisher_rss,
    ).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    assert report.sources[0].provider == "Publisher RSS"
    assert "Медиазона" in format_report(report)


@pytest.mark.asyncio
async def test_research_continues_when_publisher_rss_fails() -> None:
    from openvence.providers.search.publisher_rss import PublisherRSSError

    class BrokenPublisherRSS(FakeSearch):
        async def search(
            self,
            query: str,
            max_results: int = 5,
            search_depth: str = "basic",
        ) -> list[SearchResult]:
            raise PublisherRSSError("offline")

    primary = FakeSearch(
        [SearchResult(title="Primary", url="https://example.org/primary", content="Lead")]
    )
    report = await ResearchService(
        primary,
        quaternary_search=BrokenPublisherRSS([]),
    ).check("A factual claim")

    assert report.status == "sources_found"
    assert len(report.sources) == 1
    assert report.sources[0].provider == "Tavily"


class FakePageFetcher:
    def __init__(self, page: PageDocument | None = None, error: Exception | None = None) -> None:
        self.page = page
        self.error = error
        self.urls: list[str] = []

    async def fetch(self, url: str) -> PageDocument:
        self.urls.append(url)
        if self.error is not None:
            raise self.error
        assert self.page is not None
        return self.page


@pytest.mark.asyncio
async def test_standalone_public_url_is_fetched_and_its_text_is_analyzed() -> None:
    url = "https://example.org/article"
    page = PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Article title",
        text="The city council approved the new transport plan yesterday.",
        publisher="Example News",
    )
    fetcher = FakePageFetcher(page=page)
    report = await ResearchService(None, page_fetcher=fetcher).check(url)

    assert report.status == "sources_found"
    assert fetcher.urls == [url]
    assert report.input_url == url
    assert report.claims[0].text == "The city council approved the new transport plan yesterday."
    assert report.sources[0].provider == "Submitted URL"
    assert report.pages == (page,)
    assert "не выносится" in format_report(report)


@pytest.mark.asyncio
async def test_standalone_url_reports_fetch_failure_without_searching() -> None:
    fetcher = FakePageFetcher(error=PageFetchError("blocked"))
    report = await ResearchService(None, page_fetcher=fetcher).check("https://example.org/private")

    assert report.status == "url_fetch_failed"
    assert report.pages_failed == 1
    assert "не анализировал" in format_report(report)


@pytest.mark.asyncio
async def test_standalone_url_without_fetcher_is_not_sent_as_search_query() -> None:
    search = FakeSearch([])
    report = await ResearchService(search).check("https://example.org/article")

    assert report.status == "url_fetch_unavailable"
    assert search.queries == []


class FakeClaimAnalyzer:
    def __init__(self, claims=None, error: Exception | None = None) -> None:
        self.claims = claims or ()
        self.error = error
        self.inputs: list[str] = []

    async def analyze(self, source_text: str):
        self.inputs.append(source_text)
        if self.error is not None:
            raise self.error
        return self.claims


@pytest.mark.asyncio
async def test_research_uses_ai_claims_to_plan_search_queries() -> None:
    from openvence.processing.claims import Claim, ClaimKind

    ai_claim = Claim(
        text="The central bank raised rates yesterday.",
        kind=ClaimKind.FACTUAL,
        checkable=True,
        note="AI candidate.",
    )
    analyzer = FakeClaimAnalyzer((ai_claim,))
    search = FakeSearch([])
    report = await ResearchService(search, claim_analyzer=analyzer).check(
        "Long source text that the model will inspect."
    )

    assert analyzer.inputs == ["Long source text that the model will inspect."]
    assert report.claims == (ai_claim,)
    assert report.ai_claim_analysis_used is True
    assert report.ai_claim_analysis_fallback is False
    assert "AI-модуль" in format_report(report)
    assert search.queries[0] == ai_claim.text


@pytest.mark.asyncio
async def test_research_falls_back_to_deterministic_claims_when_ai_fails() -> None:
    analyzer = FakeClaimAnalyzer(error=RuntimeError("provider unavailable"))
    search = FakeSearch([])
    source = "The city council approved the transport plan yesterday."
    report = await ResearchService(search, claim_analyzer=analyzer).check(source)

    assert report.claims[0].text == source
    assert report.ai_claim_analysis_used is False
    assert report.ai_claim_analysis_fallback is True
    assert "детерминированное выделение" in format_report(report)
    assert search.queries[0] == source


@pytest.mark.asyncio
async def test_research_does_not_call_ai_when_analyzer_is_not_configured() -> None:
    search = FakeSearch([])
    report = await ResearchService(search).check("The city council approved a plan.")

    assert report.ai_claim_analysis_used is False
    assert report.ai_claim_analysis_fallback is False
    assert len(search.queries) == 2


class MappingPageFetcher:
    def __init__(self, pages: dict[str, PageDocument]) -> None:
        self.pages = pages
        self.urls: list[str] = []

    async def fetch(self, url: str) -> PageDocument:
        self.urls.append(url)
        return self.pages[url]


@pytest.mark.asyncio
async def test_research_fetches_a_bounded_set_of_document_like_citations() -> None:
    article_url = "https://news.example/article"
    dataset_url = "https://data.example.gov/dataset/population"
    report_url = "https://agency.example/report/annual"
    article = PageDocument(
        requested_url=article_url,
        final_url=article_url,
        status_code=200,
        content_type="text/html",
        title="Population report",
        text="The population was 10 million people in the latest release.",
        citations=(
            ArticleCitation("https://news.example/related", "Related stories"),
            ArticleCitation(dataset_url, "Population dataset"),
            ArticleCitation(report_url, "Annual report"),
        ),
    )
    dataset = PageDocument(
        requested_url=dataset_url,
        final_url=dataset_url,
        status_code=200,
        content_type="text/html",
        title="Population dataset",
        text="Official population dataset with annual observations.",
    )
    report = PageDocument(
        requested_url=report_url,
        final_url=report_url,
        status_code=200,
        content_type="text/html",
        title="Annual report",
        text="The agency annual report.",
    )
    fetcher = MappingPageFetcher({article_url: article, dataset_url: dataset, report_url: report})
    search = FakeSearch(
        [SearchResult(title="Population report", url=article_url, content="Population data")]
    )

    result = await ResearchService(search, page_fetcher=fetcher).check(
        "The population was 10 million people."
    )

    assert fetcher.urls == [article_url, dataset_url, report_url]
    assert len(result.pages) == 3
    assert [item.provider for item in result.sources] == [
        "Tavily",
        "Cited source",
        "Cited source",
    ]
    rendered = format_report(result)
    assert "ИСТОЧНИКИ ПО РЕЛЕВАНТНОСТИ" in rendered
    assert result.pages[1].title == "Population dataset"


@pytest.mark.asyncio
async def test_citation_followups_are_capped_at_three_per_research_run() -> None:
    article_url = "https://news.example/article"
    citation_urls = [f"https://agency.example/report/{index}" for index in range(5)]
    article = PageDocument(
        requested_url=article_url,
        final_url=article_url,
        status_code=200,
        content_type="text/html",
        title="Article",
        text="A factual statement in the article.",
        citations=tuple(
            ArticleCitation(url, f"Report {index}") for index, url in enumerate(citation_urls)
        ),
    )
    pages = {
        article_url: article,
        **{
            url: PageDocument(
                requested_url=url,
                final_url=url,
                status_code=200,
                content_type="text/html",
                title=f"Report {index}",
                text="A cited report with a source document.",
            )
            for index, url in enumerate(citation_urls)
        },
    }
    fetcher = MappingPageFetcher(pages)
    search = FakeSearch(
        [SearchResult(title="Article", url=article_url, content="A factual statement")]
    )

    result = await ResearchService(search, page_fetcher=fetcher).check("A factual statement.")

    assert fetcher.urls == [article_url, *citation_urls[:3]]
    assert len(result.pages) == 4


class FakeSemanticAssessor:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, object]] = []

    async def assess(self, claim_text: str, passage: CandidatePassage) -> SemanticPassageAssessment:
        self.calls.append((claim_text, passage))
        if self.error is not None:
            raise self.error
        return SemanticPassageAssessment(
            claim_text=claim_text,
            passage=passage,
            label=SemanticLabel.SUPPORTS,
            quote=passage.text,
            quote_start=passage.start_offset,
            quote_end=passage.start_offset + len(passage.text),
            rationale="The retrieved passage explicitly states the claim.",
            confidence="medium",
        )


@pytest.mark.asyncio
async def test_research_runs_semantic_assessment_only_when_configured() -> None:
    url = "https://example.org/council"
    text = "The city council approved 12 million euros for the transport plan."
    page = PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Council budget",
        text=text,
        publisher="Example",
    )
    assessor = FakeSemanticAssessor()
    search = FakeSearch([SearchResult(title="Council budget", url=url, content=text)])
    report = await ResearchService(
        search,
        page_fetcher=FakePageFetcher(page=page),
        semantic_assessor=assessor,
    ).check(text)

    assert len(assessor.calls) == 1
    assert len(report.semantic_assessments) == 1
    assert report.semantic_assessment_failures == 0
    rendered = format_report(report)
    assert "AI-ОЦЕНКА СМЫСЛА ФРАГМЕНТОВ" in rendered
    assert "Дословная цитата" in rendered
    assert "это не итоговый вердикт" in rendered.lower()


@pytest.mark.asyncio
async def test_semantic_assessment_failure_keeps_deterministic_results() -> None:
    url = "https://example.org/council"
    text = "The city council approved 12 million euros for the transport plan."
    page = PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Council budget",
        text=text,
    )
    assessor = FakeSemanticAssessor(error=RuntimeError("provider unavailable"))
    search = FakeSearch([SearchResult(title="Council budget", url=url, content=text)])
    report = await ResearchService(
        search,
        page_fetcher=FakePageFetcher(page=page),
        semantic_assessor=assessor,
    ).check(text)

    assert report.status == "sources_found"
    assert report.semantic_assessments == ()
    assert report.semantic_assessment_failures == 1
    assert report.passage_assessments
    assert "детерминированная эвристическая оценка" in format_report(report)


class FakeCausalAssessor:
    def __init__(self) -> None:
        self.claims: list[str] = []

    async def assess(self, claim_text: str, passage: CandidatePassage) -> CausalPassageAssessment:
        self.claims.append(claim_text)
        return CausalPassageAssessment(
            claim_text=claim_text,
            passage=passage,
            finding=CausalFinding.ASSOCIATION_ONLY,
            study_design=StudyDesign.OBSERVATIONAL,
            identification_strategy=IdentificationStrategy.STATISTICAL_CONTROLS_ONLY,
            temporal_order=TemporalOrder.ESTABLISHED,
            confounding=ConfoundingAssessment.UNKNOWN,
            quote=passage.text,
            quote_start=passage.start_offset,
            quote_end=passage.end_offset,
            rationale=(
                "The passage reports an association but does not establish causal identification."
            ),
            confidence="low",
        )


@pytest.mark.asyncio
async def test_causal_assessor_runs_only_for_causal_claims_and_is_reported() -> None:
    url = "https://example.org/causal-study"
    page = PageDocument(
        requested_url=url,
        final_url=url,
        status_code=200,
        content_type="text/html",
        title="Policy impact study",
        text=(
            "The policy led to a reduction in deaths. "
            "A randomized controlled trial assigned clinics to policy and control groups. "
            "The intervention occurred before mortality was measured. "
            "Researchers adjusted for baseline confounders."
        ),
        publisher="Example Research",
    )
    assessor = FakeCausalAssessor()
    report = await ResearchService(
        None,
        page_fetcher=FakePageFetcher(page=page),
        causal_assessor=assessor,
    ).check(url)

    assert assessor.claims
    assert set(assessor.claims) == {"The policy led to a reduction in deaths."}
    assert len(report.causal_assessments) == len(assessor.claims)
    rendered = format_report(report)
    assert "AI-АНАЛИЗ ПРИЧИННО-СЛЕДСТВЕННОЙ СВЯЗИ" in rendered
    assert "ТОЛЬКО АССОЦИАЦИЯ" in rendered
    assert "не итоговый вердикт" in rendered
