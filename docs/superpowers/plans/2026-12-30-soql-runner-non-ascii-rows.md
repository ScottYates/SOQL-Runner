# Non-ASCII Rows in the Output Table — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+N in the output table switches between every row and only the rows that hold a character outside ASCII in one of their values, and the option row shows the flag with its key.

**Architecture:** `TableGrid` gains a `non_ascii_only` flag that `shown_rows()` applies beside the true/false filters, keeping the bar on the record it was on. `OutputView` owns the flag, so it survives a rebuild and the table being switched off and on, applies it to the grid `export_table()` builds, and sets the note. `tui.py` binds `c-n` under `output & table` and adds a flag to the option row.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-non-ascii-rows-design.md`.
- The key is Ctrl+N, written `c-n`, and it acts only in the output view while the table is on.
- A row is kept when any of its values holds a character with `ord(char) > 127`, which is what `not value.isascii()` answers. A column name is never looked at.
- The filter narrows the rows only: every column stays.
- The bar stays on the record it was on when that record survives, and is kept inside the rows left when it does not.
- The flag belongs to the output view: it survives a rebuild and the table being switched off and on, and `export_table()` applies it.
- The note wording is exactly: `non-ASCII rows only`, `all rows`, `no row holds a non-ASCII character`.
- The option row shows the flag as `[x] non-ASCII rows` or `[ ] non-ASCII rows` with the key `Ctrl+N` in front of it. The hint line does not repeat it.
- F12 still clears only the true/false filters.
- The search, F4 hide, the true/false filters, the sort, the widths and the marked columns are untouched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes in its last step.

---

### Task 1: the grid keeps only the rows with a non-ASCII value

**Files:**
- Modify: `soqlrunner/tablegrid.py` - the state in `TableGrid.__init__` after `self.filters: dict[str, str] = {}` (`soqlrunner/tablegrid.py:166`), the filter in `shown_rows()` (`soqlrunner/tablegrid.py:265`) and two methods after `clear_filters()` (`soqlrunner/tablegrid.py:350`)
- Test: `tests/test_tablegrid.py` - a new `NonAsciiRowsTest` after `BooleanFilterTest`, before `class SortTest` (`tests/test_tablegrid.py:811`)

**Interfaces:**
- Consumes: `TableGrid.shown_rows()`, `_bar_row()`, `_clamp()`, `reveal()`, `set_search()`, `set_sort()`, `cycle_filter()`, `move_column()`, `move_row()`, `csv_rows()`, `has_selection()`.
- Produces: `TableGrid.non_ascii_only: bool`, `TableGrid.set_non_ascii_only(on: bool) -> None`, `TableGrid.toggle_non_ascii() -> bool`.

- [ ] **Step 1: Write the failing tests**

Add this class to `tests/test_tablegrid.py`, directly after `BooleanFilterTest` and before `class SortTest`:

```python
class NonAsciiRowsTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["1", "plain"], ["2", "café"], ["3", "other"], ["4", "5 €"]],
        )

    def test_every_row_is_shown_to_begin_with(self):
        grid = self.grid()

        self.assertFalse(grid.non_ascii_only)
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_only_the_rows_with_a_non_ascii_value_are_kept(self):
        grid = self.grid()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])

    def test_a_column_name_is_not_looked_at(self):
        grid = TableGrid(["Café"], [["plain"], ["café"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_an_empty_value_holds_nothing(self):
        grid = TableGrid(["Name"], [[""], ["é"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_toggling_flips_it_and_says_which_way_it_went(self):
        grid = self.grid()

        self.assertTrue(grid.toggle_non_ascii())
        self.assertEqual(grid.shown_rows(), [1, 3])

        self.assertFalse(grid.toggle_non_ascii())
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_it_composes_with_a_true_false_filter(self):
        grid = TableGrid(
            ["Name", "Active"],
            [["café", "true"], ["plain", "true"], ["thé", "false"]],
        )
        grid.move_column(1)
        grid.cycle_filter()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [0])

    def test_it_composes_with_a_hiding_search(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("a", False, False, True, False)
        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_it_composes_with_the_sort(self):
        grid = TableGrid(["Name"], [["b"], ["é"], ["ä"]])
        grid.set_sort("Name", False)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [2, 1])

    def test_the_bar_stays_on_the_record_it_was_on(self):
        grid = self.grid()
        grid.move_row(1)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])
        self.assertEqual(grid.row_index, 0)

    def test_the_bar_is_kept_inside_the_rows_left(self):
        grid = self.grid()
        grid.move_row(2)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])
        self.assertEqual(grid.row_index, 1)

    def test_a_filter_that_leaves_no_rows_shows_none(self):
        grid = TableGrid(["Name"], [["plain"], ["other"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [])
        self.assertFalse(grid.has_selection())
        self.assertEqual(grid.row_index, 0)

    def test_the_csv_rows_follow_the_filter(self):
        grid = self.grid()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.csv_rows(), [["2", "café"], ["4", "5 €"]])
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tablegrid.NonAsciiRowsTest
```

Expected: every test errors with `AttributeError: 'TableGrid' object has no attribute 'non_ascii_only'`.

- [ ] **Step 3: Add the state**

In `soqlrunner/tablegrid.py`, in `TableGrid.__init__`, directly after:

```python
        self.filters: dict[str, str] = {}
```

add:

```python
        # Whether only the rows with a non-ASCII character in a value show.
        self.non_ascii_only = False
```

- [ ] **Step 4: Filter the rows shown**

In `shown_rows()`, directly before the line `self._shown = self._ordered(rows)`, add:

```python
            if self.non_ascii_only:
                rows = [
                    index
                    for index in rows
                    if any(not value.isascii() for value in self._rows[index])
                ]
```

- [ ] **Step 5: Add the two methods**

Directly after `clear_filters()` in `soqlrunner/tablegrid.py`, add:

```python
    def set_non_ascii_only(self, on: bool) -> None:
        """Show only the rows with a non-ASCII character in a value, or all.

        Only the values are looked at, never a column name. The bar stays on
        the record it was on when that record survives, and is kept inside
        the rows left when it does not.
        """
        row = self._bar_row()
        self.non_ascii_only = on
        self._shown = None
        shown = self.shown_rows()
        if row is not None and row in shown:
            self.row_index = shown.index(row)
        self._clamp()
        self.reveal()

    def toggle_non_ascii(self) -> bool:
        """Flip the filter and say whether it is on now."""
        self.set_non_ascii_only(not self.non_ascii_only)
        return self.non_ascii_only
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tablegrid
```

Expected: `OK`.

- [ ] **Step 7: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: keep only the rows with a non-ASCII value in the grid"
```
---

### Task 2: the output view owns the flag

**Files:**
- Modify: `soqlrunner/outputview.py` - the state in `OutputView.__init__` after `self.search_all_columns = False` (`soqlrunner/outputview.py:82`), a line in `_rebuild_table()` (`soqlrunner/outputview.py:130`), a line in `export_table()` (`soqlrunner/outputview.py:400`) and a new `toggle_non_ascii()` after `toggle_search_scope()` (`soqlrunner/outputview.py:330`)
- Test: `tests/test_outputview.py` - a new `NonAsciiRowsTest` after `BooleanFilterTest`, before `class ExportTableTest` (`tests/test_outputview.py:809`)

**Interfaces:**
- Consumes: `TableGrid.set_non_ascii_only(on: bool) -> None` and `TableGrid.shown_rows()` from Task 1; `OutputView.append_lines()`, `toggle_table()`, `export_table()`.
- Produces: `OutputView.non_ascii_only: bool` and `OutputView.toggle_non_ascii() -> None`.

- [ ] **Step 1: Write the failing tests**

Add this class to `tests/test_outputview.py`, directly after `BooleanFilterTest` and before `class ExportTableTest`:

```python
class NonAsciiRowsTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "plain"},',
        ' {"Id": "2", "Name": "café"},',
        ' {"Id": "3", "Name": "other"}]',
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

    def test_it_is_off_to_begin_with(self):
        view = self.view()

        self.assertFalse(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])

    def test_toggling_keeps_only_the_rows_with_a_non_ascii_value(self):
        view = self.view()

        view.toggle_non_ascii()

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])
        self.assertEqual(view.message, "non-ASCII rows only")

    def test_toggling_again_puts_every_row_back(self):
        view = self.view()
        view.toggle_non_ascii()

        view.toggle_non_ascii()

        self.assertFalse(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])
        self.assertEqual(view.message, "all rows")

    def test_the_note_says_when_no_row_is_left(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1", "Name": "plain"}]'])
        view.toggle_table()

        view.toggle_non_ascii()

        self.assertEqual(view.grid.shown_rows(), [])
        self.assertEqual(view.message, "no row holds a non-ASCII character")

    def test_it_survives_more_output(self):
        view = self.view()
        view.toggle_non_ascii()

        view.append_lines(["done"])

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])

    def test_it_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.toggle_non_ascii()

        view.toggle_table()
        view.toggle_table()

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])

    def test_the_export_holds_only_the_rows_left(self):
        view = self.view()
        view.toggle_non_ascii()

        columns, rows = view.export_table()

        self.assertEqual(columns, ["Id", "Name"])
        self.assertEqual(rows, [["2", "café"]])
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_outputview.NonAsciiRowsTest
```

Expected: every test errors with `AttributeError: 'OutputView' object has no attribute 'non_ascii_only'`.

- [ ] **Step 3: Add the state**

In `soqlrunner/outputview.py`, in `OutputView.__init__`, directly after:

```python
        self.search_all_columns = False
```

add:

```python
        # Whether only the rows with a non-ASCII character in a value show.
        self.non_ascii_only = False
```

- [ ] **Step 4: Apply it to every grid that is built**

In `_rebuild_table()`, directly after the `if self.grid is not None: ... else: ...` block that ends with the `grid.set_search(...)` call, and before `grid.prune_filters()`, add:

```python
        grid.set_non_ascii_only(self.non_ascii_only)
```

In `export_table()`, directly after:

```python
        grid.set_sort(self.sort_column, self.sort_descending)
```

add:

```python
        grid.set_non_ascii_only(self.non_ascii_only)
```

- [ ] **Step 5: Add the method**

Directly after `toggle_search_scope()` in `soqlrunner/outputview.py`, add:

```python
    def toggle_non_ascii(self) -> None:
        """Ctrl+N: show only the rows with a non-ASCII character in a value."""
        self.non_ascii_only = not self.non_ascii_only
        if self.grid is not None:
            self.grid.set_non_ascii_only(self.non_ascii_only)
        if not self.non_ascii_only:
            self.message = "all rows"
        elif self.grid is None or not self.grid.shown_rows():
            self.message = "no row holds a non-ASCII character"
        else:
            self.message = "non-ASCII rows only"
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
python -m unittest tests.test_outputview
```

Expected: `OK`.

- [ ] **Step 7: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: hold the non-ASCII row filter in the output view"
```
---

### Task 3: Ctrl+N and the option row

**Files:**
- Modify: `soqlrunner/tui.py` - a binding after `_clear_filters` (`soqlrunner/tui.py:3680`) and the flag list `_search_flags()` (`soqlrunner/tui.py:1390`)
- Test: `tests/test_tui.py` - the constant `CTRL_N` after `CTRL_A` (`tests/test_tui.py:1681`), a new `NonAsciiRowsKeysTest` after `BooleanFilterKeysTest` (`tests/test_tui.py:2869`), and two existing tests updated: `HotkeyRowsTest.test_the_option_row_marks_its_keys_and_arrows` (`tests/test_tui.py:4201`) and `OptionRowKeysTest.test_the_table_shows_five_keys` (`tests/test_tui.py:5418`)
- Modify: `README.md` - the output view key table (`README.md:204`), the option row example (`README.md:226`), the F10 paragraph (`README.md:270`) and the Ctrl+S paragraph (`README.md:322`)

**Interfaces:**
- Consumes: `OutputView.toggle_non_ascii()` and `OutputView.non_ascii_only` from Task 2; `self._output_view`, `self._search_flags()`, `self._search_line_text()`.
- Produces: a `c-n` binding for the output table; nothing later tasks need.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the constant directly after the line `CTRL_A = "\x01"`:

```python
CTRL_N = "\x0e"
```

Then add this class directly after `BooleanFilterKeysTest` and before `class SqlSaveTest`:

```python
class NonAsciiRowsKeysTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "plain"},'
        ' {"Id": "2", "Name": "café"},'
        ' {"Id": "3", "Name": "other"}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_ctrl_n_keeps_only_the_rows_with_a_non_ascii_value(self):
        tui = await self.table([CTRL_N])

        self.assertTrue(tui.output_view.non_ascii_only)
        self.assertEqual(tui.output_view.grid.shown_rows(), [1])
        self.assertIn("non-ASCII rows only", row_text(tui._search_line_text()))

    async def test_ctrl_n_again_shows_every_row(self):
        tui = await self.table([CTRL_N, CTRL_N])

        self.assertFalse(tui.output_view.non_ascii_only)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])
        self.assertIn("all rows", row_text(tui._search_line_text()))

    async def test_ctrl_n_does_nothing_in_the_text_view(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, CTRL_N],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertFalse(tui.output_view.non_ascii_only)
        self.assertIsNone(tui.output_view.grid)

    async def test_the_option_row_names_the_key_and_ticks_the_flag(self):
        tui = await self.table([])

        self.assertIn("Ctrl+N [ ] non-ASCII rows", row_text(tui._search_line_text()))

        tui = await self.table([CTRL_N])

        self.assertIn("Ctrl+N [x] non-ASCII rows", row_text(tui._search_line_text()))

    async def test_the_hint_line_does_not_repeat_the_key(self):
        tui = await self.table([])

        self.assertNotIn("non-ASCII", row_text(tui._output_hint_text()))
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tui.NonAsciiRowsKeysTest
```

Expected: `test_ctrl_n_keeps_only_the_rows_with_a_non_ascii_value`, `test_ctrl_n_again_shows_every_row` and `test_the_option_row_names_the_key_and_ticks_the_flag` fail, because the option row has no such flag and Ctrl+N is not bound. `test_ctrl_n_does_nothing_in_the_text_view` and `test_the_hint_line_does_not_repeat_the_key` pass already, because nothing is bound and the hint line has no such word.

- [ ] **Step 3: Bind the key**

In `soqlrunner/tui.py`, directly after the binding that clears the filters:

```python
        @bindings.add("f12", filter=output & table)
        def _clear_filters(event):
            self._output_view.clear_filters()
```

add:

```python
        @bindings.add("c-n", filter=output & table)
        def _non_ascii_rows(event):
            self._output_view.toggle_non_ascii()
```

- [ ] **Step 4: Add the flag to the option row**

In `_search_flags()`, the table branch reads:

```python
        if view.table:
            flags.append(
                (f"[{'x' if view.search_all_columns else ' '}] all columns", "F6")
            )
        return flags
```

Change it to:

```python
        if view.table:
            flags.append(
                (f"[{'x' if view.search_all_columns else ' '}] all columns", "F6")
            )
            flags.append(
                (f"[{'x' if view.non_ascii_only else ' '}] non-ASCII rows", "Ctrl+N")
            )
        return flags
```

- [ ] **Step 5: Update the two tests that count the option keys**

In `HotkeyRowsTest.test_the_option_row_marks_its_keys_and_arrows`, change:

```python
        self.assertEqual(
            self.keys(fragments), ["F2", "F3", "F4", "F5", "F6", "arrows"]
        )
```

to:

```python
        self.assertEqual(
            self.keys(fragments),
            ["F2", "F3", "F4", "F5", "F6", "Ctrl+N", "arrows"],
        )
```

In `OptionRowKeysTest`, rename `test_the_table_shows_five_keys` to `test_the_table_shows_six_keys` and change its loop:

```python
    async def test_the_table_shows_six_keys(self):
        tui = await self.output_tui([F5])

        row = row_text(tui._search_line_text())

        for key in ("F2", "F3", "F4", "F5", "F6", "Ctrl+N"):
            self.assertEqual(row.count(key), 1)
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tui.NonAsciiRowsKeysTest tests.test_tui.HotkeyRowsTest tests.test_tui.OptionRowKeysTest
```

Expected: `OK`.

- [ ] **Step 7: Describe it in the README**

In `README.md`, in the output view key table, add this row directly after the row `| F12 | clears every true/false filter |`:

```
| Ctrl+N | in the table, shows only the rows with a character outside ASCII in one of their values, and back |
```

Change the option row example to:

```
`F2 [x] case   F3 [ ] regex   F4 [ ] hide   F5 [x] table   F6 [ ] all columns   Ctrl+N [ ] non-ASCII rows`.
```

Add this paragraph directly after the paragraph that ends `A new run starts with no filters.`:

```
Ctrl+N shows only the rows that hold a character outside ASCII in one of
their values, whatever column it sits in; a column name is not looked at. It
is a switch, so pressing it again shows every row. It works with the search
and the true/false filters, the bar stays on the record it was on, and it
stays on while more output arrives and while the table is turned off and on
with F5. The option row ticks its box while it is on, and the note at the end
of that row says `non-ASCII rows only`, `all rows`, or `no row holds a
non-ASCII character` when nothing qualifies. F12 leaves it alone.
```

In the Ctrl+S paragraph, change:

```
header row of column names, then the rows the pane is showing, so with F4 hide
on, a search or a true/false filter only the records on screen are written.
```

to:

```
header row of column names, then the rows the pane is showing, so with F4 hide
on, a search, a true/false filter or Ctrl+N only the records on screen are
written.
```

- [ ] **Step 8: Run the whole suite**

Run in the background, for it takes about nine minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 9 skips. Do not push until it has finished and passed.

- [ ] **Step 9: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: add Ctrl+N for the rows with a non-ASCII value"
```

- [ ] **Step 10: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- The `CTRL_A` constant sits at `tests/test_tui.py:1681`, not at line 85 as Task 3's file list said. The step names the line to follow, so the build was not affected. The other anchors are within a few dozen lines of the code they name, and every step quotes the exact text to find.
- Task 3's red run failed exactly where the plan said it would: the two Ctrl+N tests and the option-row test failed, and the text-view and hint-line tests passed already.
- The hint line is untouched, so `HotkeyHintsTest.test_the_table_hint_marks_every_key`, which compares the whole table hint, still passes.
