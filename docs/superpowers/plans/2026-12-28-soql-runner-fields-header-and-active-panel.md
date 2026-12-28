# The fields header and the active panel — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the fields picker names its three columns in a header frozen at the top of the pane, and the main view makes the active panel unmistakable by dimming the other two and marking the active one with `▶`.

**Architecture:** `Tui._fields_rows` in `soqlrunner/tui.py` draws a header row and a rule row before the field rows, and tells the keys that move by a page that the pane holds two rows fewer. `BoxedArea` gives a box that can take the focus a `class:idle` border while another box holds it, and puts `▶` in the title of the box that has the focus.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-28-soql-runner-fields-header-and-active-panel-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root. Never append `2>&1` to a `python -m unittest` command.
- The column filter, F7, the sort, the hint wrapping and the output table do not change.
- The header is drawn in the ready state only. The loading line and the failed output keep the whole pane, so paging the failed output is unchanged.
- `class:idle` is `dim` and nothing else. Do not write it as `class:border.<area>.idle`: prompt_toolkit expands `class:a.b.c` to `a`, `a.b` and `a.b.c` and merges them, so the area's colour would come back with the dim.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest tests.test_tui' >/dev/null || break; sleep 5; done`.

---

### Task 1: the fields header and its rule

**Files:**
- Modify: `soqlrunner/tui.py` — `_fields_rows`, `_field_rows`, and two new helpers `_field_widths`, `_fields_header`, `_fields_rule`
- Test: `tests/test_tui.py` — new `FieldsHeaderTest`, and the existing tests that pin the old row counts and offsets

**Interfaces:**
- Consumes: `FIELDS_COLUMNS = ("API Name", "Type", "Label")`, `self._schema_column`, `self._schema_fields`, `self._schema_shown`, `self._schema_top`, `self._schema_index`, `self._schema_state`, `self._schema_height`, `_clip(text, width)`, `StyleAndTextTuples` — all already in `soqlrunner/tui.py`.
- Produces:
  - `Tui._field_widths() -> tuple[int, int]` — the widths the API name and the type are padded to in every row of the list.
  - `Tui._fields_header(width: int) -> StyleAndTextTuples` — the column names laid out like a field row, the cursor's column carrying `class:table.header class:cell.selected`.
  - `Tui._fields_rule(width: int) -> StyleAndTextTuples` — the dashes under the header.
  - In the ready state `_fields_rows` returns `[header, rule, *field rows]`, and `self._schema_height` is `max(1, height - 2)`.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class FieldsHeaderTest(TuiTestCase):
    """The fields picker names its columns at the top and keeps them there."""

    def schema_settings(self):
        return make_settings(self.tmp, schema=True)

    async def open_fields(self, chunks=(), lines=None):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        rows = SCHEMA_ROWS if lines is None else lines
        return await self.drive(
            [ENTER, ENTER, F7, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=rows)),
        )

    async def test_the_header_names_the_three_columns(self):
        tui = await self.open_fields()

        header = row_text(tui._fields_rows(10, 80)[0])

        self.assertTrue(header.startswith("     API Name"))
        self.assertIn("Type", header)
        self.assertTrue(header.endswith("Label"))

    async def test_the_header_and_the_rule_are_the_first_two_rows(self):
        tui = await self.open_fields()

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertEqual(set(rows[1]), {"-"})
        self.assertTrue(rows[2].startswith(" [x] Id"))

    async def test_the_header_stays_while_the_list_scrolls(self):
        tui = await self.open_fields(lines=schema_rows(20))

        tui._fields_rows(5, 80)
        for _ in range(6):
            tui._move_field(1)
        rows = [row_text(row) for row in tui._fields_rows(5, 80)]

        self.assertTrue(rows[0].startswith("     API Name"))
        self.assertEqual(tui.fields_top, 4)
        self.assertIn("Field_04", rows[2])

    async def test_the_cursor_column_is_marked_in_the_header(self):
        tui = await self.open_fields()

        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertEqual(marked, ["API Name"])

        tui._move_field_column(1)
        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertEqual(marked, ["Type"])

    async def test_the_mark_stays_on_the_cursor_column_when_f7_matches_every_column(self):
        tui = await self.open_fields([RIGHT, F7])

        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertTrue(tui._schema_all_columns)
        self.assertEqual(marked, ["Type"])

    async def test_the_pane_spends_two_rows_on_the_header(self):
        tui = await self.open_fields(lines=schema_rows(20))

        tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_height, 3)

        tui._move_field(1)
        tui._page_field(1)

        self.assertEqual(tui.fields_index, 4)

    async def test_a_one_row_pane_shows_the_header_alone(self):
        tui = await self.open_fields()

        rows = [row_text(row) for row in tui._fields_rows(1, 80)]

        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith("     API Name"))

    async def test_the_loading_pane_draws_no_header(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, blocking=True)
            ),
        )
        rows = [row_text(row) for row in tui._fields_rows(5, 60)]

        self.assertEqual(tui.fields_state, "loading")
        self.assertEqual(len(rows), 1)
        self.assertIn("loading", rows[0])

    async def test_the_failed_pane_draws_no_header(self):
        tui = await self.open_fields(lines=["nothing here"])

        rows = [row_text(row) for row in tui._fields_rows(5, 60)]

        self.assertEqual(tui.fields_state, "failed")
        self.assertIn("No schema table", rows[0])

    async def test_no_match_sits_under_the_header(self):
        tui = await self.open_fields(["zzz"])

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[0].startswith("     API Name"))
        self.assertIn("(no match)", rows[2])
```

Then rewrite the existing tests that pin the old row counts and offsets. The pane is five rows tall in the scrolling tests, so it now shows three fields, and every field row sits two rows lower in the drawn list.

`FieldsViewTest.test_the_list_appears_when_the_tool_ends` — the body becomes:

```python
        self.assertEqual(tui.fields_state, "ready")
        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertEqual(len(rows), 6)
        self.assertTrue(rows[2].startswith(" [x] Id"))
        self.assertIn("Record ID", rows[2])
        self.assertIn("Region", rows[5])
```

`FieldsViewTest.test_a_field_in_the_query_in_another_case_opens_ticked` — `rows[0]` becomes `rows[2]`:

```python
        self.assertTrue(rows[2].startswith(" [x] Id"))
```

`FieldsViewTest.test_a_field_in_the_query_shows_an_empty_box_when_unticked` — `rows[0]` becomes `rows[2]`:

```python
        self.assertTrue(rows[2].startswith(" [ ] Id"))
```

`FieldsViewTest.test_the_filter_narrows_the_list` — the body becomes:

```python
        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertEqual(len(rows), 3)
        self.assertIn("Region__c", rows[2])
        self.assertEqual(tui.fields_ticks, {"Name"})
```

`FieldsViewTest.test_down_moves_the_bar_inside_the_page` — the assertions become:

```python
        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 4)
        self.assertIn("Id", row_text(rows[2]))
```

`FieldsViewTest.test_the_window_scrolls_only_when_the_bar_reaches_the_bottom` — the body becomes:

```python
        tui._fields_rows(5, 80)
        for _ in range(4):
            tui._move_field(1)

        self.assertEqual(tui.fields_index, 4)
        self.assertEqual(tui.fields_top, 2)

        tui._move_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 3)
        self.assertEqual(selected_row(rows), 4)
```

`FieldsViewTest.test_up_scrolls_the_window_back_at_the_top_edge` — the body becomes:

```python
        tui._fields_rows(5, 80)
        for _ in range(6):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 4)

        tui._move_field(-1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 4)
        self.assertEqual(selected_row(rows), 3)

        for _ in range(3):
            tui._move_field(-1)
        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 2)

        tui._move_field(-1)

        self.assertEqual(tui.fields_index, 1)
        self.assertEqual(tui.fields_top, 1)
```

`FieldsViewTest.test_down_on_the_last_row_and_up_on_the_first_do_nothing` — `self.assertEqual(tui.fields_top, 15)` becomes `self.assertEqual(tui.fields_top, 17)`.

`FieldsViewTest.test_home_and_end_take_the_window_to_the_top_and_bottom` — the assertions become:

```python
        self.assertEqual(tui.fields_index, 19)
        self.assertEqual(tui.fields_top, 17)
        self.assertEqual(selected_row(rows), 4)
        self.assertIn("Field_19", row_text(rows[4]))

        tui._jump_field(False)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 2)
        self.assertIn("Id", row_text(rows[2]))
```

`FieldsViewTest.test_a_filter_puts_the_window_back_at_the_top` and `FieldsViewTest.test_reopening_the_picker_puts_the_window_back_at_the_top` — in both, `self.assertEqual(tui.fields_top, 4)` becomes `self.assertEqual(tui.fields_top, 6)`.

`FieldsViewTest.test_page_down_moves_one_screen_and_keeps_the_bar_in_place` — the assertions become:

```python
        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 3)
        self.assertEqual(selected_row(rows), 4)
```

`FieldsViewTest.test_page_up_moves_back_one_screen` — the assertions become:

```python
        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 4)
```

`FieldsViewTest.test_paging_stops_at_both_ends` — the last three assertions become:

```python
        self.assertEqual(tui.fields_index, 19)
        self.assertEqual(tui.fields_top, 17)
        self.assertEqual(selected_row(rows), 4)
```

`RealSchemaToolTest.test_f7_reads_the_schema_the_real_tool_prints` — `rows[0]` becomes `rows[2]`:

```python
        self.assertTrue(rows[2].startswith(" [x] Id"))
```

These tests stay as they are: `test_the_view_shows_the_loading_line_while_the_tool_runs`, `test_a_tool_that_fails_shows_the_reason_and_its_output`, `test_output_with_no_table_is_a_failure`, `test_paging_scrolls_the_raw_output_when_the_tool_failed` (the loading and failed panes draw no header), and `test_the_page_keys_move_one_screen` (it reads `fields_height`, which now is the rows left for fields).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsHeaderTest tests.test_tui.FieldsViewTest tests.test_tui.RealSchemaToolTest`

Expected: FAIL. `FieldsHeaderTest` fails on every test (`rows[0]` is a field row, not a header), and `FieldsViewTest` fails on the counts and offsets that were rewritten.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, replace `_fields_rows` and the head of `_field_rows` with this:

```python
    def _fields_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own height is only known here, so it is kept for the keys
        # that move by a page.
        if self._schema_state == "loading":
            self._schema_height = max(1, height)
            return [[("", f"   loading the schema of {self._schema_table} ...")]]
        if self._schema_state == "failed":
            self._schema_height = max(1, height)
            # The reason first, then whatever the tool printed, so a tool that
            # failed can be seen without leaving the view.
            lines = [self._schema_note, *self._schema_lines]
            start = max(0, min(self._schema_top, max(0, len(lines) - height)))
            return [
                [("", _clip("   " + line, max(1, width - 2)))]
                for line in lines[start : start + height]
            ]
        if self._schema_state != "ready":
            self._schema_height = max(1, height)
            return self._field_rows(height, width)
        # The header and the rule are frozen at the top, so the pane spends two
        # rows on them and the keys that move by a page move by what is left.
        self._schema_height = max(1, height - 2)
        rows = [self._fields_header(width)]
        room = height - 2
        if room >= 0:
            rows.append(self._fields_rule(width))
        if room >= 1:
            rows.extend(self._field_rows(room, width))
        return rows

    def _field_widths(self) -> tuple[int, int]:
        """How wide the API name and the type are in every row of the list."""
        names = (len(field.api_name) for field in self._schema_fields)
        types = (len(field.type) for field in self._schema_fields)
        name_width = min(max(names, default=len(FIELDS_COLUMNS[0])), 40)
        type_width = min(max(types, default=len(FIELDS_COLUMNS[1])), 16)
        return name_width, type_width

    def _fields_header(self, width: int) -> StyleAndTextTuples:
        """The column names, laid out the way a field row is.

        The column the cursor is on carries the classes the table views give
        the head of the bar's column, so the column the filter matches can be
        seen in the list and not only in the prompt.
        """
        name_width, type_width = self._field_widths()
        widths = (name_width, type_width, len(FIELDS_COLUMNS[2]))
        parts: StyleAndTextTuples = [("class:table.header", "     ")]
        for index, title in enumerate(FIELDS_COLUMNS):
            style = "class:table.header"
            if index == self._schema_column:
                style += " class:cell.selected"
            text = f"{title:<{widths[index]}}"
            if index < len(FIELDS_COLUMNS) - 1:
                text += "  "
            parts.append((style, text))
        full = _clip("".join(text for _style, text in parts), max(1, width - 2))
        header: StyleAndTextTuples = []
        place = 0
        for style, text in parts:
            piece = full[place : place + len(text)]
            if piece:
                header.append((style, piece))
            place += len(text)
        return header

    def _fields_rule(self, width: int) -> StyleAndTextTuples:
        """The dashes under the column names, as wide as a row."""
        return [("", "-" * max(1, width - 2))]

    def _field_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        shown = self._schema_shown
        if not shown:
            return [[("", "   (no match)")]]
        top = self._schema_top
        name_width, type_width = self._field_widths()
        rows = []
        for offset, field in enumerate(shown[top : top + height]):
            rows.append(
                self._field_row(
                    field,
                    top + offset == self._schema_index,
                    width,
                    name_width,
                    type_width,
                )
            )
        return rows
```

Leave `_field_row` and every other method alone.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsHeaderTest tests.test_tui.FieldsViewTest tests.test_tui.RealSchemaToolTest tests.test_tui.FieldsColumnFilterTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: name and freeze the fields picker columns'
```

---

### Task 2: the active panel

**Files:**
- Modify: `soqlrunner/tui.py` — `STYLE` and `BoxedArea.__init__`, `BoxedArea.border_class`, `BoxedArea.top_line`
- Test: `tests/test_tui.py` — `BoxesAndColourTest`, `MainLayoutTest`

**Interfaces:**
- Consumes: `BoxedArea(body, name, area, focused=None, right=None, width=None, height=None)`, `STYLE` — both already in `soqlrunner/tui.py`.
- Produces:
  - `BoxedArea.border_class() -> str`: `class:border.<area>.focus` while focused, `class:border.<area>` for a box that was built without a `focused` callable, `class:idle` otherwise.
  - `class:idle` in `STYLE`, which is `dim` alone.
  - `BoxedArea.top_line(width)` puts ` ▶ ` in front of the name while the box is focused.

- [ ] **Step 1: Write the failing tests**

In `BoxesAndColourTest`, replace `test_the_three_areas_are_boxed`, `test_the_focused_area_is_the_bold_one` and `test_each_area_has_its_own_colour` with these, and add the four new tests after them:

```python
    async def test_the_three_areas_are_boxed(self):
        buffer = StringIO()

        await self.drive([], output=PlainTextOutput(buffer))

        screen = buffer.getvalue()
        self.assertIn("┌─ ▶ Login ", screen)
        self.assertIn("┌─ History (pick a login) ", screen)
        self.assertIn("┌─ SOQL ", screen)
        self.assertIn("└", screen)
        self.assertIn("│", screen)

    async def test_the_focused_area_is_the_bold_one(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.history_box.border_class(), "class:border.history.focus")
        self.assertEqual(tui.login_box.border_class(), "class:idle")
        self.assertEqual(tui.editor_box.border_class(), "class:idle")

    async def test_each_area_has_its_own_colour(self):
        from soqlrunner.tui import STYLE

        colours = {
            area: STYLE.get_attrs_for_style_str(f"class:border.{area}.focus").color
            for area in ("login", "history", "editor", "output")
        }

        self.assertEqual(
            colours,
            {
                "login": "ansicyan",
                "history": "ansimagenta",
                "editor": "ansigreen",
                "output": "ansiyellow",
            },
        )
        self.assertTrue(
            STYLE.get_attrs_for_style_str("class:border.login.focus").bold
        )
        # A box that can take the focus is dim, and carries no colour, while
        # another one holds it.
        idle = STYLE.get_attrs_for_style_str("class:idle")
        self.assertEqual(idle.color, "")
        self.assertTrue(idle.dim)

    async def test_the_focused_box_carries_the_marker_and_the_others_do_not(self):
        tui = await self.drive([])

        self.assertIn("┌─ ▶ Login ", row_text(tui.login_box.top_line(80)))
        self.assertNotIn("▶", row_text(tui.history_box.top_line(80)))
        self.assertNotIn("▶", row_text(tui.editor_box.top_line(80)))

    async def test_the_marker_is_drawn_in_the_border_class(self):
        tui = await self.drive([])

        marked = [style for style, text in tui.login_box.top_line(80) if "▶" in text]

        self.assertEqual(marked, ["class:border.login.focus"])

    async def test_a_box_that_never_takes_the_focus_keeps_its_colour(self):
        tui = await self.drive([])

        self.assertEqual(tui.output_box.border_class(), "class:border.output")
        self.assertEqual(tui.cell_box.border_class(), "class:border.output")

    async def test_a_narrow_box_clips_the_marker_with_its_name(self):
        tui = await self.drive([])

        top = row_text(tui.login_box.top_line(8))

        self.assertIn("▶", top)
        self.assertNotIn("Login", top)
        self.assertTrue(top.endswith("┐"))
```

In `MainLayoutTest.test_the_boxes_are_drawn_side_by_side_with_the_editor_below`, the lookup becomes:

```python
        top = next(index for index, line in enumerate(lines) if "┌─ ▶ Login " in line)
```

In `MainLayoutTest.test_the_frame_the_application_closes_on_draws_the_boxes`, the first assertion becomes:

```python
        self.assertIn("┌─ ▶ Login", tail)
```

`OutputBorderTest` and `ConfigErrorScreenTest` stay as they are: the output box, the cell box and the configuration-problem box were built without a `focused` callable, so they keep their colour and their plain title.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.BoxesAndColourTest tests.test_tui.MainLayoutTest`

Expected: FAIL. `test_the_three_areas_are_boxed` finds no `┌─ ▶ Login `, `test_the_focused_area_is_the_bold_one` gets `class:border.login`, and `class:idle` is not in the style yet.

- [ ] **Step 3: Write the implementation**

In `STYLE`, add `"idle": "dim"` next to `"label": "dim"`:

```python
        "label": "dim",
        "idle": "dim",
```

In `BoxedArea.__init__`, keep whether the box can take the focus at all:

```python
        self._name = name
        self._area = area
        self._can_focus = focused is not None
        self._focused = focused if focused is not None else (lambda: False)
```

Replace `border_class` with this:

```python
    def border_class(self) -> str:
        """The class the border is drawn in.

        A box that can take the focus is dim while another one holds it, and
        keeps its own colour and its bold border while it has the focus. A box
        that never takes the focus — the output, the cell and the problem
        screen — keeps its colour, because there is nothing to tell it apart
        from.
        """
        if self._focused():
            return f"class:border.{self._area}.focus"
        if not self._can_focus:
            return f"class:border.{self._area}"
        return "class:idle"
```

In `top_line`, mark the title of the focused box:

```python
        border = self.border_class()
        if self._focused():
            label = f" ▶ {self.name()} "
        else:
            label = f" {self.name()} "
```

The rest of `top_line` stays as it is: `room = width - 3`, the label is clipped with `_clip` when it is wider than the room, and the focused label is drawn in the border class, so the marker is clipped with the name and is part of the box.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.BoxesAndColourTest tests.test_tui.MainLayoutTest tests.test_tui.OutputBorderTest tests.test_tui.ConfigErrorScreenTest tests.test_tui.FieldsHeaderTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark the active panel and dim the others'
```

---

### Task 3: the README, the whole suite, the push

**Files:**
- Modify: `README.md` — the first paragraph of `## Using it`, and the field picker section

**Interfaces:**
- Consumes: the two features as Task 1 and Task 2 left them.
- Produces: nothing other code reads.

- [ ] **Step 1: Describe the active panel**

In `README.md`, in the first paragraph of `## Using it`, replace:

```
The screen has three boxed areas, each with its own colour; the focused one
has a bold border. Focus starts in the login filter.
```

with:

```
The screen has three boxed areas, each with its own colour. The focused one
keeps its colour, gets a bold border and carries `▶` in its title; the other
two are dimmed. Focus starts in the login filter.
```

- [ ] **Step 2: Describe the fields header**

In `README.md`, in `## The field picker`, after the paragraph that ends `The picker always opens with the filter on the column the cursor is on.`, add:

```
The three column names sit in a header at the top of the list, with a rule of
dashes under them, and both stay there while the list scrolls. The header
marks the column the cursor is on, so the column the filter matches can be
seen in the list as well as in the prompt. The header and the rule take two
rows of the pane, so a page is two rows shorter than the box.
```

- [ ] **Step 3: Run the whole suite**

Run in the background: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips, no failures and no errors.

- [ ] **Step 4: Check the line endings**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md docs/superpowers/plans/2026-12-28-soql-runner-fields-header-and-active-panel.md docs/superpowers/specs/2026-12-28-soql-runner-fields-header-and-active-panel-design.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the fields header and the active panel'
```

- [ ] **Step 6: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

---

## Self-review

- **Spec coverage.** The fields header, its rule, the frozen rows, the marked cursor column, the two rows the pane spends, the one-row pane, the loading and failed panes, `(no match)` under the header, the dimmed boxes, the `▶` marker and its clipping each have a test in Task 1 or Task 2. The spec's "Every box that is not focused is drawn dim" was narrowed to the boxes that can take the focus, and the spec was amended to say so before this plan was written.
- **Placeholders.** None: every step carries the test code, the implementation code or the command to run.
- **Type consistency.** `_field_widths` is used by both `_fields_header` and `_field_rows`; `_fields_header` and `_fields_rule` return `StyleAndTextTuples`, the type `_fields_rows` returns a list of. `border_class` keeps returning a style string, so `top_line`, `bottom_line` and `_rail` need no other change.