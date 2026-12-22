# SOQL Runner result cache and text editing — design

**Goal:** the objects and the fields a tool returns are kept for a day in one text file beside the config, with F5 to fetch them again before the day is up; and the query box moves by wrapped line and by word, with word movement in every text box.

## The cache file

- One file, `soql-cache.txt`, in the folder that holds the config file, the same folder as `query-history.ini`. It is plain text and INI-shaped, so it can be read and edited by hand.
- One section per entry: `[objects <login>]` for the objects of a login, `[fields <login> <table>]` for the fields of a table. The login and the table are percent-encoded in the section name, the way a column name is in the history file, so any name round-trips.
- A section holds `fetched`, the moment the entry was made, written as an ISO date and time in UTC, and then one numbered key per line of the output the tool printed. Every line is escaped the way a query is in the history file, so no output can break the file.
- The file is written beside itself and moved into place, so a failure half way through cannot leave a truncated cache behind.
- A file that cannot be read, or that does not parse, counts as empty: nothing is loaded and the next save replaces it. The tool never stops because of the cache.

## What is kept, and for how long

- An entry holds the raw output the tool printed for one request: the objects of a login, or the fields of a login and a table.
- An entry is a hit while it is younger than 24 hours. An older entry is a miss, and it is dropped the next time the file is written.
- On load the raw lines are read with `parse_objects` or `parse_schema`, the same parsers a live run uses. An entry that yields nothing is a miss and is dropped, so a tool whose output changed shape simply fetches again.
- Only a successful fetch is stored, exactly as today: a run that failed, or printed no table, stores nothing.

## What the screen says

- When F7 or F8 finds a fresh entry the tool is not run. The view's status line says how old the entry is — `cached just now` under a minute, `cached 12 min ago` under an hour, `cached 3 h ago` from an hour on — and the view's hint line gains `F5 refresh`.
- F5 in the fields view fetches the fields of that table again; F5 in the objects view fetches the objects of that login again. Either replaces the entry and stamps it afresh. F5 while a request is running changes nothing.
- With nothing cached, or with an entry that has expired, the tool runs as it does today and the result is stored.

## How the cache is built

- `soqlrunner/cache.py` (new) holds `ResultCache`, which owns the file and every rule that can be wrong: `load()`, `save()`, `objects(login)`, `fields(login, table)`, `put_objects(login, lines)`, `put_fields(login, table, lines)`, and `age(login, table=None)`, which says how long ago an entry was made. A lookup returns the parsed rows, or None for a miss.
- `soqlrunner/tui.py` builds one from the config folder, loads it at startup, and uses it in place of the two dictionaries that hold the results for the session. After a successful fetch it puts the raw lines and saves.
- Nothing is added to the config: the file sits beside it by rule.

## Cache tests

- `tests/test_cache.py` (new): an entry round-trips through the file; a fresh entry is a hit and comes back parsed; an entry older than a day is a miss; an expired entry is gone after a save; a file that cannot be parsed loads as empty and is replaced by the next save; a login or table name holding `]`, `=` or a space round-trips; saving leaves no temporary file behind.
- `tests/test_tui.py` gains cases: F7 and F8 with a fresh entry do not start the tool and name the age; F5 runs the tool again and replaces the entry; an expired entry runs the tool; the hint lines name F5.

## Text editing

- The query box: Up and Down move by wrapped line, Left and Right by character, Ctrl+Left and Ctrl+Right by word.
- Every text box: Ctrl+Left and Ctrl+Right move by word, bound in the app so no view can take them.
- The output view keeps every key it has today: the table's arrows and Ctrl+arrows still move the bar and the column widths, the Find line is left as it is, and so are the cell dialog and the Ctrl+S offer. The new keys do not apply in that view, nor in the SQL prompts that swallow every key.
- Left and Right move the cursor in every text box except the objects filter, where they keep moving the column bar.
- The single-line boxes keep what they do today: Up and Down move the list, and Home, End, Ctrl+Home and Ctrl+End keep their list roles.

## How wrapped-line movement works

- A long query is one line of text that the box wraps over several display lines. Moving by line of text does nothing in that case, which is why Up and Down do nothing today.
- After every render prompt_toolkit records where each display line starts in the text. Up finds the display line the cursor is on, steps to the one above and puts the cursor at the same column, clamped to the end of that line. Down does the same downwards. Up on the first display line does nothing, and Down on the last does nothing.
- The column kept is the character column, so a wide character cannot push the cursor past the end of the line.
- Before the first render there is nothing to read, and the same is true when the cursor's display line is not in the record, so Up and Down fall back to moving by line of text. They do the same when the display line above or below is not in the record, which happens only when the box has scrolled.

## How word movement works

- Ctrl+Left puts the cursor at the start of the previous word and Ctrl+Right at the start of the next word, the way Windows does it.
- `soqlrunner/editing.py` (new) holds the two rules that can be wrong: `move_wrapped_line(buffer, window, step)` and `move_word(buffer, step)`. Both take the prompt_toolkit buffer and change its cursor position; neither knows about keys or views.
- `soqlrunner/tui.py` binds the four keys. The word keys apply whenever one of the app's text boxes has the focus, outside the output view, the cell dialog and the SQL prompts that swallow every key; the wrapped-line keys apply only in the query box.

## Editing tests

- `tests/test_editing.py` (new) covers the helpers: a word step in both directions on a line with several words, at the start and at the end; a wrapped-line step up and down, at the first and last display line, and with a column past the end of the target line.
- `tests/test_tui.py` gains cases driven headless: in a long single line that wraps, Up moves the cursor to the display line above and Down brings it back; Left and Right move by character; Ctrl+Left and Ctrl+Right move by word in the query box, the login filter, the history filter, the fields filter, the objects filter, the SQL filter and the table-name box; the objects column bar still moves with Left and Right; the lists still move with Up and Down.

## What does not change

- The search and its keys and flags, the table and its keys, the CSV, the SQL Server save and the true/false filter.
- A fetch still fills its view the way it does today, and a failed fetch still shows what the tool printed.
- No new dependencies; every file stays UTF-8 with LF line endings.
