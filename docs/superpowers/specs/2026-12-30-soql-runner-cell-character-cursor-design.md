# A character cursor in the cell dialog

**Date:** 2026-12-30
**Status:** approved

## What this adds

A cursor in the cell dialog. It sits on one character of the value, and a line under the value says what that character is: the character itself when it has a glyph, its code point, its number, whether it is ASCII, and its Unicode name.

## Why

- The dialog already marks spaces, tabs and non-ASCII characters, but it does not say which one a mark stands for. A grey cell may be a space, a tab, or a no-break space, and an amber one may be an accented letter or a mangled byte.
- Reading the code point and the name is the only way to tell.

## The cursor

- It starts on the first character of the value when the dialog opens.
- The character under it is drawn with the selected class, on top of the mark it already has, so it can be found at a glance and still shows what kind of character it is.
- It never sits on a line break, which is not drawn.
- The pane scrolls just far enough to keep the line the cursor is on in view, so the cursor cannot be lost off screen.
- An empty cell has no cursor: the dialog shows `(empty)` and the inspector line says `the cell is empty`.

## The inspector line

- It sits between the value and the legend.
- The wording is `<glyph>  U+XXXX  <number>  ASCII|non-ASCII  <NAME>`, as `é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE`.
- A character with no glyph - a space, a tab, a control - has no glyph slot: `U+0009  9  ASCII  CHARACTER TABULATION`.
- A control character is named by its Unicode alias, since Unicode gives it no name of its own; a character with no name at all ends at the code point.
- A character is ASCII when its number is under 128, which is the rule the marks already use.

## The keys

- Left / Right move one character, crossing line breaks.
- Up / Down move one line, keeping the place in the line where the line is long enough.
- Home / End go to the first or last character of the cursor's line.
- Ctrl+Home / Ctrl+End go to the first or last character of the value.
- PgUp / PgDn move a pane of lines.
- Enter and Esc still close the dialog, and every other key is still swallowed.

## Where the code goes

- `soqlrunner/celltext.py`, which knows nothing about a terminal:
  - `describe_char(char)` - the inspector wording
  - `line_spans(value, width)` - where each wrapped line starts and ends in the value
  - `marked_line(line, cursor=None)` - the marks, with the character at `cursor` carrying the selected class as well
- `soqlrunner/tui.py`:
  - `_cell_index`, `_cell_width` and `_cell_empty` state, set when the dialog opens
  - the keys above, replacing the scrolling they used to do
  - `_cell_rows()`, which keeps the cursor in view and marks it
  - `_cell_inspect_text()` and a line for it in the cell view
  - the hint line
- `tests/test_celltext.py` and `CellDialogTest` in `tests/test_tui.py`.
- `README.md` - the cell dialog section.

## Tests

**The rules**

- `describe_char` for a letter with a glyph, a non-ASCII letter, a space, a tab and a character with no name.
- `line_spans` for wrapped lines, for a line break, and for an empty line.
- `marked_line` with no cursor, with the cursor on a plain character, on a marked one, and past the end.

**The dialog**

- The cursor starts on the first character.
- Right and Left move it, and it stops at both ends.
- The character under it is drawn as selected.
- Down moves it a line and the pane follows.
- Home, End, Ctrl+Home and Ctrl+End go where they say.
- The inspector line names the character under the cursor.
- An empty cell has no cursor and says so.
- The hint line names the new keys.

## What is not touched

- The marks, the legend, and the way the value is wrapped.
- The keys that close the dialog, and the catch-all that keeps every other key out of the Find line.
- The table, the search and the cell title.

## Files

- `soqlrunner/celltext.py`
- `soqlrunner/tui.py`
- `tests/test_celltext.py`
- `tests/test_tui.py`
- `README.md`
