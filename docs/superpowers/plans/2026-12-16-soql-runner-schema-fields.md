# Schema Tool and Field Picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Press F7 to run a configured Python tool for the table named in the current SOQL, read the schema table it prints, tick fields in a new full screen view, and insert the ticked names into the query's field list.

**Architecture:** Two new rule modules carry the logic: `soqlrunner/soql.py` finds the table and rewrites the field list, `soqlrunner/schema.py` parses the tool's output. `soqlrunner/settings.py` reads a `[schema]` section, `soqlrunner/scriptdef.py` builds its command line, and `soqlrunner/tui.py` gains a third view that runs the tool through the existing `ScriptRunner` and drains it in a background task.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-schema-fields-design.md`.
- Config changes go in `config/soql-runner-example.ini` only. `config/soql-runner.ini` is never created or edited.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` and keep the repository's CRLF line endings. After every edit run the normaliser on the file touched.
- No new dependency.
- The existing views, keys and tests keep working exactly as they do now.
- One conventional commit per task. Nothing is pushed until the last task.
- Never append `2>&1` to a `python -m unittest` command; PowerShell 5.1 has no `&&`.

---

### Task 1: find the table and add fields to the query

**Files:**
- Create: `soqlrunner/soql.py`
- Test: `tests/test_soql.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `soql.SelectList(start: int, end: int, table: str)`,
  `soql.find_select(query: str) -> SelectList | None`,
  `soql.table_name(query: str) -> str | None`,
  `soql.field_names(query: str) -> tuple[str, ...]`,
  `soql.add_fields(query: str, names: Iterable[str]) -> tuple[str, int] | None`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_soql.py` with `unittest.TestCase` classes `TableNameTest` and
`AddFieldsTest`. Cover every case listed under Testing in the spec, using the
sample rows' table names (`Account`, `Opportunity`) for realism.

```python
class TableNameTest(unittest.TestCase):
    def test_the_table_follows_from(self):
        self.assertEqual(table_name("SELECT Id FROM Account"), "Account")

    def test_the_keyword_is_found_in_any_case(self):
        self.assertEqual(table_name("select Id from Opportunity"), "Opportunity")

    def test_a_string_holding_the_word_from_is_ignored(self):
        self.assertEqual(
            table_name("SELECT Id FROM Account WHERE Name = 'from here'"), "Account"
        )

    def test_a_subquery_in_the_field_list_is_skipped(self):
        self.assertEqual(
            table_name("SELECT Id, (SELECT Name FROM Contacts) FROM Account"), "Account"
        )

    def test_no_from_means_no_table(self):
        self.assertIsNone(table_name("SELECT Id"))

    def test_a_subquery_after_from_means_no_table(self):
        self.assertIsNone(table_name("SELECT Id FROM (SELECT Name FROM Contact)"))

    def test_a_custom_object_name_is_kept_whole(self):
        self.assertEqual(table_name("SELECT Id FROM Custom_Object__c"), "Custom_Object__c")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_soql -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'soqlrunner.soql'`.

- [ ] **Step 3: Write the module**

```python
"""Read a SOQL query: which table it queries and where its field list sits."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class SelectList:
    """The field list of a query: the text between SELECT and FROM."""

    start: int
    end: int
    table: str


def _words_outside(query: str):
    """Yield (start, end, word) for each word outside quotes and brackets."""
    depth = 0
    quoted = False
    index = 0
    while index < len(query):
        char = query[index]
        if quoted:
            if char == "'":
                quoted = False
            index += 1
            continue
        if char == "'":
            quoted = True
            index += 1
            continue
        if char == "(":
            depth += 1
            index += 1
            continue
        if char == ")":
            depth = max(0, depth - 1)
            index += 1
            continue
        match = _WORD.match(query, index)
        if match:
            if depth == 0:
                yield match.start(), match.end(), match.group(0)
            index = match.end()
            continue
        index += 1


def find_select(query: str) -> SelectList | None:
    """The first SELECT and the first FROM outside quotes and brackets."""
    select_end = None
    for start, end, word in _words_outside(query):
        lowered = word.lower()
        if select_end is None:
            if lowered == "select":
                select_end = end
            continue
        if lowered == "from":
            rest = query[end:]
            stripped = rest.lstrip()
            if stripped.startswith("("):
                return None
            match = _IDENTIFIER.match(stripped)
            if match is None:
                return None
            return SelectList(select_end, start, match.group(0))
    return None
```

`table_name` returns `find_select(query).table` or None. `field_names(query)`
splits the span on commas that are outside quotes and brackets, strips each
part and drops the empty ones. `add_fields` follows the rules in the spec and
returns `(new_query, cursor)` or None.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_soql -v`

Expected: OK.

- [ ] **Step 5: Normalise the line endings and commit**

```powershell
python -c "import pathlib,sys; p=pathlib.Path(sys.argv[1]); b=p.read_bytes(); p.write_bytes(b.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))" soqlrunner/soql.py
python -c "import pathlib,sys; p=pathlib.Path(sys.argv[1]); b=p.read_bytes(); p.write_bytes(b.replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))" tests/test_soql.py
git add soqlrunner/soql.py tests/test_soql.py
git commit -m "feat: read the table and the field list from a SOQL query"
```

---

### Task 2: parse the schema table the tool prints

**Files:**
- Create: `soqlrunner/schema.py`
- Test: `tests/test_schema.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `schema.Field(api_name, type, length, required, custom, label)` and
  `schema.parse_schema(lines: Iterable[str]) -> list[Field]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_schema.py`. The sample rows from the request go in a module
constant `SAMPLE`, with the header, the rule and the first rows.

```python
SAMPLE = [
    "API Name                                           Type            Length   Required   Custom   Label",
    "--------------------------------------------------------------------------------------------------------------------------------------------",
    "AccountId                                          reference       18       False      False    Account ID",
    "Account_Region__c                                  string          1300     False      True     Account Region",
    "Amount                                             currency        0        False      False    Premium",
    "AutoConvertedToLead__c                             boolean         0        True       True     AutoConvertedToLead",
]
```

Cover: the sample rows, a label holding spaces, a row with no label, rows
ending at a blank line, text before and after the table, a header in another
case, a header with no rule after it, a row whose length is not a number, and
output with no table at all.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_schema -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'soqlrunner.schema'`.

- [ ] **Step 3: Write the module**

```python
"""Read the schema table a tool prints into a list of fields."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

HEADER = ("api", "name", "type", "length", "required", "custom", "label")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Field:
    """One row of the schema table."""

    api_name: str
    type: str
    length: int
    required: bool
    custom: bool
    label: str


def _is_rule(line: str) -> bool:
    text = line.strip()
    return len(text) >= 3 and set(text) == {"-"}


def _parse_row(line: str) -> Field | None:
    parts = line.split(None, 5)
    if len(parts) < 5 or _NAME.match(parts[0]) is None:
        return None
    name, kind, length, required, custom = parts[:5]
    label = parts[5].strip() if len(parts) == 6 else ""
    try:
        size = int(length)
    except ValueError:
        return None
    if required.lower() not in ("true", "false") or custom.lower() not in ("true", "false"):
        return None
    return Field(name, kind, size, required.lower() == "true", custom.lower() == "true", label)


def parse_schema(lines: Iterable[str]) -> list[Field]:
    """The fields of the first schema table in the output."""
    rows = [line.rstrip("\r\n") for line in lines]
    for index, line in enumerate(rows):
        if tuple(line.split()) != HEADER and [word.lower() for word in line.split()] != list(HEADER):
            continue
        if index + 1 >= len(rows) or not _is_rule(rows[index + 1]):
            continue
        fields = []
        for row in rows[index + 2 :]:
            field = _parse_row(row)
            if field is None:
                break
            fields.append(field)
        return fields
    return []
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_schema -v`

Expected: OK.

- [ ] **Step 5: Normalise the line endings and commit**

```powershell
git add soqlrunner/schema.py tests/test_schema.py
git commit -m "feat: parse the schema table a tool prints"
```

---

### Task 3: configure the tool and build its command line

**Files:**
- Modify: `soqlrunner/settings.py`
- Modify: `soqlrunner/scriptdef.py`
- Create: `scripts/example_schema.py`
- Modify: `config/soql-runner-example.ini`
- Test: `tests/test_settings.py`, `tests/test_scriptdef.py`

**Interfaces:**
- Consumes: `scriptdef.tokenize_params`.
- Produces: `settings.SchemaEntry(path, params, python, resolved_path)`,
  `Settings.schema: SchemaEntry | None = None`,
  `scriptdef.TABLE_TOKEN = "{table}"`,
  `scriptdef.build_schema_argv(entry: SchemaEntry, login: str, table: str) -> list[str]`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_settings.py` a `SchemaSectionTest`: a full section, a
relative path resolved against the config folder, a missing `path` raising
`ConfigError`, an unusable `params` template raising `ConfigError`, and no
section at all giving `None`.

Add to `tests/test_scriptdef.py` a `BuildSchemaArgvTest`: both placeholders
replaced, a quoted value kept in one token, a table name that contains the
text `{login}` left alone, and the interpreter defaulting to `sys.executable`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_settings tests.test_scriptdef -v`

Expected: FAIL with `AttributeError: module 'soqlrunner.settings' has no attribute 'SchemaEntry'`.

- [ ] **Step 3: Read the section**

In `soqlrunner/settings.py` add:

```python
@dataclass(frozen=True)
class SchemaEntry:
    """The tool that prints the schema of a table."""

    path: str
    params: str
    python: str | None
    resolved_path: Path
```

`_read_schema(parser, config_path)` mirrors `_read_scripts`: no `[schema]`
section gives None, a missing `path` raises `ConfigError`, a `params` template
that `tokenize_params` rejects raises `ConfigError`, `python` is optional, and
the path goes through `resolve_script_path`. `Settings` gains
`schema: SchemaEntry | None = None` and `load_settings` passes it.

- [ ] **Step 4: Build the command line**

In `soqlrunner/scriptdef.py` add `TABLE_TOKEN = "{table}"` and:

```python
def build_schema_argv(entry, login: str, table: str) -> list[str]:
    """The command line for a schema run: interpreter, tool, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = _substitute(tokenize_params(entry.params), {LOGIN_TOKEN: login, TABLE_TOKEN: table})
    return [interpreter, str(entry.resolved_path), *arguments]
```

`substitute(tokens, login, soql)` keeps its signature and becomes a call to
the same private `_substitute(tokens, values)` helper, so a value that happens
to contain another placeholder is never rewritten twice.

- [ ] **Step 5: Add the example tool and the example config**

`scripts/example_schema.py` takes `--login` and `--table` and prints a header,
a rule and a handful of rows in the format of the request, with the table name
in the first line of output so the tool is visibly responding to its argument.

`config/soql-runner-example.ini` gains:

```ini
[schema]
path        = ..\scripts\example_schema.py
params      = --login {login} --table {table}
description = prints the schema of a table
```

- [ ] **Step 6: Run the tests**

Run: `python -m unittest tests.test_settings tests.test_scriptdef -v`

Expected: OK.

- [ ] **Step 7: Normalise, then commit**

```powershell
git add soqlrunner/settings.py soqlrunner/scriptdef.py scripts/example_schema.py config/soql-runner-example.ini tests/test_settings.py tests/test_scriptdef.py
git commit -m "feat: configure the schema tool in the ini file"
```

---

### Task 4: the F7 key and the fields view

**Files:**
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `soql.find_select`, `soql.field_names`, `soql.add_fields`,
  `schema.parse_schema`, `scriptdef.build_schema_argv`,
  `settings.SchemaEntry`, `ScriptRunner`.
- Produces: `Tui.open_fields()`, `Tui.stop_schema()`, `Tui.fields_view` state
  (`schema_state` in `idle`, `loading`, `ready`, `failed`; `schema_fields`;
  `schema_ticks`).

- [ ] **Step 1: Write the failing tests**

Add a `FieldsViewTest` to `tests/test_tui.py`. `make_settings` gains an
optional `schema=True` that writes `schema.py` into the scratch folder and
returns a `Settings` carrying a `SchemaEntry` with
`params='--login {login} --table {table}'`. The runner factory is
`self.factory(FakeRunner)` with `lines=SAMPLE_ROWS`, so the fake child prints a
schema table.

Cover: F7 with no login, with a query that has no table, and with no
`[schema]` section, each leaving the main view and setting `tui.message`; F7
starting the tool with `[sys.executable, <schema.py>, "--login", "ABC-DEV-UAT",
"--table", "Account"]` and the view switching to `fields`; the loading line
before the tool ends and the rows after it; a second F7 on the same table not
starting a second child; Space ticking and Enter inserting in schema order with
the cursor after the last name; a field already in the query showing `[-]` and
being skipped; Enter with nothing ticked leaving the query alone; Esc
cancelling with the query unchanged; and a tool that exits non-zero or prints
no table showing the reason and its raw output.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: FAIL with `AttributeError: 'Tui' object has no attribute 'open_fields'`.

- [ ] **Step 3: Add the state and the view**

In `Tui.__init__`:

```python
self._schema_runner: ScriptRunner | None = None
self._schema_lines: list[str] = []
self._schema_fields: tuple[Field, ...] = ()
self._schema_state = "idle"
self._schema_note = ""
self._schema_table = ""
self._schema_key: tuple[str, str] | None = None
self._schema_cache: dict[tuple[str, str], tuple[Field, ...]] = {}
self._schema_ticks: set[str] = set()
self._schema_matches: list[FuzzyMatch] = []
self._schema_index = 0
self._schema_top = 0
self._schema_message = ""

self.fields_filter = TextArea(multiline=False, prompt=[("class:label", " filter ")])
self.fields_filter.buffer.on_text_changed += self._on_fields_filter_changed
```

The view is an `HSplit` of `self.fields_box` (a `BoxedArea` over
`Window(SlicedLines(self._fields_rows))`), `self.fields_filter`, a status line
and a hint line, added to `root` as a third `ConditionalContainer` filtered on
`self._view == "fields"`. `STYLE` gains `"field.required": "bold"` and
`"field.present": "dim"`.

- [ ] **Step 4: Add the actions**

- `open_fields()` checks, in order: a login is selected, the config has a
  `[schema]` section, the query names a table, no other schema request is
  running. Each failure sets `self._message` and returns.
- It clears the ticks and the filter, sets `self._schema_key`, and either takes
  the cached fields (`_schema_state = "ready"`) or starts a runner
  (`_schema_state = "loading"`) and `self.app.create_background_task(self._drain_schema())`.
- `_drain_schema()` reads lines until the runner is finished, then parses them.
  Empty fields or a non-zero exit code give `failed` with a note; otherwise
  `ready`, and the fields are cached under the key.
- `_toggle_field()` adds or removes the highlighted API name in
  `self._schema_ticks`; a field already in the query is left alone.
- `_insert_fields()` collects the ticked names in schema order, calls
  `add_fields(self.editor.text, names)`, and on None sets
  `self._schema_message`; otherwise sets `self.editor.text`, puts the cursor at
  the returned offset, and calls `_leave_fields()`.
- `_leave_fields()` returns to the main view and focuses the editor. It does
  not stop the tool.
- `stop_schema()` stops the runner if it is running, and `quit()` calls it.
- `open_fields` uses `scriptdef.build_schema_argv` and
  `self._schema_problem(entry)` for a missing file, the same shape as
  `_script_problem`.

- [ ] **Step 5: Add the keys**

```python
fields = Condition(lambda: self._view == "fields")

@bindings.add("f7", filter=main)
def _f7(event):
    self.open_fields()

@bindings.add("up", filter=fields)
def _fields_up(event):
    self._move_field(-1)

@bindings.add("down", filter=fields)
def _fields_down(event):
    self._move_field(1)

@bindings.add("home", filter=fields)
def _fields_home(event):
    self._jump_field(False)

@bindings.add("end", filter=fields)
def _fields_end(event):
    self._jump_field(True)

@bindings.add("space", filter=fields)
def _fields_tick(event):
    self._toggle_field()

@bindings.add("enter", filter=fields)
def _fields_insert(event):
    self._insert_fields()

@bindings.add("escape", filter=fields)
def _fields_cancel(event):
    self._leave_fields()
```

The main hint line gains `F7 fields`. In the `ready` state Up, Down, Home and
End move the highlight; in the `failed` state they scroll the raw output.

- [ ] **Step 6: Document it**

In `README.md` add a section on the `[schema]` section and the F7 fields view,
with the keys and what insertion does.

- [ ] **Step 7: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 8: Normalise and commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py README.md
git commit -m "feat: pick fields from the table schema with F7"
```

---

### Task 5: final checks

**Files:**
- Modify: none expected.

- [ ] **Step 1: Run the tkinter scan**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0.

- [ ] **Step 2: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 3: Check the line endings of every file touched**

Run: `python -c "import pathlib,sys; bad=[]; [bad.append(str(p)) for p in [pathlib.Path(x) for x in sys.argv[1:]] if b'\n' in p.read_bytes().replace(b'\r\n',b'')]; print('lone LF in:', bad); sys.exit(1 if bad else 0)" soqlrunner/soql.py soqlrunner/schema.py soqlrunner/settings.py soqlrunner/scriptdef.py soqlrunner/tui.py scripts/example_schema.py config/soql-runner-example.ini tests/test_soql.py tests/test_schema.py tests/test_settings.py tests/test_scriptdef.py tests/test_tui.py README.md`

Expected: prints `lone LF in: []` and exits 0.

- [ ] **Step 4: Check the tree and push**

Run: `git status -sb`, then `git push origin main`.

- [ ] **Step 5: Report to the caller**

Report the suite count, the exact command line the tool was started with in the
test, the insertion result for the sample query, and that the real console key
path and the real tool have not been exercised by machine.
