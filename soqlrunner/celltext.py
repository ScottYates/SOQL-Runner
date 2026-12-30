"""Mark the characters of a cell value that are easy to miss.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import unicodedata
from itertools import groupby

from prompt_toolkit.formatted_text import StyleAndTextTuples

# The style classes the interface gives a background to. The legend under the
# cell box uses the same two, so it cannot drift from the value.
SPACE = "class:cell.space"
NON_ASCII = "class:cell.nonascii"
# The class a character under the cursor is drawn with, on top of its mark.
CURSOR = "class:cell.selected"

# Unicode gives the control characters no official name, only an alias, and
# unicodedata.name() reports none for them. These are the aliases, so a tab
# can still be named; tests/test_celltext.py checks each one of them against
# unicodedata.lookup().
_CONTROL_NAMES = {
    "\x00": "NULL",
    "\x01": "START OF HEADING",
    "\x02": "START OF TEXT",
    "\x03": "END OF TEXT",
    "\x04": "END OF TRANSMISSION",
    "\x05": "ENQUIRY",
    "\x06": "ACKNOWLEDGE",
    "\x07": "ALERT",
    "\x08": "BACKSPACE",
    "\x09": "CHARACTER TABULATION",
    "\x0A": "LINE FEED",
    "\x0B": "LINE TABULATION",
    "\x0C": "FORM FEED",
    "\x0D": "CARRIAGE RETURN",
    "\x0E": "SHIFT OUT",
    "\x0F": "SHIFT IN",
    "\x10": "DATA LINK ESCAPE",
    "\x11": "DEVICE CONTROL ONE",
    "\x12": "DEVICE CONTROL TWO",
    "\x13": "DEVICE CONTROL THREE",
    "\x14": "DEVICE CONTROL FOUR",
    "\x15": "NEGATIVE ACKNOWLEDGE",
    "\x16": "SYNCHRONOUS IDLE",
    "\x17": "END OF TRANSMISSION BLOCK",
    "\x18": "CANCEL",
    "\x19": "END OF MEDIUM",
    "\x1A": "SUBSTITUTE",
    "\x1B": "ESCAPE",
    "\x1C": "INFORMATION SEPARATOR FOUR",
    "\x1D": "INFORMATION SEPARATOR THREE",
    "\x1E": "INFORMATION SEPARATOR TWO",
    "\x1F": "INFORMATION SEPARATOR ONE",
    "\x7F": "DELETE",
    "\x80": "PADDING CHARACTER",
    "\x81": "HIGH OCTET PRESET",
    "\x82": "BREAK PERMITTED HERE",
    "\x83": "NO BREAK HERE",
    "\x84": "INDEX",
    "\x85": "NEXT LINE",
    "\x86": "START OF SELECTED AREA",
    "\x87": "END OF SELECTED AREA",
    "\x88": "CHARACTER TABULATION SET",
    "\x89": "CHARACTER TABULATION WITH JUSTIFICATION",
    "\x8A": "LINE TABULATION SET",
    "\x8B": "PARTIAL LINE FORWARD",
    "\x8C": "PARTIAL LINE BACKWARD",
    "\x8D": "REVERSE LINE FEED",
    "\x8E": "SINGLE SHIFT TWO",
    "\x8F": "SINGLE SHIFT THREE",
    "\x90": "DEVICE CONTROL STRING",
    "\x91": "PRIVATE USE ONE",
    "\x92": "PRIVATE USE TWO",
    "\x93": "SET TRANSMIT STATE",
    "\x94": "CANCEL CHARACTER",
    "\x95": "MESSAGE WAITING",
    "\x96": "START OF GUARDED AREA",
    "\x97": "END OF GUARDED AREA",
    "\x98": "START OF STRING",
    "\x99": "SINGLE GRAPHIC CHARACTER INTRODUCER",
    "\x9A": "SINGLE CHARACTER INTRODUCER",
    "\x9B": "CONTROL SEQUENCE INTRODUCER",
    "\x9C": "STRING TERMINATOR",
    "\x9D": "OPERATING SYSTEM COMMAND",
    "\x9E": "PRIVACY MESSAGE",
    "\x9F": "APPLICATION PROGRAM COMMAND",
}


def _style_of(char: str) -> str:
    """The class a character is drawn with."""
    if char == " " or char == "\t":
        return SPACE
    if ord(char) > 127:
        return NON_ASCII
    return ""


def describe_char(char: str) -> str:
    """One character as the dialog describes it.

    A character with a glyph is shown, then its code point, its number,
    whether it is ASCII, and its Unicode name:
    `é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE`. A character
    with no glyph - a space, a tab, a control - has no glyph slot:
    `U+0009  9  ASCII  CHARACTER TABULATION`. A control character is named
    by its Unicode alias; a character with no name at all ends at the code
    point.
    """
    code = ord(char)
    parts = [] if not char.isprintable() or char.isspace() else [char]
    parts.append(f"U+{code:04X}")
    parts.append(str(code))
    parts.append("ASCII" if code < 128 else "non-ASCII")
    name = unicodedata.name(char, "") or _CONTROL_NAMES.get(char, "")
    if name:
        parts.append(name)
    return "  ".join(parts)


def line_spans(value: str, width: int) -> list[tuple[int, int]]:
    """Where every wrapped line starts and ends in the value.

    The spans are the places of the characters the line holds, so a place in
    the value can be turned into the line it sits on and its offset in it. A
    line break of the value is in no span.
    """
    spans = []
    place = 0
    for line in wrap_value(value, width):
        spans.append((place, place + len(line)))
        place += len(line)
        if place < len(value) and value[place] == "\n":
            place += 1
    return spans


def marked_line(line: str, cursor: int | None = None) -> StyleAndTextTuples:
    """One line as fragments, every space, tab and non-ASCII run marked.

    The character at `cursor`, when there is one, also carries the cursor
    class, so it is drawn as the selected character and keeps its mark.
    """

    def style_at(place: tuple[int, str]) -> str:
        index, char = place
        style = _style_of(char)
        if index == cursor:
            return f"{style} {CURSOR}".strip()
        return style

    return [
        (style, "".join(char for _index, char in group))
        for style, group in groupby(enumerate(line), key=style_at)
    ]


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