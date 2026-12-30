# Character Cursor in the Cell Dialog — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The cell dialog gains a cursor on one character of the value, and a line under the value says what that character is: its glyph when it has one, its code point, its number, whether it is ASCII, and its Unicode name.

**Architecture:** `celltext.py` keeps the rules and stays free of any terminal: `describe_char()` writes the inspector line, `line_spans()` turns a place in the value into the line it sits on, and `marked_line()` gains an optional cursor. `tui.py` holds `_cell_index`, moves it from the keys, keeps its line in view while drawing, and draws the inspector line.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unicodedata` from the standard library, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-cell-character-cursor-design.md`.
- The cursor starts on the first character, never sits on a line break, and the pane always scrolls just far enough to keep its line in view.
- The inspector wording is `<glyph>  U+XXXX  <number>  ASCII|non-ASCII  <NAME>`, with the parts two spaces apart. A character with no glyph - a space, a tab, a control - has no glyph slot; a character with no Unicode name ends at the code point.
- A character is ASCII when `ord(char) < 128`, the rule the marks already use.
- An empty cell has no cursor and the line says `the cell is empty`.
- The keys are Left / Right, Up / Down, Home / End, Ctrl+Home / Ctrl+End and PgUp / PgDn. Enter and Esc still close the dialog and the catch-all still swallows every other key.
- The marks, the legend, the wrapping and the cell title are untouched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes in its last step.

---

### Task 1: the rules in celltext.py

**Files:**
- Modify: `soqlrunner/celltext.py` - the constant `CURSOR`, and `describe_char()`, `line_spans()` and a new `cursor` argument on `marked_line()`
- Test: `tests/test_celltext.py` - `DescribeCharTest`, `LineSpansTest` and `MarkedLineCursorTest`

**Interfaces:**
- Consumes: `wrap_value(value, width)`, `_style_of(char)`, `SPACE`, `NON_ASCII`.
- Produces: `CURSOR = "class:cell.selected"`, `describe_char(char: str) -> str`, `line_spans(value: str, width: int) -> list[tuple[int, int]]`, `marked_line(line: str, cursor: int | None = None) -> StyleAndTextTuples`.

- [ ] **Step 1: Write the failing tests**

```python
class DescribeCharTest(unittest.TestCase):
    def test_a_letter_with_a_glyph_is_shown(self):
        self.assertEqual(
            describe_char("a"), "a  U+0061  97  ASCII  LATIN SMALL LETTER A"
        )

    def test_a_non_ascii_letter_is_shown(self):
        self.assertEqual(
            describe_char("é"),
            "é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE",
        )

    def test_a_space_has_no_glyph(self):
        self.assertEqual(describe_char(" "), "U+0020  32  ASCII  SPACE")

    def test_a_tab_has_no_glyph(self):
        self.assertEqual(
            describe_char("\t"), "U+0009  9  ASCII  CHARACTER TABULATION"
        )

    def test_a_character_with_no_name_ends_at_the_code_point(self):
        self.assertEqual(describe_char("\u0378"), "U+0378  888  non-ASCII")


class LineSpansTest(unittest.TestCase):
    def test_the_spans_follow_the_wrapped_lines(self):
        self.assertEqual(line_spans("abcdefghij", 4), [(0, 4), (4, 8), (8, 10)])

    def test_a_line_break_is_in_no_span(self):
        self.assertEqual(line_spans("ab\ncd", 10), [(0, 2), (3, 5)])

    def test_an_empty_line_has_an_empty_span(self):
        self.assertEqual(line_spans("a\n\nb", 10), [(0, 1), (2, 2), (3, 4)])


class MarkedLineCursorTest(unittest.TestCase):
    def test_no_cursor_marks_nothing_extra(self):
        self.assertEqual(marked_line("café"), [("", "caf"), (NON_ASCII, "é")])

    def test_a_plain_character_under_the_cursor(self):
        self.assertEqual(marked_line("ab", 1), [("", "a"), (CURSOR, "b")])

    def test_a_marked_character_under_the_cursor_keeps_its_mark(self):
        self.assertEqual(
            marked_line("café", 3),
            [("", "caf"), (NON_ASCII + " " + CURSOR, "é")],
        )

    def test_a_cursor_past_the_line_is_left_out(self):
        self.assertEqual(marked_line("ab", 5), [("", "ab")])
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_celltext
```

Expected: the new tests error with `ImportError: cannot import name 'describe_char'`.

- [ ] **Step 3: Write the rules**

```python
import unicodedata

# The class a character under the cursor is drawn with, on top of its mark.
CURSOR = "class:cell.selected"


def describe_char(char: str) -> str:
    """One character as the dialog describes it.

    A character with a glyph is shown, then its code point, its number,
    whether it is ASCII, and its Unicode name:
    `é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE`. A character
    with no glyph - a space, a tab, a control - has no glyph slot:
    `U+0009  9  ASCII  CHARACTER TABULATION`. A character with no Unicode
    name ends at the code point.
    """
    code = ord(char)
    parts = [] if not char.isprintable() or char.isspace() else [char]
    parts.append(f"U+{code:04X}")
    parts.append(str(code))
    parts.append("ASCII" if code < 128 else "non-ASCII")
    name = unicodedata.name(char, "")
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
```

`marked_line` keeps its grouping and gains the cursor:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_celltext
```

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/celltext.py tests/test_celltext.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: describe a character and find its line in the cell text"
```

---

### Task 2: the cursor in the dialog

**Files:**
- Modify: `soqlrunner/tui.py` - the state next to `_cell_value` (`soqlrunner/tui.py:779`), `open_cell()`, `_cell_rows()`, the scroll helpers (`soqlrunner/tui.py:1501`), a new `_cell_inspect_text()`, the cell view layout (`soqlrunner/tui.py:1016`) and the cell bindings (`soqlrunner/tui.py:3906`)
- Test: `tests/test_tui.py` - `CellDialogTest`, whose arrow and Ctrl+Home/Ctrl+End tests change meaning

**Interfaces:**
- Consumes: `describe_char`, `line_spans`, `marked_line(line, cursor)` and `CURSOR` from Task 1; `EMPTY_CELL` from `soqlrunner.tablegrid`.
- Produces: `_cell_index`, `_cell_width`, `_cell_empty`, `_cell_places()`, `_move_cell_cursor(step)`, `_move_cell_cursor_line(step)`, `_jump_cell_cursor(last)`, `_jump_cell_cursor_edge(last)`, `_page_cell_cursor(direction)`, `_cell_line(spans)`, `_reveal_cell_cursor(spans)` and `_cell_inspect_text()`.

- [ ] **Step 1: Write the failing tests**

In `CellDialogTest`, replace `test_the_arrows_scroll_the_dialog` with a test that the arrows move the cursor a line, and add:

```python
    async def test_the_cursor_starts_on_the_first_character(self):
        tui = await self.table_tui([ENTER])

        self.assertEqual(tui._cell_index, 0)
        self.assertIn("DIGIT ZERO", row_text(tui._cell_inspect_text()))

    async def test_right_and_left_move_the_cursor(self):
        tui = await self.table_tui([ENTER, RIGHT, RIGHT])

        self.assertEqual(tui._cell_index, 2)
        self.assertIn("DIGIT SIX", row_text(tui._cell_inspect_text()))

        tui = await self.table_tui([ENTER, RIGHT, LEFT])

        self.assertEqual(tui._cell_index, 0)

    async def test_the_cursor_stops_at_both_ends(self):
        tui = await self.table_tui([ENTER, LEFT, LEFT])

        self.assertEqual(tui._cell_index, 0)

        tui = await self.table_tui([ENTER, RIGHT, RIGHT, RIGHT, RIGHT])

        self.assertEqual(tui._cell_index, 2)

    async def test_the_character_under_the_cursor_is_drawn_as_selected(self):
        records = '[{"Name": "café"}]'

        tui = await self.table_tui([ENTER, RIGHT, RIGHT, RIGHT], records=records)

        rows = tui._cell_rows(5, 80)

        self.assertEqual(
            rows[0],
            [("", "caf"), (celltext.NON_ASCII + " " + celltext.CURSOR, "é")],
        )

    async def test_down_moves_the_cursor_a_line(self):
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER, DOWN, DOWN], records=records)

        self.assertEqual(tui._cell_index, 160)

    async def test_the_pane_follows_the_cursor(self):
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER] + [DOWN] * 12, records=records)

        rows = tui._cell_rows(5, 80)
        spans = celltext.line_spans(tui._cell_value, 80)
        line = next(
            index
            for index, (start, end) in enumerate(spans)
            if start <= tui._cell_index < end
        )

        self.assertGreaterEqual(line, tui._cell_top)
        self.assertLess(line, tui._cell_top + 5)

    async def test_home_and_end_go_to_the_ends_of_the_line(self):
        records = '[{"Name": "abcdef"}]'

        tui = await self.table_tui([ENTER, END], records=records)

        self.assertEqual(tui._cell_index, 5)

        tui = await self.table_tui([ENTER, END, HOME], records=records)

        self.assertEqual(tui._cell_index, 0)

    async def test_ctrl_home_and_ctrl_end_go_to_the_ends_of_the_value(self):
        records = '[{"Name": "abcdef"}]'

        tui = await self.table_tui([ENTER, CTRL_END], records=records)

        self.assertEqual(tui._cell_index, 5)

        tui = await self.table_tui([ENTER, CTRL_END, CTRL_HOME], records=records)

        self.assertEqual(tui._cell_index, 0)

    async def test_an_empty_cell_has_no_cursor(self):
        records = '[{"Id": "006", "Name": ""}]'

        tui = await self.table_tui([RIGHT, ENTER], records=records)

        self.assertTrue(tui._cell_empty)
        self.assertIn("the cell is empty", row_text(tui._cell_inspect_text()))

    async def test_the_hint_line_names_the_cursor_keys(self):
        tui = await self.table_tui([ENTER])

        hint = row_text(tui._cell_hint_text())

        self.assertIn("Left/Right", hint)
        self.assertIn("Home/End", hint)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tui.CellDialogTest
```

Expected: the new tests fail with `AttributeError: 'Tui' object has no attribute '_cell_index'`.

- [ ] **Step 3: Add the state and the movers**

Next to `self._cell_value = ""` in `__init__`:

```python
        self._cell_index = 0
        self._cell_width = 80
        self._cell_empty = False
```

`open_cell()` gains, after `self._cell_top = 0`:

```python
        self._cell_index = 0
        self._cell_empty = self._cell_value == EMPTY_CELL
```

The three scroll helpers are replaced by:

```python
    def _cell_places(self) -> list[int]:
        """Every place of the value the cursor can sit on: all but the line breaks."""
        if self._cell_empty:
            return []
        return [
            index
            for index, char in enumerate(self._cell_value)
            if char != "\n"
        ]

    def _cell_line(self, spans: list[tuple[int, int]]) -> int:
        """The line the cursor is on."""
        for index, (start, end) in enumerate(spans):
            if start <= self._cell_index < end:
                return index
        return 0

    def _move_cell_cursor(self, step: int) -> None:
        """Left and Right: move the cursor one character."""
        places = self._cell_places()
        if not places:
            return
        if step > 0:
            later = [place for place in places if place > self._cell_index]
            self._cell_index = later[0] if later else places[-1]
            return
        earlier = [place for place in places if place < self._cell_index]
        self._cell_index = earlier[-1] if earlier else places[0]

    def _move_cell_cursor_line(self, step: int) -> None:
        """Up and Down: move the cursor a line, keeping its place in the line."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        line = self._cell_line(spans)
        target = line + step
        while 0 <= target < len(spans) and spans[target][0] == spans[target][1]:
            target += step
        if not 0 <= target < len(spans):
            return
        start, end = spans[target]
        offset = self._cell_index - spans[line][0]
        self._cell_index = min(start + offset, end - 1)

    def _jump_cell_cursor(self, last: bool) -> None:
        """Home and End: the first or last character of the cursor's line."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        start, end = spans[self._cell_line(spans)]
        if end > start:
            self._cell_index = end - 1 if last else start

    def _jump_cell_cursor_edge(self, last: bool) -> None:
        """Ctrl+Home and Ctrl+End: the first or last character of the value."""
        places = self._cell_places()
        if not places:
            return
        self._cell_index = places[-1] if last else places[0]

    def _page_cell_cursor(self, direction: int) -> None:
        """PgUp and PgDn: move the cursor a pane of lines."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        line = self._cell_line(spans)
        room = max(1, self._cell_height)
        target = min(max(line + direction * room, 0), len(spans) - 1)
        start, end = spans[target]
        if end == start:
            return
        offset = self._cell_index - spans[line][0]
        self._cell_index = min(start + offset, end - 1)

    def _reveal_cell_cursor(self, spans: list[tuple[int, int]]) -> None:
        """Scroll just far enough to show the line the cursor is on."""
        line = self._cell_line(spans)
        room = max(1, self._cell_height)
        most = max(len(spans) - room, 0)
        self._cell_top = min(max(self._cell_top, 0), most)
        if line < self._cell_top:
            self._cell_top = line
        elif line >= self._cell_top + room:
            self._cell_top = line - room + 1
```

- [ ] **Step 4: Draw the cursor and the inspector line**

`_cell_rows()` becomes:

```python
    def _cell_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own size is only known here, so it is kept for the keys
        # that move the cursor, and the cursor is brought into view.
        self._cell_height = max(1, height)
        self._cell_width = max(1, width)
        lines = wrap_value(self._cell_value, self._cell_width)
        spans = line_spans(self._cell_value, self._cell_width)
        self._reveal_cell_cursor(spans)
        rows = []
        for place in range(
            self._cell_top, min(self._cell_top + self._cell_height, len(lines))
        ):
            start, end = spans[place]
            cursor = None
            if not self._cell_empty and start <= self._cell_index < end:
                cursor = self._cell_index - start
            rows.append(marked_line(lines[place], cursor))
        return rows
```

The inspector line:

```python
    def _cell_inspect_text(self) -> StyleAndTextTuples:
        """What the character under the cursor is."""
        if self._cell_empty:
            return self._status_row([("class:hint", "   the cell is empty")])
        char = self._cell_value[self._cell_index]
        return self._status_row([("", "   " + describe_char(char))])
```

The cell view gains a line for it between the box and the legend:

```python
                Window(
                    StatusLines(self._cell_inspect_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
```

The hint line becomes:

```python
        return _hotkey_fragments(
            " {Left/Right} character   {Up/Down} line   {Home/End} line ends   "
            "{PgUp/PgDn} page   {Enter} or {Esc} close"
        )
```

The bindings become:

```python
        @bindings.add("up", filter=cell)
        def _cell_up(event):
            self._move_cell_cursor_line(-1)

        @bindings.add("down", filter=cell)
        def _cell_down(event):
            self._move_cell_cursor_line(1)

        @bindings.add("left", filter=cell)
        def _cell_left(event):
            self._move_cell_cursor(-1)

        @bindings.add("right", filter=cell)
        def _cell_right(event):
            self._move_cell_cursor(1)

        @bindings.add("home", filter=cell)
        def _cell_line_home(event):
            self._jump_cell_cursor(False)

        @bindings.add("end", filter=cell)
        def _cell_line_end(event):
            self._jump_cell_cursor(True)

        @bindings.add("c-home", filter=cell)
        def _cell_home(event):
            self._jump_cell_cursor_edge(False)

        @bindings.add("c-end", filter=cell)
        def _cell_end(event):
            self._jump_cell_cursor_edge(True)

        @bindings.add("pageup", filter=cell)
        def _cell_page_up(event):
            self._page_cell_cursor(-1)

        @bindings.add("pagedown", filter=cell)
        def _cell_page_down(event):
            self._page_cell_cursor(1)
```

The imports gain `describe_char`, `line_spans` and `CURSOR` from `.celltext` and `EMPTY_CELL` from `.tablegrid`.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tui.CellDialogTest
```

Expected: `OK`.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: put a character cursor in the cell dialog"
```

---

### Task 3: the README, the whole suite and the push

**Files:**
- Modify: `README.md` - the paragraph that describes the cell dialog

- [ ] **Step 1: Describe the cursor in the README**

After the paragraph that ends `The line under the box says which mark is which.`, add:

```
A cursor sits on one character of the value, and the line between the value
and the legend says what it is: the character itself when it has a glyph, its
code point, its number, whether it is ASCII, and its Unicode name, as
`é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE`. A space, a tab
or a control has no glyph to show, so the line starts at the code point:
`U+0009  9  ASCII  CHARACTER TABULATION`. Left and Right move the cursor one
character, Up and Down one line, Home and End to the ends of the line,
Ctrl+Home and Ctrl+End to the ends of the value, and PgUp and PgDn a page;
the value scrolls just far enough to keep the cursor in view. An empty cell
has no cursor and the line says `the cell is empty`.
```

- [ ] **Step 2: Run the whole suite**

Run in the background, for it takes about nine minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 9 skips. Do not push until it has finished and passed.

- [ ] **Step 3: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the character cursor in the cell dialog"
```

- [ ] **Step 4: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- Up, Down, PgUp, PgDn, Ctrl+Home and Ctrl+End used to scroll the dialog and now move the cursor, so `test_the_arrows_scroll_the_dialog` and the Ctrl+Home/Ctrl+End test were rewritten around the cursor.
- The pane keeps the cursor in view while drawing rather than in the key handlers, so a resize cannot leave the cursor off screen.
- `unicodedata.name()` reports no name for a control character, so `celltext._CONTROL_NAMES` holds the Unicode aliases and `tests/test_celltext.py` checks every one of them against `unicodedata.lookup()`. The spec's line about names was amended to say so.
- The test that Down moves a line asks `line_spans` for the width the pane was drawn at rather than a fixed 80, so it holds whatever width the terminal gives the box.
- `test_the_cell_hint_marks_every_key` in `HotkeyHintsTest` was updated with the new hint line, and the two mark tests in `CellDialogTest` now expect the cursor class on the first character.
- A test for PgUp and PgDn was added, which the plan's list of tests did not carry.
