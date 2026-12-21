# SOQL Runner date columns by name — design

**Goal:** when the tool saves a table to SQL Server, a column whose field name says `date` is tried as a date first. If every cell that is not empty parses as an ISO date, or a date and time, the column is created as `datetime2` like the other date columns, offsets included.

## What counts as a date name

A name is a date name when either rule holds, whatever its case and ignoring spaces around it:

- one of its words is `date`. Words are split on every character that is not a letter or a digit, and at a camel-case hump, so `CloseDate`, `LastModifiedDate`, `Date__c`, `Order_Date`, `dateOfBirth`, `DATE` and `SQLDate` all have a `date` word;
- or its last word ends in `date` and the part before that ending is four or more letters with no digit in it, which catches `Birthdate`, `closedate` and `myBirthdate` while leaving `Mandate`, `Outdated` and `Predate` alone. `Dated` and `Dates` are not date names.

The name looked at is the one the query returned, before any renaming done to make the names unique.

## What counts as a date value

Every cell that is not empty has to parse with `datetime.fromisoformat`. That parser is strict, so no new parsing code is needed and nothing ambiguous is accepted.

- Accepted: `2024-01-31`, `2024-01-31 11:30:00`, `2024-01-31T10:00:00.000`, `2024-01-31T10:00`, `2024-01-31T10:00:00.000+0000`, `2024-01-31T10:00:00Z`, `20240131`.
- Refused: `31/01/2024`, `Jan 31, 2024`, `2024`, `10:00`, `1`, `true`, `007`, and an impossible date such as `2024-02-31`.

## The rules, in order

1. A date-named column whose cells are all empty, or all parse, is `datetime2`.
2. Otherwise the rules that are there now run untouched: true/false is `bit`, whole numbers are `bigint`, decimals are `decimal`, ISO dates are `datetime2`, and anything else is `nvarchar` sized to its longest value.

Because the parser refuses `1`, `true` and `007`, the name rule almost never takes a column away from the rules below it. The one case is `20240131`, which becomes 31 January 2024 in a date-named column.

A date-named column with one cell that does not parse is not a date column: it falls through and is created as text, as it is today.

## The type and the values sent

- A date and a date and time are both created as `datetime2`, as they are today. `date` is still only used for a column of a table that already has one.
- An empty cell is sent as NULL. An offset is turned into UTC by `to_python`, which already does this, so `2024-01-31T10:00:00+02:00` arrives as `2024-01-31 08:00:00`.

## How it is built

- `soqlrunner/sqltypes.py` gains `name_is_date(name)` and a keyword-only `name` on `column_type(values, step, *, name="")`, which tries the date rule first and returns `DATETIME2` when it fits. Every existing call keeps working, because a name that is not given, or is not a date name, leaves the rules as they are.
- `soqlrunner/sqlserver.py` passes the column name when it works out the types of a table it is about to create. `to_python` does not change.
- The rule lives in `sqltypes.py` rather than a module of its own, because that module already holds the names and the types, and there is one call site.

## Tests

- `tests/test_sqltypes.py` gains `DateNameTest`: the names that are and are not date names; a date-named column of Salesforce date-and-times with `+0000` and `Z`; a mix of plain dates and date-and-times; a date-named column with no cell at all; `20240131`; a date-named column of `1` and `2` staying `bigint`; one cell that does not parse making the column text; and a column whose name is not a date name keeping its offsets as text.
- `tests/test_sqlserver.py` gains one case: a table created from a date-named column gets `datetime2` in its DDL and the bound value is a `datetime`.
- The whole suite runs, with the 8 skips it already has.

## What does not change

- An existing table keeps the types the server already has, and the tool still refuses a column the table does not have.
- The screen, the CSV, the search and the F10 true/false filter are untouched.
- A column whose name is not a date name is treated exactly as it is today, offsets included: `Created` holding `2024-01-31T10:00:00.000+0000` is still text.
- `README.md` gains a sentence in the paragraph that lists the types. The earlier spec and plan under `docs/superpowers/` stay as the record.
