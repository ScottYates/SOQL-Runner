"""Fuzzy matching for the login and history filter boxes.

An item matches when every character the user typed appears in it, in order,
ignoring case. The score puts the obvious choice first: matches at the start of
a word and runs of adjacent characters win, gaps and long items lose.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

# A match right after one of these characters starts a word.
WORD_SEPARATORS = "-_. /@,("


@dataclass(frozen=True)
class FuzzyMatch:
    """One item that matched, its score, and the positions that matched."""

    text: str
    score: int
    positions: tuple[int, ...]


def _wanted(needle: str) -> str:
    """The needle as it is matched: lower case, with spaces removed."""
    return needle.lower().replace(" ", "")


def fuzzy_match(needle: str, text: str) -> FuzzyMatch | None:
    """Match one item, or return None when it does not match."""
    wanted = _wanted(needle)
    if not wanted:
        return FuzzyMatch(text=text, score=0, positions=())
    lowered = text.lower()
    positions: list[int] = []
    cursor = 0
    for char in wanted:
        found = lowered.find(char, cursor)
        if found < 0:
            return None
        positions.append(found)
        cursor = found + 1
    score = 10 * len(positions)
    gaps = 0
    for order, index in enumerate(positions):
        if index == 0 or text[index - 1] in WORD_SEPARATORS:
            score += 15
        if order == 0:
            gaps += index
        else:
            previous = positions[order - 1]
            if index == previous + 1:
                score += 10
            else:
                gaps += index - previous - 1
    score -= gaps + len(text)
    return FuzzyMatch(text=text, score=score, positions=tuple(positions))


def fuzzy_filter(needle: str, items: Sequence[str]) -> list[FuzzyMatch]:
    """Every item that matches, best first. Equal scores keep the input order."""
    matches = []
    for item in items:
        found = fuzzy_match(needle, item)
        if found is not None:
            matches.append(found)
    matches.sort(key=lambda match: -match.score)
    return matches
