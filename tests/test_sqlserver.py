"""Tests for the SQL Server side, run against a connection that records."""

import sys
import unittest
from datetime import datetime
from unittest import mock

from soqlrunner import sqlserver
from soqlrunner.settings import SqlServerEntry
from soqlrunner.sqlserver import SqlServerError


class FakeConnection:
    """Records what would be sent and answers the two catalogue queries."""

    def __init__(self, tables=(), columns=(), error=None, fail_when_fast=False):
        self.tables = list(tables)
        self.columns = list(columns)
        self.error = error
        self.fail_when_fast = fail_when_fast
        self.statements = []
        self.batches = []
        self.fast_flags = []
        self.rollbacks = 0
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
        fast = getattr(self, "fast_executemany", False)
        self.fast_flags.append(fast)
        if self.fail_when_fast and fast:
            raise RuntimeError("this driver cannot bind these rows in bulk")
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
        self.rollbacks += 1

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
            create=True, recreate=False,
        )

        self.assertEqual(sent.rows, 2)
        self.assertEqual(sent.renamed, ())
        self.assertIn(
            "CREATE TABLE [dbo].[Orders] ([Id] nvarchar(50) NULL, [Active] bit NULL)",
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
            create=True, recreate=False,
        )

        self.assertEqual(sent.renamed, (("name", "name_2"),))
        self.assertIn("[Name] nvarchar(50) NULL, [name_2] nvarchar(50) NULL", connection.sql())

    def test_an_existing_table_is_not_created(self):
        connection = FakeConnection(columns=[("id", "nvarchar"), ("active", "bit")])

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=False, recreate=False,
        )

        self.assertNotIn("CREATE TABLE", connection.sql())
        self.assertIn("INSERT INTO [dbo].[Orders] ([id], [active])", connection.sql())
        self.assertEqual(connection.batches, [[["006", True], ["007", False]]])
        self.assertTrue(connection.committed)

    def test_dropping_comes_before_the_create_and_the_insert(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "SFEX_Orders", self.COLUMNS, self.ROWS,
            create=False, recreate=True, prefix="SFEX_",
        )

        statements = connection.sql()
        self.assertLess(statements.index("DROP TABLE"), statements.index("CREATE TABLE"))
        self.assertLess(statements.index("CREATE TABLE"), statements.index("INSERT INTO"))

    def test_a_missing_column_stops_the_send(self):
        connection = FakeConnection(columns=[("Id", "nvarchar")])

        with self.assertRaises(SqlServerError) as caught:
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=False, recreate=False,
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
                create=False, recreate=False,
            )

        self.assertEqual(
            str(caught.exception), "column Active cannot take 'maybe'"
        )
        self.assertTrue(connection.rolled_back)

    def test_a_failing_insert_rolls_everything_back(self):
        connection = FakeConnection(error="the server said no")

        with self.assertRaises(RuntimeError):
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=True, recreate=False,
            )

        self.assertTrue(connection.rolled_back)
        self.assertFalse(connection.committed)

    def test_an_empty_cell_is_sent_as_null(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["Id", "Note"], [["1", ""]],
            create=True, recreate=False,
        )

        self.assertEqual(connection.batches, [[[1, None]]])

    def test_a_new_table_is_created_with_the_prefix(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=True, recreate=False, prefix="SFEX_",
        )

        self.assertEqual(sent.table, "SFEX_Orders")
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())

    def test_a_name_that_already_has_the_prefix_is_left_alone(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "SFEX_Orders", self.COLUMNS, self.ROWS,
            create=True, recreate=False, prefix="SFEX_",
        )

        self.assertEqual(sent.table, "SFEX_Orders")

    def test_a_table_without_the_prefix_cannot_be_dropped(self):
        connection = FakeConnection()

        with self.assertRaises(SqlServerError) as caught:
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=False, recreate=True, prefix="SFEX_",
            )

        self.assertEqual(
            str(caught.exception),
            "only tables starting with SFEX_ can be dropped",
        )
        self.assertNotIn("DROP TABLE", connection.sql())
        self.assertEqual(connection.batches, [])
        self.assertTrue(connection.rolled_back)

    def test_a_table_with_the_prefix_can_be_dropped_and_recreated(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "SFEX_Orders", self.COLUMNS, self.ROWS,
            create=False, recreate=True, prefix="SFEX_",
        )

        self.assertEqual(sent.table, "SFEX_Orders")
        self.assertIn("DROP TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())

    def test_a_recreated_table_is_built_from_the_rows(self):
        connection = FakeConnection(columns=[("Old", "int")])

        sqlserver.send(
            connection, "dbo", "SFEX_Orders", ["Id"], [["006"]],
            create=False, recreate=True, prefix="SFEX_",
        )

        self.assertIn(
            "CREATE TABLE [dbo].[SFEX_Orders] ([Id] nvarchar(50) NULL)",
            connection.sql(),
        )

    def test_no_rows_still_creates_the_table(self):
        connection = FakeConnection()

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, [],
            create=True, recreate=False,
        )

        self.assertEqual(sent.rows, 0)
        self.assertIn("CREATE TABLE", connection.sql())
        self.assertEqual(connection.batches, [])


class FakePyodbc:
    """A stand-in for the pyodbc module that records what it was asked."""

    def __init__(self, drivers):
        self.installed = list(drivers)
        self.calls = []

    def drivers(self):
        return list(self.installed)

    def connect(self, text, timeout=None):
        self.calls.append((text, timeout))
        return "a connection"


class DriverChoiceTest(unittest.TestCase):
    def test_the_newest_installed_driver_is_used(self):
        chosen = sqlserver.choose_driver(
            "ODBC Driver 18 for SQL Server",
            ["ODBC Driver 17 for SQL Server"],
            configured=False,
        )

        self.assertEqual(chosen, "ODBC Driver 17 for SQL Server")

    def test_driver_18_is_preferred_when_both_are_installed(self):
        chosen = sqlserver.choose_driver(
            "ODBC Driver 18 for SQL Server",
            ["ODBC Driver 17 for SQL Server", "ODBC Driver 18 for SQL Server"],
            configured=False,
        )

        self.assertEqual(chosen, "ODBC Driver 18 for SQL Server")

    def test_a_driver_written_in_the_config_is_used_as_it_stands(self):
        chosen = sqlserver.choose_driver(
            "ODBC Driver 13 for SQL Server",
            ["ODBC Driver 17 for SQL Server"],
            configured=True,
        )

        self.assertEqual(chosen, "ODBC Driver 13 for SQL Server")

    def test_drivers_for_other_databases_are_ignored(self):
        chosen = sqlserver.choose_driver(
            "ODBC Driver 18 for SQL Server",
            ["Microsoft Access Driver (*.mdb)", "SQLite3 ODBC Driver"],
            configured=False,
        )

        self.assertEqual(chosen, "ODBC Driver 18 for SQL Server")


class ConnectDriverTest(unittest.TestCase):
    def test_the_connection_asks_for_the_installed_driver(self):
        fake = FakePyodbc(["ODBC Driver 17 for SQL Server"])

        with mock.patch.dict(sys.modules, {"pyodbc": fake}):
            connection = sqlserver.connect(entry(driver_configured=False))

        self.assertEqual(connection, "a connection")
        text, timeout = fake.calls[0]
        self.assertIn("DRIVER={ODBC Driver 17 for SQL Server}", text)
        self.assertEqual(timeout, sqlserver.CONNECT_TIMEOUT)

    def test_a_driver_written_in_the_config_is_not_replaced(self):
        fake = FakePyodbc(["ODBC Driver 17 for SQL Server"])

        with mock.patch.dict(sys.modules, {"pyodbc": fake}):
            sqlserver.connect(
                entry(driver="ODBC Driver 13 for SQL Server", driver_configured=True)
            )

        self.assertIn("DRIVER={ODBC Driver 13 for SQL Server}", fake.calls[0][0])

    def test_a_module_that_cannot_list_drivers_falls_back(self):
        class NoDrivers:
            def drivers(self):
                raise RuntimeError("no driver manager here")

            def connect(self, text, timeout=None):
                return text

        with mock.patch.dict(sys.modules, {"pyodbc": NoDrivers()}):
            text = sqlserver.connect(entry(driver_configured=False))

        self.assertIn("DRIVER={ODBC Driver 18 for SQL Server}", text)


class BulkSendTest(unittest.TestCase):
    COLUMNS = ["Id", "Note"]
    ROWS = [["1", "a"], ["2", "b"]]

    def test_the_rows_are_sent_in_bulk(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=True, recreate=False,
        )

        self.assertEqual(connection.fast_flags, [True])
        self.assertTrue(connection.committed)
        self.assertEqual(connection.rollbacks, 0)

    def test_a_batch_can_be_sent_one_row_at_a_time_on_request(self):
        connection = FakeConnection()

        sqlserver.insert_rows(
            connection, "dbo", "Orders", ["Id"], [[1], [2]], fast=False
        )

        self.assertEqual(connection.fast_flags, [False])

    def test_a_send_that_cannot_go_in_bulk_is_rolled_back_and_sent_again(self):
        connection = FakeConnection(fail_when_fast=True)

        sent = sqlserver.send(
            connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
            create=True, recreate=False,
        )

        self.assertEqual(sent.rows, 2)
        self.assertEqual(connection.fast_flags, [True, False])
        self.assertEqual(connection.rollbacks, 1)
        self.assertTrue(connection.committed)
        self.assertEqual(connection.batches, [[[1, "a"], [2, "b"]]])

    def test_a_send_that_fails_both_ways_rolls_back_and_raises(self):
        connection = FakeConnection(error="the server said no")

        with self.assertRaises(RuntimeError):
            sqlserver.send(
                connection, "dbo", "Orders", self.COLUMNS, self.ROWS,
                create=True, recreate=False,
            )

        self.assertFalse(connection.committed)
        self.assertEqual(connection.rollbacks, 2)


class ProgressTest(unittest.TestCase):
    def test_progress_is_reported_after_every_batch(self):
        connection = FakeConnection()
        seen = []

        with mock.patch.object(sqlserver, "BATCH", 2):
            sqlserver.insert_rows(
                connection, "dbo", "Orders", ["Id"], [[1], [2], [3]],
                progress=lambda done, total: seen.append((done, total)),
            )

        self.assertEqual(seen, [(2, 3), (3, 3)])

    def test_a_send_reports_progress(self):
        connection = FakeConnection()
        seen = []

        sqlserver.send(
            connection, "dbo", "Orders", ["Id"], [["1"], ["2"]],
            create=True, recreate=False,
            progress=lambda done, total: seen.append((done, total)),
        )

        self.assertEqual(seen, [(2, 2)])

    def test_no_rows_reports_nothing(self):
        connection = FakeConnection()
        seen = []

        sqlserver.insert_rows(
            connection, "dbo", "Orders", ["Id"], [],
            progress=lambda done, total: seen.append((done, total)),
        )

        self.assertEqual(seen, [])


class BatchSizeTest(unittest.TestCase):
    def test_the_batch_size_can_be_given(self):
        connection = FakeConnection()
        seen = []

        sqlserver.insert_rows(
            connection, "dbo", "Orders", ["Id"], [[1], [2], [3]],
            batch=2, progress=lambda done, total: seen.append((done, total)),
        )

        self.assertEqual(connection.batches, [[[1], [2]], [[3]]])
        self.assertEqual(seen, [(2, 3), (3, 3)])

    def test_a_send_takes_the_batch_size(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["Id"], [["1"], ["2"], ["3"]],
            create=True, recreate=False, batch=2,
        )

        self.assertEqual(connection.batches, [[[1], [2]], [[3]]])


class TextStepTest(unittest.TestCase):
    def test_a_send_takes_the_step_the_length_is_rounded_up_to(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["Id"], [["006"]],
            create=True, recreate=False, step=10,
        )

        self.assertIn("[Id] nvarchar(10) NULL", connection.sql())


class DateNameSendTest(unittest.TestCase):
    def test_a_date_named_column_is_created_as_a_datetime2(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["Id", "CreatedDate"],
            [["006", "2024-01-31T10:00:00.000+0000"]],
            create=True, recreate=False,
        )

        self.assertIn(
            "CREATE TABLE [dbo].[Orders] "
            "([Id] nvarchar(50) NULL, [CreatedDate] datetime2 NULL)",
            connection.sql(),
        )
        self.assertEqual(
            connection.batches,
            [[["006", datetime(2024, 1, 31, 10, 0, 0)]]],
        )

    def test_a_renamed_column_is_judged_by_the_name_the_query_gave(self):
        connection = FakeConnection()

        sqlserver.send(
            connection, "dbo", "Orders", ["CreatedDate", "createddate"],
            [
                [
                    "2024-01-31T10:00:00.000+0000",
                    "2024-01-31T11:00:00.000+0000",
                ]
            ],
            create=True, recreate=False,
        )

        self.assertIn("[createddate_2] datetime2 NULL", connection.sql())
