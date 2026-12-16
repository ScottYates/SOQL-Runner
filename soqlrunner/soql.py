"""Read a SOQL query: which table it queries and where its field list sits.

Nothing here validates the query. It only finds the first SELECT and the first
FROM that are not inside a quoted string or a subquery, so a word such as
`from` in a string literal or inside a subquery is never mistaken for the
clause that names the table.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class SelectList:
    """The field list of a query: the text between SELECT and FROM.

    start is the index just after the SELECT keyword and end is the index of
    the FROM keyword, so query[start:end] is the field list with the
    whitespace that surrounds it.
    """

    start: int
    end: int
    table: str


def _words_outside(query: str) -> Iterator[tuple[int, int, str]]:
    """Yield (start, end, word) for every word outside quotes and brackets."""
    depth = 0
    quoted = False
    index = 0
    length = len(query)
    while index < length:
        char = query[index]
        if quoted:
            if char == "'":
                quoted = False
            index += 1
            continue
        if char == "'":
            quoted = True
            index += 1
            continue
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")":
            depth = max(0, depth - 1)
            index += 1
            continue
        match = _WORD.match(query, index)
        if match is not None:
            if depth == 0:
                yield match.start(), match.end(), match.group(0)
            index = match.end()
            continue
        index += 1


def find_select(query: str) -> SelectList | None:
    """The first SELECT and the first FROM outside quotes and brackets.

    None when there is no SELECT, no FROM after it, no identifier after the
    FROM, or a subquery where the table should be.
    """
    select_end = None
    for start, end, word in _words_outside(query):
        if select_end is None:
            if word.lower() == "select":
                select_end = end
            continue
        if word.lower() != "from":
            continue
        rest = query[end:].lstrip()
        if rest.startswith("("):
            return None
        match = _IDENTIFIER.match(rest)
        if match is None:
            return None
        return SelectList(select_end, start, match.group(0))
    return None


def table_name(query: str) -> str | None:
    """The table the query reads from, or None when it cannot be told."""
    found = find_select(query)
    return None if found is None else found.table


def _split_parts(text: str) -> list[str]:
    """Split on the commas that are outside quotes and brackets."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    quoted = False
    for char in text:
        if quoted:
            current.append(char)
            if char == "'":
                quoted = False
            continue
        if char == "'":
            quoted = True
            current.append(char)
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return parts


def field_names(query: str) -> tuple[str, ...]:
    """The parts of the field list, trimmed, without the empty ones."""
    found = find_select(query)
    if found is None:
        return ()
    parts = (part.strip() for part in _split_parts(query[found.start : found.end]))
    return tuple(part for part in parts if part)


def add_fields(query: str, names: Iterable[str]) -> tuple[str, int] | None:
    """Add names to the field list. Returns the new query and the cursor spot.

    The names are added in the order they are given, and a name already in the
    list, whatever its case, is skipped. None comes back when the query has no
    table or when every name was already there, so the caller can tell that
    nothing changed.
    """
    found = find_select(query)
    if found is None:
        return None
    present = {name.lower() for name in field_names(query)}
    chosen: list[str] = []
    for name in names:
        text = name.strip()
        if not text or text.lower() in present:
            continue
        present.add(text.lower())
        chosen.append(text)
    if not chosen:
        return None

    body = query[found.start : found.end]
    core = body.strip()
    lead = body[: len(body) - len(body.lstrip())]
    trail = body[len(body.rstrip()) :]
    joined = ", ".join(chosen)
    if not core or core == "*":
        # An empty list has nothing to add to, and `*` cannot be combined
        # with names, so the chosen names take its place.
        new_core = joined
    elif core.endswith(","):
        new_core = f"{core} {joined}"
    else:
        new_core = f"{core}, {joined}"
    text = query[: found.start] + lead + new_core + trail + query[found.end :]
    return text, found.start + len(lead) + len(new_core)
