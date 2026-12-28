# The fields header and the active panel

**Date:** 2026-12-28
**Status:** approved
**Builds on:** `2026-12-28-soql-runner-column-filter-design.md`, whose fields column cursor this makes visible in the list

## What this adds

1. The fields picker draws its three column names at the top of the pane with a rule under them, and they stay there while the list scrolls.
2. The header marks the column the cursor is on, so the column the filter matches can be seen in the list and not only in the filter prompt.
3. In the main view the active panel is unmistakable: the other two are dimmed and the active one carries a marker in its title.

## Scope

In: the fields picker pane, and every box drawn by `BoxedArea` — login, history, editor, output, fields, objects, cell and SQL Server.

Out: the objects picker and the output table, which already draw a header and a rule; the sort markers; the hint and status lines; the colours of what a box holds.

## The fields header

- One header line names the three columns in the order `FIELDS_COLUMNS` gives them, laid out exactly like a field row: the five columns the tick box occupies stay blank, then `API Name` padded to the name width, two spaces, `Type` padded to the type width, two spaces, `Label`.
- A rule of dashes sits under it, as wide as the row area and cut the same way.
- Both are **frozen**: they are drawn first on every draw, whatever the list is scrolled to.
- The pane spends two rows on them. `_schema_height`, which the page keys and the reveal use, becomes the rows left for fields: the pane's height less two, and never less than one.
- A pane too short for both shows what fits: a one-row pane shows the header alone, and the fields get no rows.
- The column the cursor is on is marked in the header with the classes the table views use for the bar's column: `class:table.header class:cell.selected`. The other two carry `class:table.header` alone. The mark follows the cursor, and stays on the cursor's column while F7 has the filter matching every column.
- The header is drawn only in the ready state. The loading line and the failed output keep the whole pane, and `(no match)` still shows under the header.

## The active panel

- Every box that **can** take the focus and has not got it is drawn dim, with no colour: its border carries `class:idle`, which is `dim` alone, and the box name keeps `class:label`.
- A box that never takes the focus keeps its own colour: the output box, the cell box and the configuration-problem box are alone on their screen, so there is nothing to tell them apart from and dimming them would only make them dull.
- The focused box keeps its own colour and its bold border, and its title carries a marker: `┌─ ▶ Login ───` in place of `┌─ Login ───`. The marker is part of the label, so it is clipped with it on a narrow box and dropped when there is no room.
- The marker is drawn in the box's own border class, so it reads as part of the box rather than as text inside it.
- Each area's colour stays on `class:border.<area>`, which the never-focused boxes still use, and `class:border.<area>.focus` is that colour in bold, which is where the focused box is now seen.

## Tests

- **Fields:** the header names the three columns; the header and the rule are the first two rows; they stay while the bar moves down and while the list scrolls; the cursor's column is marked and the mark follows Left and Right; the pane spends two rows on them, so a five-row pane shows three fields and the page keys move by three; a one-row pane shows the header alone; the loading and failed panes draw no header; `(no match)` sits under the header.
- **Boxes:** the focused box carries the marker and the unfocused ones do not; the border of a box that can take the focus and has not got it is dim and carries no colour; a box that never takes the focus keeps its colour; each area's colour is on its `.focus` class; a narrow box clips the marker with its name.
- The existing tests that pin the old look — the fields row counts and offsets, the border classes and the per-area colours — are rewritten to the new rule.

## Files

- `soqlrunner/tui.py` — the fields header and rule, `_schema_height`, the border styles and the title marker.
- `tests/test_tui.py`.
- `README.md` — the fields header, and what marks the active panel.