# Sorting in every table view Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F1 sorts the objects picker as well as the output table, the sorted column is marked in its header, and blank cells sort above everything else in both directions.

**Architecture:** `soqlrunner/tablegrid.py` keeps the ordering, with the blank rows taken out first and put back in front of the rest, draws a direction mark in the header of the sorted column inside the width the column already has, and gains a module-level `describe_sort(state)` that both views use for the status text. `soqlrunner/outputview.py` keeps its own sort state and delegates its summary to that helper. `soqlrunner/tui.py` holds the objects picker's sort by column name, hands it to every grid the picker rebuilds, binds F1, names the sort on the status and hint lines, and makes Enter take the row under the bar from the grid rather than by position.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-sort-everywhere-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The fields picker (F7) and the login, history and SQL Server lists do not change.
- The search and its flags, F4 hide, the true/false filters, F12, the widths and every other key of the table do not change.
- A cell is blank when it is empty or holds nothing but whitespace. A null reaches the table as an empty cell, because `jsontable.table_data` writes `""` for `None`.
- Nothing about the sort is written to disk.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest tests.test_tui' >/dev/null || break; sleep 5; done`.

---

### Task 1: blank cells sort above everything else

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `TableGrid._ordered(rows)` and `_sort_key(value)` as they are today.
- Produces: `TableGrid._ordered(rows) -> list[int]` that puts every row whose sorted cell is blank first, in printed order, then the rest sorted as before. `shown_rows()` keeps its shape. Tasks 2 and 4 read `shown_rows()`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tablegrid.py`, in `SortTest`, replace this method:

```python
    def test_numbers_sort_as_numbers_and_before_text(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 0, 3])
```

with:

```python
    def test_numbers_sort_as_numbers_and_before_text_with_blanks_first(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 1, 2, 0])
```

Then append these five methods to `SortTest`, after `test_a_sort_on_a_column_that_is_not_there_is_off`:

```python
    def test_a_blank_cell_sorts_above_everything(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 1, 2, 0])

    def test_a_blank_cell_stays_on_top_when_descending(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

    def test_a_cell_of_spaces_counts_as_blank(self):
        grid = TableGrid(["Name"], [["b"], ["   "], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 0])

    def test_blank_cells_keep_the_printed_order(self):
        grid = TableGrid(["Name"], [["b"], [""], ["  "], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 3, 0])

    def test_a_column_mixing_blanks_numbers_and_text(self):
        grid = TableGrid(["Amount"], [["b"], ["10"], [""], ["9"], ["  "]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [2, 4, 3, 1, 0])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid.SortTest -v`

Expected: FAIL, 3 failures. The renamed test and `test_a_blank_cell_sorts_above_everything` expect `[3, 1, 2, 0]` and get `[1, 2, 0, 3]`; `test_a_column_mixing_blanks_numbers_and_text` expects `[2, 4, 3, 1, 0]` and gets `[3, 1, 2, 4, 0]`. The other three pass already and guard what must not change: `test_a_blank_cell_stays_on_top_when_descending`, because a blank cell is text today and text sorts above numbers when descending; `test_a_cell_of_spaces_counts_as_blank` and `test_blank_cells_keep_the_printed_order`, because a column of nothing but text already puts blanks first.

- [ ] **Step 3: Write the ordering**

In `soqlrunner/tablegrid.py`, replace the whole `_ordered` method with:

```python
    def _ordered(self, rows: list[int]) -> list[int]:
        """The rows in the order they are shown: sorted, or as they came.

        Blank cells sit above everything else, whichever way the sort runs;
        rows whose values compare equal keep the order they came in.
        """
        if self._sort_column is None:
            return rows
        column = self._sort_column
        blank = [row for row in rows if not self._rows[row][column].strip()]
        rest = [row for row in rows if self._rows[row][column].strip()]
        return blank + sorted(
            rest,
            key=lambda row: _sort_key(self._rows[row][column]),
            reverse=self._sort_descending,
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: `OK`, 98 tests: the 16 of `SortTest` and every test that was there before.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: sort blank cells above everything else'
```

---

### Task 2: the sorted column is marked in the header

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `TableGrid._sort_column`, `TableGrid._sort_descending`, `TableGrid.display_width(column)`, `fit(text, width)`.
- Produces: module constants `SORT_ASCENDING = "▲"` and `SORT_DESCENDING = "▼"` in `soqlrunner/tablegrid.py`, and `TableGrid.shown_header(column) -> str` that appends the mark to the name of the sorted column only. No width changes, so `display_width`, `natural_width` and `rows()` keep their behaviour.

- [ ] **Step 1: Write the failing tests**

Append these six methods to `SortTest` in `tests/test_tablegrid.py`:

```python
    def test_the_sorted_header_shows_the_direction(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name ▲")

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name ▼")

    def test_an_unsorted_header_is_the_name_alone(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])

        self.assertEqual(grid.shown_header(0), "Name  ")

    def test_a_name_that_does_not_fit_is_cut_short_and_the_mark_stays(self):
        grid = TableGrid(["Name"], [["b"], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "N> ▲")

    def test_only_the_sorted_column_is_marked(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name")
        self.assertEqual(grid.shown_header(1), "Amo> ▲")

    def test_a_column_too_narrow_for_the_name_shows_the_mark_alone(self):
        grid = TableGrid(["Name"], [["a"], ["b"]])
        grid.set_widths({"Name": 2})

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "▲ ")

    def test_a_sort_does_not_change_the_widths(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])
        before = grid.display_width(0)

        grid.cycle_sort()

        self.assertEqual(grid.display_width(0), before)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid.SortTest -v`

Expected: FAIL. `test_the_sorted_header_shows_the_direction` gets `'Name  '` where it expects `'Name ▲'`; `test_a_name_that_does_not_fit_is_cut_short_and_the_mark_stays` gets `'Name'` where it expects `'N> ▲'`; `test_only_the_sorted_column_is_marked` gets `'Amount'` where it expects `'Amo> ▲'`; `test_a_column_too_narrow_for_the_name_shows_the_mark_alone` gets `'N>'` where it expects `'▲ '`. `test_an_unsorted_header_is_the_name_alone` and `test_a_sort_does_not_change_the_widths` pass already: they guard what must not change.

- [ ] **Step 3: Write the mark**

In `soqlrunner/tablegrid.py`, add these two lines immediately after `RULE = "-+-"`:

```python
# Drawn after the name of the column sorted by, in its header.
SORT_ASCENDING = "▲"
SORT_DESCENDING = "▼"
```

Replace the whole `shown_header` method with:

```python
    def shown_header(self, column: int) -> str:
        """A column name as it is drawn, cut short the same way as a cell.

        The column sorted by carries its direction after the name, inside the
        width the column already has, so the mark is always there to be seen.
        """
        width = self.display_width(column)
        name = self.columns[column]
        if self._sort_column != column:
            return fit(name, width)
        mark = SORT_DESCENDING if self._sort_descending else SORT_ASCENDING
        if width < 3:
            return mark.ljust(width)
        return fit(name, width - 2) + " " + mark
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: `OK`, 104 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: mark the sorted column in the table header'
```

---

### Task 3: one helper for the sort summary

**Files:**
- Modify: `soqlrunner/tablegrid.py`, `soqlrunner/outputview.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: module-level `describe_sort(state: tuple[str | None, bool]) -> str` in `soqlrunner/tablegrid.py`, returning `'sorted Name asc'`, `'sorted Name desc'` or `''`. `OutputView.sort_summary() -> str` keeps its name and returns the same text. Task 4 imports `describe_sort` into `soqlrunner/tui.py`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tablegrid.py`, change the import line:

```python
from soqlrunner.tablegrid import MAX_WIDTH, TableGrid, wrap_text
```

to:

```python
from soqlrunner.tablegrid import MAX_WIDTH, TableGrid, describe_sort, wrap_text
```

Then append this class to the end of the file:

```python
class DescribeSortTest(unittest.TestCase):
    def test_no_sort_says_nothing(self):
        self.assertEqual(describe_sort((None, False)), "")

    def test_it_names_the_column_and_the_direction(self):
        self.assertEqual(describe_sort(("Name", False)), "sorted Name asc")
        self.assertEqual(describe_sort(("Name", True)), "sorted Name desc")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: the module fails to import, every test errors with `ImportError: cannot import name 'describe_sort' from 'soqlrunner.tablegrid'`. That is the red for this task.

- [ ] **Step 3: Write the helper and hand the view's summary to it**

In `soqlrunner/tablegrid.py`, add this immediately after `_sort_key`:

```python
def describe_sort(state: tuple[str | None, bool]) -> str:
    """'sorted Name asc' for a sort state, or '' when no sort is on."""
    name, descending = state
    if name is None:
        return ""
    return f"sorted {name} {'desc' if descending else 'asc'}"
```

In `soqlrunner/outputview.py`, change the import:

```python
from .tablegrid import TableGrid
```

to:

```python
from .tablegrid import TableGrid, describe_sort
```

and replace the whole `sort_summary` method with:

```python
    def sort_summary(self) -> str:
        """'sorted Name asc' while a sort is on, or ''."""
        return describe_sort((self.sort_column, self.sort_descending))
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: `OK`, 106 tests.

Run: `python -m unittest tests.test_outputview -v`

Expected: `OK`, 74 tests. `SortTest.test_the_summary_names_the_sort` proves the view still says the same thing through the helper.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py soqlrunner/outputview.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'refactor: share the sort summary text between the views'
```

---

### Task 4: F1 in the objects picker, and Enter follows the bar

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `TableGrid.set_sort(name, descending)`, `TableGrid.sort_state()`, `TableGrid.cycle_sort()`, `TableGrid.shown_rows()`, `TableGrid.has_selection()` and `describe_sort(state)` from Tasks 1 to 3.
- Produces: `Tui._objects_sort_column: str | None`, `Tui._objects_sort_descending: bool`, `Tui._cycle_object_sort() -> None`. Nothing outside `soqlrunner/tui.py` uses them.

- [ ] **Step 1: Write the failing tests**

Append these two classes to the end of `tests/test_tui.py`:

```python
class ObjectsSortTest(TuiTestCase):
    """F1 sorts the objects table, and Enter follows the bar."""

    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    async def open_objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=self.objects_settings(),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_f1_sorts_the_column_under_the_bar(self):
        tui = await self.open_objects([F1])

        self.assertEqual(tui._objects_grid.sort_state(), ("API Name", False))
        self.assertEqual(tui._objects_grid.shown_rows(), [0, 1, 2])

    async def test_f1_cycles_to_descending_and_back_to_unsorted(self):
        tui = await self.open_objects([F1, F1])

        self.assertEqual(tui._objects_grid.sort_state(), ("API Name", True))
        self.assertEqual(tui._objects_grid.shown_rows(), [2, 1, 0])

        tui = await self.open_objects([F1, F1, F1])

        self.assertEqual(tui._objects_grid.sort_state(), (None, False))
        self.assertEqual(tui._objects_grid.shown_rows(), [0, 1, 2])

    async def test_the_sort_survives_typing_in_the_filter(self):
        tui = await self.open_objects([F1, F1, "acc"])

        grid = tui._objects_grid
        names = [grid.cell(row, 0) for row in grid.shown_rows()]

        self.assertEqual(grid.sort_state(), ("API Name", True))
        self.assertEqual(len(names), 2)
        self.assertEqual(names, sorted(names, reverse=True))

    async def test_a_sort_by_a_column_that_is_gone_is_dropped(self):
        tui = await self.open_objects()
        tui._objects_sort_column = "Gone"

        tui._refresh_objects_matches()

        self.assertEqual(tui._objects_grid.sort_state(), (None, False))
        self.assertIsNone(tui._objects_sort_column)

    async def test_enter_uses_the_object_under_the_bar_after_a_sort(self):
        tui = await self.open_objects([F1, F1, CTRL_HOME, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM Custom_Object__c")
        self.assertEqual(tui.view, "main")

    async def test_the_status_line_names_the_sort(self):
        tui = await self.open_objects([F1])

        self.assertIn("sorted API Name asc", row_text(tui._objects_status_text()))

    async def test_the_hint_line_names_the_sort_key(self):
        tui = await self.open_objects()

        self.assertIn("F1 sort", row_text(tui._objects_hint_text()))

    async def test_the_sorted_column_is_marked_in_the_header(self):
        tui = await self.open_objects([F1])

        header = row_text(tui._objects_rows(4, 120)[0])

        self.assertIn("API Name", header)
        self.assertEqual(header.count("▲"), 1)


class SortMarkerTest(TuiTestCase):
    """The output table marks the column it is sorted by."""

    RECORDS = (
        '[{"Id": "1", "Name": "Widget"},'
        ' {"Id": "2", "Name": "Gadget"},'
        ' {"Id": "3", "Name": "Doodad"}]'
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

    async def test_the_header_marks_the_column_sorted_ascending(self):
        tui = await self.table([RIGHT, F1])

        header = row_text(tui._output_rows(10, 80)[0])

        self.assertEqual(header.count("▲"), 1)

    async def test_the_header_marks_the_column_sorted_descending(self):
        tui = await self.table([RIGHT, F1, F1])

        header = row_text(tui._output_rows(10, 80)[0])

        self.assertEqual(header.count("▼"), 1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsSortTest tests.test_tui.SortMarkerTest -v`

Expected: FAIL, 8 failures, all in `ObjectsSortTest`: F1 does nothing in the picker, so the sort state stays `(None, False)`, the hint and status lines say nothing, and Enter puts `SELECT Id FROM Account` in the editor where `SELECT Id FROM Custom_Object__c` is expected. The two `SortMarkerTest` tests pass already, because Task 2 put the mark in the grid; they guard that it reaches the screen.

- [ ] **Step 3: Write the picker sort and fix Enter**

In `soqlrunner/tui.py`, make these seven changes.

Change the import:

```python
from .tablegrid import TableGrid
```

to:

```python
from .tablegrid import TableGrid, describe_sort
```

In `__init__`, add these four lines immediately after `self._objects_grid: TableGrid | None = None`:

```python
        # The sort of the objects table, by column name. Every grid built here
        # is handed it, so a rebuild keeps it.
        self._objects_sort_column: str | None = None
        self._objects_sort_descending = False
```

In `_refresh_objects_matches`, replace:

```python
        if self._objects_state == "ready":
            self._objects_grid = TableGrid(
                *object_table(
                    [
                        self._objects_by_name[match.text]
                        for match in self._objects_matches
                    ]
                )
            )
        else:
            self._objects_grid = None
```

with:

```python
        if self._objects_state == "ready":
            self._objects_grid = TableGrid(
                *object_table(
                    [
                        self._objects_by_name[match.text]
                        for match in self._objects_matches
                    ]
                )
            )
            self._objects_grid.set_sort(
                self._objects_sort_column, self._objects_sort_descending
            )
            # A sort by a column this table does not hold cannot be kept.
            self._objects_sort_column, self._objects_sort_descending = (
                self._objects_grid.sort_state()
            )
        else:
            self._objects_grid = None
```

Add this method immediately after `_jump_object_column` and before `_choose_object`:

```python
    def _cycle_object_sort(self) -> None:
        """F1: put the column under the bar on its next sort."""
        grid = self._objects_grid
        if grid is None or not grid.columns:
            return
        self._objects_sort_column, self._objects_sort_descending = grid.cycle_sort()
```

Replace the head of `_choose_object`, up to and including the line that reads `name`, with:

```python
    def _choose_object(self) -> None:
        """Enter: put the object under the bar in the query as its table."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.has_selection():
            return
        # The bar's place among the rows shown is not the row it came from
        # once a sort has moved them, so the row is asked of the grid.
        name = self._objects_matches[grid.shown_rows()[grid.row_index]].text
```

In `_objects_status_text`, replace:

```python
            if self._objects_grid is not None and self._objects_grid.has_selection():
                # The whole value, so a cell cut short in the table can still
                # be read.
                parts.append(self._objects_grid.selected_value())
```

with:

```python
            if self._objects_grid is not None and self._objects_grid.has_selection():
                # The whole value, so a cell cut short in the table can still
                # be read.
                parts.append(self._objects_grid.selected_value())
            if self._objects_grid is not None:
                summary = describe_sort(self._objects_grid.sort_state())
                if summary:
                    parts.append(summary)
```

In `_objects_hint_text`, replace:

```python
                " Enter use table   Esc cancel   Arrows move   PgUp/PgDn page   "
                "Home/End column   Ctrl+Home/End row   F5 refresh   Ctrl+Q quit",
```

with:

```python
                " Enter use table   Esc cancel   Arrows move   PgUp/PgDn page   "
                "Home/End column   Ctrl+Home/End row   F1 sort   F5 refresh   "
                "Ctrl+Q quit",
```

In `_build_key_bindings`, add this immediately after the `f5` binding that calls `self.refresh_objects()`:

```python
        @bindings.add("f1", filter=objects)
        def _objects_sort(event):
            self._cycle_object_sort()
```

- [ ] **Step 4: Run the interface tests**

The module takes about five minutes, so run it in the background and poll:

```bash
python -m unittest tests.test_tui
```

Expected: `OK`, 290 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: sort the objects table with F1'
```

---

### Task 5: the README, the whole suite, and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Name the key and the mark**

In `README.md`, in the key table of the output view, replace:

```markdown
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed |
```

with:

```markdown
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed; the sorted column's header carries ▲ or ▼ and blank cells sort above everything else |
```

In the key table of the objects picker, add this row immediately after the row `| PageUp / PageDown | moves the bar one screen of rows, up or down |`:

```markdown
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed |
```

In the paragraph of the objects picker that starts `The list is drawn as a table by the same code that draws the output table:`, add this sentence immediately after the sentence ending `can still be read.`:

```markdown
F1 sorts the column under the bar, the sorted column's header carries `▲` or
`▼`, and the status line says `sorted API Name asc`.
```

- [ ] **Step 2: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_tablegrid.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 3: Run the whole suite**

The suite takes about five minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips, 969 tests. The suite had 946 tests before this plan; the 23 new ones are added to that.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe sorting in the objects picker and the sorted header'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`. The push carries the design spec commit as well.
