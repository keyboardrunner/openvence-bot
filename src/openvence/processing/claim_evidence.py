"""Conservative claim-level aggregation of retrieved evidence signals.

Repeated passages from one URL count once. Strong observable provenance links
can additionally group URLs that likely reuse the same material. Unknown or
weak relationships never count as proof of independence or common origin.
"""

from __future__ import annotations

from dataclasses import dataclass

from openvence.processing.assessment import PassageAssessment
from openvence.processing.claims import Claim
from openvence.processing.provenance import ProvenanceLink
from openvence.processing.semantic_assessment import SemanticPassageAssessment

_STRONG_ORIGIN_RELATIONS = frozenset({"same_url_or_canonical", "near_duplicate_content"})
_LABELS = ("supports", "contradicts", "context", "inconclusive")


@dataclass(frozen=True)
class EvidenceSignal:
    """One source-level signal for a claim, grounded in a retrieved passage."""

    claim_text: str
    source_url: str
    source_title: str
    publisher: str | None
    label: str
    quote: str
    rationale: str
    method: str


@dataclass(frozen=True)
class EvidenceOriginGroup:
    """URLs joined by strong observable signs of reusing the same material."""

    source_urls: tuple[str, ...]
    label: str
    relation_types: tuple[str, ...]
    conflict: bool


@dataclass(frozen=True)
class ClaimEvidenceSummary:
    """URL-level signals plus conservative groups of likely shared material."""

    claim_text: str
    signals: tuple[EvidenceSignal, ...]
    supports: int
    contradicts: int
    context: int
    inconclusive: int
    same_source_conflicts: int
    origin_groups: tuple[EvidenceOriginGroup, ...] = ()
    origin_group_supports: int = 0
    origin_group_contradicts: int = 0
    origin_group_context: int = 0
    origin_group_inconclusive: int = 0

    @property
    def has_cross_group_conflict(self) -> bool:
        """Whether distinct origin groups carry opposing support/contradiction signals.

        This is a conflict flag, not proof that the groups are independent.
        """
        return self.origin_group_supports > 0 and self.origin_group_contradicts > 0

    @property
    def distinct_sources(self) -> int:
        return len(self.signals)

    @property
    def distinct_origin_groups(self) -> int:
        return len(self.origin_groups)


def summarize_claim_evidence(
    claims: tuple[Claim, ...],
    passage_assessments: tuple[PassageAssessment, ...],
    semantic_assessments: tuple[SemanticPassageAssessment, ...] = (),
    provenance_links: tuple[ProvenanceLink, ...] = (),
) -> tuple[ClaimEvidenceSummary, ...]:
    """Aggregate passage signals per claim and group only strong origin links.

    A semantic assessment replaces the heuristic for the exact same passage.
    Conflicting passages from one URL become inconclusive. Across URLs, only
    same-canonical and near-duplicate links join origin groups. Same publisher,
    shared citations, and citation edges remain visible but never merge groups.
    Singleton groups mean "no strong link detected", not "independent".
    """
    semantic_by_passage = {(item.claim_text, item.passage): item for item in semantic_assessments}
    assessments_by_claim: dict[str, list[tuple[str, str, str, str, str, str]]] = {}
    for item in passage_assessments:
        semantic = semantic_by_passage.get((item.claim_text, item.passage))
        label = semantic.label.value if semantic is not None else item.label.value
        quote = semantic.quote if semantic is not None else item.passage.text
        rationale = semantic.rationale if semantic is not None else item.rationale
        method = semantic.method if semantic is not None else item.method
        source_url = item.passage.requested_url
        assessments_by_claim.setdefault(item.claim_text, []).append(
            (
                source_url,
                item.passage.page_title,
                item.passage.publisher or "",
                label,
                quote,
                f"{rationale} [{method}]",
            )
        )

    summaries: list[ClaimEvidenceSummary] = []
    for claim in claims:
        if not claim.checkable:
            continue
        by_source: dict[str, list[tuple[str, str, str, str, str]]] = {}
        for url, title, publisher, label, quote, rationale in assessments_by_claim.get(
            claim.text, []
        ):
            by_source.setdefault(url, []).append((title, publisher, label, quote, rationale))

        signals: list[EvidenceSignal] = []
        conflicts = 0
        for url, entries in by_source.items():
            labels = {entry[2] for entry in entries}
            if len(labels) > 1:
                conflicts += 1
                label = "inconclusive"
                quote = ""
                rationale = (
                    "Фрагменты одного URL дают разные сигналы; источник не засчитан "
                    "ни за, ни против."
                )
            else:
                label = next(iter(labels))
                chosen = max(entries, key=lambda entry: len(entry[3]))
                quote = chosen[3]
                rationale = chosen[4]
            title = next((entry[0] for entry in entries if entry[0]), "")
            publisher_value = next((entry[1] for entry in entries if entry[1]), "") or None
            signals.append(
                EvidenceSignal(
                    claim_text=claim.text,
                    source_url=url,
                    source_title=title,
                    publisher=publisher_value,
                    label=label,
                    quote=quote,
                    rationale=rationale,
                    method="source_level_collapse",
                )
            )

        url_labels = {label: sum(signal.label == label for signal in signals) for label in _LABELS}
        origin_groups = _group_origin_signals(signals, provenance_links)
        group_counts = {
            label: sum(group.label == label for group in origin_groups) for label in _LABELS
        }
        summaries.append(
            ClaimEvidenceSummary(
                claim_text=claim.text,
                signals=tuple(signals),
                supports=url_labels["supports"],
                contradicts=url_labels["contradicts"],
                context=url_labels["context"],
                inconclusive=url_labels["inconclusive"],
                same_source_conflicts=conflicts,
                origin_groups=origin_groups,
                origin_group_supports=group_counts["supports"],
                origin_group_contradicts=group_counts["contradicts"],
                origin_group_context=group_counts["context"],
                origin_group_inconclusive=group_counts["inconclusive"],
            )
        )
    return tuple(summaries)


def _group_origin_signals(
    signals: list[EvidenceSignal],
    provenance_links: tuple[ProvenanceLink, ...],
) -> tuple[EvidenceOriginGroup, ...]:
    """Collapse connected components using only strong shared-material links."""
    urls = {signal.source_url for signal in signals}
    parent = {url: url for url in urls}

    def find(url: str) -> str:
        while parent[url] != url:
            parent[url] = parent[parent[url]]
            url = parent[url]
        return url

    def union(left: str, right: str) -> None:
        root_left = find(left)
        root_right = find(right)
        if root_left != root_right:
            parent[root_right] = root_left

    applicable = [
        link
        for link in provenance_links
        if link.relation in _STRONG_ORIGIN_RELATIONS
        and link.left_url in urls
        and link.right_url in urls
    ]
    for link in applicable:
        union(link.left_url, link.right_url)

    signals_by_url = {signal.source_url: signal for signal in signals}
    urls_by_root: dict[str, list[str]] = {}
    for url in urls:
        urls_by_root.setdefault(find(url), []).append(url)

    groups: list[EvidenceOriginGroup] = []
    for members in urls_by_root.values():
        members.sort()
        member_signals = [signals_by_url[url] for url in members]
        labels = {signal.label for signal in member_signals}
        conflict = len(labels) > 1
        label = "inconclusive" if conflict else next(iter(labels))
        member_set = set(members)
        relation_types = tuple(
            sorted(
                {
                    link.relation
                    for link in applicable
                    if link.left_url in member_set and link.right_url in member_set
                }
            )
        )
        groups.append(
            EvidenceOriginGroup(
                source_urls=tuple(members),
                label=label,
                relation_types=relation_types,
                conflict=conflict,
            )
        )
    return tuple(sorted(groups, key=lambda group: group.source_urls))
