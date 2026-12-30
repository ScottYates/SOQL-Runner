"""The names the SOQL editor offers while a query is typed.

Three kinds of name are offered: the fields of the table the query names, the
tables of the login, and the SOQL keywords. What is typed picks them with the
fuzzy match the filter boxes use, so the best name comes first and a name can
be found by the letters inside it.

Nothing here fetches anything. The names come from whatever the caller already
has, which for the editor is the cache.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from prompt_toolkit.completion import Completer, CompleteEvent, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import StyleAndTextTuples

from .fuzzy import fuzzy_match
from .objects import Object
from .schema import Field

# The keywords of a SOQL query, each written the way it goes into the query.
KEYWORDS: tuple[str, ...] = (
    "SELECT",
    "FROM",
    "WHERE",
    "GROUP BY",
    "HAVING",
    "ORDER BY",
    "LIMIT",
    "OFFSET",
    "ALL ROWS",
    "AND",
    "OR",
    "NOT",
    "IN",
    "LIKE",
    "INCLUDES",
    "EXCLUDES",
    "NULL",
    "TRUE",
    "FALSE",
    "ASC",
    "DESC",
    "NULLS FIRST",
    "NULLS LAST",
    "WITH",
    "TYPEOF",
    "END",
    "USING SCOPE",
)

# The style that picks out the characters that matched, the way a list row
# does. The editor's own colour, beside the colours of the other boxes.
MATCH_STYLE = "class:match.editor"

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
# A quote that is not written as \' opens or closes a string.
_QUOTE = re.compile(r"(?<!\\)'")


@dataclass(frozen=True)
class Candidate:
    """One name that can be offered for the word being typed."""

    text: str
    kind: str
    meta: str
    positions: tuple[int, ...]


def word_before(text_before_cursor: str) -> str:
    """The word being typed, or "" when there is none to complete.

    A word inside a quoted string is not one: a string literal takes text
    rather than names, and SOQL writes a quote inside a string as \'.
    """
    if len(_QUOTE.findall(text_before_cursor)) % 2:
        return ""
    match = _WORD.search(text_before_cursor)
    return match.group(0) if match is not None else ""


def candidates(
    word: str,
    fields: Iterable[Field] = (),
    objects: Iterable[Object] = (),
    keywords: Sequence[str] = KEYWORDS,
) -> list[Candidate]:
    """The names that match the word, best first.

    Names that score the same keep the order they were found in: fields, then
    tables, then keywords.
    """
    if not word:
        return []
    found: list[tuple[int, Candidate]] = []
    for field in fields:
        match = fuzzy_match(word, field.api_name)
        if match is not None:
            found.append(
                (
                    match.score,
                    Candidate(field.api_name, "field", field.type, match.positions),
                )
            )
    for item in objects:
        match = fuzzy_match(word, item.api_name)
        if match is not None:
            found.append(
                (
                    match.score,
                    Candidate(item.api_name, "table", item.label, match.positions),
                )
            )
    for keyword in keywords:
        match = fuzzy_match(word, keyword)
        if match is not None:
            found.append(
                (match.score, Candidate(keyword, "keyword", "keyword", match.positions))
            )
    found.sort(key=lambda pair: -pair[0])
    return [candidate for _score, candidate in found]


def marked(candidate: Candidate) -> StyleAndTextTuples:
    """The name as the list draws it, with the characters that matched picked out."""
    hit = set(candidate.positions)
    return [
        (MATCH_STYLE if index in hit else "", char)
        for index, char in enumerate(candidate.text)
    ]


class SchemaCompleter(Completer):
    """Offer the names a source finds for the query as it is now.

    The source is asked for the fields and the objects to offer, and is told
    whether the user asked for the list or typed a character, so that it can
    keep the list shut for a word that has just been completed.
    """

    def __init__(
        self, source: Callable[[bool], tuple[Sequence[Field], Sequence[Object]]]
    ) -> None:
        self._source = source

    def get_completions(
        self, document: Document, complete_event: CompleteEvent
    ) -> Iterable[Completion]:
        word = word_before(document.text_before_cursor)
        if not word:
            return
        fields, objects = self._source(complete_event.completion_requested)
        for candidate in candidates(word, fields, objects):
            yield Completion(
                candidate.text,
                start_position=-len(word),
                display=marked(candidate),
                display_meta=candidate.meta,
            )
