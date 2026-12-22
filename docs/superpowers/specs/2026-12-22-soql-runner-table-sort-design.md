# SOQL Runner table sort — design

**Goal:** F1 in the table view cycles the column under the bar through ascending, descending and unsorted.

## The key

- F1 cycles the sort of the column under the bar while the table is on: unsorted, then ascending, then descending, then unsorted again.
- Pressing F1 with the bar on another column sorts that column ascending; only one column is sorted at a time.
- F1 does nothing in the text view and nothing outside the output view. F11 was not used because Windows Terminal binds it to fullscreen by default, so the key never reaches the tool.
- The table hint line gains `F1 sort`.

## How cells compare

- A cell that reads as a plain number sorts as a number, so 9 comes before 10; a minus sign and a decimal point are part of the number. Nothing else is parsed: `1,234` and `$5` are text.
- Every other cell compares as text, ignoring case.
- Rows whose values compare equal keep the order the tool printed, in both directions.
- Numbers sort before text, so in a column that mixes them the numbers come first when ascending; among text an empty cell comes first. Superseded on 2026-12-22: blank cells now sort above everything else in both directions, see `2026-12-22-soql-runner-sort-everywhere-design.md`.

## What follows the sort

- The rows drawn, and their order.
- The bar: it stays on the record it was on, wherever that record lands.
- PageUp and PageDown, Home and End, Ctrl+Home and Ctrl+End, and the `rows x-y of n` border, which count the rows shown.
- A save: Ctrl+S writes the table as CSV or to SQL Server in the order on screen, the way the search and the filters already apply.

## What it leaves alone

- The search and its current match, F4 hide, the true/false filters and F12.
- The printed order of the data: nothing is reordered underneath, so the cell dialog still names a row by its printed number.
- The text view, the pickers, and every other key of the table.

## What the screen says

- The status line of the output view gains `sorted Name asc` or `sorted Name desc` beside the filter summary while a sort is on.
- Each press sets the note the way F10 does: `Name sorted ascending`, `Name sorted descending`, `Name unsorted`.

## How it is built

- `soqlrunner/tablegrid.py` gains the sort: `set_sort(name, descending)`, `cycle_sort()`, `sort_state()`, and the ordering inside `shown_rows()`. The grid keeps its data rows in printed order and orders only the list of rows shown, so the bar, the drawing, the border and `csv_rows()` all follow without further plumbing.
- `soqlrunner/outputview.py` owns the sort, by column name, and hands it to every grid it builds — `_rebuild_table` and `export_table` — the way the widths and the true/false filters are handed over. A rebuild whose columns no longer hold the sorted one drops the sort.
- `soqlrunner/tui.py` binds `f1` with the same condition as F10, and adds the status-line marker and the hint.
- The sort is kept for the session only; nothing is written to disk.

## Tests

- `tests/test_tablegrid.py`: the three states cycle on one column; a second column starts at ascending and replaces the first; numbers sort as numbers and text ignoring case; equal values keep the printed order in both directions; the bar stays on its record; the sort orders the rows left by the search and the filters; `csv_rows()` follows it.
- `tests/test_outputview.py`: the message and the state after each press; the sort survives more output and turning the table off and on; a sort whose column has gone is dropped on a rebuild; `export_table` and the CSV come out in the sorted order.
- `tests/test_tui.py`, driven headless: F1 sorts in the table view, does nothing in the text view, and the hint line names the key.

## What does not change

- The search and its flags, the table's other keys, the widths, the true/false filter and its clear key.
- The CSV and SQL Server saves, beyond following the order on screen.
- No new dependencies; every file stays UTF-8 with LF line endings.
