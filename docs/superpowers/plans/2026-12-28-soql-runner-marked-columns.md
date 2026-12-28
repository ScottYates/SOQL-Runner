# Marked columns in the table views — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** in the output table and the objects picker the filter can match several columns at once — Shift+Left / Shift+Right grow and shrink the run of marked columns, Ctrl+click toggles one, a plain click moves the bar — and mouse support is on only while a table is on screen.

**Architecture:** `TableGrid` grows `marked`, an anchor, and the methods that extend, toggle, clear and locate columns; its search scans `scope()`, the marked columns plus the bar's. `OutputView` passes those calls through. The objects picker keeps its own `marked` and anchor, because it filters with `fuzzy_ranks` rather than the grid's search, and mirrors them into every grid it builds. `SlicedLines` grows an optional click callback, and the application turns mouse support on with a condition that is true only while a table is drawn.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-28-soql-runner-marked-columns-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root. Never append `2>&1` to a `python -m unittest` command.
- F7 keeps its meaning in every view: it switches between the bar's column and every column.
- The fields picker's three-column cursor is left alone.
- Mouse support is on only while a table is on screen: the output view with its table on, or the objects picker with a table ready.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest discover -s tests' >/dev/null || break; sleep 5; done`.

---

### Task 1: the grid marks the columns

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py` — new `MarkedColumnsTest`

**Interfaces:**
- Consumes: `TableGrid.columns`, `column_count`, `column_index`, `row_index`, `top`, `left`, `height`, `width`, `all_columns`, `marked` (new), `_bar_row()`, `_after_column_change(row)`, `_column_span()`, `display_width(column)`, `shown_rows()`, `_room()`, `set_search(...)`, `inherit(other)`, `rows(height, width)`, `SEPARATOR`.
- Produces, all on `TableGrid`:
  - `marked: set[int]` and `_anchor: int`.
  - `scope() -> list[int]` — the columns the search looks at, in column order: every column when `all_columns` is set, otherwise `marked` together with the bar's column.
  - `extend_column(step: int) -> None`, `toggle_column(column: int) -> None`, `select_cell(column: int, position: int | None = None) -> None`.
  - `column_at(x: int) -> int | None`, `row_at(y: int) -> int | None`.
  - `set_marks(marked: set[int], anchor: int) -> None`, `copy_marks(other: "TableGrid") -> None`.
  - Tasks 2, 3 and 4 call these.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tablegrid.py`:

```python
class MarkedColumnsTest(unittest.TestCase):
    """The columns the search looks at besides the bar's."""

    def grid(self):
        return TableGrid(
            ["Id", "Name", "Amount"],
            [
                ["1", "alpha", "10"],
                ["2", "beta", "20"],
                ["3", "gamma", "30"],
            ],
        )

    def test_nothing_is_marked_to_begin_with(self):
        grid = self.grid()

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [0])

    def test_shift_right_marks_the_run_from_the_anchor(self):
        grid = self.grid()

        grid.extend_column(1)
        grid.extend_column(1)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.marked, {0, 1, 2})

    def test_shift_left_shrinks_the_run_back_towards_the_anchor(self):
        grid = self.grid()

        grid.extend_column(1)
        grid.extend_column(1)
        grid.extend_column(-1)

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.marked, {0, 1})

    def test_the_run_grows_leftwards_past_the_anchor(self):
        grid = self.grid()
        grid.move_column(1)  # the anchor is the second column

        grid.extend_column(-1)

        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.marked, {0, 1})

    def test_the_run_stops_at_the_last_column(self):
        grid = self.grid()

        for _ in range(5):
            grid.extend_column(1)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.marked, {0, 1, 2})

    def test_a_plain_move_clears_the_marks(self):
        grid = self.grid()
        grid.extend_column(1)

        grid.move_column(1)

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [2])

    def test_a_plain_jump_clears_the_marks(self):
        grid = self.grid()
        grid.extend_column(1)

        grid.jump_column(True)

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [2])

    def test_toggle_adds_a_column_and_leaves_the_bar_alone(self):
        grid = self.grid()

        grid.toggle_column(2)

        self.assertEqual(grid.marked, {2})
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.scope(), [0, 2])

    def test_toggle_takes_a_column_out_again(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.toggle_column(2)

        self.assertEqual(grid.marked, set())

    def test_toggle_does_nothing_on_the_bar_column(self):
        grid = self.grid()

        grid.toggle_column(0)

        self.assertEqual(grid.marked, set())

    def test_toggle_ignores_a_column_the_table_does_not_hold(self):
        grid = self.grid()

        grid.toggle_column(9)

        self.assertEqual(grid.marked, set())

    def test_the_search_scans_the_marked_columns_and_the_bar(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.set_search("30", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)

    def test_the_search_does_not_look_at_an_unmarked_column(self):
        grid = self.grid()

        grid.set_search("30", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_all_columns_wins_over_the_marks(self):
        grid = self.grid()

        grid.set_search("30", False, False, False, True)

        self.assertEqual(grid.match_count(), 1)
        self.assertEqual(grid.scope(), [0, 1, 2])

    def test_a_marked_column_is_drawn_in_the_header(self):
        grid = self.grid()
        grid.toggle_column(2)

        header = grid.rows(5, 40)[0]
        marked = [text.strip() for style, text in header if "cell.marked" in style]

        self.assertEqual(marked, ["Amount"])

    def test_the_bar_column_keeps_its_own_mark_in_the_header(self):
        grid = self.grid()
        # The pane size is known once it is drawn; without it the bar moving
        # scrolls the first column out of view.
        grid.rows(5, 40)
        grid.extend_column(1)

        header = grid.rows(5, 40)[0]
        styles = {text.strip(): style for style, text in header}

        # The bar has moved to Name, so Id is only marked.
        self.assertIn("cell.selected", styles["Name"])
        self.assertNotIn("cell.marked", styles["Name"])
        self.assertIn("cell.marked", styles["Id"])

    def test_a_click_puts_the_bar_on_a_cell_and_clears_the_marks(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.select_cell(1, 2)

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 2)
        self.assertEqual(grid.marked, set())

    def test_a_click_on_a_column_alone_leaves_the_row(self):
        grid = self.grid()

        grid.select_cell(2)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.row_index, 0)

    def test_column_at_finds_the_drawn_column(self):
        grid = self.grid()
        grid.rows(5, 40)  # the pane size is known once it is drawn

        # Id is two wide, then " | ", then Name, then " | ", then Amount.
        self.assertEqual(grid.column_at(0), 0)
        self.assertEqual(grid.column_at(1), 0)
        self.assertIsNone(grid.column_at(2))
        self.assertEqual(grid.column_at(5), 1)
        self.assertEqual(grid.column_at(13), 2)
        self.assertIsNone(grid.column_at(100))

    def test_row_at_skips_the_header_and_the_rule(self):
        grid = self.grid()
        grid.rows(5, 40)

        self.assertIsNone(grid.row_at(0))
        self.assertIsNone(grid.row_at(1))
        self.assertEqual(grid.row_at(2), 0)
        self.assertEqual(grid.row_at(4), 2)
        self.assertIsNone(grid.row_at(5))

    def test_marks_carry_over_to_a_new_grid_by_name(self):
        old = self.grid()
        old.toggle_column(2)
        new = TableGrid(["Name", "Amount"], [["alpha", "10"]])

        new.copy_marks(old)

        self.assertEqual(new.marked, {1})

    def test_a_mark_whose_column_is_gone_is_dropped(self):
        old = self.grid()
        # The bar moves off the first column first: Ctrl+click on the bar's
        # own column changes nothing, which would leave this test empty.
        old.move_column(1)
        old.toggle_column(0)
        new = TableGrid(["Name"], [["alpha"]])

        new.copy_marks(old)

        self.assertEqual(old.marked, {0})
        self.assertEqual(new.marked, set())

    def test_inherit_keeps_the_marks_and_the_anchor(self):
        old = self.grid()
        old.move_column(1)
        old.extend_column(1)
        new = TableGrid(["Id", "Name", "Amount"], [["9", "zeta", "90"]])

        new.inherit(old)

        self.assertEqual(new.marked, {1, 2})
        self.assertEqual(new.column_index, 2)

    def test_set_marks_takes_what_the_owner_keeps(self):
        grid = self.grid()

        grid.set_marks({1, 5}, 2)

        self.assertEqual(grid.marked, {1})
        self.assertEqual(grid._anchor, 2)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid.MarkedColumnsTest`

Expected: ERROR — `AttributeError: 'TableGrid' object has no attribute 'marked'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tablegrid.py`, add the state in `__init__`, right after `self.all_columns = False`:

```python
        # The columns the search looks at besides the bar's, and the column
        # the run of marked columns is measured from.
        self.marked: set[int] = set()
        self._anchor = 0
```

Make `move_column` and `jump_column` clear the marks and move the anchor. Replace `move_column` with:

```python
    def move_column(self, step: int) -> None:
        """Move the bar left or right; it stops at both ends."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        self.marked = set()
        self._anchor = self.column_index
        self._after_column_change(row)
```

and `jump_column` with:

```python
    def jump_column(self, last: bool) -> None:
        """Put the bar on the first or the last column of the current row."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = self.column_count - 1 if last else 0
        self.marked = set()
        self._anchor = self.column_index
        self._after_column_change(row)
```

Add these methods immediately after `jump_column`:

```python
    def scope(self) -> list[int]:
        """The columns the search looks at, in column order."""
        if self.all_columns:
            return list(range(self.column_count))
        return sorted(self.marked | {self.column_index})

    def extend_column(self, step: int) -> None:
        """Shift+Left / Shift+Right: move the bar and mark the run from the anchor.

        The run grows going out from the anchor and shrinks coming back to it.
        """
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        low, high = sorted((self._anchor, self.column_index))
        self.marked = set(range(low, high + 1))
        self._after_column_change(row)

    def toggle_column(self, column: int) -> None:
        """Ctrl+click: add a column to the marked ones, or take it out.

        The bar's own column is always searched, so it cannot be taken out.
        """
        if not 0 <= column < self.column_count or column == self.column_index:
            return
        row = self._bar_row()
        if column in self.marked:
            self.marked.discard(column)
        else:
            self.marked.add(column)
        self._after_column_change(row)

    def select_cell(self, column: int, position: int | None = None) -> None:
        """A plain click: put the bar on a drawn cell, or on a column alone.

        `position` is the place among the rows shown; None leaves the row
        where it is. The marks are cleared and the column becomes the anchor,
        the way a plain move does.
        """
        if not 0 <= column < self.column_count:
            return
        row = self._bar_row()
        if position is not None:
            shown = self.shown_rows()
            if 0 <= position < len(shown):
                row = shown[position]
        self.column_index = column
        self.marked = set()
        self._anchor = column
        self._after_column_change(row)

    def column_at(self, x: int) -> int | None:
        """The drawn column under pane column x, or None outside them."""
        first, last = self._column_span()
        place = 0
        for column in range(first, last + 1):
            width = self.display_width(column)
            if place <= x < place + width:
                return column
            place += width + len(SEPARATOR)
        return None

    def row_at(self, y: int) -> int | None:
        """The place among the rows shown under pane line y.

        None for the header, the rule, and any line past the last row drawn.
        """
        if y < 2:
            return None
        shown = self.shown_rows()
        position = self.top + (y - 2)
        if position >= min(self.top + self._room(), len(shown)):
            return None
        return position

    def set_marks(self, marked: set[int], anchor: int) -> None:
        """Take the marked columns and the anchor from whoever owns them."""
        self.marked = {
            column for column in marked if 0 <= column < self.column_count
        }
        self._anchor = min(max(anchor, 0), max(self.column_count - 1, 0))

    def copy_marks(self, other: "TableGrid") -> None:
        """Take the marked columns and the anchor of another grid, by name."""
        names = {
            other.columns[column]
            for column in other.marked
            if 0 <= column < len(other.columns)
        }
        anchor = (
            other.columns[other._anchor]
            if 0 <= other._anchor < len(other.columns)
            else None
        )
        self.set_marks(
            {index for index, name in enumerate(self.columns) if name in names},
            self.columns.index(anchor) if anchor in self.columns else self.column_index,
        )
```

In `rows`, mark the header of every marked column that is not the bar's. Replace:

```python
            style = "class:table.header"
            if column == self.column_index:
                style += " class:cell.selected"
            header.append((style, self.shown_header(column)))
```

with:

```python
            style = "class:table.header"
            if column == self.column_index:
                style += " class:cell.selected"
            elif column in self.marked:
                style += " class:cell.marked"
            header.append((style, self.shown_header(column)))
```

In `_find`, replace:

```python
        columns = (
            range(self.column_count) if self.all_columns else [self.column_index]
        )
```

with:

```python
        columns = self.scope()
```

In `inherit`, take the marks over as well. Replace the first line of the method:

```python
        self.column_index = min(other.column_index, max(self.column_count - 1, 0))
        self.set_search(
```

with:

```python
        self.column_index = min(other.column_index, max(self.column_count - 1, 0))
        self.copy_marks(other)
        self.set_search(
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid`

Expected: PASS — the new class and every existing grid test.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark columns in the table grid'
```

---

### Task 2: the output table

**Files:**
- Modify: `soqlrunner/outputview.py` — `extend_column`, `scope_names`, `export_table`
- Modify: `soqlrunner/tui.py` — `STYLE`, `_scope_prompt`, `_search_prompt`, two key bindings
- Test: `tests/test_tui.py` — new `MarkedColumnsTest`

**Interfaces:**
- Consumes: `TableGrid.scope()`, `extend_column`, `copy_marks` from Task 1.
- Produces:
  - `OutputView.extend_column(step: int) -> None` and `OutputView.scope_names() -> list[str]`.
  - `_scope_prompt(names: list[str]) -> str` in `soqlrunner/tui.py` — a module-level helper next to `_clip`.
  - `cell.marked` in `STYLE`.
  - Task 4 adds `OutputView.click`.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class MarkedColumnsTest(TuiTestCase):
    """The columns a filter matches, in the output table and the objects picker."""

    RECORDS = (
        '[{"Id": "1", "Name": "alpha", "Amount": "10"},'
        ' {"Id": "2", "Name": "beta", "Amount": "20"},'
        ' {"Id": "3", "Name": "gamma", "Amount": "30"}]'
    )
    WIDE = '[{"A": "1", "B": "2", "C": "3", "D": "4"}]'
    # The second row holds "a" in Amount alone, so an export that follows the
    # marked columns keeps it while one that only looks at the bar's column
    # drops it.
    CSV_RECORDS = (
        '[{"Id": "1", "Name": "alpha", "Amount": "10"},'
        ' {"Id": "2", "Name": "zed", "Amount": "xray"}]'
    )

    async def table(self, chunks=(), records=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=[records or self.RECORDS])
            ),
        )

    async def test_the_search_stays_on_the_bar_column(self):
        tui = await self.table(["30"])

        # 30 is in the Amount column, and the bar is on Id.
        self.assertEqual(tui._output_view.grid.match_count(), 0)

    async def test_shift_right_marks_the_next_column(self):
        tui = await self.table([S_RIGHT])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.marked, {0, 1})

    async def test_the_search_covers_the_marked_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, "30"])

        grid = tui._output_view.grid
        self.assertEqual(grid.marked, {0, 1, 2})
        self.assertEqual(grid.match_count(), 1)

    async def test_a_plain_arrow_clears_the_marks(self):
        tui = await self.table([S_RIGHT, LEFT])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.marked, set())

    async def test_the_prompt_names_one_column(self):
        tui = await self.table([])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")

    async def test_the_prompt_names_the_marked_columns(self):
        tui = await self.table([S_RIGHT])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id, Name: ")

    async def test_the_prompt_counts_more_than_three_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, S_RIGHT], records=self.WIDE)

        self.assertEqual(row_text(tui._search_prompt()), " Find in 4 columns: ")

    async def test_f7_still_means_every_column(self):
        tui = await self.table([S_RIGHT, F7])

        self.assertTrue(tui._output_view.search_all_columns)
        self.assertEqual(row_text(tui._search_prompt()), " Find in all columns: ")

    async def test_the_csv_follows_the_marked_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, "a", F4], records=self.CSV_RECORDS)

        _columns, rows = tui._output_view.export_table()

        # The bar sits on Name, where the first match is; the second row only
        # matches in Amount, which is marked, so it is exported as well.
        self.assertEqual(rows, [["1", "alpha", "10"], ["2", "zed", "xray"]])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest`

Expected: FAIL — `test_the_search_covers_the_marked_columns` gets `0` matches, the prompt tests get ` Find in Id: `, and `test_the_csv_follows_the_marked_columns` gets three rows.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/outputview.py`, add these two methods after `select_column_edge`:

```python
    def extend_column(self, step: int) -> None:
        """Shift+Left / Shift+Right in the table: grow or shrink the marked run."""
        if self.grid is not None:
            self.grid.extend_column(step)

    def scope_names(self) -> list[str]:
        """The names of the columns the search looks at, in column order."""
        if self.grid is None:
            return []
        return [self.grid.columns[column] for column in self.grid.scope()]
```

In `export_table`, carry the marks to the grid it builds. Replace:

```python
            all_columns = self.search_all_columns
        grid.set_search(
```

with:

```python
            all_columns = self.search_all_columns
            grid.copy_marks(self.grid)
        grid.set_search(
```

In `soqlrunner/tui.py`, add the style next to `cell.space`:

```python
        "cell.space": "bg:#3c3c3c",
        "cell.marked": "bg:#3c3c3c",
```

Add the helper next to `_clip`:

```python
def _scope_prompt(names: list[str]) -> str:
    """How a prompt names the columns a filter matches."""
    if len(names) == 1:
        return names[0]
    if len(names) <= 3:
        return ", ".join(names)
    return f"{len(names)} columns"
```

Replace the last line of `_search_prompt`:

```python
        return [("class:label", f" Find in {grid.columns[grid.column_index]}: ")]
```

with:

```python
        return [("class:label", f" Find in {_scope_prompt(view.scope_names())}: ")]
```

Add the two bindings right after the `_bar_right` binding:

```python
        @bindings.add("s-left", filter=output & table)
        def _bar_extend_left(event):
            self._output_view.extend_column(-1)

        @bindings.add("s-right", filter=output & table)
        def _bar_extend_right(event):
            self._output_view.extend_column(1)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest tests.test_tui.OutputScopeKeysTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark columns to search in the output table'
```

---

### Task 3: the objects picker

**Files:**
- Modify: `soqlrunner/tui.py` — the picker's state, `_refresh_objects_matches`, `_set_objects_column`, three new methods, `_objects_filter_prompt`, `open_objects`, two key bindings
- Test: `tests/test_tui.py` — seven tests appended to `MarkedColumnsTest`

**Interfaces:**
- Consumes: `TableGrid.set_marks`, `extend_column`'s run rule and `scope()` from Task 1; `_scope_prompt` from Task 2; `OBJECT_COLUMNS`, `object_table`, `fuzzy_ranks`.
- Produces:
  - `Tui._objects_marked: set[int]`, `Tui._objects_anchor: int`.
  - `Tui._filter_objects_on(column: int, grid: TableGrid) -> None`, `Tui._extend_object_column(step: int) -> None`, `Tui._toggle_object_column(column: int) -> None`.
  - Task 4's `_objects_click` calls `_toggle_object_column`.

- [ ] **Step 1: Write the failing tests**

Append these tests to `MarkedColumnsTest` in `tests/test_tui.py`:

```python
    async def objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=make_settings(self.tmp, objects=True),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_shift_right_marks_the_next_column_in_the_picker(self):
        tui = await self.objects([S_RIGHT])

        self.assertEqual(tui._objects_marked, {0, 1})
        self.assertEqual(tui._objects_grid.marked, {0, 1})

    async def test_the_picker_filter_stays_on_the_bar_column(self):
        tui = await self.objects(["true"])

        # The API name of no object holds "true".
        self.assertEqual([item.api_name for item in tui._objects_shown], [])

    async def test_the_picker_filter_covers_the_marked_columns(self):
        tui = await self.objects([S_RIGHT, S_RIGHT, "true"])

        self.assertEqual(tui._objects_marked, {0, 1, 2})
        self.assertEqual(
            [item.api_name for item in tui._objects_shown], ["Custom_Object__c"]
        )

    async def test_a_plain_arrow_clears_the_picker_marks(self):
        tui = await self.objects([S_RIGHT, S_RIGHT, LEFT])

        self.assertEqual(tui._objects_marked, set())
        self.assertEqual(tui._objects_grid.column_index, 1)

    async def test_the_picker_prompt_names_the_marked_columns(self):
        tui = await self.objects([S_RIGHT])

        self.assertEqual(
            row_text(tui._objects_filter_prompt()), " filter API Name, Label "
        )

    async def test_f7_still_matches_every_column_in_the_picker(self):
        tui = await self.objects([S_RIGHT, F7, "true"])

        self.assertTrue(tui._objects_all_columns)
        self.assertEqual(
            sorted(item.api_name for item in tui._objects_shown),
            ["Account", "AccountHistory", "Custom_Object__c"],
        )

    async def test_reopening_the_picker_clears_the_marks(self):
        tui = await self.objects([S_RIGHT, ESCAPE, F8])

        self.assertEqual(tui._objects_marked, set())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest`

Expected: FAIL — `_objects_marked` does not exist, the filter still matches the bar's column alone, and the prompt reads ` filter API Name `.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add the state next to `_objects_all_columns` in `__init__`:

```python
        self._objects_column = 0
        self._objects_all_columns = False
        # The columns the filter matches besides the bar's, and the column the
        # run of marked columns is measured from.
        self._objects_marked: set[int] = set()
        self._objects_anchor = 0
```

In `open_objects`, clear the marks where the scope is reset — replace:

```python
        self._objects_all_columns = False
```

with:

```python
        self._objects_all_columns = False
        self._objects_marked = set()
        self._objects_anchor = self._objects_column
```

In `_refresh_objects_matches`, replace:

```python
        values = rows if self._objects_all_columns else [[row[column]] for row in rows]
```

with:

```python
        if self._objects_all_columns:
            values = rows
        else:
            scope = sorted(self._objects_marked | {column})
            values = [[row[index] for index in scope] for row in rows]
```

and, in the same method, mirror the marks into the grid it builds — replace:

```python
        grid.column_index = column
        shown = grid.shown_rows()
```

with:

```python
        grid.column_index = column
        grid.set_marks(self._objects_marked, self._objects_anchor)
        shown = grid.shown_rows()
```

Replace `_set_objects_column` with these four methods:

```python
    def _set_objects_column(self, column: int, grid: TableGrid) -> None:
        """Put the bar on a column, clear the marks and run the filter again."""
        column = min(max(column, 0), max(grid.column_count - 1, 0))
        self._objects_marked = set()
        self._objects_anchor = column
        self._filter_objects_on(column, grid)

    def _filter_objects_on(self, column: int, grid: TableGrid) -> None:
        """Run the filter against a column, keeping the bar where it can be."""
        if not self.objects_filter.text:
            # Nothing to run again, so the grid is left as it is.
            grid.column_index = column
            self._objects_column = column
            grid.set_marks(self._objects_marked, self._objects_anchor)
            return
        keep = None
        place = grid.row_index
        if grid.has_selection():
            keep = self._objects_shown[grid.shown_rows()[grid.row_index]]
        self._objects_column = column
        self._refresh_objects_matches(keep=keep, place=place)

    def _extend_object_column(self, step: int) -> None:
        """Shift+Left / Shift+Right: mark the run from the anchor to the bar."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.columns:
            return
        column = min(max(grid.column_index + step, 0), grid.column_count - 1)
        low, high = sorted((self._objects_anchor, column))
        self._objects_marked = set(range(low, high + 1))
        self._filter_objects_on(column, grid)

    def _toggle_object_column(self, column: int) -> None:
        """Ctrl+click: add a column to the marked ones, or take it out."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        if not 0 <= column < grid.column_count or column == grid.column_index:
            return
        if column in self._objects_marked:
            self._objects_marked.discard(column)
        else:
            self._objects_marked.add(column)
        self._filter_objects_on(grid.column_index, grid)
```

Replace `_objects_filter_prompt` with:

```python
    def _objects_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the objects filter: the columns it matches."""
        if self._objects_all_columns:
            return [("class:label", " filter all columns ")]
        column = min(self._objects_column, len(OBJECT_COLUMNS) - 1)
        marked = {
            index for index in self._objects_marked if index < len(OBJECT_COLUMNS)
        }
        names = [OBJECT_COLUMNS[index] for index in sorted(marked | {column})]
        return [("class:label", f" filter {_scope_prompt(names)} ")]
```

Add the two bindings right after the `_objects_right` binding:

```python
        @bindings.add("s-left", filter=objects)
        def _objects_extend_left(event):
            self._extend_object_column(-1)

        @bindings.add("s-right", filter=objects)
        def _objects_extend_right(event):
            self._extend_object_column(1)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest tests.test_tui.ObjectsColumnFilterTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark columns to filter on in the objects picker'
```

---

### Task 4: the mouse

**Files:**
- Modify: `soqlrunner/tui.py` — the mouse imports, `SlicedLines`, the two panes, `_output_click`, `_objects_click`, `_table_on_screen`, the application's `mouse_support`
- Modify: `soqlrunner/outputview.py` — `click`
- Test: `tests/test_tui.py` — seven tests appended to `MarkedColumnsTest`, and two imports

**Interfaces:**
- Consumes: `TableGrid.column_at`, `row_at`, `select_cell`, `toggle_column` from Task 1; `_toggle_object_column` from Task 3.
- Produces:
  - `SlicedLines(rows, on_click=None)` — `on_click(x, y, control)` is called for a press of the left button, and the event is then handled.
  - `Tui._output_pane`, `Tui._objects_pane`, `Tui._output_click(x, y, control)`, `Tui._objects_click(x, y, control)`, `Tui._table_on_screen() -> bool`.
  - `OutputView.click(x, y, toggle)`.

- [ ] **Step 1: Write the failing tests**

Add these imports to the top of `tests/test_tui.py`, next to the existing `from prompt_toolkit.data_structures import Size`:

```python
from prompt_toolkit.data_structures import Point, Size
from prompt_toolkit.mouse_events import (
    MouseButton,
    MouseEvent,
    MouseEventType,
    MouseModifier,
)
```

Append these tests to `MarkedColumnsTest`:

```python
    def click(self, pane, x, y, control=False):
        """Press the left button at a pane position; the handler's answer."""
        modifiers = frozenset({MouseModifier.CONTROL}) if control else frozenset()
        return pane.mouse_handler(
            MouseEvent(
                Point(x=x, y=y),
                MouseEventType.MOUSE_DOWN,
                MouseButton.LEFT,
                modifiers,
            )
        )

    def x_in(self, grid, column):
        """A pane column that falls inside a drawn column."""
        return sum(grid.display_width(index) + len(" | ") for index in range(column))

    async def test_a_click_puts_the_bar_on_the_cell(self):
        tui = await self.table([S_RIGHT])
        grid = tui._output_view.grid

        self.assertIsNone(self.click(tui._output_pane, x=5, y=3))

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 1)
        self.assertEqual(grid.marked, set())

    async def test_a_click_on_the_header_keeps_the_row(self):
        tui = await self.table([DOWN])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=13, y=0)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.row_index, 1)

    async def test_ctrl_click_toggles_the_column(self):
        tui = await self.table([])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=13, y=3, control=True)

        self.assertEqual(grid.marked, {2})
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.row_index, 0)

    async def test_a_click_outside_the_columns_does_nothing(self):
        tui = await self.table([])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=60, y=3)

        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.row_index, 0)

    async def test_only_the_left_button_is_handled(self):
        tui = await self.table([])

        event = MouseEvent(
            Point(x=5, y=3), MouseEventType.MOUSE_DOWN, MouseButton.RIGHT, frozenset()
        )

        self.assertIs(tui._output_pane.mouse_handler(event), NotImplemented)

    async def test_a_click_puts_the_bar_on_an_object(self):
        tui = await self.objects([])

        self.click(tui._objects_pane, x=0, y=3)

        # The click rebuilds the table, so the grid is read after it.
        grid = tui._objects_grid
        self.assertEqual(grid.row_index, 1)
        self.assertEqual(grid.column_index, 0)

    async def test_ctrl_click_toggles_an_object_column(self):
        tui = await self.objects([])
        grid = tui._objects_grid

        self.click(tui._objects_pane, x=self.x_in(grid, 1), y=3, control=True)

        self.assertEqual(tui._objects_marked, {1})
        self.assertEqual(grid.column_index, 0)

    async def test_mouse_support_is_on_only_while_a_table_is_on_screen(self):
        tui = await self.table([])

        self.assertTrue(tui.app.mouse_support())

        tui = await self.drive([])

        self.assertFalse(tui.app.mouse_support())

    async def test_a_click_through_the_terminal_reaches_the_table(self):
        # The pane starts one column and one row into the screen, behind the
        # box's rail and top line, and the terminal counts from one: pane
        # column 5, line 3 is screen column 7, row 5.
        tui = await self.table(["\x1b[<0;7;5M"])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest`

Expected: ERROR — `AttributeError: 'Tui' object has no attribute '_output_pane'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add the import next to the other prompt_toolkit imports:

```python
from prompt_toolkit.mouse_events import MouseButton, MouseEventType, MouseModifier
```

Replace `SlicedLines` with:

```python
class SlicedLines(UIControl):
    """Draws the rows a callable builds for the height and width it is given.

    A pane whose owner wants to know about clicks is handed `on_click`, which
    is called with the pane column and line of the press and whether Ctrl was
    held.
    """

    def __init__(self, rows, on_click=None) -> None:
        self._rows = rows
        self._on_click = on_click

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(height, width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )

    def mouse_handler(self, mouse_event):
        """A press of the left button, when the owner wants to know about it."""
        if self._on_click is None:
            return NotImplemented
        if mouse_event.event_type != MouseEventType.MOUSE_DOWN:
            return NotImplemented
        if mouse_event.button != MouseButton.LEFT:
            return NotImplemented
        self._on_click(
            mouse_event.position.x,
            mouse_event.position.y,
            MouseModifier.CONTROL in mouse_event.modifiers,
        )
        return None
```

Keep the two panes so a test can press on them. Replace the output box's construction:

```python
        self.output_box = BoxedArea(
            Window(SlicedLines(self._output_rows)),
            self._output_name,
            "output",
            right=self._output_position,
        )
```

with:

```python
        self._output_pane = SlicedLines(self._output_rows, on_click=self._output_click)
        self.output_box = BoxedArea(
            Window(self._output_pane),
            self._output_name,
            "output",
            right=self._output_position,
        )
```

and the objects box's construction:

```python
        self.objects_box = BoxedArea(
            Window(SlicedLines(self._objects_rows)),
            self._objects_name,
            "objects",
            lambda: self._has_focus(self.objects_filter),
        )
```

with:

```python
        self._objects_pane = SlicedLines(
            self._objects_rows, on_click=self._objects_click
        )
        self.objects_box = BoxedArea(
            Window(self._objects_pane),
            self._objects_name,
            "objects",
            lambda: self._has_focus(self.objects_filter),
        )
```

In the `Application(...)` call, replace:

```python
            mouse_support=False,
```

with:

```python
            mouse_support=Condition(lambda: self._table_on_screen()),
```

Add these three methods next to `_output_rows`:

```python
    def _table_on_screen(self) -> bool:
        """Whether a table is being drawn, which is when clicks reach it."""
        if self._view == "output":
            return self._output_view.table
        if self._view == "objects":
            return self._objects_state == "ready" and self._objects_grid is not None
        return False

    def _output_click(self, x: int, y: int, control: bool) -> None:
        """A click in the output pane: the table's bar, or a column to toggle."""
        if not self._output_view.table:
            return
        self._output_view.click(x, y, control)

    def _objects_click(self, x: int, y: int, control: bool) -> None:
        """A click in the objects pane: the bar, or a column to toggle."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        column = grid.column_at(x)
        if column is None:
            return
        if control:
            self._toggle_object_column(column)
            return
        keep = None
        place = grid.row_index
        position = grid.row_at(y)
        if position is not None:
            shown = grid.shown_rows()
            if 0 <= position < len(shown):
                keep = self._objects_shown[shown[position]]
                place = position
        self._objects_marked = set()
        self._objects_anchor = column
        self._objects_column = column
        self._refresh_objects_matches(keep=keep, place=place)
```

In `soqlrunner/outputview.py`, add `click` after `extend_column`:

```python
    def click(self, x: int, y: int, toggle: bool) -> None:
        """A click in the table pane: put the bar there, or toggle a column."""
        if self.grid is None:
            return
        column = self.grid.column_at(x)
        if column is None:
            return
        if toggle:
            self.grid.toggle_column(column)
            return
        self.grid.select_cell(column, self.grid.row_at(y))
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.MarkedColumnsTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py soqlrunner/outputview.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: click the table to move the bar or mark a column'
```

---

### Task 5: the Windows console

**Files:**
- Modify: `soqlrunner/console_input.py` — `mouse_input_mode`, `ConsoleMouseInput`, `console_mouse_input`, `mouse_aware`, `mouse_data_with_state`, `windows_mouse`, and `CtrlEnterReader._handle_mouse`
- Modify: `soqlrunner/tui.py` — the app output's mouse support, and a binding for `Keys.WindowsMouseEvent`
- Modify: `docs/superpowers/specs/2026-12-28-soql-runner-marked-columns-design.md` — what the Windows console does
- Test: `tests/test_console_input.py` — five new classes; `tests/test_tui.py` — two tests in `MarkedColumnsTest`

**Interfaces:**
- Consumes: `Application.output`, `Renderer.mouse_handlers`, `Renderer.height_is_known`, `Keys.WindowsMouseEvent`, `CTRL_PRESSED`.
- Produces:
  - `mouse_input_mode(on, current) -> int`, `ConsoleMouseInput(read_mode, write_mode)` with `set(on)`, `console_mouse_input() -> ConsoleMouseInput | None`, `mouse_aware(output, mouse_input)`.
  - `mouse_data_with_state(data, control_key_state) -> str` and `windows_mouse(app, data)`.
  - `Tui` binds `Keys.WindowsMouseEvent` and makes its output mouse-aware on Windows.

- [ ] **Step 1: Write the failing tests**

In `tests/test_console_input.py`, replace the import of the module's names with this one, and add the imports it needs:
```python
import sys
import unittest
from collections import defaultdict
from types import SimpleNamespace

from prompt_toolkit.data_structures import Point
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import MouseButton, MouseEventType, MouseModifier

from soqlrunner.console_input import (
    ALT_PRESSED,
    CTRL_PRESSED,
    ENABLE_MOUSE_INPUT,
    ENABLE_QUICK_EDIT_MODE,
    NUMLOCK_ON,
    SHIFT_PRESSED,
    VK_F3,
    ConsoleMouseInput,
    console_mouse_input,
    ctrl_digit_presses,
    mouse_aware,
    mouse_data_with_state,
    mouse_input_mode,
    shift_f3_presses,
    windows_mouse,
)
```

Append these classes to `tests/test_console_input.py`:

```python
class MouseInputModeTest(unittest.TestCase):
    """The console only hands mouse events over when Quick Edit is off."""

    OTHER = 0x0001

    def test_mouse_input_is_turned_on_and_quick_edit_off(self):
        mode = mouse_input_mode(True, ENABLE_QUICK_EDIT_MODE | self.OTHER)

        self.assertEqual(mode & ENABLE_MOUSE_INPUT, ENABLE_MOUSE_INPUT)
        self.assertEqual(mode & ENABLE_QUICK_EDIT_MODE, 0)
        self.assertEqual(mode & self.OTHER, self.OTHER)

    def test_mouse_input_is_turned_off_again(self):
        mode = mouse_input_mode(False, ENABLE_MOUSE_INPUT | self.OTHER)

        self.assertEqual(mode & ENABLE_MOUSE_INPUT, 0)
        self.assertEqual(mode & self.OTHER, self.OTHER)


class ConsoleMouseInputTest(unittest.TestCase):
    """The switch remembers the mode, so it can put it back."""

    def setUp(self):
        self.mode = 0x0001
        self.written = []
        self.switch = ConsoleMouseInput(lambda: self.mode, self.written.append)

    def test_turning_it_on_writes_the_mode_once(self):
        self.switch.set(True)

        self.assertEqual(self.written, [ENABLE_MOUSE_INPUT | 0x0001])

    def test_turning_it_on_twice_keeps_the_first_mode(self):
        self.switch.set(True)
        self.mode = 0x0002  # something else moved the console on meanwhile

        self.switch.set(True)

        self.assertEqual(len(self.written), 1)

    def test_turning_it_off_puts_the_mode_back(self):
        self.switch.set(True)

        self.switch.set(False)

        self.assertEqual(self.written[-1], 0x0001)

    def test_turning_it_off_twice_writes_nothing_more(self):
        self.switch.set(True)
        self.switch.set(False)

        self.switch.set(False)

        self.assertEqual(len(self.written), 2)

    def test_turning_it_off_without_on_writes_nothing(self):
        self.switch.set(False)

        self.assertEqual(self.written, [])


class MouseAwareOutputTest(unittest.TestCase):
    """The output's own mouse support still runs."""

    class FakeOutput:
        def __init__(self):
            self.calls = []

        def enable_mouse_support(self):
            self.calls.append("enable")

        def disable_mouse_support(self):
            self.calls.append("disable")

    class FakeSwitch:
        def __init__(self):
            self.calls = []

        def set(self, on):
            self.calls.append(on)

    def test_enabling_asks_the_console_as_well(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()
        mouse_aware(output, switch)

        output.enable_mouse_support()

        self.assertEqual(switch.calls, [True])
        self.assertEqual(output.calls, ["enable"])

    def test_disabling_puts_the_console_back(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()
        mouse_aware(output, switch)

        output.disable_mouse_support()

        self.assertEqual(switch.calls, [False])
        self.assertEqual(output.calls, ["disable"])

    def test_the_output_stays_the_same_object(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()

        self.assertIs(mouse_aware(output, switch), output)


class MouseDataWithStateTest(unittest.TestCase):
    def test_the_state_is_added_to_the_data(self):
        self.assertEqual(
            mouse_data_with_state("LEFT;MOUSE_DOWN;7;5", CTRL_PRESSED),
            f"LEFT;MOUSE_DOWN;7;5;{CTRL_PRESSED}",
        )


class WindowsMouseTest(unittest.TestCase):
    """The console's mouse events keep their modifier flags."""

    def app(self, seen, rows_above=0, height_known=True):
        """An application whose pane handler sits at console column 7, row 5."""

        class Handlers:
            def __init__(self):
                self.mouse_handlers = defaultdict(
                    lambda: defaultdict(lambda: lambda event: NotImplemented)
                )

        class Output:
            def get_win32_screen_buffer_info(self):
                return SimpleNamespace(dwCursorPosition=SimpleNamespace(Y=rows_above))

        class Renderer:
            def __init__(self):
                self.height_is_known = height_known
                self._cursor_pos = Point(x=0, y=0)
                self.mouse_handlers = Handlers()
                self.output = Output()

        class App:
            def __init__(self):
                self.renderer = Renderer()

        made = App()
        handlers = made.renderer.mouse_handlers.mouse_handlers

        def handler(event):
            seen.append(event)
            return None

        handlers[5 - rows_above][7] = handler
        return made

    def test_a_plain_click_has_no_modifier(self):
        seen = []

        result = windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;7;5;0")

        self.assertIsNone(result)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].position, Point(x=7, y=5))
        self.assertEqual(seen[0].button, MouseButton.LEFT)
        self.assertEqual(seen[0].event_type, MouseEventType.MOUSE_DOWN)
        self.assertEqual(seen[0].modifiers, frozenset())

    def test_ctrl_click_carries_the_modifier(self):
        seen = []

        windows_mouse(self.app(seen), f"LEFT;MOUSE_DOWN;7;5;{CTRL_PRESSED}")

        self.assertEqual(seen[0].modifiers, frozenset({MouseModifier.CONTROL}))

    def test_data_without_a_state_is_plain(self):
        seen = []

        windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;7;5")

        self.assertEqual(seen[0].modifiers, frozenset())

    def test_the_rows_above_the_layout_come_off(self):
        seen = []

        windows_mouse(self.app(seen, rows_above=2), "LEFT;MOUSE_DOWN;7;5;0")

        self.assertEqual(seen[0].position, Point(x=7, y=3))

    def test_a_click_nothing_handles_is_not_handled(self):
        seen = []

        result = windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;1;1;0")

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])

    def test_data_that_cannot_be_read_is_not_handled(self):
        seen = []

        result = windows_mouse(self.app(seen), "nonsense")

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])

    def test_an_unknown_height_is_not_handled(self):
        seen = []

        result = windows_mouse(
            self.app(seen, height_known=False), "LEFT;MOUSE_DOWN;7;5;0"
        )

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])


@unittest.skipIf(sys.platform == "win32", "the console switch is real on Windows")
class ConsoleMouseInputOffWindowsTest(unittest.TestCase):
    def test_there_is_no_switch(self):
        self.assertIsNone(console_mouse_input())
```

Append these two tests to `MarkedColumnsTest` in `tests/test_tui.py`, and import `Keys` next to the other prompt_toolkit imports:
```python
async def test_the_windows_mouse_key_goes_to_the_console_reader(self):
        tui = await self.drive([])
        event = mock.Mock(app=tui.app, data="LEFT;MOUSE_DOWN;7;5;8")
        bindings = tui._build_key_bindings().get_bindings_for_keys(
            (Keys.WindowsMouseEvent,)
        )

        with mock.patch("soqlrunner.tui.windows_mouse", return_value=None) as handled:
            result = bindings[-1].handler(event)

        handled.assert_called_once_with(tui.app, "LEFT;MOUSE_DOWN;7;5;8")
        self.assertIsNone(result)

    async def test_the_output_switches_the_console_mouse_input(self):
        switch = mock.Mock()

        with mock.patch("soqlrunner.tui.console_mouse_input", return_value=switch):
            tui = await self.drive([])

        tui.app.output.enable_mouse_support()
        tui.app.output.disable_mouse_support()

        self.assertEqual(switch.set.call_args_list, [mock.call(True), mock.call(False)])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_console_input tests.test_tui.MarkedColumnsTest`

Expected: ERROR — `ImportError: cannot import name 'mouse_input_mode' from 'soqlrunner.console_input'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/console_input.py`, add the imports and these names:
```python
from prompt_toolkit.data_structures import Point
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding.key_processor import KeyPress
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import (
    MouseButton,
    MouseEvent,
    MouseEventType,
    MouseModifier,
)
```

Add these names to `soqlrunner/console_input.py`:

```python
# The console's input mode flags for mouse events. Quick Edit has to be off
# as well: while it is on the console keeps clicks for its own selection and
# never reports them.
ENABLE_MOUSE_INPUT = 0x0010
ENABLE_QUICK_EDIT_MODE = 0x0040


def mouse_input_mode(on: bool, current: int) -> int:
    """The console input mode with mouse input on, or off again."""
    if on:
        return (current | ENABLE_MOUSE_INPUT) & ~ENABLE_QUICK_EDIT_MODE
    return current & ~ENABLE_MOUSE_INPUT


class ConsoleMouseInput:
    """Turns the console's mouse input on and puts the mode back afterwards.

    prompt_toolkit's Windows Terminal output only writes the escape codes
    that ask for mouse reporting. The console still has to be told to hand
    mouse events to the record reader this tool uses, or a click never
    arrives.
    """

    def __init__(self, read_mode, write_mode) -> None:
        self._read_mode = read_mode
        self._write_mode = write_mode
        self._before: int | None = None

    def set(self, on: bool) -> None:
        """Turn mouse input on, or put the mode back the way it was."""
        if on:
            if self._before is not None:
                return
            self._before = self._read_mode()
            self._write_mode(mouse_input_mode(True, self._before))
            return
        if self._before is None:
            return
        self._write_mode(self._before)
        self._before = None


def console_mouse_input() -> ConsoleMouseInput | None:
    """The switch for the real console on Windows, or None anywhere else."""
    if sys.platform != "win32":
        return None
    from ctypes import byref, windll, wintypes

    from prompt_toolkit.win32_types import STD_INPUT_HANDLE

    handle = wintypes.HANDLE(windll.kernel32.GetStdHandle(STD_INPUT_HANDLE))

    def read_mode() -> int:
        mode = wintypes.DWORD()
        windll.kernel32.GetConsoleMode(handle, byref(mode))
        return mode.value

    def write_mode(mode: int) -> None:
        windll.kernel32.SetConsoleMode(handle, wintypes.DWORD(mode))

    return ConsoleMouseInput(read_mode, write_mode)


def mouse_aware(output, mouse_input):
    """An output whose mouse support also switches the console's mouse input.

    The two methods are set on the output itself rather than on a wrapper, so
    the output stays the object prompt_toolkit recognises and its own mouse
    handling still runs.
    """
    enable = output.enable_mouse_support
    disable = output.disable_mouse_support

    def enable_mouse_support() -> None:
        mouse_input.set(True)
        enable()

    def disable_mouse_support() -> None:
        mouse_input.set(False)
        disable()

    output.enable_mouse_support = enable_mouse_support
    output.disable_mouse_support = disable_mouse_support
    return output


def mouse_data_with_state(data: str, control_key_state: int) -> str:
    """The console's mouse event data with its modifier flags added."""
    return f"{data};{control_key_state}"


def windows_mouse(app, data: str):
    """The handler for a mouse event read from the Windows console.

    prompt_toolkit's own binding for these drops the modifier flags the
    console reports, so Ctrl+click would arrive as a plain click. Returns
    NotImplemented when the event cannot be read or nothing handles it.
    """
    pieces = data.split(";")
    if len(pieces) < 4:
        return NotImplemented
    try:
        button = MouseButton(pieces[0])
        event_type = MouseEventType(pieces[1])
        x = int(pieces[2])
        y = int(pieces[3])
        state = int(pieces[4]) if len(pieces) > 4 else 0
    except ValueError:
        return NotImplemented
    renderer = app.renderer
    if not renderer.height_is_known:
        return NotImplemented
    # The console counts the rows of its buffer that are showing, so the rows
    # above the layout have to come off.
    info = getattr(renderer.output, "get_win32_screen_buffer_info", None)
    if info is not None:
        y -= info().dwCursorPosition.Y - renderer._cursor_pos.y
    modifiers = (
        frozenset({MouseModifier.CONTROL}) if state & CTRL_PRESSED else frozenset()
    )
    handler = renderer.mouse_handlers.mouse_handlers[y][x]
    return handler(MouseEvent(Point(x=x, y=y), event_type, button, modifiers))
```

Give `CtrlEnterReader` the modifier flags of the console's mouse events:
```python
def _handle_mouse(self, ev):
            """The console's mouse events, with the modifier flags it reports."""
            return [
                KeyPress(
                    press.key,
                    mouse_data_with_state(press.data, ev.ControlKeyState),
                )
                if press.key == Keys.WindowsMouseEvent
                else press
                for press in super()._handle_mouse(ev)
            ]
```

In `soqlrunner/tui.py`, import the names, make the app's output mouse-aware and bind the Windows mouse key:
```python
from prompt_toolkit.keys import Keys

from .console_input import (
    console_mouse_input,
    create_key_input,
    mouse_aware,
    windows_mouse,
)

        # after the Application is built
        # Clicks only reach the record reader this tool uses on Windows when
        # the console hands mouse events over, which prompt_toolkit's Windows
        # Terminal output never asks for.
        mouse_input = console_mouse_input()
        if mouse_input is not None:
            mouse_aware(self.app.output, mouse_input)

        # at the end of _build_key_bindings
        # The Windows console reports its own mouse events, with the modifier
        # flags prompt_toolkit's own binding drops.
        @bindings.add(Keys.WindowsMouseEvent)
        def _windows_mouse(event):
            return windows_mouse(event.app, event.data)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_console_input tests.test_tui.MarkedColumnsTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/console_input.py soqlrunner/tui.py tests/test_console_input.py tests/test_tui.py docs/superpowers/plans/2026-12-28-soql-runner-marked-columns.md docs/superpowers/specs/2026-12-28-soql-runner-marked-columns-design.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: carry mouse clicks and Ctrl through the Windows console'
```

---

### Task 6: the README, the whole suite, the push

**Files:**
- Modify: `README.md` — the output table's key table and prose, the objects picker's key table and prose

**Interfaces:**
- Consumes: the feature as Tasks 1 to 5 left it.
- Produces: nothing other code reads.

- [ ] **Step 1: Describe the output table**

In `README.md`, in the output view's key table, after this row:

```
| Left / Right | moves the bar between columns while the table is on |
```

add:

```
| Shift+Left / Shift+Right | marks the columns from where the selection started to the bar, so the search matches them all |
```

Then, in the same section, after the paragraph that starts `A selection bar sits on one cell.`, add:

```
Shift with the left and right arrows marks the columns from where the
selection started to the bar, so the search matches every one of them; a plain
arrow clears the marks again. Click a cell to put the bar on it, click a column
name to put the bar on that column and keep the row, and Ctrl+click a column
to add it to the marked ones or take it out. The mouse only reaches the tool
while a table is on screen, so dragging over the text to select it in the
terminal still works everywhere else.
```

- [ ] **Step 2: Describe the objects picker**

In `README.md`, in the objects picker's key table, after this row:

```
| Left / Right | moves the bar one column; the table scrolls sideways when the bar leaves the pane |
```

add:

```
| Shift+Left / Shift+Right | marks the columns from where the selection started to the bar, so the filter matches them all |
```

Then, in the same section, after the sentence `The picker always opens with the filter on the column the bar is on.` and before the line that starts `When the request failed,`, add:

```
Shift with the left and right arrows marks the columns from where the
selection started to the bar, so the filter matches every one of them; a plain
arrow clears the marks again. Click a row to put the bar on it, and Ctrl+click
a column to add it to the marked ones or take it out.
```

- [ ] **Step 3: Run the whole suite**

Run in the background: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips, no failures and no errors.

- [ ] **Step 4: Check the line endings**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py soqlrunner/console_input.py tests/test_tablegrid.py tests/test_tui.py tests/test_console_input.py README.md docs/superpowers/plans/2026-12-28-soql-runner-marked-columns.md docs/superpowers/specs/2026-12-28-soql-runner-marked-columns-design.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe marked columns and the mouse in the tables'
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

- **Spec coverage.** The marked set, the anchor, Shift+arrows growing and shrinking the run, plain moves and clicks clearing it, Ctrl+click toggling, F7 untouched, landing on a match leaving the marks alone, marks carried over a rebuild by name, the header class, the two prompts, mouse support only while a table is on screen, the three kinds of click, and clicks outside the columns doing nothing each have a test in Tasks 1 to 5. The fields picker is left alone, as the spec says.
- **Placeholders.** None: every step carries the test code, the implementation code or the command to run.
- **Type consistency.** `TableGrid.scope()`, `extend_column`, `toggle_column`, `select_cell`, `column_at`, `row_at`, `set_marks` and `copy_marks` are what Tasks 2, 3 and 4 call. `_scope_prompt` is defined in Task 2 and used by Task 3. `_toggle_object_column` is defined in Task 3 and called by Task 4's `_objects_click`. `SlicedLines(rows, on_click=None)` keeps its one-argument form working for every other pane.