"""Lay out the JSON in captured output, with its colons lined up.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import json
import re

# The output often holds other lines around the JSON, so the search for it
# starts at every "[" and "{" rather than at the first character.
_JSON_START = re.compile(r"[\[{]")
# One member of an object: its indent, its quoted key, and what follows the
# colon. Only a line that starts with a key counts, so a value never does.
_MEMBER = re.compile(r'^(?P<indent> *)"(?P<key>(?:[^"\\]|\\.)*)" *:(?P<rest>.*)$')


def _member(line: str) -> tuple[str, str, str] | None:
    """The indent, the key and the rest of a member line, or None."""
    found = _MEMBER.match(line)
    if found is None:
        return None
    return found["indent"], found["key"], found["rest"]


def _aligned(lines: list[str]) -> list[str]:
    """The lines of a JSON value with the colons of each indent lined up.

    Every key at one indent is padded to the widest key at that indent, so the
    colons of an object sit in one column even where a nested object sits
    between two of its keys.
    """
    members = [_member(line) for line in lines]
    widths: dict[str, int] = {}
    for member in members:
        if member is not None:
            indent, key, _rest = member
            widths[indent] = max(widths.get(indent, 0), len(key))
    out: list[str] = []
    for line, member in zip(lines, members):
        if member is None:
            out.append(line)
            continue
        indent, key, rest = member
        value = rest.strip()
        padding = " " * (widths[indent] - len(key) + 1)
        out.append(
            f'{indent}"{key}":{padding}{value}' if value else f'{indent}"{key}":'
        )
    return out


def formatted_lines(lines: list[str]) -> list[str]:
    """The output with every JSON value in it laid out and its colons aligned.

    A value is laid out the way json.dumps writes it with an indent of two, its
    keys in the order they came and characters outside ASCII kept as they are.
    Everything that is not a JSON value is left exactly as it was.
    """
    if not lines:
        return []
    text = "\n".join(lines)
    decoder = json.JSONDecoder()
    out: list[str] = []
    # Where the text that has not been written yet starts, and where the next
    # value is looked for. They part company when a brace turns out not to be
    # JSON, for that text is still to be written.
    position = 0
    search = 0
    while True:
        found = _JSON_START.search(text, search)
        if found is None:
            break
        start = found.start()
        try:
            value, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            search = start + 1
            continue
        before = text[position:start]
        if before:
            out.extend((before[:-1] if before.endswith("\n") else before).split("\n"))
        out.extend(
            _aligned(json.dumps(value, indent=2, ensure_ascii=False).split("\n"))
        )
        position = end
        search = end
    rest = text[position:]
    if rest:
        out.extend((rest[1:] if rest.startswith("\n") else rest).split("\n"))
    return out