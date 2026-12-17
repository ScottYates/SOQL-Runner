# SOQL Runner column widths Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The table's columns are auto-sized to fill the pane, can be made wider or narrower with Ctrl+Left / Ctrl+Right and put back to automatic with Ctrl+0, and the sizes are saved per login in the history file when the application exits.

**Architecture:** `TableGrid` owns the widths: the ones set by hand, by column name, and the automatic rule that widens a column past the 30 cap for as long as the whole table still fits the pane. `OutputView` hands its `widths` mapping to every grid it builds, so a rebuild keeps them. `History` keeps the widths of each login beside its queries. The Tui holds one mapping per login, wires the three keys, and saves on quit.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Python 3.12 and prompt_toolkit 3.0.53; no new dependency may be added.
- Every file is written with `encoding="utf-8"` and LF line endings; there is no `.gitattributes`.
- Tests live in `tests/`; anything a test writes goes under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command: PowerShell 5.1 has no `&&` and the user's shell is PowerShell.
- The whole suite is run from the repository root with `python -m unittest discover -s tests -t .` and it must stay green.
- After a sandbox reset prompt_toolkit is gone. Install it with `pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`; the default index resets the connection.
- One commit per task, conventional commits (`feat:` / `docs:`), pushed to `main` once that task's tests pass. The checkboxes in this plan are deliberately left unticked.
- Git identity is not configured in the sandbox. Commit as the repository's author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`, and push with the token as a request header so it never lands in `.git/config`:
  `git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push origin main`
- The design this plan implements is `docs/superpowers/specs/2026-12-17-soql-runner-column-widths-design.md`.

---

### Task 1: Ctrl with a digit in the Windows key reader

**Files:**
- Modify: `soqlrunner/console_input.py` (the constants near the top, and `CtrlEnterReader._event_to_key_presses`)
- Test: `tests/test_console_input.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `ctrl_digit_presses(virtual_key_code: int, control_key_state: int) -> list[KeyPress] | None` and `CTRL_DIGIT_KEYS: dict[int, Keys]` in `soqlrunner.console_input`. Task 6 binds `c-0`, which only reaches the application once this exists.

- [ ] **Step 1: Write the failing test**

Add `ctrl_digit_presses` to the import block at the top of `tests/test_console_input.py`, so it reads:

```python
from soqlrunner.console_input import (
    ALT_PRESSED,
    CTRL_PRESSED,
    SHIFT_PRESSED,
    VK_F3,
    ctrl_digit_presses,
    shift_f3_presses,
)
```

and append this class to the end of the file:

```python
class CtrlDigitTest(unittest.TestCase):
    """Ctrl with a digit has to be turned into a press before it can be bound."""

    def test_ctrl_0_is_control_0(self):
        presses = ctrl_digit_presses(0x30, CTRL_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Control0])

    def test_ctrl_9_is_control_9(self):
        presses = ctrl_digit_presses(0x39, CTRL_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Control9])

    def test_a_digit_without_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, 0))

    def test_another_key_with_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x41, CTRL_PRESSED))

    def test_ctrl_shift_0_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, CTRL_PRESSED | SHIFT_PRESSED))

    def test_ctrl_alt_0_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, CTRL_PRESSED | ALT_PRESSED))
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_console_input -v`

Expected: FAIL with `ImportError: cannot import name 'ctrl_digit_presses'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/console_input.py`, after the line `ALT_PRESSED = 0x0002 | 0x0001`, add:

```python
# The console reports Ctrl with a digit as an empty character, and
# prompt_toolkit's record reader drops a key with no character unless its
# virtual key code is in its own table, which digits are not.
CTRL_DIGIT_KEYS = {
    0x30: Keys.Control0,
    0x31: Keys.Control1,
    0x32: Keys.Control2,
    0x33: Keys.Control3,
    0x34: Keys.Control4,
    0x35: Keys.Control5,
    0x36: Keys.Control6,
    0x37: Keys.Control7,
    0x38: Keys.Control8,
    0x39: Keys.Control9,
}


def ctrl_digit_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key press for Ctrl with a digit, or None for any other key.

    Without this Ctrl+0 never reaches the interface: the console sends no
    character for it and the reader drops a key with no character. Ctrl and a
    digit with Shift or Alt as well is left alone, so nothing the console
    already handles is taken over.
    """
    key = CTRL_DIGIT_KEYS.get(virtual_key_code)
    if key is None:
        return None
    if not control_key_state & CTRL_PRESSED:
        return None
    if control_key_state & (SHIFT_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(key, "")]
```

Then in `CtrlEnterReader._event_to_key_presses`, put the digit check straight after the Shift+F3 one, so the method opens:

```python
        def _event_to_key_presses(self, ev):
            if ev.KeyDown:
                presses = shift_f3_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
                presses = ctrl_digit_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
```

- [ ] **Step 4: Run the test to see it pass**

Run: `python -m unittest tests.test_console_input -v`

Expected: PASS. The Windows-only classes skip on Linux; `CtrlDigitTest` runs.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/console_input.py tests/test_console_input.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: deliver Ctrl with a digit from the Windows key reader"
```

---

### Task 2: the automatic width in the grid

**Files:**
- Modify: `soqlrunner/tablegrid.py` (the constructor, `display_width` and `rows`)
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `TableGrid.natural_width(column: int) -> int`, the width with nothing capped.
  - `TableGrid.display_width(column: int) -> int`, now the automatic width worked out for the pane the grid was last drawn at.
  - `TableGrid.rows(height, width)` records the pane width and marks the grid as drawn.

- [ ] **Step 1: Write the failing test**

Append this class to `tests/test_tablegrid.py`:

```python
class AutomaticWidthTest(unittest.TestCase):
    def grid(self):
        return TableGrid(["A", "B"], [["x" * 40, "y" * 35]])

    def drawn(self, width):
        grid = self.grid()
        grid.rows(5, width)
        return grid

    def test_the_natural_width_is_not_capped(self):
        grid = self.grid()

        self.assertEqual(grid.natural_width(0), 40)
        self.assertEqual(grid.natural_width(1), 35)

    def test_a_column_is_widened_when_the_whole_table_fits(self):
        grid = self.drawn(200)

        self.assertEqual(grid.display_width(0), 40)
        self.assertEqual(grid.display_width(1), 35)

    def test_a_column_that_does_not_fit_keeps_the_cap(self):
        grid = self.drawn(70)

        self.assertEqual(grid.display_width(0), 30)
        self.assertEqual(grid.display_width(1), 35)

    def test_nothing_is_widened_when_the_table_does_not_fit(self):
        grid = self.drawn(50)

        self.assertEqual(grid.display_width(0), 30)
        self.assertEqual(grid.display_width(1), 30)

    def test_the_total_never_passes_the_pane(self):
        grid = self.drawn(70)

        total = grid.display_width(0) + grid.display_width(1) + 3
        self.assertLessEqual(total, 70)

    def test_the_widths_are_worked_out_again_for_a_narrower_pane(self):
        grid = self.drawn(200)

        grid.rows(5, 50)

        self.assertEqual(grid.display_width(0), 30)
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: FAIL with `AttributeError: 'TableGrid' object has no attribute 'natural_width'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tablegrid.py`, replace the constructor line `self._widths: list[int] | None = None` with:

```python
        self._widths: list[int] | None = None
        self._widths_for: tuple[int, bool] = (-1, False)
        # The pane's width is only known once the table has been drawn.
        self._drawn = False
```

Replace the whole `display_width` method with these three:

```python
    def natural_width(self, column: int) -> int:
        """How wide a column would be if nothing were capped."""
        widest = len(self.columns[column])
        for row in self._rows:
            widest = max(widest, len(row[column]))
        return widest

    def _widths_now(self) -> list[int]:
        """The width every column is drawn at.

        A column starts at its natural width capped at MAX_WIDTH. Then, from
        the left, a column whose natural width is larger is widened to it for
        as long as the whole table, the gaps included, still fits the pane. A
        column that would push the total past the pane keeps the cap, and the
        pass carries on with the columns after it.
        """
        key = (self.width, self._drawn)
        if self._widths is None or self._widths_for != key:
            natural = [
                self.natural_width(index) for index in range(self.column_count)
            ]
            widths = [min(width, MAX_WIDTH) for width in natural]
            total = sum(widths) + len(SEPARATOR) * max(self.column_count - 1, 0)
            for index, width in enumerate(widths):
                extra = natural[index] - width
                if extra > 0 and total + extra <= self.width:
                    widths[index] = natural[index]
                    total += extra
            self._widths = widths
            self._widths_for = key
        return self._widths

    def display_width(self, column: int) -> int:
        """How wide a column is drawn."""
        return self._widths_now()[column]
```

and in `rows`, mark the grid as drawn:

```python
        self.height = max(1, height)
        self.width = max(1, width)
        self._drawn = True
        self._clamp()
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: PASS, the existing cases included. A grid that has not been drawn still answers the capped width, which is what the older cases check.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: widen a column past the cap while the table fits the pane"
```
---

### Task 3: the widths set by hand in the grid

**Files:**
- Modify: `soqlrunner/tablegrid.py` (the constants, the constructor, `_widths_now`, and new methods after `jump_column`)
- Test: `tests/test_tablegrid.py`

**Interfaces:**
- Consumes: `natural_width`, `_widths_now` and `rows` from Task 2.
- Produces:
  - `MIN_WIDTH = 1` in `soqlrunner.tablegrid`.
  - `TableGrid.set_widths(widths: dict[str, int]) -> None`, which keeps the mapping itself rather than copying it.
  - `TableGrid.manual_widths() -> dict[str, int]`.
  - `TableGrid.grow_column() -> None`, `TableGrid.shrink_column() -> None` and `TableGrid.reset_column() -> None`, which work on the column under the bar.

- [ ] **Step 1: Write the failing test**

Append this class to `tests/test_tablegrid.py`:

```python
class ManualWidthTest(unittest.TestCase):
    def grid(self, width=200):
        grid = TableGrid(["A", "B"], [["x" * 40, "y" * 35]])
        grid.rows(5, width)
        return grid

    def test_a_manual_width_wins_over_the_automatic_one(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        self.assertEqual(grid.display_width(0), 12)
        self.assertEqual(grid.display_width(1), 35)

    def test_growing_and_shrinking_move_by_one(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        grid.grow_column()
        self.assertEqual(grid.display_width(0), 13)

        grid.shrink_column()
        grid.shrink_column()
        self.assertEqual(grid.display_width(0), 11)

    def test_a_column_never_gets_narrower_than_one(self):
        grid = self.grid()
        grid.set_widths({"A": 3})

        for _ in range(10):
            grid.shrink_column()

        self.assertEqual(grid.display_width(0), 1)

    def test_a_column_never_gets_wider_than_the_pane(self):
        grid = self.grid(width=50)

        for _ in range(100):
            grid.grow_column()

        self.assertEqual(grid.display_width(0), 50)

    def test_reset_puts_the_column_back_to_automatic(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        grid.reset_column()

        self.assertEqual(grid.manual_widths(), {})
        self.assertEqual(grid.display_width(0), 40)

    def test_a_manual_width_wider_than_the_pane_is_drawn_at_the_pane_width(self):
        grid = self.grid(width=50)
        grid.set_widths({"A": 500})

        self.assertEqual(grid.display_width(0), 50)

    def test_the_keys_change_the_column_under_the_bar(self):
        grid = self.grid()
        grid.move_column(1)

        grid.grow_column()

        self.assertEqual(grid.manual_widths(), {"B": 36})

    def test_a_manual_width_survives_a_grid_built_from_the_same_columns(self):
        widths = {"A": 12}
        first = TableGrid(["A", "B"], [["x", "y"]])
        first.set_widths(widths)

        second = TableGrid(["A", "B"], [["x", "y"]])
        second.set_widths(widths)
        second.rows(5, 40)

        self.assertEqual(second.display_width(0), 12)

    def test_the_keys_do_nothing_before_the_table_is_drawn(self):
        grid = TableGrid(["A", "B"], [["x", "y"]])

        grid.grow_column()

        self.assertEqual(grid.manual_widths(), {})
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: FAIL with `AttributeError: 'TableGrid' object has no attribute 'set_widths'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tablegrid.py`, add the constant under `MAX_WIDTH`:

```python
# The narrowest a column can be made by hand.
MIN_WIDTH = 1
```

In the constructor, after `self._drawn = False`, add:

```python
        # The widths set by hand, by column name. The mapping is the one the
        # owner handed in, so every change made here is seen by the owner too,
        # and a width for a column this grid does not hold is left alone.
        self._manual: dict[str, int] = {}
```

Replace `_widths_now` with the version that honours the manual widths, and add the helper under it:

```python
    def _widths_now(self) -> list[int]:
        """The width every column is drawn at.

        A column starts at its natural width capped at MAX_WIDTH, and a column
        with a width set by hand is drawn at that instead. Then, from the left,
        a column whose natural width is larger is widened to it for as long as
        the whole table, the gaps included, still fits the pane. A column that
        would push the total past the pane keeps the cap, and the pass carries
        on with the columns after it.
        """
        key = (self.width, self._drawn)
        if self._widths is None or self._widths_for != key:
            natural = [
                self.natural_width(index) for index in range(self.column_count)
            ]
            widths = [
                self._drawn_width(self._manual[name])
                if name in self._manual
                else min(natural[index], MAX_WIDTH)
                for index, name in enumerate(self.columns)
            ]
            total = sum(widths) + len(SEPARATOR) * max(self.column_count - 1, 0)
            for index, name in enumerate(self.columns):
                if name in self._manual:
                    continue
                extra = natural[index] - widths[index]
                if extra > 0 and total + extra <= self.width:
                    widths[index] = natural[index]
                    total += extra
            self._widths = widths
            self._widths_for = key
        return self._widths

    def _drawn_width(self, manual: int) -> int:
        """A width set by hand, as it is drawn: never wider than the pane."""
        if not self._drawn:
            return manual
        return min(max(manual, MIN_WIDTH), max(self.width, MIN_WIDTH))
```

Add these methods after `jump_column`:

```python
    def set_widths(self, widths: dict[str, int]) -> None:
        """Take the widths set by hand, by column name.

        The mapping itself is kept rather than copied, so whoever owns it sees
        every change made here.
        """
        self._manual = widths
        self._widths = None

    def manual_widths(self) -> dict[str, int]:
        """The widths set by hand, by column name."""
        return self._manual

    def grow_column(self) -> None:
        """Make the column under the bar one wider, up to the width of the pane."""
        if not self.columns or not self._drawn:
            return
        widest = max(self.width, MIN_WIDTH)
        self._set_manual(min(self.display_width(self.column_index) + 1, widest))

    def shrink_column(self) -> None:
        """Make the column under the bar one narrower, down to one."""
        if not self.columns or not self._drawn:
            return
        self._set_manual(max(self.display_width(self.column_index) - 1, MIN_WIDTH))

    def reset_column(self) -> None:
        """Put the column under the bar back to its automatic width."""
        if not self.columns:
            return
        self._manual.pop(self.columns[self.column_index], None)
        self._widths = None
        self.reveal()

    def _set_manual(self, width: int) -> None:
        self._manual[self.columns[self.column_index]] = width
        self._widths = None
        self.reveal()
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_tablegrid -v`

Expected: PASS, the cases from Task 2 included.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tablegrid.py tests/test_tablegrid.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: let a column be widened and narrowed by hand"
```

---

### Task 4: the output view keeps the widths

**Files:**
- Modify: `soqlrunner/outputview.py` (the constructor, `_rebuild_table`, and three methods beside `select_column_edge`)
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `TableGrid.set_widths`, `manual_widths`, `grow_column`, `shrink_column` and `reset_column` from Task 3.
- Produces: `OutputView.widths: dict[str, int]`, and `OutputView.grow_column()`, `OutputView.shrink_column()` and `OutputView.reset_column()`, which do nothing while the table is off.

- [ ] **Step 1: Write the failing test**

Append this class to `tests/test_outputview.py`:

```python
class TableWidthTest(unittest.TestCase):
    def view(self):
        view = OutputView()
        view.append_lines([JSON_RECORDS])
        view.toggle_table()
        view.rows(6, 40)
        return view

    def test_the_three_methods_change_the_column_under_the_bar(self):
        view = self.view()
        view.select_column(1)

        view.grow_column()
        self.assertIn("Name", view.grid.manual_widths())

        view.reset_column()
        self.assertNotIn("Name", view.grid.manual_widths())

        view.shrink_column()
        self.assertIn("Name", view.grid.manual_widths())

    def test_the_manual_widths_carry_over_when_more_output_arrives(self):
        view = self.view()
        view.grow_column()

        view.append_lines(
            ['[{"Id": "006", "Name": "First"}, {"Id": "007", "Name": "Second"}]']
        )

        self.assertIn("Id", view.grid.manual_widths())
        self.assertIs(view.widths, view.grid.manual_widths())

    def test_the_widths_of_other_columns_are_kept(self):
        view = self.view()
        view.widths["Other"] = 9

        view.grow_column()

        self.assertIn("Other", view.widths)

    def test_the_methods_do_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.grow_column()
        view.shrink_column()
        view.reset_column()

        self.assertIsNone(view.grid)
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_outputview -v`

Expected: FAIL with `AttributeError: 'OutputView' object has no attribute 'grow_column'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/outputview.py`, add to the constructor, after `self.error = ""`:

```python
        # The widths set by hand, by column name. Every grid built here is
        # handed this mapping, so a rebuild keeps them.
        self.widths: dict[str, int] = {}
```

In `_rebuild_table`, hand the widths to the new grid straight after it is built:

```python
        grid = TableGrid(*data)
        grid.set_widths(self.widths)
```

Add these three methods after `select_column_edge`:

```python
    def grow_column(self) -> None:
        """Make the column under the bar one wider."""
        if self.grid is not None:
            self.grid.grow_column()

    def shrink_column(self) -> None:
        """Make the column under the bar one narrower."""
        if self.grid is not None:
            self.grid.shrink_column()

    def reset_column(self) -> None:
        """Put the column under the bar back to its automatic width."""
        if self.grid is not None:
            self.grid.reset_column()
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_outputview -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: keep the column widths when the table is rebuilt"
```
---

### Task 5: the widths in the history file

**Files:**
- Modify: `soqlrunner/history.py` (the imports, a new constant and two functions, and `History.__init__`, `load`, `save` and `clear`)
- Test: `tests/test_history.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `WIDTH_PREFIX = "width."`, `encode_name(name: str) -> str` and `decode_name(value: str) -> str` in `soqlrunner.history`.
  - `History.widths(login: str) -> dict[str, int]` and `History.set_widths(login: str, widths: dict[str, int]) -> None`. Task 6 calls both.

- [ ] **Step 1: Write the failing test**

Append this class to `tests/test_history.py`:

```python
class WidthTest(HistoryTestCase):
    def test_the_widths_round_trip_through_save_and_load(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42, "Account.Name": 7})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.widths("a@b.com"), {"Name": 42, "Account.Name": 7})

    def test_a_width_key_is_not_read_as_a_query(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["SELECT 1"])

    def test_a_query_under_a_key_that_is_not_a_number_still_loads(self):
        self.path.write_text("[a@b.com]\nfirst = SELECT 1\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])

    def test_a_column_name_that_needs_escaping_round_trips(self):
        store = history.History(self.path, limit=10)
        store.set_widths("a@b.com", {"a=b": 5, "c:d": 6, "e\\f": 7, "g\nh": 8})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(
            reloaded.widths("a@b.com"), {"a=b": 5, "c:d": 6, "e\\f": 7, "g\nh": 8}
        )

    def test_a_login_with_widths_and_no_queries_is_written(self):
        store = history.History(self.path, limit=10)
        store.set_widths("a@b.com", {"Name": 42})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.widths("a@b.com"), {"Name": 42})

    def test_clear_forgets_the_widths(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})

        store.clear("a@b.com")

        self.assertEqual(store.widths("a@b.com"), {})

    def test_a_login_whose_widths_are_gone_writes_no_width_keys(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})
        store.set_widths("a@b.com", {})

        store.save()

        self.assertNotIn("width.", self.path.read_text(encoding="utf-8"))

    def test_a_file_with_no_widths_loads_as_no_widths(self):
        self.path.write_text("[a@b.com]\n1 = SELECT 1\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.widths("a@b.com"), {})

    def test_a_width_that_is_not_a_number_is_ignored(self):
        self.path.write_text("[a@b.com]\nwidth.Name = wide\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.widths("a@b.com"), {})
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_history -v`

Expected: FAIL with `AttributeError: 'History' object has no attribute 'set_widths'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/history.py`, add to the imports:

```python
from urllib.parse import quote, unquote
```

Add the constant under `PARSER_DEFAULT_SECTION`:

```python
# A key that begins with this holds the width of a column, not a query.
WIDTH_PREFIX = "width."
```

Add these two functions after `decode_query`:

```python
def encode_name(name: str) -> str:
    """A column name percent-encoded, so it can be an INI key.

    An INI key ends at the first `=` or `:`, and a line break would end the
    line, so a name holding any of them cannot be written as it is. An
    ordinary name comes out unchanged, so the file stays readable.
    """
    return quote(name, safe="")


def decode_name(value: str) -> str:
    """The column name encode_name wrote."""
    return unquote(value)
```

In `History.__init__`, add the second mapping:

```python
        self._data: dict[str, list[str]] = {}
        self._widths: dict[str, dict[str, int]] = {}
```

In `load`, clear the widths with the queries, and read the width keys out of each section:

```python
        self._data = {}
        self._widths = {}
```

```python
        for section in parser.sections():
            keys = sorted(parser.options(section), key=_sort_key)
            queries = [
                decode_query(parser.get(section, key))
                for key in keys
                if not key.startswith(WIDTH_PREFIX)
            ]
            widths = {}
            for key in keys:
                if not key.startswith(WIDTH_PREFIX):
                    continue
                text = parser.get(section, key).strip()
                if text.isdecimal():
                    widths[decode_name(key[len(WIDTH_PREFIX) :])] = int(text)
            queries = _tidy_and_dedupe(queries)
            if len(queries) > self.limit:
                queries = queries[len(queries) - self.limit :]
            self._data[section] = queries
            if widths:
                self._widths[section] = widths
```

In `save`, write the widths beside the queries, and write a login that has widths even when it has no queries:

```python
        for login in list(self._data) + [
            login for login in self._widths if login not in self._data
        ]:
            queries = self._data.get(login, [])
            widths = self._widths.get(login, {})
            if not queries and not widths:
                continue
            parser.add_section(login)
            for index, query in enumerate(queries, start=1):
                parser.set(login, str(index), encode_query(query))
            for name, width in widths.items():
                parser.set(login, WIDTH_PREFIX + encode_name(name), str(width))
```

Add the two public methods after `queries`, and widen `clear`:

```python
    def widths(self, login: str) -> dict[str, int]:
        """The column widths saved for one login."""
        return dict(self._widths.get(login, {}))

    def set_widths(self, login: str, widths: dict[str, int]) -> None:
        """Replace the column widths saved for one login."""
        if widths:
            self._widths[login] = {name: int(width) for name, width in widths.items()}
        else:
            self._widths.pop(login, None)
```

```python
    def clear(self, login: str) -> None:
        """Forget the saved queries and the column widths for one login."""
        self._data[login] = []
        self._widths.pop(login, None)
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_history -v`

Expected: PASS, the older cases included. A query saved under a key that is not a number still loads, because only a key beginning with `width.` is taken as a width.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/history.py tests/test_history.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: keep the column widths in the history file"
```
---

### Task 6: the keys, the widths per login, and saving on exit

**Files:**
- Modify: `soqlrunner/tui.py` (the constructor, `_select_login`, `quit`, `_open_output_view`, `_output_hint_text` and `_build_key_bindings`)
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView.widths`, `grow_column`, `shrink_column` and `reset_column` (Task 4); `History.widths` and `History.set_widths` (Task 5); `ctrl_digit_presses` (Task 1).
- Produces: nothing another task needs.

- [ ] **Step 1: Write the failing test**

Add these three constants to `tests/test_tui.py` beside the other key constants near the top:

```python
CTRL_LEFT = "\x1b[1;5D"
CTRL_RIGHT = "\x1b[1;5C"
CTRL_0 = "\x1b[1;5p"
```

Append this class to the end of `tests/test_tui.py`:

```python
class ColumnWidthKeysTest(TuiTestCase):
    RECORDS = '[{"Id": "1", "Name": "a"}]'

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_ctrl_right_grows_the_column_under_the_bar(self):
        tui = await self.table([CTRL_RIGHT])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_ctrl_left_narrows_the_column_under_the_bar(self):
        tui = await self.table([CTRL_LEFT])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_ctrl_0_puts_the_column_back_to_automatic(self):
        tui = await self.table([CTRL_RIGHT, CTRL_0])

        self.assertEqual(tui.output_view.grid.manual_widths(), {})

    async def test_the_width_survives_leaving_the_view_and_running_again(self):
        tui = await self.table([CTRL_RIGHT, ESCAPE, CTRL_ENTER, F6])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_quitting_writes_the_widths_into_the_history_file(self):
        tui = await self.table([CTRL_RIGHT, CTRL_Q])

        reloaded = History(tui.settings.history_path, tui.settings.history_limit)
        reloaded.load()

        self.assertIn("Id", reloaded.widths("ABC-DEV-UAT"))

    async def test_the_hint_line_names_the_width_keys(self):
        tui = await self.table([])

        self.assertIn("Ctrl+0", row_text(tui._output_hint_text()))
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_tui.ColumnWidthKeysTest -v`

Expected: FAIL, with `'Id' not found in { }` for the first case: nothing is bound yet, so no width is ever set by hand.

- [ ] **Step 3: Write the implementation**

In the `Tui` constructor, after `self._output_view = OutputView()`, add the mapping the whole application shares:

```python
        # The column widths set by hand for the current login, by column name.
        # The output view is handed the mapping itself, so a width changed in
        # the table is already here when the application quits.
        self._column_widths: dict[str, int] = {}
        self._output_view.widths = self._column_widths
```

In `_select_login`, load the widths of the login that was picked, keeping the same mapping object:

```python
        self._login = self._login_matches[self._login_index].text
        self._message = ""
        self._column_widths.clear()
        self._column_widths.update(self.history.widths(self._login))
```

In `_open_output_view`, hand the same mapping to the new view:

```python
    def _open_output_view(self) -> None:
        self._output_view = OutputView()
        self._output_view.widths = self._column_widths
        self.search_field.text = ""
```

Replace `quit` and add the save beside it:

```python
    def quit(self) -> None:
        """Stop any run, wait for it to end, and leave the application."""
        self.stop_run()
        self.stop_schema()
        for thread in (self._stop_thread, self._schema_stop_thread):
            if thread is not None:
                thread.join(timeout=STOP_WAIT_SECONDS)
        self._save_widths()
        self.app.exit()

    def _save_widths(self) -> None:
        """Write the history file with this login's column widths in it."""
        if self._login is None or self.history.limit <= 0:
            return
        self.history.set_widths(self._login, self._column_widths)
        try:
            self.history.save()
        except OSError as exc:
            self._message = f"Could not save the history file: {exc}"
            self._refresh_status()
```

In `_build_key_bindings`, add the three keys straight after the binding that moves the bar right:

```python
        @bindings.add("c-right", filter=output & table)
        def _grow_column(event):
            self._output_view.grow_column()

        @bindings.add("c-left", filter=output & table)
        def _shrink_column(event):
            self._output_view.shrink_column()

        @bindings.add("c-0", filter=output & table)
        def _reset_column(event):
            self._output_view.reset_column()
```

In `_output_hint_text`, add the keys to the branch that draws while the table is on:

```python
                    " Enter cell   F3 next   Shift+F3 previous   F2 case   "
                    "Ctrl+R regex   F4 hide   F6 table   Ctrl+S save   "
                    "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0 auto   "
                    "Esc back",
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_tui -v`

Expected: PASS, the six new cases included.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: resize a column from the table and save the sizes on exit"
```

---

### Task 7: the README and the whole suite

**Files:**
- Modify: `README.md` (the output view key table, and the paragraph that describes a column's width)
- Test: the whole suite

**Interfaces:**
- Consumes: everything above.
- Produces: nothing another task needs.

- [ ] **Step 1: Add the keys to the output view table**

In `README.md`, under the output view key table, add these two rows after the `Left / Right` row:

```markdown
| Ctrl+Left / Ctrl+Right | narrows / widens the column under the bar while the table is on |
| Ctrl+0 | puts the column under the bar back to its automatic width |
```

- [ ] **Step 2: Describe the width rule and the saved sizes**

In `README.md`, replace the paragraph that begins "The table shows one column per top-level field" with:

```markdown
The table shows one column per top-level field that is not an object or a
list, so a Salesforce record's `attributes` block is left out. A column starts
at the width of its widest cell, capped at 30, and a cell that does not fit
shows its first characters then `>`. Where there is room, a column whose
values are longer than that is widened to its full width, from the left, for
as long as every column still fits on one screen; a column that would push the
table past the pane keeps the cap. The whole value is always kept: the search
looks at all of it, the dialog shows all of it, and the CSV writes all of it.
```

and add this paragraph after the one that describes the selection bar:

```markdown
Ctrl+Right and Ctrl+Left make the column under the bar one wider or one
narrower, down to a single character and up to the width of the pane. Ctrl+0
puts it back to its automatic width. A width you set belongs to the login and
the column name, so it comes back for any query on that login that returns
that column, and it is saved in the history file when the tool exits. On
Windows Ctrl+0 is read from the console's key records; a terminal that does
not send the key leaves the column as it is.
```

- [ ] **Step 3: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, with the Windows-only skips unchanged. Note the count: it was 499 tests and 8 skips before this plan.

- [ ] **Step 4: Check the line endings of everything touched**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tablegrid.py soqlrunner/outputview.py soqlrunner/history.py soqlrunner/console_input.py soqlrunner/tui.py tests/test_tablegrid.py tests/test_outputview.py tests/test_history.py tests/test_console_input.py tests/test_tui.py README.md`

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the column widths, the keys and the saved sizes"
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push origin main
git fetch origin
git rev-list --left-right --count origin/main...HEAD
```

Expected: the last command prints `0	0`, so the branch is level with `origin/main`.
