"""The colours of the SOQL box.

A query is split into the pieces that are drawn in a colour: keywords,
strings and numbers. Everything else, field and table names included, is
drawn as it comes. Nothing here reads the cache or asks for anything, so the
colours come from the text alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.lexers import Lexer

from .complete import KEYWORDS

# The styles the pieces are drawn in; the colours themselves are the tool's.
KEYWORD_STYLE = "class:soql.keyword"
STRING_STYLE = "class:soql.string"
NUMBER_STYLE = "class:soql.number"

# Every word of every keyword, so GROUP BY colours both of its words.
KEYWORD_WORDS = frozenset(word for entry in KEYWORDS for word in entry.split())

# A string runs from its opening quote to its closing one, and a quote written
# as \' inside it does not end it; a string that is never closed runs to the
# end of the text. A date is one number, and a number never sits inside a
# name, so the digits of Amount1__c stay part of the name.
_TOKEN = re.compile(
    r"""
      (?P<string>'(?:\\.|[^'\\])*(?:'|\Z))
    | (?P<number>\d{4}-\d{2}-\d{2}|\d+(?:\.\d+)?(?![A-Za-z0-9_]))
    | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<other>.)
    """,
    re.VERBOSE | re.DOTALL,
)


def tokens(text: str) -> list[tuple[str, str]]:
    """The pieces of a query, each with the style it is drawn in.

    A piece with no style is drawn as the box draws it. Pieces that follow
    one another in the same style are joined, so a name and the space beside
    it come back as one piece.
    """
    pieces: list[tuple[str, str]] = []
    for match in _TOKEN.finditer(text):
        kind = match.lastgroup
        piece = match.group()
        if kind == "string":
            style = STRING_STYLE
        elif kind == "number":
            style = NUMBER_STYLE
        elif kind == "word" and piece.upper() in KEYWORD_WORDS:
            style = KEYWORD_STYLE
        else:
            style = ""
        if pieces and pieces[-1][0] == style:
            pieces[-1] = (style, pieces[-1][1] + piece)
        else:
            pieces.append((style, piece))
    return pieces


def _lines(pieces: list[tuple[str, str]]) -> list[StyleAndTextTuples]:
    """The pieces split into the lines they are drawn on."""
    lines: list[StyleAndTextTuples] = [[]]
    for style, text in pieces:
        for index, part in enumerate(text.split("\n")):
            if index:
                lines.append([])
            if part:
                lines[-1].append((style, part))
    return lines


class SoqlLexer(Lexer):
    """Draws the SOQL box: keywords, strings and numbers in their colours."""

    def lex_document(self, document: Document) -> Callable[[int], StyleAndTextTuples]:
        lines = _lines(tokens(document.text))

        def get_line(lineno: int) -> StyleAndTextTuples:
            if 0 <= lineno < len(lines):
                return list(lines[lineno])
            return []

        return get_line
