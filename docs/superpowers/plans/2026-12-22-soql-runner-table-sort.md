# Table sort Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F1 in the table view cycles the column under the bar through ascending, descending and unsorted.

**Architecture:** `soqlrunner/tablegrid.py` orders the list of rows it shows, keeping its data rows in printed order, and gains `set_sort`, `sort_state` and `cycle_sort`. `soqlrunner/outputview.py` owns the sort by column name and hands it to every grid it builds, the way widths and filters are handed over, so a rebuild and an export both follow it. `soqlrunner/tui.py` binds F1, adds the status-line marker and names the key on the hint line.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-table-sort-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The search and its flags, F4 hide, the true/false filters, F12, the widths and every other key of the table do not change.
- The data rows keep the order the tool printed; only the list of rows shown is ordered.
- F11 is not used: Windows Terminal binds it to fullscreen by default, so the key never reaches the tool.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: the sort in the grid

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `TableGrid.shown_rows()`, `TableGrid.columns`, `TableGrid.column_index`, `TableGrid.row_index`, `TableGrid._clamp()`, `TableGrid.reveal()`.
- Produces: `set_sort(name: str | None, descending: bool = False) -> None`, `sort_state() -> tuple[str | None, bool]`, `cycle_sort() -> tuple[str | None, bool]` on `TableGrid`. Task 2 calls `set_sort`, `sort_state` and `cycle_sort`.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tablegrid.py`:

```python
class SortTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Name", "Amount"],
            [["b", "10"], ["a", "9"], ["B", "9"], ["c", ""]],
        )

    def test_the_cycle_is_ascending_descending_unsorted(self):
        grid = self.grid()

        self.assertEqual(grid.cycle_sort(), ("Name", False))
        self.assertEqual(grid.cycle_sort(), ("Name", True))
        self.assertEqual(grid.cycle_sort(), (None, False))

    def test_ascending_puts_text_in_order_ignoring_case(self):
        grid = self.grid()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 0, 2, 3])

    def test_descending_keeps_equal_values_in_the_printed_order(self):
        grid = self.grid()
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 2, 1])

    def test_numbers_sort_as_numbers_and_before_text(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 0, 3])

    def test_descending_numbers_keep_equal_values_in_the_printed_order(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

    def test_a_second_column_starts_at_ascending_and_replaces_the_first(self):
        grid = self.grid()
        grid.cycle_sort()
        grid.move_column(1)

        self.assertEqual(grid.cycle_sort(), ("Amount", False))
        self.assertEqual(grid.sort_state(), ("Amount", False))

    def test_the_bar_stays_on_the_record_it_was_on(self):
        grid = self.grid()

        grid.cycle_sort()

        # The bar was on the row "b", which is now the second row shown.
        self.assertEqual(grid.shown_rows()[grid.row_index], 0)

    def test_the_sort_orders_the_rows_the_filters_leave(self):
        grid = TableGrid(
            ["Name", "Active"],
            [["c", "true"], ["a", "false"], ["b", "true"]],
        )
        grid.move_column(1)
        grid.cycle_filter()
        grid.move_column(-1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [2, 0])

    def test_the_csv_rows_follow_the_sort(self):
        grid = self.grid()

        grid.cycle_sort()

        self.assertEqual([row[0] for row in grid.csv_rows()], ["a", "b", "B", "c"])

    def test_a_sort_can_be_set_by_name_and_taken_off(self):
        grid = self.grid()

        grid.set_sort("Amount", True)

        self.assertEqual(grid.sort_state(), ("Amount", True))
        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

        grid.set_sort(None)

        self.assertEqual(grid.sort_state(), (None, False))
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_a_sort_on_a_column_that_is_not_there_is_off(self):
        grid = self.grid()

        grid.set_sort("Gone")

        self.assertEqual(grid.sort_state(), (None, False))
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])
```

The rows of `grid()` are `["b", "10"]`, `["a", "9"]`, `["B", "9"]`, `["c", ""]`, so row 0 is the one the bar starts on.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid.SortTest -v`

Expected: FAIL with `AttributeError: 'TableGrid' object has no attribute 'cycle_sort'`.

- [ ] **Step 3: Write the sort**

In `soqlrunner/tablegrid.py`, add this after the line `RULE = "-+-"`:

```python
# A cell that reads as a plain number: an optional sign, digits, and an
# optional decimal part. Nothing else counts, so "1,234" and "$5" are text.
_NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?\Z")
```

Add this function immediately before `def _cell_fragments(`:

```python
def _sort_key(value: str) -> tuple[int, float | str]:
    """How a cell compares: a plain number as a number, anything else as text."""
    text = value.strip()
    if _NUMBER.match(text):
        return (0, float(text))
    return (1, text.casefold())
```

In `TableGrid.__init__`, add these two lines immediately after `self._shown: list[int] | None = None`:

```python
        # The sort: the column sorted by, or None, and whether it is descending.
        self._sort_column: int | None = None
        self._sort_descending = False
```

Replace the whole `shown_rows` method with:

```python
    def shown_rows(self) -> list[int]:
        """The data rows the pane shows: all of them, or the ones that match.

        A row has to pass the search when the search hides the rest, and then
        every true/false filter. What is left is ordered by the sort when one
        is on. The list is built once per change and handed out again, so
        treat it as read-only.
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
            self._shown = self._ordered(rows)
        return self._shown

    def _ordered(self, rows: list[int]) -> list[int]:
        """The rows in the order they are shown: sorted, or as they came.

        Rows whose values compare equal keep the order they came in, in both
        directions.
        """
        if self._sort_column is None:
            return rows
        column = self._sort_column
        return sorted(
            rows,
            key=lambda row: _sort_key(self._rows[row][column]),
            reverse=self._sort_descending,
        )
```

Add these four methods immediately after `prune_filters` and before `_after_filter_change`:

```python
    def set_sort(self, name: str | None, descending: bool = False) -> None:
        """Sort by a column, by name; None takes the sort off.

        A name this grid does not hold takes the sort off as well.
        """
        if name is None or name not in self.columns:
            self._sort_column = None
            self._sort_descending = False
        else:
            self._sort_column = self.columns.index(name)
            self._sort_descending = bool(descending)
        self._after_sort_change()

    def sort_state(self) -> tuple[str | None, bool]:
        """The column sorted by and whether it is descending."""
        if self._sort_column is None:
            return (None, False)
        return (self.columns[self._sort_column], self._sort_descending)

    def cycle_sort(self) -> tuple[str | None, bool]:
        """Put the column under the bar on its next sort.

        The cycle is ascending, descending, unsorted; a column that is not
        the one sorted by starts at ascending. Returns the column sorted by
        and whether it is descending, with None when the sort is off.
        """
        if not self.columns:
            return self.sort_state()
        column = self.column_index
        if self._sort_column != column:
            self._sort_column = column
            self._sort_descending = False
        elif not self._sort_descending:
            self._sort_descending = True
        else:
            self._sort_column = None
            self._sort_descending = False
        self._after_sort_change()
        return self.sort_state()

    def _after_sort_change(self) -> None:
        """Reorder the rows shown, with the bar on the record it was on."""
        shown = self.shown_rows()
        row = shown[self.row_index] if shown else None
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self.reveal()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: `OK`, the new `SortTest` with 11 tests and every test that was there before it.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: order the rows a table shows by one column'
```

---

### Task 2: the sort in the output view

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid.set_sort`, `TableGrid.sort_state`, `TableGrid.cycle_sort` from Task 1.
- Produces: `OutputView.sort_column: str | None`, `OutputView.sort_descending: bool`, `OutputView.cycle_sort() -> None`, `OutputView.sort_summary() -> str`. Task 3 calls `cycle_sort` and `sort_summary`.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_outputview.py`:

```python
class SortTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "b"},',
        ' {"Id": "2", "Name": "a"},',
        ' {"Id": "3", "Name": "c"}]',
    ]

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_the_message_names_the_column_and_the_state(self):
        view = self.view()

        view.cycle_sort()

        self.assertEqual(view.message, "Name sorted ascending")
        self.assertEqual((view.sort_column, view.sort_descending), ("Name", False))

        view.cycle_sort()

        self.assertEqual(view.message, "Name sorted descending")

        view.cycle_sort()

        self.assertEqual(view.message, "Name unsorted")
        self.assertIsNone(view.sort_column)

    def test_the_rows_come_out_in_the_sorted_order(self):
        view = self.view()

        view.cycle_sort()

        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_the_summary_names_the_sort(self):
        view = self.view()

        self.assertEqual(view.sort_summary(), "")

        view.cycle_sort()

        self.assertEqual(view.sort_summary(), "sorted Name asc")

        view.cycle_sort()

        self.assertEqual(view.sort_summary(), "sorted Name desc")

    def test_the_sort_survives_more_output(self):
        view = self.view()
        view.cycle_sort()

        view.append_lines(["done"])

        self.assertEqual(view.sort_column, "Name")
        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_the_sort_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.cycle_sort()

        view.toggle_table()
        view.toggle_table()

        self.assertEqual(view.sort_column, "Name")
        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_a_sort_whose_column_has_gone_is_dropped_on_a_rebuild(self):
        view = self.view()
        view.sort_column = "Gone"

        view.append_lines(["done"])

        self.assertIsNone(view.sort_column)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])

    def test_the_export_follows_the_sort(self):
        view = self.view()
        view.cycle_sort()

        _columns, rows = view.export_table()

        self.assertEqual([row[1] for row in rows], ["a", "b", "c"])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview.SortTest -v`

Expected: FAIL with `AttributeError: 'OutputView' object has no attribute 'cycle_sort'`.

- [ ] **Step 3: Write the sort into the view**

In `soqlrunner/outputview.py`, in `OutputView.__init__`, add these three lines immediately after `self.filters: dict[str, str] = {}`:

```python
        # The sort, by column name. Every grid built here is handed it, so a
        # rebuild keeps it.
        self.sort_column: str | None = None
        self.sort_descending = False
```

In `_rebuild_table`, add these five lines immediately after `grid.set_filters(self.filters)`:

```python
        if self.sort_column is not None and self.sort_column not in grid.columns:
            # A sort whose column has gone cannot be kept.
            self.sort_column = None
            self.sort_descending = False
        grid.set_sort(self.sort_column, self.sort_descending)
```

In `export_table`, add this line immediately after `grid.set_filters(self.filters)`:

```python
        grid.set_sort(self.sort_column, self.sort_descending)
```

Add these two methods immediately after `filter_summary`:

```python
    def cycle_sort(self) -> None:
        """Put the column under the bar on its next sort and say what happened."""
        if self.grid is None or not self.grid.columns:
            return
        name = self.grid.columns[self.grid.column_index]
        self.sort_column, self.sort_descending = self.grid.cycle_sort()
        if self.sort_column is None:
            self.message = f"{name} unsorted"
        elif self.sort_descending:
            self.message = f"{name} sorted descending"
        else:
            self.message = f"{name} sorted ascending"

    def sort_summary(self) -> str:
        """'sorted Name asc' while a sort is on, or ''."""
        if self.sort_column is None:
            return ""
        return f"sorted {self.sort_column} {'desc' if self.sort_descending else 'asc'}"
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_outputview -v`

Expected: `OK`, the new `SortTest` with 7 tests and every test that was there before it.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: keep the table sort across rebuilds and saves'
```

---

### Task 3: the key and the screen

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.cycle_sort` and `OutputView.sort_summary` from Task 2.
- Produces: nothing other modules use. The binding lives in `Tui._build_key_bindings`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add this line immediately before `F2 = "\x1bOQ"`:

```python
F1 = "\x1bOP"
```

Append this class to the end of `tests/test_tui.py`:

```python
class SortKeysTest(TuiTestCase):
    """F1 sorts the column under the bar in the table view."""

    RECORDS = (
        '[{"Id": "1", "Name": "b"},'
        ' {"Id": "2", "Name": "a"},'
        ' {"Id": "3", "Name": "c"}]'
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

    async def test_f1_sorts_the_column_under_the_bar(self):
        tui = await self.table([F1])

        self.assertEqual(tui.output_view.sort_column, "Id")
        self.assertFalse(tui.output_view.sort_descending)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])

    async def test_f1_cycles_through_descending_and_back_to_unsorted(self):
        tui = await self.table([RIGHT, F1, F1])

        self.assertEqual(tui.output_view.sort_column, "Name")
        self.assertTrue(tui.output_view.sort_descending)
        self.assertEqual(tui.output_view.grid.shown_rows(), [2, 0, 1])

        tui = await self.table([RIGHT, F1, F1, F1])

        self.assertIsNone(tui.output_view.sort_column)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])

    async def test_f1_does_nothing_in_the_text_view(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F1],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertFalse(tui.output_view.table)
        self.assertIsNone(tui.output_view.sort_column)

    async def test_the_search_line_names_the_sort(self):
        tui = await self.table([F1])

        self.assertIn("sorted Id asc", row_text(tui._search_line_text()))

    async def test_the_hint_line_names_the_sort_key(self):
        tui = await self.table([])

        self.assertIn("F1 sort", row_text(tui._output_hint_text()))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.SortKeysTest -v`

Expected: FAIL — F1 does nothing in the table view, so the sort column stays `None`, and the hint line does not name the key. `test_f1_does_nothing_in_the_text_view` passes already.

- [ ] **Step 3: Bind the key and name it**

In `soqlrunner/tui.py`, in `_build_key_bindings`, add this immediately after the `f10` binding that calls `self._output_view.cycle_filter()`:

```python
        @bindings.add("f1", filter=output & table)
        def _cycle_sort(event):
            self._output_view.cycle_sort()
```

In `_search_line_text`, add these three lines immediately after the `summary = view.filter_summary()` block:

```python
            summary = view.sort_summary()
            if summary:
                parts += f"   {summary}"
```

In `_output_hint_text`, in the table branch, replace:

```python
                    "F10 true/false   F12 clear filters   Esc back",
```

with:

```python
                    "F10 true/false   F1 sort   F12 clear filters   Esc back",
```

- [ ] **Step 4: Run the interface tests**

Run: `python -m unittest tests.test_tui -v`

The module takes about five minutes, so run it in the background and poll. Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: sort the table column under the bar with F1'
```

---

### Task 4: the README, the whole suite, and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Name the key in the output key table**

In `README.md`, in the key table of the output view, add this row immediately after the row `| F10 | cycles a true/false filter on the column under the bar: both, true, false |`:

```markdown
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed |
```

- [ ] **Step 2: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_tablegrid.py tests/test_outputview.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 3: Run the whole suite**

The suite takes about five minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 923 tests before this plan; the new ones are added to that.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe sorting the table with F1'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
