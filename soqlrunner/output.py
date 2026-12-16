"""The captured output of a run, and the search that runs over it.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    """One hit: the line it sits on and the span of text that matched."""

    line_index: int
    start: int
    end: int


def find_matches(
    lines: list[str],
    needle: str,
    match_case: bool = False,
    use_regex: bool = False,
) -> list[Match]:
    """Every match of needle in lines, in order.

    Raises re.error when the needle is not a valid regular expression.
    """
    if not needle:
        return []
    flags = 0 if match_case else re.IGNORECASE
    # A literal needle is escaped, so the two modes differ only in that. The
    # offsets come from the original line: lowercasing a line first would
    # move them for the few characters whose lowercase form is longer.
    pattern = re.compile(needle if use_regex else re.escape(needle), flags)
    matches = []
    for index, line in enumerate(lines):
        for found in pattern.finditer(line):
            matches.append(Match(index, found.start(), found.end()))
    return matches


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

    def append_lines(self, lines: list[str]) -> None:
        """Add the lines produced since the last call."""
        self._lines.extend(lines)
        self._recompute()

    def lines(self) -> list[str]:
        """Everything captured so far, whatever the filter."""
        return list(self._lines)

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
            find_matches(self._lines, needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        self._needle = needle
        self._match_case = match_case
        self._use_regex = use_regex
        self._hide_non_matching = hide_non_matching
        self._position = -1
        self._recompute()
        return None

    def visible_lines(self) -> list[str]:
        """The lines the pane shows: all of them, or only the matching ones."""
        return [text for _index, text in self.visible_rows()]

    def visible_rows(self) -> list[tuple[int, str]]:
        """(captured line index, text) for each visible row, in order."""
        if self._needle and self._hide_non_matching:
            return [(index, self._lines[index]) for index in self._match_lines]
        return list(enumerate(self._lines))

    def visible_row(self, line_index: int) -> int | None:
        """The visible row a captured line sits on, or None when it is hidden."""
        for row, (index, _text) in enumerate(self.visible_rows()):
            if index == line_index:
                return row
        return None

    def matches(self) -> list[Match]:
        return list(self._matches)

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

    def _recompute(self) -> None:
        self._matches = find_matches(
            self._lines, self._needle, self._match_case, self._use_regex
        )
        self._match_lines = sorted({match.line_index for match in self._matches})
        if self._position >= len(self._matches):
            self._position = -1
