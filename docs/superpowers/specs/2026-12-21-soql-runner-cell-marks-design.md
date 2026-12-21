# SOQL Runner cell marks — design

**Goal:** the full-screen cell dialog marks the characters that are easy to miss — spaces and tabs on a slightly lighter grey, non-ASCII characters on amber — and says what the marks mean in a legend under the box.

## What is marked

| Character | Background |
| --- | --- |
| the plain space and the tab | `#3c3c3c` |
| any character above U+007F | `#6b4f1d` |
| everything else | none |

A run of the same kind is drawn as one fragment. Only the cell dialog marks anything: the table, the search line and the other views are untouched.

## The legend

A new line under the box, above the key hints, shown in every cell dialog: a grey swatch labelled `space or tab` and an amber swatch labelled `non-ASCII`. The swatches use the same two style classes as the value, so the legend cannot drift from what the value shows.

## What the dialog shows

The dialog keeps every character of the value. Today's `wrap_text` rebuilds each line from `paragraph.split(" ")`, which drops the leading spaces of a line and the space a line is broken at, so marking spaces would show less than the value holds. The dialog uses a wrapping of its own: a line is broken at the width, after the last space inside it when there is one, and no character is dropped. `wrap_text` itself is unchanged.

A line break in the value still starts a new line and is not marked.

## How it is built

- `soqlrunner/celltext.py` (new) holds the two rules that can be wrong: `wrap_value(text, width) -> list[str]` and `marked_line(line) -> StyleAndTextTuples`. The two style class names, `SPACE` and `NON_ASCII`, are constants there, so the legend and the value cannot drift apart.
- `soqlrunner/tui.py` adds `"cell.space": "bg:#3c3c3c"` and `"cell.nonascii": "bg:#6b4f1d"` to `STYLE`, builds the dialog's rows with `wrap_value` and `marked_line`, and adds `_cell_legend_text` and its `Window` to the cell view, between the box and the hint line.

## Tests

- `tests/test_celltext.py` covers `wrap_value` — every character kept, leading spaces kept, a break after a space, a long word broken at the width, a line break in the value, empty text — and `marked_line` — each kind of character, runs merged, an empty line.
- `CellDialogTest` gains cases for a space in the value, a non-ASCII character in the value, and the legend line.

## What does not change

- The table, the search and its keys, the dialog's keys and its title (`Name    row 3 of 40    128 characters`).
- Every other colour in the interface.
