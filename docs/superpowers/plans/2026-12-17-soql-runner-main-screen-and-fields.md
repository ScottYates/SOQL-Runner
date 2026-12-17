# SOQL Runner main screen and fields Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the login and history row one third of the height, show the query under the history bar in the editor while the bar moves, and let the field picker remove fields that are already in the query.

**Architecture:** Three pieces in two modules. The layout is a container that asks for an exact height, plus two small container classes that make every box fill the frame prompt_toolkit draws while the application closes. The preview is one field (`_preview`) and one method (`_preview_history`) that keeps writing for as long as the editor holds exactly what it last wrote. The field picker gains a second set (`_schema_removed`) beside its ticks, and `soqlrunner/soql.py` gains `remove_fields` beside `add_fields`.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Python 3.12 with prompt_toolkit 3.0.53; no new dependencies.
- Every file is LF and is written with `encoding="utf-8"`; there is no `.gitattributes`.
- Tests live in `tests/` and are run from the project root with `python -m unittest ...`. Never append `2>&1` to a unittest command.
- One commit per task, conventional commits (`feat:`, `docs:`), on `main`. Push once, at the end of the plan.
- The whole suite must be green at the end of every task: `python -m unittest discover -s tests -t .` — 539 tests, 8 skips, about 140 seconds.
- Plan checkboxes are left unticked.
- Nothing outside the three areas changes: no new keys, and no change to the output view, the table view or the cell dialog.

## File Structure

- `soqlrunner/tui.py` — the layout containers (`ANY_ROWS`, `_every_row`, `_Stack`, `_Row`, `OneThirdRow`), the preview state (`_preview`, `_preview_history`) and the field picker state (`_schema_removed`, `_fields_would_hold`, `_field_ticked`).
- `soqlrunner/soql.py` — `remove_fields`, and the empty field list in `add_fields`.
- `tests/test_tui.py` — `MainLayoutTest`, a new `HistoryPreviewTest`, and `FieldsViewTest`.
- `tests/test_soql.py` — `AddFieldsTest` and a new `RemoveFieldsTest`.
- `README.md` — the layout sentence, the history preview, and the field picker's keys.

---

### Task 1: Every box fills the frame the application closes on

prompt_toolkit renders once more while the application closes, and that frame stops at the sizes the containers prefer. Today the boxes prefer nothing, so the last frame draws no boxes at all and the screen is left without them when the tool exits. This task makes every box prefer every row it is offered. It changes no geometry: the row keeps its two thirds until Task 2.

**Files:**
- Modify: `soqlrunner/tui.py` — the constants under `EDITOR_BOX_ROWS`, the row class `TwoThirdsRow`, `BoxedArea.__init__`, and the two list windows built in `Tui.__init__`
- Test: `tests/test_tui.py` — `MainLayoutTest`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `ANY_ROWS` (an int), `_every_row(dimension: Dimension) -> Dimension`, `_Stack(HSplit)` and `_Row(VSplit)` in `soqlrunner/tui.py`. Task 2 rewrites the body of the row class and keeps the `preferred` of its dimension.

- [ ] **Step 1: Write the failing test**

Add this test to `MainLayoutTest` in `tests/test_tui.py`, after `test_the_boxes_are_drawn_side_by_side_with_the_editor_below`:

```python
    async def test_the_frame_the_application_closes_on_draws_the_boxes(self):
        # prompt_toolkit renders once more while the application closes, and
        # that frame stops at the sizes the boxes prefer. The boxes have to be
        # in it, or the screen is left without them when the tool exits.
        buffer = StringIO()
        settings = make_settings(self.tmp)
        history = History(settings.history_path, settings.history_limit)

        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                input=pipe_input,
                output=PlainTextOutput(buffer),
            )
            task = asyncio.create_task(tui.app.run_async())
            await asyncio.sleep(PAUSE)
            mark = buffer.tell()
            tui.app.exit()
            await task

        tail = buffer.getvalue()[mark:]
        self.assertIn("┌─ Login", tail)
        self.assertIn("┌─ History", tail)
        self.assertIn("┌─ SOQL", tail)
```

`asyncio`, `StringIO`, `create_pipe_input`, `PlainTextOutput`, `History`, `Tui` and `PAUSE` are already imported at the top of the file; add nothing.

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui.MainLayoutTest.test_the_frame_the_application_closes_on_draws_the_boxes -v`

Expected: FAIL. The text written after the application is told to exit holds the title line, the status line and the hint line, and no box.

- [ ] **Step 3: Add the constant and the two container classes**

In `soqlrunner/tui.py`, under the other size constants, after `EDITOR_BOX_ROWS = 5`:

```python
# A box asks for every row it is offered. prompt_toolkit grows a container only
# as far as its children's preferred size in the render it makes while the
# application is closing, so a box that states only a minimum is drawn short
# in that last frame and records the wrong height.
ANY_ROWS = 10**6
```

Then, immediately before `class TwoThirdsRow(VSplit):`:

```python
def _every_row(dimension: Dimension) -> Dimension:
    """The same dimension, preferring every row it is offered."""
    return Dimension(
        min=dimension.min,
        max=dimension.max,
        weight=dimension.weight,
        preferred=ANY_ROWS,
    )


class _Stack(HSplit):
    """A stack of rows that prefers every row it is offered."""

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        return _every_row(super().preferred_height(width, max_available_height))


class _Row(VSplit):
    """The same for the rails and the body inside a box."""

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        return _every_row(super().preferred_height(width, max_available_height))


```

- [ ] **Step 4: Build every box from those two classes**

In `BoxedArea.__init__`, change the container and the row inside it:

```python
        self.container = _Stack(
            [
                Window(
                    SlicedLines(lambda height, width: [self.top_line(width)]),
                    height=1,
                ),
                _Row(
                    [
                        Window(SlicedLines(self._rail), width=1),
                        body,
                        Window(SlicedLines(self._rail), width=1),
                    ]
                ),
                Window(
                    SlicedLines(lambda height, width: [self.bottom_line(width)]),
                    height=1,
                ),
            ],
            width=width,
            height=height,
        )
```

- [ ] **Step 5: Let the two lists and the row prefer every row too**

In `Tui.__init__`, the list window of the login box and the list window of the history box both become:

```python
                    Window(
                        SlicedLines(self._login_rows),
                        height=Dimension(min=1, preferred=ANY_ROWS),
                    ),
```

and

```python
                    Window(
                        SlicedLines(self._history_rows),
                        height=Dimension(min=1, preferred=ANY_ROWS),
                    ),
```

The row itself has to prefer its rows as well, or it is given none in that last frame. In `TwoThirdsRow.preferred_height`:

```python
    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        room = max(max_available_height - FIXED_ROWS - EDITOR_BOX_ROWS, 0)
        return Dimension(max=room, weight=2, preferred=room)
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `python -m unittest tests.test_tui.MainLayoutTest -v`

Expected: 6 tests, OK. The five existing layout tests still pass, so the geometry is unchanged: 40 rows still gives a row of 25 and an editor of 12.

- [ ] **Step 7: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. The last frame is now drawn in full in every view, so no recorded box size changes.

- [ ] **Step 8: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: draw the boxes in the frame the application closes on'
```

---

### Task 2: The row takes one third of the height

**Files:**
- Modify: `soqlrunner/tui.py` — the constants, the class `TwoThirdsRow`, and the `main` layout in `Tui.__init__`
- Test: `tests/test_tui.py` — `MainLayoutTest`

**Interfaces:**
- Consumes: `_Stack` and `_Row` from Task 1 (untouched here).
- Produces: `ROW_BOX_ROWS = 4` and `OneThirdRow(VSplit)` in `soqlrunner/tui.py`. Nothing later in the plan uses either by name.

- [ ] **Step 1: Replace the two thirds test with the one third tests**

In `MainLayoutTest`, delete `test_the_row_of_boxes_takes_two_thirds_of_the_height` and put these four tests in its place:

```python
    async def test_the_row_of_boxes_takes_one_third_of_the_height(self):
        tui = await self.drive([])

        row = tui.login_box.height
        editor = tui.editor_box.height

        # The headless terminal is 40 rows. The title, the status line and the
        # hint line take three, and the row and the editor share the rest.
        self.assertEqual(row + editor, 40 - 3)
        self.assertEqual(row, 12)
        self.assertEqual(editor, 25)

    async def test_the_row_is_a_third_at_every_height(self):
        for rows, row, editor in ((30, 9, 18), (24, 7, 14), (20, 5, 12), (16, 4, 9)):
            with self.subTest(rows=rows):
                tui = await self.drive([], output=ShortOutput(rows))

                self.assertEqual(tui.login_box.height, row)
                self.assertEqual(tui.editor_box.height, editor)

    async def test_the_row_keeps_four_rows_when_a_third_is_less(self):
        for rows, editor in ((14, 7), (13, 6)):
            with self.subTest(rows=rows):
                tui = await self.drive([], output=ShortOutput(rows))

                self.assertEqual(tui.login_box.height, 4)
                self.assertEqual(tui.editor_box.height, editor)

    async def test_below_twelve_rows_nothing_changes(self):
        tui = await self.drive([], output=ShortOutput(11))

        # The boxes are not drawn at all, so their height is still the one they
        # start with, and the editor keeps its five rows.
        self.assertEqual(tui.login_box.height, 1)
        self.assertEqual(tui.editor_box.height, 5)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.MainLayoutTest -v`

Expected: FAIL. At 40 rows the row is 25 and the editor 12, so `assertEqual(row, 12)` fails.

- [ ] **Step 3: Add the constant for the smallest box**

In `soqlrunner/tui.py`, after the `ANY_ROWS` constant:

```python
# A box in the row is its top line, its filter line, one line of the list and
# its bottom line.
ROW_BOX_ROWS = 4
```

- [ ] **Step 4: Replace the row class**

Replace the whole of `class TwoThirdsRow(VSplit):` — its docstring and its method — with:

```python
class OneThirdRow(VSplit):
    """The row of two boxes: one third of the height, never the editor's rows.

    prompt_toolkit hands out every child's minimum first and only then shares
    what is left by weight, so a weight of one against two is not a third. An
    exact height is.
    """

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        room = max_available_height - FIXED_ROWS
        if room < ROW_BOX_ROWS + EDITOR_BOX_ROWS:
            # Too short for both boxes to be drawn: the editor keeps its rows
            # and the row takes what is left, which is what it has always done.
            rows = max(room - EDITOR_BOX_ROWS, 0)
            return Dimension(max=rows, weight=2, preferred=rows)
        rows = max(room // 3, ROW_BOX_ROWS)
        rows = min(rows, room - EDITOR_BOX_ROWS)
        return Dimension(min=rows, max=rows)
```

- [ ] **Step 5: Use the new class in the main view**

In `Tui.__init__`, in `main = HSplit([...])`:

```python
                OneThirdRow([self.login_box, self.history_box]),
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.MainLayoutTest -v`

Expected: 9 tests, OK — the four new ones, the closing-frame test from Task 1, and the four layout tests that were already there.

- [ ] **Step 7: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK.

- [ ] **Step 8: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: give the login and history row one third of the height'
```

---
### Task 3: `remove_fields`, and one space on each side of an empty list

The field picker needs a way to take fields out of a query. `remove_fields` sits beside `add_fields` in `soqlrunner/soql.py`. The same task fixes a defect the new function exposes: `add_fields` treats an empty field list as both the lead and the trail whitespace, so adding to `SELECT  FROM Account` produced `SELECT  Name  FROM Account`.

**Files:**
- Modify: `soqlrunner/soql.py` — `add_fields`, and a new `remove_fields` after it
- Test: `tests/test_soql.py` — `AddFieldsTest` and a new `RemoveFieldsTest`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `remove_fields(query: str, names: Iterable[str]) -> tuple[str, int] | None` in `soqlrunner/soql.py`. It returns the new query and the cursor spot, which is the end of the field list, or `None` when the query has no table or when nothing was removed. Task 5 imports it into `soqlrunner/tui.py`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_soql.py`, change the import to:

```python
from soqlrunner.soql import add_fields, field_names, find_select, remove_fields, table_name
```

Add this test to `AddFieldsTest`, after `test_an_empty_list_is_filled`:

```python
    def test_an_empty_list_with_two_spaces_gets_one_on_each_side(self):
        text, cursor = add_fields("SELECT  FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Name FROM Account")
        self.assertEqual(cursor, len("SELECT Name"))
```

Add this class at the end of the file, before `if __name__ == "__main__":`:

```python
class RemoveFieldsTest(unittest.TestCase):
    def test_a_name_is_taken_out_of_the_field_list(self):
        text, cursor = remove_fields("SELECT Id, Name FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id FROM Account")
        self.assertEqual(cursor, len("SELECT Id"))

    def test_a_name_is_matched_whatever_its_case(self):
        text, _cursor = remove_fields("SELECT Id, NAME FROM Account", ["name"])

        self.assertEqual(text, "SELECT Id FROM Account")

    def test_several_names_go_at_once_and_the_rest_keeps_its_order(self):
        text, _cursor = remove_fields(
            "SELECT Id, Name, Amount, Region__c FROM Account", ["Amount", "Id"]
        )

        self.assertEqual(text, "SELECT Name, Region__c FROM Account")

    def test_the_whitespace_around_the_list_is_kept(self):
        text, _cursor = remove_fields("SELECT Id, Name\nFROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id\nFROM Account")

    def test_removing_everything_leaves_an_empty_list(self):
        text, cursor = remove_fields("SELECT Id, Name FROM Account", ["Id", "Name"])

        self.assertEqual(text, "SELECT  FROM Account")
        self.assertEqual(cursor, len("SELECT "))

    def test_a_name_that_is_not_there_changes_nothing(self):
        self.assertIsNone(remove_fields("SELECT Id FROM Account", ["Name"]))

    def test_an_empty_request_changes_nothing(self):
        self.assertIsNone(remove_fields("SELECT Id FROM Account", []))

    def test_a_query_with_no_table_is_left_alone(self):
        self.assertIsNone(remove_fields("SELECT Id", ["Id"]))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_soql -v`

Expected: ERROR on import — `ImportError: cannot import name 'remove_fields'`.

- [ ] **Step 3: Write `remove_fields`**

In `soqlrunner/soql.py`, after `add_fields`:

```python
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
```

- [ ] **Step 4: Run the new class to verify it passes**

Run: `python -m unittest tests.test_soql.RemoveFieldsTest -v`

Expected: 8 tests, OK.

- [ ] **Step 5: Give an empty list one space on each side**

In `add_fields`, replace this block:

```python
    joined = ", ".join(chosen)
    if not core or core == "*":
        # An empty list has nothing to add to, and `*` cannot be combined
        # with names, so the chosen names take its place.
        new_core = joined
```

with:

```python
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
```

- [ ] **Step 6: Run the module to verify everything passes**

Run: `python -m unittest tests.test_soql -v`

Expected: OK. The nine existing `AddFieldsTest` cases still pass: `SELECT FROM Account` has one space, which the new branch writes as one space on each side, exactly as before.

- [ ] **Step 7: Commit**

```bash
git add soqlrunner/soql.py tests/test_soql.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: take fields out of a query'
```

---

### Task 4: The query under the history bar shows in the editor

**Files:**
- Modify: `soqlrunner/tui.py` — `Tui.__init__`, `_on_history_filter_changed`, `_on_editor_changed`, `_move_highlight`, `_jump_highlight`, `_reload_history`, `_select_history`, and a new `_preview_history`
- Test: `tests/test_tui.py` — a new `HistoryPreviewTest` after `EmptyHistoryTest`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `Tui._preview: str | None` and `Tui._preview_history() -> None`. The state is the text the preview last wrote, or `None` when the editor holds text that is the user's own.

- [ ] **Step 1: Write the failing tests**

Add this class to `tests/test_tui.py`, after `EmptyHistoryTest` and before the `SCHEMA_ROWS` list:

```python
class HistoryPreviewTest(TuiTestCase):
    def settings_and_history(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings,
            "ABC-DEV-UAT",
            "SELECT Id FROM Account",
            "SELECT Name FROM Contact",
        )
        return settings, history

    async def test_the_bar_fills_an_empty_editor(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)

        # The newest query is the first row of the list.
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")
        self.assertEqual(tui.editor.buffer.cursor_position, 0)

    async def test_the_preview_follows_the_bar(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, DOWN], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

        tui = await self.drive([ENTER, END], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

        tui = await self.drive([ENTER, END, HOME], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_a_filter_that_matches_nothing_leaves_the_editor_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, "zzz"], settings=settings, history=history)

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_a_query_typed_in_the_editor_is_left_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui.editor.text = "SELECT Id FROM Contact"
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Contact")

    async def test_the_preview_starts_again_when_the_editor_is_emptied(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui.editor.text = ""
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_a_query_picked_with_enter_is_left_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, ENTER, DOWN], settings=settings, history=history)

        # Enter took the newest query, so the bar moving on must not replace it.
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_leaving_the_history_box_keeps_the_preview(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, ESCAPE], settings=settings, history=history)

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

        # Back in the history box with the text untouched, the preview follows
        # the bar again.
        tui.app.layout.focus(tui.history_filter)
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_a_long_query_is_wrapped_and_not_cut(self):
        query = (
            "SELECT Id, Name, Amount__c, Region__c FROM Account "
            "WHERE Name = 'a value long enough to need more than one line'"
        )
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", query)
        buffer = StringIO()

        tui = await self.drive(
            [ENTER],
            settings=settings,
            history=history,
            output=PlainTextOutput(buffer),
        )

        self.assertEqual(tui.editor.text, query)
        frame = "".join(buffer.getvalue().split())
        self.assertIn("".join(query.split()), frame)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: FAIL. The editor stays empty after a login is picked, because nothing writes to it until Enter.

- [ ] **Step 3: Add the state**

In `Tui.__init__`, after `self._message = startup_message`:

```python
        # The query the history preview last wrote into the editor, or None
        # when the editor holds text that is the user's own.
        self._preview: str | None = None
```

- [ ] **Step 4: Write `_preview_history` and stop the preview when the editor changes**

In `soqlrunner/tui.py`, replace `_on_history_filter_changed` and `_on_editor_changed` with:

```python
    def _on_history_filter_changed(self, _buffer) -> None:
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0
        self._history_top = 0
        self._message = ""
        self._preview_history()

    def _on_editor_changed(self, _buffer) -> None:
        if self._preview is not None and self.editor.text != self._preview:
            self._preview = None
        self._refresh_status()
```

Then add the method itself just before `_select_login`:

```python
    def _preview_history(self) -> None:
        """Show the query under the history bar in the editor.

        The preview starts when the editor is empty and carries on for as long
        as the editor holds exactly the text it last wrote. Text typed in the
        editor, or a query picked with Enter, ends it until the editor is empty
        again.
        """
        if self._preview is None and self.editor.text:
            return
        if not self._history_matches:
            return
        text = self._history_matches[self._history_index].text
        self._preview = text
        self.editor.text = text
        self.editor.buffer.cursor_position = 0
```

- [ ] **Step 5: Call it wherever the history bar moves**

In `_move_highlight`, the history branch ends with:

```python
            self._history_top = _reveal(
                count, self._history_index, self._history_top, self._history_height
            )
            self._preview_history()
```

In `_jump_highlight`, the history branch ends with:

```python
            self._history_top = max(count - self._history_height, 0) if last else 0
            self._preview_history()
```

In `_reload_history`, after `self._history_top = 0`:

```python
        self._preview_history()
```

In `_select_history`, the write becomes:

```python
        # Enter takes the query, so from here on the text is the user's own.
        self._preview = None
        self.editor.text = self._history_matches[self._history_index].text
        self.editor.buffer.cursor_position = len(self.editor.text)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: 8 tests, OK.

- [ ] **Step 7: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. The preview only writes while the editor is empty or holds what it wrote, so the tests that pick a query with Enter are untouched.

- [ ] **Step 8: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: show the query under the history bar in the editor'
```

---
### Task 5: The picker ticks the query's fields, Space marks them, Enter applies both

**Files:**
- Modify: `soqlrunner/tui.py` — the `soql` import, `Tui.__init__`, the `fields_removed` property, `open_fields`, `_fields_status_text`, `_fields_hint_text`, `_field_row`, `_toggle_field`, `_insert_fields`, and a new `_fields_would_hold`
- Test: `tests/test_tui.py` — `FieldsViewTest` and `RealSchemaToolTest`

**Interfaces:**
- Consumes: `remove_fields(query, names)` from Task 3.
- Produces: `Tui._schema_removed: set[str]` (API names marked for removal), `Tui.fields_removed` (a property over it), `Tui._fields_would_hold() -> int`. Task 6 adds `_field_ticked` beside it.

- [ ] **Step 1: Change the existing tests that the new behaviour replaces**

In `tests/test_tui.py`:

- In `test_the_list_appears_when_the_tool_ends` and in `RealSchemaToolTest.test_f7_reads_the_schema_the_real_tool_prints`, change `self.assertTrue(rows[0].startswith(" [-] Id"))` to `self.assertTrue(rows[0].startswith(" [x] Id"))`.
- Replace `test_a_field_already_in_the_query_cannot_be_ticked` with:

```python
    async def test_space_unticks_a_field_in_the_query(self):
        tui = await self.open_fields(chunks=[SPACE])

        self.assertEqual(tui.fields_removed, {"Id"})
        self.assertEqual(tui.fields_message, "")

    async def test_space_again_puts_a_field_in_the_query_back(self):
        tui = await self.open_fields(chunks=[SPACE, SPACE])

        self.assertEqual(tui.fields_removed, set())
```

- Replace `test_a_field_in_the_query_in_another_case_counts_as_present` with:

```python
    async def test_a_field_in_the_query_in_another_case_opens_ticked(self):
        tui = await self.open_fields(query="SELECT id FROM Account")

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertTrue(rows[0].startswith(" [x] Id"))
```

- Replace `test_enter_with_nothing_ticked_leaves_the_query_alone` with:

```python
    async def test_enter_with_nothing_to_change_leaves_the_query_alone(self):
        tui = await self.open_fields(chunks=[ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.fields_message, "Nothing to change.")
```

- [ ] **Step 2: Write the new failing tests**

Add these to `FieldsViewTest`, after `test_esc_cancels_and_leaves_the_query_alone`:

```python
    async def test_a_field_in_the_query_shows_an_empty_box_when_unticked(self):
        tui = await self.open_fields(chunks=[SPACE])

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertTrue(rows[0].startswith(" [ ] Id"))

    async def test_enter_takes_a_field_out_of_the_query(self):
        tui = await self.open_fields(chunks=[SPACE, ENTER])

        self.assertEqual(tui.editor.text, "SELECT  FROM Account")
        self.assertEqual(tui.view, "main")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT "))

    async def test_enter_removes_and_adds_in_one_go(self):
        tui = await self.open_fields(chunks=[SPACE, DOWN, SPACE, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Name FROM Account")
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT Name"))

    async def test_the_status_line_counts_the_fields_enter_would_leave(self):
        tui = await self.open_fields(chunks=[SPACE, DOWN, SPACE])

        self.assertEqual(
            row_text(tui._fields_status_text()), " 4 fields   1 in the query"
        )

    async def test_the_hint_line_offers_tick_untick_and_apply(self):
        tui = await self.open_fields()

        hint = row_text(tui._fields_hint_text())

        self.assertIn("Space tick / untick", hint)
        self.assertIn("Enter apply", hint)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: FAIL. `fields_removed` does not exist, the row still shows `[-]`, and Space on a field in the query still sets the message.

- [ ] **Step 4: Add the state and the property**

In `soqlrunner/tui.py`, change the import to:

```python
from .soql import add_fields, field_names, remove_fields, table_name
```

In `Tui.__init__`, beside the ticks:

```python
        self._schema_ticks: set[str] = set()
        # The fields in the query that Space has marked for removal.
        self._schema_removed: set[str] = set()
        self._schema_present: set[str] = set()
```

Beside the `fields_ticks` property:

```python
    @property
    def fields_removed(self) -> set[str]:
        return self._schema_removed
```

In `open_fields`, where the ticks are cleared:

```python
        self._schema_ticks = set()
        self._schema_removed = set()
        self._schema_present = {name.lower() for name in field_names(self.editor.text)}
```

- [ ] **Step 5: Draw the box of a field in the query**

In `_field_row`, replace the choice of the box:

```python
        present = field.api_name.lower() in self._schema_present
        if present:
            box = "[ ]" if field.api_name in self._schema_removed else "[x]"
        elif field.api_name in self._schema_ticks:
            box = "[x]"
        else:
            box = "[ ]"
```

The name of a field in the query keeps `class:field.present` either way, so it stays dim.

- [ ] **Step 6: Let Space mark a field in the query**

Replace `_toggle_field` with:

```python
    def _toggle_field(self) -> None:
        if self._schema_state != "ready" or not self._schema_matches:
            return
        name = self._schema_matches[self._schema_index].text
        if name.lower() in self._schema_present:
            # A field in the query opens ticked, so Space marks it for removal
            # and Space again puts it back.
            if name in self._schema_removed:
                self._schema_removed.discard(name)
            else:
                self._schema_removed.add(name)
        elif name in self._schema_ticks:
            self._schema_ticks.discard(name)
        else:
            self._schema_ticks.add(name)
        self._schema_message = ""
```

- [ ] **Step 7: Count what the query would hold, and reword the hint line**

Replace `_fields_status_text` and `_fields_hint_text` with:

```python
    def _fields_status_text(self) -> StyleAndTextTuples:
        parts = []
        if self._schema_state == "ready":
            parts.append(f"{len(self._schema_fields)} fields")
            parts.append(f"{self._fields_would_hold()} in the query")
        if self._schema_message:
            parts.append(self._schema_message)
        return [("", " " + "   ".join(parts))]

    def _fields_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Space tick / untick   Ctrl+A all   Enter apply   Esc cancel   "
                "Up/Down move   PgUp/PgDn page   Home/End jump   Ctrl+Q quit",
            )
        ]

    def _fields_would_hold(self) -> int:
        """How many fields the query would hold if Enter were pressed now."""
        removed = {name.lower() for name in self._schema_removed}
        kept = sum(1 for name in self._schema_present if name not in removed)
        return kept + len(self._schema_ticks)
```

- [ ] **Step 8: Make Enter apply both changes**

Replace `_insert_fields` with:

```python
    def _insert_fields(self) -> None:
        if self._schema_state != "ready":
            return
        removals = [
            field.api_name
            for field in self._schema_fields
            if field.api_name in self._schema_removed
        ]
        additions = [
            field.api_name
            for field in self._schema_fields
            if field.api_name in self._schema_ticks
        ]
        text = self.editor.text
        cursor = None
        # The fields marked for removal come out first, so that a field added
        # by the same Enter is not removed again.
        result = remove_fields(text, removals)
        if result is not None:
            text, cursor = result
        result = add_fields(text, additions)
        if result is not None:
            text, cursor = result
        if cursor is None:
            self._schema_message = "Nothing to change."
            return
        self.editor.text = text
        self.editor.buffer.cursor_position = cursor
        self._leave_fields()
```

- [ ] **Step 9: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsViewTest tests.test_tui.RealSchemaToolTest -v`

Expected: OK. The Ctrl+A tests still pass: `_toggle_all_fields` has not changed yet, so it still leaves the fields in the query alone.

- [ ] **Step 10: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK.

- [ ] **Step 11: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: let the field picker remove fields'
```

---

### Task 6: Ctrl+A covers every row shown, fields in the query included

**Files:**
- Modify: `soqlrunner/tui.py` — `_toggle_all_fields`, and a new `_field_ticked`
- Test: `tests/test_tui.py` — `FieldsViewTest`

**Interfaces:**
- Consumes: `_schema_removed`, `_schema_present` and `_schema_ticks` from Task 5.
- Produces: `Tui._field_ticked(name: str) -> bool`. Nothing later in the plan uses it.

- [ ] **Step 1: Change the Ctrl+A tests that the new behaviour replaces**

In `tests/test_tui.py`, replace `test_ctrl_a_ticks_every_field_shown`, `test_ctrl_a_unticks_when_everything_shown_is_ticked` and `test_ctrl_a_with_nothing_to_tick_does_nothing` with:

```python
    async def test_ctrl_a_ticks_every_field_shown(self):
        tui = await self.open_fields(chunks=[CTRL_A])

        # Id is in the query, so it is already ticked and stays out of the ticks.
        self.assertEqual(tui.fields_ticks, {"Name", "Amount__c", "Region__c"})
        self.assertEqual(tui.fields_removed, set())
        self.assertEqual(tui.fields_message, "")

    async def test_ctrl_a_unticks_when_everything_shown_is_ticked(self):
        tui = await self.open_fields(chunks=[CTRL_A, CTRL_A])

        self.assertEqual(tui.fields_ticks, set())
        # Id is in the query, so unticking it marks it for removal.
        self.assertEqual(tui.fields_removed, {"Id"})

    async def test_ctrl_a_marks_every_field_in_the_query_for_removal(self):
        tui = await self.open_fields(
            query="SELECT Id, Name, Amount__c, Region__c FROM Account",
            chunks=[CTRL_A],
        )

        # Every row shown is in the query and therefore ticked, so Ctrl+A
        # unticks them all.
        self.assertEqual(tui.fields_ticks, set())
        self.assertEqual(
            tui.fields_removed, {"Id", "Name", "Amount__c", "Region__c"}
        )

    async def test_ctrl_a_puts_a_field_in_the_query_back(self):
        tui = await self.open_fields(chunks=[SPACE, CTRL_A])

        self.assertEqual(tui.fields_removed, set())
        self.assertEqual(tui.fields_ticks, {"Name", "Amount__c", "Region__c"})
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: FAIL on the four tests above. `_toggle_all_fields` still skips the fields in the query.

- [ ] **Step 3: Make Ctrl+A cover every row**

Replace `_toggle_all_fields` with:

```python
    def _toggle_all_fields(self) -> None:
        if self._schema_state != "ready" or not self._schema_matches:
            return
        shown = [match.text for match in self._schema_matches]
        if all(self._field_ticked(name) for name in shown):
            for name in shown:
                if name.lower() in self._schema_present:
                    self._schema_removed.add(name)
                else:
                    self._schema_ticks.discard(name)
        else:
            for name in shown:
                if name.lower() in self._schema_present:
                    self._schema_removed.discard(name)
                else:
                    self._schema_ticks.add(name)
        self._schema_message = ""

    def _field_ticked(self, name: str) -> bool:
        """Whether the box of a field is ticked, in the query or not."""
        if name.lower() in self._schema_present:
            return name not in self._schema_removed
        return name in self._schema_ticks
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: OK. The filter tests are unchanged: Ctrl+A still covers only the rows a filter shows, and still leaves ticks the filter hides alone.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: let Ctrl+A cover the fields already in the query'
```

---

### Task 7: The README

**Files:**
- Modify: `README.md` — the layout sentence in "Using it", a new paragraph on the preview, the field picker's key table and its two paragraphs

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Describe the one third row**

In `README.md`, in "Using it", replace:

```markdown
The login and history boxes sit side by side above the editor and take two thirds of the height
between the title and the status line; the editor takes the rest.
```

with:

```markdown
The login and history boxes sit side by side above the editor and take one third of the height
between the title and the status line; the editor takes the rest. On a short terminal the row
keeps four rows for as long as there is room for them, so both boxes are still drawn at twelve
rows.
```

- [ ] **Step 2: Describe the history preview**

After the paragraph that starts "A login with no saved queries puts you straight in the editor", add:

```markdown
While the bar is on a history row and the editor is empty, the whole query under the bar shows in
the editor, wrapped, and it follows every move of the bar. Text you type in the editor, or a query
you pick with Enter, ends the preview; it starts again when the editor is empty. Leaving the
history box with Esc leaves the previewed query in the editor.
```

- [ ] **Step 3: Describe the field picker's keys**

In the field picker's key table, replace the Space, Ctrl+A and Enter rows with:

```markdown
| Space | ticks or unticks the highlighted field; a field already in the query opens ticked, and unticking it marks it for removal |
| Ctrl+A | ticks every field shown, or unticks them when they are all ticked; with a filter it covers the matching rows only, fields in the query included |
| Enter | takes the fields marked for removal out of the query, adds every ticked field, and returns to the editor |
```

- [ ] **Step 4: Describe the rows and what Enter does**

Replace this paragraph:

```markdown
A row reads `[x] AccountId  reference  Account ID`; required fields are bold. A
field already in the query's field list shows `[-]` and cannot be ticked.
```

with:

```markdown
A row reads `[x] AccountId  reference  Account ID`; required fields are bold. A
field already in the query's field list opens ticked and keeps its dim name, and Space unticks it,
which marks it for removal; its box then shows `[ ]`.
```

and replace this paragraph:

```markdown
Enter adds the ticked names to the existing field list in the order the schema
lists them, skipping any name already there whatever its case, and leaves the
cursor after the last name added. A field list that is empty or that is only
`*` is replaced. If the tool failed or printed no table, the box shows why and
then the tool's own output, which Up and Down scroll.
```

with:

```markdown
Enter takes the fields marked for removal out of the field list, and then adds the ticked names in
the order the schema lists them, skipping any name already there whatever its case. The cursor
sits after the last name added, or at the end of the field list when only fields were removed.
Removing every field is allowed and leaves an empty list. A field list that is empty or that is
only `*` is replaced. When Enter would neither add nor remove anything the picker says
`Nothing to change.` If the tool failed or printed no table, the box shows why and then the
tool's own output, which Up and Down scroll.
```

- [ ] **Step 5: Check the file**

Run: `python -c "import pathlib; text = pathlib.Path('README.md').read_text(encoding='utf-8'); assert 'two thirds' not in text; assert '[-]' not in text; print('README ok')"`

Expected: `README ok`.

- [ ] **Step 6: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the one third row, the history preview and field removal'
```

---

## Finishing

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, about 565 tests, 8 skips. The suite takes about 140 seconds, so run it in the background and read its output when it ends.

- [ ] **Step 2: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.
