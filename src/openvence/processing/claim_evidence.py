"""Conservative claim-level aggregation of retrieved evidence signals.

This module summarizes passage interpretations without issuing truth verdicts.
Repeated passages from one URL count as one source signal; conflicting signals
from the same URL are collapsed to inconclusive. Cross-publisher independence
is deliberately not inferred here.
"""

from __future__ import annotations

from dataclasses import dataclass

from openvence.processing.assessment import PassageAssessment
from openvence.processing.claims import Claim
from openvence.processing.semantic_assessment import SemanticPassageAssessment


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
class ClaimEvidenceSummary:
    """Counts of distinct source URLs by provisional evidence signal."""

    claim_text: str
    signals: tuple[EvidenceSignal, ...]
    supports: int
    contradicts: int
    context: int
    inconclusive: int
    same_source_conflicts: int

    @property
    def distinct_sources(self) -> int:
        return len(self.signals)


def summarize_claim_evidence(
    claims: tuple[Claim, ...],
    passage_assessments: tuple[PassageAssessment, ...],
    semantic_assessments: tuple[SemanticPassageAssessment, ...] = (),
) -> tuple[ClaimEvidenceSummary, ...]:
    """Aggregate passage signals per claim and count each final URL once.

    A semantic assessment replaces the heuristic for the exact same passage.
    Multiple passages from one URL are collapsed: if their labels disagree,
    the source-level signal becomes inconclusive rather than majority-voted.
    """
    semantic_by_passage = {(item.claim_text, item.passage): item for item in semantic_assessments}
    assessments_by_claim: dict[str, list[tuple[str, str, str, str, str, str]]] = {}
    for item in passage_assessments:
        semantic = semantic_by_passage.get((item.claim_text, item.passage))
        label = semantic.label.value if semantic is not None else item.label.value
        quote = semantic.quote if semantic is not None else item.passage.text
        rationale = semantic.rationale if semantic is not None else item.rationale
        method = semantic.method if semantic is not None else item.method
        source_url = item.passage.final_url or item.passage.requested_url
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
            conflict = len(labels) > 1
            if conflict:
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

        counts = {
            label: sum(signal.label == label for signal in signals)
            for label in ("supports", "contradicts", "context", "inconclusive")
        }
        summaries.append(
            ClaimEvidenceSummary(
                claim_text=claim.text,
                signals=tuple(signals),
                supports=counts["supports"],
                contradicts=counts["contradicts"],
                context=counts["context"],
                inconclusive=counts["inconclusive"],
                same_source_conflicts=conflicts,
            )
        )
    return tuple(summaries)
