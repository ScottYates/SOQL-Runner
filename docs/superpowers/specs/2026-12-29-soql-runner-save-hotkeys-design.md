# The save hotkeys stand out

**Date:** 2026-12-29
**Status:** approved, and superseded in part by `2026-12-29-soql-runner-hotkeys-and-status-design.md`

> Every key on screen is picked out now, `Esc` included, so the line below that leaves `Esc` dim no longer holds. The rest of this design stands.

## What this adds

When Ctrl+S is pressed in the output view, the three keys that choose a save — `R`, `T` and `S` — are drawn bold and bright cyan on the save line, so they read as keys to press rather than as more words. Everything else on that line stays dim, `Esc` included. No other hint changes.

## Why

The save line is the only line the tool puts up that asks for a decision, and it is drawn in the same dim grey as every hint that only describes what a key does. Pressing Ctrl+S left the user reading ` Save: R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel` with nothing to say which letters are the choices. Someone who wanted the CSV had to know that `T` was theirs to press.

A brighter colour for the three keys answers that at a glance, and it costs nothing anywhere else: the other hints have no keys to pick out.

## The line

- The words, their order and the keys are exactly what they are today: ` Save: R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel`.
- `R`, `T` and `S` are drawn in `class:hotkey`; every other character on the line, `Esc` included, stays in `class:hint`.
- Only the save offer is touched. The table hint, the text hint, the fields, cell, objects and SQL hints, and the SQL Server Y/N and I/D prompts are unchanged.

## The look

- `STYLE` gains `hotkey`, which is `ansicyan bold`.
- Each key is one character; no word is coloured, only the letter that is pressed.

## How the styles survive wrapping

A hint is wrapped before it is drawn, and the wrapper works on plain text and hands every row of a hint one style. A styled hint therefore needs a wrapper that keeps each part's own style.

- A new `_wrap_hint_fragments(fragments, width)` wraps a styled hint the way `_wrap_hint` wraps plain text: the parts are the ones the three spaces between them mark out, every line starts with a space, at most `HINT_ROWS` lines, and a hint that needs more has its last line cut short with an ellipsis by `_clip_fragments`.
- Each part keeps the styles it came with. The leading space of a line and the three spaces between parts take the style of the hint's first fragment.
- The words on screen do not change: for any hint, the text of the lines `_wrap_hint_fragments` draws is the text `_wrap_hint` gives for the same words. Only the styles differ.
- `HintLines` uses `_wrap_hint_fragments` only when the hint carries more than one style. A hint of one style still goes through `_wrap_hint`, so every other hint on screen is laid out exactly as it is today.

## Where the code goes

- `soqlrunner/tui.py`:
  - `STYLE` gains `hotkey`
  - `_wrap_hint_fragments()` sits beside `_wrap_hint()` and returns `list[StyleAndTextTuples]`
  - `HintLines` picks the styled wrapper when the hint carries more than one style, the plain one otherwise; `preferred_height` and `create_content` both ask the same question so the height and the rows agree
  - `_output_hint_text()` returns the save offer as fragments with `R`, `T` and `S` in `class:hotkey`
- `tests/test_tui.py` - the new tests.
- `README.md` is untouched: no key, word or order changes, only how three letters are drawn.

## Tests

- **The keys are picked out:** with the save offer up, `R`, `T` and `S` are drawn in `class:hotkey`, and no other character of the line is.
- **The line still reads the same:** the text of the save offer is unchanged, `S SQL Server` included.
- **`Esc` stays dim:** `Esc` on the save line is in `class:hint`.
- **The styled wrapper matches the plain one:** for a one-style hint and every width from 4 to 120 columns, the text of the lines `_wrap_hint_fragments` draws is what `_wrap_hint` gives.
- **Two rows keep their keys:** a styled hint that needs two rows has its hotkeys in `class:hotkey` on both.
- **A hint too long for three rows is still cut:** the last line ends in `...`, no line is wider than the pane, and the styles that remain are the parts' own.
- **A plain hint is untouched:** a one-style hint still reaches the screen through `_wrap_hint`.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`