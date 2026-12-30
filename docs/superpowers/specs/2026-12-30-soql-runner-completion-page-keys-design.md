# Page Up and Page Down in the completion list

**Date:** 2026-12-30
**Status:** approved

## What this adds

PgUp and PgDn move the mark a page through the completion list of the SOQL editor. Down and Up walk the list one name at a time today, and a table with hundreds of fields makes that walk the slow way to reach a name further down.

## Why

Every other list in the tool pages: the login and history boxes, the output text and table, the field picker, the objects picker, the cell view and the SQL Server lists. The completion list is the one list that does not.

## A page

- A page is the number of rows the list is showing, at most eight.
- It is read from the list as it was last drawn, so it follows the list rather than a fixed number. When that cannot be read, the list's maximum of eight is used.
- The mark moves by that many names and stops at the first and the last name. It does not wrap around.

## Where the keys work

- Only while the SOQL editor has the focus and its completion list is open.
- With nothing marked, PgDn marks the first name and PgUp marks the last, the way Down and Up do.
- With the list closed, PgUp and PgDn do nothing: the editor is unchanged.
- The page keys of the login and history boxes, and of every other view, are untouched.

## What is not touched

- The main screen's hint line stays as it is.
- No other key of the completion list changes.
- `README.md` gains one row in the "Using it" key table and one sentence in "Completing names in the query".

## Where the code goes

- `soqlrunner/tui.py`:
  - the completion menu is kept on the Tui, so its drawn height can be read
  - `_completion_rows()` says how many rows the list shows
  - `_page_completion(direction)` moves the mark a page, beside `_take_completion()`
  - two bindings, `pageup` and `pagedown`, filtered to the editor with the list open
- `tests/test_tui.py` - the new tests in `EditorCompletionTest`.
- `README.md` - one row and one sentence.

## Tests

- **From nothing:** PgDn marks the first name and PgUp the last.
- **A page down:** from the first name, PgDn lands a page later.
- **The ends hold:** at the last name PgDn leaves the mark there, and at the first name PgUp does.
- **A page follows the list:** with the drawn height unknown, the list's maximum is used.
- **A closed list ignores the keys:** PgUp and PgDn change nothing in the editor.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`
