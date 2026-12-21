# True/false filter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F10 cycles a true/false filter on the column under the bar while the table is on, filters on several columns stack, and F12 clears them all.

**Architecture:** The rules that can be wrong live in a new `soqlrunner/truefalse.py`. `TableGrid` holds the filters by column name and applies them in `shown_rows()`, after the search. `OutputView` owns the mapping and hands the very same one to every grid it builds, so a filter survives a rebuild. `tui.py` only binds the two keys and puts the summary on the search line.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Do not push until the last task.
- The messages are exactly `not a true/false column`, `<Name> = true`, `<Name> = false`, `<Name> = both`, `filters cleared` and `no filters to clear`.
- A cell reads as true or false whatever its case and whatever spaces surround it; an empty cell reads as neither.
- `prompt_toolkit` has to be reinstalled after every sandbox reset: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: the true/false rules

**Files:**
- Create: `soqlrunner/truefalse.py`
- Test: `tests/test_truefalse.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `TRUE = "true"`, `FALSE = "false"`, `cell_value(cell: str) -> str | None`, `column_is_boolean(cells: Iterable[str]) -> bool`, `next_filter(current: str | None) -> str | None`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_truefalse.py`:

```python
"""Tests for the true/false rules: what a cell reads as, and the filter cycle."""

import unittest

from soqlrunner.truefalse import (
    FALSE,
    TRUE,
    cell_value,
    column_is_boolean,
    next_filter,
)


class CellValueTest(unittest.TestCase):
    def test_a_true_cell_reads_as_true(self):
        self.assertEqual(cell_value("true"), TRUE)

    def test_a_false_cell_reads_as_false(self):
        self.assertEqual(cell_value("false"), FALSE)

    def test_the_case_does_not_matter(self):
        self.assertEqual(cell_value("True"), TRUE)
        self.assertEqual(cell_value("FALSE"), FALSE)

    def test_spaces_around_the_value_do_not_matter(self):
        self.assertEqual(cell_value("  true "), TRUE)

    def test_an_empty_cell_reads_as_nothing(self):
        self.assertIsNone(cell_value(""))
        self.assertIsNone(cell_value("   "))

    def test_anything_else_reads_as_nothing(self):
        self.assertIsNone(cell_value("yes"))
        self.assertIsNone(cell_value("1"))


class ColumnIsBooleanTest(unittest.TestCase):
    def test_a_column_of_true_and_false_is_one(self):
        self.assertTrue(column_is_boolean(["true", "false", "True"]))

    def test_a_blank_among_them_is_allowed(self):
        self.assertTrue(column_is_boolean(["true", "", "false"]))

    def test_one_other_value_makes_it_not_one(self):
        self.assertFalse(column_is_boolean(["true", "maybe"]))

    def test_nothing_but_blanks_is_not_one(self):
        self.assertFalse(column_is_boolean(["", "  "]))

    def test_a_column_with_no_cells_is_not_one(self):
        self.assertFalse(column_is_boolean([]))


class NextFilterTest(unittest.TestCase):
    def test_the_cycle_is_both_true_false_both(self):
        self.assertEqual(next_filter(None), TRUE)
        self.assertEqual(next_filter(TRUE), FALSE)
        self.assertIsNone(next_filter(FALSE))
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_truefalse -v`

Expected: the module cannot be imported (`ModuleNotFoundError: No module named 'soqlrunner.truefalse'`).

- [ ] **Step 3: Write the module**

Create `soqlrunner/truefalse.py`:

```python
"""The rules for a true/false column: what a cell reads as, and the cycle.

Nothing here knows about a terminal or about keys. A cell is text, because
jsontable turns every value into text with str(), so a JSON boolean reaches
the table as True or False.
"""

from __future__ import annotations

from collections.abc import Iterable

# The two values a filter can ask for. A column with no filter asks for both.
TRUE = "true"
FALSE = "false"


def cell_value(cell: str) -> str | None:
    """'true' or 'false' for a cell that reads as one, None for anything else.

    The case and the spaces around the value do not matter. An empty cell,
    and a cell holding anything else, read as None.
    """
    text = cell.strip().casefold()
    if text == TRUE:
        return TRUE
    if text == FALSE:
        return FALSE
    return None


def column_is_boolean(cells: Iterable[str]) -> bool:
    """Whether a column of these cells is a true/false column.

    Every cell that is not empty has to read true or false. Empty cells are
    allowed, and a column of nothing but empty cells is not one.
    """
    seen = False
    for cell in cells:
        if not cell.strip():
            continue
        if cell_value(cell) is None:
            return False
        seen = True
    return seen


def next_filter(current: str | None) -> str | None:
    """The next state of a column's filter: both, true, false, then both."""
    if current is None:
        return TRUE
    if current == TRUE:
        return FALSE
    return None
```

- [ ] **Step 4: Run the test to see it pass**

Run: `python -m unittest tests.test_truefalse -v`

Expected: 12 tests, OK.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/truefalse.py tests/test_truefalse.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: add the true/false rules for a table column'
```

---

### Task 2: the filters in the grid

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `cell_value`, `column_is_boolean`, `next_filter` from `soqlrunner/truefalse.py` (Task 1).
- Produces, on `TableGrid`: the attribute `filters: dict[str, str]`; `set_filters(filters: dict[str, str]) -> None`; `boolean_columns() -> list[bool]`; `column_is_boolean(column: int) -> bool`; `cycle_filter() -> tuple[bool, str | None]` returning (whether the column is a true/false one, the state it is on now); `clear_filters() -> bool` returning whether anything was cleared; `prune_filters() -> bool` returning whether anything was dropped. `shown_rows()` and `csv_rows()` apply the filters.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tablegrid.py`:

```python
class BooleanFilterTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Name", "Active"],
            [["a", "true"], ["b", "false"], ["c", ""], ["d", "True"]],
        )

    def test_a_column_of_true_and_false_is_a_boolean_one(self):
        grid = self.grid()

        self.assertTrue(grid.column_is_boolean(1))
        self.assertFalse(grid.column_is_boolean(0))

    def test_the_cycle_is_both_true_false_both(self):
        grid = self.grid()
        grid.move_column(1)

        self.assertEqual(grid.cycle_filter(), (True, "true"))
        self.assertEqual(grid.cycle_filter(), (True, "false"))
        self.assertEqual(grid.cycle_filter(), (True, None))
        self.assertEqual(grid.filters, {})

    def test_a_filter_shows_only_the_rows_that_pass(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [0, 3])

    def test_false_shows_the_false_rows(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [1])

    def test_a_blank_passes_neither(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_filter()
        self.assertNotIn(2, grid.shown_rows())

        grid.cycle_filter()
        self.assertNotIn(2, grid.shown_rows())

    def test_two_columns_stack(self):
        grid = TableGrid(
            ["Active", "Deleted"],
            [["true", "false"], ["true", "true"], ["false", "false"]],
        )
        grid.cycle_filter()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [1])

    def test_a_column_that_is_not_boolean_is_left_alone(self):
        grid = self.grid()

        self.assertEqual(grid.cycle_filter(), (False, None))
        self.assertEqual(grid.filters, {})

    def test_the_bar_is_kept_inside_the_rows_left(self):
        grid = self.grid()
        grid.move_column(1)
        grid.move_row(3)

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [0, 3])
        self.assertEqual(grid.row_index, 1)

    def test_a_filter_that_leaves_no_rows_shows_none(self):
        grid = TableGrid(["Active"], [["true"]])
        grid.cycle_filter()

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [])
        self.assertFalse(grid.has_selection())

    def test_a_filter_still_works_when_no_row_is_shown(self):
        grid = TableGrid(["Active"], [["true"]])
        grid.cycle_filter()
        grid.cycle_filter()

        self.assertEqual(grid.cycle_filter(), (True, None))
        self.assertEqual(grid.shown_rows(), [0])

    def test_clearing_takes_every_filter_off(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertTrue(grid.clear_filters())
        self.assertEqual(grid.filters, {})
        self.assertEqual(len(grid.shown_rows()), 4)
        self.assertFalse(grid.clear_filters())

    def test_pruning_drops_a_filter_whose_column_has_gone(self):
        filters = {"Active": "true"}
        grid = TableGrid(["Name"], [["a"], ["b"]])
        grid.set_filters(filters)

        self.assertTrue(grid.prune_filters())
        self.assertEqual(filters, {})

    def test_pruning_keeps_a_filter_whose_column_is_still_boolean(self):
        filters = {"Active": "true"}
        grid = TableGrid(["Active"], [["true"], ["false"]])
        grid.set_filters(filters)

        self.assertFalse(grid.prune_filters())
        self.assertEqual(filters, {"Active": "true"})

    def test_the_csv_rows_follow_the_filters(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertEqual(grid.csv_rows(), [["a", "true"], ["d", "True"]])

    def test_a_filter_and_a_hiding_search_stack(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        grid.set_search("d", False, False, True)

        self.assertEqual(grid.shown_rows(), [3])
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_tablegrid.BooleanFilterTest -v`

Expected: the import of `soqlrunner.truefalse` fails, so the module does not load at all.

- [ ] **Step 3: Add the filters to the grid**

In `soqlrunner/tablegrid.py`, add the import after `from .output import compile_needle`:

```python
from .truefalse import cell_value, column_is_boolean, next_filter
```

In `TableGrid.__init__`, after `self.error = ""` add:

```python
        # The true/false filters, by column name. The mapping is the one the
        # owner handed in, so every change made here is seen by the owner too.
        self.filters: dict[str, str] = {}
        # Which columns are true/false ones, worked out once.
        self._boolean: list[bool] | None = None
```

Replace the whole body of `shown_rows()` — everything from `    def shown_rows(self) -> list[int]:` up to, and not including, `    def has_selection(self) -> bool:` — with:

```python
    def shown_rows(self) -> list[int]:
        """The data rows the pane shows: all of them, or the ones that match.

        A row has to pass the search when the search hides the rest, and then
        every true/false filter. The list is built once per change and handed
        out again, so treat it as read-only.
        """
        if self._shown is None:
            rows = list(range(self.row_count))
            if self.needle and self.hide_non_matching:
                matched = {match.row for match in self._matches}
                rows = [index for index in rows if index in matched]
            for name, state in self.filters.items():
                if name not in self.columns:
                    continue
                column = self.columns.index(name)
                rows = [
                    index
                    for index in rows
                    if cell_value(self._rows[index][column]) == state
                ]
            self._shown = rows
        return self._shown
```

Insert these methods immediately before `    def has_selection(self) -> bool:`:

```python
    def set_filters(self, filters: dict[str, str]) -> None:
        """Take the true/false filters, by column name.

        The mapping itself is kept rather than copied, so whoever owns it sees
        every change made here.
        """
        self.filters = filters
        self._shown = None

    def boolean_columns(self) -> list[bool]:
        """For every column, whether it is a true/false column."""
        if self._boolean is None:
            self._boolean = [
                column_is_boolean(
                    self._rows[row][column] for row in range(self.row_count)
                )
                for column in range(self.column_count)
            ]
        return self._boolean

    def column_is_boolean(self, column: int) -> bool:
        """Whether a column holds nothing but true, false and empty cells."""
        if not self.columns:
            return False
        return self.boolean_columns()[column]

    def cycle_filter(self) -> tuple[bool, str | None]:
        """Put the column under the bar on its next filter: both, true, false.

        Returns whether the column is a true/false one, and the state it is on
        now: 'true', 'false', or None when the filter is off.
        """
        if not self.columns or not self.column_is_boolean(self.column_index):
            return (False, None)
        name = self.columns[self.column_index]
        state = next_filter(self.filters.get(name))
        if state is None:
            self.filters.pop(name, None)
        else:
            self.filters[name] = state
        self._after_filter_change()
        return (True, state)

    def clear_filters(self) -> bool:
        """Take every filter off; False when there was none to take off."""
        if not self.filters:
            return False
        self.filters.clear()
        self._after_filter_change()
        return True

    def prune_filters(self) -> bool:
        """Drop the filters whose column has gone or is no longer true/false."""
        keep = {
            name: state
            for name, state in self.filters.items()
            if name in self.columns
            and self.column_is_boolean(self.columns.index(name))
        }
        if len(keep) == len(self.filters):
            return False
        self.filters.clear()
        self.filters.update(keep)
        self._after_filter_change()
        return True

    def _after_filter_change(self) -> None:
        """Show the rows the filters leave, with the bar inside them."""
        self._shown = None
        self._clamp()
        self.reveal()

```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: the 15 new tests pass and the tests that were there still pass.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: filter the table by true and false columns'
```

---

### Task 3: the filters in the output view

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid.set_filters`, `cycle_filter`, `clear_filters` and `prune_filters` (Task 2).
- Produces, on `OutputView`: the attribute `filters: dict[str, str]`; `cycle_filter() -> None`; `clear_filters() -> None`; `filter_summary() -> str`. Both key methods write `self.message`.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_outputview.py`:

```python
class BooleanFilterTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "a", "Active": true},',
        ' {"Id": "2", "Name": "b", "Active": false},',
        ' {"Id": "3", "Name": "c", "Active": true}]',
    ]

    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_a_filter_shows_only_the_rows_that_pass(self):
        view = self.view()
        view.select_column(2)

        view.cycle_filter()

        self.assertEqual(view.grid.shown_rows(), [0, 2])
        self.assertEqual(view.message, "Active = true")

    def test_the_message_says_when_the_column_is_not_true_false(self):
        view = self.view()

        view.cycle_filter()

        self.assertEqual(view.message, "not a true/false column")
        self.assertEqual(view.filters, {})

    def test_a_filter_survives_more_output(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.append_lines(["done"])

        self.assertEqual(view.filters, {"Active": "true"})
        self.assertEqual(view.grid.shown_rows(), [0, 2])

    def test_a_filter_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.toggle_table()
        view.toggle_table()

        self.assertEqual(view.filters, {"Active": "true"})
        self.assertEqual(view.grid.shown_rows(), [0, 2])

    def test_a_filter_whose_column_has_gone_is_dropped_on_a_rebuild(self):
        view = self.view()
        view.filters["Gone"] = "true"

        view.append_lines(["done"])

        self.assertEqual(view.filters, {})

    def test_clearing_the_filters_says_what_happened(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.clear_filters()

        self.assertEqual(view.filters, {})
        self.assertEqual(view.message, "filters cleared")

        view.clear_filters()

        self.assertEqual(view.message, "no filters to clear")

    def test_the_summary_names_every_filter(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        self.assertEqual(view.filter_summary(), "Active=true")

    def test_the_csv_holds_the_rows_the_pane_shows(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.save_table_csv(self.tmp)

        path = next(self.tmp.glob("soql-output-*.csv"))
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(
            rows,
            [
                ["Id", "Name", "Active"],
                ["1", "a", "True"],
                ["3", "c", "True"],
            ],
        )
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_outputview.BooleanFilterTest -v`

Expected: every test fails with `AttributeError: 'OutputView' object has no attribute 'cycle_filter'`.

- [ ] **Step 3: Wire the filters into the view**

In `soqlrunner/outputview.py`, in `OutputView.__init__`, after `self.widths: dict[str, int] = {}` add:

```python
        # The true/false filters, by column name. Every grid built here is
        # handed this mapping, so a rebuild keeps them.
        self.filters: dict[str, str] = {}
```

In `_rebuild_table()`, change the block that builds the grid so it reads:

```python
        grid = TableGrid(*data)
        grid.set_widths(self.widths)
        grid.set_filters(self.filters)
        if self.grid is not None:
            # More output arrived while the table was on, so the bar and the
            # search carry over to the new grid.
            grid.inherit(self.grid)
        else:
            grid.set_search(
                self.needle, self.match_case, self.use_regex, self.hide_non_matching
            )
        # A filter whose column has gone, or is no longer a true/false one,
        # cannot be kept.
        grid.prune_filters()
        self.grid = grid
        self.table = True
        return True
```

Add these methods after `reset_column()`:

```python
    def cycle_filter(self) -> None:
        """Put the column under the bar on its next true/false filter."""
        if self.grid is None or not self.grid.columns:
            return
        name = self.grid.columns[self.grid.column_index]
        applied, state = self.grid.cycle_filter()
        if not applied:
            self.message = "not a true/false column"
            return
        self.message = f"{name} = {state or 'both'}"

    def clear_filters(self) -> None:
        """Take every true/false filter off."""
        if self.grid is None:
            return
        self.message = (
            "filters cleared" if self.grid.clear_filters() else "no filters to clear"
        )

    def filter_summary(self) -> str:
        """'Active=true, Deleted=false' for the filters on, or ''."""
        return ", ".join(f"{name}={state}" for name, state in self.filters.items())
```

In `save_table_csv()`, after the `grid.set_search(...)` call add:

```python
        grid.set_filters(self.filters)
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_outputview -v`

Expected: the 8 new tests pass and the tests that were there still pass.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: keep the true/false filters in the output view'
```

---

### Task 4: the keys and the lines

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.cycle_filter`, `clear_filters` and `filter_summary` (Task 3).
- Produces: the bindings `f10` and `f12` under `output & table`, the filter summary on the search line, and the two keys on the table's hint line. No other task depends on these.

- [ ] **Step 1: Write the failing test**

In `tests/test_tui.py`, add the two key constants after `F9 = "\x1b[20~"`:

```python
F10 = "\x1b[21~"
F12 = "\x1b[24~"
```

Append the test class at the end of the file:

```python
class BooleanFilterKeysTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "a", "Active": true, "Deleted": false},'
        ' {"Id": "2", "Name": "b", "Active": false, "Deleted": false},'
        ' {"Id": "3", "Name": "c", "Active": true, "Deleted": true}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_f10_filters_the_column_under_the_bar(self):
        tui = await self.table([RIGHT, RIGHT, F10])

        self.assertEqual(tui.output_view.filters, {"Active": "true"})
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 2])

    async def test_f10_cycles_through_false_and_back_to_both(self):
        tui = await self.table([RIGHT, RIGHT, F10, F10])

        self.assertEqual(tui.output_view.filters, {"Active": "false"})
        self.assertEqual(tui.output_view.grid.shown_rows(), [1])

    async def test_f10_on_a_column_that_is_not_true_false_says_so(self):
        tui = await self.table([F10])

        self.assertEqual(tui.output_view.filters, {})
        self.assertIn(
            "not a true/false column", row_text(tui._search_line_text())
        )

    async def test_two_columns_can_be_filtered_together(self):
        tui = await self.table([RIGHT, RIGHT, F10, RIGHT, F10])

        self.assertEqual(
            tui.output_view.filters, {"Active": "true", "Deleted": "true"}
        )
        self.assertEqual(tui.output_view.grid.shown_rows(), [2])

    async def test_f12_clears_every_filter(self):
        tui = await self.table([RIGHT, RIGHT, F10, F12])

        self.assertEqual(tui.output_view.filters, {})
        self.assertEqual(len(tui.output_view.grid.shown_rows()), 3)
        self.assertIn("filters cleared", row_text(tui._search_line_text()))

    async def test_the_search_line_names_the_filters(self):
        tui = await self.table([RIGHT, RIGHT, F10])

        self.assertIn("filter Active=true", row_text(tui._search_line_text()))

    async def test_the_hint_line_names_the_filter_keys(self):
        tui = await self.table([])

        self.assertIn("F10", row_text(tui._output_hint_text()))
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_tui.BooleanFilterKeysTest -v`

Expected: the tests that press F10 or F12 fail, because nothing is bound to those keys.

- [ ] **Step 3: Bind the keys and put the filters on the lines**

In `soqlrunner/tui.py`, in `_build_key_bindings`, add these two bindings right after the `c-0` / `f9` binding that resets a column:

```python
        @bindings.add("f10", filter=output & table)
        def _cycle_filter(event):
            self._output_view.cycle_filter()

        @bindings.add("f12", filter=output & table)
        def _clear_filters(event):
            self._output_view.clear_filters()
```

In `_search_line_text()`, replace:

```python
        if view.table:
            parts += "   arrows move the bar"
```

with:

```python
        if view.table:
            parts += "   arrows move the bar"
            summary = view.filter_summary()
            if summary:
                parts += f"   filter {summary}"
```

In `_output_hint_text()`, add the two keys to the table hint, so its last two lines read:

```python
                    "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
                    "F10 true/false   F12 clear filters   Esc back",
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_tui.BooleanFilterKeysTest -v`

Expected: 7 tests, OK. This run takes about a minute; run it in the background and wait for it if the shell is slow to return.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: filter true/false columns with F10 and F12'
```

---

### Task 5: the README and the whole suite

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing from the code.
- Produces: the documentation of the two keys. No other task depends on it.

- [ ] **Step 1: Add the keys to the output view's key table**

In `README.md`, after the row `| Ctrl+0 or F9 | puts the column under the bar back to its automatic width |` add:

```markdown
| F10 | cycles a true/false filter on the column under the bar: both, true, false |
| F12 | clears every true/false filter |
```

- [ ] **Step 2: Add the paragraph that explains the filter**

After the paragraph that ends `and it is saved in the history file when the tool exits.` add:

```markdown
F10 filters a true/false column. Press it on a column whose cells all read
`true` or `false`, in any case, and the pane shows the true rows; press it
again for the false rows, and again to show both. An empty cell does not stop
a column being a true/false one, and it passes neither filter. Filters on
several columns stack, so a row is shown only when it passes every one of
them, and F12 clears them all. The search line names the filters that are on,
as `filter Active=true, Deleted=false`. A filter belongs to the column name,
so it stays while more output arrives and while the table is turned off and on
with F6; a filter whose column is no longer a true/false one is dropped. A new
run starts with no filters.
```

- [ ] **Step 3: Say that the CSV honours the filters**

In the paragraph that starts `Ctrl+S saves into the output folder`, replace:

```markdown
header row of column names, then the rows the pane is showing, so with F4 hide
on and a search only the matching records are written.
```

with:

```markdown
header row of column names, then the rows the pane is showing, so with F4 hide
on, a search or a true/false filter only the records on screen are written.
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: every test passes, with the 8 skips the suite already has.

- [ ] **Step 5: Check the line endings and commit**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" README.md soqlrunner/truefalse.py soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_truefalse.py tests/test_tablegrid.py tests/test_outputview.py tests/test_tui.py`

Expected: `CR byte in: []`.

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the true/false filter in the table'
```

- [ ] **Step 6: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0 0`, which means nothing is left unpushed.
