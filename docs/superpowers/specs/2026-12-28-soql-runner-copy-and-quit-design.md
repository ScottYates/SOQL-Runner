# Ctrl+C copies the selection; twice in a row quits

**Date:** 2026-12-28
**Status:** approved

## What this adds

1. Ctrl+C copies the text selected in the text box that has the focus, to the Windows clipboard and to the app's own clipboard.
2. Ctrl+C twice in a row still quits. A single press no longer quits; it arms the quit and says so.
3. This works in every text box: the login filter, the history filter, the SOQL editor, the output Find line, the fields filter, the objects filter, and the SQL Server filter and name box.

## Copying

- The selection is the one prompt_toolkit already keeps on the focused text box. Making a selection does not change: Shift with the arrows, Ctrl+Shift with the arrows, or Ctrl+Space and then movement.
- The text copied is exactly what is selected, from the start of the selection to its end, with no line ending added and none removed.
- It goes to two places: `event.app.clipboard`, so Ctrl+V and Ctrl+Y paste it back inside the app, and the system clipboard through `copy_text` in `soqlrunner/desktop.py`.
- The selection stays highlighted and the cursor does not move, the way Windows does it.
- With nothing selected — no selection at all, or an empty one — nothing is copied and neither clipboard changes.
- A copy that cannot reach the system clipboard says `Could not reach the clipboard` in the status line for as long as the quit hint shows; the app's own clipboard still holds the text, so it can still be pasted inside the app. (Amended 2026-12-28: this used to be silent. See `2026-12-28-soql-runner-status-line-tail-design.md`.)

## The quit pair

- Every Ctrl+C counts as a press, whether it copied or not.
- The first press copies what is selected, arms the quit, and shows the hint.
- The second press in a row quits, exactly as a single Ctrl+C does today: the run, the schema tool and the objects tool are stopped, the column widths are written, and the application exits.
- The arm is dropped when any other key is pressed, or three seconds pass, whichever comes first. Dropping it hides the hint.
- Ctrl+Q is unchanged and quits at once.
- The arm lives for the session only; nothing about it is written to a file.

## The hint

- While the quit is armed, the status line of the view on screen ends with `Ctrl+C again to quit`, in the warning colour the status lines already use for a message.
- The views that show it are the main view, the output view's search line, the fields picker, the cell dialog, the objects picker and the SQL Server view.
- It is gone as soon as the arm is dropped.

## Where the code goes

- `soqlrunner/desktop.py` gains `copy_text(text: str) -> bool`, which puts text on the system clipboard and returns whether it got there. It never raises.
  - Windows: `ctypes` against `user32` and `kernel32` — open the clipboard, empty it, allocate a moveable global block, write the text as UTF-16 with its null terminator, hand it over as `CF_UNICODETEXT`, close the clipboard. The clipboard is closed whatever happens.
  - macOS: `pbcopy` with the text on its standard input.
  - Anything else: `xclip -selection clipboard`, then `xsel --clipboard --input`, whichever exists.
  - A failure of any of these returns False.
- `soqlrunner/tui.py`:
  - The `c-c` binding stops calling `quit()` directly and calls a new `_ctrl_c(event)`.
  - `_ctrl_c` reads the selection from the buffer of `self.app.layout.current_control`, copies it, then arms or quits.
  - The arm is dropped from the key processor's `after_key_press` event, which fires after every key; the Ctrl+C handler marks the press it handled so that press does not drop its own arm. The three-second expiry is scheduled on the event loop and cancelled when the arm is dropped earlier.
  - Each of the six status-line functions appends the hint while the quit is armed.
- Nothing else changes: mouse support stays off, the other keys keep their meanings, and the configuration-problem screen is untouched, where any key exits.

## Tests

- **Clipboard:** `copy_text` uses the Windows path on Windows, `pbcopy` on macOS and `xclip` then `xsel` elsewhere; the Windows path opens, empties, fills and closes the clipboard in that order and writes the text with its null terminator; every failure returns False and raises nothing.
- **Copying:** with text selected in the SOQL editor, one Ctrl+C puts exactly that text on the app's clipboard and hands the same text to `copy_text`; the selection is still there afterwards; the same holds in a filter box and in the output Find line.
- **No selection:** one Ctrl+C copies nothing, leaves the app's clipboard alone, and leaves the application running.
- **The pair:** two Ctrl+C in a row quit and stop a running script; one Ctrl+C does not; a key between the two presses means the second one does not quit.
- **The hint:** it is in the status line while armed, in the main view and in the fields picker, and it is gone once another key is pressed.
- **Ctrl+Q:** it still quits at once.

## Files

- `soqlrunner/desktop.py` — `copy_text`.
- `soqlrunner/tui.py` — the `c-c` binding, `_ctrl_c`, the arm, and the hint in the six status lines.
- `tests/test_desktop.py` — new.
- `tests/test_tui.py` — the new key tests.
- `README.md` — what Ctrl+C does now, and how to select text.