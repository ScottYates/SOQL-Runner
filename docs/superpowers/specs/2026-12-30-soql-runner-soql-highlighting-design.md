# Syntax highlighting in the SOQL box

**Date:** 2026-12-30
**Status:** approved

## What this adds

The SOQL box colours the query as you type it. Keywords, strings and numbers are picked out in the tool's own colours; every other character, field names and table names included, is left as it is.

## Why

A long query is read as much as it is written. The tool already colours what it can - the boxes, the matches in the filters, the rows of the table - and the query itself is the one piece of text on screen that is all one colour.

## What is coloured

- **Keywords.** Every word of every entry in `complete.KEYWORDS`, so `GROUP BY` colours both of its words. The match ignores case, so `select` and `SELECT` are coloured alike.
- **Strings.** From an opening quote to its closing quote, with a quote written as `\'` inside it. A string that is never closed colours to the end of the text, and a string may run over more than one line.
- **Numbers.** Whole numbers, decimals, and a date such as `2026-01-01`, which is one number rather than three.
- Nothing inside a string is a keyword or a number: the whole string is one colour.
- A name is never coloured as a number. The digits inside `Amount1__c` belong to the name.

## Colours

The three kinds use the tool's own palette, so they sit with the other boxes:

- `soql.keyword` - cyan, bold
- `soql.string` - green
- `soql.number` - yellow

## Where it applies

- Only the SOQL box. The login, history, filter and search boxes are untouched.
- A saved query put into the box from the history is coloured too, because it is the same box.
- The highlighting is worked out from the text alone. It reads nothing from the cache and asks for nothing, so it needs no refresh when the login or the table changes.

## Where the code goes

- `soqlrunner/highlight.py`, a new module:
  - the keyword words, taken from `complete.KEYWORDS` so the two never drift apart
  - `tokens(text)`, which splits a query into the pieces to colour
  - `SoqlLexer`, a prompt_toolkit `Lexer` built on it
- `soqlrunner/tui.py`:
  - the editor `TextArea` is given `lexer=SoqlLexer()`
  - `STYLE` gains `soql.keyword`, `soql.string` and `soql.number`
- `tests/test_highlight.py` - the tests of the tokens and of the lexer.
- `tests/test_tui.py` - that the editor carries the lexer.
- `README.md` - one paragraph in the guide.

## Tests

- **Keywords:** `select` and `SELECT` are keywords; a word that is not one is plain.
- **Strings:** a quoted string is one piece; `\'` does not end it; an unclosed string runs to the end; a keyword inside a string is not a keyword.
- **Numbers:** a whole number, a decimal and a date are each one piece; digits inside a name are not a number.
- **Lines:** the lexer answers for the first line, a later line, and a line past the end.
- **The editor:** the SOQL box carries the lexer and a typed query comes back coloured.

## Known limit

A field or table whose name is a keyword word, such as a field called `Order`, is coloured as a keyword. Telling the two apart would need the cache, and the highlighting is deliberately kept to the text.

## Files

- `soqlrunner/highlight.py`
- `soqlrunner/tui.py`
- `tests/test_highlight.py`
- `tests/test_tui.py`
- `README.md`