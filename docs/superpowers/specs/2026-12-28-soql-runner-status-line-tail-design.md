# The status line keeps its tail; a failed copy says so

**Date:** 2026-12-28
**Status:** approved

## What this adds

1. The quit hint is never pushed off the end of a status line: the status text is cut short to make room for it.
2. When Ctrl+C cannot reach the system clipboard, the status line says `Could not reach the clipboard` for as long as the quit hint is showing.

## Why

- Every status line is a one-row window, so text past the right edge is cut. The quit hint is appended last, so a long `Will run: ...` line in the main view, or the long flag and match summary in the output view's Find line, hides it.
- A copy that cannot reach the system clipboard is silent today, so a failed copy cannot be told from one that worked.

## The tail

- `_status_tail()` returns the copy note, when one is showing, followed by the quit hint. Both are in `class:status.warn`. With neither showing it returns nothing.
- The six status lines - the main view, the output view's Find line, the fields picker, the cell dialog's legend, the objects picker and the SQL Server view - no longer append `_quit_hint()` themselves. Each returns its own text through `_status_row(...)`, which appends the tail.

## The row

- `_status_row(fragments)` measures the tail and, when there is one, cuts the fragments it is given to the columns the tail leaves, then appends the tail. A cut is marked with `...`, the way `_clip` does it.
- The tail is never cut to make room for the status text. When the row cannot hold the tail either, the tail is cut the same way and the status text is left out.
- With no tail showing, the row is drawn exactly as it is today, so nothing that is not armed changes.
- The width is the output's column count at the moment the row is drawn, so a resize is picked up. Every status row spans the full width today, being a direct child of its view's stack.

## The copy note

- `_ctrl_c` copies, and when `copy_text` returns `False` for a real selection it sets `_copy_failed`. Nothing is set when nothing was selected, or when the copy succeeded.
- `_drop_quit` clears `_copy_failed`, so the note lasts exactly as long as the armed quit: until the next key, or three seconds, whichever comes first.
- The text still goes to the app's own clipboard, so Ctrl+Y still pastes it inside the app. Nothing else about Ctrl+C changes: the quit pair, the selection staying where it is, and Ctrl+Q are untouched.

## Where the code goes

- `soqlrunner/tui.py`:
  - a module-level `_clip_fragments(fragments, width)` beside `_clip`, which cuts a list of styled fragments to a width and marks the cut with `...`
  - `Tui._status_tail()` and `Tui._status_row(fragments)`, the second built on the first and on `_clip_fragments`
  - `_ctrl_c` and `_drop_quit` gain the `_copy_failed` flag
  - the six status functions return their own text through `_status_row`
- `tests/test_tui.py` - the new tests.
- `README.md` - one sentence saying the status line says so when the clipboard cannot be reached.
- `docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md` - the line saying a copy that cannot reach the system clipboard is silent is amended when the build lands.

## Tests

- **The hint survives:** with an output narrower than the status text, the row still ends with the whole quit hint, and the status text ends with `...`.
- **The tail wins:** the status text is never wider than the row, and the tail is never cut while there is status text to cut.
- **No tail, no change:** with nothing armed, the row is the status text alone.
- **The note:** a copy whose `copy_text` returns `False` puts `Could not reach the clipboard` in the row of every view; the note is gone after the next key and after the three seconds; there is no note when nothing is selected, or when `copy_text` returns `True`; the app's own clipboard still holds the text.
- **Nothing else moves:** the quit pair, Ctrl+Q and the app's clipboard behave as before.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`
- `docs/superpowers/specs/2026-12-28-soql-runner-copy-and-quit-design.md` (amended)
