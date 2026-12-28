# Ctrl+C copies the selection; twice in a row quits — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+C copies the text selected in the focused text box to the Windows clipboard and the app's own clipboard, and two Ctrl+C presses in a row still quit.

**Architecture:** `soqlrunner/desktop.py` gains `copy_text`, a small platform helper that puts text on the system clipboard and never raises. `soqlrunner/tui.py` replaces the `c-c` binding with `_ctrl_c`, which copies, arms the quit and quits on the second press; the arm is dropped by the key processor's `after_key_press` event or by a timer, and six status-line functions append the hint while it is armed.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`, `ctypes` (standard library). No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root. Never append `2>&1` to a `python -m unittest` command.
- `copy_text` never raises; it returns whether the text reached the system clipboard.
- The selection stays highlighted after a copy and the cursor does not move.
- Mouse support stays off, every other key keeps its meaning, and the configuration-problem screen is untouched.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `tests.test_tui` and the whole suite take about five minutes. Run them in the background and poll; the wait loop is `for i in $(seq 1 50); do pgrep -f 'unittest discover -s tests' >/dev/null || break; sleep 5; done`.

---

### Task 1: the system clipboard

**Files:**
- Modify: `soqlrunner/desktop.py`
- Test: `tests/test_desktop.py` (new)

**Interfaces:**
- Consumes: `sys`, `subprocess`, `os` and `Path`, already imported in `soqlrunner/desktop.py`.
- Produces:
  - `copy_text(text: str) -> bool` in `soqlrunner/desktop.py` — puts the text on the system clipboard and returns whether it got there; never raises.
  - `_copy_windows(text: str, libraries=None) -> bool`, `_copy_command(argv: list[str], text: str) -> bool` and `_windows_libraries()` in the same module. `_copy_windows` takes the `(user32, kernel32, ctypes)` triple as an argument so a test can hand it fakes.
  - Task 2 imports `copy_text` into `soqlrunner/tui.py`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_desktop.py` with this content:

```python
"""Tests for the desktop helpers: the system clipboard."""

import unittest
from unittest import mock

from soqlrunner import desktop


class FakeLibrary:
    """A stand-in for one of the Windows DLLs, recording the calls made on it."""

    def __init__(self, results=None):
        self.calls = []
        self.results = results or {}

    def __getattr__(self, function):
        def call(*args):
            self.calls.append((function, args))
            return self.results.get(function, 1)

        return call

    def names(self):
        return [name for name, _args in self.calls]


class FakeCtypes:
    """The three pieces of ctypes the clipboard uses, recording the copy."""

    c_wchar = object()
    copied = None

    @staticmethod
    def sizeof(_kind):
        return 2

    @staticmethod
    def c_wchar_p(text):
        return text

    @staticmethod
    def memmove(target, source, size):
        FakeCtypes.copied = (target, source, size)


class CopyTextTest(unittest.TestCase):
    def libraries(self, user32=None, kernel32=None):
        return (
            user32 if user32 is not None else FakeLibrary(),
            kernel32 if kernel32 is not None else FakeLibrary(
                {"GlobalAlloc": 4242, "GlobalLock": 777}
            ),
            FakeCtypes(),
        )

    def test_windows_opens_empties_fills_and_closes_the_clipboard(self):
        user32, kernel32, ctypes_module = self.libraries()

        self.assertTrue(desktop._copy_windows("héllo", (user32, kernel32, ctypes_module)))

        self.assertEqual(
            user32.names(),
            ["OpenClipboard", "EmptyClipboard", "SetClipboardData", "CloseClipboard"],
        )
        self.assertEqual(
            kernel32.names(), ["GlobalAlloc", "GlobalLock", "GlobalUnlock"]
        )
        # CF_UNICODETEXT is 13, and the block the clipboard now owns is the one
        # that was filled.
        self.assertEqual(user32.calls[2][1], (13, 4242))
        self.assertEqual(
            FakeCtypes.copied, (777, "héllo\0", len("héllo\0") * 2)
        )

    def test_windows_leaves_a_clipboard_it_could_not_open_alone(self):
        user32 = FakeLibrary({"OpenClipboard": 0})
        kernel32 = FakeLibrary()

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertEqual(user32.names(), ["OpenClipboard"])
        self.assertEqual(kernel32.names(), [])

    def test_windows_frees_a_block_it_could_not_lock(self):
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 0})

        self.assertFalse(
            desktop._copy_windows("x", self.libraries(kernel32=kernel32))
        )

        self.assertIn(("GlobalFree", (4242,)), kernel32.calls)
        self.assertNotIn("SetClipboardData", self.libraries()[0].names())

    def test_windows_frees_a_block_the_clipboard_refused(self):
        user32 = FakeLibrary({"SetClipboardData": 0})
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 777})

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertIn(("GlobalFree", (4242,)), kernel32.calls)
        self.assertIn("CloseClipboard", user32.names())

    def test_windows_frees_a_block_it_could_not_allocate(self):
        kernel32 = FakeLibrary({"GlobalAlloc": 0})
        user32 = FakeLibrary()

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertEqual(kernel32.names(), ["GlobalAlloc"])
        self.assertIn("CloseClipboard", user32.names())

    def test_copy_text_takes_the_windows_path_on_windows(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), mock.patch.object(
            desktop, "_copy_windows", return_value=True
        ) as windows:
            self.assertTrue(desktop.copy_text("x"))

        windows.assert_called_once_with("x")

    def test_copy_text_hands_the_text_to_pbcopy_on_macos(self):
        with mock.patch.object(desktop.sys, "platform", "darwin"), mock.patch.object(
            desktop.subprocess, "run"
        ) as run:
            self.assertTrue(desktop.copy_text("héllo"))

        self.assertEqual(run.call_args.args[0], ["pbcopy"])
        self.assertEqual(run.call_args.kwargs["input"], "héllo".encode("utf-8"))

    def test_copy_text_tries_xclip_and_then_xsel_elsewhere(self):
        with mock.patch.object(desktop.sys, "platform", "linux"), mock.patch.object(
            desktop.subprocess, "run", side_effect=FileNotFoundError
        ) as run:
            self.assertFalse(desktop.copy_text("x"))

        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [
                ["xclip", "-selection", "clipboard"],
                ["xsel", "--clipboard", "--input"],
            ],
        )

    def test_copy_text_survives_whatever_the_platform_path_raises(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), mock.patch.object(
            desktop, "_copy_windows", side_effect=RuntimeError("boom")
        ):
            self.assertFalse(desktop.copy_text("x"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_desktop`

Expected: ERROR — `AttributeError: module 'soqlrunner.desktop' has no attribute '_copy_windows'`.

- [ ] **Step 3: Write the implementation**

Append this to `soqlrunner/desktop.py`, after `open_folder`:

```python
def copy_text(text: str) -> bool:
    """Put text on the system clipboard and say whether it got there.

    Never raises: a clipboard the app cannot reach is not worth an error, and
    the caller keeps its own copy of the text either way.
    """
    try:
        if sys.platform.startswith("win"):
            return _copy_windows(text)
        if sys.platform == "darwin":
            return _copy_command(["pbcopy"], text)
        return _copy_command(
            ["xclip", "-selection", "clipboard"], text
        ) or _copy_command(["xsel", "--clipboard", "--input"], text)
    except Exception:
        return False


def _copy_command(argv: list[str], text: str) -> bool:
    """Hand the text to a command that takes it on its standard input."""
    try:
        subprocess.run(
            argv,
            input=text.encode("utf-8"),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def _windows_libraries():
    """The pieces of ctypes the Windows clipboard needs."""
    import ctypes

    return ctypes.windll.user32, ctypes.windll.kernel32, ctypes


def _copy_windows(text: str, libraries=None) -> bool:
    """Put the text on the Windows clipboard as CF_UNICODETEXT.

    `libraries` is the `(user32, kernel32, ctypes)` triple the caller wants
    used, so a test can hand over fakes; the real ones are loaded when it is
    left out.
    """
    user32, kernel32, ctypes = (
        libraries if libraries is not None else _windows_libraries()
    )
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        data = text + "\0"
        size = len(data) * ctypes.sizeof(ctypes.c_wchar)
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        lock = kernel32.GlobalLock(handle)
        if not lock:
            kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(lock, ctypes.c_wchar_p(data), size)
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            # The clipboard never took the block, so it is still ours to free.
            kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        user32.CloseClipboard()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_desktop`

Expected: PASS, 10 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/desktop.py tests/test_desktop.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: put copied text on the system clipboard'
```

---

### Task 2: Ctrl+C copies, then arms, then quits

**Files:**
- Modify: `soqlrunner/tui.py` — the imports, `QUIT_ARM_SECONDS`, the state in `__init__`, the `c-c` binding, and four new methods
- Test: `tests/test_tui.py` — new `CopyAndQuitKeysTest`

**Interfaces:**
- Consumes: `copy_text` from `soqlrunner/desktop.py` (Task 1), `ClipboardData` from `prompt_toolkit.clipboard`, `self.app.key_processor.after_key_press`, `self.app.layout.current_control`, `self.quit()`.
- Produces:
  - `Tui._ctrl_c(event)` — the `c-c` binding.
  - `Tui._selected_text() -> str` — what is selected in the focused text box.
  - `Tui._arm_quit()`, `Tui._drop_quit()` and `Tui._after_key_press(_sender)`.
  - `Tui._quit_armed: bool`, `Tui._quit_timer`, `Tui._ctrl_c_handled: bool` and the module constant `QUIT_ARM_SECONDS`. Task 3 reads `_quit_armed`.

- [ ] **Step 1: Write the failing tests**

Add these constants next to the other key constants at the top of `tests/test_tui.py`:

```python
CTRL_C = "\x03"
S_LEFT = "\x1b[1;2D"
S_RIGHT = "\x1b[1;2C"
```

Append this class to the end of `tests/test_tui.py`:

```python
class CopyAndQuitKeysTest(TuiTestCase):
    """Ctrl+C copies what is selected; two in a row quit."""

    QUERY = "SELECT Id FROM Account"

    def hanging(self):
        return self.factory(lambda: HangingRunner())

    async def editor_tui(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.QUERY)
        return await self.drive([ENTER, ENTER, *chunks], settings=settings, history=history)

    async def output_tui(self, chunks, runner_factory=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=runner_factory
            if runner_factory is not None
            else self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

    async def test_ctrl_c_copies_the_selection_in_the_editor(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        # The cursor sits at the end of the query, so three Shift+Lefts take
        # the last three characters.
        self.assertEqual(tui.app.clipboard.get_data().text, "unt")
        copy.assert_called_once_with("unt")

    async def test_the_selection_stays_after_the_copy(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.editor.buffer.document.selection_range(), (19, 22))

    async def test_ctrl_c_copies_the_selection_in_a_filter_box(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.drive(["abc", S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "bc")
        copy.assert_called_once_with("bc")

    async def test_ctrl_c_copies_the_selection_in_the_find_line(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.output_tui(["one", S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "ne")
        copy.assert_called_once_with("ne")

    async def test_ctrl_c_with_nothing_selected_copies_nothing(self):
        with mock.patch("soqlrunner.tui.copy_text") as copy:
            tui = await self.editor_tui([CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "")
        copy.assert_not_called()

    async def test_one_ctrl_c_does_not_quit(self):
        tui = await self.output_tui([CTRL_C, "x"], runner_factory=self.hanging())

        # The script is still running, and the key after Ctrl+C was acted on.
        self.assertEqual(self.runners[0].stop_calls, 0)
        self.assertEqual(tui.view, "output")

    async def test_two_ctrl_c_in_a_row_quit(self):
        await self.output_tui([CTRL_C, CTRL_C], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 1)

    async def test_a_key_between_the_two_presses_stops_the_quit(self):
        await self.output_tui([CTRL_C, "x", CTRL_C], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 0)

    async def test_the_armed_quit_runs_out(self):
        with mock.patch("soqlrunner.tui.QUIT_ARM_SECONDS", 0.1):
            tui = await self.drive([CTRL_C], settle=0.8)

        self.assertFalse(tui._quit_armed)

    async def test_ctrl_q_still_quits_at_once(self):
        await self.output_tui([CTRL_Q], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.CopyAndQuitKeysTest`

Expected: FAIL and ERROR — `test_ctrl_c_copies_the_selection_in_the_editor` gets `""` instead of `"unt"`, and `test_two_ctrl_c_in_a_row_quit` and `test_ctrl_q_still_quits_at_once` fail because a single Ctrl+C already quits, so the application is gone before the second press.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, change the desktop import and add the clipboard import:

```python
from prompt_toolkit.application import Application
from prompt_toolkit.clipboard import ClipboardData
from prompt_toolkit.filters import Condition
```

```python
from .desktop import copy_text, open_folder
```

Add the constant next to `POLL_SECONDS`:

```python
POLL_SECONDS = 0.05
# How long one Ctrl+C keeps the quit armed, unless another key comes first.
QUIT_ARM_SECONDS = 3
```

Add the state and the hook right after the two `self.app.timeoutlen` / `self.app.ttimeoutlen` lines:

```python
        # A single Ctrl+C copies and arms the quit; a second one in a row
        # quits. The arm is dropped by any other key, or by the timer.
        self._quit_armed = False
        self._quit_timer = None
        self._ctrl_c_handled = False
        self.app.key_processor.after_key_press += self._after_key_press
```

Insert these methods immediately before `    def quit(self) -> None:`:

```python
    def _selected_text(self) -> str:
        """What is selected in the text box that has the focus."""
        buffer = getattr(self.app.layout.current_control, "buffer", None)
        if buffer is None or buffer.selection_state is None:
            return ""
        start, end = buffer.document.selection_range()
        return buffer.text[start:end] if end > start else ""

    def _ctrl_c(self, event) -> None:
        """Ctrl+C: copy what is selected, or quit when one press is armed."""
        if self._quit_armed:
            self.quit()
            return
        text = self._selected_text()
        if text:
            event.app.clipboard.set_data(ClipboardData(text))
            copy_text(text)
        self._ctrl_c_handled = True
        self._arm_quit()

    def _arm_quit(self) -> None:
        """Make the next Ctrl+C quit, unless another key or the timer drops it."""
        self._quit_armed = True
        self._quit_timer = asyncio.get_running_loop().call_later(
            QUIT_ARM_SECONDS, self._drop_quit
        )

    def _drop_quit(self) -> None:
        """Forget the armed quit, so the next Ctrl+C starts over."""
        if self._quit_timer is not None:
            self._quit_timer.cancel()
            self._quit_timer = None
        if not self._quit_armed:
            return
        self._quit_armed = False
        self.app.invalidate()

    def _after_key_press(self, _sender) -> None:
        """Any key but Ctrl+C drops the armed quit."""
        if self._ctrl_c_handled:
            self._ctrl_c_handled = False
            return
        if self._quit_armed:
            self._drop_quit()
```

Replace the quit binding:

```python
        @bindings.add("c-q")
        @bindings.add("c-c")
        def _quit(event):
            self.quit()
```

with:

```python
        @bindings.add("c-q")
        def _quit(event):
            self.quit()

        @bindings.add("c-c")
        def _copy_or_quit(event):
            self._ctrl_c(event)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.CopyAndQuitKeysTest`

Expected: PASS, 10 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: copy with Ctrl+C and quit on a second press'
```

---

### Task 3: the hint in every status line

**Files:**
- Modify: `soqlrunner/tui.py` — `_quit_hint` and six status-line functions
- Test: `tests/test_tui.py` — three tests appended to `CopyAndQuitKeysTest`

**Interfaces:**
- Consumes: `self._quit_armed` and `self._ctrl_c` from Task 2.
- Produces: `Tui._quit_hint() -> StyleAndTextTuples`, appended by `_status_text`, `_search_line_text`, `_fields_status_text`, `_cell_legend_text`, `_objects_status_text` and `_sql_status_text`.

- [ ] **Step 1: Write the failing tests**

Append these three tests to `CopyAndQuitKeysTest` in `tests/test_tui.py`:

```python
    async def test_the_hint_says_a_second_ctrl_c_quits(self):
        tui = await self.drive([CTRL_C])

        self.assertIn("Ctrl+C again to quit", row_text(tui._status_text()))

    async def test_the_hint_is_gone_once_another_key_is_pressed(self):
        tui = await self.drive([CTRL_C, "a"])

        self.assertNotIn("Ctrl+C again to quit", row_text(tui._status_text()))

    async def test_every_status_line_carries_the_hint(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )
        # The picker is open and the quit is armed by the key, so the hint is
        # the one the fields picker shows.
        self.assertIn("Ctrl+C again to quit", row_text(tui._fields_status_text()))

        tui = await self.drive([])
        tui._quit_armed = True
        for line in (
            tui._status_text(),
            tui._search_line_text(),
            tui._fields_status_text(),
            tui._cell_legend_text(),
            tui._objects_status_text(),
            tui._sql_status_text(),
        ):
            self.assertIn("Ctrl+C again to quit", row_text(line))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.CopyAndQuitKeysTest`

Expected: FAIL on the three new tests — the status lines carry no hint.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, insert this method immediately before `    def _status_text(self) -> StyleAndTextTuples:`:

```python
    def _quit_hint(self) -> StyleAndTextTuples:
        """What a status line adds while one more Ctrl+C would quit."""
        if not self._quit_armed:
            return []
        return [("class:status.warn", "   Ctrl+C again to quit")]
```

Then make each of the six status lines end with it. Replace `_status_text` with:

```python
    def _status_text(self) -> StyleAndTextTuples:
        if self._message:
            return [("class:status.warn", " " + self._message), *self._quit_hint()]
        return [("", " " + self._status), *self._quit_hint()]
```

In `_search_line_text`, replace the last line:

```python
        return [("", " " + parts)]
```

with:

```python
        return [("", " " + parts), *self._quit_hint()]
```

In `_fields_status_text`, replace the last line:

```python
        return [("", " " + "   ".join(parts))]
```

with:

```python
        return [("", " " + "   ".join(parts)), *self._quit_hint()]
```

In `_objects_status_text`, make the same replacement — its last line is the same `        return [("", " " + "   ".join(parts))]`, so give the edit the surrounding context of that method.

In `_cell_legend_text`, replace:

```python
            ("class:hint", " non-ASCII"),
        ]
```

with:

```python
            ("class:hint", " non-ASCII"),
            *self._quit_hint(),
        ]
```

In `_sql_status_text`, replace:

```python
    def _sql_status_text(self) -> StyleAndTextTuples:
        return [("", " " + self._sql_message)]
```

with:

```python
    def _sql_status_text(self) -> StyleAndTextTuples:
        return [("", " " + self._sql_message), *self._quit_hint()]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.CopyAndQuitKeysTest`

Expected: PASS, 13 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: say when a second Ctrl+C will quit'
```

---

### Task 4: the README, the whole suite, the push

**Files:**
- Modify: `README.md` — the key table in `## Using it` and a new paragraph under it

**Interfaces:**
- Consumes: the feature as Tasks 1 to 3 left it.
- Produces: nothing other code reads.

- [ ] **Step 1: Describe the keys**

In `README.md`, replace this row of the key table in `## Using it`:

```
| Ctrl+Q or Ctrl+C | anywhere | quits |
```

with:

```
| Ctrl+Q | anywhere | quits |
| Ctrl+C | any text box | copies the selected text to the clipboard; twice in a row quits |
```

- [ ] **Step 2: Describe selecting and copying**

In `README.md`, in `## Using it`, after the paragraph that starts `A filter matches when the letters you typed appear in order`, add:

```
Shift with the arrows, Ctrl+Shift with the arrows, or Ctrl+Space and then
movement selects text in any box — the login and history filters, the query
editor, the Find line, and the filters of the field picker, the objects picker
and the SQL Server view. Ctrl+C copies what is selected to the Windows
clipboard and to the app's own, so Ctrl+V and Ctrl+Y paste it back inside the
app, and the selection stays where it is. A single Ctrl+C no longer quits: it
says `Ctrl+C again to quit` in the status line, and a second press within
three seconds, with no other key in between, leaves the tool.
```

- [ ] **Step 3: Run the whole suite**

Run in the background: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips, no failures and no errors.

- [ ] **Step 4: Check the line endings**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/desktop.py soqlrunner/tui.py tests/test_desktop.py tests/test_tui.py README.md docs/superpowers/plans/2026-12-28-soql-runner-copy-and-quit.md docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe Ctrl+C copying and the double-press quit'
```

- [ ] **Step 6: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

---

## Self-review

- **Spec coverage.** The copy to both clipboards, the selection kept, the empty selection copying nothing, the silent failure when the system clipboard cannot be reached, the first press arming, the second press quitting, any other key or three seconds dropping the arm, Ctrl+Q untouched and the hint in all six status lines each have a test in Task 1, 2 or 3. The configuration-problem screen and mouse support are left alone, as the spec says.
- **Placeholders.** None: every step carries the test code, the implementation code or the command to run.
- **Type consistency.** `copy_text(text: str) -> bool` is what Task 2 imports and what the tests patch as `soqlrunner.tui.copy_text`. `_copy_windows` takes the `(user32, kernel32, ctypes)` triple that Task 1's tests build. `_quit_armed` is written by Task 2 and read by Task 3's `_quit_hint`.