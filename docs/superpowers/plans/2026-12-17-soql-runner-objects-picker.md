# SOQL Runner objects picker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F8 opens a picker that lists the objects the selected login can see, and Enter puts the chosen object in the query as its table.

**Architecture:** The tool is named in a new `[objects]` section and run the way the schema tool is, in the background. Its output is read by a new `soqlrunner/objects.py`, which mirrors `soqlrunner/schema.py`. The picker is a new view in `soqlrunner/tui.py` built the way the field picker is, and Enter uses a new `set_table` in `soqlrunner/soql.py`.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Python 3.12 with prompt_toolkit 3.0.53; no new dependencies.
- Every file is LF and is written with `encoding="utf-8"`; there is no `.gitattributes`.
- Tests live in `tests/` and are run from the project root with `python -m unittest ...`. Never append `2>&1` to a unittest command.
- One commit per task, conventional commits (`feat:`, `docs:`), on `main`. Push once, at the end of the plan.
- The whole suite must be green at the end of every task: `python -m unittest discover -s tests -t .` — 539 tests, 8 skips, about 140 seconds, before this plan.
- Plan checkboxes are left unticked.
- Nothing outside the objects picker changes: no new keys other than F8, and no change to the field picker, the output view, the table or the cell box.

## File Structure

- `soqlrunner/settings.py` — `ObjectsEntry` and the `[objects]` section.
- `soqlrunner/scriptdef.py` — `build_objects_argv`.
- `soqlrunner/objects.py` — `Object` and `parse_objects`, a new module beside `schema.py`.
- `soqlrunner/soql.py` — `set_table`, and the table's place in `SelectList`.
- `soqlrunner/tui.py` — the objects state, the objects view, F8 and its keys.
- `scripts/example_objects.py` — the stand-in tool, beside the other two examples.
- `config/soql-runner-example.ini` — the `[objects]` section.
- `tests/test_settings.py`, `tests/test_scriptdef.py`, `tests/test_objects.py`, `tests/test_soql.py`, `tests/test_tui.py` — the tests.
- `README.md` — the key, the section and what Enter does.

---

### Task 1: The `[objects]` section, the command line and the example script

**Files:**
- Modify: `soqlrunner/settings.py` — `ObjectsEntry`, `Settings.objects`, `_read_objects`, `load_settings`
- Modify: `soqlrunner/scriptdef.py` — `build_objects_argv`
- Create: `scripts/example_objects.py`
- Modify: `config/soql-runner-example.ini`
- Test: `tests/test_settings.py`, `tests/test_scriptdef.py`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `ObjectsEntry(path, params, python, resolved_path)` and `Settings.objects: ObjectsEntry | None` in `soqlrunner/settings.py`; `build_objects_argv(entry: ObjectsEntry, login: str) -> list[str]` in `soqlrunner/scriptdef.py`. Task 4 uses both.

- [ ] **Step 1: Write the failing settings tests**

Add this class to `tests/test_settings.py`, after the last test class in the file:

```python
class ObjectsSectionTest(SettingsTestCase):
    def test_the_objects_section_is_read(self):
        config = self.write_config(
            "[objects]\npath = scripts/example_objects.py\nparams = --login {login}\n"
        )

        result = settings.load_settings(config)

        self.assertIsNotNone(result.objects)
        self.assertEqual(result.objects.path, "scripts/example_objects.py")
        self.assertEqual(result.objects.params, "--login {login}")
        self.assertIsNone(result.objects.python)
        self.assertEqual(
            result.objects.resolved_path,
            (config.parent / "scripts" / "example_objects.py").resolve(),
        )

    def test_no_objects_section_gives_none(self):
        config = self.write_config(CONFIG)

        self.assertIsNone(settings.load_settings(config).objects)

    def test_an_objects_section_with_no_path_is_an_error(self):
        config = self.write_config("[objects]\nparams = --login {login}\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("has no 'path'", str(caught.exception))

    def test_an_unusable_params_template_is_an_error(self):
        config = self.write_config('[objects]\npath = o.py\nparams = --login "{login}\n')

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_interpreter_can_be_overridden(self):
        config = self.write_config(
            "[objects]\npath = o.py\nparams = --login {login}\n"
            "python = C:/Python312/python.exe\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(result.objects.python, "C:/Python312/python.exe")
```

- [ ] **Step 2: Write the failing command line test**

In `tests/test_scriptdef.py`, change the import to:

```python
from soqlrunner.settings import ObjectsEntry, SchemaEntry, ScriptEntry
```

and add this class at the end of the file, before `if __name__ == "__main__":`:

```python
class BuildObjectsArgvTest(unittest.TestCase):
    def make_entry(self, params: str, python: str | None = None) -> ObjectsEntry:
        return ObjectsEntry(
            path="scripts/example_objects.py",
            params=params,
            python=python,
            resolved_path=Path("C:/work/scripts/example_objects.py"),
        )

    def test_the_login_is_passed(self):
        argv = scriptdef.build_objects_argv(
            self.make_entry("--login {login}"), "a@b.com"
        )

        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(
            argv[1:], ["C:/work/scripts/example_objects.py", "--login", "a@b.com"]
        )

    def test_the_interpreter_can_be_overridden(self):
        argv = scriptdef.build_objects_argv(
            self.make_entry("--login {login}", python="C:/Python312/python.exe"),
            "a@b.com",
        )

        self.assertEqual(argv[0], "C:/Python312/python.exe")
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m unittest tests.test_settings tests.test_scriptdef -v`

Expected: ERROR — `ImportError: cannot import name 'ObjectsEntry'`.

- [ ] **Step 4: Add the entry and the section**

In `soqlrunner/settings.py`, after `class SchemaEntry`:

```python
@dataclass(frozen=True)
class ObjectsEntry:
    """The tool that prints the list of objects."""

    path: str
    params: str
    python: str | None
    resolved_path: Path
```

In `class Settings`, after `schema: SchemaEntry | None = None`:

```python
    objects: ObjectsEntry | None = None
```

After `_read_schema`:

```python
def _read_objects(parser: configparser.ConfigParser, config_path: Path) -> ObjectsEntry | None:
    """The objects tool, or None when the config does not name one.

    The section is read the way the schema section is: a missing path or a
    parameter template that cannot be tokenised is a configuration error, so
    the problem shows up at startup rather than when F8 is pressed.
    """
    if not parser.has_section("objects"):
        return None
    from .scriptdef import tokenize_params

    raw_path = (parser.get("objects", "path", fallback="") or "").strip()
    if not raw_path:
        raise ConfigError(config_path, "section [objects] has no 'path'")
    python = (parser.get("objects", "python", fallback="") or "").strip()
    params = parser.get("objects", "params", fallback="")
    try:
        tokenize_params(params)
    except ValueError as exc:
        raise ConfigError(
            config_path, f"section [objects] has an unusable params template: {exc}"
        ) from exc
    return ObjectsEntry(
        path=raw_path,
        params=params,
        python=python or None,
        resolved_path=resolve_script_path(config_path, raw_path),
    )
```

In `load_settings`, the returned `Settings(` gains:

```python
        schema=_read_schema(parser, config_path),
        objects=_read_objects(parser, config_path),
```

- [ ] **Step 5: Add the command line builder**

In `soqlrunner/scriptdef.py`, change the import to:

```python
from .settings import ObjectsEntry, SchemaEntry, ScriptEntry
```

and after `build_schema_argv`:

```python
def build_objects_argv(entry: ObjectsEntry, login: str) -> list[str]:
    """The command line for an objects run: interpreter, tool, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = _substitute(tokenize_params(entry.params), {LOGIN_TOKEN: login})
    return [interpreter, str(entry.resolved_path), *arguments]
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m unittest tests.test_settings tests.test_scriptdef -v`

Expected: OK.

- [ ] **Step 7: Write the example script**

Create `scripts/example_objects.py`:

```python
"""Example objects tool for the SOQL Runner.

It prints the list of objects, in the format the runner reads: a header line,
a rule of dashes, then one row per object with the API name, the label, and
True or False for custom, queryable, createable, updateable and deletable.

This is a stand-in so the objects picker can be tried before a real tool is
pointed at. Point the [objects] section of the configuration at your own script
to replace it. A real tool would ask the org; this one prints the same list
whatever it is asked for.
"""

from __future__ import annotations

import argparse
import sys

HEADER = (
    f"{'API Name':<50}{'Label':<46}{'Custom':<9}{'Queryable':<11}"
    f"{'Createable':<11}{'Updateable':<11}Deletable"
)
RULE = "-" * 150

# API name, label, custom, queryable, createable, updateable, deletable
OBJECTS = (
    ("AIPredictionEvent", "AI Prediction Event", False, False, False, False, False),
    ("AcceptedEventRelation", "Accepted Event Relation", False, True, False, False, False),
    ("Account", "Account", False, True, True, True, True),
    ("AccountChangeEvent", "Account Change Event", False, False, False, False, False),
    ("AccountContactRelation", "Account Contact Relationship", False, True, True, True, True),
    ("AccountContactRole", "Account Contact Role", False, True, True, True, True),
    ("AccountContactRoleChangeEvent", "Account Contact Role Change Event", False, False, False, False, False),
    ("AccountFeed", "Account Feed", False, True, False, False, True),
    ("AccountHistory", "Account History", False, True, False, False, False),
    ("AccountPartner", "Account Partner", False, True, True, False, True),
    ("AccountShare", "Account Share", False, True, True, True, True),
    ("ActionLinkGroupTemplate", "Action Link Group Template", False, True, True, True, True),
    ("ActionLinkTemplate", "Action Link Template", False, True, True, True, True),
    ("ActivityHistory", "Activity History", False, False, False, False, False),
    ("AdditionalNumber", "Additional Directory Number", False, True, True, True, True),
    ("Address", "Address", False, True, True, True, True),
    ("AddressHistory", "Address History", False, True, False, False, False),
    ("AggregateResult", "Aggregate Result", False, False, False, False, False),
    ("Announcement", "Announcement", False, True, True, True, True),
    ("ApexClass", "Apex Class", False, True, True, True, True),
    ("ApexComponent", "Visualforce Component", False, True, True, True, True),
    ("ApexEmailNotification", "Apex Email Notification", False, True, True, True, True),
    ("ApexLog", "Apex Debug Log", False, True, False, False, True),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example objects tool.")
    parser.add_argument("--login", required=True, help="the login that was selected")
    args = parser.parse_args(argv)

    print(f"login: {args.login}")
    print()
    print(HEADER)
    print(RULE)
    for name, label, custom, queryable, createable, updateable, deletable in OBJECTS:
        print(
            f"{name:<50}{label:<46}{str(custom):<9}{str(queryable):<11}"
            f"{str(createable):<11}{str(updateable):<11}{deletable}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 8: Show the section in the example configuration**

Append to `config/soql-runner-example.ini`:

```ini

; [objects] names the tool that prints the list of objects, for the picker on
; F8. {login} is the selected login. Leave the section out and F8 says no tool
; is configured.

[objects]
path        = ../scripts/example_objects.py
params      = --login {login}
; python    = C:\Python312\python.exe
```

- [ ] **Step 9: Check the example script runs**

Run: `python scripts/example_objects.py --login ABC-DEV-UAT`

Expected: the login line, a blank line, the header, the rule and 23 rows, with the last row ending `ApexLog ... False True False False True`.

- [ ] **Step 10: Commit**

```bash
git add soqlrunner/settings.py soqlrunner/scriptdef.py scripts/example_objects.py config/soql-runner-example.ini tests/test_settings.py tests/test_scriptdef.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: name the objects tool in the configuration'
```

---

### Task 2: Read the objects table a tool prints

**Files:**
- Create: `soqlrunner/objects.py`
- Test: `tests/test_objects.py`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `Object(api_name, label, custom, queryable, createable, updateable, deletable)` and `parse_objects(lines: Iterable[str]) -> list[Object]` in `soqlrunner/objects.py`. Task 4 imports both.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_objects.py`:

```python
"""Tests for reading the objects table a tool prints."""

import unittest

from soqlrunner.objects import Object, parse_objects

# The rows from the request, with the header and the rule as they were shown.
SAMPLE = [
    "API Name                                           Label                                         Custom   Queryable  Createable Updateable Deletable",
    "------------------------------------------------------------------------------------------------------------------------------------------------------",
    "AIPredictionEvent                                  AI Prediction Event                           False    False      False      False      False",
    "AcceptedEventRelation                              Accepted Event Relation                       False    True       False      False      False",
    "Account                                            Account                                       False    True       True       True       True",
    "AccountContactRelation                             Account Contact Relationship                  False    True       True       True       True",
    "ApexLog                                            Apex Debug Log                                False    True       False      False      True",
]

HEADER = SAMPLE[0]
RULE = SAMPLE[1]


class ParseObjectsTest(unittest.TestCase):
    def test_the_sample_rows_are_read(self):
        objects = parse_objects(SAMPLE)

        self.assertEqual(len(objects), 5)
        self.assertEqual(
            objects[0],
            Object("AIPredictionEvent", "AI Prediction Event", False, False, False, False, False),
        )
        self.assertEqual(
            objects[2], Object("Account", "Account", False, True, True, True, True)
        )

    def test_the_flags_are_booleans(self):
        objects = parse_objects(SAMPLE)

        self.assertIs(objects[1].queryable, True)
        self.assertIs(objects[1].createable, False)
        self.assertIs(objects[4].deletable, True)
        self.assertIs(objects[0].custom, False)

    def test_a_label_holding_spaces_stays_whole(self):
        objects = parse_objects(SAMPLE)

        self.assertEqual(objects[3].label, "Account Contact Relationship")

    def test_a_label_holding_several_spaces_stays_whole(self):
        objects = parse_objects(
            [HEADER, RULE, "Account  Account  Contact  False  True  True  True  True"]
        )

        self.assertEqual(objects[0].label, "Account  Contact")

    def test_the_rows_end_at_a_blank_line(self):
        objects = parse_objects(SAMPLE + ["", "Address  Address  False  True  True  True  True"])

        self.assertEqual(len(objects), 5)

    def test_text_before_the_table_is_ignored(self):
        objects = parse_objects(["login: ABC-DEV-UAT", "", *SAMPLE])

        self.assertEqual(len(objects), 5)

    def test_text_after_the_table_is_ignored(self):
        objects = parse_objects(SAMPLE + ["", "5 objects"])

        self.assertEqual(len(objects), 5)

    def test_the_header_is_found_in_another_case(self):
        objects = parse_objects(
            [
                "api name  label  custom  queryable  createable  updateable  deletable",
                RULE,
                *SAMPLE[2:],
            ]
        )

        self.assertEqual(len(objects), 5)

    def test_a_header_with_no_rule_after_it_is_skipped(self):
        objects = parse_objects([HEADER, "something else", HEADER, RULE, *SAMPLE[2:]])

        self.assertEqual(len(objects), 5)

    def test_a_header_with_no_rule_and_no_table_gives_nothing(self):
        self.assertEqual(parse_objects([HEADER, *SAMPLE[2:]]), [])

    def test_a_row_whose_flag_is_not_true_or_false_ends_the_rows(self):
        objects = parse_objects(
            [HEADER, RULE, SAMPLE[2], "Address  Address  False  yes  True  True  True"]
        )

        self.assertEqual(len(objects), 1)

    def test_a_row_whose_name_is_not_an_api_name_ends_the_rows(self):
        objects = parse_objects(
            [HEADER, RULE, SAMPLE[2], "2024  Address  False  True  True  True  True"]
        )

        self.assertEqual(len(objects), 1)

    def test_a_row_with_too_few_parts_ends_the_rows(self):
        objects = parse_objects([HEADER, RULE, SAMPLE[2], "Address  Address  False  True"])

        self.assertEqual(len(objects), 1)

    def test_output_with_no_table_gives_nothing(self):
        self.assertEqual(parse_objects(["login: ABC-DEV-UAT", "no objects"]), [])

    def test_no_output_gives_nothing(self):
        self.assertEqual(parse_objects([]), [])

    def test_a_line_ending_in_a_carriage_return_is_read(self):
        objects = parse_objects([line + "\r" for line in SAMPLE])

        self.assertEqual(objects[3].label, "Account Contact Relationship")

    def test_only_the_first_table_is_read(self):
        objects = parse_objects(
            SAMPLE + [HEADER, RULE, "Address  Address  False  True  True  True  True"]
        )

        self.assertEqual(len(objects), 5)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_objects -v`

Expected: ERROR — `ModuleNotFoundError: No module named 'soqlrunner.objects'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/objects.py`:

```python
"""Read the objects table a tool prints into a list of objects.

The tool's output is searched for a table rather than assumed to be one, so
anything it prints before or after the table is ignored. A row only counts
when it has the shape of the table: an API name, a label, and True or False
for the five flags. The label sits between the name and the flags and may hold
spaces, so a row is read from both ends: the first word is the name, the last
five words are the flags, and what lies between them is the label.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

HEADER = (
    "api",
    "name",
    "label",
    "custom",
    "queryable",
    "createable",
    "updateable",
    "deletable",
)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_FLAGS = ("true", "false")
_ROW = re.compile(r"\s*(\S+)\s+(.*?)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s*\Z")


@dataclass(frozen=True)
class Object:
    """One row of the objects table."""

    api_name: str
    label: str
    custom: bool
    queryable: bool
    createable: bool
    updateable: bool
    deletable: bool


def _is_header(line: str) -> bool:
    return tuple(word.lower() for word in line.split()) == HEADER


def _is_rule(line: str) -> bool:
    text = line.strip()
    return len(text) >= 3 and set(text) == {"-"}


def _parse_row(line: str) -> Object | None:
    """One object, or None when the line is not a row of the table."""
    match = _ROW.match(line)
    if match is None:
        return None
    name, label, *flags = match.groups()
    if _NAME.match(name) is None:
        return None
    if any(flag.lower() not in _FLAGS for flag in flags):
        return None
    custom, queryable, createable, updateable, deletable = (
        flag.lower() == "true" for flag in flags
    )
    return Object(
        api_name=name,
        label=label,
        custom=custom,
        queryable=queryable,
        createable=createable,
        updateable=updateable,
        deletable=deletable,
    )


def parse_objects(lines: Iterable[str]) -> list[Object]:
    """The objects of the first objects table in the output.

    An empty list means no table was found, or the table had no rows that fit.
    """
    rows = [line.rstrip("\r\n") for line in lines]
    for index, line in enumerate(rows):
        if not _is_header(line):
            continue
        if index + 1 >= len(rows) or not _is_rule(rows[index + 1]):
            # A header with no rule under it is not the start of a table.
            continue
        objects = []
        for row in rows[index + 2 :]:
            item = _parse_row(row)
            if item is None:
                break
            objects.append(item)
        return objects
    return []
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_objects -v`

Expected: 16 tests, OK.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/objects.py tests/test_objects.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: read the objects table a tool prints'
```

---

### Task 3: `set_table`, and where the table sits in the query

**Files:**
- Modify: `soqlrunner/soql.py` — `SelectList`, `find_select`, and a new `set_table`
- Test: `tests/test_soql.py`

**Interfaces:**
- Consumes: nothing from an earlier task.
- Produces: `set_table(query: str, name: str) -> tuple[str, int] | None` in `soqlrunner/soql.py`, and two new fields on `SelectList`, `table_start` and `table_end`, both defaulting to 0. Task 5 uses `set_table`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_soql.py`, change the import to:

```python
from soqlrunner.soql import add_fields, field_names, find_select, set_table, table_name
```

and add this class at the end of the file, before `if __name__ == "__main__":`:

```python
class SetTableTest(unittest.TestCase):
    def test_the_table_is_replaced(self):
        text, cursor = set_table("SELECT Id FROM Account", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")
        self.assertEqual(cursor, len("SELECT Id FROM Contact"))

    def test_the_rest_of_the_query_is_kept(self):
        text, _cursor = set_table(
            "SELECT Id FROM Account WHERE Name = 'Bob'", "Contact"
        )

        self.assertEqual(text, "SELECT Id FROM Contact WHERE Name = 'Bob'")

    def test_the_keywords_are_found_in_any_case(self):
        text, _cursor = set_table("select Id from Account", "Contact")

        self.assertEqual(text, "select Id from Contact")

    def test_a_query_with_no_from_gets_one(self):
        text, cursor = set_table("SELECT Id", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")
        self.assertEqual(cursor, len("SELECT Id FROM Contact"))

    def test_the_whitespace_at_the_end_is_dropped_before_the_from(self):
        text, _cursor = set_table("SELECT Id\n", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")

    def test_a_query_with_no_select_is_left_alone(self):
        self.assertIsNone(set_table("FROM Account", "Contact"))

    def test_an_empty_query_is_left_alone(self):
        self.assertIsNone(set_table("", "Contact"))

    def test_a_from_that_names_no_table_is_left_alone(self):
        self.assertIsNone(
            set_table("SELECT Id FROM (SELECT Name FROM Contact)", "Account")
        )

    def test_a_from_with_nothing_after_it_is_left_alone(self):
        self.assertIsNone(set_table("SELECT Id FROM", "Contact"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_soql -v`

Expected: ERROR — `ImportError: cannot import name 'set_table'`.

- [ ] **Step 3: Record where the table sits**

In `soqlrunner/soql.py`, `SelectList` gains the two places:

```python
@dataclass(frozen=True)
class SelectList:
    """The field list of a query: the text between SELECT and FROM.

    start is the index just after the SELECT keyword and end is the index of
    the FROM keyword, so query[start:end] is the field list with the
    whitespace that surrounds it. table_start and table_end are the places of
    the table name itself.
    """

    start: int
    end: int
    table: str
    table_start: int = 0
    table_end: int = 0
```

and the end of `find_select` becomes:

```python
        rest = query[end:].lstrip()
        if rest.startswith("("):
            return None
        match = _IDENTIFIER.match(rest)
        if match is None:
            return None
        offset = len(query[end:]) - len(rest)
        return SelectList(
            select_end,
            start,
            match.group(0),
            end + offset + match.start(),
            end + offset + match.end(),
        )
```

- [ ] **Step 4: Write `set_table`**

After `add_fields` in `soqlrunner/soql.py`:

```python
def set_table(query: str, name: str) -> tuple[str, int] | None:
    """Name the table the query reads from. Returns the new query and the cursor spot.

    The name replaces the table the query already has, and the cursor spot is
    the end of the new name. A query with a SELECT and no FROM gets
    ` FROM <name>` at its end. None comes back when the name cannot be placed:
    no SELECT at all, or a FROM that names no table, such as a subquery.
    """
    found = find_select(query)
    if found is not None:
        text = query[: found.table_start] + name + query[found.table_end :]
        return text, found.table_start + len(name)
    select_end = None
    for _start, end, word in _words_outside(query):
        if select_end is None:
            if word.lower() == "select":
                select_end = end
            continue
        if word.lower() == "from":
            # A FROM that names no table has nothing to replace.
            return None
    if select_end is None:
        return None
    text = query.rstrip() + f" FROM {name}"
    return text, len(text)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_soql -v`

Expected: OK. `find_select` still returns the same start, end and table, so the tests that read them are untouched.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/soql.py tests/test_soql.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: put a table name in a query'
```

---
### Task 4: F8 opens the objects picker

**Files:**
- Modify: `soqlrunner/tui.py` — the imports, `STYLE`, `Tui.__init__`, the properties, the drawing and movement methods, `open_objects` and its helpers, `quit`, `_hint_text` and the key bindings
- Test: `tests/test_tui.py` — `make_settings` and a new `ObjectsViewTest`

**Interfaces:**
- Consumes: `ObjectsEntry` and `Settings.objects` from Task 1, `Object` and `parse_objects` from Task 2.
- Produces: `Tui.open_objects()`, `Tui.stop_objects()`, the properties `objects_state`, `objects_message`, `objects_index`, `objects_top`, `objects_height` and `objects_matches`, and the methods `_objects_rows`, `_move_object`, `_page_object`, `_jump_object` and `_leave_objects`. Task 5 adds `_choose_object`.

- [ ] **Step 1: Let the test settings carry an objects tool**

In `tests/test_tui.py`, change the settings import to:

```python
from soqlrunner.settings import ObjectsEntry, SchemaEntry, ScriptEntry, Settings
```

Change `make_settings` to take the tool and to build it:

```python
def make_settings(
    folder,
    logins=("ABC-DEV-UAT", "ABC-DEV-PROD", "DEF-PROD-UAT"),
    schema=False,
    objects=False,
):
```

and, before the `return Settings(` in the same function:

```python
    objects_entry = None
    if objects:
        objects_path = folder / "objects.py"
        objects_path.write_text("print('objects')\n", encoding="utf-8")
        objects_entry = ObjectsEntry(
            path="objects.py",
            params="--login {login}",
            python=None,
            resolved_path=objects_path,
        )
```

and in the `Settings(` it returns, after `schema=schema_entry,`:

```python
        objects=objects_entry,
```

Add the key constant beside `F7`:

```python
F8 = "\x1b[19~"
```

- [ ] **Step 2: Write the failing tests**

Add this to `tests/test_tui.py`, after `FieldsViewTest` and before `RealSchemaToolTest`:

```python
# What the example objects tool prints: a header, a rule, then one row per
# object.
OBJECTS_ROWS = [
    "API Name                Label                     Custom  Queryable  Createable  Updateable  Deletable",
    "----------------------------------------------------------------------------------------------------",
    "Account                 Account                   False   True       True        True        True",
    "AccountHistory          Account History           False   True       False       False       False",
    "Custom_Object__c        Custom Object             True    True       True        True        True",
]


class ObjectsViewTest(TuiTestCase):
    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    def objects_runner(self, lines=None, exit_code=0, blocking=False):
        rows = OBJECTS_ROWS if lines is None else lines
        return self.factory(
            lambda: FakeRunner(lines=rows, exit_code=exit_code, blocking=blocking)
        )

    async def open_objects(self, chunks=(), runner_factory=None, settings=None):
        settings = settings if settings is not None else self.objects_settings()
        factory = runner_factory if runner_factory is not None else self.objects_runner()
        return await self.drive(
            [ENTER, F8, *chunks], settings=settings, runner_factory=factory
        )

    async def test_the_hint_line_offers_f8(self):
        tui = await self.drive([])

        self.assertIn("F8 objects", row_text(tui._hint_text()))

    async def test_f8_without_a_login_says_so(self):
        tui = await self.drive([F8], settings=self.objects_settings())

        self.assertEqual(tui.message, "Select a login first.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f8_without_an_objects_section_says_so(self):
        tui = await self.drive([ENTER, F8])

        self.assertEqual(tui.message, "No objects tool is configured.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f8_with_a_missing_tool_file_says_so(self):
        settings = replace(
            self.objects_settings(),
            objects=ObjectsEntry(
                path="gone.py",
                params="--login {login}",
                python=None,
                resolved_path=self.tmp / "gone.py",
            ),
        )

        tui = await self.drive([ENTER, F8], settings=settings)

        self.assertIn("file not found", tui.message)
        self.assertEqual(self.runners, [])

    async def test_f8_starts_the_tool_with_the_login(self):
        settings = self.objects_settings()

        tui = await self.open_objects(settings=settings)

        self.assertEqual(len(self.runners), 1)
        argv, cwd = self.runners[0].calls[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(settings.objects.resolved_path))
        self.assertEqual(argv[2:], ["--login", "ABC-DEV-UAT"])
        self.assertEqual(cwd, settings.objects.resolved_path.parent)
        self.assertEqual(tui.view, "objects")

    async def test_the_list_appears_when_the_tool_ends(self):
        tui = await self.open_objects()

        self.assertEqual(tui.objects_state, "ready")
        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[0].startswith(" Account"))
        self.assertIn("True", rows[0])
        self.assertIn("Custom_Object__c", rows[2])

    async def test_the_box_names_the_login_and_the_count(self):
        tui = await self.open_objects()

        self.assertIn("ABC-DEV-UAT", tui.objects_box.name())
        self.assertIn("3", tui.objects_box.name())

    async def test_the_view_shows_the_loading_line_while_the_tool_runs(self):
        tui = await self.open_objects(runner_factory=self.objects_runner(blocking=True))

        self.assertEqual(tui.objects_state, "loading")
        self.assertIn("loading", row_text(tui._objects_rows(5, 60)[0]))

    async def test_a_second_f8_on_the_same_login_starts_no_second_tool(self):
        tui = await self.open_objects(chunks=[ESCAPE, F8])

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.view, "objects")
        self.assertEqual(tui.objects_state, "ready")

    async def test_a_failed_request_is_tried_again(self):
        await self.drive(
            [ENTER, F8, ESCAPE, F8],
            settings=self.objects_settings(),
            runner_factory=self.objects_runner(lines=["nothing here"]),
        )

        self.assertEqual(len(self.runners), 2)

    async def test_a_tool_that_fails_shows_the_reason_and_its_output(self):
        tui = await self.open_objects(
            runner_factory=self.objects_runner(
                lines=["login: ABC-DEV-UAT", "no objects"], exit_code=1
            )
        )

        self.assertEqual(tui.objects_state, "failed")
        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertIn("exit code 1", rows[0])
        self.assertIn("no objects", "".join(rows))

    async def test_output_with_no_table_is_a_failure(self):
        tui = await self.open_objects(
            runner_factory=self.objects_runner(lines=["nothing here"])
        )

        self.assertEqual(tui.objects_state, "failed")
        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertIn("No objects table", rows[0])

    async def test_the_filter_narrows_the_list(self):
        tui = await self.open_objects(chunks=["hist"])

        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertEqual(len(rows), 1)
        self.assertIn("AccountHistory", rows[0])

    async def test_down_moves_the_bar_inside_the_page(self):
        tui = await self.open_objects()

        tui._objects_rows(2, 80)  # the pane is two rows tall
        tui._move_object(1)
        rows = tui._objects_rows(2, 80)

        self.assertEqual(tui.objects_index, 1)
        self.assertEqual(tui.objects_top, 0)
        self.assertEqual(selected_row(rows), 1)

    async def test_the_window_scrolls_only_when_the_bar_reaches_the_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(2, 80)
        tui._move_object(1)
        self.assertEqual(tui.objects_top, 0)

        tui._move_object(1)
        rows = tui._objects_rows(2, 80)

        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)
        self.assertEqual(selected_row(rows), 1)

    async def test_home_and_end_take_the_window_to_the_top_and_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(2, 80)
        tui._jump_object(True)
        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)

        tui._jump_object(False)
        self.assertEqual(tui.objects_index, 0)
        self.assertEqual(tui.objects_top, 0)

    async def test_page_down_moves_one_screen(self):
        tui = await self.open_objects()

        tui._objects_rows(2, 80)
        tui._page_object(1)

        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)

    async def test_esc_cancels_and_leaves_the_query_alone(self):
        tui = await self.open_objects(chunks=[ESCAPE])

        self.assertEqual(tui.view, "main")
        self.assertEqual(tui.editor.text, "")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_quitting_stops_the_tool(self):
        settings = self.objects_settings()

        await self.drive(
            [ENTER, F8, CTRL_Q],
            settings=settings,
            runner_factory=self.objects_runner(blocking=True),
        )

        self.assertEqual(self.runners[0].stop_calls, 1)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: ERROR — `AttributeError: 'Tui' object has no attribute 'open_objects'`, or a failure on the hint line.

- [ ] **Step 4: Add the imports, the colours and the state**

In `soqlrunner/tui.py`:

```python
from .objects import Object, parse_objects
```

goes after the `.history` import, and these two change:

```python
from .scriptdef import build_argv, build_objects_argv, build_schema_argv, describe_command
from .settings import ObjectsEntry, SchemaEntry, ScriptEntry, Settings
```

In `STYLE`, after the two field border lines:

```python
        "border.objects": "ansiwhite",
        "border.objects.focus": "ansiwhite bold",
```

In `Tui.__init__`, after the schema state block and before `self.login_filter = TextArea(`:

```python
        # The objects tool and the objects picker. The state is one of idle,
        # loading, ready or failed; a failed request is never cached, so F8
        # tries again.
        self._objects_runner: ScriptRunner | None = None
        self._objects_stop_thread: threading.Thread | None = None
        self._objects_lines: list[str] = []
        self._objects_items: tuple[Object, ...] = ()
        self._objects_by_name: dict[str, Object] = {}
        self._objects_state = "idle"
        self._objects_note = ""
        self._objects_login: str | None = None
        self._objects_cache: dict[str, tuple[Object, ...]] = {}
        self._objects_matches: list[FuzzyMatch] = []
        self._objects_index = 0
        self._objects_top = 0
        self._objects_height = 1
        self._objects_message = ""
```

- [ ] **Step 5: Add the filter line, the box and the view**

In `Tui.__init__`, after `self.fields_filter = TextArea(...)`:

```python
        self.objects_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
```

After `self.fields_filter.buffer.on_text_changed += ...`:

```python
        self.objects_filter.buffer.on_text_changed += self._on_objects_filter_changed
```

After `self.cell_box = BoxedArea(...)`:

```python
        self.objects_box = BoxedArea(
            Window(SlicedLines(self._objects_rows)),
            self._objects_name,
            "objects",
            lambda: self._has_focus(self.objects_filter),
        )
```

After `cell_view = HSplit([...])`:

```python
        objects_view = HSplit(
            [
                self.objects_box,
                self.objects_filter,
                Window(FormattedTextControl(self._objects_status_text), height=1),
                Window(FormattedTextControl(self._objects_hint_text), height=1),
            ]
        )
```

and in `root`, after the cell container:

```python
                ConditionalContainer(
                    objects_view, filter=Condition(lambda: self._view == "objects")
                ),
```

- [ ] **Step 6: Add the properties**

After the `fields_height` property:

```python
    @property
    def objects_state(self) -> str:
        """idle, loading, ready or failed."""
        return self._objects_state

    @property
    def objects_message(self) -> str:
        return self._objects_message

    @property
    def objects_index(self) -> int:
        return self._objects_index

    @property
    def objects_top(self) -> int:
        return self._objects_top

    @property
    def objects_height(self) -> int:
        return self._objects_height

    @property
    def objects_matches(self) -> list[FuzzyMatch]:
        return self._objects_matches
```

- [ ] **Step 7: Draw the picker**

After `_field_row` in `soqlrunner/tui.py`:

```python
    def _objects_name(self) -> str:
        if self._objects_state == "ready":
            return (
                f"Objects - {self._objects_login} "
                f"({len(self._objects_matches)} of {len(self._objects_items)})"
            )
        if self._objects_state == "loading":
            return f"Objects - {self._objects_login} (loading)"
        if self._objects_state == "failed":
            return f"Objects - {self._objects_login} (no list)"
        return "Objects"

    def _objects_status_text(self) -> StyleAndTextTuples:
        parts = []
        if self._objects_state == "ready":
            parts.append(f"{len(self._objects_items)} objects")
        if self._objects_message:
            parts.append(self._objects_message)
        return [("", " " + "   ".join(parts))]

    def _objects_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Enter use table   Esc cancel   Up/Down move   PgUp/PgDn page   "
                "Home/End jump   Ctrl+Q quit",
            )
        ]

    def _objects_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own height is only known here, so it is kept for the keys
        # that move by a page.
        self._objects_height = max(1, height)
        if self._objects_state == "loading":
            return [[("", f"   loading the objects of {self._objects_login} ...")]]
        if self._objects_state == "failed":
            # The reason first, then whatever the tool printed, so a tool that
            # failed can be seen without leaving the view.
            lines = [self._objects_note, *self._objects_lines]
            start = max(0, min(self._objects_top, max(0, len(lines) - height)))
            return [
                [("", _clip("   " + line, max(1, width - 2)))]
                for line in lines[start : start + height]
            ]
        return self._object_rows(height, width)

    def _object_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        matches = self._objects_matches
        if not matches:
            return [[("", "   (no match)")]]
        top = self._objects_top
        name_width = min(max(len(item.api_name) for item in self._objects_items), 40)
        label_width = min(max(len(item.label) for item in self._objects_items), 40)
        rows = []
        for offset, match in enumerate(matches[top : top + height]):
            item = self._objects_by_name[match.text]
            rows.append(
                self._object_row(
                    item,
                    top + offset == self._objects_index,
                    width,
                    name_width,
                    label_width,
                )
            )
        return rows

    def _object_row(
        self,
        item: Object,
        selected: bool,
        width: int,
        name_width: int,
        label_width: int,
    ) -> StyleAndTextTuples:
        row_class = "class:row.selected" if selected else ""
        flags = "  ".join(
            "True" if flag else "False"
            for flag in (
                item.custom,
                item.queryable,
                item.createable,
                item.updateable,
                item.deletable,
            )
        )
        head = " "
        name = f"{item.api_name:<{name_width}}"
        label = f"  {item.label:<{label_width}}"
        rest = f"  {flags}"
        limit = max(1, width - 2)
        full = _clip(head + name + label + rest, limit)
        # The highlight runs the width of the pane, not just the text.
        pad = " " * max(0, limit - len(full)) if selected else ""
        return [
            (row_class, full[: len(head)]),
            (row_class, full[len(head) : len(head) + len(name)]),
            (
                row_class,
                full[len(head) + len(name) : len(head) + len(name) + len(label)],
            ),
            (row_class, full[len(head) + len(name) + len(label) :] + pad),
        ]
```

- [ ] **Step 8: Move the bar**

After `_on_fields_filter_changed`:

```python
    def _on_objects_filter_changed(self, _buffer) -> None:
        self._refresh_objects_matches()
```

After `_jump_field`:

```python
    def _refresh_objects_matches(self) -> None:
        self._objects_matches = fuzzy_filter(
            self.objects_filter.text, [item.api_name for item in self._objects_items]
        )
        self._objects_index = 0
        self._objects_top = 0

    def _reveal_object(self) -> None:
        """Move the window only as far as it takes to show the bar."""
        self._objects_top = _reveal(
            len(self._objects_matches),
            self._objects_index,
            self._objects_top,
            self._objects_height,
        )

    def _move_object(self, step: int) -> None:
        if self._objects_state == "failed":
            self._objects_top = max(0, self._objects_top + step)
            return
        if self._objects_state != "ready":
            return
        count = len(self._objects_matches)
        self._objects_index = min(max(self._objects_index + step, 0), max(count - 1, 0))
        self._reveal_object()

    def _page_object(self, direction: int) -> None:
        if self._objects_state == "failed":
            self._objects_top = max(0, self._objects_top + direction * self._objects_height)
            return
        if self._objects_state != "ready":
            return
        count = len(self._objects_matches)
        index = min(
            max(self._objects_index + direction * self._objects_height, 0),
            max(count - 1, 0),
        )
        moved = index - self._objects_index
        self._objects_index = index
        most = max(count - self._objects_height, 0)
        self._objects_top = min(max(self._objects_top + moved, 0), most)
        self._reveal_object()

    def _jump_object(self, last: bool) -> None:
        if self._objects_state == "failed":
            # The rows clamp the offset to what fits, so a large number is
            # the bottom of the output.
            self._objects_top = 10**6 if last else 0
            return
        if self._objects_state != "ready":
            return
        count = len(self._objects_matches)
        if last:
            self._objects_index = max(count - 1, 0)
            self._objects_top = max(count - self._objects_height, 0)
        else:
            self._objects_index = 0
            self._objects_top = 0
```

- [ ] **Step 9: Open the picker and drain the tool**

After `stop_schema` in `soqlrunner/tui.py`:

```python
    # -- the objects tool and the objects picker ---------------------------

    @staticmethod
    def _objects_problem(entry: ObjectsEntry) -> str | None:
        """A message when the objects tool cannot be run, or None when it can."""
        if not entry.resolved_path.is_file():
            return f"[error] file not found: {entry.resolved_path}"
        if entry.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {entry.resolved_path}"
        return None

    def open_objects(self) -> None:
        """F8: ask the objects tool for the list of objects and open the picker.

        The tool runs in the background and the picker opens at once, so the
        interface stays live while the list is fetched.
        """
        entry = self.settings.objects
        if entry is None:
            self._message = "No objects tool is configured."
            return
        if self._login is None:
            self._message = "Select a login first."
            return
        key = self._login
        running = self._objects_runner is not None and self._objects_runner.is_running
        if running and self._objects_login != key:
            self._message = "An objects request is already running."
            return
        problem = self._objects_problem(entry)
        if problem is not None:
            self._message = problem
            return

        self._objects_login = key
        self._objects_lines = []
        self._objects_note = ""
        self._objects_message = ""
        self._objects_top = 0
        self._objects_index = 0
        self._objects_items = ()
        self._objects_by_name = {}
        self._objects_matches = []
        # Clearing the filter rebuilds the matches from the items above, so it
        # comes after them.
        self.objects_filter.text = ""
        self._message = ""
        self._view = "objects"
        self.app.layout.focus(self.objects_filter)

        cached = self._objects_cache.get(key)
        if cached is not None:
            self._show_objects(cached)
            return
        if running:
            # The same request is still in flight; its drain fills the view in.
            self._objects_state = "loading"
            return

        runner = self._runner_factory()
        try:
            runner.start(
                build_objects_argv(entry, self._login),
                cwd=entry.resolved_path.parent,
            )
        except (OSError, RuntimeError) as exc:
            self._view = "main"
            self.app.layout.focus(self.editor)
            self._message = f"[error] the objects tool could not be started: {exc}"
            return
        self._objects_runner = runner
        self._objects_state = "loading"
        self.app.create_background_task(self._drain_objects())

    async def _drain_objects(self) -> None:
        """Collect the objects tool's output and turn it into objects."""
        runner = self._objects_runner
        key = self._objects_login
        if runner is None or key is None:
            return
        lines: list[str] = []
        while True:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
        result = runner.result
        objects = parse_objects(lines)
        if result is not None and result.exit_code != 0:
            note = f"The objects tool ended with exit code {result.exit_code}."
        elif not objects:
            note = "No objects table was found in the tool output."
        else:
            note = ""
        if not note:
            self._objects_cache[key] = tuple(objects)
        if self._objects_login != key:
            # The picker has moved on to another login, so this result only
            # stays in the cache.
            return
        self._objects_lines = lines
        if note:
            self._objects_state = "failed"
            self._objects_note = note
            self._objects_items = ()
            self._objects_by_name = {}
            self._objects_matches = []
        else:
            self._show_objects(tuple(objects))
        self.app.invalidate()

    def _show_objects(self, objects: tuple[Object, ...]) -> None:
        self._objects_items = tuple(objects)
        self._objects_by_name = {item.api_name: item for item in objects}
        self._objects_state = "ready"
        self._objects_note = ""
        self._objects_index = 0
        self._refresh_objects_matches()

    def _leave_objects(self) -> None:
        # The tool is left to finish, so its result is cached for the next F8.
        self._view = "main"
        self._objects_message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

    def stop_objects(self) -> None:
        """End the objects tool without blocking the interface."""
        runner = self._objects_runner
        if runner is None or not runner.is_running:
            return
        self._objects_stop_thread = threading.Thread(target=runner.stop, daemon=True)
        self._objects_stop_thread.start()
```

- [ ] **Step 10: Stop the tool on the way out and offer the key**

In `quit`:

```python
    def quit(self) -> None:
        """Stop any run, wait for it to end, and leave the application."""
        self.stop_run()
        self.stop_schema()
        self.stop_objects()
        for thread in (
            self._stop_thread,
            self._schema_stop_thread,
            self._objects_stop_thread,
        ):
            if thread is not None:
                thread.join(timeout=STOP_WAIT_SECONDS)
        self._save_widths()
        self.app.exit()
```

In `_hint_text`, the list of hints gains:

```python
            "F7 fields",
            "F8 objects",
```

- [ ] **Step 11: Bind the keys**

In `_build_key_bindings`, after the F7 binding:

```python
        @bindings.add("f8", filter=main)
        def _f8(event):
            self.open_objects()
```

and after the field picker's bindings, before the cell dialog's:

```python
        # The objects picker. The application-level keys win over the filter
        # line's own, so the keys below move the bar instead of being typed.
        objects = Condition(lambda: self._view == "objects")

        @bindings.add("up", filter=objects)
        def _objects_up(event):
            self._move_object(-1)

        @bindings.add("down", filter=objects)
        def _objects_down(event):
            self._move_object(1)

        @bindings.add("home", filter=objects)
        def _objects_home(event):
            self._jump_object(False)

        @bindings.add("end", filter=objects)
        def _objects_end(event):
            self._jump_object(True)

        @bindings.add("pageup", filter=objects)
        def _objects_page_up(event):
            self._page_object(-1)

        @bindings.add("pagedown", filter=objects)
        def _objects_page_down(event):
            self._page_object(1)

        @bindings.add("escape", filter=objects)
        def _objects_cancel(event):
            self._leave_objects()
```

- [ ] **Step 12: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: 20 tests, OK.

- [ ] **Step 13: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK.

- [ ] **Step 14: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: open the list of objects on F8'
```

---

### Task 5: Enter puts the object in the query

**Files:**
- Modify: `soqlrunner/tui.py` — `_choose_object` and its binding
- Test: `tests/test_tui.py` — `ObjectsViewTest`

**Interfaces:**
- Consumes: `set_table(query, name)` from Task 3 and `_objects_matches` from Task 4.
- Produces: `Tui._choose_object() -> None`.

- [ ] **Step 1: Write the failing tests**

Add these to `ObjectsViewTest`, after `test_esc_cancels_and_leaves_the_query_alone`:

```python
    async def test_enter_swaps_the_table_in_the_query(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT Id FROM Contact"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertEqual(tui.view, "main")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(
            tui.editor.buffer.cursor_position, len("SELECT Id FROM Account")
        )

    async def test_enter_adds_a_from_when_the_query_has_none(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT Id"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_enter_fills_an_empty_editor(self):
        tui = await self.open_objects()

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_enter_leaves_a_query_with_no_select_alone(self):
        tui = await self.open_objects()
        tui.editor.text = "FROM Contact"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "FROM Contact")
        self.assertEqual(tui.view, "objects")
        self.assertEqual(
            tui.objects_message, "The query has no SELECT to put a table in."
        )

    async def test_enter_through_the_keyboard_uses_the_row_under_the_bar(self):
        tui = await self.open_objects(chunks=[DOWN, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM AccountHistory")
        self.assertEqual(tui.view, "main")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: FAIL — `AttributeError: 'Tui' object has no attribute '_choose_object'`.

- [ ] **Step 3: Write the method and bind Enter**

In `soqlrunner/tui.py`, after `_jump_object`:

```python
    def _choose_object(self) -> None:
        """Enter: put the object under the bar in the query as its table."""
        if self._objects_state != "ready" or not self._objects_matches:
            return
        name = self._objects_matches[self._objects_index].text
        query = self.editor.text
        if not query.strip():
            # Nothing to put the table into, so a query is started from it.
            query = f"SELECT Id FROM {name}"
            cursor = len(query)
        else:
            result = set_table(query, name)
            if result is None:
                self._objects_message = "The query has no SELECT to put a table in."
                return
            query, cursor = result
        self.editor.text = query
        self.editor.buffer.cursor_position = cursor
        self._leave_objects()
```

and the import becomes:

```python
from .soql import add_fields, field_names, set_table, table_name
```

In `_build_key_bindings`, in the objects block, before the escape binding:

```python
        @bindings.add("enter", filter=objects)
        def _objects_choose(event):
            self._choose_object()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: 25 tests, OK.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: put the chosen object in the query'
```

---

### Task 6: The README

**Files:**
- Modify: `README.md` — the configuration list, the key table in "Using it", and a new section after "The field picker"

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Describe the section**

In `README.md`, in "The configuration file", after the `[schema]` bullets, add:

```markdown
- `[objects]` names the tool that prints the list of objects, for the objects
  picker on F8.
  - `path` is the tool, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` is the selected login.
    The rules are the same as for a script's `params`.
  - `python` is optional and overrides the interpreter.
  - A section with no `path` is a configuration error. Leaving the section out
    is not: F8 then says no objects tool is configured.
```

- [ ] **Step 2: Add the key to the table**

In the key table under "Using it", after the F7 row:

```markdown
| F8 | three boxes | opens the objects picker for the selected login |
```

- [ ] **Step 3: Add the section**

After the "The field picker" section and before "## Your own script", add:

```markdown
## The objects picker

F8 runs the tool named in `[objects]` with the selected login and opens a list
of the objects it prints. The tool runs in the background and the picker opens
at once, showing `loading the objects of ABC-DEV-UAT ...` until the tool ends.
The result is kept for the login, so pressing F8 again opens instantly. A
failed request is not kept, so F8 tries again.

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
| typing in the filter line | narrows the list by fuzzy match on the API name |
| Up / Down | moves the highlight one row; the list scrolls only when the highlight reaches the top or bottom edge |
| Home / End | jumps to the first or last row, and takes the list to the top or the bottom |
| PageUp / PageDown | moves the highlight one screen of rows, up or down |
| Enter | puts the highlighted object in the query as its table |
| Esc | cancels and returns to the editor, leaving the query alone |

Enter replaces the name after `FROM` and leaves the cursor after the new one. A
query with a `SELECT` and no `FROM` gets ` FROM <name>` at its end, and an empty
editor gets `SELECT Id FROM <name>`. A query with no `SELECT` at all, or a
`FROM` that names no table such as a subquery, is left alone and the picker
says `The query has no SELECT to put a table in.`
```

- [ ] **Step 4: Check the file**

Run: `python -c "import pathlib; text = pathlib.Path('README.md').read_text(encoding='utf-8'); assert 'F8' in text and '[objects]' in text; print('README ok')"`

Expected: `README ok`.

- [ ] **Step 5: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the objects picker'
```

---

## Finishing

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, about 600 tests, 8 skips. The suite takes about 150 seconds, so run it in the background and read its output when it ends.

- [ ] **Step 2: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- A query typed as far as `SELECT id, name from` was refused, and the picker said "The query has no SELECT to put a table in." while the SOQL box plainly held a SELECT. `set_table()` treated a FROM with nothing after it as a FROM that names no table, which is only true of a subquery. It now puts the name right after a bare FROM, and `table_problem()` tells the two refusals apart so the note says which one it was.
