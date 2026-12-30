# A working indicator while data is pulled — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The output box shows a turning `working` indicator while the script is pulling data, so a slow pull can be told from a stuck one.

**Architecture:** `tui.py` gains the frames, a pure `_working_frame(at)` that picks one for a moment of the clock, and two uses of it: `_output_name()` draws it while the child runs, and `_drain()` redraws the screen whenever the frame has turned.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-working-indicator-design.md`.
- The indicator turns one frame every 0.15 seconds and the screen is redrawn each time it turns, so it moves even while no line arrives.
- It is drawn in place of the word `running`, and it goes when the run ends.
- The pickers and the background fetches are left as they are.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes in its last step.

---

### Task 1: the frame rule

**Files:**
- Modify: `soqlrunner/tui.py` - `WORKING_FRAMES`, `WORKING_FRAME_SECONDS` and `_working_frame()`
- Test: `tests/test_tui.py` - `WorkingFrameTest`

**Interfaces:**
- Produces: `WORKING_FRAMES = "|/-\\"`, `WORKING_FRAME_SECONDS = 0.15`, `_working_frame(at: float) -> str`.

- [ ] **Step 1: Write the failing tests**

```python
class WorkingFrameTest(unittest.TestCase):
    """The working indicator turns with the clock."""

    def test_the_frame_turns_with_the_clock(self):
        self.assertEqual(_working_frame(0.0), WORKING_FRAMES[0])
        self.assertEqual(_working_frame(WORKING_FRAME_SECONDS), WORKING_FRAMES[1])
        self.assertEqual(
            _working_frame(WORKING_FRAME_SECONDS * len(WORKING_FRAMES)),
            WORKING_FRAMES[0],
        )

    def test_every_moment_shows_a_frame(self):
        for moment in (0.0, 0.01, 1.0, 12.34, 999.9):
            with self.subTest(moment=moment):
                self.assertIn(_working_frame(moment), WORKING_FRAMES)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tui.WorkingFrameTest
```

Expected: the module fails to import, for `WORKING_FRAMES` is not there yet.

- [ ] **Step 3: Write the rule**

```python
# The frames the working indicator turns through while data is being pulled.
WORKING_FRAMES = "|/-\\"
# How long one frame of the working indicator stays on screen.
WORKING_FRAME_SECONDS = 0.15


def _working_frame(at: float) -> str:
    """The frame of the working indicator at a moment of the clock."""
    return WORKING_FRAMES[int(at / WORKING_FRAME_SECONDS) % len(WORKING_FRAMES)]
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tui.WorkingFrameTest
```

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: turn a working indicator while data is pulled"
```

---

### Task 2: draw it, and keep it turning

**Files:**
- Modify: `soqlrunner/tui.py` - `_output_name()` and `_drain()`
- Test: `tests/test_tui.py` - three tests in `RunTest`

**Interfaces:**
- Consumes: `_working_frame`, `WORKING_FRAMES` from Task 1.
- Produces: the word `working` and its frame on the output box's top line, and a redraw whenever the frame has turned.

- [ ] **Step 1: Write the failing tests**

In `RunTest`:

```python
    async def test_the_output_box_says_working_while_the_data_is_pulled(self):
        ...
        self.assertIn("working", tui._output_name())

    async def test_the_output_box_stops_saying_working_when_the_run_ends(self):
        ...
        self.assertNotIn("working", tui._output_name())

    async def test_the_working_indicator_keeps_redrawing_while_it_waits(self):
        # The redraws are counted after the last key, while a run that never
        # ends is still out.
        ...
        self.assertGreaterEqual(len(redraws), 3)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tui.RunTest
```

Expected: the title test fails with `'working' not found in 'Output - ABC-DEV-UAT    running'`, and the redraw test with `0 not greater than or equal to 3`.

- [ ] **Step 3: Draw it and turn it**

In `_output_name()`:

```python
        if self._runner is not None and self._runner.is_running:
            title += f"    working {_working_frame(time.monotonic())}"
```

In `_drain()`, before the loop and at its end:

```python
        shown = _working_frame(time.monotonic())
        while True:
            ...
            await asyncio.sleep(POLL_SECONDS)
            # The working indicator turns while the child is out, so the screen
            # is redrawn even when no line has arrived.
            frame = _working_frame(time.monotonic())
            if frame != shown:
                shown = frame
                self.app.invalidate()
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tui.RunTest
```

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: draw the working indicator on the output box"
```

---

### Task 3: the README, the whole suite and the push

**Files:**
- Modify: `README.md` - the sentence that says the output view is full screen

- [ ] **Step 1: Describe the indicator in the README**

After `The output view is full screen while the script runs.`, add that the top line says `working` and turns through `|`, `/`, `-` and `\`, and that it goes when the run ends.

- [ ] **Step 2: Run the whole suite**

Run in the background, for it takes about ten minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 9 skips. Do not push until it has finished and passed.

- [ ] **Step 3: Commit**

```bash
git add README.md docs/superpowers
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the working indicator"
```

- [ ] **Step 4: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- The frame is a pure function of the clock, so a test can ask for a frame at a chosen moment and the redraw loop only has to notice that it has changed.
- The pickers and the background fetches were left alone: they already say what they are loading.