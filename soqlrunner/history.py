"""Per-login query history, kept in its own INI file.

One section per login with numbered keys in order, so the file stays
readable and can be edited by hand. A query is flattened onto one line so
it cannot break the file structure.
"""

from __future__ import annotations

import configparser
import os
from pathlib import Path
from urllib.parse import quote, unquote

# The history file gives one section per login, so the name DEFAULT is not
# reserved here. Moving the parser's own default section out of the way lets
# a login called DEFAULT, and one called default-login, both round trip.
PARSER_DEFAULT_SECTION = "__soqlrunner_defaults__"

# A key that begins with this holds the width of a column, not a query.
WIDTH_PREFIX = "width."

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}


class HistoryError(Exception):
    """The history file exists but cannot be read."""

    def __init__(self, path: Path, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = Path(path)
        self.message = message


def encode_query(query: str) -> str:
    """Flatten a query onto one line so it can live in an INI value."""
    return (
        query.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def decode_query(value: str) -> str:
    """Undo encode_query."""
    out = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            following = value[index + 1]
            out.append(_ESCAPES.get(following, "\\" + following))
            index += 2
        elif char == "\\":
            out.append("\\")
            index += 1
        else:
            out.append(char)
            index += 1
    return "".join(out)


def encode_name(name: str) -> str:
    """A column name percent-encoded, so it can be an INI key.

    An INI key ends at the first `=` or `:`, and a line break would end the
    line, so a name holding any of them cannot be written as it is. An
    ordinary name comes out unchanged, so the file stays readable.
    """
    return quote(name, safe="")


def decode_name(value: str) -> str:
    """The column name encode_name wrote."""
    return unquote(value)


def tidy_query(query: str) -> str:
    """The query without its noise.

    Carriage returns go, every line loses its trailing spaces and tabs, runs
    of blank lines become one blank line, and nothing blank is left at either
    end. Leading spaces stay, so indentation survives.
    """
    lines = [
        line.rstrip()
        for line in query.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    kept: list[str] = []
    for line in lines:
        if not line and kept and not kept[-1]:
            continue
        kept.append(line)
    while kept and not kept[0]:
        del kept[0]
    while kept and not kept[-1]:
        del kept[-1]
    return "\n".join(kept)


def _tidy_and_dedupe(queries: list[str]) -> list[str]:
    """The queries tidied, oldest first, with only the newest copy of each."""
    seen: set[str] = set()
    kept: list[str] = []
    for query in reversed(queries):
        tidy = tidy_query(query)
        if not tidy or tidy in seen:
            continue
        seen.add(tidy)
        kept.append(tidy)
    kept.reverse()
    return kept


def _sort_key(key: str) -> tuple[int, str]:
    return (int(key), "") if key.isdecimal() else (10 ** 9, key)


class History:
    """The saved queries for every login."""

    def __init__(self, path: Path, limit: int = 100) -> None:
        self.path = Path(path)
        self.limit = limit
        self._data: dict[str, list[str]] = {}
        self._widths: dict[str, dict[str, int]] = {}

    def load(self) -> None:
        """Read the history file. A missing file simply means no history yet."""
        self._data = {}
        self._widths = {}
        if not self.path.is_file():
            return
        parser = configparser.ConfigParser(
            interpolation=None, default_section=PARSER_DEFAULT_SECTION
        )
        parser.optionxform = str
        try:
            with self.path.open("r", encoding="utf-8-sig") as handle:
                parser.read_file(handle)
        except configparser.Error as exc:
            raise HistoryError(self.path, str(exc)) from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise HistoryError(self.path, str(exc)) from exc
        # A [DEFAULT] section would leak its keys into every login's list.
        parser.defaults().clear()
        for section in parser.sections():
            keys = sorted(parser.options(section), key=_sort_key)
            queries = [
                decode_query(parser.get(section, key))
                for key in keys
                if not key.startswith(WIDTH_PREFIX)
            ]
            widths = {}
            for key in keys:
                if not key.startswith(WIDTH_PREFIX):
                    continue
                text = parser.get(section, key).strip()
                if text.isdecimal():
                    widths[decode_name(key[len(WIDTH_PREFIX) :])] = int(text)
            queries = _tidy_and_dedupe(queries)
            if len(queries) > self.limit:
                queries = queries[len(queries) - self.limit :]
            self._data[section] = queries
            if widths:
                self._widths[section] = widths

    def save(self) -> None:
        """Write the history file back out."""
        parser = configparser.ConfigParser(
            interpolation=None, default_section=PARSER_DEFAULT_SECTION
        )
        parser.optionxform = str
        for login in list(self._data) + [
            login for login in self._widths if login not in self._data
        ]:
            queries = self._data.get(login, [])
            widths = self._widths.get(login, {})
            if not queries and not widths:
                continue
            parser.add_section(login)
            for index, query in enumerate(queries, start=1):
                parser.set(login, str(index), encode_query(query))
            for name, width in widths.items():
                parser.set(login, WIDTH_PREFIX + encode_name(name), str(width))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The file is written beside itself and moved into place, so a failure
        # half way through cannot leave a truncated history behind.
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                parser.write(handle)
            os.replace(temporary, self.path)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise

    def queries(self, login: str) -> list[str]:
        """The saved queries for one login, oldest first."""
        return list(self._data.get(login, []))

    def widths(self, login: str) -> dict[str, int]:
        """The column widths saved for one login."""
        return dict(self._widths.get(login, {}))

    def set_widths(self, login: str, widths: dict[str, int]) -> None:
        """Replace the column widths saved for one login."""
        if widths:
            self._widths[login] = {name: int(width) for name, width in widths.items()}
        else:
            self._widths.pop(login, None)

    def add(self, login: str, query: str) -> None:
        """Save a query for a login, unless it is already there.

        The query is tidied first, and the oldest entry is dropped when the
        limit is reached.
        """
        if self.limit <= 0:
            return
        tidy = tidy_query(query)
        if not tidy:
            return
        entries = self._data.setdefault(login, [])
        if tidy in entries:
            return
        entries.append(tidy)
        if len(entries) > self.limit:
            del entries[: len(entries) - self.limit]

    def clear(self, login: str) -> None:
        """Forget the saved queries and the column widths for one login."""
        self._data[login] = []
        self._widths.pop(login, None)

    def remove(self, login: str, query: str) -> bool:
        """Take one saved query out of a login's list.

        The query is matched as it is stored, which is exact because a login
        never holds the same query twice. Returns whether the query was there.
        The column widths and the other logins are left alone.
        """
        entries = self._data.get(login)
        if not entries or query not in entries:
            return False
        entries.remove(query)
        return True
