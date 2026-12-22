# Sorting in every table view

**Date:** 2026-12-22
**Status:** approved
**Builds on:** `2026-12-22-soql-runner-table-sort-design.md`, whose rule for empty cells this supersedes

## What this adds

1. F1 sorts in the objects picker (F8) as well as in the output table.
2. The sorted column is marked in its header: `▲` ascending, `▼` descending, nothing when unsorted.
3. The objects picker's status line names the sort and its hint line names the key.
4. Blank cells sort above everything else, in both directions.

## Scope

In: the output table and the objects picker, the two views drawn with a `TableGrid` and a bar that sits on a column.

Out: the fields picker (F7), and the login, history and SQL Server lists. None of them has a column for the bar to sit on, so "the highlighted field" has no meaning there yet.

## The order rows come out in

- A cell is **blank** when it is empty or holds nothing but whitespace. A null reaches the table as an empty cell, because `jsontable.table_data` writes `""` for `None`, so a null is blank.
- **Blank cells come first**, above every number and every text value, whether the column is sorted ascending or descending.
- Then **plain numbers**, compared as numbers: an optional sign, digits, and an optional decimal part. Nothing else is parsed, so `1,234` and `$5` are text.
- Then **text**, compared ignoring case.
- Values that compare equal keep the order the tool printed, in both directions. Blank cells count as equal to one another, so they keep the printed order among themselves.
- The sort applies after the search and the true/false filters in the output table, and after the fuzzy filter in the objects picker.

Because blanks stay on top in both directions, the order is not one `sorted(..., reverse=...)` over a single key: the blank rows are taken out first and put back in front of the rest.

## The header marker

- The sorted column's header is drawn as its name followed by the direction glyph, inside the width the column already has. Two characters are kept for the space and the glyph.
- A name that does not fit in what is left is cut short with the usual `>`. The glyph is always visible.
- A column narrower than three characters shows the glyph alone.
- No width changes: the natural and drawn widths are untouched, so nothing shifts when the sort changes, and a sort needs no width recalculation.
- Both table views get the marker, because they share `TableGrid`.

## The objects picker

- The picker holds the sort by column name for the session: `_objects_sort_column` and `_objects_sort_descending`. Nothing is written to disk, and the cached objects list keeps its own order.
- `_refresh_objects_matches()` rebuilds the grid on every filter change and after a refresh. It hands the sort to each new grid by name, so the sort survives typing in the filter, F5 and reopening the picker. The columns are the fixed seven of `objects.COLUMNS`; a name that is not among them drops the sort.
- F1 in the picker cycles the column under the bar through ascending, descending and unsorted, and stores what the grid returns.
- The status line gains the sort summary after the parts it already shows: `<n> objects   <selected value>   sorted Name asc`. `_objects_message` is left alone, so a `cached 3 h ago` note is not overwritten.
- The hint line gains `F1 sort`.
- The bar stays on the record it was on when the rows move, as in the output table.

## Enter has to follow the bar

Today `_choose_object` reads `self._objects_matches[self.objects_index]`, and `objects_index` is the bar's position among the rows shown. Once the rows are sorted, a position no longer names the row it came from, so Enter would put the wrong table into the query.

`_choose_object` now takes the row under the bar from the grid and maps it back to the match, so Enter always uses the object the bar is on. `objects_index` and `objects_top` keep their meaning as positions among the rows shown.

## The output table

Unchanged apart from the header marker and the blank-cell rule. F1, the status-line summary and the hint already exist.

## Tests

- Grid: the header marker for ascending, descending and unsorted; a name cut short with the glyph still showing; a column narrower than three characters; drawn widths unchanged by a sort; blank cells first in both directions; a column mixing blanks, numbers and text.
- Interface: F1 in the objects picker cycles; the sort survives typing in the filter and a refresh; Enter picks the object under the bar after a sort; the status line names the sort; the hint line names F1; the output table's header marks its sorted column.
- The existing sort tests that assert where an empty cell lands are updated to the new rule.

## Files

- `soqlrunner/tablegrid.py` — blank-first ordering, header marker.
- `soqlrunner/tui.py` — objects sort state, F1 binding, status and hint text, Enter fix.
- `tests/test_tablegrid.py`, `tests/test_tui.py`.
- `README.md` — F1 in the objects picker's key table, and a line on the header marker and blanks.
