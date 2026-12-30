# Rows with non-ASCII characters in the output table

**Date:** 2026-12-30
**Status:** approved

## What this adds

One key in the output table. Ctrl+N switches between every row and only the rows that hold a character outside ASCII in one of their values. Pressing it again puts every row back.

## Why

- A result can carry text that is not plain ASCII - an accented letter, a currency sign, a character that came back mangled - and the table gives no way to find it. Reading a wide result looking for the odd cell is slow, and the search needs a different pattern for every kind of character.
- The search and the true/false filters already narrow the rows. This is one more way to narrow them, for a question about the data rather than about one column.
- The cell box already marks these characters, so the rule is not new: a character is non-ASCII when `ord(char) > 127`, which is what `str.isascii()` answers.

## The key

- Ctrl+N, written `c-n`, in the output view while the table is on. In the text view it does nothing.
- It is a switch: on shows the rows that hold a non-ASCII character, off shows every row again.
- It appears in the option row as a flag beside the others, `[x] non-ASCII rows` with `Ctrl+N` in front of it. The hint line does not repeat it, because the hint line never repeats the keys of the option row.
- The note at the end of the option row says which way it went: `non-ASCII rows only`, `all rows`, or `no row holds a non-ASCII character` when it is on and nothing qualifies.

## What counts

- Only the values count. A row is kept when at least one of its cells holds a character outside ASCII, whatever column it sits in.
- A column name is never looked at, so a column with an accented name whose values are plain ASCII does not keep a row.
- An empty cell holds no such character.

## What the table shows

- The filter narrows the rows only. Every column stays.
- It is applied with the other row filters: the search with F4 hide and the true/false filters still apply, and the sort still orders what is left.
- The bar stays on the record it was on when that record survives, and is kept inside the rows left when it does not.
- The flag belongs to the output view, so it survives more output arriving and the table being rebuilt, and it survives the table being switched off and on.
- Saving the table as CSV writes the rows the pane is showing, so the filter applies there too.
- F12 still clears only the true/false filters. This switch is turned off with its own key.

## Where the code goes

- `soqlrunner/tablegrid.py`:
  - `non_ascii_only` state
  - `set_non_ascii_only(on)` and `toggle_non_ascii()`
  - the filter in `shown_rows()`, after the true/false filters and before the sort
- `soqlrunner/outputview.py`:
  - `non_ascii_only` state, applied to every grid `_rebuild_table()` builds
  - `toggle_non_ascii()`, which sets the note
  - the flag applied in `export_table()`
- `soqlrunner/tui.py`:
  - a `c-n` binding under `output & table`
  - a flag in `_search_flags()` beside `all columns`
- `tests/test_tablegrid.py`, `tests/test_outputview.py`, `tests/test_tui.py`
- `README.md` - a key row for Ctrl+N and a short section.

## Tests

**The grid**

- A row with a non-ASCII character in a value is kept and a plain row is dropped.
- A column name with a non-ASCII character does not keep a row whose values are plain.
- Switching it off shows every row again.
- It composes with the true/false filters, with F4 hide and with the sort.
- With nothing left the grid shows no rows and the bar stays valid.
- The bar stays on the record it was on when that record survives.

**The output view**

- Toggling sets the note and the flag.
- The flag survives a rebuild when more output arrives.
- The flag survives the table being switched off and on.
- `export_table()` returns only the rows left.
- With no row left the note says so.

**The interface**

- Ctrl+N in the table narrows the rows and says so.
- Ctrl+N again shows every row.
- Ctrl+N does nothing in the text view.
- The option row names the key and ticks the flag while the filter is on.

## What is not touched

- The text view, the search, F4, the true/false filters, the sort, the column widths and the marked columns.
- The Fields list and the Objects list.
- F12, which still clears only the true/false filters.
- The cell box, which already marks these characters.
- The hint line of the output view, which does not repeat the keys of the option row.

## Files

- `soqlrunner/tablegrid.py`
- `soqlrunner/outputview.py`
- `soqlrunner/tui.py`
- `tests/test_tablegrid.py`
- `tests/test_outputview.py`
- `tests/test_tui.py`
- `README.md`
