# Main Screen Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The login and history boxes sit side by side in a row that takes two thirds of the height between the title and the status line, and the highlight in both moves inside the visible page.

**Architecture:** `BoxedArea` takes optional `width` and `height` dimensions and records the size it was last drawn at. The row of two boxes is a `TwoThirdsRow`, a `VSplit` that asks for a capped height so the two thirds holds at any normal terminal size while the editor keeps its three lines on a short one. Each list keeps its own window top and moves it only when the bar would leave the page, the way the field picker does.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-17-soql-runner-main-layout-design.md`.
- No new dependency.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` with LF line endings, which is what every tracked file in this repository uses. There is no `.gitattributes`; do not run the CRLF normaliser the older plans mention.
- The login box takes one third of the row width and the history box two thirds.
- The editor keeps a minimum of three lines. When the terminal is too short for that, the editor minimum wins and the row takes what is left.
- The fields view and the output view are untouched.
- One conventional commit per task, pushed to `main` once that task's tests pass.
- Never append `2>&1` to a `python -m unittest` command; PowerShell 5.1 has no `&&`.
- In this sandbox pip's default mirror refuses connections; install with `pip install --index-url https://pypi.org/simple -r requirements.txt` before running the suite.

---

### Task 1: the two boxes side by side

**Files:**
- Modify: `soqlrunner/tui.py` (the constants at the top, a new `TwoThirdsRow` class, `BoxedArea.__init__`, `BoxedArea.top_line`, `BoxedArea._rail`, the three boxes in `Tui.__init__`, and `main`)
- Modify: `README.md` (the paragraph under `## Using it`)
- Test: `tests/test_tui.py` (an import, a `ShortOutput` helper and a new `MainLayoutTest` class)

**Interfaces:**
- Consumes: `Dimension`, `HSplit`, `VSplit`, `Window` and `SlicedLines`, all already imported in `tui.py`.
- Produces: `FIXED_ROWS = 3`, `EDITOR_BOX_ROWS = 5`, `TwoThirdsRow(VSplit)`, `BoxedArea(body, name, area, focused=None, right=None, width=None, height=None)` carrying the size it was last drawn at on `.width` and `.height`, and `Tui.login_box`, `Tui.history_box`, `Tui.editor_box`. The test helper `ShortOutput(rows)` lives at module level in `tests/test_tui.py`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the import next to the other prompt_toolkit imports:

```python
from prompt_toolkit.data_structures import Size
```

Add this helper directly after the `row_text` function:

```python
class ShortOutput(DummyOutput):
    """A terminal that is only this many rows tall."""

    def __init__(self, rows: int) -> None:
        self.rows = rows

    def get_size(self) -> Size:
        return Size(rows=self.rows, columns=80)
```

Then add this class directly after `BoxesAndColourTest`:

```python
class MainLayoutTest(TuiTestCase):
    async def test_the_login_and_history_boxes_share_a_row(self):
        tui = await self.drive([])

        self.assertEqual(tui.login_box.height, tui.history_box.height)
        self.assertLess(tui.login_box.width, tui.history_box.width)
        self.assertEqual(
            tui.login_box.width + tui.history_box.width, tui.editor_box.width
        )

    async def test_the_row_of_boxes_takes_two_thirds_of_the_height(self):
        tui = await self.drive([])

        row = tui.login_box.height
        editor = tui.editor_box.height

        # The headless terminal is 40 rows. The title, the status line and the
        # hint line take three, and the row and the editor share the rest.
        self.assertEqual(row + editor, 40 - 3)
        self.assertLessEqual(abs(row - 2 * editor), 2)

    async def test_the_login_box_takes_a_third_of_the_width(self):
        tui = await self.drive([])

        login = tui.login_box.width
        history = tui.history_box.width

        self.assertLessEqual(abs(history - 2 * login), 2)

    async def test_the_editor_keeps_its_three_lines_on_a_short_terminal(self):
        tui = await self.drive([], output=ShortOutput(12))

        self.assertEqual(tui.editor_box.height, 5)
        self.assertEqual(tui.login_box.height, 4)

    async def test_the_boxes_are_drawn_side_by_side_with_the_editor_below(self):
        buffer = StringIO()

        await self.drive([], output=PlainTextOutput(buffer))

        lines = buffer.getvalue().split("\n")
        top = next(index for index, line in enumerate(lines) if "┌─ Login " in line)
        editor = next(index for index, line in enumerate(lines) if "┌─ SOQL " in line)

        self.assertIn("┌─ History", lines[top])
        self.assertGreater(editor, top)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.MainLayoutTest -v`

Expected: FAIL with `AttributeError: 'BoxedArea' object has no attribute 'height'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, replace the two row caps at the top of the file:

```python
LOGIN_ROWS = 8
HISTORY_ROWS = 10
```

with the rows the layout has to keep for the editor:

```python
# Rows the main view always spends outside the two lists: the title line, the
# status line and the hint line.
FIXED_ROWS = 3
# The editor box needs its top and bottom lines and three lines of text.
EDITOR_BOX_ROWS = 5
```

Add this class directly above `class BoxedArea`:

```python
class TwoThirdsRow(VSplit):
    """The row of two boxes: two thirds of the height, never the editor's rows.

    prompt_toolkit divides what is left after every child's minimum, so a
    minimum on the editor box would bend the two thirds. Capping the row
    instead keeps the ratio at any normal height, and on a short terminal the
    editor keeps its three lines and the row takes what is left.
    """

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        room = max(max_available_height - FIXED_ROWS - EDITOR_BOX_ROWS, 0)
        return Dimension(max=room, weight=2)
```

Give `BoxedArea` the dimensions and the drawn size. Replace its `__init__` with:

```python
    def __init__(
        self, body, name, area, focused=None, right=None, width=None, height=None
    ) -> None:
        self._name = name
        self._area = area
        self._focused = focused if focused is not None else (lambda: False)
        self._right = right
        # The size the box was last drawn at, known only when it is drawn.
        self.width = 1
        self.height = 1
        self.container = HSplit(
            [
                Window(
                    SlicedLines(lambda height, width: [self.top_line(width)]),
                    height=1,
                ),
                VSplit(
                    [
                        Window(SlicedLines(self._rail), width=1),
                        body,
                        Window(SlicedLines(self._rail), width=1),
                    ]
                ),
                Window(
                    SlicedLines(lambda height, width: [self.bottom_line(width)]),
                    height=1,
                ),
            ],
            width=width,
            height=height,
        )
```

Record the width in `top_line` and the height in `_rail`:

```python
    def top_line(self, width: int) -> StyleAndTextTuples:
        self.width = width
        border = self.border_class()
```

```python
    def _rail(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The rails sit between the top and bottom lines, so the box is two
        # rows taller than they are.
        self.height = height + 2
        return [[(self.border_class(), "│")] for _ in range(height)]
```

In `Tui.__init__`, drop the row caps from the two list windows and give the boxes their dimensions:

```python
        self.login_box = BoxedArea(
            HSplit(
                [
                    self.login_filter,
                    Window(
                        SlicedLines(self._login_rows),
                        height=Dimension(min=1),
                    ),
                ]
            ),
            lambda: "Login",
            "login",
            lambda: self._has_focus(self.login_filter),
            width=Dimension(weight=1),
        )
        self.history_box = BoxedArea(
            HSplit(
                [
                    self.history_filter,
                    Window(
                        SlicedLines(self._history_rows),
                        height=Dimension(min=1),
                    ),
                ]
            ),
            self._history_name,
            "history",
            lambda: self._has_focus(self.history_filter),
            width=Dimension(weight=2),
        )
        self.editor_box = BoxedArea(
            self.editor,
            lambda: "SOQL",
            "editor",
            lambda: self._has_focus(self.editor),
            height=Dimension(weight=1),
        )
```

Then put the two boxes in one row in `main`:

```python
        main = HSplit(
            [
                Window(FormattedTextControl(self._title_text), height=1),
                TwoThirdsRow([self.login_box, self.history_box]),
                self.editor_box,
                Window(FormattedTextControl(self._status_text), height=1),
                Window(FormattedTextControl(self._hint_text), height=1),
            ]
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.MainLayoutTest -v`

Expected: OK, 5 tests. The row is 25 rows and the editor 12 at the headless size of 40 rows, and the widths are 27 and 53.

- [ ] **Step 5: Document the layout in the README**

In `README.md`, replace these two lines under `## Using it`:

```
The screen has three boxed areas, each with its own colour; the focused one
has a bold border. Focus starts in the login filter.
```

with these three:

```
The screen has three boxed areas, each with its own colour; the focused one
has a bold border. Focus starts in the login filter. The login and history
boxes sit side by side above the editor and take two thirds of the height
between the title and the status line; the editor takes the rest.
```

- [ ] **Step 6: Run the whole suite, then commit**

Run: `python -m unittest discover -s tests -t .`

Expected: OK with 7 skips, 422 tests.

```powershell
git add soqlrunner/tui.py tests/test_tui.py README.md
git commit -m "feat: put the login and history boxes side by side"
git push origin main
```

---

### Task 2: the bar moves inside the box

**Files:**
- Modify: `soqlrunner/tui.py` (the state in `__init__`, `_slice_start`, `_match_rows`, `_login_rows`, `_history_rows`, `_move_highlight`, `_jump_highlight`, the two filter handlers, `_reload_history`, `_reveal_field`, and the properties after `history_index`)
- Test: `tests/test_tui.py` (a new `ListWindowTest` class)

**Interfaces:**
- Consumes: `fuzzy_filter`, `FuzzyMatch`, and the two `BoxedArea` boxes from Task 1.
- Produces: `_reveal(count: int, index: int, top: int, height: int) -> int`, `Tui._login_top`, `Tui._login_height`, `Tui._history_top`, `Tui._history_height`, the read-only `Tui.login_top -> int` and `Tui.history_top -> int`, and `_match_rows(matches, index, top, height, width, area)`. `_slice_start` is removed.

- [ ] **Step 1: Write the failing tests**

Add this class to `tests/test_tui.py`, directly after `MainLayoutTest`:

```python
class ListWindowTest(TuiTestCase):
    def many_logins(self):
        return make_settings(self.tmp, logins=tuple(f"LOGIN-{n:02d}" for n in range(20)))

    def many_queries(self, settings):
        queries = [
            f"SELECT Id FROM Account WHERE Name = 'query {n:02d}'" for n in range(20)
        ]
        return self.history_with(settings, "ABC-DEV-UAT", *queries)

    async def test_down_moves_the_login_bar_inside_the_page(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)  # the list is five rows tall
        tui._move_highlight(1)
        tui._move_highlight(1)

        self.assertEqual(tui.login_index, 2)
        self.assertEqual(tui.login_top, 0)

    async def test_the_login_window_scrolls_only_at_the_bottom_edge(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(4):
            tui._move_highlight(1)

        self.assertEqual(tui.login_index, 4)
        self.assertEqual(tui.login_top, 0)

        tui._move_highlight(1)

        self.assertEqual(tui.login_index, 5)
        self.assertEqual(tui.login_top, 1)

    async def test_up_scrolls_the_login_window_back_at_the_top_edge(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(6):
            tui._move_highlight(1)
        self.assertEqual(tui.login_top, 2)

        for _ in range(4):
            tui._move_highlight(-1)

        self.assertEqual(tui.login_index, 2)
        self.assertEqual(tui.login_top, 2)

        tui._move_highlight(-1)

        self.assertEqual(tui.login_index, 1)
        self.assertEqual(tui.login_top, 1)

    async def test_home_and_end_take_the_login_window_to_the_top_and_bottom(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        tui._jump_highlight(True)

        self.assertEqual(tui.login_index, 19)
        self.assertEqual(tui.login_top, 15)

        tui._jump_highlight(False)

        self.assertEqual(tui.login_index, 0)
        self.assertEqual(tui.login_top, 0)

    async def test_a_login_filter_puts_the_window_back_at_the_top(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(8):
            tui._move_highlight(1)
        self.assertEqual(tui.login_top, 4)

        tui.login_filter.text = "LOGIN-1"

        self.assertEqual(tui.login_index, 0)
        self.assertEqual(tui.login_top, 0)

    async def test_down_moves_the_history_bar_inside_the_page(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        tui._move_highlight(1)
        tui._move_highlight(1)

        self.assertEqual(tui.history_index, 2)
        self.assertEqual(tui.history_top, 0)

    async def test_the_history_window_scrolls_only_at_the_bottom_edge(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        for _ in range(4):
            tui._move_highlight(1)

        self.assertEqual(tui.history_index, 4)
        self.assertEqual(tui.history_top, 0)

        tui._move_highlight(1)

        self.assertEqual(tui.history_index, 5)
        self.assertEqual(tui.history_top, 1)

    async def test_home_and_end_take_the_history_window_to_the_top_and_bottom(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        tui._jump_highlight(True)

        self.assertEqual(tui.history_index, 19)
        self.assertEqual(tui.history_top, 15)

        tui._jump_highlight(False)

        self.assertEqual(tui.history_index, 0)
        self.assertEqual(tui.history_top, 0)

    async def test_a_history_filter_puts_the_window_back_at_the_top(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        for _ in range(8):
            tui._move_highlight(1)
        self.assertEqual(tui.history_top, 4)

        tui.history_filter.text = "query 1"

        self.assertEqual(tui.history_index, 0)
        self.assertEqual(tui.history_top, 0)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ListWindowTest -v`

Expected: FAIL with `AttributeError: 'Tui' object has no attribute 'login_top'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, replace `_slice_start` with the shared window rule:

```python
def _reveal(count: int, index: int, top: int, height: int) -> int:
    """The first row to draw so the bar is visible, moving the window only at the edges."""
    most = max(count - height, 0)
    top = min(max(top, 0), most)
    if index < top:
        top = index
    elif index >= top + height:
        top = index - height + 1
    return min(max(top, 0), most)
```

Add the window state in `Tui.__init__`, directly after `self._history_index = 0`:

```python
        self._login_top = 0
        self._login_height = 1
        self._history_top = 0
        self._history_height = 1
```

Add the two properties directly after the `history_index` property:

```python
    @property
    def login_top(self) -> int:
        return self._login_top

    @property
    def history_top(self) -> int:
        return self._history_top
```

Replace `_login_rows`, `_history_rows` and `_match_rows` with these:

```python
    def _login_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._login_height = max(1, height)
        return self._match_rows(
            self._login_matches,
            self._login_index,
            self._login_top,
            height,
            width,
            "login",
        )

    def _history_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._history_height = max(1, height)
        if self._login is None:
            return [[("", "   (pick a login)")]]
        if not self._history_items:
            return [[("", "   (no queries yet)")]]
        return self._match_rows(
            self._history_matches,
            self._history_index,
            self._history_top,
            height,
            width,
            "history",
        )

    def _match_rows(
        self,
        matches: list[FuzzyMatch],
        index: int,
        top: int,
        height: int,
        width: int,
        area: str,
    ) -> list[StyleAndTextTuples]:
        if not matches:
            return [[("", "   (no match)")]]
        rows = []
        for offset, match in enumerate(matches[top : top + height]):
            rows.append(self._match_row(match, top + offset == index, width, area))
        return rows
```

Replace `_move_highlight` and `_jump_highlight` with these:

```python
    def _move_highlight(self, step: int) -> None:
        if self.app.layout.has_focus(self.login_filter):
            count = len(self._login_matches)
            self._login_index = min(max(self._login_index + step, 0), max(count - 1, 0))
            self._login_top = _reveal(
                count, self._login_index, self._login_top, self._login_height
            )
        else:
            count = len(self._history_matches)
            self._history_index = min(max(self._history_index + step, 0), max(count - 1, 0))
            self._history_top = _reveal(
                count, self._history_index, self._history_top, self._history_height
            )

    def _jump_highlight(self, last: bool) -> None:
        """Put the highlight on the first or the last match of the focused list."""
        if self.app.layout.has_focus(self.login_filter):
            count = len(self._login_matches)
            self._login_index = max(count - 1, 0) if last else 0
            self._login_top = max(count - self._login_height, 0) if last else 0
        else:
            count = len(self._history_matches)
            self._history_index = max(count - 1, 0) if last else 0
            self._history_top = max(count - self._history_height, 0) if last else 0
```

Put the windows back at the top when the matches are rebuilt:

```python
    def _on_login_filter_changed(self, _buffer) -> None:
        self._login_matches = fuzzy_filter(self.login_filter.text, self.settings.logins)
        self._login_index = 0
        self._login_top = 0
        self._message = ""

    def _on_history_filter_changed(self, _buffer) -> None:
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0
        self._history_top = 0
        self._message = ""
```

In `_reload_history`, add `self._history_top = 0` directly after `self._history_index = 0`.

Then let the field picker use the same rule, so the window logic lives in one place:

```python
    def _reveal_field(self) -> None:
        """Move the window only as far as it takes to show the bar."""
        self._schema_top = _reveal(
            len(self._schema_matches),
            self._schema_index,
            self._schema_top,
            self._schema_height,
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ListWindowTest tests.test_tui.FieldsViewTest -v`

Expected: OK, 51 tests. The field picker cases still pass with the shared `_reveal`.

- [ ] **Step 5: Run the whole suite, then commit**

Run: `python -m unittest discover -s tests -t .`

Expected: OK with 7 skips, 431 tests.

```powershell
git add soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: move the login and history bar inside the box"
git push origin main
```

---

### Task 3: final checks

**Files:**
- Modify: none expected.

**Interfaces:**
- Consumes: the whole suite.
- Produces: nothing.

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK with 7 skips, 431 tests.

- [ ] **Step 2: Check the line endings of every file touched**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md`

Expected: prints `CR byte in: []` and exits 0.

- [ ] **Step 3: Check the tree**

Run: `git status -sb`

Expected: `## main...origin/main` with nothing to commit, because each task pushed its own commit.

- [ ] **Step 4: Report to the caller**

Report the suite count, the row and editor heights at the headless size, that the login and history bars now move inside their boxes, and that a real terminal has not been looked at by machine.
