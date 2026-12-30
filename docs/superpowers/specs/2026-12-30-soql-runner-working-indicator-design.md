# A working indicator while data is pulled

**Date:** 2026-12-30
**Status:** approved

## What this adds

A working indicator on the output box while the script is pulling data. The top line of the box reads `Output - <login>    working |`, and the frame turns through `|`, `/`, `-` and `\` while the child is out.

## Why

- A pull can take a while before its first line arrives, and the box then looks like an empty screen.
- The word `running` said the run had started, but nothing moved, so a slow pull could not be told from a stuck one.

## The indicator

- It is drawn on the output box's top line, beside the login, in place of the word `running`.
- It turns one frame every 0.15 seconds, and the screen is redrawn each time it turns, so it moves even while no line arrives.
- It goes as soon as the run ends; the box then shows how the run ended, or nothing.

## Where the code goes

- `soqlrunner/tui.py`:
  - `WORKING_FRAMES` and `WORKING_FRAME_SECONDS`
  - `_working_frame(at)`, which picks the frame for a moment of the clock
  - `_output_name()`, which draws it while the child is running
  - `_drain()`, which redraws when the frame has turned
- `tests/test_tui.py`: `WorkingFrameTest`, and three tests in `RunTest`.

## What is not touched

- The pickers and the background fetches, which already say what they are loading.
- The main status line, which still names the command that is running.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`