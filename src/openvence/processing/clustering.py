"""Conservative title-based grouping of potentially related news coverage."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from openvence.processing.ranking import RankedSource, tokenize

MIN_TOKEN_OVERLAP = 0.55
MIN_TITLE_SIMILARITY = 0.82


@dataclass(frozen=True)
class StoryGroup:
    """A heuristic cluster of articles that may describe the same event."""

    label: str
    sources: tuple[RankedSource, ...]


def group_related_stories(sources: list[RankedSource]) -> list[StoryGroup]:
    """Group strongly similar headlines without discarding article-level records.

    Complete-link matching is used: a candidate must match every existing group
    member, limiting accidental transitive merges through a loosely related title.
    """
    groups: list[list[RankedSource]] = []
    for candidate in sources:
        candidate_tokens = set(tokenize(candidate.source.title))
        if not candidate_tokens:
            groups.append([candidate])
            continue
        matching_group: list[RankedSource] | None = None
        for group in groups:
            if all(_titles_match(candidate, member, candidate_tokens) for member in group):
                matching_group = group
                break
        if matching_group is None:
            groups.append([candidate])
        else:
            matching_group.append(candidate)
    return [
        StoryGroup(label=group[0].source.title, sources=tuple(group))
        for group in groups
    ]


def _titles_match(
    left: RankedSource,
    right: RankedSource,
    left_tokens: set[str],
) -> bool:
    right_tokens = set(tokenize(right.source.title))
    union = left_tokens | right_tokens
    overlap = len(left_tokens & right_tokens) / len(union) if union else 0.0
    normalized_left = " ".join(sorted(left_tokens))
    normalized_right = " ".join(sorted(right_tokens))
    similarity = SequenceMatcher(None, normalized_left, normalized_right).ratio()
    return overlap >= MIN_TOKEN_OVERLAP or similarity >= MIN_TITLE_SIMILARITY
