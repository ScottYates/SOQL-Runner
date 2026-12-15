# SOQL Runner - Design Spec

Date: 2026-12-15
Status: approved in conversation, pending written-spec review
Project root: `C:/Users/Scott/.minimax/agents/coder/workspace/soql-runner/`

## 1. Purpose

A desktop tool, written in Python with tkinter, that:

1. Shows a list of login names read from a config file.
2. Provides a SOQL query editor, and keeps a per-login query history in a second config file.
3. Once a login and a query are chosen, runs a Python script defined in the config file, substituting the selected login and the SOQL text into that script's parameter template.
4. Captures the child process output and shows it in its own window with a search function.

The tool never talks to Salesforce itself. It is a launcher: it hands a login and a query to the user's own script and reports what that script printed.

## 2. Non-goals

- No SOQL parser, no Salesforce client, no credential handling. The tool does not authenticate anywhere.
- No query editing or validation beyond "not empty".
- No compiling to a binary. Ship a script and a launcher; packaging is a separate follow-up if it is ever wanted.
- One active login at a time. No multi-select.
- The tool does not modify the user's script in any way beyond parameter substitution.

## 3. Project layout

```
soql-runner/
  soql_runner.py             entry point, python soql_runner.py [--config PATH]
  soqlrunner/
    __init__.py
    settings.py              main config load/save, path resolution
    scriptdef.py             script entry model + param template expansion
    history.py               per-login query history, separate INI file
    runner.py                subprocess launch, streamed output
    output.py                output window + the search logic behind it
    ui.py                    main window, wires the widgets to the core
    dialogs.py               modal dialogs and folder opening
  config/
    soql-runner.ini          hand-edited config
    query-history.ini        generated history, one section per login
  scripts/
    example_export.py        example target script, prints to stdout
  tests/
    test_settings.py
    test_scriptdef.py
    test_history.py
    test_runner.py
    test_output.py
    test_ui.py
    test_entry.py
    test_end_to_end.py
  docs/superpowers/specs/     this document
  README.md
```

The tkinter layer only draws and wires events. All logic that can be wrong lives in `settings.py`, `history.py`, `scriptdef.py`, `runner.py`, and the search functions in `output.py`, which are pure Python and unit tested.

The package is named `soqlrunner` while the entry script is `soql_runner.py`. They are deliberately not the same name: a package and a module of the same name in one folder is a footgun, because `import soql_runner` would resolve to the package rather than to the script that is running.

The GUI is split across three files so each has one responsibility: `ui.py` owns the main window, `output.py` owns the output window and the search functions it calls, `dialogs.py` owns the modal dialogs. `output.py` holds its search logic as module-level functions rather than methods, so the matching rules can be tested without creating a window.

## 4. Configuration

### 4.1 Main config file

Default location: `<project root>/config/soql-runner.ini`. Override with `--config PATH`.

Parser settings, and why each one matters:

| Setting | Value | Reason |
| --- | --- | --- |
| `interpolation` | `None` | SOQL routinely contains `%` (LIKE clauses). Default `BasicInterpolation` raises on a lone `%`. |
| `optionxform` | `str` | Default lowercases option keys, which would mangle a mixed-case login such as `Scott@Example.com`. |
| `allow_no_value` | `False` | A key without a value is a mistake, not a feature. |

### 4.2 File format

```ini
[settings]
history_limit = 100

[logins]
scott@example.com = Scott Yates (primary)
ops@example.com   = Ops account

[script:export]
path        = scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Export query results to CSV
```

- `[settings]`: optional, all keys optional.
  - `history_limit` (optional): maximum saved queries per login. Default 100. A value of 0 means keep no history at all.
- `[logins]`: each key is a login name. The value is an optional description shown next to the name in the list. A login with no description is legal; use an empty value.
- `[script:<name>]`: one section per runnable script. Any number of sections, including none.
  - `path` (required): path to the Python script, relative to the folder holding the config file. An absolute path is also accepted.
  - `params` (optional): template for the command line arguments. A section without it runs the script with no extra arguments.
  - `description` (optional): shown in the script dropdown.
  - `python` (optional): interpreter to use instead of the one running the GUI.
- With exactly one script section the dropdown is hidden and that script always runs. With two or more, the dropdown appears.
- Section names other than the ones above are ignored, so the config file can carry notes of any kind.
- A `[DEFAULT]` section is ignored. Its keys are cleared from the parser after reading, because configparser would otherwise leak them into every other section: they would appear as logins, and a script section with no `path` of its own would silently inherit one.

### 4.3 History file

Default location: the folder holding the config file, named `query-history.ini`. With the default config path that is `<project root>/config/query-history.ini`. Created on first run if absent. Override with `--history PATH`. It is a separate file from the main config and is machine-managed.

```ini
[scott@example.com]
1 = SELECT Id FROM Account LIMIT 10
2 = SELECT Name FROM Contact
```

- One section per login. The section name is the login exactly as written, including case. `DEFAULT` is not reserved in this file, so a login called `DEFAULT`, and one called `default-login`, both round trip.
- Keys are consecutive integers starting at 1, oldest first. Newest is last.
- Each value is a single query, stored with `\n` escapes so a query always occupies one line and the file stays hand-editable.
- `history_limit` in the main config caps entries per login. Default 100. When the cap is hit, the oldest entries are dropped, both when a query is added and when the file is read.

### 4.4 Parameter substitution

The `params` string is turned into an argument list, then the placeholders are replaced. Two steps, in this order:

1. **Tokenise.** Split the params string into tokens, keeping quoted regions together:
   `--login {login} --soql "{soql}"` becomes `['--login', '{login}', '--soql', '{soql}']`.
   Whitespace separates tokens. A quoted region stays in one token even when it holds spaces, and the quote characters are removed, whether the quote opens the token (`--soql "{soql}"`) or sits inside it straight after an equals sign (`--soql="{soql}"`). A quote only opens a region at the start of a token or straight after an equals sign, so an apostrophe in a plain value is just a character. Backslashes are never treated as escapes, so a Windows path such as `C:\temp\out.csv` survives intact. An empty quoted region is an empty argument, not a missing one. A quote that is never closed, or a quoted value that contains its own quote character, is a configuration error rather than a guess.
2. **Substitute.** Within each token, the literal text `{login}` and `{soql}` is replaced wherever it appears, in a single pass so a replacement is never re-read as a template. So `--login {login}`, `--login={login}` and `--soql "{soql}"` all work.

The result is an argument list passed to `subprocess.Popen` as a list. There is no shell, so a query containing spaces, quotes, `&`, `|`, or `>` cannot be reinterpreted by a shell, and Windows path quoting stays the caller's problem rather than the tool's.

Placeholders are literal text, not `str.format` fields, so a query containing `{` or `}` is safe. Substitution happens after tokenising and the SOQL is inserted verbatim, so a query that itself contains the text `{login}` is never re-scanned and is passed through unchanged.

If the params template does not contain `{soql}`, the query is not passed to the script. That is allowed and not an error; the status line shows the resolved command so the user can see what ran.

## 5. Runtime flow

1. Start. Resolve the config path (CLI override, else default). If the file is missing or unparseable, show the error dialog and stop (see section 7).
2. Read `[logins]` and `[script:*]`. Populate the login list and the script dropdown.
3. Select a login. Its history loads into the history list for that login.
4. Type or paste a SOQL query. Double-clicking a history entry puts that query in the editor.
5. Press Run. Checks, in order: the config defines at least one login and one script, a login is selected, a script is selected, and the query is not blank. A failed check shows a warning naming the missing piece and runs nothing.
6. Resolve the script path and the argument list (section 4.4). The resolved command is shown on the status line.
7. Save the query to the selected login's history, then write the history file. Skipped when `history_limit` is 0.
8. Launch the child: `sys.executable <script path> <args>` (or the interpreter named by `python`). The child runs with its working directory set to the folder holding the script, so any files the script writes land next to it and relative paths inside the script behave the same every run.
9. The output window opens and streams the child's stdout and stderr as lines arrive, interleaved in arrival order.
10. The child exits. Exit code and elapsed time appear on the output window status line. A non-zero exit code is shown as an error line in the output, and the window stays open.

The child is started with `PYTHONUNBUFFERED=1` and `PYTHONIOENCODING=utf-8` in its environment. A Python child block buffers its stdout when it is a pipe, so without the first setting the output would only appear once the script finished; the second makes the child's encoding agree with what the tool decodes.

A run has to be drained before another one starts. Starting a second run while the first has not been drained throws the first run's unread output away.

## 6. User interface

### 6.1 Main window

Title: `SOQL Runner`.

```
+------------------------------------------------+-------------------------------+
| Logins                                        | Script: [export           v]  |
|   scott@example.com  (primary)                |                               |
|   ops@example.com                             | SOQL                          |
|                                                | +--------------------------+  |
|                                                | | SELECT Id FROM Account   |  |
|                                                | |                          |  |
|                                                | +--------------------------+  |
| History for scott@example.com                  |                               |
|   SELECT Id FROM Account LIMIT 10             | [ Run ]  [ Clear editor ]    |
|   SELECT Name FROM Contact                    |                               |
|                                                |                               |
+------------------------------------------------+-------------------------------+
```

- Login list: a Listbox. The description from the config is shown after the name. Selecting an entry swaps the history list.
- Script dropdown: a Combobox, shown only when more than one script is configured.
- SOQL editor: a multi-line ScrolledText, monospace font.
- History list: the selected login's saved queries, oldest first. Double-click inserts into the editor. The list has a Clear history button that removes the selected login's entries after a confirmation.
- Run button: also bound to F5.
- Status line: the resolved command line for the next run, updated whenever the query text, the login, or the script changes, plus the result of the last run.

### 6.2 Output window

Title: `Output - <login>`. Opens when a run starts. A second run replaces its contents.

- Output area: a monospace ScrolledText, read only.
- Search box: substring match, case-insensitive by default. Two checkboxes: Match case, and Regex (in which case an invalid pattern shows an inline error instead of raising).
- Match count, plus Previous and Next buttons that jump between matches and select the matched text.
- Hide non-matching lines: when checked, the output area shows only matching lines. When unchecked, all lines are shown and matches are highlighted.
- Buttons: Copy all, Save to file, Stop.
- Stop terminates the running child process.
- Status line: exit code, elapsed time, and the child command line.

Search operates on the full captured output held in memory, not on the visible text, so the filter can be toggled without losing anything.

## 7. Error handling

| Condition | Behaviour |
| --- | --- |
| Config file missing | Dialog with the exact path and three buttons: Retry, Open config folder, Exit. |
| Config file unparseable | Dialog with the path, the parser error text, and the same three buttons. |
| Config file starts with a UTF-8 byte order mark | The file is read as `utf-8-sig`, so it loads with or without a BOM. PowerShell 5.1 and several editors write a BOM by default, and without this a BOM would look like the file has no sections at all. |
| History file unparseable | Dialog with the path and the parser error. History is then treated as empty; the run continues. |
| Script file missing | Error line in the output window: the resolved path and "file not found". No child is started. |
| Script path is not a `.py` file | Warning line in the output window naming the file. No child is started. |
| Script exits non-zero | Exit code shown on the status line and an error line in the output. The window stays open. |
| Child writes to stderr | Streamed into the output window alongside stdout, in arrival order. |
| Query is blank | Warning, no run. |
| No login selected | Warning, no run. |
| Config defines no logins | Warning on the main window at startup: the login list is empty and Run says so. |
| Config defines no scripts | Warning on the main window at startup: no script is configured and Run says so. |
| Invalid regex in the search box | Inline message next to the search box. The previous filter stays in effect. |

No condition closes the tool unexpectedly. A child process that hangs can always be stopped from the output window.

## 8. Testing

`unittest`, standard library only, all files under `tests/`. Nothing is written to `%TEMP%`.

- `test_settings.py`
  - Parses a config fixture with a mixed-case login and a script section.
  - Login key case is preserved on load.
  - A config containing `%` in a value loads without an interpolation error.
  - A relative script path resolves against the config file's folder.
  - `history_limit` defaults to 100 and takes an override from `[settings]`.
- `test_scriptdef.py`
  - Tokenising `--login {login} --soql "{soql}"` yields the expected token list.
  - A Windows path in params keeps its backslashes.
  - Substitution puts the query in exactly one argument even when it contains spaces, quotes, `&`, and `|`.
  - A query containing `{` and `}` is passed through unchanged.
  - A params template without `{soql}` produces no query argument.
- `test_history.py`
  - Adding and listing queries for one login, and that a second login's list is unaffected.
  - Ordering: oldest first, newest last.
  - The cap drops the oldest entries.
  - A limit of 0 keeps nothing.
  - A login name keeps its case through a save and reload round trip.
  - Round trip through a file with a multi-line query, a `%` in the query, and a query containing a `#`.
- `test_runner.py`
  - Runs a small script and captures stdout.
  - Captures stderr, merged into the same stream.
  - Reports a non-zero exit code.
  - Resolves the config-relative script path.

The GUI layer is not unit tested. Its wiring is checked by hand once the core is green.

## 9. Decisions and rationale

| Decision | Why |
| --- | --- |
| INI via `configparser` | Scott's preference. Standard library, hand-editable, sections and keys match the shape of the data. |
| Script path plus params template | Keeps the config declarative. No shell, so a query is never re-parsed by a command interpreter. |
| tkinter | Ships with Python, nothing to install, adequate for three panes and a list. |
| New project beside the other projects in the agent workspace | The tool is unrelated to BetterBeeper and must not touch that repository. Its own git repo, local commits only, nothing pushed. |
| Package with a testable core | The rules that fail silently (argument splitting, key casing, `%` in queries, history order) are exactly the ones worth a unit test. |
| History in a separate INI file | As requested, and it keeps the machine-managed file apart from the hand-edited one. |
| Literal token substitution, not `str.format` | A query may contain braces. |
| A hand-written tokeniser | A quote only opens a region at the start of a token or straight after an equals sign, so `--soql "{soql}"` and `--soql="{soql}"` both work while an apostrophe in a plain value stays a character. Backslashes are never escapes, so a Windows path survives intact. |
| Child runs with the script's own folder as its working directory | Relative paths inside the user's script behave the same on every run, and files the script writes land next to it. |

## 10. Acceptance criteria

1. `python soql_runner.py` opens the main window with the logins from the config file.
2. Selecting a login shows that login's saved queries, and no others.
3. A query entered in the editor and run with a login and script selected produces a child process whose argument list contains the login and the query as separate arguments.
4. The child's stdout and stderr both appear in the output window as they are produced.
5. Searching the output for text filters or highlights the matching lines, and the match count is correct.
6. The query that was run appears in the selected login's history and in the history file on disk.
7. A second run with a different login keeps both logins' histories separate.
8. The whole test suite passes on Python 3.12 with tkinter 8.6.
