# SOQL Runner position info in the output border

Date: 2026-12-16. Status: approved by Scott.

## Why

One request, in his words:

"show where we are in the table and output display, and give current line
numbers and opsition info in the border"

## Decisions taken with Scott

- The border shows the range, the total and a percent: `lines 7-35 of 102  34%`.
- It also carries a position word: `top`, `bottom` or `following`.
- In the table it counts data rows, so the locked header and rule are not
  counted: `rows 7-35 of 40`.
- The total is the rows being shown, so with F4 hide on it counts the shown
  rows rather than everything captured.
- The sideways offset is included: `col +16` appears in the table when it is
  scrolled sideways.

## What changes

### The text

On the right of the output box's top line, in both modes:

```
┌─ Output - ABC-DEV-UAT    exit 0 in 0.1s ────── lines 7-35 of 102  34%  bottom ─┐
```

- Text mode says `lines`, table mode says `rows`.
- The percent is the last row on screen over the total, the way vim shows it.
  Everything on screen reads 100%.
- The word is `following` while the pane tracks the tail, `top` at the first
  row, `bottom` on the last page when it is not following, and nothing in
  between.
- `col +N` is added in the table when it is scrolled sideways.
- An empty output shows `0 lines` or `0 rows`.

### When the border is too short

The parts are separated by two spaces, which is what lets the usual label fit
an 80-column terminal beside the title. When it still does not fit, the least
important parts are dropped rather than cut in the middle of a word: the
position word goes first, then the sideways offset, then the percent. The range
of lines or rows is always kept and is clipped with an ellipsis only when even
that does not fit. With fewer than nine columns left the label is dropped
entirely.

### How it is built

- `OutputView.position()` returns a `Position` with the first row, the last row,
  the total, the percent, the word and the sideways offset. It recomputes from
  the current scroll state and the last known pane height, so the border is
  right on the frame the pane scrolls.
- `BoxedArea` gains an optional right-hand label, used only by the output box.
  The other three boxes draw exactly as they do now. The label is asked how
  much room it has, so it can drop parts that do not fit.
- No gutter and no line numbers inside the pane. The flags line is unchanged.

## Testing

- The range, total, percent and word at the top, in the middle, at the bottom
  and while following.
- The total counts the shown rows under F4 hide.
- The table counts data rows only, and reports the sideways offset; the text
  view reports none.
- An empty output.
- The border text for a long output, the label sitting at the right end, a
  narrow border dropping it, and the login box unchanged.
- The whole suite stays green.

## Not in scope

- No line numbers inside the pane.
- No position info on the three boxes of the main screen.
- No change to the flags line or the hint line.
