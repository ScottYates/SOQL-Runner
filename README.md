# SOQL Runner

A small desktop tool for running a Python script with a login and a SOQL
query chosen from a list, and for searching what the script printed.

It does not talk to Salesforce itself. It hands the login and the query to
your own script and shows you the output.

## Running it

```powershell
python soql_runner.py
```

Python 3.12 with tkinter. No packages to install.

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

[logins]
scott@example.com = Scott Yates (primary)

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script
```

- `[logins]` holds one login name per key. The value is an optional
  description shown next to the name.
- `[script:<name>]` holds one runnable script per section.
  - `path` is the script, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` and `{soql}` are
    replaced with the selected login and the query. Each placeholder becomes
    one argument whatever it contains, so the query needs no quoting; quotes
    around a placeholder are allowed and are removed.
  - `description` is optional and shown in the script list.
  - `python` is optional and overrides the interpreter.
- With one script the list is hidden. With more, pick one from the drop
  down.
- A login named `DEFAULT` is an ordinary login in the history file. The
  parser's own default section is moved out of the way so the name is free.

## The history file

By default `config/query-history.ini`, next to the config file. It is
written by the tool and can be edited by hand.

```ini
[scott@example.com]
1 = SELECT Id FROM Account LIMIT 10
2 = SELECT Name FROM Contact
```

One section per login, numbered in order, oldest first. A query is stored
on one line with `\n` for a line break.

## Using it

1. Pick a login on the left. Its saved queries appear underneath.
2. Double click a saved query to put it back in the editor.
3. Type a query and press Run, or press F5.
4. The output window shows what the script printed, live. Search it with
   the box at the top. Match case and Regex are there when you need them,
   and Hide non-matching leaves only the matching lines.
5. Stop ends a script that is taking too long.

## Your own script

Point `path` at your script and set `params` to whatever arguments it
takes. The script is run with the Python that runs this tool, in its own
folder, and its output is captured as it is produced. Both stdout and
stderr are shown. The child is started unbuffered and in UTF-8, so a plain
`print` in your script shows up in the output window straight away and
non-ASCII characters survive.

If the output window says nothing and the script has finished, the script
is writing to a stream the tool cannot see. Print to stdout or stderr,
nothing else.

## Tests

```powershell
python -m unittest discover -s tests -t . -v
```

Everything lives in the project folder. Nothing is written to `%TEMP%`.
