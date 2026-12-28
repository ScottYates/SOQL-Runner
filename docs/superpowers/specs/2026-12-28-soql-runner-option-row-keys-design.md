# The key under each option checkbox

**Date:** 2026-12-28
**Status:** approved, amended 2026-12-28 to move the keys themselves

## What this adds

A second line under the output view's option row, holding the key that flips each checkbox, lined up under its own checkbox.

The keys move at the same time, so the row and the line under it show the new ones.

## Why

The option row shows what is switched on - case, regex, hide, table, all columns - but the keys that switch them are only listed in the hint line further down, so the row never says what turns a box on or off.

The keys were also scattered: case on F2, regex on Ctrl+R, hide on F4, table on F6, all columns on F7, with next and previous match on F3 and Shift+F3 in between. A run of F2 to F6 in checkbox order is easier to hold in the head, and the match keys move out of the way.

## The keys move

- The option keys become F2 to F6 in checkbox order: case F2, regex F3, hide F4, table F5, all columns F6.
- Next match becomes F8 and previous match Shift+F8. Shift+Tab still goes back, and Enter still goes to the next match in the text view.
- Ctrl+R and F7 are dropped in the output view. Nothing is left on the old keys: no alias does a moved key's job.
- Ctrl+R is kept from falling through to prompt_toolkit's own reverse incremental search, which would otherwise start inside the Find line: the output view binds it to nothing.
- F7 in the main view (the field picker) and F8 in the main view (the objects picker) are untouched, as are F5 in the fields and objects pickers.
- Shift+F8 reaches the interface as Escape then F8, the way Shift+F3 did. Shift+F3 stops being special, so F3 on its own is regex and nothing else.

## The rows

- The flags row is unchanged: `[x] case   [ ] regex   [ ] hide   [x] table   [x] all columns   12 matches   arrows move the bar`, one line, still carrying `Ctrl+C again to quit` and the copy note, still cut with `...` when a tail needs room.
- A new line sits directly under it. Every key starts at the column where its own checkbox starts and is padded to the width of its flag, so the next key lines up under the next checkbox.
- The keys are drawn in `class:hint`, the dim colour the hint line uses.
- The line holds the keys of the flags on screen and nothing else: four in the text view (no all columns), five in the table.
- The line is cut to the same columns the flags row was given, so a key never sits under a flag that was cut away.
- The keys line carries no tail of its own: no quit hint, no copy note.
- It belongs to the output view only. The fields picker, the cell dialog, the objects picker and the SQL Server view are untouched, and the hint line keeps listing every key as it does today.

## Where the code goes

- `soqlrunner/tui.py`:
  - the output view's key bindings move to the new keys
  - `_search_flags()` returns the flags as `(text, key)` pairs, so the row and the line under it are built from one list and cannot drift apart
  - `_search_line_text()` builds its row from `_search_flags()`, and its text does not change
  - `_search_keys_text()` builds the keys line from `_search_flags()`
  - `_status_room()` returns the columns a status row's own text may use, which the keys line is cut to
  - the output view gains a one-row `Window(FormattedTextControl(self._search_keys_text), height=1)` directly under the flags row, so the output box gives up one row
  - the hint line names the new keys
- `soqlrunner/console_input.py` - `shift_f8_presses` replaces `shift_f3_presses`, with `VK_F8` in place of `VK_F3`.
- `tests/test_tui.py`, `tests/test_console_input.py` - the new tests, and the tests that press a moved key.
- `README.md` - the key tables and the prose that names the moved keys, and one sentence in the output view's prose for the keys line.

## Tests

- **The keys line up:** for every flag on screen, its key starts at the column where the flag starts, in the text view and in the table.
- **The keys match the flags:** the keys line holds exactly the keys of the flags on screen, and the table's fifth key (F6, all columns) is there only while the table is on.
- **The flags row is unchanged:** its text is what it was before, tail included.
- **The line is drawn:** the output view's rendered screen shows the keys line directly under the flags row, in the text view and in the table.
- **A cut row takes its keys with it:** with a tail showing, no key sits under a flag that was cut away.
- **Every option key sits where the row says:** F2 case, F3 regex, F4 hide, F5 table, F6 all columns, F8 next match, Shift+F8 previous match.
- **The old keys do nothing:** Ctrl+R and F7 leave the output view as they found it, and Ctrl+R does not start a search in the Find line.
- **Shift+F8 is told from F8:** the reader turns Shift+F8 into Escape then F8 and leaves F8, Ctrl+Shift+F8 and Alt+Shift+F8 alone.

## Files

- `soqlrunner/tui.py`
- `soqlrunner/console_input.py`
- `tests/test_tui.py`
- `tests/test_console_input.py`
- `README.md`