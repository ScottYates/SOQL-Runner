"""The objects and the fields a tool returned, kept for a day in one file.

One section per entry: the objects of a login, or the fields of a login and a
table. The raw output the tool printed is kept, escaped the way a query is in
the history file, so the file stays readable and can be edited by hand.
"""

from __future__ import annotations

import configparser
import os
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .history import (
    PARSER_DEFAULT_SECTION,
    decode_name,
    decode_query,
    encode_name,
    encode_query,
)
from .objects import Object, parse_objects
from .schema import Field, parse_schema

# The cache file sits beside the config file, the way the history file does.
CACHE_NAME = "soql-cache.txt"

# How long an entry may be used before the tool has to fetch it again.
MAX_AGE = timedelta(hours=24)

# The key that holds the moment an entry was made.
_FETCHED = "fetched"


def default_cache_path(config_path: Path) -> Path:
    """The cache file for a config file: beside it, under a fixed name."""
    return Path(config_path).parent / CACHE_NAME


def age_note(age: timedelta) -> str:
    """How long ago an entry was made, in words: just now, 12 min ago, 3 h ago."""
    minutes = int(age.total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} min ago"
    return f"{minutes // 60} h ago"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _make_parser() -> configparser.ConfigParser:
    parser = configparser.ConfigParser(
        interpolation=None, default_section=PARSER_DEFAULT_SECTION
    )
    parser.optionxform = str
    return parser


def _section_name(key: tuple[str, ...]) -> str:
    """The section an entry is written under."""
    kind, *names = key
    return " ".join([kind, *(encode_name(name) for name in names)])


def _read_section(
    section: str, parser: configparser.ConfigParser
) -> tuple[tuple[str, ...], datetime, list[str]] | None:
    """The key, the moment and the lines of one section, or None."""
    parts = section.split(" ")
    if len(parts) == 2 and parts[0] == "objects":
        key: tuple[str, ...] = ("objects", decode_name(parts[1]))
    elif len(parts) == 3 and parts[0] == "fields":
        key = ("fields", decode_name(parts[1]), decode_name(parts[2]))
    else:
        return None
    try:
        fetched = datetime.fromisoformat(parser.get(section, _FETCHED))
    except (configparser.Error, ValueError):
        return None
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    numbers = sorted(
        (name for name in parser.options(section) if name.isdecimal()), key=int
    )
    lines = [decode_query(parser.get(section, name)) for name in numbers]
    return key, fetched, lines


class ResultCache:
    """The results the tools returned, kept for a day in one text file."""

    def __init__(
        self,
        path: Path,
        max_age: timedelta = MAX_AGE,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.path = Path(path)
        self.max_age = max_age
        self._now = now if now is not None else _utc_now
        self._entries: dict[tuple[str, ...], tuple[datetime, list[str]]] = {}

    def load(self) -> None:
        """Read the file. A file that cannot be read counts as empty."""
        self._entries = {}
        if not self.path.is_file():
            return
        parser = _make_parser()
        try:
            with self.path.open("r", encoding="utf-8-sig") as handle:
                parser.read_file(handle)
        except (configparser.Error, OSError, UnicodeDecodeError):
            return
        # A [DEFAULT] section would leak its keys into every entry.
        parser.defaults().clear()
        for section in parser.sections():
            read = _read_section(section, parser)
            if read is not None:
                key, fetched, lines = read
                self._entries[key] = (fetched, lines)

    def put_objects(self, login: str, lines: Iterable[str]) -> None:
        """Keep the output the objects tool printed for a login."""
        self._entries[("objects", login)] = (self._now(), list(lines))

    def put_fields(self, login: str, table: str, lines: Iterable[str]) -> None:
        """Keep the output the schema tool printed for a login and a table."""
        self._entries[("fields", login, table)] = (self._now(), list(lines))

    def objects(self, login: str) -> tuple[Object, ...] | None:
        """The objects kept for a login, or None when they must be fetched."""
        return self._lookup(("objects", login), parse_objects)

    def fields(self, login: str, table: str) -> tuple[Field, ...] | None:
        """The fields kept for a login and a table, or None when they must be fetched."""
        return self._lookup(("fields", login, table), parse_schema)

    def age(self, login: str, table: str | None = None) -> timedelta | None:
        """How long ago an entry was made, or None when there is none."""
        key = ("objects", login) if table is None else ("fields", login, table)
        entry = self._entries.get(key)
        if entry is None:
            return None
        return self._now() - entry[0]

    def save(self) -> None:
        """Write the file back out, dropping what can no longer be used.

        A file that cannot be written is left alone: the tool never stops
        because of the cache.
        """
        parser = _make_parser()
        now = self._now()
        for key in list(self._entries):
            fetched, lines = self._entries[key]
            parse = parse_objects if key[0] == "objects" else parse_schema
            if now - fetched >= self.max_age or not parse(lines):
                del self._entries[key]
        for key, (fetched, lines) in self._entries.items():
            section = _section_name(key)
            parser.add_section(section)
            parser.set(section, _FETCHED, fetched.isoformat())
            for number, line in enumerate(lines, start=1):
                parser.set(section, str(number), encode_query(line))
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                parser.write(handle)
            os.replace(temporary, self.path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def _lookup(self, key: tuple[str, ...], parse: Callable) -> tuple | None:
        """The parsed rows of an entry that is still fresh, or None."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        fetched, lines = entry
        if self._now() - fetched >= self.max_age:
            return None
        rows = parse(lines)
        if not rows:
            # A tool whose output changed shape simply fetches again.
            del self._entries[key]
            return None
        return tuple(rows)
