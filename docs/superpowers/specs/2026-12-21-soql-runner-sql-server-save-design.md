# SOQL Runner save to SQL Server — design

**Goal:** Ctrl+S offers a third choice, S, that sends the rows the pane is showing to a SQL Server database named in the config: pick the server, pick or create the table, confirm when it already exists, choose between inserting as is and truncating first, and let the tool create the table with names and types SQL Server accepts.

## The configuration

```ini
[sqlserver:Reporting]
server   = SQL01\SQLEXPRESS
database = Reporting
user     = scott
password = secret
; driver = ODBC Driver 18 for SQL Server
; encrypt = yes
; trust_server_certificate = yes
```

One section per server, named `[sqlserver:<name>]`; the name is what the picker shows and the sections keep the order the file lists them in. `server` and `database` are required, and a section missing either is a configuration error at startup, the way a script section with no `path` is. `user` and `password` are optional: a section with no `user` connects with Windows authentication. `driver`, `encrypt` and `trust_server_certificate` are optional and default to `ODBC Driver 18 for SQL Server`, `yes` and `yes`.

The password is stored in plain text, which is what was asked for; the file should be kept out of shared repositories.

## The offer and the flow

Ctrl+S shows the same offer with a third choice: `R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel`. Pressing S with no `[sqlserver:*]` section in the config puts `no SQL Server is configured` on the flags line and opens nothing.

A new full-screen view then walks through the steps, and Esc backs out of any of them:

1. **Which server.** A filterable list of the configured names, each shown with its server and database. Enter picks it.
2. **Which table.** The tool asks the database for its tables and shows a filterable list of `schema.table`, with `+ create a new table` as the first entry. The query runs in the background, the way the F7 and F8 tools do, so the screen keeps drawing; a failure shows the driver's message and Esc leaves.
3. **A new table.** A one-line prompt asks for the name. `Orders` lands in the default schema, and `dbo.Orders` names the schema as well.
4. **A table that exists.** A verify prompt names the table and the database — `dbo.Orders already exists in Reporting. Use it?   Y yes   N no`. No goes back to the list.
5. **How to insert.** `I insert as is   T truncate first   Esc cancel`.
6. **Send.** One transaction: create the table when it is new, truncate when that was chosen, insert every row, commit. The flags line then reads `sent 1,204 rows to dbo.Orders`, or the driver's message after a rollback.

## The rows that are sent

The rows the pane is showing, exactly as the CSV writes them: the search, F4 hide and the true/false filters all apply. A table with no rows still creates the table and sends nothing.

## Names that SQL Server accepts

- Every identifier is quoted in brackets with a `]` doubled. An empty name, or one longer than 128 characters, is refused with a message.
- SQL Server treats `Name` and `name` as the same column, so two data columns that differ only in case would make `CREATE TABLE` fail. The first keeps its name and the others gain `_2`, `_3` and so on; the flags line says which were renamed.
- Columns are created nullable, with no key and no identity.

## Types that SQL Server accepts

The type of a column is worked out from every value in it, blanks aside, and the first rule that fits all of them wins:

| Values | Type |
| --- | --- |
| every non-empty cell reads true or false, in any case | `bit` |
| every non-empty cell is a whole number with no leading zero, and all of them fit in a 64-bit integer | `bigint` |
| every non-empty cell is a number with no leading zero, at least one has a decimal point, and the digits fit in 38 | `decimal(p, s)` |
| every non-empty cell is a whole number with no leading zero that does not fit in a 64-bit integer, and the digits fit in 38 | `decimal(p, 0)` |
| every non-empty cell is `YYYY-MM-DD` and is a real date | `date` |
| every non-empty cell is an ISO date and time with no timezone offset | `datetime2(7)` |
| anything else | `nvarchar(max)` |

Three rules keep the insert from failing:

- **A leading zero makes the column text.** `006` and `007` are Ids, so a column holding one is `nvarchar(max)` and never a number. `0`, `0.5` and `-1` are numbers.
- **`1` and `0` stay numbers.** A column of them is `bigint`; `bit` is kept for cells that read true or false.
- **One odd value drops the whole column to text.** A mixed column never fails at the insert.

A date and time carrying an offset (`Z` or `+0000`) keeps the column as text rather than being shifted silently. An empty cell is sent as NULL. Every value is converted in Python before it is bound, so nothing is left for the driver to guess.

## The table name prefix

Every table the tool creates starts with a prefix, and only a table that already has it can be truncated. The prefix is `sql_table_prefix` in `[settings]` and defaults to `SFEX_`; a key written with nothing after it turns the rule off.

- A name typed for a new table gets the prefix when it does not already have it, compared without case: `Orders` becomes `SFEX_Orders`, and `SFEX_Orders` is left as it is. The schema is not touched, so `sales.Orders` becomes `sales.SFEX_Orders`.
- A table that is already in the database can only be cleared when its name has the prefix. Choosing truncate on any other table does nothing, and the view says `only tables starting with SFEX_ can be truncated`. Inserting as is is always allowed, because nothing is overwritten.
- A name typed for a new table that turns out to be an existing table is treated like a table picked from the list: it is verified first and never created over.

## A table that already exists

The tool asks the database for the columns of the chosen table and matches them to the data's columns, ignoring case. Every column of the data has to be there: if any is missing, nothing is sent and the flags line lists the missing ones. Columns the table has and the data does not are left alone. The insert names the table's own columns.

## When something goes wrong

- `pyodbc` is imported only when a connection is made, so the tool runs without it; pressing S then says `pyodbc is not installed`.
- Nothing is created, truncated or inserted before the last prompt is answered, and the whole send is one transaction that is rolled back on any error.
- Every message goes on the flags line; no failure takes the tool down.

## How it is built

- `soqlrunner/sqltypes.py` (new) holds the rules that can be wrong and need no database: `column_type(values) -> str`, `to_python(value, sql_type)`, `quote_identifier(name)`, `unique_names(names)` and `connection_string(entry)`.
- `soqlrunner/sqlserver.py` (new) holds the database side: `connect(entry)`, `list_tables(connection)`, `table_columns(connection, schema, table)`, `create_table(connection, schema, table, columns)`, `truncate_table(connection, schema, table)` and `insert_rows(connection, schema, table, columns, rows)`.
- `soqlrunner/settings.py` gains `SqlServerEntry` and `Settings.servers`, read the way the script sections are.
- `soqlrunner/outputview.py` gains `export_table()`, the columns and the rows the pane is showing, which `save_table_csv` then uses as well.
- `soqlrunner/tui.py` gains the S key, the new view with its prompts, and a background send. The connector is injected, so the flow is tested without a server.

## Tests

- `tests/test_sqltypes.py` covers every row of the type table, the leading-zero and `1`/`0` rules, a mixed column, value conversion, identifier quoting and escaping, duplicate names, and a connection string with and without a user.
- `tests/test_sqlserver.py` runs the database side against a fake connection that records the SQL and the parameters, and checks the table listing, the column listing, the create, the truncate, the insert and the rollback.
- `tests/test_settings.py` gains the `[sqlserver:*]` sections: a full one, one with no user, one missing the database, and a config with none.
- `tests/test_tui.py` gains `SqlSaveTest`, which drives the whole flow with a fake connector: no server configured, pick a server, create a new table, an existing table with the verify prompt and both insert modes, a missing column, and a driver error.

## What does not change

- The raw and CSV saves, the table view, the search, the filters and every other key.
- `requirements.txt` keeps its single dependency: `pyodbc` is optional and documented in the README, so the tool still installs and runs without it.

## What cannot be checked here

The database side is tested against a fake connection that records what would be sent. The first run against a real server is the real test.
