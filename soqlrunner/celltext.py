"""Mark the characters of a cell value that are easy to miss.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

from itertools import groupby

from prompt_toolkit.formatted_text import StyleAndTextTuples

# The style classes the interface gives a background to. The legend under the
# cell box uses the same two, so it cannot drift from the value.
SPACE = "class:cell.space"
NON_ASCII = "class:cell.nonascii"


def _style_of(char: str) -> str:
    """The class a character is drawn with."""
    if char == " " or char == "\t":
        return SPACE
    if ord(char) > 127:
        return NON_ASCII
    return ""


def marked_line(line: str) -> StyleAndTextTuples:
    """One line as fragments, every space, tab and non-ASCII run marked."""
    return [(style, "".join(chars)) for style, chars in groupby(line, key=_style_of)]


def wrap_value(text: str, width: int) -> list[str]:
    """The lines of a value, every character of it kept.

    A line break in the value starts a new line. A line is broken at the
    width, after the last space inside it when there is one, so a word is
    kept whole when it can be and no character is dropped.
    """
    width = max(1, width)
    lines: list[str] = []
    for paragraph in text.split("\n"):
        start = 0
        while start < len(paragraph):
            end = min(start + width, len(paragraph))
            if end < len(paragraph):
                cut = paragraph.rfind(" ", start, end)
                if cut > start:
                    end = cut + 1
            lines.append(paragraph[start:end])
            start = end
        if not paragraph:
            lines.append("")
    return lines
