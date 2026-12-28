# Filtering by the column the bar is on — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** in every table view the filter only looks at the column the bar is on, the column's name sits next to the filter box, and F7 switches a view back to searching every column.

**Architecture:** `fuzzy_ranks` in `soqlrunner/fuzzy.py` ranks items by index, so a picker can filter on any column of its rows. `TableGrid.set_search` takes the scope as a fifth argument and scans only the bar's column, re-scanning when the bar moves sideways. `OutputView` owns the scope flag for the output table; the two pickers in `soqlrunner/tui.py` own theirs, list the items they show instead of name-keyed matches, and name the column in a callable prompt.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-28-soql-runner-column-filter-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root. Never append `2>&1` to a `python -m unittest` command.
- The true/false filters (F10), F12, the sort (F1) and the hint wrapping do not change.
- The login, history and SQL Server filter boxes keep `fuzzy_filter` and their ` filter ` prompt.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest tests.test_tui' >/dev/null || break; sleep 5; done`.

---

### Task 1: ranking by index

**Files:**
- Modify: `soqlrunner/fuzzy.py`
- Test: `tests/test_fuzzy.py`

**Interfaces:**
- Consumes: `fuzzy_match(needle, text) -> FuzzyMatch | None` and `FuzzyMatch(text, score, positions)`, both already in `soqlrunner/fuzzy.py`.
- Produces: `fuzzy_ranks(needle: str, rows: Sequence[Sequence[str]]) -> list[int]` in `soqlrunner/fuzzy.py`. Each row holds the values of one item; the result is the indexes of the items that match, best first, equal scores in input order. Tasks 5 and 6 call it.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_fuzzy.py`:

```python
class FuzzyRanksTest(unittest.TestCase):
    """The items that match, named by their place in the list."""

    def test_nothing_matches(self):
        self.assertEqual(fuzzy.fuzzy_ranks("zz", [["abc"], ["abd"]]), [])

    def test_an_empty_filter_keeps_every_row_in_order(self):
        self.assertEqual(fuzzy.fuzzy_ranks("", [["b"], ["a"]]), [0, 1])

    def test_the_best_row_comes_first(self):
        self.assertEqual(fuzzy.fuzzy_ranks("dev", [["xdevx"], ["xx-dev"]]), [1, 0])

    def test_equal_scores_keep_the_input_order(self):
        self.assertEqual(fuzzy.fuzzy_ranks("b", [["cb"], ["ab"]]), [0, 1])

    def test_a_row_matches_when_any_of_its_values_does(self):
        self.assertEqual(fuzzy.fuzzy_ranks("acc", [["Account", "x"], ["zzz", "y"]]), [0])

    def test_a_row_scores_its_best_value(self):
        # "ab" scores more at the start of "ab" than inside "xab", so the row
        # that holds it second still ranks by it.
        self.assertEqual(fuzzy.fuzzy_ranks("ab", [["xab"], ["zzz", "ab"]]), [1, 0])

    def test_a_row_with_no_values_does_not_match(self):
        self.assertEqual(fuzzy.fuzzy_ranks("a", [[]]), [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_fuzzy.FuzzyRanksTest -v`

Expected: 7 errors, `AttributeError: module 'soqlrunner.fuzzy' has no attribute 'fuzzy_ranks'`.

- [ ] **Step 3: Write the ranking**

Add this function to the end of `soqlrunner/fuzzy.py`:

```python
def fuzzy_ranks(needle: str, rows: Sequence[Sequence[str]]) -> list[int]:
    """The indexes of the rows that match, best first.

    A row matches when any of its values does, and scores its best value.
    Equal scores keep the order the rows came in. Indexes rather than texts,
    because a value alone cannot name its row: two items can share a label,
    and a column of flags repeats the same two values.
    """
    scored: list[tuple[int, int]] = []
    for index, values in enumerate(rows):
        best: int | None = None
        for value in values:
            found = fuzzy_match(needle, value)
            if found is not None and (best is None or found.score > best):
                best = found.score
        if best is not None:
            scored.append((index, best))
    scored.sort(key=lambda pair: -pair[1])
    return [index for index, _score in scored]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_fuzzy -v`

Expected: `OK`, with the 7 new tests in `FuzzyRanksTest` and every earlier test still passing.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/fuzzy.py tests/test_fuzzy.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: rank the items a filter matches by index'
```

---

### Task 2: the grid searches the column under the bar

**Files:**
- Modify: `soqlrunner/tablegrid.py`
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `compile_needle(needle, match_case, use_regex)` from `soqlrunner/output.py`, already imported by `soqlrunner/tablegrid.py`.
- Produces: `TableGrid.set_search(needle, match_case, use_regex, hide_non_matching, all_columns) -> str | None` — five arguments, the fifth required — and the attribute `TableGrid.all_columns: bool`. Task 3 passes the scope from `OutputView`. `TableGrid.inherit(other)` copies the scope and the bar's column.

- [ ] **Step 1: Rewrite the search tests**

In `tests/test_tablegrid.py`, replace the whole `SearchTest` class with this one:

```python
class SearchTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["006", "alpha"], ["007", "beta"], ["008", "alpha"]],
        )

    def test_a_match_hidden_past_the_cap_is_still_found(self):
        grid = TableGrid(["Name"], [["x" * 29 + "needle"]])

        grid.set_search("needle", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)
        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_header_cells_are_not_searched(self):
        grid = self.grid()

        grid.set_search("Name", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_only_the_column_under_the_bar_is_searched(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

        grid.move_column(1)

        self.assertEqual(grid.match_count(), 2)

    def test_a_new_search_puts_the_bar_on_the_first_match(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("beta", False, False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    def test_a_search_keeps_the_column_of_the_bar(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("alpha", False, False, False, False)

        self.assertEqual(grid.column_index, 1)

    def test_a_search_that_matches_nothing_keeps_the_bar(self):
        grid = self.grid()
        grid.move_row(1)
        grid.move_column(1)

        grid.set_search("nothing here", False, False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    def test_next_match_moves_down_the_column_and_wraps(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_previous_match_moves_back_and_wraps(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

    def test_stepping_with_no_search_does_nothing(self):
        grid = self.grid()

        grid.next_match()
        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_the_current_match_is_reversed(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        row = grid.rows(5, 40)[2]

        marked = [text for style, text in row if "class:reverse" in style]
        self.assertEqual("".join(marked), "alpha")

    def test_hide_leaves_only_the_rows_with_a_match_in_the_column(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("alpha", False, False, True, False)

        self.assertEqual(grid.shown_rows(), [0, 2])

    def test_an_invalid_pattern_changes_nothing(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        error = grid.set_search("[", False, True, False, False)

        self.assertTrue(error)
        self.assertEqual(grid.needle, "alpha")
        self.assertEqual(grid.match_count(), 2)

    def test_match_case_is_honoured(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("ALPHA", True, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_all_columns_searches_every_cell(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, False, True)

        self.assertEqual(grid.match_count(), 2)
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_all_columns_hide_leaves_the_rows_with_a_match_anywhere(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, True, True)

        self.assertEqual(grid.shown_rows(), [0, 2])

    def test_moving_the_bar_searches_the_new_column(self):
        grid = self.grid()
        grid.set_search("007", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)

        grid.move_column(1)

        self.assertEqual(grid.match_count(), 0)
        self.assertEqual(grid.column_index, 1)

    def test_the_bar_stays_on_its_record_when_the_column_changes(self):
        grid = TableGrid(
            ["Id", "Name"],
            [["alpha", "x"], ["alpha", "alpha"], ["beta", "alpha"]],
        )
        grid.set_search("alpha", False, False, True, False)
        grid.move_row(1)

        self.assertEqual(grid.shown_rows(), [0, 1])

        grid.move_column(1)

        self.assertEqual(grid.shown_rows(), [1, 2])
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_the_current_match_follows_the_bar_after_a_column_move(self):
        grid = TableGrid(
            ["Id", "Name"],
            [["alpha", "x"], ["alpha", "alpha"], ["beta", "alpha"]],
        )
        grid.set_search("alpha", False, False, True, False)
        grid.move_row(1)

        grid.move_column(1)

        # The bar is on the second record, which the new column keeps, so the
        # current match is the one that sits there.
        self.assertEqual(grid.row_index, 0)
        grid.next_match()

        self.assertEqual(grid.row_index, 1)
```

Replace the whole `InheritTest` class with this one:

```python
class InheritTest(unittest.TestCase):
    def test_a_rebuilt_grid_keeps_the_search_and_the_bar(self):
        first = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        first.move_column(1)
        first.set_search("alpha", False, False, False, False)
        first.rows(5, 40)

        second = TableGrid(
            ["Id", "Name"], [["006", "alpha"], ["007", "beta"], ["008", "alpha"]]
        )
        second.inherit(first)

        self.assertEqual(second.match_count(), 2)
        self.assertEqual((second.row_index, second.column_index), (0, 1))

    def test_a_rebuilt_grid_keeps_the_scope(self):
        first = TableGrid(["Id", "Name"], [["006", "alpha"]])
        first.set_search("alpha", False, False, False, True)

        second = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        second.inherit(first)

        self.assertTrue(second.all_columns)

    def test_the_bar_is_clamped_when_rows_disappear(self):
        first = TableGrid(["Id"], [["0"], ["1"], ["2"]])
        first.move_row(2)

        second = TableGrid(["Id"], [["0"]])
        second.inherit(first)

        self.assertEqual(second.row_index, 0)
```

In `CsvRowsTest`, change:

```python
        grid.set_search("alpha", False, False, True)
```

to:

```python
        grid.set_search("alpha", False, False, True, False)
```

In `DialogTextTest`, change:

```python
        grid.set_search("alpha", False, False, True)
```

to:

```python
        grid.set_search("alpha", False, False, True, False)
```

In `BooleanFilterTest`, replace `test_a_filter_and_a_hiding_search_stack` with:

```python
    def test_a_filter_and_a_hiding_search_stack(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()
        grid.move_column(-1)

        grid.set_search("d", False, False, True, False)

        self.assertEqual(grid.shown_rows(), [3])
```

Every other `set_search(` call in `tests/test_tablegrid.py` must now carry five arguments; the classes above are the only ones that call it.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: failures and errors, the first of them `TypeError: set_search() takes 5 positional arguments but 6 were given` in `SearchTest`.

- [ ] **Step 3: Scope the search to the bar's column**

In `soqlrunner/tablegrid.py`, in `TableGrid.__init__`, add this line under `self.hide_non_matching = False`:

```python
        # Whether the search looks at every column or only the bar's.
        self.all_columns = False
```

Replace `set_search` with these two methods:

```python
    def set_search(
        self,
        needle: str,
        match_case: bool,
        use_regex: bool,
        hide_non_matching: bool,
        all_columns: bool,
    ) -> str | None:
        """Apply a search over the whole value of the cells in scope.

        The scope is the column the bar is on, or every column when
        all_columns is set. Returns the pattern's error text and changes
        nothing when the pattern cannot be used, and None when the search was
        applied. A new search puts the bar on the first match, and leaves it
        where it is when nothing matches.
        """
        try:
            pattern = compile_needle(needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        self.needle = needle
        self.match_case = match_case
        self.use_regex = use_regex
        self.hide_non_matching = hide_non_matching
        self.all_columns = all_columns
        self._find(pattern)
        self._current = 0 if self._matches else -1
        if self._matches:
            self._land_on(self._matches[0])
        else:
            self._clamp()
            self.reveal()
        return None

    def _find(self, pattern: re.Pattern | None) -> None:
        """Fill the matches from a pattern, over the columns in scope."""
        self._shown = None
        self._matches = []
        self._by_cell = {}
        if pattern is None:
            return
        columns = (
            range(self.column_count) if self.all_columns else [self.column_index]
        )
        for row in range(self.row_count):
            for column in columns:
                for found in pattern.finditer(self._rows[row][column]):
                    match = CellMatch(row, column, found.start(), found.end())
                    self._matches.append(match)
                    self._by_cell.setdefault((row, column), []).append(match)
```

Replace `move_column` and `jump_column` with these, and add the two helpers after them:

```python
    def move_column(self, step: int) -> None:
        """Move the bar left or right; it stops at both ends."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = min(
            max(self.column_index + step, 0), self.column_count - 1
        )
        self._after_column_change(row)

    def jump_column(self, last: bool) -> None:
        """Put the bar on the first or the last column of the current row."""
        if not self.columns:
            return
        row = self._bar_row()
        self.column_index = self.column_count - 1 if last else 0
        self._after_column_change(row)

    def _after_column_change(self, row: int | None) -> None:
        """Search the new column, with the bar on the record it was on."""
        if self.needle and not self.all_columns:
            self._find(compile_needle(self.needle, self.match_case, self.use_regex))
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self._current = self._match_at_or_after(row)
        self.reveal()

    def _match_at_or_after(self, row: int | None) -> int:
        """The first match at or after a data row, wrapping; -1 with none."""
        if not self._matches:
            return -1
        if row is None:
            return 0
        for index, match in enumerate(self._matches):
            if match.row >= row:
                return index
        return 0
```

Replace `inherit` with:

```python
    def inherit(self, other: "TableGrid") -> None:
        """Take over the search, its scope and the bar of an earlier grid.

        The rows and the columns can differ, so the bar is clamped to what
        this grid holds.
        """
        self.column_index = min(other.column_index, max(self.column_count - 1, 0))
        self.set_search(
            other.needle,
            other.match_case,
            other.use_regex,
            other.hide_non_matching,
            other.all_columns,
        )
        shown = self.shown_rows()
        self.row_index = min(other.row_index, max(len(shown) - 1, 0))
        self.top = other.top
        self.left = other.left
        self.reveal()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: `OK`. `SearchTest` grows from 11 tests to 18 and `InheritTest` from 2 to 3, so the module holds 8 more tests than before.

If a test fails, read it rather than adjusting the expectation: a test that no longer describes the rule is rewritten, not weakened.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: search the column the bar is on'
```

---

### Task 3: the output view owns the scope

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid.set_search(needle, match_case, use_regex, hide_non_matching, all_columns)` and `TableGrid.all_columns` from Task 2.
- Produces: `OutputView.search_all_columns: bool` and `OutputView.toggle_search_scope() -> None`. Task 4 binds F7 to the toggle and reads the flag for the prompt.

- [ ] **Step 1: Write the failing tests**

In `tests/test_outputview.py`, in `TableViewTest`, replace `test_searching_looks_at_the_whole_cell_values` with:

```python
    def test_searching_looks_at_the_whole_cell_under_the_bar(self):
        view = self.filled_json()
        view.toggle_table()
        view.select_column(1)

        view.apply_search("Second")

        self.assertEqual(view.match_count(), 1)
        self.assertEqual(view.error, "")
```

In `TableHeaderTest`, replace `test_hide_leaves_only_the_rows_with_a_match` with:

```python
    def test_hide_leaves_only_the_rows_with_a_match(self):
        view = self.table_view()
        view.select_column(1)
        view.toggle_hide()

        view.apply_search("row 1")

        rows = self.texts(view)
        self.assertIn("Id", rows[0])
        self.assertIn("row 1", rows[2])
```

In `TableCsvTest`, leave the tests that save with the table off alone: with the table off the export searches every column, as it always has.

In `ExportTableTest`, replace `test_a_hiding_search_leaves_only_the_matching_rows` with:

```python
    def test_a_hiding_search_leaves_only_the_matching_rows(self):
        view = self.view()
        view.select_column(1)
        view.apply_search("b")
        view.toggle_hide()

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["2", "b", "False"]])
```

Append this class to the end of `tests/test_outputview.py`:

```python
class SearchScopeTest(unittest.TestCase):
    """The output table searches the column the bar is on, or every column."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    def view(self):
        view = OutputView()
        view.append_lines([self.RECORDS])
        view.toggle_table()
        return view

    def test_the_scope_starts_on_the_column_of_the_bar(self):
        view = self.view()

        self.assertFalse(view.search_all_columns)

    def test_only_the_column_of_the_bar_is_searched(self):
        view = self.view()
        view.select_column(1)

        view.apply_search("alpha")

        self.assertEqual(view.match_count(), 1)

        view.select_column(-1)

        self.assertEqual(view.match_count(), 0)

    def test_toggling_the_scope_searches_every_column(self):
        view = self.view()

        view.toggle_search_scope()
        view.apply_search("alpha")

        self.assertTrue(view.search_all_columns)
        self.assertEqual(view.match_count(), 1)

    def test_the_scope_survives_more_output(self):
        view = self.view()
        view.toggle_search_scope()

        view.append_lines([self.RECORDS])

        self.assertTrue(view.grid.all_columns)

    def test_the_export_follows_the_column_of_the_bar(self):
        view = self.view()
        view.select_column(1)
        view.apply_search("alpha")
        view.toggle_hide()

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["1", "alpha"]])

    def test_the_export_searches_every_column_with_the_table_off(self):
        view = OutputView()
        view.append_lines([self.RECORDS])
        view.toggle_hide()
        view.apply_search("alpha")

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["1", "alpha"]])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview -v`

Expected: errors, the first of them `TypeError: set_search() takes 5 positional arguments but 5 were given`-style failures inside `soqlrunner/outputview.py` — the module still calls `set_search` with four arguments.

- [ ] **Step 3: Pass the scope through**

In `soqlrunner/outputview.py`, in `OutputView.__init__`, add this line under `self.hide_non_matching = False`:

```python
        # Whether the search looks at every column or only the bar's.
        self.search_all_columns = False
```

In `apply_search`, change:

```python
            error = self.grid.set_search(
                needle, self.match_case, self.use_regex, self.hide_non_matching
            )
```

to:

```python
            error = self.grid.set_search(
                needle,
                self.match_case,
                self.use_regex,
                self.hide_non_matching,
                self.search_all_columns,
            )
```

In `_rebuild_table`, change:

```python
            grid.set_search(
                self.needle, self.match_case, self.use_regex, self.hide_non_matching
            )
```

to:

```python
            grid.set_search(
                self.needle,
                self.match_case,
                self.use_regex,
                self.hide_non_matching,
                self.search_all_columns,
            )
```

Replace `export_table` with:

```python
    def export_table(self) -> tuple[list[str], list[list[str]]] | None:
        """The columns and the rows the pane is showing, or None without a table.

        The search, F4 hide and the true/false filters all apply, exactly as
        they do for the CSV. The search follows the scope of the table on
        screen; with the table off there is no column for the bar to be on,
        so it looks at every column.
        """
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            return None
        grid = TableGrid(*data)
        if self.grid is None:
            all_columns = True
        else:
            grid.column_index = min(
                self.grid.column_index, max(grid.column_count - 1, 0)
            )
            all_columns = self.search_all_columns
        grid.set_search(
            self.needle,
            self.match_case,
            self.use_regex,
            self.hide_non_matching,
            all_columns,
        )
        grid.set_filters(self.filters)
        grid.set_sort(self.sort_column, self.sort_descending)
        return grid.columns, grid.csv_rows()
```

Add this method immediately after `toggle_hide`:

```python
    def toggle_search_scope(self) -> None:
        """F7: search every column, or only the one the bar is on."""
        self.search_all_columns = not self.search_all_columns
        self.apply_search(self.needle)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_outputview -v`

Expected: `OK`, 80 tests (74 before this task, 6 new).

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: let the output view search one column or all of them'
```

---

### Task 4: the output table's prompt, key and lines

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.search_all_columns` and `OutputView.toggle_search_scope()` from Task 3.
- Produces: `Tui._search_prompt() -> StyleAndTextTuples` in `soqlrunner/tui.py`. Nothing later depends on it.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class OutputScopeKeysTest(TuiTestCase):
    """F7 in the output table switches between the bar's column and all of them."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    async def table(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_f7_switches_to_all_columns(self):
        tui = await self.table([F7])

        self.assertTrue(tui.output_view.search_all_columns)

    async def test_the_prompt_names_the_column(self):
        tui = await self.table([])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")

    async def test_the_prompt_follows_the_bar(self):
        tui = await self.table([RIGHT])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Name: ")

    async def test_the_prompt_says_all_columns(self):
        tui = await self.table([F7])

        self.assertEqual(row_text(tui._search_prompt()), " Find in all columns: ")

    async def test_the_search_line_shows_the_scope(self):
        tui = await self.table([F7])

        self.assertIn("[x] all columns", row_text(tui._search_line_text()))

    async def test_the_hint_names_the_key(self):
        tui = await self.table([])

        self.assertIn("F7 all columns", row_text(tui._output_hint_text()))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.OutputScopeKeysTest -v`

Expected: 6 failures. `_search_prompt` does not exist, the search line has no scope flag and the hint does not name F7.

- [ ] **Step 3: Name the column, bind F7, show the scope**

In `soqlrunner/tui.py`, change the Find box:

```python
        self.search_field = TextArea(
            multiline=False, prompt=[("class:label", " Find: ")]
        )
```

to:

```python
        self.search_field = TextArea(multiline=False, prompt=self._search_prompt)
```

Add this method immediately before `_search_line_text`:

```python
    def _search_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the Find line: the column it searches.

        The prompt is read again on every draw, so the name follows the bar.
        """
        view = self._output_view
        grid = view.grid
        if not view.table or grid is None or not grid.columns:
            return [("class:label", " Find: ")]
        if view.search_all_columns:
            return [("class:label", " Find in all columns: ")]
        return [("class:label", f" Find in {grid.columns[grid.column_index]}: ")]
```

In `_search_line_text`, change:

```python
        parts = "   ".join(flags) + f"   {view.match_count()} matches"
```

to:

```python
        if view.table:
            flags.append(
                f"[{'x' if view.search_all_columns else ' '}] all columns"
            )
        parts = "   ".join(flags) + f"   {view.match_count()} matches"
```

In `_output_hint_text`, change the table hint to:

```python
                (
                    "class:hint",
                    " Enter cell   F3 next   Shift+F3 previous   F2 case   "
                    "Ctrl+R regex   F4 hide   F6 table   Ctrl+S save   "
                    "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
                    "F10 true/false   F1 sort   F7 all columns   "
                    "F12 clear filters   Esc back",
                )
```

In the bindings, add this immediately after the `f1` binding of the output table:

```python
        @bindings.add("f7", filter=output & table)
        def _all_columns(event):
            self._output_view.toggle_search_scope()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.OutputScopeKeysTest -v`

Expected: `OK`, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: name the column the Find box searches and bind F7'
```

---

### Task 5: the objects picker filters on the bar's column

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `fuzzy_ranks(needle, rows)` from Task 1; `object_table(objects)` and `Object` from `soqlrunner/objects.py`.
- Produces: `Tui.objects_shown: list[Object]` (a property), `Tui._objects_column: int`, `Tui._objects_all_columns: bool`, `Tui._objects_filter_prompt() -> StyleAndTextTuples`, `Tui._refresh_objects_matches(keep: Object | None = None, place: int | None = None) -> None`. The property `objects_matches` is removed; no test uses it.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class ObjectsColumnFilterTest(TuiTestCase):
    """The objects filter looks at the column the bar is on."""

    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    async def open_objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=self.objects_settings(),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_the_filter_matches_the_api_name_by_default(self):
        tui = await self.open_objects(["acc"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Account", "AccountHistory"])

    async def test_the_filter_matches_the_label_when_the_bar_is_on_it(self):
        tui = await self.open_objects([RIGHT, "history"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["AccountHistory"])

    async def test_the_filter_matches_a_flag_column(self):
        tui = await self.open_objects([RIGHT, RIGHT, "true"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Custom_Object__c"])

    async def test_the_column_survives_a_rebuild(self):
        tui = await self.open_objects([RIGHT])

        tui._refresh_objects_matches()

        self.assertEqual(tui._objects_grid.column_index, 1)

    async def test_the_bar_stays_on_its_object_when_the_column_changes(self):
        tui = await self.open_objects(["acc", DOWN, RIGHT])

        grid = tui._objects_grid
        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Account", "AccountHistory"])
        self.assertEqual(grid.row_index, 1)

    async def test_enter_uses_the_object_under_the_bar(self):
        tui = await self.open_objects(["acc", DOWN, RIGHT, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM AccountHistory")

    async def test_f7_matches_every_column(self):
        tui = await self.open_objects([F7, "true"])

        names = sorted(item.api_name for item in tui.objects_shown)
        self.assertEqual(names, ["Account", "AccountHistory", "Custom_Object__c"])

    async def test_the_prompt_names_the_column(self):
        tui = await self.open_objects([])

        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter API Name ")

    async def test_the_prompt_follows_the_bar(self):
        tui = await self.open_objects([RIGHT])

        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter Label ")

    async def test_the_prompt_says_all_columns(self):
        tui = await self.open_objects([F7])

        self.assertEqual(
            row_text(tui._objects_filter_prompt()), " filter all columns "
        )

    async def test_the_hint_names_the_key(self):
        tui = await self.open_objects([])

        self.assertIn("F7 all columns", row_text(tui._objects_hint_text()))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsColumnFilterTest -v`

Expected: 11 failures. `objects_shown` and `_objects_filter_prompt` do not exist, and the filter still matches the API name alone.

- [ ] **Step 3: Filter on the column, keep the bar, name the column**

In `soqlrunner/tui.py`, change the import:

```python
from .fuzzy import FuzzyMatch, fuzzy_filter
```

to:

```python
from .fuzzy import FuzzyMatch, fuzzy_filter, fuzzy_ranks
```

and the objects import:

```python
from .objects import Object, object_table, parse_objects
```

to:

```python
from .objects import COLUMNS as OBJECT_COLUMNS, Object, object_table, parse_objects
```

In `__init__`, replace:

```python
        self._objects_by_name: dict[str, Object] = {}
        self._objects_matches: list[FuzzyMatch] = []
```

with:

```python
        # The objects the filter leaves, in the order it ranks them, and the
        # column the bar is on: the filter matches that column alone.
        self._objects_shown: list[Object] = []
        self._objects_column = 0
        self._objects_all_columns = False
```

Change the objects filter box:

```python
        self.objects_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
```

to:

```python
        self.objects_filter = TextArea(
            multiline=False, prompt=self._objects_filter_prompt
        )
```

Replace the property:

```python
    @property
    def objects_matches(self) -> list[FuzzyMatch]:
        return self._objects_matches
```

with:

```python
    @property
    def objects_shown(self) -> list[Object]:
        return self._objects_shown
```

Replace `_refresh_objects_matches` with:

```python
    def _refresh_objects_matches(
        self, keep: Object | None = None, place: int | None = None
    ) -> None:
        """List the objects the filter leaves, in the order it ranks them.

        The filter looks at the column the bar is on, or at every column when
        the scope is all of them. `keep` is the object the bar was on and
        `place` the place it sat at, so a change of column can hold the bar
        still; both are left out when the filter text changed.
        """
        columns, rows = object_table(self._objects_items)
        column = min(self._objects_column, max(len(columns) - 1, 0))
        values = rows if self._objects_all_columns else [[row[column]] for row in rows]
        ranks = fuzzy_ranks(self.objects_filter.text, values)
        self._objects_shown = [self._objects_items[index] for index in ranks]
        self._objects_index = 0
        self._objects_top = 0
        if self._objects_state != "ready":
            self._objects_grid = None
            return
        grid = TableGrid(*object_table(self._objects_shown))
        grid.set_sort(self._objects_sort_column, self._objects_sort_descending)
        # A sort by a column this table does not hold cannot be kept.
        self._objects_sort_column, self._objects_sort_descending = grid.sort_state()
        grid.column_index = column
        shown = grid.shown_rows()
        if keep is not None and keep in self._objects_shown:
            data_row = self._objects_shown.index(keep)
            if data_row in shown:
                grid.row_index = shown.index(data_row)
        elif place is not None:
            grid.row_index = min(place, max(len(shown) - 1, 0))
        self._objects_grid = grid
```

Replace `_move_object_column` and `_jump_object_column` with:

```python
    def _move_object_column(self, step: int) -> None:
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        self._set_objects_column(grid.column_index + step, grid)

    def _jump_object_column(self, last: bool) -> None:
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.columns:
            return
        self._set_objects_column(grid.column_count - 1 if last else 0, grid)

    def _set_objects_column(self, column: int, grid: TableGrid) -> None:
        """Put the bar on a column and run the filter against it."""
        column = min(max(column, 0), max(grid.column_count - 1, 0))
        if not self.objects_filter.text:
            # Nothing to run again, so the grid is left as it is.
            grid.column_index = column
            self._objects_column = column
            return
        keep = None
        place = grid.row_index
        if grid.has_selection():
            keep = self._objects_shown[grid.shown_rows()[grid.row_index]]
        self._objects_column = column
        self._refresh_objects_matches(keep=keep, place=place)

    def _toggle_objects_scope(self) -> None:
        """F7: match every column, or only the one the bar is on."""
        grid = self._objects_grid
        self._objects_all_columns = not self._objects_all_columns
        if self._objects_state != "ready" or grid is None:
            self._refresh_objects_matches()
            return
        keep = None
        place = grid.row_index
        if grid.has_selection():
            keep = self._objects_shown[grid.shown_rows()[grid.row_index]]
        self._refresh_objects_matches(keep=keep, place=place)
```

In `_choose_object`, change:

```python
        name = self._objects_matches[grid.shown_rows()[grid.row_index]].text
```

to:

```python
        name = self._objects_shown[grid.shown_rows()[grid.row_index]].api_name
```

In `_objects_name`, change `len(self._objects_matches)` to `len(self._objects_shown)`.

In `_show_objects`, delete the line `self._objects_by_name = {item.api_name: item for item in objects}`.

In `open_objects` and in the failed branch of `_drain_objects`, replace `self._objects_by_name = {}` and `self._objects_matches = []` with the single line:

```python
        self._objects_shown = []
```

Add this method immediately before `_objects_status_text`:

```python
    def _objects_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the objects filter: the column it matches."""
        if self._objects_all_columns:
            return [("class:label", " filter all columns ")]
        column = min(self._objects_column, len(OBJECT_COLUMNS) - 1)
        return [("class:label", f" filter {OBJECT_COLUMNS[column]} ")]
```

In `_objects_hint_text`, change the hint to:

```python
                " Enter use table   Esc cancel   Arrows move   PgUp/PgDn page   "
                "Home/End column   Ctrl+Home/End row   F1 sort   "
                "F7 all columns   F5 refresh   Ctrl+Q quit",
```

In the bindings, add this immediately after the objects `f1` binding:

```python
        @bindings.add("f7", filter=objects)
        def _objects_all_columns(event):
            self._toggle_objects_scope()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsColumnFilterTest tests.test_tui.ObjectsSortTest tests.test_tui.ObjectsViewTest -v`

Expected: `OK`. The sort tests and the picker tests still pass: Enter still takes the object under the bar, and the sort still survives a rebuild. A test that pins the whole text of the picker hint is updated to the hint with `F7 all columns`, and the change is noted in the commit message.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: filter the objects picker by the column under the bar'
```

---

### Task 6: the fields picker gains a column cursor

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `fuzzy_ranks(needle, rows)` from Task 1; `Field(api_name, type, length, required, custom, label)` from `soqlrunner/schema.py`.
- Produces: module constant `FIELDS_COLUMNS = ("API Name", "Type", "Label")`, the function `_field_values(field) -> tuple[str, str, str]`, and `Tui._schema_shown: list[Field]`, `Tui._schema_column: int`, `Tui._schema_all_columns: bool`, `Tui._fields_filter_prompt() -> StyleAndTextTuples`, `Tui._move_field_column(step: int) -> None`, `Tui._toggle_fields_scope() -> None`. Nothing later depends on them.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class FieldsColumnFilterTest(TuiTestCase):
    """The fields filter looks at the column the cursor is on."""

    def schema_settings(self):
        return make_settings(self.tmp, schema=True)

    async def open_fields(self, chunks=()):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive(
            [ENTER, ENTER, F7, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

    async def test_the_filter_matches_the_api_name_by_default(self):
        tui = await self.open_fields(["amount"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Amount__c"])

    async def test_right_moves_the_cursor_to_the_type(self):
        tui = await self.open_fields([RIGHT])

        self.assertEqual(tui._schema_column, 1)
        self.assertEqual(row_text(tui._fields_filter_prompt()), " filter Type ")

    async def test_the_filter_matches_the_type(self):
        tui = await self.open_fields([RIGHT, "pick"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Region__c"])

    async def test_the_filter_matches_the_label(self):
        tui = await self.open_fields([RIGHT, RIGHT, "record"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Id"])

    async def test_left_stops_at_the_first_column(self):
        tui = await self.open_fields([LEFT])

        self.assertEqual(tui._schema_column, 0)

    async def test_right_stops_at_the_last_column(self):
        tui = await self.open_fields([RIGHT, RIGHT, RIGHT])

        self.assertEqual(tui._schema_column, 2)

    async def test_f7_matches_every_column(self):
        tui = await self.open_fields([F7, "record"])

        self.assertTrue(tui._schema_all_columns)
        self.assertEqual([f.api_name for f in tui._schema_shown], ["Id"])

    async def test_the_hint_names_the_keys(self):
        tui = await self.open_fields([])

        hint = row_text(tui._fields_hint_text())
        self.assertIn("Left/Right column", hint)
        self.assertIn("F7 all columns", hint)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsColumnFilterTest -v`

Expected: 8 failures. `_schema_shown` does not exist and Left and Right do nothing in the fields view.

- [ ] **Step 3: Add the cursor and filter on its column**

In `soqlrunner/tui.py`, add this constant after `NEW_TABLE`:

```python
# The columns the fields picker can filter on, in the order they are drawn.
FIELDS_COLUMNS = ("API Name", "Type", "Label")
```

Add this function immediately after the imports and constants, before the first class:

```python
def _field_values(field: Field) -> tuple[str, str, str]:
    """The values of a field, in the order FIELDS_COLUMNS names them."""
    return (field.api_name, field.type, field.label)
```

In `__init__`, replace:

```python
        self._schema_by_name: dict[str, Field] = {}
        self._schema_matches: list[FuzzyMatch] = []
```

with:

```python
        # The fields the filter leaves, in the order it ranks them, and the
        # column the cursor is on: the filter matches that column alone.
        self._schema_shown: list[Field] = []
        self._schema_column = 0
        self._schema_all_columns = False
```

Change the fields filter box:

```python
        self.fields_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
```

to:

```python
        self.fields_filter = TextArea(
            multiline=False, prompt=self._fields_filter_prompt
        )
```

In `_fields_name`, change `len(self._schema_matches)` to `len(self._schema_shown)`.

Replace `_field_rows` with:

```python
    def _field_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        shown = self._schema_shown
        if not shown:
            return [[("", "   (no match)")]]
        top = self._schema_top
        name_width = min(max(len(field.api_name) for field in self._schema_fields), 40)
        type_width = min(max(len(field.type) for field in self._schema_fields), 16)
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

Replace `_refresh_fields_matches` with these three methods:

```python
    def _refresh_fields_matches(
        self, keep: Field | None = None, place: int | None = None
    ) -> None:
        """List the fields the filter leaves, in the order it ranks them.

        The filter looks at the column the cursor is on, or at every column
        when the scope is all of them. `keep` is the field the bar was on and
        `place` the place it sat at; both are left out when the filter text
        changed.
        """
        rows = [
            _field_values(field)
            if self._schema_all_columns
            else [_field_values(field)[self._schema_column]]
            for field in self._schema_fields
        ]
        ranks = fuzzy_ranks(self.fields_filter.text, rows)
        self._schema_shown = [self._schema_fields[index] for index in ranks]
        if keep is not None and keep in self._schema_shown:
            self._schema_index = self._schema_shown.index(keep)
        elif place is not None:
            self._schema_index = min(place, max(len(self._schema_shown) - 1, 0))
        else:
            self._schema_index = 0
            self._schema_top = 0
        self._reveal_field()

    def _move_field_column(self, step: int) -> None:
        """Left and Right: move the cursor to another column to filter on."""
        if self._schema_state != "ready":
            return
        column = min(max(self._schema_column + step, 0), len(FIELDS_COLUMNS) - 1)
        if column == self._schema_column:
            return
        self._schema_column = column
        if not self.fields_filter.text:
            return
        keep = self._schema_shown[self._schema_index] if self._schema_shown else None
        self._refresh_fields_matches(keep=keep, place=self._schema_index)

    def _toggle_fields_scope(self) -> None:
        """F7: match every column, or only the one the cursor is on."""
        if self._schema_state != "ready":
            return
        self._schema_all_columns = not self._schema_all_columns
        keep = self._schema_shown[self._schema_index] if self._schema_shown else None
        self._refresh_fields_matches(keep=keep, place=self._schema_index)
```

Change every `len(self._schema_matches)` in the picker to `len(self._schema_shown)`: one in `_reveal_field`, one in `_move_field`, one in `_page_field` and one in `_jump_field`. Missing the one in `_reveal_field` leaves the filter raising and the list unnarrowed.

In `_toggle_field`, change:

```python
        if self._schema_state != "ready" or not self._schema_matches:
            return
        name = self._schema_matches[self._schema_index].text
```

to:

```python
        if self._schema_state != "ready" or not self._schema_shown:
            return
        name = self._schema_shown[self._schema_index].api_name
```

In `_toggle_all_fields`, change:

```python
        if self._schema_state != "ready" or not self._schema_matches:
            return
        shown = [match.text for match in self._schema_matches]
```

to:

```python
        if self._schema_state != "ready" or not self._schema_shown:
            return
        shown = [field.api_name for field in self._schema_shown]
```

In `open_fields` and in the failed branch of `_drain_fields`, replace `self._schema_by_name = {}` and `self._schema_matches = []` with the single line:

```python
        self._schema_shown = []
```

In `_show_fields`, delete the line `self._schema_by_name = {field.api_name: field for field in fields}`.

Add this method immediately before `_fields_status_text`:

```python
    def _fields_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the fields filter: the column it matches."""
        if self._schema_all_columns:
            return [("class:label", " filter all columns ")]
        return [("class:label", f" filter {FIELDS_COLUMNS[self._schema_column]} ")]
```

In `_fields_hint_text`, change the hint to:

```python
                " Space tick / untick   Ctrl+A all   Enter apply   Esc cancel   "
                "Up/Down move   Left/Right column   PgUp/PgDn page   "
                "Home/End jump   F7 all columns   F5 refresh   Ctrl+Q quit",
```

In the bindings, add these immediately after the fields `down` binding:

```python
        @bindings.add("left", filter=fields)
        def _fields_left(event):
            self._move_field_column(-1)

        @bindings.add("right", filter=fields)
        def _fields_right(event):
            self._move_field_column(1)
```

and this immediately after the fields `f5` binding:

```python
        @bindings.add("f7", filter=fields)
        def _fields_all_columns(event):
            self._toggle_fields_scope()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsColumnFilterTest tests.test_tui.FieldsViewTest -v`

Expected: `OK`. The existing fields tests still pass: Space, Ctrl+A and Enter act on the field under the bar. A test that pins the whole text of the fields hint is updated to the hint with `Left/Right column` and `F7 all columns`, and the change is noted in the commit message.

- [ ] **Step 5: Run the whole interface module**

The module takes about five minutes, so run it in the background and poll:

```bash
python -m unittest tests.test_tui
```

Expected: `OK`. A test that pins the text of a hint line or a filter prompt is updated to the new text, and the change is noted in the commit message.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: filter the fields picker by the column under the cursor'
```

---

### Task 7: the README, the whole suite and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Update the README**

Read `README.md` and make these changes, keeping its wording and layout:

- In the keys of the output table, add `F7 all columns` beside the other function keys, and say that the Find box searches the column the bar is on unless F7 is on.
- In the keys of the objects picker (F8), add `F7 all columns` and say that the filter matches the column the bar is on.
- In the keys of the fields picker (F7), add `Left/Right column` and `F7 all columns`, and say that the filter matches the column the cursor is on.

- [ ] **Step 2: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/fuzzy.py soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_fuzzy.py tests/test_tablegrid.py tests/test_outputview.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 3: Run the whole suite**

The suite takes about five minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 977 tests before this plan; the new tests are added to that and the rewritten ones stay in place.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the column filter and F7 in the README'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.

---

### Task 8: every view opens column-limited

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Tui._objects_all_columns` and `Tui._schema_all_columns` from Tasks 5 and 6.
- Produces: nothing other modules use. The output table needs no change: `_open_output_view` builds a fresh `OutputView`, whose scope already starts column-limited.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add to `OutputScopeKeysTest`:

```python
    async def test_a_new_run_opens_column_limited(self):
        tui = await self.table([F7, ESCAPE, CTRL_ENTER, F6])

        self.assertFalse(tui.output_view.search_all_columns)
        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")
```

add to `ObjectsColumnFilterTest`:

```python
    async def test_the_picker_opens_column_limited_after_f7(self):
        tui = await self.open_objects([F7, ESCAPE, F8])

        self.assertFalse(tui._objects_all_columns)
        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter API Name ")

    async def test_the_filter_is_column_limited_again_when_the_picker_reopens(self):
        tui = await self.open_objects([F7, ESCAPE, F8, "true"])

        # Every column would match "true" in a flag; the API name holds none.
        self.assertEqual([item.api_name for item in tui.objects_shown], [])
```

and to `FieldsColumnFilterTest`:

```python
    async def test_the_picker_opens_column_limited_after_f7(self):
        tui = await self.open_fields([F7, ESCAPE, F7])

        self.assertFalse(tui._schema_all_columns)
        self.assertEqual(row_text(tui._fields_filter_prompt()), " filter API Name ")

    async def test_the_filter_is_column_limited_again_when_the_picker_reopens(self):
        tui = await self.open_fields([F7, ESCAPE, F7, "record"])

        # Every column would match "record" in the label of Id; the API name
        # of no field holds it.
        self.assertEqual([field.api_name for field in tui._schema_shown], [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsColumnFilterTest tests.test_tui.FieldsColumnFilterTest tests.test_tui.OutputScopeKeysTest`

Expected: 4 failures, the two pickers still holding the F7 switch after they reopen. The output table test passes already.

- [ ] **Step 3: Put the scope back when a picker opens**

In `soqlrunner/tui.py`, in `open_fields`, put this line before the filter text is cleared:

```python
        self._schema_all_columns = False
```

and in `open_objects`, before its filter text is cleared:

```python
        self._objects_all_columns = False
```

The scope has to go back before `fields_filter.text = ""` and `objects_filter.text = ""`, because clearing the filter rebuilds the list.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsColumnFilterTest tests.test_tui.FieldsColumnFilterTest tests.test_tui.OutputScopeKeysTest`

Expected: `OK`, 30 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: open every table view with the filter on its column'
```
