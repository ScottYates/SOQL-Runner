# Hint lines that wrap

**Date:** 2026-12-22
**Status:** approved
**Fixes:** the sort key, and the keys after it, being invisible on a terminal narrower than the hint text.

## The problem

Every view draws its hint as one fixed line in a window one row high. prompt_toolkit cuts whatever falls past the width of the pane, and nothing says that it has been cut.

The output table's hint is 214 columns wide and `F1 sort` starts at column 176, so it is invisible at 80, 100, 120 and 160 columns. The objects picker's hint is 135 columns wide and `F1 sort` starts at column 101, so it is invisible at 80 and 100. The keys that were there before, `F12 clear filters` and `Esc back`, were cut the same way.

## What this does

- The hint of every view is wrapped to the width it is drawn at, over at most three lines. No key is cut without it showing.
- The parts of a hint are the ones the three spaces between them mark out, so a key and what it does are never split across lines. Every line starts with a space, the way the single line did.
- The hint window takes the rows the hint needs: one when it fits, up to three. A hint that would need more has its last line cut short with `...`.
- A pane whose hint wraps gives up a row or two.

## What does not change

- The keys themselves, their order and their wording.
- The status and search lines, the boxes and the rest of the layout.
- The sort, its marker and the blank-cell rule.

## How it is drawn

- `_wrap_hint(text, width)` in `soqlrunner/tui.py` returns the lines, at most `HINT_ROWS` of them.
- `HintLines`, a control beside `SlicedLines`, draws those lines and tells the window how many rows it needs through `preferred_height`, so the window sizes itself: `Window(HintLines(self._output_hint_text), height=Dimension(min=1, max=HINT_ROWS))`.
- The hint windows of the output view, the fields picker, the cell dialog, the objects picker and the SQL Server picker use it and take the rows their hint needs.
- The main view's hint stays one row. That view's layout is fixed at three rows above the boxes, the title, the status line and the hint, and the editor keeps its lines on a short terminal; its hint is 115 columns, so wrapping it would take a row from the boxes. It is still drawn through `HintLines`, so what shows is cut at a whole key rather than in the middle of one.

## Tests

- `_wrap_hint`: a short hint stays on one line; the parts are kept whole; a part too long for a line is cut short; no line is wider than the pane; a hint that needs more than three lines ends its third line with `...`.
- Interface: with the app drawn at 80 columns, `F1 sort` is on screen in the output table and in the objects picker.
