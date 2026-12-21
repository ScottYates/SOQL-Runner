"""Send a table to SQL Server.

The driver is imported only when a connection is opened, so the tool runs
without pyodbc installed and says so when the table is sent.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import sqltypes
from .sqltypes import quote_identifier

# The Microsoft ODBC drivers for SQL Server, which are named by version.
_DRIVER_NAME = re.compile(r"ODBC Driver (\d+) for SQL Server", re.IGNORECASE)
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


def choose_driver(name: str, installed: list[str], *, configured: bool) -> str:
    """The driver to ask the ODBC Driver Manager for.

    A driver written in the config is used as it stands. Otherwise the newest
    Microsoft ODBC driver for SQL Server that is installed is used, so a
    machine with only Driver 17 works without a `driver` key; when the Driver
    Manager reports none, the name given is kept and it answers in its own
    words.
    """
    if configured:
        return name
    best: tuple[int, str] | None = None
    for candidate in installed:
        match = _DRIVER_NAME.fullmatch(candidate.strip())
        if match is None:
            continue
        version = int(match.group(1))
        if best is None or version > best[0]:
            best = (version, candidate)
    return best[1] if best else name


def _installed_drivers(pyodbc: Any) -> list[str]:
    """The drivers the Driver Manager knows, or none when it cannot say."""
    try:
        return [str(name) for name in pyodbc.drivers()]
    except Exception:
        return []


def connection_string(entry: Any, driver: str | None = None) -> str:
    """The ODBC connection string for a configured server."""
    parts = [
        f"DRIVER={{{driver or entry.driver}}}",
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
    driver = choose_driver(
        entry.driver,
        _installed_drivers(pyodbc),
        configured=getattr(entry, "driver_configured", False),
    )
    try:
        return pyodbc.connect(connection_string(entry, driver), timeout=CONNECT_TIMEOUT)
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


def drop_table(connection: Any, schema: str, table: str) -> None:
    """Remove a table and everything in it."""
    cursor = connection.cursor()
    cursor.execute(
        f"DROP TABLE {quote_identifier(schema)}.{quote_identifier(table)}"
    )


def insert_rows(
    connection: Any,
    schema: str,
    table: str,
    columns: list[str],
    rows: list[list[Any]],
    *,
    fast: bool = True,
    progress: Callable[[int, int], None] | None = None,
    batch: int | None = None,
) -> None:
    """Insert the rows, a batch at a time.

    Bulk mode packs a whole batch into one round trip instead of one per row,
    which is what makes a large send quick. A cursor that cannot be told to
    use it is left alone.

    Progress is told how many rows have gone in and how many there are, once
    a batch has been sent, so a long send can say where it has got to.
    """
    if not rows:
        return
    names = ", ".join(quote_identifier(name) for name in columns)
    marks = ", ".join("?" for _ in columns)
    statement = (
        f"INSERT INTO {quote_identifier(schema)}.{quote_identifier(table)} "
        f"({names}) VALUES ({marks})"
    )
    cursor = connection.cursor()
    try:
        cursor.fast_executemany = fast
    except AttributeError:
        pass
    size = BATCH if batch is None else batch
    total = len(rows)
    for start in range(0, total, size):
        cursor.executemany(statement, rows[start : start + size])
        if progress is not None:
            progress(min(start + size, total), total)


def _write(
    connection: Any,
    schema: str,
    table: str,
    targets: list[str],
    kinds: list[str],
    values: list[list[Any]],
    *,
    build: bool,
    drop: bool,
    fast: bool,
    progress: Callable[[int, int], None] | None = None,
    batch: int | None = None,
) -> None:
    """Drop or create the table as asked, fill it and commit, as one piece."""
    if drop:
        drop_table(connection, schema, table)
    if build:
        create_table(connection, schema, table, list(zip(targets, kinds)))
    insert_rows(
        connection, schema, table, targets, values,
        fast=fast, progress=progress, batch=batch,
    )
    connection.commit()


def send(
    connection: Any,
    schema: str,
    table: str,
    columns: list[str],
    rows: list[list[str]],
    *,
    create: bool,
    recreate: bool,
    prefix: str = "",
    progress: Callable[[int, int], None] | None = None,
    batch: int | None = None,
    step: int | None = None,
) -> Sent:
    """Create, replace or fill the table as asked, insert every row, commit once.

    Returns what was done. A table the tool creates is given the prefix, and
    a table it drops to make again has to have it already. Any failure rolls
    the whole thing back and is raised, so nothing half-written is left
    behind: a recreate that fails leaves the old table as it was.

    The rows go in bulk. Bulk mode binds every value exactly, so a column or
    a type the driver cannot take that way fails; nothing was committed, so
    the whole write is rolled back and done again one row at a time, which
    lets the server convert the values as it always did.
    """
    renamed: tuple[tuple[str, str], ...] = ()
    try:
        if recreate and not sqltypes.has_prefix(table, prefix):
            raise SqlServerError(
                f"only tables starting with {prefix} can be dropped"
            )
        # A table made again is built from the rows, as a new one is.
        build = create or recreate
        if build:
            table = sqltypes.prefixed_name(table, prefix)
            names, changed = sqltypes.unique_names(columns)
            renamed = tuple(changed)
            step = sqltypes.TEXT_STEP if step is None else step
            kinds = [
                sqltypes.column_type(
                    (row[index] for row in rows), step, name=columns[index]
                )
                for index in range(len(columns))
            ]
            targets = names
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
        try:
            _write(
                connection, schema, table, targets, kinds, values,
                build=build, drop=recreate, fast=True, progress=progress, batch=batch,
            )
        except Exception:
            connection.rollback()
            _write(
                connection, schema, table, targets, kinds, values,
                build=build, drop=recreate, fast=False, progress=progress, batch=batch,
            )
    except Exception:
        connection.rollback()
        raise
    return Sent(rows=len(rows), table=table, renamed=renamed)
