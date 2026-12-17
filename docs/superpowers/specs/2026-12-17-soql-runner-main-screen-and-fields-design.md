# SOQL Runner main screen: one third row, history preview, field picker removal

Date: 2026-12-17. Status: approved by Scott.

## Why

Three requests, in his words:

"make the login and history only 1/3 height so there is more room for the SOQL window"

"also, when selecting history, have each one appear in the SOQL window fully when the cursor is over an item in history."

"have the schema picker allow removing existing fields.  have it count existing fields as "ticked""

## Decisions taken with Scott

- The row of login and history takes one third of the height between the title
  line and the status line, measured the same way the two thirds was; the
  editor takes the other two thirds.
- On a short terminal the row keeps four rows whenever there is room for
  them, and the editor keeps its three lines.
- The history preview never overwrites text he typed or picked with Enter: it
  shows a query only while the editor is empty or already holds a preview.
- Fields already in the query open ticked in the field picker, and Space can
  untick them, which marks them for removal.
- Ctrl+A works on every row shown, existing fields included.
- Removing every field is allowed; the field list is left empty.

## What changes

### The split

- The row of two boxes takes one third of the space between the title line and
  the status line, and the editor box takes the other two thirds. Measured:
  40 rows gives a row of 12 and an editor of 25, 30 rows 9 and 18, 24 rows 7
  and 14, 20 rows 5 and 12, 16 rows 4 and 9.
- The row is given an exact height, not a weight. prompt_toolkit hands out
  every child's minimum first and only then shares what is left by weight, so
  weights of 1 and 2 give 13 and 24 at 40 rows rather than 12 and 25, and at
  12 rows they leave the row a single line. An exact height gives the split
  that was asked for.
- The editor keeps its three lines: the row never asks for more than the space
  left once the editor has its five rows, three lines of text and two borders.
- On a short terminal the row keeps four rows, which is its border, its filter
  line, one line of the list and its border, whenever there is room for that.
  So at 14 rows the row is 4 and the editor 7, at 13 rows 4 and 6, and at 12
  rows 4 and 5, exactly as today. Below 12 rows nothing changes: the boxes are
  not drawn at all, as they are not today.
- Every box prefers every row it is offered. prompt_toolkit stops growing a
  container at its preferred size in the render it makes while the application
  is closing, so a box that states only a small preferred size is drawn short
  in that last frame and records the wrong height. Today that last render
  draws nothing at all, which is why it has gone unnoticed.
- `TwoThirdsRow` becomes `OneThirdRow`.
- Inside the row nothing changes: the login box takes one third of the width
  and the history box two thirds, 27 and 53 columns on an 80 column terminal.
- Each box keeps its filter line, its border colour, its focus behaviour and
  its keys.

### The history preview

- The preview is a state, not a one-off write. It starts when the editor is
  empty and the bar sits on a history item, and it carries on for as long as
  the editor holds exactly the text the preview last wrote.
- While it is on, the editor shows the whole query under the bar, scrolled to
  its start.
- It stops the moment the editor holds anything else: text typed in the
  editor, or a query put there by Enter on a history row. Enter stops it even
  though the text is the one the preview wrote, because from then on the text
  is his. It starts again only when the editor is empty again.
- The preview follows every move of the bar: Up and Down, Home and End, a
  change in the history filter, and landing on the first item after a login is
  picked.
- With no history row showing, because the filter matches nothing, nothing is
  written and the editor keeps what it holds.
- Leaving the history box with Esc leaves the previewed text in the editor,
  because the editor was empty before the preview began. If the focus comes
  back to the history box and the text has not been touched, the preview
  carries on following the bar.
- Nothing about the login box changes.

### The field picker

- A field already in the query opens ticked, drawn with the same `[x]` as a
  new tick, so the list shows the query's fields as they are. Its name keeps
  the dim style, so it can still be told from a field that is not in the query
  yet.
- Space on a field in the query unticks it, which marks it for removal; Space
  again puts it back. An unticked field in the query shows `[ ]` and keeps the
  dim name. The `[-]` box goes.
- Ctrl+A works on every row shown, fields in the query included. When every
  row shown is ticked it unticks them all, which marks the ones in the query
  for removal; otherwise it ticks them all, which clears any removal mark.
- Enter applies both changes: the fields marked for removal come out of the
  query, then the newly ticked fields go in, in schema order. The cursor sits
  after the last field added, or at the end of the field list when only
  removals were made.
- Removing every field is allowed. The field list is left empty, as in
  `SELECT  FROM Account`, and the query is his to fix.
- When Enter would neither add nor remove anything, it changes nothing and
  the picker says "Nothing to change." Three messages go: "X is already in
  the query.", "Tick at least one field with Space." and "Those fields are
  already in the query."
- The status line counts the fields the query would hold if Enter were pressed
  now: the fields in the query that are not marked for removal, plus the newly
  ticked ones.
- The hint line reads "Space tick / untick   Ctrl+A all   Enter apply   Esc
  cancel" in place of the old wording.
- `soqlrunner/soql.py` gains `remove_fields(query, names)` beside
  `add_fields`. It takes whole trimmed parts of the field list out of the
  query, whatever their case, keeps the rest in their order and the
  whitespace around the list, and returns the new query and the cursor spot,
  which is the end of the field list. None comes back when the query has no
  table or when nothing was removed, so the caller can tell that nothing
  changed.
- `add_fields` gives an empty field list one space on each side of the names
  it adds. The whitespace of an empty list is both the lead and the trail, so
  adding to `SELECT  FROM Account` used to wrap the names in it twice.

## Testing

New cases in `tests/test_tui.py`:

- The row takes one third of the height between the title line and the status
  line and the editor two thirds, at 40, 24 and 16 rows.
- The editor keeps its three lines at 12 rows and the row keeps its four.
- The login box still takes one third of the width of the row.
- Moving the bar over a history item fills an empty editor with that query.
- A long query appears whole in the editor, wrapped, not cut.
- A query typed in the editor is left alone when the bar moves.
- A query picked with Enter is left alone when the bar moves.
- The preview keeps following after it has written once.
- A filter that matches nothing leaves the editor alone.
- Leaving the history box leaves the previewed text in the editor.
- A field already in the query opens ticked.
- Space unticks a field in the query and Space again puts it back.
- Enter removes the fields marked for removal and adds the newly ticked ones.
- Ctrl+A covers the fields in the query.
- Removing every field leaves an empty field list.
- Enter with nothing to add and nothing to remove says "Nothing to change."

New cases in `tests/test_soql.py`:

- `add_fields` puts one space on each side of the names when the list is
  empty and holds two spaces.
- `remove_fields` takes a name out of the field list and leaves the rest.
- It matches whatever the case.
- It takes several names at once and keeps the order of what is left.
- It keeps the whitespace around the list, including a line break before FROM.
- Removing everything leaves an empty list.
- A name that is not there changes nothing and returns None.
- A query with no table returns None.

The whole suite stays green.

## Not in scope

- No change to the output view, the table view or the cell dialog.
- No new keys in any view, and no change to what an existing key does outside
  the three areas above.
- No reordering of the fields in the query, and no editing of the query from
  the field picker beyond adding and removing fields.
- No resizing of the boxes from the keyboard.
- No change to what happens below 12 rows, where the boxes are not drawn.
