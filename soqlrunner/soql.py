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
    whitespace that surrounds it. table_start and table_end are the places of
    the table name itself.
    """

    start: int
    end: int
    table: str
    table_start: int = 0
    table_end: int = 0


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
        offset = len(query[end:]) - len(rest)
        return SelectList(
            select_end,
            start,
            match.group(0),
            end + offset + match.start(),
            end + offset + match.end(),
        )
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
    if not core:
        # An empty list is nothing but the whitespace around it, and that
        # whitespace is both the lead and the trail. One space on each side
        # keeps the names from being wrapped in it twice.
        lead = " "
        trail = " "
        new_core = joined
    elif core == "*":
        # A star cannot be combined with names, so the chosen names take its
        # place.
        new_core = joined
    elif core.endswith(","):
        new_core = f"{core} {joined}"
    else:
        new_core = f"{core}, {joined}"
    text = query[: found.start] + lead + new_core + trail + query[found.end :]
    return text, found.start + len(lead) + len(new_core)


def remove_fields(query: str, names: Iterable[str]) -> tuple[str, int] | None:
    """Take names out of the field list. Returns the new query and the cursor spot.

    A whole part of the list goes when it is one of the names, whatever its
    case. The parts that are left keep their order, and the whitespace around
    the list is kept. The cursor spot is the end of the field list. None comes
    back when the query has no table or when nothing was removed, so the caller
    can tell that nothing changed.
    """
    found = find_select(query)
    if found is None:
        return None
    wanted = {name.strip().lower() for name in names if name.strip()}
    if not wanted:
        return None

    body = query[found.start : found.end]
    parts = _split_parts(body)
    present = [part.strip() for part in parts if part.strip()]
    kept = [part for part in present if part.lower() not in wanted]
    if len(kept) == len(present):
        return None

    lead = body[: len(body) - len(body.lstrip())]
    trail = body[len(body.rstrip()) :]
    core = ", ".join(kept)
    text = query[: found.start] + lead + core + trail + query[found.end :]
    return text, found.start + len(lead) + len(core)


def _select_and_from(query: str) -> tuple[int | None, int | None]:
    """The end of the first SELECT and the end of the first FROM after it.

    Either is None when the query does not hold that word outside quotes and
    brackets.
    """
    select_end = None
    for _start, end, word in _words_outside(query):
        if select_end is None:
            if word.lower() == "select":
                select_end = end
            continue
        if word.lower() == "from":
            return select_end, end
    return select_end, None


def table_problem(query: str) -> str | None:
    """Why a table cannot be put in this query, or None when it can.

    The reasons are the ones set_table() refuses: no SELECT at all, or a FROM
    that already holds something a table name cannot replace, such as a
    subquery.
    """
    if find_select(query) is not None:
        return None
    select_end, from_end = _select_and_from(query)
    if select_end is None:
        return "The query has no SELECT to put a table in."
    if from_end is not None and query[from_end:].strip():
        return "The query's FROM already holds something a table name cannot replace."
    return None


def set_table(query: str, name: str) -> tuple[str, int] | None:
    """Name the table the query reads from. Returns the new query and the cursor spot.

    The name replaces the table the query already has, and the cursor spot is
    the end of the new name. A query with a SELECT and no FROM gets
    ` FROM <name>` at its end, and a FROM with nothing after it yet gets the
    name right after it. None comes back when the name cannot be placed: no
    SELECT at all, or a FROM that already holds something else, such as a
    subquery.
    """
    found = find_select(query)
    if found is not None:
        text = query[: found.table_start] + name + query[found.table_end :]
        return text, found.table_start + len(name)
    select_end, from_end = _select_and_from(query)
    if select_end is None:
        return None
    if from_end is None:
        text = query.rstrip() + f" FROM {name}"
        return text, len(text)
    if query[from_end:].strip():
        # A FROM that already holds something has nothing to replace.
        return None
    # Nothing follows the FROM yet, so the name goes where the table goes.
    text = query[:from_end] + f" {name}"
    return text, len(text)
