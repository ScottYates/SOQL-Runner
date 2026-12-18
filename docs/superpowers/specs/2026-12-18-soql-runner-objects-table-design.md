# SOQL Runner objects table — design

**Goal:** the objects picker shows its list as a table with a header row, drawn by the same `TableGrid` the data table uses, so every column says what it is and the bar moves across the columns the same way it does in the output.

## What the list shows

| API Name | Label | Custom | Queryable | Createable | Updateable | Deletable |
| --- | --- | --- | --- | --- | --- | --- |
| Account | Account | False | True | True | True | True |
| Custom_Object__c | Custom Object | True | True | True | True | True |

The seven names are the header words the parser already requires of the tool's output (`api name label custom queryable createable updateable deletable`), written the way the example tool writes them. The five flags stay `True` and `False`. The names are the runner's own, held in `soqlrunner/objects.py`, so a tool that prints the header in another case still gets these.

## The keys

| Key | What it does |
| --- | --- |
| Up / Down | moves the bar one row |
| Left / Right | moves the bar one column; the table scrolls sideways when the bar leaves the pane |
| Home / End | puts the bar on the first or the last column of the row |
| Ctrl+Home / Ctrl+End | puts the bar on the first or the last row, the column unchanged |
| PgUp / PgDn | moves the bar one screen of rows |
| Enter | uses the object on the bar's row, whatever column the bar is on |
| Esc | cancels and returns to the editor |

Home and End are the column keys and Ctrl+Home and Ctrl+End the row keys, exactly as in the data table, where the two pairs would otherwise say the same thing.

## Reuse, not a second renderer

- `TableGrid` already draws a header, a rule, the cells, the bar and the sideways scrolling from nothing but a list of column names and a list of rows of strings. It is reused as it stands: the picker builds one and asks it for its rows.
- Nothing in `TableGrid` is rewritten or forked. The only parts of it that belong to the output view are the search in `set_search` and `inherit`, which carries the bar and the search from an older table when more output arrives; the picker calls neither.
- `Tui._object_rows` and `Tui._object_row`, which draw the headerless rows today, are deleted rather than changed.
- The picker pane is already a `BoxedArea` around a `Window(SlicedLines(...))`, the same shape as the output pane, so only `_objects_rows` changes: it hands the height and width to the grid.
- The one piece of new code is `object_table(objects)` in `soqlrunner/objects.py`, which turns objects into the column names and the rows. It returns the same shape as `jsontable.table_data`, so `TableGrid(*object_table(objects))` reads like `TableGrid(*table_data(text))`.
- Column widths follow the grid's own rules: a column is drawn at its natural width when the pane has room for the whole table, otherwise at thirty characters with a `>` where it is cut, and the table scrolls sideways by whole columns.
- The data table shows the whole value of a cut cell in its cell dialog, and the picker has no dialog. So the status line under the list shows the whole value of the cell the bar is on, which is `TableGrid.selected_value()`, alongside the object count.

## What does not change

- The filter line above the list. It still narrows the list by fuzzy match on the API name, and every change rebuilds the table with the bar back on the first row and the first column.
- The loading line, and the failed view that shows why the request failed and then the tool's own output, scrolled with the same keys.
- The box title (`Objects - ABC-DEV-UAT (3 of 24)`).
- What Enter does with the object: it swaps the table in the query, adds a `FROM` when the query has none, fills an empty editor, and says so when there is no `SELECT`.
- The objects tool itself, the configuration, the cache per login, and the field picker.

## What is left out

The data table's other keys are not brought over: the width keys (Ctrl+Left, Ctrl+Right, Ctrl+0), the find keys (F3, Shift+F3, Ctrl+R, F2, F4) and the full-screen cell dialog. The picker is a picker; it has a filter line and Enter, and those are enough.

## How it is wired

- `soqlrunner/objects.py` gains `COLUMNS`, the seven display names, and `object_table(objects)`, one list of seven cells per object.
- `Tui` holds `_objects_grid`, a `TableGrid` built from the objects the filter currently matches, and `None` while the request is loading or has failed. `_refresh_objects_matches` builds it, so a new filter builds a new table.
- The keys move to the grid: `_move_object` calls `move_row`, `_page_object` calls `page_row`, `_jump_object` calls `jump_row`, and two new methods, `_move_object_column` and `_jump_object_column`, call `move_column` and `jump_column`. The failed view keeps its own scrolling of the tool's output.
- `objects_index`, `objects_top` and `objects_height` keep their names and read from the grid when the list is ready, so the tests and the paging keys that ask for them keep working.
- `_choose_object` takes the API name of the row the bar is on, which is the match at the grid's row position.

## The cost

Left and Right no longer move the cursor inside the filter line, because they move the bar across the columns. The data table does the same with its Find line. Ctrl+Left and Ctrl+Right stay unbound, so they still move by word, and Backspace and typing are untouched.

## Tests

- `tests/test_objects.py` covers `COLUMNS` and `object_table`: the seven names in order, one row of seven cells per object, and the flags as `True` and `False`.
- `ObjectsViewTest` is reworked where it assumed rows without a header and a whole-row highlight: the drawn rows now start with the header and its rule, and the bar is a cell marked `cell.selected`. New cases cover the header names, Left and Right moving the bar across the columns, Home and End taking it to the first and last column, Ctrl+Home and Ctrl+End to the first and last row, Enter using the object on the bar's row after the bar has moved to another column, and the status line showing the whole value of the cell under the bar.
- The README's objects section gets the new key rows and a line saying the list is a table with a header.
