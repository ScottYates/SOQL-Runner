# Save to SQL Server Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+S offers S, which sends the rows the pane is showing to a SQL Server named in the config: choose the server, choose or create the table, verify an existing one, choose between inserting as is and truncating first, and create the table with names and types SQL Server accepts.

**Architecture:** `soqlrunner/sqltypes.py` holds the rules that need no database — type inference, value conversion, identifier quoting, name de-duplication. `soqlrunner/sqlserver.py` holds the database side and imports `pyodbc` only inside `connect()`, so the tool runs without it. `soqlrunner/settings.py` reads the `[sqlserver:<name>]` sections. `soqlrunner/outputview.py` gains `export_table()`, which the CSV save uses too. `soqlrunner/tui.py` gains the S key and a new `sql` view whose steps are a small state machine, with the connector injected so the flow is tested without a server.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest, and `pyodbc` as an optional dependency that is never imported at module level.

## Global Constraints

- Files are LF, written with `encoding="utf-8"`; no CR byte may appear in a file.
- `requirements.txt` keeps its single dependency. `pyodbc` is optional and documented in the README; no test may import it.
- Tests live in `tests/` and run with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- Commit as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task, pushed at the end.
- A column's type comes from every value in it, blanks aside. A value with a leading zero (`006`, `007`) makes the column `nvarchar(max)`. `1` and `0` are numbers (`bigint`); `bit` is only for cells that read true or false. One odd value drops the whole column to `nvarchar(max)`. An empty cell is sent as NULL.
- The messages are exactly `no SQL Server is configured`, `pyodbc is not installed`, `not a JSON list of records`, `sent <n> rows to <schema>.<table>` and `<schema>.<table> has no column <names>`.
- The rows sent are the rows the pane is showing: the search, F4 hide and the true/false filters all apply, as they do for the CSV.
- Every table the tool creates is given the configured prefix, `SFEX_` unless `[settings] sql_table_prefix` says otherwise, and only a table that already has it can be truncated. A prefix written with nothing after it turns the rule off.
- The message for a table that cannot be cleared is exactly `only tables starting with <prefix> can be truncated`.

---

### Task 1: the names and the types

**Files:**
- Create: `soqlrunner/sqltypes.py`
- Test: `tests/test_sqltypes.py`

**Interfaces:**
- Consumes: `cell_value` and `TRUE` from `soqlrunner/truefalse.py`.
- Produces: `BIT`, `BIGINT`, `DATE`, `DATETIME2`, `NVARCHAR`, `MAX_NAME`; `column_type(values: Iterable[str]) -> str`; `to_python(value: str, sql_type: str) -> object`; `quote_identifier(name: str) -> str`; `unique_names(names: list[str]) -> tuple[list[str], list[tuple[str, str]]]`; `split_table_name(text: str) -> tuple[str, str]`; `has_prefix(name: str, prefix: str) -> bool`; `prefixed_name(name: str, prefix: str) -> str`. Tasks 3 and 5 use all of these.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_sqltypes.py`:

```python
"""Tests for the names and the types a table sent to SQL Server gets."""

import unittest
from datetime import date, datetime
from decimal import Decimal

from soqlrunner.sqltypes import (
    BIGINT,
    BIT,
    DATE,
    DATETIME2,
    NVARCHAR,
    column_type,
    has_prefix,
    prefixed_name,
    quote_identifier,
    split_table_name,
    to_python,
    unique_names,
)


class ColumnTypeTest(unittest.TestCase):
    def test_true_and_false_make_a_bit(self):
        self.assertEqual(column_type(["true", "False", "TRUE"]), BIT)

    def test_whole_numbers_make_a_bigint(self):
        self.assertEqual(column_type(["1", "0", "42", "-7"]), BIGINT)

    def test_decimals_keep_their_scale(self):
        self.assertEqual(column_type(["1.5", "22.25"]), "decimal(4, 2)")

    def test_a_huge_whole_number_becomes_a_decimal(self):
        self.assertEqual(column_type(["1" * 30]), "decimal(30, 0)")

    def test_a_number_too_long_for_a_decimal_stays_text(self):
        self.assertEqual(column_type(["1" * 40]), NVARCHAR)

    def test_a_leading_zero_keeps_the_column_text(self):
        self.assertEqual(column_type(["006", "007"]), NVARCHAR)
        self.assertEqual(column_type(["1", "007"]), NVARCHAR)
        self.assertEqual(column_type(["007.5"]), NVARCHAR)

    def test_a_plain_zero_and_a_fraction_are_numbers(self):
        self.assertEqual(column_type(["0", "1"]), BIGINT)
        self.assertEqual(column_type(["0.5"]), "decimal(1, 1)")

    def test_a_date_column(self):
        self.assertEqual(column_type(["2024-01-31", "1999-12-01"]), DATE)

    def test_a_date_that_is_not_one_stays_text(self):
        self.assertEqual(column_type(["2024-02-31"]), NVARCHAR)

    def test_a_datetime_without_an_offset(self):
        self.assertEqual(
            column_type(["2024-01-31T10:00:00.000", "2024-01-31 11:30:00"]),
            DATETIME2,
        )

    def test_a_datetime_with_an_offset_stays_text(self):
        self.assertEqual(column_type(["2024-01-31T10:00:00.000+0000"]), NVARCHAR)
        self.assertEqual(column_type(["2024-01-31T10:00:00Z"]), NVARCHAR)

    def test_one_odd_value_makes_the_whole_column_text(self):
        self.assertEqual(column_type(["1", "2", "three"]), NVARCHAR)

    def test_blanks_do_not_count(self):
        self.assertEqual(column_type(["1", "", "2"]), BIGINT)

    def test_a_column_of_blanks_is_text(self):
        self.assertEqual(column_type(["", "  "]), NVARCHAR)

    def test_an_empty_column_is_text(self):
        self.assertEqual(column_type([]), NVARCHAR)


class ToPythonTest(unittest.TestCase):
    def test_an_empty_cell_is_none(self):
        self.assertIsNone(to_python("", NVARCHAR))
        self.assertIsNone(to_python("   ", BIGINT))

    def test_text_is_sent_as_it_stands(self):
        self.assertEqual(to_python("  a b  ", NVARCHAR), "  a b  ")

    def test_true_and_false_become_booleans(self):
        self.assertIs(to_python("true", BIT), True)
        self.assertIs(to_python("False", BIT), False)
        self.assertIs(to_python("1", BIT), True)
        self.assertIs(to_python("0", BIT), False)

    def test_a_bit_column_refuses_anything_else(self):
        with self.assertRaises(ValueError):
            to_python("maybe", BIT)

    def test_numbers_become_numbers(self):
        self.assertEqual(to_python("42", BIGINT), 42)
        self.assertEqual(to_python("1.5", "decimal(2, 1)"), Decimal("1.5"))
        self.assertEqual(to_python("1.5", "float"), 1.5)

    def test_a_date_and_a_datetime(self):
        self.assertEqual(to_python("2024-01-31", DATE), date(2024, 1, 31))
        self.assertEqual(
            to_python("2024-01-31T10:00:00", DATETIME2),
            datetime(2024, 1, 31, 10, 0, 0),
        )

    def test_an_offset_datetime_is_kept_in_utc(self):
        self.assertEqual(
            to_python("2024-01-31T10:00:00+02:00", "datetime2"),
            datetime(2024, 1, 31, 8, 0, 0),
        )


class PrefixTest(unittest.TestCase):
    def test_a_name_without_the_prefix_gets_it(self):
        self.assertEqual(prefixed_name("Orders", "SFEX_"), "SFEX_Orders")

    def test_a_name_that_already_has_it_is_left_alone(self):
        self.assertEqual(prefixed_name("SFEX_Orders", "SFEX_"), "SFEX_Orders")

    def test_the_prefix_is_compared_without_case(self):
        self.assertEqual(prefixed_name("sfex_Orders", "SFEX_"), "sfex_Orders")
        self.assertTrue(has_prefix("sfex_Orders", "SFEX_"))

    def test_a_name_without_it_does_not_have_it(self):
        self.assertFalse(has_prefix("Orders", "SFEX_"))

    def test_an_empty_prefix_turns_the_rule_off(self):
        self.assertEqual(prefixed_name("Orders", ""), "Orders")
        self.assertTrue(has_prefix("Orders", ""))


class NameTest(unittest.TestCase):
    def test_a_name_is_bracketed(self):
        self.assertEqual(quote_identifier("Orders"), "[Orders]")

    def test_a_bracket_in_a_name_is_doubled(self):
        self.assertEqual(quote_identifier("a]b"), "[a]]b]")

    def test_an_empty_name_is_refused(self):
        with self.assertRaises(ValueError):
            quote_identifier("   ")

    def test_a_name_longer_than_128_is_refused(self):
        with self.assertRaises(ValueError):
            quote_identifier("x" * 129)

    def test_names_that_differ_only_in_case_are_told_apart(self):
        names, renamed = unique_names(["Name", "name", "NAME"])

        self.assertEqual(names, ["Name", "name_2", "NAME_3"])
        self.assertEqual(renamed, [("name", "name_2"), ("NAME", "NAME_3")])

    def test_names_that_differ_are_left_alone(self):
        names, renamed = unique_names(["Id", "Name"])

        self.assertEqual(names, ["Id", "Name"])
        self.assertEqual(renamed, [])

    def test_a_bare_name_lands_in_dbo(self):
        self.assertEqual(split_table_name("Orders"), ("dbo", "Orders"))

    def test_a_dotted_name_names_its_schema(self):
        self.assertEqual(split_table_name("sales.Orders"), ("sales", "Orders"))

    def test_an_empty_name_is_refused(self):
        with self.assertRaises(ValueError):
            split_table_name("  ")
        with self.assertRaises(ValueError):
            split_table_name("sales.")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_sqltypes`

Expected: ERROR — `ModuleNotFoundError: No module named 'soqlrunner.sqltypes'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/sqltypes.py`:

```python
"""The rules for sending a table to SQL Server: the names and the types.

Nothing here touches a database, so every rule can be tested without one. A
cell is text, because jsontable turns every value into text with str().
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timezone
from decimal import Decimal

from .truefalse import TRUE, cell_value

# The types a column can be created with.
BIT = "bit"
BIGINT = "bigint"
DATE = "date"
DATETIME2 = "datetime2(7)"
NVARCHAR = "nvarchar(max)"

# The longest an identifier can be.
MAX_NAME = 128

# A whole number with no leading zero: 0, 12, -3, but not 007.
_WHOLE = re.compile(r"^-?(0|[1-9][0-9]*)$")
# A number with a decimal point and no leading zero: 0.5, -12.25, not 007.5.
_FRACTION = re.compile(r"^-?(0|[1-9][0-9]*)\.[0-9]+$")
_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
# An ISO date and time with no offset, and at most six decimal places.
_DATETIME = re.compile(
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?$"
)

_INT64 = 2**63


def _base(sql_type: str) -> str:
    """The type without its size: 'decimal(10, 2)' is 'decimal'."""
    return sql_type.split("(", 1)[0].strip().lower()


def _whole_digits(text: str) -> int:
    """How many digits sit before the decimal point."""
    return len(text.lstrip("-").split(".", 1)[0])


def _scale(text: str) -> int:
    """How many digits sit after the decimal point."""
    return len(text.split(".", 1)[1]) if "." in text else 0


def column_type(values: Iterable[str]) -> str:
    """The type a new column of these cells is created with.

    The first rule that fits every cell that is not empty wins, and a column
    with no cell at all is text. A value with a leading zero is an Id, not a
    number, so it keeps the column text.
    """
    cells = [value.strip() for value in values if value.strip()]
    if not cells:
        return NVARCHAR
    if all(cell_value(cell) is not None for cell in cells):
        return BIT
    if all(_WHOLE.match(cell) for cell in cells):
        if all(abs(int(cell)) < _INT64 for cell in cells):
            return BIGINT
        digits = max(_whole_digits(cell) for cell in cells)
        return f"decimal({digits}, 0)" if digits <= 38 else NVARCHAR
    if all(_WHOLE.match(cell) or _FRACTION.match(cell) for cell in cells):
        digits = max(_whole_digits(cell) for cell in cells)
        scale = max(_scale(cell) for cell in cells)
        if digits + scale <= 38:
            return f"decimal({digits + scale}, {scale})"
        return NVARCHAR
    if all(_DATE.match(cell) for cell in cells):
        try:
            for cell in cells:
                date.fromisoformat(cell)
        except ValueError:
            return NVARCHAR
        return DATE
    if all(_DATETIME.match(cell) for cell in cells):
        try:
            for cell in cells:
                datetime.fromisoformat(cell)
        except ValueError:
            return NVARCHAR
        return DATETIME2
    return NVARCHAR


def to_python(value: str, sql_type: str) -> object:
    """The value as the driver should bind it for a column of this type.

    An empty cell is None, so it is sent as NULL. Text is sent as it stands;
    everything else is converted here, so the driver never has to guess.
    """
    text = value.strip()
    if not text:
        return None
    base = _base(sql_type)
    if base == "bit":
        reading = cell_value(text)
        if reading is not None:
            return reading == TRUE
        if text in ("0", "1"):
            return text == "1"
        raise ValueError(f"{value!r} is not a true or false value")
    if base in ("bigint", "int", "smallint", "tinyint"):
        return int(text)
    if base in ("decimal", "numeric", "money", "smallmoney"):
        return Decimal(text)
    if base in ("float", "real"):
        return float(text)
    if base == "date":
        return date.fromisoformat(text)
    if base in ("datetime", "datetime2", "smalldatetime"):
        moment = datetime.fromisoformat(text)
        if moment.tzinfo is not None:
            # SQL Server's datetime2 holds no offset, so the moment is kept
            # in UTC rather than being dropped.
            moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
        return moment
    return value


def quote_identifier(name: str) -> str:
    """The name in brackets, the way SQL Server wants it.

    A name that is empty, or longer than 128 characters, cannot be used.
    """
    text = name.strip()
    if not text:
        raise ValueError("a name cannot be empty")
    if len(text) > MAX_NAME:
        raise ValueError(f"{text!r} is longer than {MAX_NAME} characters")
    return "[" + text.replace("]", "]]") + "]"


def unique_names(names: list[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Names SQL Server can tell apart, and the ones that had to change.

    SQL Server reads Name and name as one column, so a clash gains _2, _3 and
    so on. The first name keeps its spelling.
    """
    kept: list[str] = []
    renamed: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name in names:
        if name.casefold() not in seen:
            seen.add(name.casefold())
            kept.append(name)
            continue
        number = 2
        while f"{name}_{number}".casefold() in seen:
            number += 1
        fresh = f"{name}_{number}"
        if len(fresh) > MAX_NAME:
            raise ValueError(f"{name!r} cannot be made a name SQL Server accepts")
        seen.add(fresh.casefold())
        kept.append(fresh)
        renamed.append((name, fresh))
    return kept, renamed


def split_table_name(text: str) -> tuple[str, str]:
    """The schema and the table a typed name means.

    'Orders' is dbo.Orders and 'sales.Orders' names its schema.
    """
    name = text.strip()
    if not name:
        raise ValueError("a table name cannot be empty")
    schema, dot, table = name.partition(".")
    if not dot:
        return ("dbo", name)
    if not schema.strip() or not table.strip():
        raise ValueError(f"{text!r} is not a schema and a table")
    return (schema.strip(), table.strip())


def has_prefix(name: str, prefix: str) -> bool:
    """Whether a table name already starts with the prefix, whatever its case.

    An empty prefix turns the rule off, so every name has it.
    """
    if not prefix:
        return True
    return name.casefold().startswith(prefix.casefold())


def prefixed_name(name: str, prefix: str) -> str:
    """The table name with the prefix, added only when it is missing."""
    return name if has_prefix(name, prefix) else prefix + name
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_sqltypes`

Expected: OK, 38 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/sqltypes.py tests/test_sqltypes.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: work out the names and types for SQL Server'
```

---

### Task 2: the servers in the configuration

**Files:**
- Modify: `soqlrunner/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: `SqlServerEntry` (frozen dataclass with `name`, `server`, `database`, `user`, `password`, `driver`, `encrypt`, `trust_server_certificate`), `DEFAULT_SQL_DRIVER`, `DEFAULT_SQL_TABLE_PREFIX`, `Settings.servers: tuple[SqlServerEntry, ...]` and `Settings.sql_table_prefix: str`. Tasks 3 and 5 use them.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_settings.py`:

```python
class SqlServerSettingsTest(SettingsTestCase):
    CONFIG = """\
[sqlserver:Reporting]
server = SQL01\\SQLEXPRESS
database = Reporting
user = scott
password = secret

[sqlserver:Warehouse]
server = SQL02
database = Warehouse
encrypt = no
trust_server_certificate = off
"""

    def test_every_section_becomes_a_server(self):
        config = self.write_config(self.CONFIG)

        result = settings.load_settings(config)

        self.assertEqual([entry.name for entry in result.servers], ["Reporting", "Warehouse"])

    def test_a_full_section_is_read(self):
        config = self.write_config(self.CONFIG)

        entry = settings.load_settings(config).servers[0]

        self.assertEqual(entry.server, "SQL01\\SQLEXPRESS")
        self.assertEqual(entry.database, "Reporting")
        self.assertEqual(entry.user, "scott")
        self.assertEqual(entry.password, "secret")
        self.assertEqual(entry.driver, settings.DEFAULT_SQL_DRIVER)
        self.assertTrue(entry.encrypt)
        self.assertTrue(entry.trust_server_certificate)

    def test_a_section_with_no_user_is_windows_authentication(self):
        config = self.write_config(self.CONFIG)

        entry = settings.load_settings(config).servers[1]

        self.assertIsNone(entry.user)
        self.assertIsNone(entry.password)
        self.assertFalse(entry.encrypt)
        self.assertFalse(entry.trust_server_certificate)

    def test_a_config_with_no_server_section_has_none(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.load_settings(config).servers, ())

    def test_a_section_without_a_server_is_an_error(self):
        config = self.write_config("[sqlserver:Broken]\ndatabase = Reporting\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_section_without_a_database_is_an_error(self):
        config = self.write_config("[sqlserver:Broken]\nserver = SQL01\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_flag_that_is_not_yes_or_no_is_an_error(self):
        config = self.write_config(
            "[sqlserver:Broken]\nserver = SQL01\ndatabase = D\nencrypt = maybe\n"
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_table_prefix_defaults_to_sfex(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "SFEX_")

    def test_the_table_prefix_can_be_set(self):
        config = self.write_config("[settings]\nsql_table_prefix = STG_\n")

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "STG_")

    def test_an_empty_table_prefix_turns_the_rule_off(self):
        config = self.write_config("[settings]\nsql_table_prefix =\n")

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_settings.SqlServerSettingsTest`

Expected: FAIL — `Settings` has no `servers` and there is no `SqlServerEntry`.

- [ ] **Step 3: Read the sections**

In `soqlrunner/settings.py`, add after `DEFAULT_HISTORY_LIMIT = 100`:

```python
DEFAULT_SQL_DRIVER = "ODBC Driver 18 for SQL Server"
DEFAULT_SQL_TABLE_PREFIX = "SFEX_"
```

Add the dataclass after `ObjectsEntry`:

```python
@dataclass(frozen=True)
class SqlServerEntry:
    """One SQL Server the table can be sent to."""

    name: str
    server: str
    database: str
    user: str | None
    password: str | None
    driver: str
    encrypt: bool
    trust_server_certificate: bool
```

Add the field to `Settings`, after `objects: ObjectsEntry | None = None`:

```python
    servers: tuple[SqlServerEntry, ...] = ()
    sql_table_prefix: str = DEFAULT_SQL_TABLE_PREFIX
```

Add the reader after `_read_objects`:

```python
def _read_flag(
    parser: configparser.ConfigParser,
    section: str,
    key: str,
    default: bool,
    config_path: Path,
) -> bool:
    """A yes or no option, or the default when it is left out."""
    raw = (parser.get(section, key, fallback="") or "").strip().lower()
    if not raw:
        return default
    if raw in ("yes", "true", "on", "1"):
        return True
    if raw in ("no", "false", "off", "0"):
        return False
    raise ConfigError(config_path, f"section [{section}] has an unusable {key}: {raw!r}")


def _read_sql_servers(
    parser: configparser.ConfigParser, config_path: Path
) -> tuple[SqlServerEntry, ...]:
    """The SQL Servers, in the order the file lists them.

    A section with no server or no database is a configuration error, so the
    problem shows up at startup rather than when the table is sent.
    """
    servers = []
    for section in parser.sections():
        if not section.startswith("sqlserver:"):
            continue
        name = section.split(":", 1)[1].strip()
        if not name:
            continue
        server = (parser.get(section, "server", fallback="") or "").strip()
        if not server:
            raise ConfigError(config_path, f"section [{section}] has no 'server'")
        database = (parser.get(section, "database", fallback="") or "").strip()
        if not database:
            raise ConfigError(config_path, f"section [{section}] has no 'database'")
        user = (parser.get(section, "user", fallback="") or "").strip() or None
        # A password is taken as it is written, spaces included.
        password = parser.get(section, "password", fallback="") or None
        driver = (parser.get(section, "driver", fallback="") or "").strip()
        servers.append(
            SqlServerEntry(
                name=name,
                server=server,
                database=database,
                user=user,
                password=password,
                driver=driver or DEFAULT_SQL_DRIVER,
                encrypt=_read_flag(parser, section, "encrypt", True, config_path),
                trust_server_certificate=_read_flag(
                    parser, section, "trust_server_certificate", True, config_path
                ),
            )
        )
    return tuple(servers)
```

In `load_settings`, add the field to the `Settings(...)` call, after `objects=_read_objects(parser, config_path),`:

```python
        servers=_read_sql_servers(parser, config_path),
        sql_table_prefix=_read_sql_table_prefix(parser),
```
Add the prefix reader after `_read_sql_servers`:

```python
def _read_sql_table_prefix(parser: configparser.ConfigParser) -> str:
    """The prefix every table the tool creates or clears has to start with.

    A key that is left out means SFEX_; a key written with nothing after it
    turns the rule off.
    """
    if not parser.has_section("settings") or not parser.has_option(
        "settings", "sql_table_prefix"
    ):
        return DEFAULT_SQL_TABLE_PREFIX
    return parser.get("settings", "sql_table_prefix").strip()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_settings`

Expected: OK, the 10 new tests with the ones that were there.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/settings.py tests/test_settings.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: read the SQL Servers from the config'
```

---

### Task 3: the database side

**Files:**
- Create: `soqlrunner/sqlserver.py`
- Test: `tests/test_sqlserver.py`

**Interfaces:**
- Consumes: `sqltypes` (Task 1) and `SqlServerEntry` (Task 2).
- Produces: `SqlServerError`; `Sent` (frozen dataclass with `rows: int` and `renamed: tuple[tuple[str, str], ...]`); `connection_string(entry) -> str`; `connect(entry)`; `list_tables(connection) -> list[tuple[str, str]]`; `table_columns(connection, schema, table) -> list[tuple[str, str]]`; `create_table(connection, schema, table, columns)`; `truncate_table(connection, schema, table)`; `insert_rows(connection, schema, table, columns, rows)`; `send(connection, schema, table, columns, rows, *, create, truncate, prefix="") -> Sent`. Task 5 uses `connect`, `list_tables` and `send`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_sqlserver.py`:

```python
"""Tests for the SQL Server side, run against a connection that records."""

import sys
import unittest
from unittest import mock

from soqlrunner import sqlserver
from soqlrunner.settings import SqlServerEntry
from soqlrunner.sqlserver import SqlServerError


class FakeConnection:
    """Records what would be sent and answers the two catalogue queries."""

    def __init__(self, tables=(), columns=(), error=None):
        self.tables = list(tables)
        self.columns = list(columns)
        self.error = error
        self.statements = []
        self.batches = []
        self.committed = False
        self.rolled_back = False
        self.closed = False
        self._last = ""

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        if self.error is not None:
            raise RuntimeError(self.error)
        self.statements.append((sql, tuple(params)))
        self._last = sql
        return self

    def executemany(self, sql, rows):
        if self.error is not None:
            raise RuntimeError(self.error)
        self.statements.append((sql, ()))
        self.batches.append([list(row) for row in rows])

    def fetchall(self):
        if "INFORMATION_SCHEMA.TABLES" in self._last:
            return list(self.tables)
        return list(self.columns)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True

    def sql(self):
        """Every statement that was run, joined, for a readable assertion."""
        return " | ".join(statement for statement, _params in self.statements)


def entry(**changes):
    values = dict(
        name="Reporting",
        server="SQL01",
        database="Reporting",
        user="scott",
        password="secret",
        driver="ODBC Driver 18 for SQL Server",
        encrypt=True,
        trust_server_certificate=True,
    )
    values.update(changes)
    return SqlServerEntry(**values)


class ConnectionStringTest(unittest.TestCase):
    def test_a_sql_login(self):
        text = sqlserver.connection_string(entry())

        self.assertIn("DRIVER={ODBC Driver 18 for SQL Server}", text)
        self.assertIn("SERVER=SQL01", text)
        self.assertIn("DATABASE=Reporting", text)
        self.assertIn("UID=scott", text)
        self.assertIn("PWD=secret", text)
        self.assertIn("Encrypt=yes", text)
        self.assertIn("TrustServerCertificate=yes", text)

    def test_no_user_means_windows_authentication(self):
        text = sqlserver.connection_string(entry(user=None, password=None))

        self.assertIn("Trusted_Connection=yes", text)
        self.assertNotIn("UID=", text)

    def test_a_value_holding_a_separator_is_braced(self):
        text = sqlserver.connection_string(entry(password="a;b}c"))

        self.assertIn("PWD={a;b}}c}", text)


class ConnectTest(unittest.TestCase):
    def test_without_the_driver_it_says_so(self):
        with mock.patch.dict(sys.modules, {"pyodbc": None}):
            with self.assertRaises(SqlServerError) as caught:
                sqlserver.connect(entry())

        self.assertEqual(str(caught.exception), "pyodbc is not installed")


class CatalogueTest(unittest.TestCase):
    def test_the_tables_are_listed(self):
        connection = FakeConnection(tables=[("dbo", "Orders"), ("sales", "Leads")])

        tables = sqlserver.list_tables(connection)

        self.assertEqual(tables, [("dbo", "Orders"), ("sales", "Leads")])
        self.assertIn("INFORMATION_SCHEMA.TABLES", connection.sql())

    def test_the_columns_are_listed(self):
        connection = FakeConnection(columns=[("Id", "nvarchar"), ("Active", "bit")])

        columns = sqlserver.table_columns(connection, "dbo", "Orders")

        self.assertEqual(columns, [("Id", "nvarchar"), ("Active", "bit")])
        self.assertEqual(connection.statements[0][1], ("dbo", "Orders"))


class SendTest(unittest.TestCase):
    COLUMNS = ["Id", "Active"]
    ROWS = [["006", "true"], ["007", "false"]]

    def test_a_new_table_is_created_and_filled(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=True, truncate=False,
        )

        self.assertEqual(sent.rows, 2)
        self.assertEqual(sent.renamed, ())
        self.assertIn(
            "CREATE TABLE [dbo].[Orders] ([Id] nvarchar(max) NULL, [Active] bit NULL)",
            connection.sql(),
        )
        self.assertIn("INSERT INTO [dbo].[Orders] ([Id], [Active])", connection.sql())
        self.assertEqual(connection.batches, [[["006", True], ["007", False]]])
        self.assertTrue(connection.committed)
        self.assertFalse(connection.rolled_back)

    def test_columns_that_clash_are_renamed(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", ["Name", "name"], [["a", "b"]],
            create=True, truncate=False,
        )

        self.assertEqual(sent.renamed, (("name", "name_2"),))
        self.assertIn("[Name] nvarchar(max) NULL, [name_2] nvarchar(max) NULL", connection.sql())

    def test_an_existing_table_is_not_created(self):
        connection = FakeConnection(columns=[("id", "nvarchar"), ("active", "bit")])

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=False, truncate=False,
        )

        self.assertNotIn("CREATE TABLE", connection.sql())
        self.assertIn("INSERT INTO [dbo].[Orders] ([id], [active])", connection.sql())
        self.assertEqual(connection.batches, [[["006", True], ["007", False]]])
        self.assertTrue(connection.committed)

    def test_truncating_comes_before_the_insert(self):
        connection = FakeConnection(columns=[("Id", "nvarchar"), ("Active", "bit")])

        sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=False, truncate=True,
        )

        statements = connection.sql()
        self.assertLess(statements.index("TRUNCATE TABLE"), statements.index("INSERT INTO"))

    def test_a_missing_column_stops_the_send(self):
        connection = FakeConnection(columns=[("Id", "nvarchar")])

        with self.assertRaises(SqlServerError) as caught:
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=False, truncate=False,
            )

        self.assertEqual(str(caught.exception), "dbo.Orders has no column Active")
        self.assertEqual(connection.batches, [])
        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_a_value_the_column_cannot_take_stops_the_send(self):
        connection = FakeConnection(columns=[("Id", "nvarchar"), ("Active", "bit")])

        with self.assertRaises(SqlServerError) as caught:
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, [["006", "maybe"]],
                create=False, truncate=False,
            )

        self.assertEqual(str(caught.exception), "column Active cannot take 'maybe'")
        self.assertTrue(connection.rolled_back)

    def test_a_failing_insert_rolls_everything_back(self):
        connection = FakeConnection(error="the server said no")

        with self.assertRaises(RuntimeError):
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=True, truncate=False,
            )

        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_an_empty_cell_is_sent_as_null(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["Id", "Note"], [["1", ""]],
            create=True, truncate=False,
        )

        self.assertEqual(connection.batches, [[["1", None]]])

    def test_a_new_table_is_created_with_the_prefix(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=True, truncate=False, prefix="SFEX_",
        )

        self.assertEqual(sent.table, "SFEX_Orders")
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())

    def test_a_name_that_already_has_the_prefix_is_left_alone(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "SFEX_Orders", self.COLUMNS, self.ROWS,
            create=True, truncate=False, prefix="SFEX_",
        )

        self.assertEqual(sent.table, "SFEX_Orders")

    def test_a_table_without_the_prefix_cannot_be_truncated(self):
        connection = FakeConnection(columns=[("Id", "nvarchar"), ("Active", "bit")])

        with self.assertRaises(SqlServerError) as caught:
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=False, truncate=True, prefix="SFEX_",
            )

        self.assertEqual(
            str(caught.exception),
            "only tables starting with SFEX_ can be truncated",
        )
        self.assertEqual(connection.batches, [])
        self.assertTrue(connection.rolled_back)

    def test_a_table_with_the_prefix_can_be_truncated(self):
        connection = FakeConnection(columns=[("Id", "nvarchar"), ("Active", "bit")])

        sqlserver.send(
            connection, "dbo", "SFEX_Orders", self.COLUMNS, self.ROWS,
            create=False, truncate=True, prefix="SFEX_",
        )

        self.assertIn("TRUNCATE TABLE [dbo].[SFEX_Orders]", connection.sql())

    def test_no_rows_still_creates_the_table(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, [],
            create=True, truncate=False,
        )

        self.assertEqual(sent.rows, 0)
        self.assertIn("CREATE TABLE", connection.sql())
        self.assertEqual(connection.batches, [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_sqlserver`

Expected: ERROR — `ModuleNotFoundError: No module named 'soqlrunner.sqlserver'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/sqlserver.py`:

```python
"""Send a table to SQL Server.

The driver is imported only when a connection is opened, so the tool runs
without pyodbc installed and says so when the table is sent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import sqltypes
from .sqltypes import quote_identifier

# How long to wait for the server to answer a connection.
CONNECT_TIMEOUT = 10
# How many rows go in one executemany.
BATCH = 1000


class SqlServerError(Exception):
    """A problem talking to SQL Server, in words the flags line can show."""


@dataclass(frozen=True)
class Sent:
    """What a send did."""

    rows: int
    table: str = ""
    renamed: tuple[tuple[str, str], ...] = field(default=())


def _value(text: str) -> str:
    """A connection-string value, braced when it holds a separator."""
    if any(char in text for char in ";,{}") or text != text.strip():
        return "{" + text.replace("}", "}}") + "}"
    return text


def connection_string(entry: Any) -> str:
    """The ODBC connection string for a configured server."""
    parts = [
        f"DRIVER={{{entry.driver}}}",
        f"SERVER={_value(entry.server)}",
        f"DATABASE={_value(entry.database)}",
        f"Encrypt={'yes' if entry.encrypt else 'no'}",
        f"TrustServerCertificate={'yes' if entry.trust_server_certificate else 'no'}",
    ]
    if entry.user:
        parts.append(f"UID={_value(entry.user)}")
        parts.append(f"PWD={_value(entry.password or '')}")
    else:
        parts.append("Trusted_Connection=yes")
    return ";".join(parts)


def connect(entry: Any) -> Any:
    """Open a connection, or raise SqlServerError saying why not."""
    try:
        import pyodbc
    except ImportError as exc:
        raise SqlServerError("pyodbc is not installed") from exc
    try:
        return pyodbc.connect(connection_string(entry), timeout=CONNECT_TIMEOUT)
    except Exception as exc:
        raise SqlServerError(str(exc) or exc.__class__.__name__) from exc


def list_tables(connection: Any) -> list[tuple[str, str]]:
    """The schema and the name of every base table in the database."""
    cursor = connection.cursor()
    cursor.execute(
        "SELECT TABLE_SCHEMA, TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
        "WHERE TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_SCHEMA, TABLE_NAME"
    )
    return [(row[0], row[1]) for row in cursor.fetchall()]


def table_columns(connection: Any, schema: str, table: str) -> list[tuple[str, str]]:
    """The name and the type of every column of a table, in their order."""
    cursor = connection.cursor()
    cursor.execute(
        "SELECT COLUMN_NAME, DATA_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = ? AND TABLE_NAME = ? ORDER BY ORDINAL_POSITION",
        (schema, table),
    )
    return [(row[0], row[1]) for row in cursor.fetchall()]


def create_table(
    connection: Any, schema: str, table: str, columns: list[tuple[str, str]]
) -> None:
    """Create a table of nullable columns."""
    parts = ", ".join(
        f"{quote_identifier(name)} {sql_type} NULL" for name, sql_type in columns
    )
    cursor = connection.cursor()
    cursor.execute(
        f"CREATE TABLE {quote_identifier(schema)}.{quote_identifier(table)} ({parts})"
    )


def truncate_table(connection: Any, schema: str, table: str) -> None:
    """Delete every row of a table, the fast way."""
    cursor = connection.cursor()
    cursor.execute(
        f"TRUNCATE TABLE {quote_identifier(schema)}.{quote_identifier(table)}"
    )


def insert_rows(
    connection: Any,
    schema: str,
    table: str,
    columns: list[str],
    rows: list[list[Any]],
) -> None:
    """Insert the rows, a batch at a time."""
    if not rows:
        return
    names = ", ".join(quote_identifier(name) for name in columns)
    marks = ", ".join("?" for _ in columns)
    statement = (
        f"INSERT INTO {quote_identifier(schema)}.{quote_identifier(table)} "
        f"({names}) VALUES ({marks})"
    )
    cursor = connection.cursor()
    for start in range(0, len(rows), BATCH):
        cursor.executemany(statement, rows[start : start + BATCH])


def send(
    connection: Any,
    schema: str,
    table: str,
    columns: list[str],
    rows: list[list[str]],
    *,
    create: bool,
    truncate: bool,
    prefix: str = "",
) -> Sent:
    """Create or clear the table as asked, insert every row, commit once.

    Returns what was done. A table the tool creates is given the prefix,
    and a table it clears has to have it already. Any failure rolls the
    whole thing back and is raised, so nothing half-written is left behind.
    """
    renamed: tuple[tuple[str, str], ...] = ()
    try:
        if create:
            table = sqltypes.prefixed_name(table, prefix)
        elif truncate and not sqltypes.has_prefix(table, prefix):
            raise SqlServerError(
                f"only tables starting with {prefix} can be truncated"
            )
        if create:
    try:
        if create:
            names, changed = sqltypes.unique_names(columns)
            renamed = tuple(changed)
            types = [
                sqltypes.column_type(row[index] for row in rows)
                for index in range(len(columns))
            ]
            create_table(connection, schema, table, list(zip(names, types)))
            targets = names
            kinds = types
        else:
            existing = table_columns(connection, schema, table)
            by_fold = {name.casefold(): (name, kind) for name, kind in existing}
            missing = [name for name in columns if name.casefold() not in by_fold]
            if missing:
                raise SqlServerError(
                    f"{schema}.{table} has no column " + ", ".join(missing)
                )
            targets = [by_fold[name.casefold()][0] for name in columns]
            kinds = [by_fold[name.casefold()][1] for name in columns]
        values = []
        for row in rows:
            converted = []
            for index, cell in enumerate(row):
                try:
                    converted.append(sqltypes.to_python(cell, kinds[index]))
                except (ValueError, ArithmeticError) as exc:
                    raise SqlServerError(
                        f"column {targets[index]} cannot take {cell!r}"
                    ) from exc
            values.append(converted)
        if truncate:
            truncate_table(connection, schema, table)
        insert_rows(connection, schema, table, targets, values)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return Sent(rows=len(rows), table=table, renamed=renamed)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_sqlserver`

Expected: OK, 20 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/sqlserver.py tests/test_sqlserver.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: create, clear and fill a table on SQL Server'
```

---
### Task 4: the rows the pane is showing

**Files:**
- Modify: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: nothing from the earlier tasks.
- Produces: `OutputView.export_table() -> tuple[list[str], list[list[str]]] | None`. Task 5 uses it, and `save_table_csv` is rewritten to use it too.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_outputview.py`:

```python
class ExportTableTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "a", "Active": true},',
        ' {"Id": "2", "Name": "b", "Active": false},',
        ' {"Id": "3", "Name": "c", "Active": true}]',
    ]

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_the_columns_and_every_row(self):
        view = self.view()

        columns, rows = view.export_table()

        self.assertEqual(columns, ["Id", "Name", "Active"])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], ["1", "a", "True"])

    def test_a_hiding_search_leaves_only_the_matching_rows(self):
        view = self.view()
        view.apply_search("b")
        view.toggle_hide()

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["2", "b", "False"]])

    def test_a_true_false_filter_leaves_only_the_rows_that_pass(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        _columns, rows = view.export_table()

        self.assertEqual([row[0] for row in rows], ["1", "3"])

    def test_output_that_is_not_a_table_gives_nothing(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        self.assertIsNone(view.export_table())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview.ExportTableTest`

Expected: FAIL — `'OutputView' object has no attribute 'export_table'`.

- [ ] **Step 3: Add the method and use it for the CSV**

In `soqlrunner/outputview.py`, add this method just above `save_table_csv`:

```python
    def export_table(self) -> tuple[list[str], list[list[str]]] | None:
        """The columns and the rows the pane is showing, or None without a table.

        The search, F4 hide and the true/false filters all apply, exactly as
        they do for the CSV.
        """
        data = table_data("\n".join(self.buffer.lines()))
        if data is None:
            return None
        grid = TableGrid(*data)
        grid.set_search(
            self.needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        grid.set_filters(self.filters)
        return grid.columns, grid.csv_rows()
```

Replace the first lines of `save_table_csv`, from its docstring down to the `path = self._new_output_path(folder, ".csv")` line, with:

```python
        """Write the table rows the pane is showing as CSV, and say what happened."""
        data = self.export_table()
        if data is None:
            self.message = "not a JSON list of records"
            return
        columns, rows = data
        path = self._new_output_path(folder, ".csv")
```

and replace the two lines that write the CSV:

```python
            writer.writerow(grid.columns)
            for row in grid.csv_rows():
                writer.writerow(row)
```

with:

```python
            writer.writerow(columns)
            for row in rows:
                writer.writerow(row)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_outputview`

Expected: OK, the 4 new tests with the ones that were there.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: hand out the rows the pane is showing'
```

---

### Task 5: the S key and the SQL Server view

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `sqltypes.split_table_name`, `quote_identifier`, `prefixed_name`, `has_prefix` (Task 1); `SqlServerEntry` and `Settings.sql_table_prefix` (Task 2); `sqlserver.connect`, `list_tables`, `send`, `Sent` (Task 3); `OutputView.export_table` (Task 4).
- Produces: the module constant `NEW_TABLE`, `Tui.open_sql()`, `Tui._sql_state` and the `sql` view. Nothing later uses them.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add to the settings import:

```python
from soqlrunner.settings import ObjectsEntry, SchemaEntry, ScriptEntry, Settings, SqlServerEntry
```

and add the fake connection and the new constants after the existing key constants:

```python
from tests.test_sqlserver import FakeConnection
```

Change `TuiTestCase.drive` in three places. The signature becomes:

```python
    async def drive(
        self,
        chunks,
        settings=None,
        history=None,
        runner_factory=None,
        startup_message="",
        output=None,
        sql_factory=None,
        settle=None,
    ):
```

The `Tui(...)` call gains a line after `output=output if output is not None else DummyOutput(),`:

```python
                sql_factory=sql_factory,
```

And the last `await asyncio.sleep(PAUSE)`, the one after the loop over the chunks, becomes:

```python
                await asyncio.sleep(settle if settle is not None else PAUSE)
```

Append the test class at the end of the file:

```python
class SqlSaveTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "a", "Active": true},'
        ' {"Id": "2", "Name": "b", "Active": false}]'
    )

    def server(self):
        return SqlServerEntry(
            name="Reporting",
            server="SQL01",
            database="Reporting",
            user="scott",
            password="secret",
            driver="ODBC Driver 18 for SQL Server",
            encrypt=True,
            trust_server_certificate=True,
        )

    def settings_with(self, servers=None):
        settings = make_settings(self.tmp)
        if servers is not None:
            settings = replace(settings, servers=tuple(servers))
        return settings

    async def table_tui(self, chunks, connection=None, servers=None):
        settings = self.settings_with(servers)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, CTRL_S, "s", *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            sql_factory=(lambda entry: connection) if connection is not None else None,
            settle=1.0,
        )

    async def test_the_offer_names_the_sql_server_choice(self):
        settings = self.settings_with()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F6, CTRL_S],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertIn("S SQL Server", row_text(tui._output_hint_text()))

    async def test_s_without_a_server_says_so(self):
        tui = await self.table_tui([])

        self.assertEqual(tui.view, "output")
        self.assertIn(
            "no SQL Server is configured", row_text(tui._search_line_text())
        )

    async def test_choosing_a_server_loads_its_tables(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_state, "tables")
        self.assertIn("+ create a new table", tui._sql_items)
        self.assertIn("dbo.Orders", tui._sql_items)

    async def test_a_new_table_is_created_with_the_prefix_and_filled(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER, ENTER, "Orders", ENTER],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui.view, "output")
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())
        self.assertTrue(connection.committed)
        self.assertIn(
            "sent 2 rows to dbo.SFEX_Orders", row_text(tui._search_line_text())
        )

    async def test_a_table_that_exists_is_verified_first(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "n"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "tables")
        self.assertEqual(connection.batches, [])

    async def test_saying_yes_goes_on_to_the_insert_choice(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "mode")

    async def test_insert_as_is_does_not_truncate(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "i"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertNotIn("TRUNCATE", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())

    async def test_truncate_first_clears_the_table(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "t"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertIn("TRUNCATE TABLE [dbo].[SFEX_Orders]", connection.sql())

    async def test_a_table_without_the_prefix_cannot_be_truncated(self):
        connection = FakeConnection(
            tables=[("dbo", "Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "t"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "mode")
        self.assertEqual(
            tui._sql_message, "only tables starting with SFEX_ can be truncated"
        )
        self.assertEqual(connection.batches, [])

    async def test_a_missing_column_stops_the_send(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "i"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "failed")
        self.assertIn("has no column Active", tui._sql_note)
        self.assertEqual(connection.batches, [])

    async def test_a_server_that_cannot_be_reached_says_why(self):
        connection = FakeConnection(error="the server said no")

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_state, "failed")
        self.assertIn("the server said no", tui._sql_note)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.SqlSaveTest`

Expected: FAIL — there is no `open_sql`, no `sql` view and no `S` in the offer.

- [ ] **Step 3: Build the view**

In `soqlrunner/tui.py`, add the imports:

```python
from . import sqlserver
from .sqltypes import has_prefix, prefixed_name, quote_identifier, split_table_name
```

and add `SqlServerEntry` to the `from .settings import ...` line.

Add the constant next to the other module constants:

```python
# The first entry of the table list: it starts a new table instead of
# choosing one that is already there.
NEW_TABLE = "+ create a new table"
```

Add `"match.sql": "ansicyan bold",` to `STYLE`, beside `match.login`.

Add the parameter to `Tui.__init__`, after `output=None,`:

```python
        sql_factory: Callable[[SqlServerEntry], object] | None = None,
```

and the state, after the cell dialog's state:

```python
        # Sending the table to SQL Server. The state is one of idle, server,
        # loading, tables, name, verify, mode, sending or failed.
        self._sql_state = "idle"
        self._sql_factory = (
            sql_factory if sql_factory is not None else sqlserver.connect
        )
        self._sql_entry: SqlServerEntry | None = None
        self._sql_table: tuple[str, str] | None = None
        self._sql_create = False
        self._sql_truncate = False
        self._sql_items: list[str] = []
        self._sql_by_text: dict[str, tuple] = {}
        self._sql_matches: list[FuzzyMatch] = []
        self._sql_index = 0
        self._sql_top = 0
        self._sql_height = 1
        self._sql_note = ""
        self._sql_message = ""
```

Add the two text areas beside the other filters:

```python
        self.sql_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
        self.sql_name = TextArea(
            multiline=False, prompt=[("class:label", " table ")]
        )
```

and the handler beside the other `on_text_changed` lines:

```python
        self.sql_filter.buffer.on_text_changed += self._on_sql_filter_changed
```

Add the box beside the other boxes:

```python
        self.sql_box = BoxedArea(
            Window(SlicedLines(self._sql_rows)),
            self._sql_title,
            "sql",
            lambda: self._has_focus(self.sql_filter) or self._has_focus(self.sql_name),
        )
```

Add the view beside the other views:

```python
        sql_view = HSplit(
            [
                self.sql_box,
                self.sql_filter,
                ConditionalContainer(
                    self.sql_name, filter=Condition(lambda: self._sql_state == "name")
                ),
                Window(FormattedTextControl(self._sql_status_text), height=1),
                Window(FormattedTextControl(self._sql_hint_text), height=1),
            ]
        )
```

and its `ConditionalContainer` to `root`, beside the others:

```python
                ConditionalContainer(
                    sql_view, filter=Condition(lambda: self._view == "sql")
                ),
```

Add this section before `def _build_key_bindings(self) -> KeyBindings:`:

```python
    # -- sending the table to SQL Server ----------------------------------

    @staticmethod
    def _sql_server_text(entry: SqlServerEntry) -> str:
        return f"{entry.name}   {entry.server} / {entry.database}"

    def open_sql(self) -> None:
        """S in the save offer: choose a server and send the table to it."""
        servers = list(self.settings.servers)
        if not servers:
            self._output_view.message = "no SQL Server is configured"
            return
        self._sql_items = [self._sql_server_text(entry) for entry in servers]
        self._sql_by_text = {
            self._sql_server_text(entry): ("server", entry, None) for entry in servers
        }
        self._sql_entry = None
        self._sql_table = None
        self._sql_note = ""
        self._sql_message = ""
        self._sql_state = "server"
        self.sql_filter.text = ""
        self._refresh_sql_matches()
        self._view = "sql"
        self.app.layout.focus(self.sql_filter)

    def _refresh_sql_matches(self) -> None:
        self._sql_matches = fuzzy_filter(self.sql_filter.text, self._sql_items)
        self._sql_index = 0
        self._sql_top = 0

    def _on_sql_filter_changed(self, _buffer) -> None:
        self._refresh_sql_matches()

    def _move_sql(self, step: int) -> None:
        count = len(self._sql_matches)
        self._sql_index = min(max(self._sql_index + step, 0), max(count - 1, 0))
        self._sql_top = _reveal(
            count, self._sql_index, self._sql_top, self._sql_height
        )

    def _page_sql(self, direction: int) -> None:
        self._move_sql(direction * self._sql_height)

    def _sql_choose(self) -> None:
        """Enter on a row of the server list or of the table list."""
        if not self._sql_matches:
            return
        choice = self._sql_by_text.get(self._sql_matches[self._sql_index].text)
        if choice is None:
            return
        kind, first, second = choice
        if kind == "server":
            self._sql_entry = first
            self._sql_start_tables()
            return
        if kind == "new":
            self._sql_create = True
            self._sql_state = "name"
            self._sql_message = ""
            self.sql_name.text = ""
            self.app.layout.focus(self.sql_name)
            return
        self._sql_table = (first, second)
        self._sql_create = False
        self._sql_state = "verify"
        self._sql_message = ""
        self.app.layout.focus(self.sql_filter)

    def _sql_start_tables(self) -> None:
        self._sql_state = "loading"
        self._sql_note = ""
        self._sql_message = ""
        self._sql_items = []
        self._sql_by_text = {}
        self._refresh_sql_matches()
        self.app.create_background_task(self._drain_sql_tables())

    def _sql_list_tables(self, entry: SqlServerEntry) -> list[tuple[str, str]]:
        connection = self._sql_factory(entry)
        try:
            return sqlserver.list_tables(connection)
        finally:
            connection.close()

    async def _drain_sql_tables(self) -> None:
        entry = self._sql_entry
        if entry is None:
            return
        try:
            tables = await asyncio.to_thread(self._sql_list_tables, entry)
        except Exception as exc:
            self._sql_state = "failed"
            self._sql_note = str(exc) or exc.__class__.__name__
            self.app.invalidate()
            return
        if self._sql_entry is not entry:
            return
        self._sql_items = [NEW_TABLE]
        self._sql_by_text = {NEW_TABLE: ("new", None, None)}
        for schema, table in tables:
            text = f"{schema}.{table}"
            self._sql_items.append(text)
            self._sql_by_text[text] = ("table", schema, table)
        self._sql_state = "tables"
        self.sql_filter.text = ""
        self._refresh_sql_matches()
        self.app.invalidate()

    def _sql_name_entered(self) -> None:
        """Enter on the name of a new table."""
        try:
            schema, name = split_table_name(self.sql_name.text)
            quote_identifier(schema)
            quote_identifier(name)
        except ValueError as exc:
            self._sql_message = str(exc)
            return
        table = prefixed_name(name, self.settings.sql_table_prefix)
        self._sql_message = ""
        self.app.layout.focus(self.sql_filter)
        # A name that is already in the database is treated like a table
        # picked from the list, so it is verified and never created over.
        wanted = f"{schema}.{table}".casefold()
        for item in self._sql_items:
            if item.casefold() == wanted:
                schema, _, table = item.partition(".")
                self._sql_table = (schema, table)
                self._sql_create = False
                self._sql_state = "verify"
                return
        self._sql_table = (schema, table)
        self._sql_create = True
        self._sql_start_send(truncate=False)

    def _sql_verify(self, yes: bool) -> None:
        """Y or N on the prompt that names a table that already exists."""
        if not yes:
            self._sql_state = "tables"
            self.sql_filter.text = ""
            self._refresh_sql_matches()
            return
        self._sql_state = "mode"
        self._sql_message = ""

    def _sql_choose_truncate(self) -> None:
        """T on the insert choice; only a table with the prefix may be cleared."""
        table = self._sql_table
        prefix = self.settings.sql_table_prefix
        if table is not None and not has_prefix(table[1], prefix):
            self._sql_message = f"only tables starting with {prefix} can be truncated"
            return
        self._sql_start_send(truncate=True)

    def _sql_start_send(self, truncate: bool) -> None:
        self._sql_truncate = truncate
        self._sql_state = "sending"
        self._sql_message = ""
        self.app.create_background_task(self._drain_sql_send())

    def _sql_send(self, entry, schema, table, columns, rows) -> sqlserver.Sent:
        connection = self._sql_factory(entry)
        try:
            return sqlserver.send(
                connection,
                schema,
                table,
                columns,
                rows,
                create=self._sql_create,
                truncate=self._sql_truncate,
                prefix=self.settings.sql_table_prefix,
            )
        finally:
            connection.close()

    async def _drain_sql_send(self) -> None:
        entry = self._sql_entry
        table = self._sql_table
        if entry is None or table is None:
            return
        data = self._output_view.export_table()
        if data is None:
            self._sql_state = "failed"
            self._sql_note = "not a JSON list of records"
            self.app.invalidate()
            return
        columns, rows = data
        try:
            sent = await asyncio.to_thread(
                self._sql_send, entry, table[0], table[1], columns, rows
            )
        except Exception as exc:
            self._sql_state = "failed"
            self._sql_note = str(exc) or exc.__class__.__name__
            self.app.invalidate()
            return
        note = f"sent {sent.rows} rows to {table[0]}.{sent.table}"
        if sent.renamed:
            renamed = ", ".join(f"{old} is {new}" for old, new in sent.renamed)
            note += f" ({renamed})"
        self._output_view.message = note
        self._leave_sql()
        self.app.invalidate()

    def _leave_sql(self) -> None:
        self._view = "output"
        self._sql_state = "idle"
        self._sql_message = ""
        self.app.layout.focus(self.search_field)

    def _sql_title(self) -> str:
        entry = self._sql_entry
        if entry is None:
            return "SQL Server"
        if self._sql_state == "loading":
            return f"SQL Server - {entry.name} (loading)"
        if self._sql_state == "tables":
            return (
                f"SQL Server - {entry.name} "
                f"({len(self._sql_matches)} of {len(self._sql_items)})"
            )
        return f"SQL Server - {entry.name}"

    def _sql_prompt_lines(self) -> list[str]:
        entry = self._sql_entry
        database = entry.database if entry is not None else ""
        table = self._sql_table
        prefix = self.settings.sql_table_prefix
        if self._sql_state == "loading":
            return [f"loading the tables of {database} ..."]
        if self._sql_state == "failed":
            return [self._sql_note or "the server could not be reached"]
        if self._sql_state == "name":
            lines = [f"Name the new table in {database}.", ""]
            if prefix:
                lines.append(f"It is created as {prefix}<name>.")
            lines.append("Type a name, or schema.name, then press Enter.")
            lines.append("Esc cancels.")
            return lines
        if self._sql_state == "verify" and table is not None:
            return [
                f"{table[0]}.{table[1]} already exists in {database}.",
                "",
                "Y use it   N choose another   Esc cancel",
            ]
        if self._sql_state == "mode" and table is not None:
            lines = ["How should the rows go in?", ""]
            if has_prefix(table[1], prefix):
                lines.append("I insert as is   T truncate first   Esc cancel")
            else:
                lines.append("I insert as is   Esc cancel")
                lines.append(f"only tables starting with {prefix} can be truncated")
            return lines
        if self._sql_state == "sending" and table is not None:
            return [f"sending the rows to {table[0]}.{table[1]} ..."]
        return []

    def _sql_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._sql_height = max(1, height)
        if self._sql_state in ("server", "tables"):
            return self._match_rows(
                self._sql_matches,
                self._sql_index,
                self._sql_top,
                height,
                width,
                "sql",
            )
        return [
            [("", _clip("   " + line, max(1, width - 2)))]
            for line in self._sql_prompt_lines()[:height]
        ]

    def _sql_status_text(self) -> StyleAndTextTuples:
        return [("", " " + self._sql_message)]

    def _sql_hint_text(self) -> StyleAndTextTuples:
        if self._sql_state in ("server", "tables"):
            return [
                (
                    "class:hint",
                    " Enter choose   Esc cancel   Arrows move   "
                    "PgUp/PgDn page   Ctrl+Q quit",
                )
            ]
        if self._sql_state == "name":
            return [("class:hint", " Enter create and send   Esc cancel")]
        if self._sql_state == "verify":
            return [("class:hint", " Y use it   N choose another   Esc cancel")]
        if self._sql_state == "mode":
            return [
                ("class:hint", " I insert as is   T truncate first   Esc cancel")
            ]
        return [("class:hint", " Esc cancel   Ctrl+Q quit")]
```

Add the keys to `_build_key_bindings`, after the cell dialog's bindings and before the save offer:

```python
        # Sending the table to SQL Server. The prompts take a single key and
        # every other key is swallowed, so it cannot reach the filter line.
        sql = Condition(lambda: self._view == "sql")
        sql_list = Condition(
            lambda: self._view == "sql" and self._sql_state in ("server", "tables")
        )
        sql_naming = Condition(
            lambda: self._view == "sql" and self._sql_state == "name"
        )
        sql_verify = Condition(
            lambda: self._view == "sql" and self._sql_state == "verify"
        )
        sql_mode = Condition(
            lambda: self._view == "sql" and self._sql_state == "mode"
        )

        @bindings.add("up", filter=sql_list)
        def _sql_up(event):
            self._move_sql(-1)

        @bindings.add("down", filter=sql_list)
        def _sql_down(event):
            self._move_sql(1)

        @bindings.add("pageup", filter=sql_list)
        def _sql_page_up(event):
            self._page_sql(-1)

        @bindings.add("pagedown", filter=sql_list)
        def _sql_page_down(event):
            self._page_sql(1)

        @bindings.add("enter", filter=sql_list)
        def _sql_enter(event):
            self._sql_choose()

        @bindings.add("enter", filter=sql_naming)
        def _sql_name_enter(event):
            self._sql_name_entered()

        @bindings.add("<any>", filter=sql_verify | sql_mode)
        def _sql_ignore(event):
            pass

        @bindings.add("y", filter=sql_verify)
        @bindings.add("Y", filter=sql_verify)
        def _sql_yes(event):
            self._sql_verify(True)

        @bindings.add("n", filter=sql_verify)
        @bindings.add("N", filter=sql_verify)
        def _sql_no(event):
            self._sql_verify(False)

        @bindings.add("i", filter=sql_mode)
        @bindings.add("I", filter=sql_mode)
        def _sql_insert(event):
            self._sql_start_send(truncate=False)

        @bindings.add("t", filter=sql_mode)
        @bindings.add("T", filter=sql_mode)
        def _sql_truncate(event):
            self._sql_choose_truncate()

        @bindings.add("escape", filter=sql)
        def _sql_cancel(event):
            self._leave_sql()
```

Add the S choice to the save offer, above the cancel binding:

```python
        @bindings.add("s", filter=output & offering)
        @bindings.add("S", filter=output & offering)
        def _save_sql(event):
            self._save_offer = False
            self.open_sql()
```

and change the offer's hint line in `_output_hint_text` to:

```python
                    " Save: R raw output (.txt)   T table (.csv)   "
                    "S SQL Server   Esc cancel",
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.SqlSaveTest`

Expected: OK, 11 tests. If a test is flaky because a key arrives before the table list has loaded, send the keys as separate chunks and raise `settle`; the load runs in a worker thread and finishes in well under a tenth of a second against the fake connection.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. It takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: send the table to SQL Server from the save offer'
```

---

### Task 6: the README, the example config and the whole suite

**Files:**
- Modify: `README.md`
- Modify: `config/soql-runner-example.ini`

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Change the Ctrl+S row of the output view's key table**

In `README.md`, replace:

```markdown
| Ctrl+S | offers to save: R the raw output as .txt, T the table as .csv, Esc cancels |
```

with:

```markdown
| Ctrl+S | offers to save: R the raw output as .txt, T the table as .csv, S the table to SQL Server, Esc cancels |
```

- [ ] **Step 2: Add the section that describes the SQL Server save**

After the paragraph that ends `Any key other than R or T closes the offer.` add:

```markdown
## Sending the table to SQL Server

Ctrl+S then S sends the rows the pane is showing to a SQL Server named in the
config. The tool asks which server, then lists the tables of that database
with a filter and `+ create a new table` at the top. A table that already
exists is named in a prompt to verify it, and then the choice is between
inserting as is and truncating first. A new table is created with nullable
columns whose types are worked out from the data: `bit` for true and false,
`bigint` for whole numbers, `decimal` for decimals, `date` and `datetime2` for
ISO dates and times, and `nvarchar(max)` for anything else. A value with a
leading zero keeps its column as text, so an Id is never turned into a number,
and one odd value makes the whole column text rather than failing the insert.
An empty cell is sent as NULL, and a column the data holds that the chosen
table does not have stops the send and is named.

Every table the tool creates starts with a prefix, `SFEX_` unless
`sql_table_prefix` in `[settings]` says otherwise, and only a table that
already has the prefix can be truncated. A prefix written with nothing after
it turns the rule off.

```ini
[settings]
sql_table_prefix = SFEX_

[sqlserver:Reporting]
server   = SQL01\SQLEXPRESS
database = Reporting
user     = scott
password = secret
```

One `[sqlserver:<name>]` section per server; the name is what the picker
shows. `server` and `database` are required. Leave `user` and `password` out to
connect with Windows authentication. `driver`, `encrypt` and
`trust_server_certificate` are optional and default to
`ODBC Driver 18 for SQL Server`, `yes` and `yes`. The password is stored in
plain text, so keep the file out of shared repositories.

The tool needs `pyodbc` and the Microsoft ODBC driver for SQL Server, neither
of which is in `requirements.txt`: `pip install pyodbc`. Without it the tool
runs as usual and says `pyodbc is not installed` when S is pressed.
```

- [ ] **Step 3: Add the example to the sample config**

Append to `config/soql-runner-example.ini`:

```ini

; [sqlserver:<name>] names a SQL Server the table can be sent to with
; Ctrl+S then S. server and database are required; leave user and password
; out to connect with Windows authentication. Every table the tool creates
; starts with sql_table_prefix, and only a table that already has it can be
; truncated.

; [settings]
; sql_table_prefix = SFEX_

; [sqlserver:Reporting]
; server   = SQL01\SQLEXPRESS
; database = Reporting
; user     = scott
; password = secret
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips. The suite takes about four minutes, so run it in the background and read its output when it ends.

- [ ] **Step 5: Check the line endings and commit**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" README.md config/soql-runner-example.ini soqlrunner/sqltypes.py soqlrunner/sqlserver.py soqlrunner/settings.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_sqltypes.py tests/test_sqlserver.py tests/test_settings.py tests/test_outputview.py tests/test_tui.py`

Expected: `CR byte in: []`.

```bash
git add README.md config/soql-runner-example.ini
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe sending the table to SQL Server'
```

- [ ] **Step 6: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0 0`, which means nothing is left unpushed.
