# SOQL Runner column widths: auto-size, hotkeys and saved sizes

Date: 2026-12-17. Status: approved by Scott.

## Why

Three requests, in his words:

"next add a hotkey to grow or shrink the width of the current field.  Add logic to auto-size the fields up to the width limit.  Save the field sizes when exiting along with the soql history."

"in the auto calculation logic, If there is room to expand long fields past the current column width, do so until the fields are too wide to display them all on one screen."

## Decisions taken with Scott

- A column starts at its widest cell capped at 30, as today, and is then
  widened from the left for as long as every column still fits on one screen.
- A column that cannot be widened without pushing the table past the pane
  keeps the 30 cap, and the pass carries on with the columns after it.
- Ctrl+Right grows the column under the bar and Ctrl+Left shrinks it, one
  column per press. Ctrl+0 puts that column back to automatic.
- Ctrl+0 does not reach the application on Windows today, so the key reader
  learns to deliver Ctrl+digit.
- A manual width may go past 30, up to the width of the pane.
- A manual width belongs to a login and a column name, and is saved in the
  history file when the application exits.

## What changes

### The automatic width

- The natural width of a column is its widest cell or its name, with no cap.
- Every column starts at its natural width capped at 30, which is what the
  table does today.
- Then, from the left, a column whose natural width is larger is widened to
  it, as long as the whole table, every column's width plus the ` | ` gaps,
  still fits the pane. A column that would push the total past the pane keeps
  the cap and the pass carries on with the columns after it.
- The total never passes the pane, so while the automatic widths hold every
  column is on one screen and nothing scrolls sideways. When the columns do
  not fit even at the cap, the table scrolls sideways as it does today.
- The widths are worked out again whenever the pane width changes. Before the
  table has been drawn, and so has no pane width yet, the capped widths are
  used.

### The manual width

- Ctrl+Right and Ctrl+Left, while the table is on, change the width of the
  column under the bar by one. A column can be made as narrow as 1 and as wide
  as the pane.
- A manual width wins over the automatic one and stays until Ctrl+0 puts that
  column back to automatic. A column with a manual width counts at that width
  when the automatic rule works out whether the rest of the table still fits.
- A manual width belongs to the column's name, so it survives more output
  arriving, the table being rebuilt, and leaving the output view and coming
  back to it.
- A manual width wider than the pane is drawn at the pane width, so a column
  can never be pushed off the screen by its own width. Growing starts from the
  width the column is drawn at, so a column held in by a narrower pane grows
  from the width it is shown at.

### The keys

- The three keys are bound in the output view while the table is on, beside
  the keys that move the bar.
- Ctrl+0 does not reach the application on Windows: the console reports an
  empty character for Ctrl and a digit, and prompt_toolkit's key record reader
  drops it. `soqlrunner/console_input.py` gains
  `ctrl_digit_presses(virtual_key_code, control_key_state)`, shaped like
  `shift_f3_presses`: Ctrl with a digit key from 0 to 9 and no other modifier
  gives the matching `Keys.Control0` to `Keys.Control9` press, and anything
  else gives None. Only Ctrl+0 is bound.
- On a terminal that does not send Ctrl+0 the reset key does nothing. Growing
  and shrinking are unaffected.

### Where the widths live

- `TableGrid` owns them: the manual widths by column name, and the automatic
  rule. `display_width` answers the manual width when there is one.
- `OutputView` keeps the manual widths across rebuilds and hands them to each
  new grid, because a new grid is built every time more output arrives.
- The Tui keeps the manual widths for the current login, loads them when a
  login is picked, hands them to each new output view, and writes them back
  into the history when the application exits.

### Saving

- `History` gains the widths of each login, kept in that login's own section
  beside its queries: one option per column, the key `width.` followed by the
  column name, the value the width. A key that begins with `width.` is a
  width; every other key stays a query, exactly as today, so a query saved under
  a key that is not a number still loads.
- The column name in the key is percent-encoded, so it can never hold a `=`, a
  `:` or a line break, each of which would end the key when the file is read
  back. An ordinary name is written as it is, so the file stays readable.
- `quit()` saves the history file with the widths in it, so Ctrl+Q and Ctrl+C
  both save. A file that cannot be written is reported on the status line, as
  the history save after a run already is.
- `clear(login)` forgets that login's widths along with its queries.
- A column with no manual width is not written, so a history file that has
  never had a width set stays as it is.
- A login that has widths is written even when it has no queries left.

### Hints and README

- The output hint line gains the three keys while the table is on.
- The README gains a short section on the width rule, the three keys and where
  the sizes are saved.

## Testing

New cases in `tests/test_tablegrid.py`:

- The natural width is uncapped and the automatic width starts at the cap.
- A column is widened when the whole table still fits the pane.
- Nothing is widened when the table does not fit even at the cap.
- A column that would not fit keeps the cap, and a narrower column after it is
  still widened.
- The total never passes the pane.
- The widths are worked out again when the pane width changes.
- A manual width wins over the automatic one.
- Growing and shrinking move by one and stop at 1 and at the pane width.
- Reset puts the column back to automatic.
- A manual width wider than the pane is drawn at the pane width.
- A manual width survives a grid built from the same columns.

New cases in `tests/test_outputview.py`:

- The manual widths carry over when more output rebuilds the table.
- The three methods change the column under the bar.

New cases in `tests/test_history.py`:

- The widths round trip through save and load.
- A key beginning with `width.` is read as a width, and every other key is
  still read as a query.
- A login with widths and no queries is still written.
- A column name holding `=`, `:`, a backslash or a line break round trips.
- `clear` forgets the widths.
- A file with no widths loads as no widths.

New cases in `tests/test_console_input.py`:

- `ctrl_digit_presses` gives `Control0` for Ctrl+0 and `Control9` for Ctrl+9.
- It gives None for a digit without Ctrl, for any other key, and when Alt or
  Shift is held as well.

New cases in `tests/test_tui.py`:

- Ctrl+Right and Ctrl+Left change the width of the column under the bar, and
  Ctrl+0 puts it back.
- The width survives leaving the output view and coming back to it.
- Quitting writes the widths into the history file.

The whole suite stays green.

## Not in scope

- No hiding of a column, no reordering of the columns, and no width for the
  text view.
- No width saved per query or per table; a width belongs to a login and a
  column name.
- No change to the CSV, to the cell dialog or to the search.
