# SOQL Runner main screen layout

Date: 2026-12-17. Status: approved by Scott.

## Why

One request, in his words:

"Also, move the login and history boxes to be side by side, and make them
take up a full two thirds of the display top to bottom."

## Decisions taken with Scott

- The login box and the history box sit side by side.
- Together they take two thirds of the height between the title line and the
  status line, and the editor takes the remaining third.
- The login box takes one third of that row and the history box two thirds,
  because a saved query is much longer than a login name.
- The highlight in both boxes is fixed while the layout changes: the bar
  moves inside the visible page and the list scrolls only at the edges.
- This work is built before the table view work.

## What changes

### The main view

- The main view is the title line, then a row holding the login box and the
  history box side by side, then the editor box, then the status line and the
  hint line.
- The row of two boxes takes two thirds of the space between the title line
  and the status line; the editor box takes the rest.
- Inside the row the login box takes one third of the width and the history
  box two thirds.
- `LOGIN_ROWS` and `HISTORY_ROWS` go away. Each list fills its box, so a tall
  terminal shows many more logins and saved queries than before.
- The editor keeps a minimum of three lines. When the terminal is too short
  for that, the editor minimum wins and the row takes what is left.
- Each box keeps its own filter line at its top, its own border colour, its
  own focus behaviour and its own keys. Nothing about picking a login or a
  query changes.
- The fields view and the output view are untouched.

### The highlight in the two boxes

Both lists used `_slice_start`, which drew the window so the highlighted row
was the last one on screen once the highlight passed the first page: the bar
looked stuck at the bottom while the list scrolled under it. In a box two
thirds of the screen tall that is obvious.

- Each list keeps its own top row and moves it only when the bar would leave
  the visible page, the way the field picker does.
- Up and Down move the bar one row. Home and End jump to the first or last
  row and take the window to the top or the bottom.
- Typing in a filter still rebuilds the matches, and puts the bar and the
  window back at the top.
- `_slice_start` is then unused and is removed.

## Testing

New cases in `tests/test_tui.py`:

- The main view draws the login box and the history box on the same screen
  row, with the editor box below them.
- The row of two boxes takes two thirds of the height between the title line
  and the status line, and the editor takes the rest.
- The login box takes one third of the width of that row and the history box
  two thirds.
- With a long login list, Down moves the bar one row and the window stays
  put; the window scrolls only when the bar reaches the bottom edge; Up
  mirrors it; Home and End take the window to the top and the bottom.
- The same four checks for a long history list.
- A filter change puts the bar and the window back at the top in both boxes.
- The existing main screen tests stay green, including the one that checks
  the three boxes are drawn.

## Not in scope

- No change to the editor, the status line or the hint line.
- No new keys, and no change to what any key does.
- No change to the fields view or the output view.
- No resizing of the boxes from the keyboard.
