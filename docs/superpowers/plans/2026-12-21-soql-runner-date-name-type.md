# Date columns by name Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a column whose field name says `date` is created as `datetime2` when every cell that is not empty parses as an ISO date or date and time, or when the column has nothing filled in.

**Architecture:** the rule lives in `soqlrunner/sqltypes.py`, which already holds the names and the types: a new `name_is_date(name)` and a keyword-only `name` on `column_type`. `soqlrunner/sqlserver.py` passes the column name when it works out the types of a table it is about to create. `to_python` does not change, because it already turns an offset into UTC.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest, pyodbc 5.x (never imported by a test). No new dependencies.

## Global Constraints

- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Do not push until the last task.
- `pyodbc` must never be imported at module level and no test may import it.
- A column whose name is not given, or is not a date name, must behave exactly as it does today.
- `prompt_toolkit` has to be reinstalled after every sandbox reset: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: the date name and the rule in the types

**Files:**
- Modify: `soqlrunner/sqltypes.py`
- Test: `tests/test_sqltypes.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `name_is_date(name: str) -> bool`, and `column_type(values: Iterable[str], step: int = TEXT_STEP, *, name: str = "") -> str`. Task 2 calls both.

- [ ] **Step 1: Write the failing test**

In `tests/test_sqltypes.py`, add `name_is_date` to the import from `soqlrunner.sqltypes`, so the block reads:

```python
from soqlrunner.sqltypes import (
    BIGINT,
    BIT,
    DATE,
    DATETIME2,
    NVARCHAR,
    column_type,
    has_prefix,
    name_is_date,
    prefixed_name,
    quote_identifier,
    split_table_name,
    to_python,
    unique_names,
)
```

Append this class to the end of `tests/test_sqltypes.py`:

```python
class DateNameTest(unittest.TestCase):
    def test_a_name_with_date_as_a_word_is_a_date_name(self):
        for name in (
            "CloseDate",
            "LastModifiedDate",
            "Date__c",
            "Order_Date",
            "dateOfBirth",
            "DATE",
            "SQLDate",
            "  CloseDate  ",
        ):
            with self.subTest(name=name):
                self.assertTrue(name_is_date(name))

    def test_a_name_ending_in_date_after_four_letters_is_a_date_name(self):
        for name in ("Birthdate", "closedate", "myBirthdate"):
            with self.subTest(name=name):
                self.assertTrue(name_is_date(name))

    def test_a_name_that_only_holds_date_inside_a_word_is_not_one(self):
        for name in (
            "Mandate",
            "Outdated",
            "Predate",
            "Dated",
            "Dates",
            "col2date",
            "Name",
            "Id",
            "",
        ):
            with self.subTest(name=name):
                self.assertFalse(name_is_date(name))

    def test_a_date_named_column_of_salesforce_datetimes_is_a_date(self):
        self.assertEqual(
            column_type(
                ["2024-01-31T10:00:00.000+0000", "2024-01-31T11:30:00Z"],
                name="CreatedDate",
            ),
            DATETIME2,
        )

    def test_a_date_named_column_may_mix_dates_and_datetimes(self):
        self.assertEqual(
            column_type(["2024-01-31", "2024-01-31 11:30:00", ""], name="ActivityDate"),
            DATETIME2,
        )

    def test_a_date_named_column_with_nothing_filled_in_is_a_date(self):
        self.assertEqual(column_type(["", "  "], name="CloseDate"), DATETIME2)
        self.assertEqual(column_type([], name="CloseDate"), DATETIME2)

    def test_the_name_rule_comes_before_the_other_rules(self):
        self.assertEqual(column_type(["20240131"], name="OrderDate"), DATETIME2)

    def test_a_date_named_column_of_numbers_stays_a_number(self):
        self.assertEqual(column_type(["1", "2"], name="DateCount"), BIGINT)

    def test_one_cell_that_does_not_parse_makes_the_column_text(self):
        self.assertEqual(
            column_type(["2024-01-31", "n/a"], name="CloseDate"), "nvarchar(50)"
        )

    def test_a_name_that_is_not_a_date_name_keeps_its_offsets_as_text(self):
        self.assertEqual(
            column_type(["2024-01-31T10:00:00.000+0000"], name="Created"),
            "nvarchar(50)",
        )
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_sqltypes.DateNameTest -v`

Expected: the module does not import (`ImportError: cannot import name 'name_is_date' from 'soqlrunner.sqltypes'`).

- [ ] **Step 3: Add the name rule and the date rule**

In `soqlrunner/sqltypes.py`, add this after the `_DATETIME` pattern:

```python
# A word in a field name: a run of capitals that is not followed by a small
# letter (SQL, DATE), a capital with the small letters and digits that follow
# it (Close, Date, c), or a run of small letters and digits (date, of, col2).
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")
```

Add this function after `_text_type`:

```python
def name_is_date(name: str) -> bool:
    """Whether a field name says it holds a date.

    A name says so when one of its words is 'date' (CloseDate, Date__c,
    Order_Date, dateOfBirth, DATE), or when its last word ends in 'date' with
    four or more letters and no digit before it (Birthdate, closedate), which
    leaves Mandate, Outdated and Predate alone.
    """
    words = _WORD.findall(name.strip())
    if not words:
        return False
    if any(word.casefold() == "date" for word in words):
        return True
    last = words[-1].casefold()
    return last.endswith("date") and len(last) >= 8 and last[:-4].isalpha()
```

Replace the head of `column_type` — from the line `def column_type(values: Iterable[str], step: int = TEXT_STEP) -> str:` down to, and including, the line `    if not cells:` — with:

```python
def column_type(
    values: Iterable[str], step: int = TEXT_STEP, *, name: str = ""
) -> str:
    """The type a new column of these cells is created with.

    A column whose name says it holds a date is tried as one first: when every
    cell that is not empty parses as an ISO date or date and time, or when
    there is no such cell at all, it is datetime2 whatever the cells look like.

    Otherwise the first rule that fits every cell that is not empty wins, and a
    column with no cell at all is nvarchar(max). A date and a date and time are
    both datetime2. A value with a leading zero is an Id, not a number, so it
    keeps the column text, and text is sized to its longest value.
    """
    values = list(values)
    cells = [value.strip() for value in values if value.strip()]
    if name_is_date(name):
        try:
            for cell in cells:
                datetime.fromisoformat(cell)
        except ValueError:
            pass
        else:
            return DATETIME2
    if not cells:
        return NVARCHAR
```

Leave the rest of the function as it is.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_sqltypes -v`

Expected: the 10 new tests pass and every test that was there still passes.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/sqltypes.py tests/test_sqltypes.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: make a column whose name says date a date column'
```

---

### Task 2: the name reaches the types

**Files:**
- Modify: `soqlrunner/sqlserver.py:257-260`
- Test: `tests/test_sqlserver.py`

**Interfaces:**
- Consumes: `sqltypes.column_type(values, step, name=...)` from Task 1.
- Produces: nothing new; a send now judges a column by its name as well as its cells.

- [ ] **Step 1: Write the failing test**

In `tests/test_sqlserver.py`, add this import after `import unittest`:

```python
from datetime import datetime
```

Append this class to the end of `tests/test_sqlserver.py`:

```python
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
```

- [ ] **Step 2: Run the test to see it fail**

Run: `python -m unittest tests.test_sqlserver.DateNameSendTest -v`

Expected: both tests fail, because `[CreatedDate]` and `[createddate_2]` are created as `nvarchar(50) NULL`.

- [ ] **Step 3: Pass the column name**

In `soqlrunner/sqlserver.py`, in `send()`, replace:

```python
            kinds = [
                sqltypes.column_type((row[index] for row in rows), step)
                for index in range(len(columns))
            ]
```

with:

```python
            kinds = [
                sqltypes.column_type(
                    (row[index] for row in rows), step, name=columns[index]
                )
                for index in range(len(columns))
            ]
```

The name is the one the query returned, `columns[index]`, not the one in `names`, which may have been made unique.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python -m unittest tests.test_sqlserver -v`

Expected: the 2 new tests pass and every test that was there still passes.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/sqlserver.py tests/test_sqlserver.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: judge a column by its name when sending to SQL Server'
```

---

### Task 3: the README, the whole suite and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing from the code.
- Produces: the documentation of the rule. No other task depends on it.

- [ ] **Step 1: Add the paragraph that explains the rule**

In `README.md`, in the section `## Sending the table to SQL Server`, after the line that ends ``filled in, is `nvarchar(max)`.`` and before the line that starts `An empty cell is sent as NULL`, add:

```markdown
A column whose name says it holds a date is tried as one first: `date` as a
word, as in `CloseDate`, `Date__c` or `Order_Date`, or a name whose last word
ends in `date` after four or more letters, as in `Birthdate`. When every cell
that is not empty parses as an ISO date or date and time, offsets such as
`+0000` and `Z` included, or when the column has nothing filled in at all, it
is created as `datetime2`; an offset is turned into UTC on the way in. One
cell that does not parse leaves the column as text, and a name that only
holds `date` inside a word, such as `Mandate`, is not a date name.
```

- [ ] **Step 2: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: every test passes, with the 8 skips the suite already has. The run takes about four and a half minutes; start it in the background and wait for it rather than letting the shell time out.

- [ ] **Step 3: Check the line endings and commit**

Run: `python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" README.md soqlrunner/sqltypes.py soqlrunner/sqlserver.py tests/test_sqltypes.py tests/test_sqlserver.py`

Expected: `CR byte in: []`.

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the date columns chosen by field name'
```

- [ ] **Step 4: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0 0`, which means nothing is left unpushed.
