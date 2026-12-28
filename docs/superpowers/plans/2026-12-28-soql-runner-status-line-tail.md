# Status line tail and copy note Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The quit hint and a new `Could not reach the clipboard` note always fit on a status line, with the status text cut short to make room for them.

**Architecture:** A module-level `_clip_fragments` cuts a list of styled fragments to a width. `Tui._status_tail()` gathers what every status line adds at its end, and `Tui._status_row()` cuts a line's own text to the columns the tail leaves before appending it. The six status functions return their text through `_status_row` instead of appending `_quit_hint()` themselves. `_ctrl_c` records a failed `copy_text` in `_copy_failed`, and `_drop_quit` clears it, so the note lives exactly as long as the quit hint.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`StyleAndTextTuples`, `get_cwidth`), `unittest`.

## Global Constraints

- No new dependencies. `pyodbc` is never imported at module level and no test imports it.
- Files are LF and written with `encoding="utf-8"`; no CR bytes, no `.gitattributes`.
- Tests live under `tests/`, fixtures under the git-ignored `tests/.tmp/`. Never append `2>&1` to a `python -m unittest` command.
- Commit as the repo's author with `-c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com'`; push to `main` with `GITHUB_TOKEN` as an extraheader. No PR, no worktree.
- Conventional single-line commit messages; the checkboxes in this plan stay unticked.
- A copy that cannot reach the system clipboard still puts the text on the app's own clipboard. The quit pair, the selection staying where it is, and Ctrl+Q do not change.

---

### Task 1: the row and the tail

**Files:**
- Modify: `soqlrunner/tui.py` - add `_clip_fragments` after `_clip` (about line 344); add `_status_tail` and `_status_row` beside `_quit_hint` (about line 884); change the six status functions
- Test: `tests/test_tui.py` - new `ClipFragmentsTest` and `StatusTailTest` classes

**Interfaces:**
- Consumes: `_clip` (existing), `get_cwidth` and `StyleAndTextTuples` (already imported in `tui.py`), `Tui._quit_hint()`
- Produces: `_clip_fragments(fragments: StyleAndTextTuples, width: int) -> StyleAndTextTuples`; `Tui._status_tail() -> StyleAndTextTuples`; `Tui._status_row(fragments: StyleAndTextTuples) -> StyleAndTextTuples`

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add `_clip_fragments` to the import from `soqlrunner.tui`:

```python
from soqlrunner.tui import Tui, _clip_fragments, _wrap_hint, ask_config_action
```

Add these two classes after `CopyAndQuitKeysTest`:

```python
class ClipFragmentsTest(unittest.TestCase):
    """The row cutter keeps whole fragments and marks a cut with an ellipsis."""

    def test_a_row_that_fits_is_untouched(self):
        self.assertEqual(
            _clip_fragments([("", "ab"), ("x", "cd")], 4), [("", "ab"), ("x", "cd")]
        )

    def test_a_cut_is_marked_with_an_ellipsis(self):
        self.assertEqual(
            _clip_fragments([("", "abcdefgh")], 6), [("", "abc"), ("", "...")]
        )

    def test_a_row_too_narrow_for_an_ellipsis_is_just_cut(self):
        self.assertEqual(_clip_fragments([("", "abcdefgh")], 2), [("", "ab")])

    def test_a_wide_character_is_never_cut_in_half(self):
        self.assertEqual(_clip_fragments([("", "漢字")], 3), [("", "漢")])


class StatusTailTest(TuiTestCase):
    """The status line keeps its tail: nothing pushes the hint off the end."""

    async def main_tui(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive([ENTER, ENTER], settings=settings, history=history)

    async def test_the_hint_survives_a_status_line_too_long_for_it(self):
        tui = await self.main_tui()
        tui._status = "Will run: " + "x" * 100
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=40)
        ):
            row = row_text(tui._status_text())

        self.assertTrue(row.endswith("   Ctrl+C again to quit"))
        self.assertIn("...", row)
        self.assertEqual(len(row), 40)

    async def test_the_tail_is_cut_when_the_row_cannot_hold_it(self):
        tui = await self.main_tui()
        tui._status = "Will run: " + "x" * 100
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=10)
        ):
            row = row_text(tui._status_text())

        self.assertEqual(row, "   Ctrl...")

    async def test_a_row_with_no_tail_is_left_alone(self):
        tui = await self.main_tui()
        tui._status = "Will run: " + "x" * 100

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=40)
        ):
            row = row_text(tui._status_text())

        self.assertEqual(row, " Will run: " + "x" * 100)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ClipFragmentsTest tests.test_tui.StatusTailTest`

Expected: `ImportError` for `_clip_fragments` at import time, or failures showing the row is not cut and the tail is missing.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add this after `_clip`:

```python
def _clip_fragments(
    fragments: StyleAndTextTuples, width: int
) -> StyleAndTextTuples:
    """A row of styled fragments no wider than the pane, cut with an ellipsis."""
    total = sum(get_cwidth(text) for _style, text in fragments)
    if total <= width:
        return list(fragments)
    ellipsis = "..." if width > 3 else ""
    room = max(width - len(ellipsis), 0)
    kept: StyleAndTextTuples = []
    used = 0
    for style, text in fragments:
        if used >= room:
            break
        size = get_cwidth(text)
        if used + size <= room:
            kept.append((style, text))
            used += size
            continue
        piece = ""
        for character in text:
            character_width = get_cwidth(character)
            if used + character_width > room:
                break
            piece += character
            used += character_width
        if piece:
            kept.append((style, piece))
        break
    if ellipsis:
        kept.append((kept[-1][0] if kept else "", ellipsis))
    return kept
```

Beside `_quit_hint`, add:

```python
    def _status_tail(self) -> StyleAndTextTuples:
        """What every status line adds at its end."""
        return self._quit_hint()

    def _status_row(self, fragments: StyleAndTextTuples) -> StyleAndTextTuples:
        """A status line: its own text cut short to leave room for the tail."""
        tail = self._status_tail()
        if not tail:
            return fragments
        width = self.app.output.get_size().columns
        tail_width = sum(get_cwidth(text) for _style, text in tail)
        if tail_width >= width:
            return _clip_fragments(tail, width)
        return [*_clip_fragments(fragments, width - tail_width), *tail]
```

Then send the six status functions through `_status_row` and drop their `*self._quit_hint()`:

```python
    def _status_text(self) -> StyleAndTextTuples:
        if self._message:
            return self._status_row([("class:status.warn", " " + self._message)])
        return self._status_row([("", " " + self._status)])
```

```python
        return self._status_row([("", " " + parts)])
```

in `_search_line_text`, and:

```python
    def _cell_legend_text(self) -> StyleAndTextTuples:
        """What the marks in the value mean."""
        return self._status_row(
            [
                (SPACE, "   "),
                ("class:hint", " space or tab   "),
                (NON_ASCII, " é "),
                ("class:hint", " non-ASCII"),
            ]
        )
```

```python
        return self._status_row([("", " " + "   ".join(parts))])
```

in `_fields_status_text` and in `_objects_status_text`, and:

```python
    def _sql_status_text(self) -> StyleAndTextTuples:
        return self._status_row([("", " " + self._sql_message)])
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ClipFragmentsTest tests.test_tui.StatusTailTest tests.test_tui.CopyAndQuitKeysTest`

Expected: PASS, including the existing hint tests, which still find `Ctrl+C again to quit` in the six status functions.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: keep the quit hint on a status line that is too long for it'
```

---

### Task 2: the copy note

**Files:**
- Modify: `soqlrunner/tui.py` - `__init__` beside `_quit_armed` (about line 743), `_ctrl_c` (about line 1674), `_drop_quit` (about line 1686), `_status_tail`
- Test: `tests/test_tui.py` - new `CopyFailureNoteTest` class

**Interfaces:**
- Consumes: `Tui._status_tail()`, `Tui._status_row()` from Task 1; `copy_text` from `soqlrunner.desktop`
- Produces: `Tui._copy_failed: bool`, set by `_ctrl_c` and cleared by `_drop_quit`

- [ ] **Step 1: Write the failing tests**

Add this class after `StatusTailTest` in `tests/test_tui.py`:

```python
class CopyFailureNoteTest(TuiTestCase):
    """A copy that cannot reach the system clipboard says so in the status line."""

    QUERY = "SELECT Id FROM Account"

    async def editor_tui(self, chunks, settle=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.QUERY)
        return await self.drive(
            [ENTER, ENTER, *chunks], settings=settings, history=history, settle=settle
        )

    async def test_a_copy_that_cannot_reach_the_clipboard_says_so(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        row = row_text(tui._status_text())
        self.assertIn("Could not reach the clipboard", row)
        self.assertIn("Ctrl+C again to quit", row)
        # The app's own clipboard still holds the text.
        self.assertEqual(tui.app.clipboard.get_data().text, "unt")

    async def test_the_note_is_gone_once_another_key_is_pressed(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C, "x"])

        self.assertNotIn(
            "Could not reach the clipboard", row_text(tui._status_text())
        )

    async def test_the_note_runs_out_with_the_quit_hint(self):
        with mock.patch("soqlrunner.tui.QUIT_ARM_SECONDS", 0.1), mock.patch(
            "soqlrunner.tui.copy_text", return_value=False
        ):
            tui = await self.editor_tui(
                [S_LEFT, S_LEFT, S_LEFT, CTRL_C], settle=0.8
            )

        self.assertNotIn(
            "Could not reach the clipboard", row_text(tui._status_text())
        )

    async def test_no_note_when_nothing_is_selected(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False) as copy:
            tui = await self.editor_tui([CTRL_C])

        copy.assert_not_called()
        self.assertNotIn(
            "Could not reach the clipboard", row_text(tui._status_text())
        )

    async def test_no_note_when_the_copy_reached_the_clipboard(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        self.assertNotIn(
            "Could not reach the clipboard", row_text(tui._status_text())
        )

    async def test_every_status_line_carries_the_note(self):
        tui = await self.editor_tui([])
        tui._quit_armed = True
        tui._copy_failed = True

        for line in (
            tui._status_text(),
            tui._search_line_text(),
            tui._fields_status_text(),
            tui._cell_legend_text(),
            tui._objects_status_text(),
            tui._sql_status_text(),
        ):
            self.assertIn("Could not reach the clipboard", row_text(line))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.CopyFailureNoteTest`

Expected: FAIL - `AttributeError: 'Tui' object has no attribute '_copy_failed'` in the last test, and `Could not reach the clipboard` missing from the row in the others.

- [ ] **Step 3: Write the implementation**

In `Tui.__init__`, beside the quit state:

```python
        self._quit_armed = False
        self._quit_timer = None
        self._ctrl_c_handled = False
        self._copy_failed = False
```

In `_ctrl_c`:

```python
    def _ctrl_c(self, event) -> None:
        """Ctrl+C: copy what is selected, or quit when one press is armed."""
        if self._quit_armed:
            self.quit()
            return
        text = self._selected_text()
        if text:
            event.app.clipboard.set_data(ClipboardData(text))
            self._copy_failed = not copy_text(text)
        self._ctrl_c_handled = True
        self._arm_quit()
```

In `_drop_quit`:

```python
    def _drop_quit(self) -> None:
        """Forget the armed quit, so the next Ctrl+C starts over."""
        if self._quit_timer is not None:
            self._quit_timer.cancel()
            self._quit_timer = None
        self._copy_failed = False
        if not self._quit_armed:
            return
        self._quit_armed = False
        self.app.invalidate()
```

In `_status_tail`:

```python
    def _status_tail(self) -> StyleAndTextTuples:
        """What every status line adds at its end: a failed copy, then the hint."""
        tail: StyleAndTextTuples = []
        if self._copy_failed:
            tail.append(("class:status.warn", "   Could not reach the clipboard"))
        tail.extend(self._quit_hint())
        return tail
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.CopyFailureNoteTest tests.test_tui.StatusTailTest tests.test_tui.CopyAndQuitKeysTest`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: say so when a copy cannot reach the clipboard'
```

---

### Task 3: the docs, the whole suite, and the push

**Files:**
- Modify: `README.md` - the paragraph on Ctrl+C (about line 186)
- Modify: `docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md` - the line saying a failed copy is silent (line 19)

**Interfaces:**
- Consumes: nothing from the other tasks; the behaviour described is what Tasks 1 and 2 built.
- Produces: nothing other tasks use.

- [ ] **Step 1: Say it in the README**

In the paragraph that ends `...and a second press within three seconds, with no other key in between, leaves the tool.`, add this sentence after it:

```markdown
If the clipboard cannot be reached, the status line says `Could not reach the clipboard` for as long as it shows `Ctrl+C again to quit`, and the text is still on the app's own clipboard.
```

- [ ] **Step 2: Amend the copy-and-quit design**

Replace line 19 of `docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md`:

```markdown
- A copy that cannot reach the system clipboard is silent: the app's own clipboard still holds the text, so it can still be pasted inside the app.
```

with:

```markdown
- A copy that cannot reach the system clipboard says `Could not reach the clipboard` in the status line for as long as the quit hint shows; the app's own clipboard still holds the text, so it can still be pasted inside the app. (Amended 2026-12-28: this used to be silent. See `2026-12-28-soql-runner-status-line-tail-design.md`.)
```

- [ ] **Step 3: Check the line endings and run the whole suite**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md
python -m unittest discover -s tests -t .
```

Expected: no CR bytes, and the whole suite reports OK.

- [ ] **Step 4: Commit and push**

```bash
git add README.md docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the copy note and the status line tail'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.
