# SOQL Runner keys, locked table header and save choice

Date: 2026-12-16. Status: approved by Scott.

## Why

Three requests, in his words:

1. "make home and end work in all views."
2. "in the table view, show the headers and lock them so they don't move."
3. "have the save option offer to save either the raw output or the table
   formatted output as a .csv"

## Decisions taken with Scott

- In the login filter, history filter and Find line, Home and End jump: the
  highlighted row goes to the first or last match, and the output view goes to
  the top or the bottom. They stop moving the cursor in those lines.
- In the SOQL editor Home and End stay line start and line end, and Ctrl+Home
  and Ctrl+End jump to the start and the end of the whole query.
- The column names and the rule line under them are the locked header.
- The locked header row is bold.
- Ctrl+S shows a choice: R saves the raw output as .txt, T saves the table as
  .csv, Esc cancels.
- The CSV holds the rows the pane is showing, so a search with F4 hide on
  writes only the matching records.
- The CSV is UTF-8 with a BOM, so Excel on Windows reads accented characters.

## 1. Home and End

| Where | Home | End |
| --- | --- | --- |
| Login box | first match | last match |
| History box | first match | last match |
| SOQL editor | line start, unchanged | line end, unchanged |
| SOQL editor, Ctrl+Home / Ctrl+End | start of the query | end of the query |
| Output, text | first line, stops following | last line, follows again |
| Output, table | first data row, stops following | last data row, follows again |

- The bindings are application level, so they win over the focused box's own
  Home and End, the same way the arrows already do in the table.
- `OutputView.scroll_home()` and `OutputView.scroll_end()` do the output side.
  Home turns following off, so new output does not pull the pane back to the
  tail; End turns it on again.
- In the table, top and bottom mean the first and last data row. The locked
  header is always on screen.

## 2. Locked table header

- The first two table lines, the column names and the rule, are drawn at the
  top of the pane whatever the scroll position. The data rows scroll under them.
- The pane holds two fewer data rows.
- The locked lines move sideways with the columns, so the columns stay aligned.
- They stay when F4 hides the rows that do not match, and a search hit in the
  header is still marked.
- Scrolling, PageUp and PageDown, following the tail and revealing the current
  match count data rows only. A match in the locked header needs no scroll.
- The header row carries `class:table.header`, which is bold.

## 3. Save choice

- Ctrl+S opens the offer instead of saving at once. The hint line reads
  `Save: R raw output (.txt)   T table (.csv)   Esc cancel`.
- R saves the raw output exactly as before. T writes `soql-output-<stamp>.csv`
  into the same folder, creating it when it is missing and adding a counter to
  the name when the file exists. Esc closes the offer and stays in the output
  view. Any other key closes the offer too and is swallowed, so nothing is
  typed into the Find line by accident.
- The offer closes when the output view is left or opened again.
- The CSV has one header row of column names and one row per record the pane is
  showing: every record when nothing is hidden, and only the matching records
  when F4 hide is on with a search. The search flags in force, case and regex,
  are the ones used. The rule line is not written.
- Cells are the table's own cells, written with Python's `csv` writer: comma
  separated, quoted only where needed, CRLF line endings, UTF-8 with a BOM.
- When the output holds no JSON list of records, T writes nothing and the flags
  line says `not a JSON list of records`.

## Testing

- Home and End on the login list and the history list go to the first and last
  match; Ctrl+Home and Ctrl+End in the editor go to the start and end of the
  query; Home and End in the output view go to the top and bottom in both text
  and table mode, and Home stops following.
- The locked header: the two lines are the first two drawn rows at the top, in
  the middle and at the bottom of the scroll; they move sideways with the data;
  they stay when F4 hides the rows that do not match; the header row is bold;
  the data area is two rows shorter; a page scroll moves by the data height.
- The save choice: Ctrl+S opens the offer and writes nothing; R writes the raw
  .txt; T writes the .csv with the column names and the records; Esc cancels
  and stays in the output view; another key cancels and is not typed into the
  Find line; T on output that is not JSON writes nothing and says so.
- The CSV: the BOM is there, the cells are quoted where needed, and only the
  shown rows are written when F4 hide is on with a search.
- The whole suite stays green.

## Not in scope

- No sideways scrolling in the text view.
- No CSV options in the config file: the delimiter and the encoding are fixed.
- The offer is a key choice on the hint line, not a separate screen.
