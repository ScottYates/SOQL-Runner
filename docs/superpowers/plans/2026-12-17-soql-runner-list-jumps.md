# SOQL Runner list jumps Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+Home and Ctrl+End jump to the start and the end of every list and pane.

**Architecture:** One new method on the table grid with a pass-through on the output view, one new method for the cell dialog, and application-level key bindings that reuse the jumping methods the lists already have.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Python 3.12 with prompt_toolkit 3.0.53; no new dependencies.
- Every file is LF and is written with `encoding="utf-8"`; there is no `.gitattributes`.
- Tests live in `tests/` and are run from the project root with `python -m unittest ...`. Never append `2>&1` to a unittest command.
- One commit per task, conventional commits (`feat:`, `docs:`), on `main`. Push once, at the end of the plan.
- The whole suite must be green at the end: `python -m unittest discover -s tests -t .`.
- Plan checkboxes are left unticked.
- Home and End keep their meaning everywhere; only the two Ctrl keys are added.

## File Structure

- `soqlrunner/tablegrid.py` — `jump_row` beside `jump_column`.
- `soqlrunner/outputview.py` — `select_row_edge` beside `select_column_edge`.
- `soqlrunner/tui.py` — `_jump_cell` beside `_page_cell`, and the `c-home` / `c-end` bindings.
- `tests/test_tablegrid.py`, `tests/test_outputview.py`, `tests/test_tui.py` — the tests.
- `README.md` — the key tables.

---

### Task 1: The table's bar jumps to the first or the last row

**Files:**
- Modify: `soqlrunner/tablegrid.py` — a new `jump_row` after `jump_column`
- Modify: `soqlrunner/outputview.py` — a new `select_row_edge` after `select_column_edge`
- Test: `tests/test_tablegrid.py`, `tests/test_outputview.py`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `TableGrid.jump_row(last: bool) -> None` and `OutputView.select_row_edge(last: bool) -> None`. Task 2 binds `select_row_edge`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tablegrid.py`, after `test_home_and_end_jump_to_the_first_and_last_column`:

```python
    def test_ctrl_home_and_end_jump_to_the_first_and_last_row(self):
        grid = self.grid()
        grid.move_column(1)

        grid.jump_row(True)
        self.assertEqual((grid.row_index, grid.column_index), (4, 1))

        grid.jump_row(False)
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_jumping_rows_does_nothing_without_rows(self):
        grid = TableGrid(["Id"], [])

        grid.jump_row(True)

        self.assertEqual(grid.row_index, 0)
```

`self.grid()` builds a grid of five rows and four columns, so the last row is index 4. `TableGrid` is already imported in that file. `self.view()` in `tests/test_outputview.py` builds a table of twenty records, so the last row there is index 19.

In `tests/test_outputview.py`, beside the test that calls `view.select_column_edge(True)`:

```python
    def test_the_bar_jumps_to_the_first_and_last_row(self):
        view = self.view()

        view.select_column(1)
        view.select_row_edge(True)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (19, 1))

        view.select_row_edge(False)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (0, 1))

    def test_jumping_rows_does_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.select_row_edge(True)

        self.assertIsNone(view.grid)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tablegrid tests.test_outputview -v`

Expected: ERROR — `AttributeError: 'TableGrid' object has no attribute 'jump_row'`.

- [ ] **Step 3: Write `jump_row`**

In `soqlrunner/tablegrid.py`, after `jump_column`:

```python
    def jump_row(self, last: bool) -> None:
        """Put the bar on the first or the last row shown, column unchanged."""
        shown = self.shown_rows()
        if not shown:
            return
        self.row_index = len(shown) - 1 if last else 0
        self.reveal()
```

- [ ] **Step 4: Write `select_row_edge`**

In `soqlrunner/outputview.py`, after `select_column_edge`:

```python
    def select_row_edge(self, last: bool) -> None:
        """Put the bar on the first or the last row; nothing in the text view."""
        if self.grid is not None:
            self.grid.jump_row(last)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tablegrid tests.test_outputview -v`

Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tablegrid.py soqlrunner/outputview.py tests/test_tablegrid.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: jump the table bar to the first or last row'
```

---

### Task 2: Ctrl+Home and Ctrl+End on every list

**Files:**
- Modify: `soqlrunner/tui.py` — `_jump_cell` beside `_page_cell`, and the key bindings
- Test: `tests/test_tui.py` — `MainScreenTest`, `OutputViewKeysTest`, `FieldsViewTest`, `ObjectsViewTest` and `CellDialogTest`

**Interfaces:**
- Consumes: `OutputView.select_row_edge(last)` from Task 1.
- Produces: `Tui._jump_cell(last: bool) -> None`.

- [ ] **Step 1: Write the failing tests**

In `MainScreenTest`, after `test_home_jumps_to_the_first_history_row`:

```python
    async def test_ctrl_end_jumps_to_the_last_login(self):
        tui = await self.drive([DOWN, CTRL_END])

        self.assertEqual(tui.login_index, 2)

    async def test_ctrl_home_jumps_to_the_first_login(self):
        tui = await self.drive([DOWN, DOWN, CTRL_HOME])

        self.assertEqual(tui.login_index, 0)

    async def test_ctrl_end_jumps_to_the_last_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER, CTRL_END], settings=settings, history=history)

        self.assertEqual(tui.history_index, 1)

    async def test_ctrl_home_jumps_to_the_first_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive(
            [ENTER, DOWN, CTRL_HOME], settings=settings, history=history
        )

        self.assertEqual(tui.history_index, 0)
```

In `OutputViewKeysTest`, after `test_home_and_end_move_the_bar_across_the_columns`:

```python
    async def test_ctrl_home_goes_to_the_top_of_the_output(self):
        tui = await self.run_and_then([CTRL_HOME], runner_factory=self.many_lines())

        self.assertFalse(tui.output_view.follow)
        self.assertEqual(tui.output_view.top, 0)

    async def test_ctrl_end_goes_to_the_bottom_of_the_output(self):
        tui = await self.run_and_then(
            [UP, UP, CTRL_END], runner_factory=self.many_lines()
        )
        view = tui.output_view

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(view.height, 80)[-1]), "line 99")

    async def test_ctrl_home_and_ctrl_end_move_the_bar_through_the_rows(self):
        records = '[{"A": "1", "B": "2"}, {"A": "3", "B": "4"}, {"A": "5", "B": "6"}]'

        tui = await self.run_and_then(
            [F6, RIGHT, CTRL_END],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(
            (tui.output_view.grid.row_index, tui.output_view.grid.column_index), (2, 1)
        )

        tui = await self.run_and_then(
            [F6, RIGHT, CTRL_END, CTRL_HOME],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(
            (tui.output_view.grid.row_index, tui.output_view.grid.column_index), (0, 1)
        )
```

In `FieldsViewTest`, after the test that drives `chunks=[END, HOME]`:

```python
    async def test_ctrl_end_and_ctrl_home_take_the_window_to_the_bottom_and_top(self):
        tui = await self.open_fields(chunks=[CTRL_END])

        self.assertEqual(tui.fields_index, 3)

        tui = await self.open_fields(chunks=[CTRL_END, CTRL_HOME])

        self.assertEqual(tui.fields_index, 0)
```

`SCHEMA_ROWS` holds four fields, so the last index is 3.

In `ObjectsViewTest`, after `test_home_and_end_take_the_window_to_the_top_and_bottom`:

```python
    async def test_ctrl_home_and_ctrl_end_take_the_window_to_the_top_and_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(2, 80)
        tui._jump_object(True)
        self.assertEqual(tui.objects_index, 2)

        tui._jump_object(False)
        self.assertEqual(tui.objects_index, 0)

        tui = await self.open_objects(chunks=[CTRL_END])
        self.assertEqual(tui.objects_index, 2)

        tui = await self.open_objects(chunks=[CTRL_END, CTRL_HOME])
        self.assertEqual(tui.objects_index, 0)
```

In `CellDialogTest`, after `test_the_arrows_scroll_the_dialog`:

```python
    async def test_ctrl_home_and_ctrl_end_take_the_dialog_to_the_top_and_bottom(self):
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER, DOWN, DOWN, CTRL_END], records=records)
        rows = [row_text(row) for row in tui._cell_rows(5, 80)]
        self.assertTrue(tui._cell_value.rstrip().endswith(rows[-1].rstrip()))

        tui = await self.table_tui(
            [ENTER, DOWN, DOWN, CTRL_END, CTRL_HOME], records=records
        )
        rows = [row_text(row) for row in tui._cell_rows(5, 80)]
        self.assertTrue(tui._cell_value.startswith(rows[0].rstrip()))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui -v`

Expected: FAIL on the new cases — the bar does not move, because no binding answers Ctrl+Home or Ctrl+End outside the editor.

- [ ] **Step 3: Write `_jump_cell`**

In `soqlrunner/tui.py`, after `_page_cell`:

```python
    def _jump_cell(self, last: bool) -> None:
        # The rows clamp the offset to what the wrapped value holds, so a large
        # number is the bottom.
        self._cell_top = 10**6 if last else 0
```

- [ ] **Step 4: Bind the keys**

In `_build_key_bindings`, each pair of keys is added to the handler that already answers Home and End, so the two keys do the same job:

```python
        @bindings.add("home", filter=main & (login | history))
        @bindings.add("c-home", filter=main & (login | history))
        def _list_home(event):
            self._jump_highlight(False)

        @bindings.add("end", filter=main & (login | history))
        @bindings.add("c-end", filter=main & (login | history))
        def _list_end(event):
            self._jump_highlight(True)
```

and the same stacking for `_bar_first_column` / `_bar_last_column` (which become the row keys through `select_row_edge`), for `_output_home` / `_output_end`, for `_fields_home` / `_fields_end` and for `_objects_home` / `_objects_end`. The table's two handlers change to:

```python
        @bindings.add("home", filter=output & table)
        @bindings.add("c-home", filter=output & table)
        def _bar_first_column(event):
            self._output_view.select_row_edge(False)

        @bindings.add("end", filter=output & table)
        @bindings.add("c-end", filter=output & table)
        def _bar_last_column(event):
            self._output_view.select_row_edge(True)
```

Home and End keep the column, so the table needs four handlers:

```python
        @bindings.add("home", filter=output & table)
        def _bar_first_column(event):
            self._output_view.select_column_edge(False)

        @bindings.add("end", filter=output & table)
        def _bar_last_column(event):
            self._output_view.select_column_edge(True)

        @bindings.add("c-home", filter=output & table)
        def _bar_first_row(event):
            self._output_view.select_row_edge(False)

        @bindings.add("c-end", filter=output & table)
        def _bar_last_row(event):
            self._output_view.select_row_edge(True)
```

The cell dialog gains two bindings beside its arrows, before its catch-all:

```python
        @bindings.add("c-home", filter=cell)
        def _cell_home(event):
            self._jump_cell(False)

        @bindings.add("c-end", filter=cell)
        def _cell_end(event):
            self._jump_cell(True)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: jump to the start or the end of every list'
```

---

### Task 3: The README

**Files:**
- Modify: `README.md` — the key table under "Using it", and the key tables of the field picker, the objects picker and the table

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Add the keys to the main table**

In the key table under "Using it", after the row for Home / End in the login or history filter:

```markdown
| Ctrl+Home / Ctrl+End | login or history filter | jumps the highlight to the first or the last match |
```

- [ ] **Step 2: Add the keys to the two pickers**

In the key table of "The field picker" and in the key table of "The objects picker", after the Home / End row:

```markdown
| Ctrl+Home / Ctrl+End | the same as Home / End |
```

- [ ] **Step 3: Check the file**

Run: `python -c "import pathlib; text = pathlib.Path('README.md').read_text(encoding='utf-8'); assert text.count('Ctrl+Home / Ctrl+End') >= 3; print('README ok')"`

Expected: `README ok`.

- [ ] **Step 4: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe Ctrl+Home and Ctrl+End'
```

---

## Finishing

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips. The suite takes about 160 seconds, so run it in the background and read its output when it ends.

- [ ] **Step 2: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.
