"""Conservative claim-level synthesis of causal assessments across source origins.

This module collapses repeated passages from the same URL and groups only
strong observable shared-origin links. It never treats unlinked groups as
proven independent and never turns counts into a causal verdict.
"""

from __future__ import annotations

from dataclasses import dataclass

from openvence.processing.causal_assessment import CausalFinding, CausalPassageAssessment
from openvence.processing.provenance import ProvenanceLink, normalize_source_url

_STRONG_ORIGIN_RELATIONS = frozenset({"same_url_or_canonical", "near_duplicate_content"})


@dataclass(frozen=True)
class CausalOriginGroup:
    """One source or strongly linked set of sources with a collapsed finding."""

    source_urls: tuple[str, ...]
    finding: str
    relation_types: tuple[str, ...]
    conflict: bool


@dataclass(frozen=True)
class CausalEvidenceSummary:
    """Claim-level causal signals without majority voting or independence claims."""

    claim_text: str
    source_count: int
    origin_groups: tuple[CausalOriginGroup, ...]
    causal_evidence_groups: int
    association_only_groups: int
    mechanism_only_groups: int
    contradicting_groups: int
    inconclusive_groups: int

    @property
    def has_cross_group_conflict(self) -> bool:
        """Opposing causal findings occur across groups with no detected strong link."""
        return self.causal_evidence_groups > 0 and self.contradicting_groups > 0

    @property
    def distinct_origin_groups(self) -> int:
        """Groups are not proof of statistical or editorial independence."""
        return len(self.origin_groups)


def _find_root(parent: dict[str, str], url: str) -> str:
    """Find a source group's representative with path compression."""
    while parent[url] != url:
        parent[url] = parent[parent[url]]
        url = parent[url]
    return url


def _union_roots(parent: dict[str, str], left: str, right: str) -> None:
    """Join two source groups."""
    root_left = _find_root(parent, left)
    root_right = _find_root(parent, right)
    if root_left != root_right:
        parent[root_right] = root_left


def summarize_causal_evidence(
    assessments: tuple[CausalPassageAssessment, ...],
    provenance_links: tuple[ProvenanceLink, ...] = (),
) -> tuple[CausalEvidenceSummary, ...]:
    """Collapse duplicate URLs, then group only strong observable origin relations."""
    by_claim: dict[str, dict[str, list[CausalPassageAssessment]]] = {}
    display_urls: dict[tuple[str, str], str] = {}
    for item in assessments:
        raw_url = item.passage.requested_url
        normalized = normalize_source_url(raw_url) or raw_url.strip()
        by_claim.setdefault(item.claim_text, {}).setdefault(normalized, []).append(item)
        display_urls[(item.claim_text, normalized)] = raw_url

    summaries: list[CausalEvidenceSummary] = []
    for claim_text, sources in by_claim.items():
        labels_by_url: dict[str, str] = {}
        for url, items in sources.items():
            findings = {item.finding for item in items}
            labels_by_url[url] = (
                CausalFinding.INCONCLUSIVE.value
                if len(findings) > 1
                else next(iter(findings)).value
            )

        parent = {url: url for url in sources}

        applicable_links = [
            link
            for link in provenance_links
            if link.relation in _STRONG_ORIGIN_RELATIONS
            and (left := normalize_source_url(link.left_url)) in sources
            and (right := normalize_source_url(link.right_url)) in sources
        ]
        for link in applicable_links:
            left = normalize_source_url(link.left_url)
            right = normalize_source_url(link.right_url)
            if left is not None and right is not None:
                _union_roots(parent, left, right)

        urls_by_root: dict[str, list[str]] = {}
        for url in sources:
            urls_by_root.setdefault(_find_root(parent, url), []).append(url)

        groups: list[CausalOriginGroup] = []
        for members in urls_by_root.values():
            members.sort()
            labels = {labels_by_url[url] for url in members}
            conflict = len(labels) > 1
            finding = CausalFinding.INCONCLUSIVE.value if conflict else next(iter(labels))
            member_set = set(members)
            relations = tuple(
                sorted(
                    {
                        link.relation
                        for link in applicable_links
                        if normalize_source_url(link.left_url) in member_set
                        and normalize_source_url(link.right_url) in member_set
                    }
                )
            )
            groups.append(
                CausalOriginGroup(
                    source_urls=tuple(display_urls[(claim_text, url)] for url in members),
                    finding=finding,
                    relation_types=relations,
                    conflict=conflict,
                )
            )

        groups.sort(key=lambda group: group.source_urls)
        counts = {
            finding.value: sum(group.finding == finding.value for group in groups)
            for finding in CausalFinding
        }
        summaries.append(
            CausalEvidenceSummary(
                claim_text=claim_text,
                source_count=len(sources),
                origin_groups=tuple(groups),
                causal_evidence_groups=counts[CausalFinding.CAUSAL_EVIDENCE.value],
                association_only_groups=counts[CausalFinding.ASSOCIATION_ONLY.value],
                mechanism_only_groups=counts[CausalFinding.MECHANISM_ONLY.value],
                contradicting_groups=counts[CausalFinding.CONTRADICTS_CAUSAL_CLAIM.value],
                inconclusive_groups=counts[CausalFinding.INCONCLUSIVE.value],
            )
        )
    return tuple(summaries)
