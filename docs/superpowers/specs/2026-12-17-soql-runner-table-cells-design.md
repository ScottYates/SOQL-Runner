# SOQL Runner table cells, selection and find

Date: 2026-12-17. Status: approved by Scott.

## Why

One request, in his words:

"in the table view, limit the displayed column width to 30 columns with an
indicator when there is more than can fit in that space.  make a selection
bar that moves between the cells.  when it is on a cell and the user presses
enter, have it expand that field into a dialog displaying the full value.
change the find behaviour so that F3 finds the next instance (and hilights
it), and Ctrl+R toggles regex."

## Decisions taken with Scott

- A column is at most 30 wide on screen, and a cell that does not fit shows
  29 characters then `>`.
- The arrow keys move a selection bar between cells, and the pane scrolls to
  keep the selected cell visible. Home and End jump to the first or last
  column of the row.
- Find in the table looks at the whole cell value, not only the 30 columns on
  screen.
- F3 finds the next match and Shift+F3 the previous one, and the bar lands on
  the cell holding the match. Ctrl+R toggles regex.
- Enter on a cell opens a dialog with the full value.

## What changes

### The grid

New module `soqlrunner/tablegrid.py`. `TableGrid` is built from `table_data()`
and holds the columns and the full cell values, so nothing is lost by capping
the display.

- The display width of a column is the widest of its name and its cells,
  capped at 30.
- A cell longer than its display width is drawn as its first 29 characters
  then `>`, so a capped column is exactly 30 wide and the columns stay
  aligned. A column name is capped the same way.
- The header row and the rule under it stay locked at the top of the pane, as
  they are now.
- `rows(height, width)` draws the header, the rule and the data rows, each
  cell styled on its own.

`OutputView` keeps the text view as it is and holds a `TableGrid` while the
table is on. F6 builds the grid from the captured text and drops it again;
output that is not a JSON list of records says so exactly as it does now.

### The selection bar

- The selection is a row and a column, over the rows the pane is showing.
- Up and Down move to the previous or next shown row, Left and Right to the
  previous or next column, PageUp and PageDown move the bar a screen of rows,
  and Home and End jump to the first or last column of the current row.
- The pane scrolls just far enough to keep the selected cell fully visible,
  sideways as well as down.
- The selected cell is drawn reversed across the full width of its column,
  and the header cell of that column is marked so the column is easy to see.
- The bar starts on the first cell of the first row when the table opens.
- While the table is on, the pane no longer follows the tail: the bar is the
  anchor. The grid is rebuilt as more output arrives, and the selection is
  clamped when rows disappear.
- A table with no rows has no bar, and the keys do nothing.

### The cell dialog

Enter on a cell opens a full screen panel, the same pattern as the fields
view.

- The box is titled with the column name and `row N of M`, where M counts the
  data rows of the table, so the number does not change when rows are hidden.
  It also shows how many characters the value holds.
- The full value is wrapped to the panel and can be scrolled with Up, Down,
  PageUp and PageDown.
- Enter or Esc closes it and returns to the table with the bar where it was.
- An empty cell shows `(empty)`.

### Find

- In the table the search runs over the cell values, so a match hidden past
  column 30 is still found. Header cells are not searched.
- A match is marked inside its cell and the current match is reversed. F3
  moves to the next match and Shift+F3 to the previous one; the bar lands on
  the cell holding the match and the pane scrolls to it.
- Typing in the Find line still searches as you type, as it does now.
- A new search puts the bar on the first match, or on the first shown row
  when nothing matches.
- With no search running, F3 and Shift+F3 do nothing.
- Ctrl+R toggles regex, which F3 used to do. F2 still toggles match case and
  F4 still hides the rows that do not match.
- Shift+Tab keeps working as find-previous alongside Shift+F3, because not
  every terminal reports Shift with a function key.
- The text view keeps its search over lines. Its keys change only in that F3
  is now find-next, Shift+F3 find-previous and Ctrl+R regex; Enter still goes
  to the next match there.

### The border and the CSV

- The right of the output box top border reads `rows 7-35 of 40   cols 3-6 of
  12` in the table, naming the rows and the columns on screen. The text view
  is unchanged.
- Ctrl+S writes the same files as before: the raw output as text, and the
  table as CSV with the full cell values, never the capped ones. Only the
  rows the pane is showing are written when F4 hide is on.

## Testing

- `tests/test_tablegrid.py`: the display width and the 30 column cap; the `>`
  marker on a cell and on a column name; the selection moving and clamping at
  the edges; the pane scrolling to keep the selected cell visible, down and
  sideways; a search that matches text hidden past column 30; header cells
  not being searched; next and previous match wrapping and landing the bar on
  the cell; hide leaving only the rows with a match; the value and the title
  the dialog needs; and the position.
- `tests/test_outputview.py`: the table mode delegating to the grid, toggling
  back to the text, output that is not JSON, and the CSV writing full values.
- `tests/test_tui.py`: the arrow keys, PageUp/PageDown and Home/End moving the
  bar; Enter opening the dialog and Enter or Esc closing it; F3, Shift+F3 and
  Ctrl+R in both the table and the text view.
- The whole suite stays green.

## Not in scope

- No editing of a cell, no sorting, no reordering of columns and no mouse.
- No copying to the clipboard.
- No change to how the table is built from the JSON, or to which fields
  become columns.
- No change to the text view scrolling.
