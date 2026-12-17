# SOQL Runner field picker navigation and select all

Date: 2026-12-17. Status: approved by Scott.

## Why

One request, in his words:

"in the schema selection, make up and down move the selection bar up or down
one.  page up and page down should move in pages.  add a select / deselect
all toggle."

Up and Down did move the highlight, but the list scrolled under it:
`_slice_start` drew the window so the highlighted row was the last one on
screen once the highlight passed the first page. The bar therefore looked
stuck at the bottom while the fields scrolled past it.

## Decisions taken with Scott

- Ctrl+A toggles select all and deselect all.
- Select all covers only the rows shown, so a filter narrows what it ticks.
- PageUp and PageDown move one screen of rows, whatever the terminal size.
- The bar moves inside the visible page; the list scrolls only when the bar
  reaches an edge.

## What changes

### The window and the bar

- The fields list draws `matches[_schema_top : _schema_top + height]` instead
  of the slice worked out from the index, and highlights the row at
  `_schema_index`.
- The pane height is recorded on each draw, the way `OutputView` records its
  own, so the key handlers know how many rows one screen holds. Before the
  first draw the recorded height is 1, so a page key moves one row rather
  than nothing.
- Up and Down move `_schema_index` by one and clamp it at the ends.
  `_schema_top` changes only when the bar would fall outside the window: it
  becomes the index when the bar is above the top, and `index - height + 1`
  when the bar is below the bottom.
- PageUp and PageDown move the index by one screen and move `_schema_top` by
  the same amount, then apply the same keep-visible rule. The bar therefore
  keeps its screen row while the list turns a page.
- Home and End go to the first or last row and put the window at the top or
  the bottom.
- Opening the view, showing a new schema and changing the filter reset the
  window to the top.
- The login and history boxes keep `_slice_start`; only the fields view
  changes.

### Select all

Ctrl+A in the ready state toggles the rows on screen:

- The rows are `_schema_matches`, so with a filter only the matching fields
  are covered.
- A field already in the query field list is never ticked, exactly as Space
  refuses it.
- When every tickable row shown is already ticked, Ctrl+A unticks those rows.
  Otherwise it ticks them all.
- Ticks the filter hides are left alone, so a select all inside a filter does
  not wipe earlier choices.
- The `N ticked` count on the status line is the feedback; no message is set.

### The other states

- While loading, the new keys do nothing.
- When the tool failed, PageUp and PageDown scroll the raw output by one
  screen, as Up and Down scroll it by one line.

### Keys and hints

- The hint line reads `Space tick   Ctrl+A all   Enter insert   Esc cancel
  Up/Down move   PgUp/PgDn page   Home/End jump   Ctrl+Q quit`.
- Ctrl+A replaces start-of-line in the filter while the picker is open, as
  Space and Enter already replace typing there.
- The README field picker table gains Ctrl+A and PageUp/PageDown, and says
  the bar moves inside the page.

## Testing

New cases in `tests/test_tui.py` (`FieldsViewTest`), with a helper that builds
a schema of many fields so paging has room:

- Down moves the bar one row with the window unchanged; the window scrolls
  only at the bottom edge; Up mirrors it.
- Down on the last row and Up on the first do nothing.
- PageDown moves one screen and PageUp moves back; both clamp at the ends;
  the bar keeps its screen row.
- Home and End put the window at the top and the bottom of a long list.
- Ctrl+A ticks every shown field and skips the ones already in the query; a
  second Ctrl+A unticks them.
- Ctrl+A with a filter ticks only the matching rows and leaves hidden ticks
  alone.
- Ctrl+A when every shown field is already in the query ticks nothing.
- PageUp and PageDown scroll the raw output in the failed state and do
  nothing while loading.
- The whole suite stays green.

## Not in scope

- No change to the login and history boxes.
- No range selection with Shift.
- No change to Space, Enter or Esc.
- No mouse support.
