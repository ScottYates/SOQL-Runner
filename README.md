# SOQL Runner

A terminal tool for running a Python script with a login and a SOQL query
chosen from a list, and for searching what the script printed.

It does not talk to Salesforce itself. It hands the login and the query to
your own script and shows you the output.

## Running it

```powershell
pip install -r requirements.txt
python soql_runner.py
```

Python 3.12 with prompt_toolkit 3.0.53.

Options:

```powershell
python soql_runner.py --config C:/work/soql-runner.ini
python soql_runner.py --history C:/work/query-history.ini
```

## The configuration file

By default `config/soql-runner.ini`, next to this file.

```ini
[settings]
history_limit = 100
output_dir    = output

[logins]
ABC-DEV-UAT =
ABC-DEV-PROD =
DEF-PROD-UAT =

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script

[schema]
path        = ../scripts/example_schema.py
params      = --login {login} --table {table}
```

- `[logins]` holds one username per line. The equals sign is required;
  anything after it is ignored, so a file written for the old window still
  loads.
- `output_dir` is optional and says where Ctrl+S saves the output. A relative
  path is relative to the folder holding the config file; the default is that
  folder itself. The folder is created when it does not exist.
- `[script:<name>]` holds one runnable script per section.
  - `path` is the script, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` and `{soql}` are
    replaced with the selected login and the query. Each placeholder becomes
    one argument whatever it contains, so the query needs no quoting; quotes
    around a placeholder are allowed and are removed.
  - `description` is optional and shown next to the script name.
  - `python` is optional and overrides the interpreter.
- With one script it is used without asking. With more, F2 moves to the next
  one and the title line shows which is active.
- `[schema]` names the tool that prints the schema of a table, for the field
  picker on F7.
  - `path` is the tool, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` is the selected login and
    `{table}` is the table named after `FROM` in the query. The rules are the
    same as for a script's `params`.
  - `python` is optional and overrides the interpreter.
  - A section with no `path` is a configuration error. Leaving the section out
    is not: F7 then says no schema tool is configured.
- `[objects]` names the tool that prints the list of objects, for the objects
  picker on F8.
  - `path` is the tool, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` is the selected login.
    The rules are the same as for a script's `params`.
  - `python` is optional and overrides the interpreter.
  - A section with no `path` is a configuration error. Leaving the section out
    is not: F8 then says no objects tool is configured.
- A login named `DEFAULT` is an ordinary login in the history file. The
  parser's own default section is moved out of the way so the name is free.

## The history file

By default `config/query-history.ini`, next to the config file. It is
written by the tool and can be edited by hand.

```ini
[ABC-DEV-UAT]
1 = SELECT Id FROM Account LIMIT 10
2 = SELECT Name FROM Contact
```

One section per login, numbered in order, oldest first. A query is stored
on one line with `\n` for a line break.

Ctrl+Delete in the history box deletes the query under the bar and rewrites the
file at once. Delete on its own still edits the filter line.

Before a query is saved it is tidied: carriage returns are removed, trailing
spaces and tabs go from every line, runs of blank lines collapse to one, and
blank lines at the start and the end are removed. Leading spaces stay, so
indentation survives. A query that login already has is not saved again. The
entries already in the file are tidied and deduped when it is loaded, keeping
the newest copy of each, and the file is rewritten the next time a query is
saved. The script still runs with the query as you typed it.

## The cache file

`soql-cache.txt`, next to the config file. It is written by the tool and can be
edited by hand.

```ini
[objects ABC-DEV-UAT]
fetched = 2026-12-22T09:15:00+00:00
1 = API Name   Label    Custom  Queryable  Createable  Updateable  Deletable
2 = ------------------------------------------------------------------------------
3 = Account    Account  False   True       True        True        True

[fields ABC-DEV-UAT Account]
fetched = 2026-12-22T09:15:04+00:00
1 = API Name   Type  Length  Required  Custom  Label
2 = -----------------------------------------------
3 = Id         id    18      False     False   Record ID
```

One section per entry: the objects of a login, and the fields of a login and a
table. The login and the table are percent-encoded, so any name round-trips.
`fetched` is the moment the entry was made, in UTC, and the numbered keys hold
the lines the tool printed, with `\n` for a line break. An entry is used while
it is younger than a day; an older one is fetched again and dropped the next
time the file is written. A file that cannot be read counts as empty and is
replaced by the next save.

## Using it

The screen has three boxed areas, each with its own colour. The focused one
keeps its colour, gets a bold border and carries `▶` in its title; the other
two are dimmed. Focus starts in the login filter. The login and history
boxes sit side by side above the editor and take one third of the height
between the title and the status line; the editor takes the rest. On a short terminal the row
keeps four rows for as long as there is room for them, so both boxes are still drawn at twelve
rows.

| Key | Where | What it does |
| --- | --- | --- |
| typing | login or history filter | narrows the list by fuzzy match as you type |
| Up / Down | login or history filter | moves the highlight |
| PgUp / PgDn | login or history filter | moves the highlight a page |
| Home / End | login or history filter | jumps the highlight to the first or the last match |
| Ctrl+Home / Ctrl+End | login or history filter | jumps the highlight to the first or the last match |
| Home / End | editor | start or end of the line |
| Ctrl+Home / Ctrl+End | editor | start or end of the whole query |
| Up / Down | editor | moves through the completion list while it is open; otherwise by display line, so a long line that wraps moves too |
| Left / Right | editor | moves by character |
| Ctrl+Left / Ctrl+Right | any text box | moves to the start of the previous or the next word |
| Enter | login | picks the highlighted login and moves to its history |
| Enter | history | puts the highlighted query in the editor |
| Ctrl+Delete | history | deletes the highlighted saved query and rewrites the history file |
| Enter | editor | new line, or takes the name marked in the completion list |
| Tab | editor | opens the completion list, marks the first name and takes the marked one |
| PgUp / PgDn | editor | moves a page through the completion list while it is open |
| Ctrl+Space | editor | opens the completion list and marks the first name |
| Ctrl+Enter | editor | runs |
| F5 | three boxes | runs |
| F7 | three boxes | opens the field picker for the table in the query |
| F8 | three boxes | opens the objects picker for the selected login |
| F2 | three boxes | next script, when more than one is configured |
| Esc | history or editor | closes the completion list in the editor; otherwise moves up one box; with no saved queries the editor goes straight back to the login box; at the top it clears the filter |
| Ctrl+Q | anywhere | quits |
| Ctrl+C | any text box | copies the selected text to the clipboard; twice in a row quits |

A login with no saved queries puts you straight in the editor, and the
history box says `(no queries yet)`. The query you run is saved to that
login's history as usual.

While the history box has the focus, the whole query under the bar shows in the editor, wrapped,
and it follows every move of the bar; it is there as soon as the box is entered, whether a login
was just picked or Esc came from the editor. A query you typed or picked with Enter is put back,
with the cursor where it was, when you leave the box without picking: Esc, F7 or F8. Enter keeps
the row you picked, and F5 in the box runs the row on show and keeps it.

A filter matches when the letters you typed appear in order, ignoring case
and spaces, so `adu` finds `ABC-DEV-UAT` and `sel acc` finds
`SELECT Id, Name FROM Account`. The best match is highlighted first.

Shift with the arrows, Ctrl+Shift with the arrows, or Ctrl+Space and then
movement selects text in any box — the login and history filters, the query
editor, the Find line, and the filters of the field picker, the objects picker
and the SQL Server view. Ctrl+C copies what is selected to the Windows
clipboard and to the app's own, so Ctrl+V and Ctrl+Y paste it back inside the
app, and the selection stays where it is. A single Ctrl+C no longer quits: it
says `Ctrl+C again to quit` in the status line, and a second press within
three seconds, with no other key in between, leaves the tool. If the clipboard
cannot be reached, the status line says `Could not reach the clipboard` for as
long as it shows `Ctrl+C again to quit`, and the text is still on the app's own
clipboard.

The output view is full screen while the script runs. While the script is
pulling data the top line of the box says `working` and turns through
`|`, `/`, `-` and `\`, so a slow pull can be told from a stuck one;
it goes when the run ends.

| Key | What it does |
| --- | --- |
| typing in the search line | searches the output as you type; in the table it searches the column under the bar |
| Enter | next match in the text view; opens the cell under the bar in the table |
| F8 / Shift+F8 | next / previous match; Shift+Tab also goes back |
| F2 / F3 / F4 | match case, regex, hide non-matching lines |
| F5 | moves the output through its three views: raw, formatted, table, then raw again |
| Ctrl+S | offers to save: R the raw output as .txt, T the table as .csv, S the table to SQL Server, Esc cancels |
| Ctrl+X | stops the script |
| Esc | back to the three boxes, stopping a running script |
| Up / Down / PageUp / PageDown | scrolls the text; moves the bar between rows in the table |
| Home / End | top or bottom of the text; first or last column in the table |
| Ctrl+Home / Ctrl+End | top or bottom of the text; first or last row in the table, the column unchanged |
| Left / Right | moves the bar between columns while the table is on |
| Shift+Left / Shift+Right | marks the columns from where the selection started to the bar, so the search matches them all |
| Ctrl+Left / Ctrl+Right | narrows / widens the column under the bar while the table is on |
| Ctrl+0 or F9 | puts the column under the bar back to its automatic width |
| F10 | cycles a true/false filter on the column under the bar: both, true, false |
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed; the sorted column's header carries ▲ or ▼ and blank cells sort above everything else |
| F6 | in the table, switches the search between the column under the bar and every column |
| F12 | clears every true/false filter |
| Ctrl+N | in the table, shows only the rows with a character outside ASCII in one of their values, and back |

The option row names the key that flips each box in front of it, as
`F2 [x] case   F3 [ ] regex   F4 [ ] hide   F5 view: table   F6 [ ] all columns   Ctrl+N [ ] non-ASCII rows`.

F5 moves the output through three views, and the option row names the one on
screen: `view: raw`, `view: formatted` or `view: table`. The raw view is the
output exactly as the script printed it. The formatted view lays out every JSON
value in it the way `json.dumps` writes it with an indent of two, keys in the
order they came and characters outside ASCII kept as they are, and it lines the
colons up: every key at one indent is padded to the widest key at that indent,
so an object's colons sit in one column even where a nested object sits between
two of its keys. Text that is not JSON is left exactly as it was. The table
view is the JSON list of records as a grid; output that holds no JSON list of
records skips it, says `not a JSON list of records` and lands back on the raw
view.

Every key the tool names is drawn in bold bright cyan, so the keys on a hint
line read as keys to press. A status line that does not fit the terminal wraps
onto up to three rows instead of being cut short.

The table shows one column per top-level field that is not an object or a
list, so a Salesforce record's `attributes` block is left out. A column starts
at the width of its widest cell, capped at 30, and a cell that does not fit
shows its first characters then `>`. The Find line searches the column the bar
is on, and the prompt in front of it names that column: ` Find in Name: `.
Moving the bar to another column runs the same text against the new column and
keeps the bar on the record it was on. F6 searches every column instead, and
the prompt then reads ` Find in all columns: `. A new run always opens on
the column under the bar, whatever F6 left behind. Where there is room, a column whose
values are longer than that is widened to its full width, from the left, for
as long as every column still fits on one screen; a column that would push the
table past the pane keeps the cap. The whole value is always kept: the search
looks at all of it, the dialog shows all of it, and the CSV writes all of it.

A selection bar sits on one cell. The arrow keys move it, PageUp and PageDown
move it a screen of rows, Home and End jump to the first or last column of the
row, and Ctrl+Home and Ctrl+End jump to the first or last row and keep the
column. The pane scrolls just far enough to keep the whole cell on screen,
down and sideways. The selected cell is drawn reversed and the head of its
column is marked the same way.

Shift with the left and right arrows marks the columns from where the
selection started to the bar, so the search matches every one of them; a plain
arrow clears the marks again. Click a cell to put the bar on it, click a column
name to put the bar on that column and keep the row, and Ctrl+click a column
to add it to the marked ones or take it out. The mouse only reaches the tool
while a table is on screen, so dragging over the text to select it in the
terminal still works everywhere else. On Windows the console's Quick Edit is
turned off while a table is on screen, so that clicks reach the table, and the
mode it had is put back when the table goes away.

Ctrl+Right and Ctrl+Left make the column under the bar one wider or one
narrower, down to a single character and up to the width of the pane. Ctrl+0
puts it back to its automatic width, and F9 does the same job. A width you set
belongs to the login and the column name, so it comes back for any query on
that login that returns that column, and it is saved in the history file when
the tool exits.

F10 filters a true/false column. Press it on a column whose cells all read
`true` or `false`, in any case, and the pane shows the true rows; press it
again for the false rows, and again to show both. An empty cell does not stop
a column being a true/false one, and it passes neither filter. Filters on
several columns stack, so a row is shown only when it passes every one of
them, and F12 clears them all. The search line names the filters that are on,
as `filter Active=true, Deleted=false`. A filter belongs to the column name,
so it stays while more output arrives and while the table is turned off and on
with F5; a filter whose column is no longer a true/false one is dropped. A new
run starts with no filters.

Ctrl+N shows only the rows that hold a character outside ASCII in one of
their values, whatever column it sits in; a column name is not looked at. It
is a switch, so pressing it again shows every row. It works with the search
and the true/false filters, the bar stays on the record it was on, and it
stays on while more output arrives and while the table is turned off and on
with F5. The option row ticks its box while it is on, and the note at the end
of that row says `non-ASCII rows only`, `all rows`, or `no row holds a
non-ASCII character` when nothing qualifies. F12 leaves it alone.

Windows Terminal binds Ctrl+0 to its own *Reset font size* action and never
passes the key on, so there Ctrl+0 does nothing at all. F9 always arrives. To
have Ctrl+0 as well, unbind it: add `{ "keys": "ctrl+0", "id": null }` to the
`keybindings` array in its `settings.json` (older builds use `"command": null`),
and the same for `ctrl+numpad_0` if you want the number pad too.

Enter on a cell opens a full-screen box titled with the column name, `row N of
M` and how many characters the value holds, where M counts the data rows of
the table. The value is wrapped to the box and a cursor sits on one of its
characters; the pane scrolls just far enough to keep that character in view.
Enter or Esc closes it and leaves the bar where it was. An empty
cell shows `(empty)`.

Every character of the value is shown: a line is broken at the width of the
box, after a space where it can be, and nothing is dropped. Spaces and tabs
are drawn on a slightly lighter grey background and every character outside
ASCII on an amber one, so a trailing space or an accented letter cannot hide.
The line under the box says which mark is which.

A cursor sits on one character of the value, and the line between the value
and the legend says what it is: the character itself when it has a glyph, its
code point, its number, whether it is ASCII, and its Unicode name, as
`é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE`. A space, a tab
or a control has no glyph to show, so the line starts at the code point:
`U+0009  9  ASCII  CHARACTER TABULATION`. Left and Right move the cursor one
character, Up and Down one line, Home and End to the ends of the line,
Ctrl+Home and Ctrl+End to the ends of the value, and PgUp and PgDn a page. A
control character is named by its Unicode alias, and a character with no name
at all ends at the code point. An empty cell has no cursor and the line says
`the cell is empty`.

F8 moves to the next match and Shift+F8 to the previous one, and the bar lands
on the cell holding it; a match hidden past column 30 is still found. The
column names are not searched. With no search running F8 and Shift+F8 do
nothing. Shift+Tab goes back as well, because not every terminal reports Shift
with a function key.

The table is built from the first JSON in the output that is a list of
objects, or an object holding a `records` list, so anything the script printed
before or after the JSON is ignored. While the table is on, the arrow keys
move the bar instead of the cursor in the search line; press F5 to get the
cursor back.

The column names and the rule under them stay at the top of the pane while the
rows scroll, and they move sideways with the columns. The header row is bold.

The right of the output box's top border shows where you are: `lines 7-35 of
102   34%   bottom` in the text view and `rows 7-35 of 40   cols 3-6 of 12` in
the table, which counts data rows only. The word is `top`, `bottom` or
`following`, and the percent is the last row on screen over the total. The
total counts the rows being shown. A narrow border drops the columns before
the rows.

Ctrl+S saves into the output folder (`output_dir`). R writes the raw output as
`soql-output-<stamp>.txt`. T writes the table as `soql-output-<stamp>.csv`: one
header row of column names, then the rows the pane is showing, so with F4 hide
on, a search, a true/false filter or Ctrl+N only the records on screen are
written.
The CSV is UTF-8 with a
BOM, so Excel reads accented characters. When the output holds no JSON list of
records, T writes nothing and the flags line says `not a JSON list of records`.
Any key other than R, T or S closes the offer.

## Completing names in the query

While you type in the SOQL box, a list drops down under the cursor. It offers
the field names of the table the query names, the table names of the login and
the SOQL keywords. What you type picks them the way a filter does, so `bpc`
finds `BillingPostalCode` and the best match comes first. Each row shows what
the name is: the type of a field, the label of a table, or `keyword`.

The list offers what the cache already holds, the entries F7 and F8 keep for a
day, and fetches what it lacks while you type. A query with no `FROM` in it yet
offers keywords and table names only, and a word inside a quoted string offers
nothing.

While the list is open, PgUp and PgDn move a page through it, as many names as
the list is showing, and stop at the first and the last name.

The list stays shut for the text a name you took leaves behind, and opens
again with the next keystroke or with Tab.

## Colours in the query

The SOQL box colours the query as you type it: keywords in bold cyan, quoted
strings in green, and numbers, decimals and dates such as `2026-01-01` in
yellow. Field and table names are left as they are, and nothing inside a
quoted string is picked out. The colours come from the text alone, so they
need no login and no cached schema.

## Fetching names while you type

While the SOQL box has the focus, the tool looks about once a second for a
list it cannot offer. When the login's object list is not cached, it starts
the objects tool; once that has come back, it starts the schema tool for the
table the query names, if those fields are not cached either. Nothing is
fetched while you are still typing, and a tool that is already running is
never started again: F7 and F8 share the same run.

The hint line ends with `fetching the object list ...` or `fetching the fields
of <table> ...` while one runs. When a list comes back and the completion list
is open, the list is rebuilt in place and the name you had marked stays
marked. A list you closed stays closed.

A tool that cannot be started, ends with an error, or prints no table writes
nothing to the cache. The hint says what could not be fetched, and it is not
tried again until the query changes.

## Sending the table to SQL Server

Ctrl+S then S sends the rows the pane is showing to a SQL Server named in the
config. The tool asks which server, then lists the tables of that database
with a filter and `+ create a new table` at the top; tables that already
start with the prefix are listed first. A table that already exists is named
in a prompt to verify it, and then the choice is between inserting as is and
dropping it to make it again from these rows. A new table is created with
nullable columns whose types are worked out from the data: `bit` for true and false,
`bigint` for whole numbers, `decimal` for decimals, `datetime2` for ISO dates
and times, and `nvarchar(n)` for anything else. A value with a leading zero
keeps its column as text, so an Id is never turned into a number, and one odd
value makes the whole column text rather than failing the insert. A text
column is sized to its longest value, rounded up to `sql_text_step`, which
defaults to 50; one that is too long for a sized column, or has nothing
filled in, is `nvarchar(max)`.

A column whose name says it holds a date is tried as one first: `date` as a
word, as in `CloseDate`, `Date__c` or `Order_Date`, or a name whose last word
ends in `date` after four or more letters, as in `Birthdate`. When every cell
that is not empty parses as an ISO date or date and time, offsets such as
`+0000` and `Z` included, or when the column has nothing filled in at all, it
is created as `datetime2`; an offset is turned into UTC on the way in. One
cell that does not parse leaves the column as text, and a name that only
holds `date` inside a word, such as `Mandate`, is not a date name.

An empty cell is sent as NULL, and a column the data holds that the chosen
table does not have stops the send and is named.

The rows go in bulk, `sql_batch_size` rows at a time, which defaults to 1000,
so a large table is a few round trips rather than one per row. That key and
`sql_text_step` both sit in `[settings]`, may be written in any case, and
have to be a whole number of at least 1, or the tool stops at startup and
says so. Bulk mode binds every value exactly, so when the driver cannot take
a batch that way the send is rolled back and done again one row at a time,
and nothing is left half written. While a send runs the prompt says how many
rows have gone in, and it ends with `sent <n> rows to <schema>.<table>`.

Every table the tool creates starts with a prefix, `SFEX_` unless
`sql_table_prefix` in `[settings]` says otherwise, and only a table that
already has the prefix can be dropped and made again. A prefix written with
nothing after it turns the rule off, which lets the tool drop any table you
pick, so leave the prefix in place unless you mean it.

The picker lists every table in the database, the ones with the prefix first,
but only a table whose name starts with the prefix can be chosen. The others
are shown in a darker grey, and the filter box says which prefix is in force.
A prefix written as nothing turns this off as well, so every table can be
chosen.

Dropping a table and making it again replaces its columns and types with the
ones worked out from the rows being sent. It is one transaction, so a send
that fails leaves the table as it was.

```ini
[settings]
sql_table_prefix = SFEX_
sql_batch_size  = 1000
sql_text_step   = 50

[sqlserver:Reporting]
server   = SQL01\SQLEXPRESS
database = Reporting
user     = scott
password = secret
```

One `[sqlserver:<name>]` section per server; the name is what the picker
shows. The section name and its keys may be written in any case, so
`[SQLSERVER:UAT]` with `SERVER` and `DATABASE` works as it stands.
`server` and `database` are required. Leave `user` and `password` out to
connect with Windows authentication. `encrypt` and
`trust_server_certificate` are optional and default to `yes`. The driver is
chosen for you: the newest Microsoft ODBC driver for SQL Server that is
installed, so Driver 18 when it is there and Driver 17 when it is not. Write
`driver` in the section to name one yourself, and that name is then used
exactly as written. The password is stored in plain text, so keep the file
out of shared repositories.

`pyodbc` is in `requirements.txt`, so `pip install -r requirements.txt`
installs the Python side of it. The Microsoft ODBC driver for SQL Server is
not a Python package and has to be installed on its own: on Windows run the
installer from [Download ODBC Driver for SQL Server](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server).
The tool still starts when `pyodbc` is missing and says `pyodbc is not
installed` when S is pressed.

Ctrl+Enter needs a terminal that reports it. On Windows the tool reads the
console's key records so the key is seen; in other terminals F5 always works.

## The field picker

F7 reads the table name from the query, the word after the first `FROM` that is
not inside a quoted string or a subquery, and runs the tool named in `[schema]`
with the selected login and that table. The tool runs in the background and the
picker opens at once, showing `loading the schema of Account ...` until the tool
ends. The result is kept for each login and table in `soql-cache.txt` for a day, so
pressing F7 again on the same table opens instantly and the status line says
how old the entry is. F5 fetches it again before the day is up. A failed
request is not kept, so F7 tries again.

The tool's output is searched for a table like this one:

```
API Name      Type       Length  Required  Custom  Label
------------------------------------------------------
AccountId     reference  18      False     False   Account ID
```

The header may be in any case and must be followed by a line of dashes. Each
row needs an API name, a type, a whole number for the length, and `True` or
`False` for the two flags; the label is the rest of the line, so `Account ID`
stays whole. The rows end at the first line that does not fit, so anything the
tool prints before or after the table is ignored.

| Key | What it does |
| --- | --- |
| typing in the filter line | narrows the list by fuzzy match on the column the cursor is on |
| Left / Right | moves the column cursor between API Name, Type and Label |
| Up / Down | moves the highlight one row; the list scrolls only when the highlight reaches the top or bottom edge |
| Home / End | jumps to the first or last row, and takes the list to the top or the bottom |
| Ctrl+Home / Ctrl+End | the same as Home / End |
| PageUp / PageDown | moves the highlight one screen of rows, up or down |
| Space | ticks or unticks the highlighted field; a field already in the query opens ticked, and unticking it marks it for removal |
| Ctrl+A | ticks every field shown, or unticks them when they are all ticked; with a filter it covers the matching rows only, fields in the query included |
| Enter | takes the fields marked for removal out of the query, adds every ticked field, and returns to the editor |
| Esc | cancels and returns to the editor, leaving the query alone |
| F7 | matches every column instead of the one the cursor is on |
| F5 | fetches the fields of this table again, before the day is up |

A row reads `[x] AccountId  reference  Account ID`; required fields are bold. A
field already in the query's field list opens ticked and keeps its dim name, and Space unticks it,
which marks it for removal; its box then shows `[ ]`.

Enter takes the fields marked for removal out of the field list, and then adds the ticked names in
the order the schema lists them, skipping any name already there whatever its case. The cursor
sits after the last name added, or at the end of the field list when only fields were removed.
Removing every field is allowed and leaves an empty list. A field list that is empty or that is
only `*` is replaced. When Enter would neither add nor remove anything the picker says
`Nothing to change.` If the tool failed or printed no table, the box shows why and then the
tool's own output, which Up and Down scroll.

While the picker is open Ctrl+A ticks fields instead of moving to the start of
the filter line. Ctrl+Left and Ctrl+Right move the cursor by word in the filter
line. The filter matches the column the cursor is on — API Name, Type or Label
— and the prompt in front of the filter line names it. Left and Right move the
cursor, and F7 matches all three columns at once. The picker always opens
with the filter on the column the cursor is on.

The three column names sit in a header at the top of the list, with a rule of
dashes under them, and both stay there while the list scrolls. The header
marks the column the cursor is on, so the column the filter matches can be
seen in the list as well as in the prompt. The header and the rule take two
rows of the pane, so a page is two rows shorter than the box.

## The objects picker

F8 runs the tool named in `[objects]` with the selected login and opens a list
of the objects it prints. The tool runs in the background and the picker opens
at once, showing `loading the objects of ABC-DEV-UAT ...` until the tool ends.
The result is kept for the login in `soql-cache.txt` for a day, so pressing F8
again opens instantly and the status line says how old the entry is. F5 fetches
it again before the day is up. A failed request is not kept, so F8 tries again.

The tool's output is searched for a table like this one:

```
API Name                                           Label                                         Custom   Queryable  Createable Updateable Deletable
------------------------------------------------------------------------------------------------------------------------------------------------------
Account                                            Account                                       False    True       True       True       True
```

The header may be in any case and must be followed by a line of dashes. Each
row needs an API name, a label and `True` or `False` for the five flags; the
label may hold spaces, so the first word is the name and the last five words
are the flags. The rows end at the first line that does not fit, so anything
the tool prints before or after the table is ignored.

| Key | What it does |
| --- | --- |
| typing in the filter line | narrows the list by fuzzy match on the column under the bar |
| Up / Down | moves the bar one row; the table scrolls only when the bar reaches the top or bottom edge |
| Left / Right | moves the bar one column; the table scrolls sideways when the bar leaves the pane |
| Shift+Left / Shift+Right | marks the columns from where the selection started to the bar, so the filter matches them all |
| Home / End | puts the bar on the first or last column of the row |
| Ctrl+Home / Ctrl+End | puts the bar on the first or last row, the column unchanged |
| PageUp / PageDown | moves the bar one screen of rows, up or down |
| F1 | sorts the column under the bar: ascending, descending, then the order the tool printed |
| F7 | matches every column instead of the one under the bar |
| Enter | puts the object on the bar's row in the query as its table |
| Esc | cancels and returns to the editor, leaving the query alone |
| F5 | fetches the objects of this login again, before the day is up |

The list is drawn as a table by the same code that draws the output table: the
seven column names sit above a rule, a bar sits on one cell, and the head of
the bar's column is marked. The status line under the list shows the whole
value of the cell under the bar, so a name or a label that is cut short with
`>` can still be read. F1 sorts the column under the bar, the sorted column's
header carries `▲` or `▼`, and the status line says `sorted API Name asc`.
Left and Right move the bar, so they no longer move the cursor inside the
filter line; Ctrl+Left and Ctrl+Right still move it by word. The filter matches
the column the bar is on, and the prompt in front of the filter line names it;
moving the bar runs the same text against the new column and keeps the bar on
the object it was on. F7 matches every column instead. The picker always
opens with the filter on the column the bar is on.

Shift with the left and right arrows marks the columns from where the
selection started to the bar, so the filter matches every one of them; a plain
arrow clears the marks again. Click a row to put the bar on it, and Ctrl+click
a column to add it to the marked ones or take it out.

When the request failed, Ctrl+Home and Ctrl+End still take the tool's output to
the top and the bottom.

Enter replaces the name after `FROM` and leaves the cursor after the new one. A
query with a `SELECT` and no `FROM` gets ` FROM <name>` at its end, and an empty
editor gets `SELECT Id FROM <name>`. A query with no `SELECT` at all, or a
`FROM` that names no table such as a subquery, is left alone and the picker
says `The query has no SELECT to put a table in.`

## Your own script

Point `path` at your script and set `params` to whatever arguments it
takes. The script is run with the Python that runs this tool, in its own
folder, and its output is captured as it is produced. Both stdout and
stderr are shown. The child is started unbuffered and in UTF-8, so a plain
`print` in your script shows up straight away and non-ASCII characters
survive.

If the output view says nothing and the script has finished, the script
is writing to a stream the tool cannot see. Print to stdout or stderr,
nothing else.

## Tests

```powershell
python -m unittest discover -s tests -t . -v
```

Everything lives in the project folder. Nothing is written to `%TEMP%`.
