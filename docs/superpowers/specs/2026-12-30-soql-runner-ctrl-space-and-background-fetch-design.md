# Ctrl+Space and background fetching in the SOQL box

**Date:** 2026-12-30
**Status:** approved

## What this adds

Two things in the SOQL box.

1. Ctrl+Space opens the completion list.
2. While you are in the SOQL box, a list that cannot be offered from the cache is fetched in the background: the object list first, then the fields of the table the query names. A hint says what is happening, and when a list comes back the open completion list is rebuilt from it.

## Why

- **Ctrl+Space.** prompt_toolkit's own binding for that key starts a character selection in whatever box has the focus. In the SOQL box that leaves a selection armed, so the next cursor move or keystroke does something that was never asked for.
- **The background fetch.** The completion list offers only what the cache holds, so the first query against a table offers keywords and table names but no fields, and the only way to get them is to leave the box and press F7.

This supersedes the rule in the completion design that nothing is ever fetched while you type.

## Ctrl+Space

- The key is the one prompt_toolkit reports for Ctrl+Space, which is also Ctrl+@: `c-@`. On Windows the console hands Ctrl+Space over as a key record with no character, which prompt_toolkit's record reader drops, so the tool's own reader turns that record into the key.
- In the SOQL box it opens the completion list and marks the first name, the way Tab does when it opens.
- With a list already open it does nothing.
- It never arms a selection in the SOQL box, and it does not change the query text.
- With no word before the cursor - after `FROM `, say - a list that was asked for offers every name the cache holds: the fields of the query's table, the tables of the login, then the keywords, with nothing filtered. Inside a quoted string it still offers nothing.
- Every other box keeps the key as it is.

## The background fetch

- It runs only while the SOQL box has the focus on the main screen and a login is picked.
- It waits about a second after the last change to the box, so a half-typed table name never starts a fetch.
- **Objects first.** When the login's object list is not cached - missing, or older than a day - the objects tool is started. The schema tool is not started until that step is settled: the list is cached, or the fetch has come back, or it failed, or no objects tool is configured.
- **Then fields.** When the query names a table whose fields are not cached, the schema tool is started for it.
- Only one background fetch runs at a time, and it uses the same runner as the field and object pickers, so a background fetch never runs a tool that is already running. F7 or F8 pressed while a background fetch for the same table or login is running adopts it; a background fetch for a different key waits its turn.
- A fetch that failed writes nothing to the cache.

## The hint

- While a fetch runs, the main hint line ends with `fetching the object list ...` or `fetching the fields of <table> ...`.
- When a fetch does not work, the hint ends with `could not fetch the object list`, `could not fetch the fields of <table>`, `no objects tool is configured` or `no schema tool is configured`. That note stays until the query text changes, and the fetch is not tried again until then.
- A running note goes when the fetch returns.

## The list

- When a fetch returns and the completion list is open, the list is rebuilt in place from the cache. The name that was marked stays marked when it is still offered; otherwise the mark lands as near as it can.
- A list that is closed stays closed.
- A rebuilt list with no names in it closes.
- Ranking, the rule that keeps the list shut for the text a taken name leaves behind, and the page keys are unchanged.

## Where the code goes

- `soqlrunner/tui.py`:
  - a `c-@` binding beside the other bindings of the list
  - a watcher started with the application's `before_render`, which looks every half a second
  - `_maybe_fetch()`, which decides what to start
  - two small methods that start the objects tool and the schema tool without opening a picker
  - the note at the end of `_hint_text()`
  - `_refresh_completions()`, which rebuilds an open list
  - the two drains call `_refresh_completions()` and drop the note when they end
- `tests/test_tui.py` - four tests for Ctrl+Space in `EditorCompletionTest`, and a new `EditorFetchTest`.
- `README.md` - a key row for Ctrl+Space and a section on the background fetch.

## Tests

**Ctrl+Space**

- It opens the list and marks the first name.
- It leaves an open list and its mark alone.
- It does not arm a selection.
- It leaves the query text as it was.

**The fetch**

- Entering the box with nothing cached starts the objects tool, and the hint says so.
- The schema tool is not started until the objects have come back.
- With the objects cached, the schema tool starts for the table the query names.
- When the fields come back, an open list is rebuilt and keeps the marked name.
- A closed list stays closed.
- A fetch that fails is not tried again until the query text changes, and the hint says so.
- Nothing is started when the cache already holds the entries.
- Nothing is started when the box does not have the focus.

## What is not touched

- The rules of the completion list: what it offers, how it ranks, when it stays shut, and the page keys.
- F7 and F8, their pickers and their messages.
- Ctrl+Space in every other box.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`