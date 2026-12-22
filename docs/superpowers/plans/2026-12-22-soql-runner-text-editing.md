# Text editing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+Left and Ctrl+Right move the cursor word to word in every text box, and Up, Down, Left and Right work in the query box when its text wraps over several display lines.

**Architecture:** a new module `soqlrunner/editing.py` holds the two rules that can be wrong: `move_word(buffer, step)` and `move_wrapped_line(buffer, window, step)`. Both take a prompt_toolkit buffer and move its cursor; neither knows about keys or views. `soqlrunner/tui.py` binds the keys: the word keys whenever one of the app's text boxes has the focus, and Up and Down in the query box alone.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`Buffer`, `Document`, `Window.render_info`), `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-cache-and-editing-design.md`. This plan builds its editing half only; the cache half has its own plan.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The output view keeps every key it has today: the table's arrows and Ctrl+arrows still move the bar and the column widths, and the Find line is left as it is. So do the cell dialog, the Ctrl+S offer and the SQL prompts that swallow every key.
- The objects filter keeps Left and Right for the column bar.
- The single-line boxes keep Up and Down for their lists, and Home, End, Ctrl+Home and Ctrl+End for their list roles.
- prompt_toolkit calls the last matching binding, and a binding with fewer `<any>` parts beats a catch-all whatever order they were added in. A view that must keep a key is therefore left out by the binding's filter, never by where the binding is added.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: word movement

**Files:**
- Create: `soqlrunner/editing.py`
- Test: `tests/test_editing.py`

**Interfaces:**
- Consumes: prompt_toolkit's `Buffer` and `Document`.
- Produces: `move_word(buffer: Buffer, step: int) -> None`. A step of -1 puts the cursor at the start of the previous word and a step of 1 at the start of the next word; the cursor stays where it is when there is no word in that direction. Task 3 binds it to Ctrl+Left and Ctrl+Right.

- [ ] **Step 1: Write the failing test**

Create `tests/test_editing.py` with this content:

```python
"""Tests for the two cursor rules the text boxes share."""

import unittest

from prompt_toolkit.buffer import Buffer

from soqlrunner.editing import move_word

TEXT = "SELECT Id, Name FROM Account"


def buffer_at(text, position):
    """A buffer holding the text with the cursor at the position."""
    buffer = Buffer()
    buffer.text = text
    buffer.cursor_position = position
    return buffer


class MoveWordTest(unittest.TestCase):
    def test_a_step_right_goes_to_the_start_of_the_next_word(self):
        buffer = buffer_at(TEXT, 0)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index("Id"))

    def test_a_step_right_from_inside_a_word_leaves_the_word(self):
        buffer = buffer_at(TEXT, 3)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index("Id"))

    def test_a_step_right_stops_at_the_end_of_the_text(self):
        buffer = buffer_at(TEXT, len(TEXT))

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, len(TEXT))

    def test_a_step_left_goes_to_the_start_of_the_previous_word(self):
        buffer = buffer_at(TEXT, TEXT.index("Account"))

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, TEXT.index("FROM"))

    def test_a_step_left_from_inside_a_word_goes_to_its_start(self):
        buffer = buffer_at(TEXT, 3)

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)

    def test_a_step_left_stops_at_the_start_of_the_text(self):
        buffer = buffer_at(TEXT, 0)

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)

    def test_a_comma_counts_as_a_word(self):
        buffer = buffer_at(TEXT, TEXT.index("Id"))

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index(","))

    def test_a_step_crosses_a_line_break(self):
        buffer = buffer_at("one\ntwo", 0)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, 4)

    def test_nothing_happens_without_a_word(self):
        buffer = buffer_at("", 0)

        move_word(buffer, 1)
        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_editing -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'soqlrunner.editing'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/editing.py` with this content:

```python
"""The two cursor rules the text boxes share.

Both take a prompt_toolkit buffer and move its cursor. Neither knows about
keys or views, so the rules can be read and tested on their own.
"""

from __future__ import annotations

from prompt_toolkit.buffer import Buffer


def move_word(buffer: Buffer, step: int) -> None:
    """Put the cursor at the start of the previous or the next word.

    A step of -1 is Ctrl+Left and a step of 1 is Ctrl+Right, the way Windows
    does it. The cursor stays where it is when there is no word left in that
    direction.
    """
    document = buffer.document
    if step < 0:
        offset = document.find_previous_word_beginning(count=1)
    else:
        offset = document.find_next_word_beginning(count=1)
    if offset is None:
        return
    buffer.cursor_position += offset
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_editing -v`

Expected: `OK` with 9 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/editing.py tests/test_editing.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: move the cursor word to word'
```

---

### Task 2: movement by wrapped line

**Files:**
- Modify: `soqlrunner/editing.py`
- Test: `tests/test_editing.py`

**Interfaces:**
- Consumes: prompt_toolkit's `Window.render_info`, whose public `visible_line_to_row_col` maps each display line to the row and column it starts at.
- Produces: `move_wrapped_line(buffer: Buffer, window: Window, step: int) -> None`. Task 3 binds it to Up and Down in the query box.

- [ ] **Step 1: Write the failing test**

In `tests/test_editing.py`, replace the import block

```python
from prompt_toolkit.buffer import Buffer

from soqlrunner.editing import move_word
```

with

```python
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.layout.containers import ScrollOffsets, Window, WindowRenderInfo
from prompt_toolkit.layout.controls import BufferControl, UIContent

from soqlrunner.editing import move_wrapped_line, move_word
```

Then append this helper and class to the end of the file:

```python
def window_with(buffer, record):
    """A window whose render record says where each display line starts."""
    window = Window(BufferControl(buffer))
    window.render_info = WindowRenderInfo(
        window=window,
        ui_content=UIContent(),
        horizontal_scroll=0,
        vertical_scroll=0,
        window_width=5,
        window_height=5,
        configured_scroll_offsets=ScrollOffsets(),
        visible_line_to_row_col=record,
        rowcol_to_yx={},
        x_offset=0,
        y_offset=0,
        wrap_lines=True,
    )
    return window


class MoveWrappedLineTest(unittest.TestCase):
    def test_a_step_down_keeps_the_column(self):
        buffer = buffer_at("abcdefghijklmno", 7)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 10)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 12)

    def test_a_step_up_keeps_the_column(self):
        buffer = buffer_at("abcdefghijklmno", 12)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 10)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 7)

    def test_a_column_past_the_end_of_the_target_line_is_clamped(self):
        buffer = buffer_at("abcdefghijkl", 11)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 6)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 5)

    def test_a_step_moves_to_the_next_line_of_text(self):
        buffer = buffer_at("abcdefghij\nklmnopqrst", 7)
        window = window_with(
            buffer, {0: (0, 0), 1: (0, 5), 2: (1, 0), 3: (1, 5)}
        )

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 13)

    def test_up_on_the_first_display_line_does_nothing(self):
        buffer = buffer_at("abcdefghijkl", 2)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 2)

    def test_down_on_the_last_display_line_does_nothing(self):
        buffer = buffer_at("abcdefghijkl", 7)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 7)

    def test_without_a_record_it_moves_by_line_of_text(self):
        buffer = buffer_at("one\ntwo", 1)
        window = Window(BufferControl(buffer))

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 5)

    def test_when_the_cursor_line_is_not_in_the_record_it_moves_by_line_of_text(self):
        buffer = buffer_at("one\ntwo", 1)
        window = window_with(buffer, {0: (1, 0)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 5)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_editing -v`

Expected: FAIL with `ImportError: cannot import name 'move_wrapped_line' from 'soqlrunner.editing'`.

- [ ] **Step 3: Write the rule**

In `soqlrunner/editing.py`, add this import below `from prompt_toolkit.buffer import Buffer`:

```python
from prompt_toolkit.layout.containers import Window
```

Then append these two functions to the end of the module:

```python
def move_wrapped_line(buffer: Buffer, window: Window, step: int) -> None:
    """Move the cursor one display line up or down, keeping its column.

    A long query is one line of text that the box wraps over several display
    lines, so moving by line of text does nothing there. The window's render
    record says where each display line starts: the cursor goes to the same
    column on the line above or below, clamped to the end of that line.

    Without a record, or when the line the cursor is on or the line it would
    move to is not in the record, the cursor moves by line of text instead.
    """
    info = window.render_info
    if info is None:
        _move_text_line(buffer, step)
        return
    document = buffer.document
    row = document.cursor_position_row
    column = document.cursor_position_col
    lines = [
        info.visible_line_to_row_col[key]
        for key in sorted(info.visible_line_to_row_col)
    ]
    current = None
    for index, (line_row, start) in enumerate(lines):
        if line_row == row and start <= column:
            current = index
    if current is None:
        _move_text_line(buffer, step)
        return
    target = current + step
    if not 0 <= target < len(lines):
        _move_text_line(buffer, step)
        return
    target_row, target_start = lines[target]
    offset = column - lines[current][1]
    if target + 1 < len(lines) and lines[target + 1][0] == target_row:
        # The line goes on below, so its last place is one before that start.
        limit = lines[target + 1][1] - 1
    else:
        limit = len(document.lines[target_row])
    limit = max(limit, target_start)
    new_column = max(target_start, min(target_start + offset, limit))
    buffer.preferred_column = None
    buffer.cursor_position = document.translate_row_col_to_index(
        target_row, new_column
    )


def _move_text_line(buffer: Buffer, step: int) -> None:
    """Move the cursor one line of text up or down, keeping its column."""
    if step < 0:
        buffer.cursor_up()
    else:
        buffer.cursor_down()
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_editing -v`

Expected: `OK` with 17 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/editing.py tests/test_editing.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: move the cursor by wrapped line'
```

---

### Task 3: the keys in the interface

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `move_word` and `move_wrapped_line` from Tasks 1 and 2.
- Produces: nothing other modules use. The bindings live in `Tui._build_key_bindings`.

- [ ] **Step 1: Write the failing test**

Append this class to the end of `tests/test_tui.py`:

```python
class TextEditingKeysTest(TuiTestCase):
    """The cursor keys of the text boxes, driven headless."""

    LONG = (
        "SELECT Id, Name, Phone, BillingStreet, BillingCity, BillingState "
        "FROM Account WHERE Name LIKE 'x'"
    )

    def starts(self, tui):
        """Where each display line of the query box starts in the text."""
        info = tui.editor.window.render_info
        return [
            info.visible_line_to_row_col[key]
            for key in sorted(info.visible_line_to_row_col)
        ]

    async def editor_tui(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.LONG)
        return await self.drive(
            [ENTER, ENTER, *chunks], settings=settings, history=history
        )

    async def test_up_moves_to_the_same_column_on_the_line_above(self):
        tui = await self.editor_tui([UP])

        starts = self.starts(tui)
        self.assertEqual(len(starts), 2)
        column = len(self.LONG) - starts[1][1]
        self.assertEqual(tui.editor.buffer.cursor_position, starts[0][1] + column)

    async def test_down_brings_the_cursor_back(self):
        tui = await self.editor_tui([UP, DOWN])

        self.assertEqual(tui.editor.buffer.cursor_position, len(self.LONG))

    async def test_up_on_the_first_display_line_does_nothing(self):
        tui = await self.editor_tui([UP, UP])

        starts = self.starts(tui)
        column = len(self.LONG) - starts[1][1]
        self.assertEqual(tui.editor.buffer.cursor_position, starts[0][1] + column)

    async def test_left_and_right_move_by_character(self):
        tui = await self.editor_tui([LEFT, LEFT, RIGHT])

        self.assertEqual(tui.editor.buffer.cursor_position, len(self.LONG) - 1)

    async def test_ctrl_right_moves_to_the_start_of_the_next_word(self):
        tui = await self.editor_tui([CTRL_HOME, CTRL_RIGHT])

        self.assertEqual(tui.editor.buffer.cursor_position, self.LONG.index("Id"))

    async def test_ctrl_left_moves_to_the_start_of_the_previous_word(self):
        tui = await self.editor_tui([CTRL_LEFT])

        self.assertEqual(tui.editor.buffer.cursor_position, self.LONG.rindex("'x'"))

    async def test_ctrl_arrows_move_by_word_in_the_login_filter(self):
        tui = await self.drive(["ABC DEF", CTRL_LEFT])

        self.assertEqual(tui.login_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_history_filter(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, "abc def", CTRL_LEFT], settings=settings, history=history
        )

        self.assertEqual(tui.history_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_fields_filter(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7, "abc def", CTRL_LEFT],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        self.assertEqual(tui.fields_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_objects_filter(self):
        settings = make_settings(self.tmp, objects=True)

        tui = await self.drive(
            [ENTER, F8, "abc def", CTRL_LEFT],
            settings=settings,
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

        self.assertEqual(tui.objects_filter.buffer.cursor_position, 4)
```

Then append these three methods to the `SqlSaveTest` class in `tests/test_tui.py`, after its last method:

```python
    async def test_ctrl_arrows_move_by_word_in_the_sql_filter(self):
        tui = await self.table_tui(["abc def", CTRL_LEFT], servers=[self.server()])

        self.assertEqual(tui.sql_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_table_name_box(self):
        connection = FakeConnection(tables=[])

        tui = await self.table_tui(
            [ENTER, ENTER, "abc def", CTRL_LEFT],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui.sql_name.buffer.cursor_position, 4)

    async def test_ctrl_arrows_do_nothing_while_a_prompt_swallows_every_key(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER, "Orders", ENTER, CTRL_LEFT],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui.sql_filter.text, "Orders")
        self.assertEqual(tui.sql_filter.buffer.cursor_position, len("Orders"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.TextEditingKeysTest tests.test_tui.SqlSaveTest -v`

Expected: FAIL — Up and Down do not move the cursor in the wrapped query, and the word keys do nothing in the filters the application binds keys over.

- [ ] **Step 3: Bind the keys**

In `soqlrunner/tui.py`, add this import immediately after `from .desktop import open_folder`:

```python
from .editing import move_word, move_wrapped_line
```

In `_build_key_bindings`, add this block immediately before the line `# The save offer. These come last on purpose:`:

```python
        # The cursor keys of the text boxes. A binding with fewer <any> parts
        # beats a catch-all whatever order they were added in, so the views and
        # the prompts that must keep a key are left out by the filter here.
        text_boxes = (
            self.login_filter,
            self.history_filter,
            self.editor,
            self.search_field,
            self.fields_filter,
            self.objects_filter,
            self.sql_filter,
            self.sql_name,
        )
        in_text_box = Condition(
            lambda: any(self.app.layout.has_focus(box) for box in text_boxes)
        )
        text_keys = in_text_box & Condition(
            lambda: self._view not in ("output", "cell")
            and not (self._view == "sql" and self._sql_state in ("verify", "mode"))
        )

        @bindings.add("c-left", filter=text_keys)
        def _word_left(event):
            move_word(event.current_buffer, -1)

        @bindings.add("c-right", filter=text_keys)
        def _word_right(event):
            move_word(event.current_buffer, 1)

        @bindings.add("up", filter=main & editor)
        def _editor_up(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, -1)

        @bindings.add("down", filter=main & editor)
        def _editor_down(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, 1)
```

- [ ] **Step 4: Run the interface tests**

Run: `python -m unittest tests.test_tui -v`

Expected: `OK`. The tests that already cover the keys this plan leaves alone still pass: the objects bar still moves with Left and Right, the login and history lists still move with Up and Down, and the output table still takes the arrows and Ctrl+arrows.

The table-name test needs the list of tables to have loaded before its second Enter arrives. `SqlSaveTest.table_tui` already settles for a second at the end, and `test_choosing_a_server_loads_its_tables` relies on the same timing; if the list is not ready, the state stays `tables` and the test fails on `sql_name` being empty.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: bind the word and wrapped-line keys in the interface'
```

---

### Task 4: the README, the whole suite, and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Name the keys on the main screen**

In the key table of the "## Using it" section of `README.md`, add these three rows immediately after the row `| Ctrl+Home / Ctrl+End | editor | start or end of the whole query |`:

```markdown
| Up / Down | editor | moves by display line, so a long line that wraps moves too |
| Left / Right | editor | moves by character |
| Ctrl+Left / Ctrl+Right | any text box | moves to the start of the previous or the next word |
```

- [ ] **Step 2: Say what the word keys do in the field picker**

In the "## The field picker" section, replace:

```markdown
While the picker is open Ctrl+A ticks fields instead of moving to the start of
the filter line.
```

with:

```markdown
While the picker is open Ctrl+A ticks fields instead of moving to the start of
the filter line. Ctrl+Left and Ctrl+Right move the cursor by word in the filter
line.
```

- [ ] **Step 3: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/editing.py soqlrunner/tui.py tests/test_editing.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 4: Run the whole suite**

The suite takes about four and a half minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 847 tests before this plan; the new ones are added to that.

- [ ] **Step 5: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the word and wrapped-line keys'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
