# Keys, Locked Header and Save Choice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make Home and End work in every view, lock the table header at the top of the pane, and let Ctrl+S offer the raw output as .txt or the table as .csv.

**Architecture:** `soqlrunner/output.py` gains `line()` and `line_count()` so the header can be drawn without copying the buffer. `soqlrunner/jsontable.py` splits into `table_data()` (columns and cells) and `pad_table()` (the padded lines), so the CSV and the on-screen table share one set of cells. `soqlrunner/outputview.py` gains `scroll_home()`, `scroll_end()`, the locked header in `rows()`, scroll and reveal maths that count data rows only, and `save_table_csv()`. `soqlrunner/tui.py` adds the Home, End, Ctrl+Home and Ctrl+End bindings, the bold header style, and the save offer.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`, the standard `csv` module.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-keys-header-save-design.md`.
- Config changes go in `config/soql-runner-example.ini` only. `config/soql-runner.ini` is never created or edited. This round needs no config change.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` and keep the repository's CRLF line endings.
- No new dependency.
- The raw .txt save does not change.
- One conventional commit per task. Nothing is pushed until the last task.

---

### Task 1: Home and End in every view

**Files:**
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_outputview.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView`, `Tui` as they are today.
- Produces: `OutputView.scroll_home()`, `OutputView.scroll_end()`,
  `Tui._jump_highlight(last: bool)`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_outputview.py`:

```python
class HomeEndTest(unittest.TestCase):
    def filled(self, count=10):
        view = OutputView()
        view.append_lines([f"line {index}" for index in range(count)])
        view.rows(3, 40)
        return view

    def test_home_goes_to_the_first_line_and_stops_following(self):
        view = self.filled()

        view.scroll_home()

        self.assertFalse(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[0]), "line 0")

    def test_end_goes_to_the_last_page_and_follows_again(self):
        view = self.filled()
        view.scroll_home()

        view.scroll_end()

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[-1]), "line 9")
```

Add to `tests/test_tui.py` the `HOME`, `END`, `CTRL_HOME` and `CTRL_END` key
constants, and tests for the login list, the history list, the editor and both
output modes.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview tests.test_tui -v`

Expected: FAIL, with `AttributeError: 'OutputView' object has no attribute 'scroll_home'`.

- [ ] **Step 3: Add the two methods**

In `soqlrunner/outputview.py`, after `scroll_page`:

```python
    def scroll_home(self) -> None:
        """Go to the first row and stop following the tail."""
        self.follow = False
        self.top = 0

    def scroll_end(self) -> None:
        """Go to the last page and follow the tail again."""
        self.follow = True
        self.top = max(0, len(self.active.visible_rows()) - max(1, self.height))
```

- [ ] **Step 4: Bind the keys**

In `soqlrunner/tui.py`:

```python
        @bindings.add("home", filter=main & (login | history))
        def _list_home(event):
            self._jump_highlight(False)

        @bindings.add("end", filter=main & (login | history))
        def _list_end(event):
            self._jump_highlight(True)

        @bindings.add("c-home", filter=main & editor)
        def _query_start(event):
            self.editor.buffer.cursor_position = 0

        @bindings.add("c-end", filter=main & editor)
        def _query_end(event):
            self.editor.buffer.cursor_position = len(self.editor.text)

        @bindings.add("home", filter=output)
        def _output_home(event):
            self._output_view.scroll_home()

        @bindings.add("end", filter=output)
        def _output_end(event):
            self._output_view.scroll_end()
```

and the helper:

```python
    def _jump_highlight(self, last: bool) -> None:
        """Put the highlight on the first or the last match of the focused list."""
        if self.app.layout.has_focus(self.login_filter):
            matches = self._login_matches
            self._login_index = max(len(matches) - 1, 0) if last else 0
        else:
            matches = self._history_matches
            self._history_index = max(len(matches) - 1, 0) if last else 0
```

- [ ] **Step 5: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/outputview.py soqlrunner/tui.py tests/test_outputview.py tests/test_tui.py
git commit -m "feat: make Home and End work in every view"
```

---

### Task 2: the locked table header

**Files:**
- Modify: `soqlrunner/output.py`
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_output.py`, `tests/test_outputview.py`

**Interfaces:**
- Consumes: `OutputBuffer`, `OutputView` from Task 1.
- Produces: `OutputBuffer.line(index)`, `OutputBuffer.line_count()`,
  `outputview.FROZEN_ROWS`, and a header row styled `class:table.header`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_output.py` tests for `line()` and `line_count()`. Add a
`TableHeaderTest` class to `tests/test_outputview.py` covering: the two locked
lines at the top, middle and bottom of the scroll; the sideways movement; the
header staying under F4 hide; the bold class; the shorter data area; the page
scroll moving by the data height; next match revealing a data row in the table.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_output tests.test_outputview -v`

Expected: FAIL, with `AttributeError: 'OutputBuffer' object has no attribute 'line'`.

- [ ] **Step 3: Add the two buffer methods**

In `soqlrunner/output.py`, after `lines()`:

```python
    def line(self, index: int) -> str:
        """One captured line, without copying the rest."""
        return self._lines[index]

    def line_count(self) -> int:
        """How many lines have been captured."""
        return len(self._lines)
```

- [ ] **Step 4: Draw the locked header**

In `soqlrunner/outputview.py`:

- add `FROZEN_ROWS = 2` at module level;
- add `_scroll_rows()` (the visible rows, without the frozen ones in table mode)
  and `_room()` (the pane height minus the frozen rows in table mode);
- `rows()` draws the frozen lines first, sliced by `left`, with
  `class:table.header` added to the header row, then the data rows from `top`;
- `scroll()`, `scroll_page()` and `scroll_end()` use `_scroll_rows()` and
  `_room()`;
- `_reveal_current()` returns early for a match in the frozen rows and
  otherwise counts data rows only;
- `next_match()` and `previous_match()` move the active buffer, so the table's
  own current match is the one revealed.

In `soqlrunner/tui.py`, add `"table.header": "bold"` to `STYLE`.

- [ ] **Step 5: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/output.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_output.py tests/test_outputview.py
git commit -m "feat: lock the table header at the top of the pane"
```

---

### Task 3: the save choice and the CSV

**Files:**
- Modify: `soqlrunner/jsontable.py`
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`
- Test: `tests/test_jsontable.py`, `tests/test_outputview.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `table_lines`, `OutputView`, `Tui` from Tasks 1 and 2.
- Produces: `table_data(text) -> tuple[list[str], list[list[str]]] | None`,
  `pad_table(columns, rows) -> list[str]`,
  `OutputView.save_table_csv(folder)`, `Tui._save_offer`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_jsontable.py` tests for `table_data()` and `pad_table()`.
Add to `tests/test_outputview.py` a `TableCsvTest` class: the header row and
every record; only the shown rows with F4 hide and a search; the BOM; quoting;
the not-JSON message; the folder being created. Update
`tests/test_tui.py::OutputViewKeysTest::test_ctrl_s_saves_the_output_next_to_the_config`
to send `CTRL_S` then `r`, and add tests for the offer: it writes nothing
until a key is pressed, `T` writes the csv, `Esc` cancels and stays, another
key cancels and is not typed into the Find line.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_jsontable tests.test_outputview tests.test_tui -v`

Expected: FAIL, with `ImportError: cannot import name 'table_data'`.

- [ ] **Step 3: Split the table module**

In `soqlrunner/jsontable.py`, `table_data()` finds the records and returns the
columns and the cell rows; `pad_table()` turns them into the padded lines;
`table_lines()` becomes `pad_table(*table_data(text))` and keeps returning None
when there is no table.

- [ ] **Step 4: Write the CSV**

In `soqlrunner/outputview.py`:

```python
    def save_table_csv(self, folder: Path) -> None:
        """Write the rows the pane is showing as CSV, and say what happened."""
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            self.message = "not a JSON list of records"
            return
        columns, rows = data
        shown = self._shown_table_rows(pad_table(columns, rows))
        path = self._new_output_path(folder, ".csv")
        if path is None:
            return
        try:
            with path.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                for index in shown:
                    writer.writerow(rows[index - FROZEN_ROWS])
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"
```

with `_shown_table_rows(lines)` running the current search flags over a scratch
`OutputBuffer` of the padded lines and returning the visible line indexes at or
above `FROZEN_ROWS`, and `_new_output_path(folder, suffix)` holding the folder
creation and the unique name that `save_to_file` does today.

- [ ] **Step 5: Offer the choice**

In `soqlrunner/tui.py`:

- `self._save_offer = False` in `__init__`, reset in `_open_output_view` and
  `_leave_output`;
- the `c-s` binding sets `self._save_offer = True`;
- bindings registered last, filtered on `output & offering`: `r` and `R` save
  the raw output, `t` and `T` save the CSV, `escape` and `<any>` close the
  offer;
- `_output_hint_text` returns the offer line while the offer is open.

- [ ] **Step 6: Document it**

In `README.md`, add Home / End and Ctrl+Home / Ctrl+End to the two key tables,
change the Ctrl+S row, and add a paragraph on the locked header and the CSV.

- [ ] **Step 7: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 8: Commit**

```powershell
git add soqlrunner/jsontable.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_jsontable.py tests/test_outputview.py tests/test_tui.py README.md
git commit -m "feat: offer the raw output or the table as CSV when saving"
```

---

### Task 4: final checks

**Files:**
- Modify: none expected.

- [ ] **Step 1: Run the tkinter scan**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0.

- [ ] **Step 2: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 3: Check the tree**

Run: `git status -sb`

Expected: nothing modified.

- [ ] **Step 4: Report to the caller**

Report the suite count, what Home and End do in each view, what the CSV holds,
and that the real console key path is still unverified by machine.
