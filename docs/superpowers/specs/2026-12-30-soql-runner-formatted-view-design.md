# A formatted view of the output

**Date:** 2026-12-30
**Status:** approved

## What this adds

A third view of the output, between the raw text and the table. F5 cycles raw, formatted, table, and back to raw.

The formatted view shows the same output with every JSON value in it laid out over several lines and the colons of each block of members lined up. Text that is not JSON is left exactly as it was.

## Why

- JSON printed on one line, or with one key per line, is hard to read: the values do not start at the same column.
- The table answers "what are the records" and the raw text answers "what did the script print"; neither shows the JSON itself laid out.

## The three views

- **raw** - the lines the script produced, as they came.
- **formatted** - those lines with every JSON value in them laid out and its colons aligned.
- **table** - the records as a grid, as before.

F5 goes from one to the next and round again. A view that cannot be shown is skipped with a note: output that holds no JSON list of records cannot become a table, so the cycle says `not a JSON list of records` and moves on to the raw text.

## What formatted does

- Every `[` or `{` that decodes as JSON is laid out with `json.dumps(value, indent=2)`, its keys in the order they came.
- The members of a block - consecutive lines at the same indent - have their keys padded so the colons sit in one column, with one space before each value.
- Everything outside those values is left alone, character for character.
- Characters outside ASCII are kept as they are.
- The search, the scroll and the match count run over what is drawn, so they work in this view as they do in the raw one.

## Where the code goes

- `soqlrunner/jsonformat.py`, which knows nothing about a terminal:
  - `formatted_lines(lines)` - the lines of the output with its JSON laid out and aligned
- `soqlrunner/outputview.py`:
  - `formatted`, the buffer that holds the laid-out text, and `text`, the buffer the text view draws
  - `toggle_view()`, the cycle, beside the `toggle_table()` that stays for the table alone
- `soqlrunner/tui.py`: the F5 binding, and the option row naming the view it is on.
- `tests/test_jsonformat.py`, `tests/test_outputview.py` and `tests/test_tui.py`.
- `README.md` - the output view section.

## What is not touched

- The raw text, the table, the search flags and the save actions.
- The cell dialog.

## Files

- `soqlrunner/jsonformat.py`
- `soqlrunner/outputview.py`
- `soqlrunner/tui.py`
- `tests/test_jsonformat.py`
- `tests/test_outputview.py`
- `tests/test_tui.py`
- `README.md`