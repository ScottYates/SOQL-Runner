# The key beside each option checkbox

**Date:** 2026-12-28
**Status:** approved, amended 2026-12-28 to move the keys themselves, amended 2026-12-29 to put each key on the row

## What this adds

The key that flips each option checkbox, standing on the option row directly in front of its own checkbox.

Each key is shown once on screen. The keys move at the same time, so the row shows the new ones.

## Why

The option row shows what is switched on - case, regex, hide, table, all columns - but the keys that switch them were only listed in the hint line further down, so the row never said what turns a box on or off.

The keys were also scattered: case on F2, regex on Ctrl+R, hide on F4, table on F6, all columns on F7, with next and previous match on F3 and Shift+F3 in between. A run of F2 to F6 in checkbox order is easier to hold in the head, and the match keys move out of the way.

A first cut put the keys on a line of their own under the row and left the hint line as it was, so every option key was on screen twice: once under its checkbox and once in the hint line. The key belongs on the row, beside its own box, and nowhere else.

## The keys move

- The option keys become F2 to F6 in checkbox order: case F2, regex F3, hide F4, table F5, all columns F6.
- Next match becomes F8 and previous match Shift+F8. Shift+Tab still goes back, and Enter still goes to the next match in the text view.
- Ctrl+R and F7 are dropped in the output view. Nothing is left on the old keys: no alias does a moved key's job.
- Ctrl+R is kept from falling through to prompt_toolkit's own reverse incremental search, which would otherwise start inside the Find line: the output view binds it to nothing.
- F7 in the main view (the field picker) and F8 in the main view (the objects picker) are untouched, as are F5 in the fields and objects pickers.
- Shift+F8 reaches the interface as Escape then F8, the way Shift+F3 did. Shift+F3 stops being special, so F3 on its own is regex and nothing else.

## The row

- The option row reads `F2 [x] case   F3 [ ] regex   F4 [ ] hide   F5 [x] table   F6 [x] all columns   12 matches   arrows move the bar`, one line.
- Each key stands directly in front of its own checkbox, with one space between the key and the box.
- The keys are drawn in `class:hint`, the dim colour the hint line uses. The checkbox and its word keep the row's own style.
- The row holds the keys of the flags on screen and nothing else: four in the text view (no all columns), five in the table.
- There is no second line under the row. The output box keeps the row the keys line took from it.
- The row still carries `Ctrl+C again to quit` and the copy note, and is still cut with `...` when a tail needs room. A key that no longer fits is cut away with its own flag.
- The hint line no longer lists the option keys - F2 case, F3 regex, F4 hide, F5 table, F6 all columns - so each key is on screen once. It keeps every other key it lists today.
- It belongs to the output view only. The fields picker, the cell dialog, the objects picker and the SQL Server view are untouched.

## Where the code goes

- `soqlrunner/tui.py`:
  - the output view's key bindings move to the new keys
  - `_search_flags()` returns the flags as `(text, key)` pairs, so the row cannot drift from the keys
  - `_search_line_text()` builds the row from `_search_flags()` as styled fragments: the key in `class:hint`, then a space and the flag in the row's own style, three spaces between flags, and the match count and the rest as they are today
  - `_search_keys_text()` and the one-row window under the row are removed, and the output box gets its row back
  - `_status_room()` stays: it is the columns a status row's own text may use, and `_status_row()` cuts to it
  - the hint line drops the option keys and keeps the rest
- `soqlrunner/console_input.py` - `shift_f8_presses` replaces `shift_f3_presses`, with `VK_F8` in place of `VK_F3`.
- `tests/test_tui.py`, `tests/test_console_input.py` - the new tests, and the tests that press a moved key.
- `README.md` - the key tables and the prose that names the moved keys, and one sentence in the output view's prose for the keys on the row.

## Tests

- **The key is in front of its box:** for every flag on screen, its key stands directly in front of the checkbox, in the text view and in the table.
- **One key each:** the row holds four keys in the text view and five in the table, one per flag, and no key twice.
- **The keys are dim:** the keys are drawn in `class:hint` and the boxes in the row's own style.
- **No second line:** the rendered screen shows the option row directly above the hint line, with nothing between them.
- **The hint line no longer repeats them:** the hint line names none of F2 case, F3 regex, F4 hide, F5 table and F6 all columns, and still names F8, Shift+F8, Ctrl+S, Ctrl+X and Esc, and in the table Ctrl+Left/Right, Ctrl+0/F9, F10, F1 and F12.
- **The tail still wins:** with a tail showing, the row is cut with `...` and the tail is at its end.
- **Every option key sits where the row says:** F2 case, F3 regex, F4 hide, F5 table, F6 all columns, F8 next match, Shift+F8 previous match.
- **The old keys do nothing:** Ctrl+R and F7 leave the output view as they found it, and Ctrl+R does not start a search in the Find line.
- **Shift+F8 is told from F8:** the reader turns Shift+F8 into Escape then F8 and leaves F8, Ctrl+Shift+F8 and Alt+Shift+F8 alone.

## Files

- `soqlrunner/tui.py`
- `soqlrunner/console_input.py`
- `tests/test_tui.py`
- `tests/test_console_input.py`
- `README.md`