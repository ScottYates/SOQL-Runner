"""Fuzzy matching for the login and history filter boxes.

An item matches when every character the user typed appears in it, in order,
ignoring case. The score puts the obvious choice first: matches at the start of
a word and runs of adjacent characters win, gaps and long items lose.

Every alignment of the needle inside the text is scored and the best one is
kept, so a match that starts a word beats the same characters found earlier
inside a word. When two alignments score the same, the one whose positions come
first in the text wins.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

# A match right after one of these characters starts a word.
WORD_SEPARATORS = "-_. /@,("

# The score table.
MATCH_POINTS = 10
WORD_START_POINTS = 15
ADJACENT_POINTS = 10


@dataclass(frozen=True)
class FuzzyMatch:
    """One item that matched, its score, and the positions that matched."""

    text: str
    score: int
    positions: tuple[int, ...]


def _wanted(needle: str) -> list[str]:
    """The needle as it is matched: one folded character per character.

    The characters are folded one by one, so a character whose lower case is
    longer than itself never shifts the positions in the text.
    """
    return [char.lower() for char in needle if char != " "]


def _folded(text: str) -> list[str]:
    """The text as it is matched: one folded character per character."""
    return [char.lower() for char in text]


def _starts_word(text: str, index: int) -> bool:
    """True when the character at index starts a word."""
    return index == 0 or text[index - 1] in WORD_SEPARATORS


def _score(positions: Sequence[int], text: str) -> int:
    """The score of one alignment of the needle inside the text."""
    score = MATCH_POINTS * len(positions)
    gaps = 0
    for order, index in enumerate(positions):
        if _starts_word(text, index):
            score += WORD_START_POINTS
        if order == 0:
            gaps += index
        else:
            previous = positions[order - 1]
            if index == previous + 1:
                score += ADJACENT_POINTS
            else:
                gaps += index - previous - 1
    score -= gaps + len(text)
    return score


def _best_alignment(wanted: list[str], text: str) -> tuple[int, ...] | None:
    """The highest scoring alignment of the needle inside the text.

    Every alignment is considered. One pass is made over the text for each
    character of the needle, and each pass keeps the best alignment that ends
    at every position of the text.

    Only two terms of the score depend on where a match sits: the points for a
    match at the start of a word, and the points for a match that follows the
    previous one. The unmatched characters before the last match depend only on
    where that last match sits, so the best alignment is the one with the most
    points minus the position of its last match.
    """
    length = len(text)
    folded = _folded(text)
    # points[index] holds the points of the best alignment ending at index.
    points: list[int | None] = [None] * length
    places: list[tuple[int, ...] | None] = [None] * length
    for index in range(length):
        if folded[index] == wanted[0]:
            points[index] = WORD_START_POINTS if _starts_word(text, index) else 0
            places[index] = (index,)
    for order in range(1, len(wanted)):
        next_points: list[int | None] = [None] * length
        next_places: list[tuple[int, ...] | None] = [None] * length
        # The best alignment that ends at least two characters back, so the
        # match after it does not follow the previous one.
        behind_points: int | None = None
        behind_places: tuple[int, ...] | None = None
        for index in range(length):
            if index > 1 and points[index - 2] is not None:
                if behind_points is None or points[index - 2] > behind_points:
                    behind_points = points[index - 2]
                    behind_places = places[index - 2]
                elif points[index - 2] == behind_points:
                    if places[index - 2] < behind_places:
                        behind_places = places[index - 2]
            if folded[index] != wanted[order]:
                continue
            best_points: int | None = None
            best_places: tuple[int, ...] | None = None
            if index > 0 and points[index - 1] is not None:
                best_points = points[index - 1] + ADJACENT_POINTS
                best_places = places[index - 1]
            if behind_points is not None:
                if best_points is None or behind_points > best_points:
                    best_points = behind_points
                    best_places = behind_places
                elif behind_points == best_points:
                    if behind_places < best_places:
                        best_places = behind_places
            if best_points is None:
                continue
            if _starts_word(text, index):
                best_points += WORD_START_POINTS
            next_points[index] = best_points
            next_places[index] = best_places + (index,)
        points, places = next_points, next_places
    best: tuple[int, ...] | None = None
    best_key: int | None = None
    for index in range(length):
        if points[index] is None:
            continue
        key = points[index] - index
        if best_key is None or key > best_key:
            best_key = key
            best = places[index]
        elif key == best_key and places[index] < best:
            best = places[index]
    return best


def fuzzy_match(needle: str, text: str) -> FuzzyMatch | None:
    """Match one item, or return None when it does not match."""
    wanted = _wanted(needle)
    if not wanted:
        return FuzzyMatch(text=text, score=0, positions=())
    positions = _best_alignment(wanted, text)
    if positions is None:
        return None
    return FuzzyMatch(text=text, score=_score(positions, text), positions=positions)


def fuzzy_filter(needle: str, items: Sequence[str]) -> list[FuzzyMatch]:
    """Every item that matches, best first. Equal scores keep the input order."""
    matches = []
    for item in items:
        found = fuzzy_match(needle, item)
        if found is not None:
            matches.append(found)
    matches.sort(key=lambda match: -match.score)
    return matches


def fuzzy_ranks(needle: str, rows: Sequence[Sequence[str]]) -> list[int]:
    """The indexes of the rows that match, best first.

    A row matches when any of its values does, and scores its best value.
    Equal scores keep the order the rows came in. Indexes rather than texts,
    because a value alone cannot name its row: two items can share a label,
    and a column of flags repeats the same two values.
    """
    scored: list[tuple[int, int]] = []
    for index, values in enumerate(rows):
        best: int | None = None
        for value in values:
            found = fuzzy_match(needle, value)
            if found is not None and (best is None or found.score > best):
                best = found.score
        if best is not None:
            scored.append((index, best))
    scored.sort(key=lambda pair: -pair[1])
    return [index for index, _score in scored]
