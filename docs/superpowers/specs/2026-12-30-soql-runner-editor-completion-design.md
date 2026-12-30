# Field-name completion in the SOQL editor

**Date:** 2026-12-30
**Status:** approved

## What this adds

While a SOQL query is typed in the editor on the main screen, a list of completions drops down under the cursor. It offers the field names of the table the query names, the table names of the login, and the SOQL keywords. What is typed picks them with the fuzzy match every filter box in this tool already uses, so `bpc` finds `BillingPostalCode`.

## Why

The tool already knows the fields of a table and the objects of a login: F7 and F8 fetch them and keep them for a day. Writing a query still means remembering every API name, and a name that is one letter off is only found when the script fails. The cache is there, so the editor can offer what it holds.

## What is offered

- **Field names** - the fields of the selected login and the table the query names, when that entry is in the cache. The table is the word after the first `FROM` that is not inside a quoted string or a subquery, the same one F7 reads.
  - The table has to be in the query already, the way F7 needs it. A query typed from nothing offers keywords and table names until its `FROM` is written; a query that names a table offers that table's fields wherever the cursor is.
- **Table names** - the objects of the selected login, when that entry is in the cache.
- **Keywords** - a fixed list in the code: `SELECT`, `FROM`, `WHERE`, `GROUP BY`, `HAVING`, `ORDER BY`, `LIMIT`, `OFFSET`, `ALL ROWS`, `AND`, `OR`, `NOT`, `IN`, `LIKE`, `INCLUDES`, `EXCLUDES`, `NULL`, `TRUE`, `FALSE`, `ASC`, `DESC`, `NULLS FIRST`, `NULLS LAST`, `WITH`, `TYPEOF`, `END`, `USING SCOPE`.
- Nothing is ever fetched. Typing in the editor never starts the schema tool or the objects tool.
- With no login chosen, or no table in the query, or nothing cached, the kinds that are missing are simply left out. Keywords need neither a login nor a cache, so they are always there. Nothing is said about what is missing.

## What cached means

The cache's own rule, the one F7 and F8 follow: an entry younger than a day, looked up by the exact login and the exact table name as written in the query. An entry that is older offers nothing.

## How the word is matched

- The word before the cursor is matched fuzzily against every name, ignoring case, and the best matches come first.
- Names that score the same keep a fixed order: fields, then tables, then keywords.
- An empty word offers nothing, so the list never opens on a space or a new line.
- A word inside a quoted string offers nothing: a string literal takes text, not names. A quote written as `\'` does not open or close one.
- The list opens as soon as one character of a word is typed, and it does not open again for the text an accepted name leaves behind; the next keystroke brings it back.

## The list

- It is prompt_toolkit's own completion menu, drawn as a floating panel below the cursor, so it takes no rows from the three boxes. On a short terminal it sits over the status and hint lines while it is open.
- It is at most eight rows tall and scrolls.
- Each row shows the name with the matched characters picked out, and a second column saying what it is: the field's type, the table's label, or `keyword`.
- Its colours match this tool's dark look rather than prompt_toolkit's light grey.
- Accepting a name replaces the word before the cursor with it.

## Keys

These apply only while the editor has the focus. `open` means the editor holds a list with at least one name in it; `marked` means one of them is highlighted.

| Key | List open | List closed |
| --- | --- | --- |
| Down | marks the next name; from none, the first | moves down a display line, as today |
| Up | marks the previous name; from none, the last | moves up a display line, as today |
| Tab | takes the marked name; with none marked, marks the first | opens the list with the first name marked |
| Enter | takes the marked name; with none marked, a new line | a new line, as today |
| Esc | closes the list and stays in the editor | leaves the editor, as today |

Ctrl+Enter and F5 still run the query, list or no list. With the list closed every key in the editor behaves exactly as it does today, and Tab still does nothing when there is nothing to offer.

## What is not touched

- The main screen's hint line stays as it is.
- The filter boxes, the field picker and the objects picker get no completion.
- Aggregate functions such as `COUNT()` are not offered: they would need the cursor placed inside the brackets, which is separate work.
- No new dependency.

## Where the code goes

- `soqlrunner/complete.py`, new:
  - `KEYWORDS`, the list above
  - the ranking that turns fields, objects and keywords into ordered candidates, with the positions that matched
  - the prompt_toolkit completer that turns candidates into completions for the word before the cursor
- `soqlrunner/tui.py`:
  - the editor is given the completer, which asks the Tui what the cache holds for the selected login and the query's table
  - the menu floats over the root layout
  - the editor's Up, Down and Esc bindings gain a "list is open" condition, and new bindings handle the open list
  - a few `STYLE` entries for the menu
- `tests/test_complete.py`, new, and `tests/test_tui.py` - the tests below.
- `README.md` - the keys and what is offered.

## Tests

- **Fields are offered:** with a cached schema for the query's table, typing the start of a field name offers it.
- **Tables are offered:** with cached objects for the login, a table name is offered.
- **Keywords are always offered:** with nothing cached and no login chosen, a keyword is still offered.
- **Nothing is fetched:** completing reads the cache and starts no tool.
- **The match is fuzzy and ranked:** a name matched out of order comes back, best first, with the matched positions.
- **An empty word offers nothing.**
- **A word inside a quoted string offers nothing.**
- **The keys do what the table says:** Down and Up mark names, Tab and Enter take the marked one, Esc closes the list and leaves the cursor in the editor.
- **The editor is unchanged with the list closed:** Up, Down, Enter and Esc behave as they do today.
- **The list stays shut after a name is taken:** it comes back with the next keystroke.
- **Only the editor completes:** the filter boxes are untouched.

## Files

- `soqlrunner/complete.py`
- `soqlrunner/tui.py`
- `tests/test_complete.py`
- `tests/test_tui.py`
- `README.md`
