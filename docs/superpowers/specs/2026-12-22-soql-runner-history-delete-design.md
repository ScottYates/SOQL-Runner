# SOQL Runner history delete — design

**Goal:** Ctrl+Delete in the history box removes the saved query under the bar at once, and the history file is rewritten straight away.

## The key

- Ctrl+Delete removes the entry under the bar while the history box has the focus.
- Delete on its own still deletes the character after the cursor in the filter line.
- Ctrl+Delete everywhere else is untouched: the editor keeps deleting the word after the cursor, and the login list and the other views do not change.
- In the history filter line, Ctrl+Delete no longer deletes the word after the cursor; that is what the key is given up for.
- With nothing under the bar — an empty history, or a filter that matches nothing — Ctrl+Delete does nothing at all.

## What happens

- The entry goes from that login's history in memory, and the history file is rewritten immediately.
- The list is rebuilt with the filter text kept, so the rows around it stay visible.
- The bar stays on the row that slides up into its place; when the last row went, the bar moves up to the new last row.
- The editor preview follows the bar exactly as it does when the bar moves. The editor is never wiped, so a query left in it stays there.
- The column widths saved for the login are untouched, and so are the other logins.

## What the screen says

- The status line reads `Deleted 1 saved query from ABC-DEV-UAT.`, through the same message line the other notes use. It goes as soon as a filter is typed in, like every other message.
- When the file cannot be written, the entry stays deleted for this session and the status line says the history file could not be saved, the way the other saves report it.
- The hint line of the main screen gains `Ctrl+Delete delete`, added after `F8 objects` and before `Ctrl+Q quit`, so nothing that shows on a narrow terminal is pushed out.

## How it is built

- `soqlrunner/history.py` gains `remove(login, query)`, which takes one query out of a login's list and says whether anything went. It matches the stored text, which is exact because a login never holds the same query twice.
- `soqlrunner/tui.py` gains `_delete_history_entry()`, which reads the entry under the bar, calls `remove`, saves the file, reloads the list, keeps the bar in place and sets the message. It is bound to `c-delete` with the same condition as the other history keys.
- The row removed is the one under the bar, so with a filter only what is shown goes.

## Tests

- `tests/test_history.py`: an entry that is there goes and `remove` says so; an entry that is not there leaves the list alone and says nothing went; the other logins and the column widths are untouched; the entry is gone from the file after a save.
- `tests/test_tui.py`, driven headless: Ctrl+Delete removes the highlighted row and the file loses it; the bar lands on the row that took its place and clamps at the end; with a filter only the visible row goes; plain Delete still edits the filter text; Ctrl+Delete does nothing in the login box or in the editor; an empty history does nothing; the hint line names the key.

## What does not change

- The shape of the history file, the limit, the tidying and the dedupe.
- Enter, Esc, the arrows and the preview.
- No new dependencies; every file stays UTF-8 with LF line endings.
