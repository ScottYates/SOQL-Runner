# Syntax Highlighting in the SOQL Box — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The SOQL box colours keywords, strings and numbers as a query is typed, in the tool's own colours, leaving every name as it is.

**Architecture:** A new module `soqlrunner/highlight.py` splits a query into pieces with one regular expression and hands them out line by line through a prompt_toolkit `Lexer`. The editor's `TextArea` is given that lexer, and `STYLE` gains the three classes the pieces name. Nothing reads the cache, so there is nothing to refresh when the login or the table changes.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`Lexer`, `Document`, `StyleAndTextTuples`, `TextArea(lexer=...)`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-soql-highlighting-design.md`.
- Keywords are every word of every entry in `complete.KEYWORDS`, matched without regard to case, and only outside a string.
- A string runs from its opening quote to its closing quote, a quote written as `\'` does not end it, an unclosed string runs to the end of the text, and a string may run over more than one line.
- A number is a whole number, a decimal, or a date such as `2026-01-01` as one piece. Digits inside a name are not a number.
- Field and table names, punctuation and spaces are left unstyled.
- The colours are `soql.keyword` (cyan, bold), `soql.string` (green) and `soql.number` (yellow).
- Only the SOQL box is given the lexer. No other box changes.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes. The page keys and this highlighting go up together in the last step, after the whole suite has run.

---

### Task 1: the pieces and the lexer

**Files:**
- Create: `soqlrunner/highlight.py`
- Test: `tests/test_highlight.py` (new file)

**Interfaces:**
- Consumes: `KEYWORDS` from `soqlrunner/complete.py`.
- Produces: `KEYWORD_STYLE`, `STRING_STYLE`, `NUMBER_STYLE` (`str`), `KEYWORD_WORDS` (`frozenset[str]`), `tokens(text: str) -> list[tuple[str, str]]`, and `SoqlLexer`, a `prompt_toolkit.lexers.Lexer` whose `lex_document(document)` returns `Callable[[int], StyleAndTextTuples]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_highlight.py` with this content:

```python
"""Tests for the colours of the SOQL box."""

import unittest

from prompt_toolkit.document import Document

from soqlrunner.complete import KEYWORDS
from soqlrunner.highlight import (
    KEYWORD_STYLE,
    KEYWORD_WORDS,
    NUMBER_STYLE,
    STRING_STYLE,
    SoqlLexer,
    tokens,
)


class TokensTest(unittest.TestCase):
    """The pieces a query is split into."""

    def test_a_keyword_is_one_coloured_piece(self):
        self.assertEqual(tokens("SELECT"), [(KEYWORD_STYLE, "SELECT")])

    def test_a_keyword_is_coloured_in_any_case(self):
        self.assertEqual(tokens("select"), [(KEYWORD_STYLE, "select")])

    def test_both_words_of_a_two_word_keyword_are_coloured(self):
        self.assertEqual(
            tokens("GROUP BY"),
            [(KEYWORD_STYLE, "GROUP"), ("", " "), (KEYWORD_STYLE, "BY")],
        )

    def test_every_word_of_every_keyword_is_coloured(self):
        for word in KEYWORD_WORDS:
            with self.subTest(word=word):
                self.assertEqual(tokens(word), [(KEYWORD_STYLE, word)])

    def test_every_word_of_every_keyword_is_a_keyword_word(self):
        for entry in KEYWORDS:
            for word in entry.split():
                with self.subTest(word=word):
                    self.assertIn(word, KEYWORD_WORDS)

    def test_a_name_is_left_as_it_is(self):
        self.assertEqual(tokens("Id"), [("", "Id")])

    def test_a_string_is_one_piece(self):
        self.assertEqual(tokens("'hello'"), [(STRING_STYLE, "'hello'")])

    def test_a_keyword_inside_a_string_stays_a_string(self):
        self.assertEqual(tokens("'select 1'"), [(STRING_STYLE, "'select 1'")])

    def test_a_quoted_quote_does_not_end_a_string(self):
        self.assertEqual(tokens(r"'it\'s'"), [(STRING_STYLE, r"'it\'s'")])

    def test_a_string_that_is_never_closed_runs_to_the_end(self):
        self.assertEqual(tokens("'abc"), [(STRING_STYLE, "'abc")])

    def test_a_string_may_run_over_two_lines(self):
        self.assertEqual(tokens("'a\nb'"), [(STRING_STYLE, "'a\nb'")])

    def test_a_whole_number_is_one_piece(self):
        self.assertEqual(tokens("10"), [(NUMBER_STYLE, "10")])

    def test_a_decimal_is_one_piece(self):
        self.assertEqual(tokens("1.5"), [(NUMBER_STYLE, "1.5")])

    def test_a_date_is_one_piece(self):
        self.assertEqual(tokens("2026-01-01"), [(NUMBER_STYLE, "2026-01-01")])

    def test_digits_inside_a_name_are_not_a_number(self):
        self.assertEqual(tokens("Amount1__c"), [("", "Amount1__c")])

    def test_a_query_keeps_every_character(self):
        query = (
            "SELECT Id, Name FROM Account WHERE Name = 'a b' "
            "AND Amount > 1.5 LIMIT 10"
        )

        self.assertEqual("".join(text for _style, text in tokens(query)), query)


class SoqlLexerTest(unittest.TestCase):
    """The lines the box asks the lexer for."""

    def line(self, text, lineno):
        return SoqlLexer().lex_document(Document(text))(lineno)

    def test_the_first_line_comes_back_in_pieces(self):
        self.assertEqual(
            self.line("SELECT Id\nFROM Account", 0),
            [(KEYWORD_STYLE, "SELECT"), ("", " Id")],
        )

    def test_a_later_line_comes_back_in_pieces(self):
        self.assertEqual(
            self.line("SELECT Id\nFROM Account", 1),
            [(KEYWORD_STYLE, "FROM"), ("", " Account")],
        )

    def test_a_line_past_the_end_is_empty(self):
        self.assertEqual(self.line("SELECT", 5), [])

    def test_an_empty_query_has_an_empty_first_line(self):
        self.assertEqual(self.line("", 0), [])

    def test_a_string_that_runs_over_two_lines_is_split(self):
        self.assertEqual(self.line("'a\nb'", 0), [(STRING_STYLE, "'a")])
        self.assertEqual(self.line("'a\nb'", 1), [(STRING_STYLE, "b'")])

    def test_the_pieces_of_a_line_cover_the_line(self):
        text = "SELECT Id FROM Account WHERE Name = 'x' LIMIT 1"

        pieces = self.line(text, 0)

        self.assertEqual("".join(piece for _style, piece in pieces), text)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_highlight`

Expected: ERROR for every test, `ModuleNotFoundError: No module named 'soqlrunner.highlight'`. The module the spec asks for does not exist yet, which is the feature missing; there is no typo to fix.

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/highlight.py` with this content:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_highlight`

Expected: PASS, 22 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/highlight.py tests/test_highlight.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: colour the keywords, strings and numbers of a query"
```

---

### Task 2: the SOQL box uses it

**Files:**
- Modify: `soqlrunner/tui.py`
  - the imports (`soqlrunner/tui.py:36-46`)
  - `STYLE` (`soqlrunner/tui.py:90-129`)
  - the editor `TextArea` (`soqlrunner/tui.py:841-846`)
- Test: `tests/test_tui.py` — the import block and a new `EditorHighlightTest` at the end of the file

**Interfaces:**
- Consumes: `SoqlLexer`, `KEYWORD_STYLE`, `STRING_STYLE`, `NUMBER_STYLE` from Task 1; `STYLE`, `ENTER` and `make_settings` already in `tests/test_tui.py`.
- Produces: `tui.editor.lexer`, a `SoqlLexer`; the three style classes in `STYLE`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add this import directly after `from soqlrunner.cache import ResultCache, default_cache_path`:

```python
from soqlrunner.highlight import (
    KEYWORD_STYLE,
    NUMBER_STYLE,
    STRING_STYLE,
    SoqlLexer,
)
```

Then add this class at the end of the file:

```python
class EditorHighlightTest(TuiTestCase):
    """The colours of the SOQL box."""

    async def test_the_editor_carries_the_soql_lexer(self):
        tui = await self.drive([ENTER, "SELECT"], settings=make_settings(self.tmp))

        self.assertIsInstance(tui.editor.lexer, SoqlLexer)

    async def test_a_typed_query_comes_back_coloured(self):
        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Name = 'x' LIMIT 1"],
            settings=make_settings(self.tmp),
        )

        pieces = tui.editor.lexer.lex_document(tui.editor.buffer.document)(0)

        self.assertEqual([style for style, _text in pieces].count(KEYWORD_STYLE), 4)
        self.assertIn((STRING_STYLE, "'x'"), pieces)
        self.assertIn((NUMBER_STYLE, "1"), pieces)

    def test_the_colours_are_in_the_style(self):
        rules = dict(STYLE.style_rules)

        self.assertEqual(rules["soql.keyword"], "ansicyan bold")
        self.assertEqual(rules["soql.string"], "ansigreen")
        self.assertEqual(rules["soql.number"], "ansiyellow")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorHighlightTest`

Expected: FAILED — one failure and two errors of 3 tests. `test_the_editor_carries_the_soql_lexer` fails with `AssertionError: None is not an instance of <class 'soqlrunner.highlight.SoqlLexer'>`; `test_a_typed_query_comes_back_coloured` errors with `AttributeError: 'NoneType' object has no attribute 'lex_document'`; `test_the_colours_are_in_the_style` errors with `KeyError: 'soql.keyword'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, make these three edits.

1. Add the import directly after `from .fuzzy import FuzzyMatch, fuzzy_filter, fuzzy_ranks`:

```python
from .highlight import SoqlLexer
```

2. In `STYLE`, directly after `"match.editor": "ansigreen bold",` add:

```python
        "soql.keyword": "ansicyan bold",
        "soql.string": "ansigreen",
        "soql.number": "ansiyellow",
```

3. Give the editor the lexer:

```python
        self.editor = TextArea(
            multiline=True,
            wrap_lines=True,
            height=Dimension(min=3, weight=6),
            lexer=SoqlLexer(),
            completer=SchemaCompleter(self._completion_sources),
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorHighlightTest`

Expected: PASS, 3 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: colour the SOQL box as a query is typed"
```

---

### Task 3: the README, the whole suite, the push

**Files:**
- Modify: `README.md` — a new section after "Completing names in the query"

**Interfaces:**
- Consumes: the commits from Tasks 1 and 2, and the page keys already committed.
- Produces: the push of both changes to `main`.

- [ ] **Step 1: Add the section**

In `README.md`, directly before the line `## Sending the table to SQL Server`, add:

```markdown
## Colours in the query

The SOQL box colours the query as you type it: keywords in bold cyan, quoted
strings in green, and numbers, decimals and dates such as `2026-01-01` in
yellow. Field and table names are left as they are, and nothing inside a
quoted string is picked out. The colours come from the text alone, so they
need no login and no cached schema.
```

- [ ] **Step 2: Run the tests of the change**

Run: `python -m unittest tests.test_highlight tests.test_tui.EditorHighlightTest`

Expected: PASS, 25 tests.

- [ ] **Step 3: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/highlight.py soqlrunner/tui.py tests/test_highlight.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 4: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the colours of the query"
```

- [ ] **Step 5: Run the whole suite**

Run in the background, for it takes about eight minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. Do not push until it has finished and passed.

- [ ] **Step 6: Push both changes**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- The plan's test file imported `KEYWORDS` and never used it. The build added `test_every_word_of_every_keyword_is_a_keyword_word`, which checks that every word of every entry of `KEYWORDS` is in `KEYWORD_WORDS`, so the two cannot drift apart. The counts in the steps above count that test.