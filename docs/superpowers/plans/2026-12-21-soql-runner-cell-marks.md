# SOQL Runner cell marks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the cell dialog marks spaces and tabs on a slightly lighter grey and non-ASCII characters on amber, keeps every character of the value, and says what the marks mean in a legend under the box.

**Architecture:** a new `soqlrunner/celltext.py` holds the two rules that can be wrong — wrapping a value without dropping a character, and marking a line — and the two style class names. `soqlrunner/tui.py` gives those classes a background, builds the dialog's rows with the two functions, and adds the legend line to the cell view.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Files are LF, written with `encoding="utf-8"`.
- No new dependencies.
- Tests live under `tests/` and run with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The space mark is the style class `class:cell.space`, drawn with `bg:#3c3c3c`; the non-ASCII mark is `class:cell.nonascii`, drawn with `bg:#6b4f1d`. A space and a tab are marked; every character above U+007F is marked; nothing else is.
- `wrap_text` in `soqlrunner/tablegrid.py` is not changed, and its tests keep passing.
- Only the cell dialog marks anything. The table, the search line and the other views are untouched.
- Commits are made as the repo's author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: `soqlrunner/celltext.py`

**Files:**
- Create: `soqlrunner/celltext.py`
- Test: `tests/test_celltext.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `SPACE = "class:cell.space"`, `NON_ASCII = "class:cell.nonascii"`, `marked_line(line: str) -> StyleAndTextTuples` and `wrap_value(text: str, width: int) -> list[str]`. Task 2 uses all four.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_celltext.py`:

```python
"""Tests for marking and wrapping the value a cell dialog shows."""

import unittest

from soqlrunner.celltext import NON_ASCII, SPACE, marked_line, wrap_value


class WrapValueTest(unittest.TestCase):
    def test_a_short_value_stays_on_one_line(self):
        self.assertEqual(wrap_value("alpha beta", 20), ["alpha beta"])

    def test_every_character_is_kept(self):
        text = "  two  spaces  and a long run of words that has to wrap  "

        lines = wrap_value(text, 7)

        self.assertEqual("".join(lines), text)

    def test_leading_spaces_are_kept(self):
        self.assertEqual(wrap_value("  Account", 20), ["  Account"])

    def test_a_line_breaks_after_a_space(self):
        self.assertEqual(wrap_value("alpha beta gamma", 10), ["alpha ", "beta gamma"])

    def test_a_long_word_is_broken_at_the_width(self):
        self.assertEqual(wrap_value("abcdefghij", 4), ["abcd", "efgh", "ij"])

    def test_a_line_break_in_the_value_starts_a_new_line(self):
        self.assertEqual(wrap_value("one\ntwo", 10), ["one", "two"])

    def test_an_empty_value_is_one_empty_line(self):
        self.assertEqual(wrap_value("", 10), [""])

    def test_a_width_below_one_becomes_one(self):
        self.assertEqual(wrap_value("ab", 0), ["a", "b"])


class MarkedLineTest(unittest.TestCase):
    def test_a_plain_line_is_one_fragment(self):
        self.assertEqual(marked_line("abc"), [("", "abc")])

    def test_a_space_is_marked(self):
        self.assertEqual(marked_line("a b"), [("", "a"), (SPACE, " "), ("", "b")])

    def test_a_tab_is_marked_like_a_space(self):
        self.assertEqual(marked_line("a\tb"), [("", "a"), (SPACE, "\t"), ("", "b")])

    def test_a_non_ascii_character_is_marked(self):
        self.assertEqual(marked_line("café"), [("", "caf"), (NON_ASCII, "é")])

    def test_a_run_of_one_kind_is_one_fragment(self):
        self.assertEqual(marked_line("a   b"), [("", "a"), (SPACE, "   "), ("", "b")])

    def test_an_empty_line_has_no_fragments(self):
        self.assertEqual(marked_line(""), [])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_celltext -v`

Expected: ERROR — `ModuleNotFoundError: No module named 'soqlrunner.celltext'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/celltext.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_celltext -v`

Expected: OK, 14 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/celltext.py tests/test_celltext.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: wrap and mark a cell value'
```

---
### Task 2: The dialog marks the value and shows the legend

**Files:**
- Modify: `soqlrunner/tui.py` — the imports, `STYLE`, `_cell_rows`, a new `_cell_legend_text` and the cell view
- Test: `tests/test_tui.py` — the import and `CellDialogTest`

**Interfaces:**
- Consumes: `SPACE`, `NON_ASCII`, `marked_line(line)` and `wrap_value(text, width)` from Task 1.
- Produces: `Tui._cell_legend_text() -> StyleAndTextTuples`. Nothing later uses it.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the import after `from soqlrunner.history import History`:

```python
from soqlrunner.celltext import NON_ASCII, SPACE
```

and add these three tests to `CellDialogTest`, after `test_an_empty_cell_says_so`:

```python
    async def test_a_space_in_the_value_is_marked(self):
        records = '[{"Name": "First Second"}]'

        tui = await self.table_tui([ENTER], records=records)

        rows = tui._cell_rows(5, 80)

        self.assertEqual(rows[0], [("", "First"), (SPACE, " "), ("", "Second")])

    async def test_a_non_ascii_character_in_the_value_is_marked(self):
        records = '[{"Name": "café"}]'

        tui = await self.table_tui([ENTER], records=records)

        rows = tui._cell_rows(5, 80)

        self.assertEqual(rows[0], [("", "caf"), (NON_ASCII, "é")])

    async def test_the_legend_says_what_the_marks_mean(self):
        tui = await self.table_tui([ENTER])

        legend = tui._cell_legend_text()
        styles = [style for style, _text in legend]

        self.assertIn("space or tab", row_text(legend))
        self.assertIn("non-ASCII", row_text(legend))
        self.assertIn(SPACE, styles)
        self.assertIn(NON_ASCII, styles)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.CellDialogTest -v`

Expected: FAIL on the three new tests — the value is drawn as plain text and there is no `_cell_legend_text`.

- [ ] **Step 3: Mark the value and add the legend**

In `soqlrunner/tui.py`, change the tablegrid import, which no longer needs `wrap_text`:

```python
from .tablegrid import TableGrid
```

and add the new import beside it:

```python
from .celltext import NON_ASCII, SPACE, marked_line, wrap_value
```

In `STYLE`, after `"cell.selected": "reverse",`, add:

```python
        "cell.space": "bg:#3c3c3c",
        "cell.nonascii": "bg:#6b4f1d",
```

Replace `_cell_rows` with:

```python
    def _cell_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own size is only known here, so it is kept for the page
        # keys, and the top is clamped to what the wrapped value holds.
        self._cell_height = max(1, height)
        lines = wrap_value(self._cell_value, max(1, width))
        most = max(len(lines) - self._cell_height, 0)
        self._cell_top = min(max(self._cell_top, 0), most)
        return [
            marked_line(line)
            for line in lines[self._cell_top : self._cell_top + self._cell_height]
        ]
```

Add the legend next to `_cell_hint_text`:

```python
    def _cell_legend_text(self) -> StyleAndTextTuples:
        """What the marks in the value mean."""
        return [
            (SPACE, "   "),
            ("class:hint", " space or tab   "),
            (NON_ASCII, " é "),
            ("class:hint", " non-ASCII"),
        ]
```

and put its line into the cell view, between the box and the hint line:

```python
        cell_view = HSplit(
            [
                self.cell_box,
                Window(FormattedTextControl(self._cell_legend_text), height=1),
                Window(FormattedTextControl(self._cell_hint_text), height=1),
            ]
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.CellDialogTest -v`

Expected: OK, 11 tests.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. It takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark spaces and non-ASCII characters in the cell dialog'
```

---

### Task 3: The README

**Files:**
- Modify: `README.md` — the paragraph that starts "Enter on a cell opens a full-screen box"

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Describe the marks**

In `README.md`, replace this paragraph:

```markdown
Enter on a cell opens a full-screen box titled with the column name, `row N of
M` and how many characters the value holds, where M counts the data rows of
the table. The value is wrapped to the box and scrolls with Up, Down, PageUp
and PageDown, and Ctrl+Home and Ctrl+End take it to the top and the bottom.
Enter or Esc closes it and leaves the bar where it was. An empty
cell shows `(empty)`.
```

with:

```markdown
Enter on a cell opens a full-screen box titled with the column name, `row N of
M` and how many characters the value holds, where M counts the data rows of
the table. The value is wrapped to the box and scrolls with Up, Down, PageUp
and PageDown, and Ctrl+Home and Ctrl+End take it to the top and the bottom.
Enter or Esc closes it and leaves the bar where it was. An empty
cell shows `(empty)`.

Every character of the value is shown: a line is broken at the width of the
box, after a space where it can be, and nothing is dropped. Spaces and tabs
are drawn on a slightly lighter grey background and every character outside
ASCII on an amber one, so a trailing space or an accented letter cannot hide.
The line under the box says which mark is which.
```

- [ ] **Step 2: Check the file**

Run: `python -c "import pathlib; text = pathlib.Path('README.md').read_text(encoding='utf-8'); assert 'every character outside' in text; print('README ok')"`

Expected: `README ok`.

- [ ] **Step 3: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the marks in the cell dialog'
```

---

## Finishing

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips. The suite takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 2: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.
