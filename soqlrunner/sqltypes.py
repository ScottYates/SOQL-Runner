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
# A date and a date and time both go in as datetime2. DATE is kept for the
# columns of a table that already has one.
DATE = "date"
DATETIME2 = "datetime2"
NVARCHAR = "nvarchar(max)"

# Text is sized to its longest value, rounded up to this.
TEXT_STEP = 50
# The largest a sized nvarchar can be.
MAX_NVARCHAR = 4000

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

# A word in a field name: a run of capitals that is not followed by a small
# letter (SQL, DATE), a capital with the small letters and digits that follow
# it (Close, Date, c), or a run of small letters and digits (date, of, col2).
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")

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


def _text_type(values: Iterable[str], step: int) -> str:
    """nvarchar sized to the longest cell, rounded up to the step given.

    A column with no cell at all, or one longer than a sized column can
    hold, is nvarchar(max).
    """
    longest = 0
    for value in values:
        if not value.strip():
            continue
        # SQL Server counts UTF-16 code units, so a character outside the
        # basic plane takes two.
        units = len(value.encode("utf-16-le", "surrogatepass")) // 2
        longest = max(longest, units)
    if not longest:
        return NVARCHAR
    size = -(-longest // step) * step
    return f"nvarchar({size})" if size <= MAX_NVARCHAR else NVARCHAR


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
    if all(cell_value(cell) is not None for cell in cells):
        return BIT
    if all(_WHOLE.match(cell) for cell in cells):
        if all(abs(int(cell)) < _INT64 for cell in cells):
            return BIGINT
        digits = max(_whole_digits(cell) for cell in cells)
        return f"decimal({digits}, 0)" if digits <= 38 else _text_type(values, step)
    if all(_WHOLE.match(cell) or _FRACTION.match(cell) for cell in cells):
        digits = max(_whole_digits(cell) for cell in cells)
        scale = max(_scale(cell) for cell in cells)
        if digits + scale <= 38:
            return f"decimal({digits + scale}, {scale})"
        return _text_type(values, step)
    if all(_DATE.match(cell) or _DATETIME.match(cell) for cell in cells):
        try:
            for cell in cells:
                datetime.fromisoformat(cell)
        except ValueError:
            return _text_type(values, step)
        return DATETIME2
    return _text_type(values, step)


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
