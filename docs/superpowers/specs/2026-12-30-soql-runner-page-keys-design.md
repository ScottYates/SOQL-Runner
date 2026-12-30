# Page Up and Page Down in every list box

**Date:** 2026-12-30
**Status:** approved

## What this adds

PgUp and PgDn move the highlight a page in the login box and the history box on the main screen. They are the only two list boxes that do not page today: the output text, the output table, the field picker, the objects picker, the cell view and the SQL Server lists all page already.

## Why

Every other list in the tool can be paged, so PgUp and PgDn mean the same thing everywhere except on the main screen. There, a long history or a long list of logins can only be walked one row at a time with Up and Down, or jumped end to end with Home and End. A saved history of any size makes the walk the slow way to reach a query in the middle.

## A page

- A page is the number of rows the focused box shows.
- The bar moves by that many rows, the way the SQL picker and the table grid already move it.
- The bar stops at the first and the last match. It does not wrap around.
- It moves within what the filter shows, exactly as Up and Down do.
- In the history box the preview in the editor follows the bar, as it does for every other move of the bar.

## Where the keys work

- Only while the login box or the history box has the focus.
- The editor is untouched: PgUp and PgDn there still do nothing.
- No other key changes, and no other box changes.

## What is not touched

- The main screen's hint line stays as it is.
- `README.md` gains one row in the "Using it" key table, next to Up / Down and Home / End.

## Where the code goes

- `soqlrunner/tui.py`:
  - `_page_highlight(direction)` sits beside `_move_highlight()` and moves the bar of the focused box by that box's height
  - two bindings, `pageup` and `pagedown`, filtered to `main & (login | history)`
- `tests/test_tui.py` - the new tests.
- `README.md` - one row.

## Tests

- **The login box pages:** PgDn then PgUp move the bar by a page.
- **The history box pages:** the same, and the preview in the editor follows the bar.
- **A page is the box's own height:** with a box showing a known number of rows, the bar moves exactly that many.
- **The ends hold:** at the first match PgUp leaves the bar there, and at the last match PgDn does.
- **It pages what the filter shows:** with text typed in the filter, the bar moves within the matches, not the whole list.
- **The editor is untouched:** PgUp and PgDn in the editor move neither the text nor the bar of either box.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`