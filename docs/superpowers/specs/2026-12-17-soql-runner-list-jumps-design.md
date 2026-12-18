# SOQL Runner list jumps — design

**Goal:** Ctrl+Home and Ctrl+End take the bar to the start and the end of every list and pane in the tool, so a long list can be crossed without paging.

## The keys

| Where | Ctrl+Home | Ctrl+End |
| --- | --- | --- |
| login list | the first matching login | the last matching login |
| history list | the first row | the last row |
| field picker | the first field, or the top of the tool's output when the request failed | the last field, or the bottom of that output |
| objects picker | the first object, or the top of the tool's output when the request failed | the last object, or the bottom of that output |
| output, as text | the top of the output | the bottom, following the tail again |
| output, as a table | the bar on the first row, the column unchanged | the bar on the last row, the column unchanged |
| cell dialog | the top of the value | the bottom of the value |
| editor | the start of the query | the end of the query |

The editor already has both keys and keeps them.

## What does not change

- Home and End keep doing what they do today: the first and last match in a list, the top and the bottom of the output, and the first and last **column** in the table. In the table Ctrl+Home and Ctrl+End are the row keys, because the two pairs would otherwise say the same thing.
- No other key, no layout and no other view changes.

## How it is built

- `TableGrid.jump_row(last)` puts the bar on the first or the last row shown and reveals it, leaving `column_index` alone. `OutputView.select_row_edge(last)` hands it to the grid and does nothing in the text view, exactly as `select_column_edge` does.
- `Tui._jump_cell(last)` sends the cell dialog to the top or the bottom. The rows clamp the offset to what the wrapped value holds, so a large number is the bottom.
- Every other list already has a method that jumps to its first or last row — `_jump_highlight`, `_jump_field`, `_jump_object`, `scroll_home` and `scroll_end` — so the new keys are bound to those rather than to new code.
- The bindings are application-level and carry the same filters as Home and End, so they win over the filter line's and the Find line's own keys and never reach the editor.

## The keys on Windows

Nothing has to be added to the console reader: prompt_toolkit's key-record reader already turns the console's Home and End with Ctrl, virtual key codes 36 and 35, into `Keys.ControlHome` and `Keys.ControlEnd`.
