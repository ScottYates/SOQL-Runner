# SOQL Runner schema tool and field picker

Date: 2026-12-16. Status: approved by Scott.

## Why

One request, in his words:

"Add code to call another python tool to get the schema of the table we are
currently querying. Run it after we find the table name by looking at the SOQL
(normally after the "FROM" part of the clause). run the tool in the background.
have the tool configured in the .ini file. search the output of the tool for
text that looks like this: [a table headed `API Name  Type  Length  Required
Custom  Label`, a dashed rule, then rows such as `AccountId  reference  18
False  False  Account ID`] And use that data to allow the user to select
fields to include in the SOQL statement. once h user chooses them, add them in
the right place in the SOQL statement."

## Decisions taken with Scott

- The tool is configured in the ini and called with `{login}` and `{table}`.
- It runs only when he presses F7, not on every edit and not as part of a run.
- The picker ticks fields with Space and Enter inserts every ticked field.
- Insertion adds to the existing field list, skipping names already there, in
  the order the schema lists them.

## What changes

### The configuration

A new `[schema]` section in `config/soql-runner-example.ini`, shaped like a
script section:

```ini
[schema]
path   = ..\scripts\example_schema.py
params = --login {login} --table {table}
; python = C:\Python312\python.exe
```

- `{login}` and `{table}` are replaced inside each parameter token, the same
  way `{soql}` is today.
- A relative `path` is relative to the folder holding the config file.
- A section with no `path`, or with a `params` template that cannot be
  tokenised, is a startup configuration error, exactly like a script section.
- No `[schema]` section at all is not an error: F7 says none is configured.
- `scripts/example_schema.py` prints a small table in the same format, so the
  feature can be tried before a real tool is pointed at.

### Finding the table

New module `soqlrunner/soql.py`.

- `find_select(query)` walks the query once, tracking single-quoted strings and
  bracket depth, and returns the first `SELECT` and the first `FROM` that sit
  outside both. The table name is the identifier that follows that `FROM`.
- `table_name(query)` is `find_select(query).table`, or None.
- No `FROM` outside brackets, or `FROM (` (a subquery), counts as no table.
  `SELECT Id, (SELECT Name FROM Contacts) FROM Account` therefore gives
  `Account`, not `Contacts`.

### Running the tool

F7 in the main view.

- It needs a selected login and a table name in the query, and reports on the
  status line when either is missing or no `[schema]` section is configured.
- It reuses `ScriptRunner`, so the tool runs as a child process and its lines
  come back through the queue, drained by a background task. The interface
  stays live.
- The fields view opens at once showing `loading schema for Account`; the list
  appears when the tool ends.
- Results are cached per login and table, so a second F7 on the same table
  opens instantly. A failure is not cached, so F7 tries again.
- While a request for another table is in flight, F7 says so instead of
  starting a second child.
- Quitting stops the tool if it is still running.

### Reading the output

New module `soqlrunner/schema.py`. `parse_schema(lines)` returns a list of
`Field(api_name, type, length, required, custom, label)`.

- The header is the first line whose words, ignoring case, are
  `API Name Type Length Required Custom Label`, followed by a rule line made
  only of dashes. A header with no rule after it is skipped.
- Each following row is split into at most six parts: name, type, length,
  required, custom, and the label, which is the rest of the line so `Account ID`
  stays whole.
- A row counts only when the length is a whole number and required and custom
  are `True` or `False`. The first line that does not fit ends the rows, so
  anything the tool prints before or after the table is ignored.
- No rows found means no schema, which the view reports as such.

### The fields view

A third full screen view, laid out like the output view: a boxed list, a fuzzy
filter line, a status line and a hint line.

- A row reads `[x] AccountId  reference  Account ID`. Required fields are
  bold.
- The filter narrows the list by API name, ranked like the login and history
  boxes. Ticks survive filtering.
- Up and Down move the highlight, Home and End jump to the first or last row,
  Space ticks the highlighted field, Enter inserts, Esc cancels.
- A field already in the query's field list shows `[-]`, is dimmed, and cannot
  be ticked.
- While loading, the box shows the loading line. When the tool failed or
  printed no table, the box shows the reason and then the tool's raw output,
  which Up and Down scroll.
- Ticks are cleared each time the view opens.

### Writing the query

`add_fields(query, names)` in `soql.py` returns the new query and where the
cursor should sit, or None when nothing was added.

- The names are added to the existing field list in the order given, and a
  name already present, ignoring case, is skipped.
- The separator is `, `, and a list that already ends in a comma does not get
  a second one. The whitespace before `FROM` is kept as it was.
- A field list that is empty, or that is only `*`, is replaced by the chosen
  names, because `*` cannot be combined with names.
- The cursor is left just after the last name inserted.
- Nothing ticked, or every ticked name already present, leaves the query alone
  and says so.

## Testing

- `tests/test_soql.py`: the table name with a plain query, a lower-case
  `from`, a string literal holding the word from, a subquery in the field list,
  no `FROM`, and a subquery after `FROM`; insertion into a one-line list, a
  multi-line list, a list ending in a comma, an empty list, a `*` list,
  duplicates, case-insensitive duplicates, nothing to add, and the cursor
  offset.
- `tests/test_schema.py`: the sample rows from the request, labels holding
  spaces, a missing label, rows ending at a blank line, text before and after
  the table, a header in another case, a header with no rule, a row with a
  non-numeric length, and no table at all.
- `tests/test_settings.py`: the `[schema]` section, a relative path, a missing
  path, an unusable params template, and no section.
- `tests/test_scriptdef.py`: `build_schema_argv` with both placeholders, a
  quoted value and a table name that looks like a placeholder.
- `tests/test_tui.py`: F7 without a login, without a table and without a
  `[schema]` section; the tool being started with the right arguments; the
  loading line; the list after the tool ends; the cache; ticking, filtering
  and inserting; a field already in the query; Esc cancelling; and a failed
  tool showing its raw output.
- The whole suite stays green.

## Not in scope

- No automatic fetching when the query changes, and no fetching as part of a
  run.
- No schema for more than one table at a time.
- No search, table mode or saving inside the fields view.
- No editing of `config/soql-runner.ini`.
