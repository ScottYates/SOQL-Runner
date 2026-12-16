"""The captured output of a run, and the search that runs over it.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    """One hit: the line it sits on and the span of text that matched."""

    line_index: int
    start: int
    end: int


def compile_needle(
    needle: str, match_case: bool = False, use_regex: bool = False
) -> re.Pattern | None:
    """The pattern for a needle, or None when there is nothing to search for.

    Raises re.error when the needle is not a valid regular expression.
    """
    if not needle:
        return None
    flags = 0 if match_case else re.IGNORECASE
    # A literal needle is escaped, so the two modes differ only in that. The
    # offsets come from the original line: lowercasing a line first would
    # move them for the few characters whose lowercase form is longer.
    return re.compile(needle if use_regex else re.escape(needle), flags)


def _scan(pattern: re.Pattern, lines: list[str], indexes) -> list[Match]:
    """Every match of pattern on the lines named by indexes, in order."""
    matches = []
    for index in indexes:
        for found in pattern.finditer(lines[index]):
            matches.append(Match(index, found.start(), found.end()))
    return matches


def find_matches(
    lines: list[str],
    needle: str,
    match_case: bool = False,
    use_regex: bool = False,
) -> list[Match]:
    """Every match of needle in lines, in order.

    Raises re.error when the needle is not a valid regular expression.
    """
    pattern = compile_needle(needle, match_case, use_regex)
    if pattern is None:
        return []
    return _scan(pattern, lines, range(len(lines)))


class OutputBuffer:
    """Every line a run produced, plus the search state over those lines."""

    def __init__(self) -> None:
        self._lines: list[str] = []
        self._matches: list[Match] = []
        self._match_lines: list[int] = []
        self._position = -1
        self._needle = ""
        self._match_case = False
        self._use_regex = False
        self._hide_non_matching = False
        self._pattern: re.Pattern | None = None
        # How many lines the matches below were computed over. An append that
        # leaves this behind the line count means the candidates are stale.
        self._scanned = 0
        self._rows: list[tuple[int, str]] | None = None
        self._by_line: dict[int, list[Match]] | None = None
        self._widest: int | None = None

    def append_lines(self, lines: list[str]) -> None:
        """Add the lines produced since the last call."""
        first_new = len(self._lines)
        self._lines.extend(lines)
        self._widest = None
        if self._pattern is not None:
            # Only the new lines can hold new matches, so the rest is left alone.
            found = _scan(
                self._pattern, self._lines, range(first_new, len(self._lines))
            )
            if found:
                self._matches.extend(found)
                self._match_lines.extend(
                    sorted({match.line_index for match in found})
                )
        self._scanned = len(self._lines)
        self._invalidate()

    def lines(self) -> list[str]:
        """Everything captured so far, whatever the filter."""
        return list(self._lines)

    def line(self, index: int) -> str:
        """One captured line, without copying the rest."""
        return self._lines[index]

    def line_count(self) -> int:
        """How many lines have been captured."""
        return len(self._lines)

    def widest_line(self) -> int:
        """The length of the longest captured line, kept until lines are added."""
        if self._widest is None:
            self._widest = max((len(line) for line in self._lines), default=0)
        return self._widest

    def set_filter(
        self,
        needle: str,
        match_case: bool,
        use_regex: bool,
        hide_non_matching: bool,
    ) -> str | None:
        """Apply a search.

        Returns the pattern's error text and changes nothing when the pattern
        cannot be used, and None when the filter was applied.
        """
        try:
            pattern = compile_needle(needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        candidates = self._candidates(needle, match_case, use_regex)
        self._needle = needle
        self._match_case = match_case
        self._use_regex = use_regex
        self._hide_non_matching = hide_non_matching
        self._pattern = pattern
        self._position = -1
        if pattern is None:
            self._matches = []
            self._match_lines = []
        else:
            indexes = candidates if candidates is not None else range(len(self._lines))
            self._matches = _scan(pattern, self._lines, indexes)
            self._match_lines = sorted({match.line_index for match in self._matches})
        self._scanned = len(self._lines)
        self._invalidate()
        return None

    def visible_lines(self) -> list[str]:
        """The lines the pane shows: all of them, or only the matching ones."""
        return [text for _index, text in self.visible_rows()]

    def visible_rows(self) -> list[tuple[int, str]]:
        """(captured line index, text) for each visible row, in order.

        The list is built once per change and handed out again, so treat it as
        read-only.
        """
        if self._rows is None:
            if self._needle and self._hide_non_matching:
                self._rows = [
                    (index, self._lines[index]) for index in self._match_lines
                ]
            else:
                self._rows = list(enumerate(self._lines))
        return self._rows

    def visible_row(self, line_index: int) -> int | None:
        """The visible row a captured line sits on, or None when it is hidden."""
        if self._needle and self._hide_non_matching:
            position = bisect_left(self._match_lines, line_index)
            if (
                position < len(self._match_lines)
                and self._match_lines[position] == line_index
            ):
                return position
            return None
        if 0 <= line_index < len(self._lines):
            return line_index
        return None

    def matches(self) -> list[Match]:
        return list(self._matches)

    def match_count(self) -> int:
        return len(self._matches)

    def matches_by_line(self) -> dict[int, list[Match]]:
        """The matches grouped by the line they sit on, in line order."""
        if self._by_line is None:
            by_line: dict[int, list[Match]] = {}
            for match in self._matches:
                by_line.setdefault(match.line_index, []).append(match)
            self._by_line = by_line
        return self._by_line

    def current(self) -> Match | None:
        if 0 <= self._position < len(self._matches):
            return self._matches[self._position]
        return None

    def next_match(self) -> None:
        self._goto(1)

    def previous_match(self) -> None:
        self._goto(-1)

    def _goto(self, step: int) -> None:
        if not self._matches:
            return
        if self._position < 0:
            # Nothing is selected yet, so the first Next goes to the first
            # match and the first Previous goes to the last one.
            self._position = 0 if step > 0 else len(self._matches) - 1
        else:
            self._position = (self._position + step) % len(self._matches)

    def _candidates(
        self, needle: str, match_case: bool, use_regex: bool
    ) -> list[int] | None:
        """The lines worth scanning, or None when everything must be scanned.

        A line that matches a longer literal needle must contain the shorter
        one, so while the user keeps typing only the lines that already matched
        can produce a new match.
        """
        if (
            not needle
            or not self._needle
            or use_regex
            or self._use_regex
            or match_case != self._match_case
            or not needle.startswith(self._needle)
            or self._scanned != len(self._lines)
        ):
            return None
        return list(self._match_lines)

    def _invalidate(self) -> None:
        self._rows = None
        self._by_line = None
