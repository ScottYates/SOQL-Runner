# SOQL Runner output polish: output folder, faster search, JSON table

Date: 2026-12-16. Status: approved by Scott.

## Why

Four requests, in his words:

1. "double check the .gitignore."
2. "have the location of the saved output files be configurable in the .ini file."
3. "Very large files take a long time to search. make that faster."
4. "Add an option to turn the json into a table."

Two follow-up requests on the table, after it shipped:

5. "for the F6 table function, have it locate the start of the JSON in the output
   first so that it does not try to decode other text."
6. "also allow for side scrolling with left and right arrows in table mode."

## What the pull changed

- `.gitignore` now ignores `config/soql-runner.ini`, `config/soql-output*.*` and
  `config/query-history.ini` alongside `tests/.tmp/` and the Python caches.
- The shipped config was renamed to `config/soql-runner-example.ini`; the repo no
  longer carries `config/soql-runner.ini`.
- `tests/test_end_to_end.py` still loads `config/soql-runner.ini`, so two tests
  error. The example also points at `..\scripts\script.py`, which is not in the
  repo, so the "sample script is a real file" test would fail even after the
  rename.

## Decisions taken with Scott

- Config changes go in `config/soql-runner-example.ini` only. His own
  `config/soql-runner.ini` is never touched. Code, tests, README and `.gitignore`
  change as needed.
- The end-to-end tests point at the example, and the example is made runnable:
  its `path` becomes `..\scripts\example_export.py` and its `params` become
  `--login {login} --soql "{soql}"`, which is what that script takes.
- The JSON table shows every top-level scalar field and skips nested objects and
  lists, so his example gives `Id` and `Name` and no `attributes` column.

## 1. Saved output folder

- New optional key `output_dir` in `[settings]`.
- A relative value resolves against the folder holding the config file, the same
  rule as a script `path`. An absolute value is used as it stands.
- When the key is missing or blank the folder is the config file's folder, which
  is today's behaviour.
- Ctrl+S writes `soql-output-<stamp>.txt` into that folder and creates the folder
  when it does not exist. A failure to create or write is reported on the flags
  line, as today.
- `.gitignore` gains a bare `soql-output-*.txt` line so output saved outside
  `config/` is ignored too.

## 2. Faster search

Behaviour does not change: the same matches, the same counts, the same keys.

The work that repeats is removed:

- A search scans the buffer once, not twice. Today `set_filter` scans to validate
  the pattern and then scans again to compute the matches.
- Appending output scans only the new lines. Today every append rescans the whole
  buffer, which is quadratic over a long run.
- While a literal needle grows, only the lines that matched the previous needle
  are rescanned. A line that matches a longer needle must contain the shorter one.
- The compiled pattern is kept instead of being rebuilt on every call.
- The visible row list and the per-line match map are cached and rebuilt only when
  the lines or the search change, not on every draw.
- Finding the visible row of a match uses a binary search instead of a scan.

The speed-up is measured with a benchmark over a large buffer, before and after.

## 3. JSON table

- A new key, F6, toggles a table in the output view.
- The table is built from the first JSON value in the captured output that is a
  list holding at least one object, or an object holding a `records` list of
  objects. Every `[` and `{` is tried in turn, so text printed before the JSON
  is skipped and text after it is left alone; a value that decodes is skipped
  whole, so an array of records is decoded once. When no such value is found the
  view stays text and says `not a JSON list of records` on the flags line.
- Columns are the top-level fields whose values are not objects or lists, in the
  order the first record lists them. A field missing from a record is blank.
- The first line is the column names, the second is a rule, then one line per
  record. Cells are padded so the columns line up.
- While the table is on, scrolling and the search work on the table lines. Ctrl+S
  still saves the raw captured output.
- Output that arrives while the table is on rebuilds it.
- The flags line gains `[x] table`, and the hint line gains `F6 table`.
- Left and Right scroll the table sideways, 8 columns a press, and stop at
  either edge of the widest row. They do nothing in the text view. While the
  table is on they move the table instead of the cursor in the Find line; F6
  gives the cursor back. The flags line says `left/right scroll sideways` while
  the table is on, and the sideways position resets when the table is rebuilt or
  switched off.

## Testing

- The end-to-end tests load the example config and pass.
- `output_dir`: absolute, relative, blank and missing; saving into a folder that
  does not exist yet creates it.
- Search: the matches for a sequence of needles are the same as a plain rescan;
  a growing needle and an append both keep the full set of matches.
- Table: his example gives `Id` and `Name`; a nested `attributes` block is not a
  column; a non-JSON output and a JSON list of scalars both leave the view as
  text; F6 toggles; search and scrolling work on the table lines.
- Locating the JSON: text before the JSON, text after it, and brackets in the
  text before it all still give the table; output with no JSON at all leaves the
  view as text.
- Sideways scrolling: the table moves left and right and stops at both edges;
  the text view does not move; the position resets when the table is switched
  off or rebuilt.
- The whole suite stays green.

## Not in scope

- No horizontal scrolling in the text view: a line wider than the pane is cut,
  as output lines already are.
- No change to the keys of the main screen, the run logic or the history file.
- The `output_dir` key is not validated beyond "blank means the config folder".
