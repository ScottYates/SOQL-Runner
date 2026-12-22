# Hint lines that wrap Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** every view's hint wraps to the width it is drawn at, over at most three lines, so no key is cut off unseen.

**Architecture:** `_wrap_hint(text, width)` in `soqlrunner/tui.py` breaks a hint into lines, keeping each key and what it does together. `HintLines`, a control beside `SlicedLines`, draws those lines and reports the rows it needs through `preferred_height`, so each hint window sizes itself between one and `HINT_ROWS` rows. The hint methods keep returning the one line of fragments they return today.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-hint-wrapping-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root. Never append `2>&1` to a `python -m unittest` command.
- The keys, their order and their wording do not change; the status and search lines do not change.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest tests.test_tui' >/dev/null || break; sleep 5; done`.

---

### Task 1: the wrapping

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `get_cwidth` and `_clip`, both already in `soqlrunner/tui.py`.
- Produces: module constant `HINT_ROWS = 3` and `_wrap_hint(text: str, width: int) -> list[str]` in `soqlrunner/tui.py`. Task 2 draws what this returns.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, change the import:

```python
from soqlrunner.tui import Tui, ask_config_action
```

to:

```python
from soqlrunner.tui import Tui, _wrap_hint, ask_config_action
```

Then append this class to the end of the file:

```python
class WrapHintTest(unittest.TestCase):
    """A hint is broken into lines that fit the pane."""

    TABLE_HINT = (
        " Enter cell   F3 next   Shift+F3 previous   F2 case   "
        "Ctrl+R regex   F4 hide   F6 table   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )

    def test_a_short_hint_stays_on_one_line(self):
        self.assertEqual(_wrap_hint(" Enter   Esc", 80), [" Enter   Esc"])

    def test_the_parts_are_kept_whole(self):
        self.assertEqual(
            _wrap_hint(" A one   B two   C three", 12),
            [" A one", " B two", " C three"],
        )

    def test_a_part_too_long_for_a_line_is_cut_short(self):
        self.assertEqual(_wrap_hint(" A very long part indeed", 10), [" A very..."])

    def test_no_line_is_wider_than_the_pane(self):
        for width in (40, 60, 80, 100, 120):
            for line in _wrap_hint(self.TABLE_HINT, width):
                self.assertLessEqual(len(line), width)

    def test_the_sort_key_is_kept_at_eighty_columns(self):
        lines = _wrap_hint(self.TABLE_HINT, 80)

        self.assertLessEqual(len(lines), 3)
        self.assertIn("F1 sort", " ".join(lines))

    def test_a_hint_that_needs_more_lines_is_cut_short(self):
        text = "   ".join(f"part {index}" for index in range(10))

        lines = _wrap_hint(text, 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith("..."))
        self.assertLessEqual(len(lines[-1]), 20)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.WrapHintTest -v`

Expected: the module fails to import, every test errors with `ImportError: cannot import name '_wrap_hint' from 'soqlrunner.tui'`.

- [ ] **Step 3: Write the wrapping**

In `soqlrunner/tui.py`, add this constant immediately after the `STYLE` dictionary that ends the module's constants:

```python
# The most rows a hint may take; a longer one has its last line cut short.
HINT_ROWS = 3
```

Add this function immediately after `_clip`:

```python
def _wrap_hint(text: str, width: int) -> list[str]:
    """A hint broken into lines of at most width columns, at most HINT_ROWS.

    The parts are the ones the three spaces between them mark out, so a key
    and what it does stay together. Every line starts with a space, the way
    the one line did. A hint that needs more lines than that has its last
    line cut short with an ellipsis.
    """
    parts = text.strip().split("   ")
    lines: list[str] = []
    current: list[str] = []
    for part in parts:
        if current and get_cwidth(" " + "   ".join([*current, part])) > width:
            lines.append(" " + "   ".join(current))
            current = [part]
        else:
            current.append(part)
    if current:
        lines.append(" " + "   ".join(current))
    if len(lines) > HINT_ROWS:
        rest = "   ".join(line.strip() for line in lines[HINT_ROWS - 1 :])
        lines = [*lines[: HINT_ROWS - 1], _clip(" " + rest, width)]
    return [_clip(line, width) for line in lines]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.WrapHintTest -v`

Expected: `OK`, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: break a hint into lines that fit the pane'
```

---

### Task 2: the hint windows draw the lines

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `_wrap_hint(text, width)` and `HINT_ROWS` from Task 1.
- Produces: `HintLines(hint)` in `soqlrunner/tui.py`, a control whose `create_content(width, height)` draws the wrapped hint and whose `preferred_height(width, max_available_height, wrap_lines, get_line_prefix)` returns the rows it needs. Nothing outside `soqlrunner/tui.py` uses it.

- [ ] **Step 1: Write the failing tests**

Append this class to the end of `tests/test_tui.py`:

```python
class HintOnScreenTest(TuiTestCase):
    """The keys are on screen in a terminal 80 columns wide."""

    RECORDS = '[{"Id": "1", "Name": "b"}, {"Id": "2", "Name": "a"}]'

    async def test_the_sort_key_is_on_screen_in_the_table_view(self):
        buffer = StringIO()
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            output=PlainTextOutput(buffer),
        )

        self.assertIn("F1 sort", buffer.getvalue())

    async def test_the_sort_key_is_on_screen_in_the_objects_picker(self):
        buffer = StringIO()

        await self.drive(
            [ENTER, F8],
            settings=make_settings(self.tmp, objects=True),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
            output=PlainTextOutput(buffer),
        )

        self.assertIn("F1 sort", buffer.getvalue())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HintOnScreenTest -v`

Expected: FAIL, 2 failures. The table view's hint is 214 columns wide and the picker's 135, so at the 80 columns `PlainTextOutput` reports, `F1 sort` is cut off the screen.

- [ ] **Step 3: Draw the lines and let the windows grow**

In `soqlrunner/tui.py`, add this class immediately after `SlicedLines`:

```python
class HintLines(UIControl):
    """Draws a hint wrapped to the width it is given.

    The rows the hint needs are asked for by the window, so a hint that does
    not fit on one line takes the rows it needs, up to HINT_ROWS.
    """

    def __init__(self, hint: Callable[[], StyleAndTextTuples]) -> None:
        self._hint = hint

    def _text(self) -> tuple[str, str]:
        fragments = self._hint()
        style = fragments[0][0] if fragments else "class:hint"
        return style, "".join(part for _style, part in fragments)

    def preferred_height(
        self,
        width: int,
        max_available_height: int,
        wrap_lines: bool,
        get_line_prefix,
    ) -> int:
        return len(_wrap_hint(self._text()[1], width))

    def create_content(self, width: int, height: int) -> UIContent:
        style, text = self._text()
        rows = [[(style, line)] for line in _wrap_hint(text, width)]
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )
```

Then replace the hint windows. In the main view, whose layout is pinned to one hint row:

```python
                Window(FormattedTextControl(self._hint_text), height=1),
```

becomes:

```python
                Window(HintLines(self._hint_text), height=1),
```

In the output view, the fields picker, the cell dialog, the objects picker and the SQL Server picker, each of these:

```python
                Window(FormattedTextControl(self._output_hint_text), height=1),
```

becomes, with the method of its own view:

```python
                Window(
                    HintLines(self._output_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
```

- [ ] **Step 4: Run the interface tests**

Run: `python -m unittest tests.test_tui.HintOnScreenTest tests.test_tui.WrapHintTest -v`

Expected: `OK`, 8 tests.

- [ ] **Step 5: Run the whole interface module**

The module takes about five minutes, so run it in the background and poll:

```bash
python -m unittest tests.test_tui
```

Expected: `OK`, 298 tests. A test that pins the height of a pane whose hint now wraps is updated to the new height, and the change is noted in the commit message.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: wrap every hint line so no key is cut off'
```

---

### Task 3: the whole suite and the push

**Files:**
- none.

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 2: Run the whole suite**

The suite takes about five minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips, 977 tests. The suite had 969 tests before this plan; the 8 new ones are added to that.

- [ ] **Step 3: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
