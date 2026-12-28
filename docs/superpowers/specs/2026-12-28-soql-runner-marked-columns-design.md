# Marked columns in the table views

**Date:** 2026-12-28
**Status:** approved
**Builds on:** `2026-12-28-soql-runner-column-filter-design.md`, whose one-column-or-all scope this puts a set of columns between

## What this adds

1. In the two table views — the output table and the objects picker — the filter can search several columns without searching all of them.
2. Shift+Left and Shift+Right grow and shrink the set of marked columns; Ctrl+click adds or removes one; a plain click moves the bar.
3. Mouse support turns on while a table is on screen, so clicks reach the table, and stays off everywhere else so the terminal's own drag-select keeps working.

## The marked columns

- Each `TableGrid` keeps `marked`, the set of column indexes the filter searches along with the bar's column, and `_anchor`, the column the marks are measured from. An empty `marked` means only the bar's column is searched, which is what happens today.
- The search scope is `marked` together with the bar's column, in column order. When `all_columns` is set (F7) every column is searched and `marked` is left as it is, so it takes effect again when F7 goes back.
- **Shift+Right / Shift+Left** move the bar one column and make `marked` every column from the anchor to the bar, so the run grows going out and shrinks coming back. The bar stops at the first and last column, so the run never passes the table.
- **Plain Left / Right, Home / End and a plain click** put the bar on a column, clear `marked`, and make that column the anchor.
- **Ctrl+click** on a column adds it to `marked`, or takes it out when it is already there, and the bar does not move. The bar's own column is always searched, so Ctrl+click on it changes nothing.
- Landing on a match — a new search, F3, Shift+F3 — moves the bar without touching `marked` or the anchor.
- A grid rebuilt while a run is going keeps the marks of the columns it still has, by name, and the anchor with them; a column that is gone takes its mark with it. A new run makes a new grid and starts with none.

## What is drawn

- The header of the bar's column keeps `class:table.header class:cell.selected`.
- The header of every other marked column carries `class:table.header class:cell.marked`, a new class that is a dark background and quieter than the bar's reverse.
- The rule and the data cells are unchanged: a marked column's cells are not tinted.
- The Find prompt names the columns in scope: ` Find in Id: ` for one, ` Find in Id, Name: ` for two or three, and ` Find in 4 columns: ` for more, so it never eats the input line. ` Find in all columns: ` is unchanged.
- The objects picker's filter prompt follows the same rule: ` filter API Name `, ` filter API Name, Label `, ` filter 4 columns `, ` filter all columns `.
- The search line's `[x] all columns` flag is unchanged.

## Mouse

- `Application(mouse_support=...)` takes a condition that is true only while a table is on screen: the output view with its table on, or the objects picker with a table ready.
- The table panes handle a press of the left button:
  - a plain click on a data cell puts the bar on that cell and clears the marks;
  - a plain click on the header or the rule puts the bar on that column and leaves the row where it is;
  - Ctrl+click on any row of a column toggles that column and leaves the bar where it is.
- A click that falls outside the drawn columns does nothing.
- The wheel and the other buttons are not handled.
- Mouse support stays off in the main view, the text output, the fields picker, the cell dialog and the SQL Server view. While a table is on screen the terminal's own drag-select does not work there; Ctrl+C still copies a selection made in the Find line or the objects filter.
- On Windows the console's mouse input is turned on while a table is on screen, and the mode it had is put back afterwards: prompt_toolkit's Windows Terminal output only writes the escape codes that ask for mouse reporting, and the console still has to be told to hand mouse events to the record reader this tool uses.
- Ctrl+click works on Windows as well: the console's own mouse events carry the modifier flags, which prompt_toolkit's binding drops, so the interface reads them itself and passes them on to the pane.

## Keys

- Shift+Left and Shift+Right are bound in the output view while the table is on, and in the objects picker while its table is ready.
- Every other key keeps its meaning.

## Tests

- **Grid:** `extend_column` grows and shrinks the marked run from the anchor and stops at both ends; `toggle_column` adds and removes a column and leaves the bar alone, and does nothing on the bar's own column; a plain move clears the marks and moves the anchor; the search scans the marked columns and the bar's column, and every column under `all_columns`; `inherit` keeps marks by name and drops the rest; `column_at` and `row_at` map a pane position to a drawn cell and answer None outside it.
- **Views:** Shift+Right then typing narrows the output table by two columns; the same in the objects picker; plain Right clears the marks; the prompt names one column, several columns, and all columns.
- **Mouse:** a synthetic left click on a data cell moves the bar there and clears the marks; a click on the header keeps the row; Ctrl+click toggles the column; a click outside the columns does nothing; mouse support is on while a table is on screen and off in the main view.
- **Windows console:** the input mode turns mouse input on and Quick Edit off, and puts the mode back afterwards; a console mouse event carries its Ctrl flag through to the pane.
- The existing tests that pin the one-column search and the prompt wording stay green.

## Files

- `soqlrunner/tablegrid.py` — `marked`, `_anchor`, `extend_column`, `toggle_column`, `click`, `column_at`, `row_at`, the search scope, `inherit`, the header class.
- `soqlrunner/outputview.py` — passing the marks through a rebuild, and the click and prompt entry points.
- `soqlrunner/tui.py` — the Shift+Left / Shift+Right bindings, the click handler on the two table panes, the mouse-support condition, the two prompts, the `cell.marked` style.
- `soqlrunner/console_input.py` — the console's mouse input switch, and the Windows mouse events with their modifier flags.
- `tests/test_tablegrid.py`, `tests/test_tui.py`, `tests/test_console_input.py`.
- `README.md` — how to mark columns, and what the mouse does in a table.