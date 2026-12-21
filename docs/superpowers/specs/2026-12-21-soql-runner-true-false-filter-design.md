# SOQL Runner true/false filter — design

**Goal:** while the table is on, F10 cycles a filter on the column under the bar — both, then true, then false, then both again — several columns can be filtered at once, a row is shown only when it passes every filter, and F12 clears them all.

## What counts as a true/false column

A column is a true/false column when every cell that is not empty reads `true` or `false`, in any case and with spaces around it ignored. A JSON boolean reaches the table as `True` or `False`, because `jsontable` turns a value into text with `str()`, so its case cannot be trusted.

An empty cell does not disqualify a column, and it passes neither filter: a filter of `true` shows the true cells only. A column holding nothing but empty cells is not a true/false column.

Every row of the table is looked at, not only the rows on screen.

## The filters

- Filters are held by column name, the way the widths set by hand are, so they outlive a table that is rebuilt.
- A column with no filter shows both values.
- The rows shown are the ones the search keeps when F4 hide is on, and then the ones that pass every filter.
- F10 on a column that is not true/false changes nothing, and the search line says `not a true/false column`.
- The bar keeps its place, moved to the nearest row still shown, and the pane scrolls to it.
- When no row passes, the pane shows the header and the rule and nothing else, and the border reads `0 rows`. F10 and F12 still work there, because they act on the column under the bar, which stays where it was.

## How long a filter lives

- `OutputView` owns the mapping and hands the very same one to every grid it builds, so a filter survives new output arriving while the table is on, and survives F6 turning the table off and on again.
- When a table is rebuilt, a filter whose column has gone, or is no longer a true/false column, is dropped from the mapping.
- A new run builds a new `OutputView`, so it starts with no filters.
- Ctrl+S then T writes the rows the pane is showing, so the CSV honours the filters exactly as it already honours F4 hide.

## Keys

| Key | What it does |
| --- | --- |
| F10 | cycles the filter of the column under the bar: both, true, false, both |
| F12 | clears every filter |

Both act only while the table is on. Windows Terminal does not bind F10 or F12, and the console reader passes both on — virtual key codes 121 and 123 are in prompt_toolkit's table — so they reach the tool.

## What the screen says

- The search line gains, after the match count, `filter IsActive=true, Deleted=false` when any filter is on, and nothing when none is.
- Each change also puts a short message on the search line: `IsActive = true`, `IsActive = false`, `IsActive = both`, `filters cleared` or `no filters to clear`.
- The table's hint line gains `F10 true/false   F12 clear filters`.

## How it is built

- `soqlrunner/truefalse.py` (new) holds the rules that can be wrong: `TRUE` and `FALSE`, `cell_value(cell)` returning one of them or None, `column_is_boolean(cells)`, and `next_filter(current)` for the cycle.
- `soqlrunner/tablegrid.py` takes the mapping with `set_filters` and keeps it by reference, the way it keeps the widths, caches which columns are true/false, and gains `column_is_boolean(index)`, `cycle_filter()`, `clear_filters()` and `prune_filters()`. `shown_rows()` applies the filters after the search, and `csv_rows()` follows because it reads `shown_rows()`.
- `soqlrunner/outputview.py` holds `filters`, hands it to every grid it builds, prunes it after a rebuild, and gains `cycle_filter()` and `clear_filters()`, which write the message.
- `soqlrunner/tui.py` binds F10 and F12 while the table is on, adds the filter summary to the search line and the two keys to the table's hint line.

## Tests

- `tests/test_truefalse.py` covers `cell_value` (both values, any case, spaces around them, an empty cell, anything else), `column_is_boolean` (true/false only, a blank among them, one other value, nothing but blanks) and `next_filter` (the whole cycle).
- `tests/test_tablegrid.py` gains `BooleanFilterTest`: cycling, a second column stacking, blanks passing neither, the bar clamping, no rows left, clearing, pruning, and `csv_rows()` following the filters.
- `tests/test_outputview.py` gains cases for a filter surviving new output, a filter dropped when its column goes, and the CSV.
- `tests/test_tui.py` gains `BooleanFilterKeysTest`: F10 cycling with its messages, F10 on a column that is not true/false, F12 clearing, two columns together, the search line summary and the hint line.

## What does not change

- The search, its keys and its flags; the widths and their keys; the text view; the objects picker, whose grid is never handed a filter.
