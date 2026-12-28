# The key under each option checkbox

**Date:** 2026-12-28
**Status:** approved

## What this adds

A second line under the output view's option row, holding the key that flips each checkbox, lined up under its own checkbox.

## Why

The option row shows what is switched on - case, regex, hide, table, all columns - but the keys that switch them are only listed in the hint line further down, so the row never says what turns a box on or off.

## The rows

- The flags row is unchanged: `[x] case   [ ] regex   [ ] hide   [x] table   [x] all columns   12 matches   arrows move the bar`, one line, still carrying `Ctrl+C again to quit` and the copy note, still cut with `...` when a tail needs room.
- A new line sits directly under it. Every key starts at the column where its own checkbox starts and is padded to the width of its flag, so the next key lines up under the next checkbox.
- The keys are drawn in `class:hint`, the dim colour the hint line uses.
- The line holds the keys of the flags on screen and nothing else: four in the text view (no all columns), five in the table.
- The line is cut to the same columns the flags row was given, so a key never sits under a flag that was cut away.
- It belongs to the output view only. The fields picker, the cell dialog, the objects picker and the SQL Server view are untouched, and the hint line keeps listing every key as it does today.

## Where the code goes

- `soqlrunner/tui.py`:
  - `_search_flags()` returns the flags as `(text, key)` pairs, so the row and the line under it are built from one list and cannot drift apart
  - `_search_line_text()` builds its row from `_search_flags()`, and its text does not change
  - `_search_keys_text()` builds the keys line from `_search_flags()`
  - `_status_room()` returns the columns a status row's own text may use, which the keys line is cut to
  - the output view gains a one-row `Window(FormattedTextControl(self._search_keys_text), height=1)` directly under the flags row, so the output box gives up one row
- `tests/test_tui.py` - the new tests.
- `README.md` - one sentence in the output view's prose.

## Tests

- **The keys line up:** for every flag on screen, its key starts at the column where the flag starts, in the text view and in the table.
- **The keys match the flags:** the keys line holds exactly the keys of the flags on screen, and the table's fifth key (F7, all columns) is there only while the table is on.
- **The flags row is unchanged:** its text is what it was before, tail included.
- **The line is drawn:** the output view's rendered screen shows the keys line directly under the flags row, in the text view and in the table.
- **A cut row takes its keys with it:** with a tail showing, no key sits under a flag that was cut away.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`
