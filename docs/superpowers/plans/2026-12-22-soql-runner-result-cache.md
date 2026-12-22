# Result cache Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the objects a login has and the fields a table has are kept for a day in one text file beside the config, and F5 fetches them again before the day is up.

**Architecture:** a new module `soqlrunner/cache.py` owns the file and every rule about it. `ResultCache` loads the file, answers `objects(login)` and `fields(login, table)` with parsed rows or `None`, takes new output with `put_objects` / `put_fields`, and writes itself back. `soqlrunner/tui.py` builds one from the config folder, loads it at startup, reads it where it used to read its two session dictionaries, and writes it after a successful fetch.

**Tech Stack:** Python 3.12, `configparser` (the INI shape the history file already uses), `datetime` in UTC, `unittest`, prompt_toolkit 3.0.53. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-cache-and-editing-design.md`. This plan builds its cache half only; the editing half has its own plan.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The cache file is `soql-cache.txt`, beside the config file, under that fixed name. Nothing is added to the config file.
- An entry is a hit while it is younger than 24 hours. Nothing may fail because of the cache: a file that cannot be read counts as empty, and a file that cannot be written is left alone.
- Only a successful fetch is stored; a failed fetch stores nothing.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: the cache file and the rules about it

**Files:**
- Create: `soqlrunner/cache.py`
- Test: `tests/test_cache.py`

**Interfaces:**
- Consumes: `soqlrunner.history` (`PARSER_DEFAULT_SECTION`, `encode_name`, `decode_name`, `encode_query`, `decode_query`), `soqlrunner.objects` (`Object`, `parse_objects`), `soqlrunner.schema` (`Field`, `parse_schema`).
- Produces: `CACHE_NAME`, `MAX_AGE`, `default_cache_path(config_path: Path) -> Path`, `age_note(age: timedelta) -> str`, and `ResultCache(path: Path, max_age: timedelta = MAX_AGE, now: Callable[[], datetime] | None = None)` with `load()`, `save()`, `put_objects(login, lines)`, `put_fields(login, table, lines)`, `objects(login) -> tuple[Object, ...] | None`, `fields(login, table) -> tuple[Field, ...] | None`, `age(login, table=None) -> timedelta | None`. Tasks 2 and 3 call these.

- [ ] **Step 1: Write the failing test**

Create `tests/test_cache.py` with this content:

```python
"""Tests for the results kept for a day in one text file."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.cache import CACHE_NAME, ResultCache, age_note, default_cache_path

SAMPLE_OBJECTS = [
    "API Name                Label                     Custom  Queryable  Createable  Updateable  Deletable",
    "----------------------------------------------------------------------------------------------------",
    "Account                 Account                   False   True       True        True        True",
    "Contact                 Contact                   False   True       True        True        True",
]

SAMPLE_FIELDS = [
    "API Name   Type       Length  Required  Custom  Label",
    "------------------------------------------------------",
    "Id         id         18      False     False   Record ID",
    "Name       string     255     True      False   Name",
]

MOMENT = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


class CacheFileTest(unittest.TestCase):
    def setUp(self):
        self._scratch = TemporaryDirectory()
        self.addCleanup(self._scratch.cleanup)
        self.folder = Path(self._scratch.name)
        self.path = self.folder / CACHE_NAME

    def test_the_file_sits_beside_the_config_file(self):
        self.assertEqual(
            default_cache_path(self.folder / "soql-runner.ini"),
            self.folder / "soql-cache.txt",
        )

    def test_nothing_kept_is_a_miss(self):
        cache = ResultCache(self.path)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        self.assertIsNone(cache.fields("ABC-DEV-UAT", "Account"))
        self.assertIsNone(cache.age("ABC-DEV-UAT"))
        self.assertIsNone(cache.age("ABC-DEV-UAT", "Account"))

    def test_an_entry_round_trips_through_the_file(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()

        self.assertEqual(
            [item.api_name for item in again.objects("ABC-DEV-UAT")],
            ["Account", "Contact"],
        )
        self.assertEqual(
            [field.api_name for field in again.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Name"],
        )
        self.assertEqual(again.age("ABC-DEV-UAT"), timedelta(0))
        self.assertEqual(
            again.age("ABC-DEV-UAT", "Account"), timedelta(0)
        )

    def test_a_fresh_entry_is_a_hit_and_an_old_one_is_a_miss(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        cache.save()

        fresh = ResultCache(
            self.path, now=lambda: MOMENT + timedelta(hours=23, minutes=59)
        )
        fresh.load()
        self.assertIsNotNone(fresh.fields("ABC-DEV-UAT", "Account"))
        self.assertEqual(
            fresh.age("ABC-DEV-UAT", "Account"), timedelta(hours=23, minutes=59)
        )

        stale = ResultCache(self.path, now=lambda: MOMENT + timedelta(hours=24))
        stale.load()
        self.assertIsNone(stale.fields("ABC-DEV-UAT", "Account"))

    def test_an_expired_entry_is_gone_after_a_save(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        later = MOMENT + timedelta(days=2)
        stale = ResultCache(self.path, now=lambda: later)
        stale.load()
        stale.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        stale.save()

        self.assertNotIn("[objects ABC-DEV-UAT]", self.path.read_text(encoding="utf-8"))
        again = ResultCache(self.path, now=lambda: later)
        again.load()
        self.assertIsNone(again.objects("ABC-DEV-UAT"))
        self.assertIsNotNone(again.fields("ABC-DEV-UAT", "Account"))

    def test_an_entry_that_yields_nothing_is_a_miss_and_is_dropped(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", ["the tool printed no table"])
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertIsNone(again.objects("ABC-DEV-UAT"))

        cache.put_objects("ABC-DEV-UAT", ["the tool printed no table"])
        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        cache.save()
        self.assertNotIn("[objects ABC-DEV-UAT]", self.path.read_text(encoding="utf-8"))

    def test_a_name_holding_brackets_equals_and_spaces_round_trips(self):
        login = "a b]c=d"
        table = "My Table] = x"
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_fields(login, table, SAMPLE_FIELDS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertEqual(
            [field.api_name for field in again.fields(login, table)], ["Id", "Name"]
        )

    def test_a_file_that_cannot_be_parsed_loads_as_empty_and_is_replaced(self):
        self.path.write_text("this is not an ini file\n", encoding="utf-8")

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()
        self.assertIsNone(cache.objects("ABC-DEV-UAT"))

        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertIsNotNone(again.objects("ABC-DEV-UAT"))

    def test_a_section_that_is_not_an_entry_is_ignored(self):
        self.path.write_text(
            "[something else]\nfetched = 2026-12-22T12:00:00+00:00\n",
            encoding="utf-8",
        )

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        self.assertIsNone(cache.age("ABC-DEV-UAT"))

    def test_an_entry_without_a_moment_is_ignored(self):
        self.path.write_text(
            "[objects ABC-DEV-UAT]\n1 = Account\n", encoding="utf-8"
        )

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))

    def test_saving_leaves_no_temporary_file_behind(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        self.assertEqual([item.name for item in self.folder.iterdir()], [CACHE_NAME])

    def test_a_file_that_cannot_be_written_does_not_stop_the_tool(self):
        blocker = self.folder / "blocker"
        blocker.write_text("not a folder\n", encoding="utf-8")

        cache = ResultCache(blocker / CACHE_NAME, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        self.assertEqual([item.name for item in self.folder.iterdir()], ["blocker"])


class AgeNoteTest(unittest.TestCase):
    def test_the_note_reads_in_words(self):
        self.assertEqual(age_note(timedelta(seconds=5)), "just now")
        self.assertEqual(age_note(timedelta(seconds=59)), "just now")
        self.assertEqual(age_note(timedelta(minutes=1)), "1 min ago")
        self.assertEqual(age_note(timedelta(minutes=12)), "12 min ago")
        self.assertEqual(age_note(timedelta(minutes=59)), "59 min ago")
        self.assertEqual(age_note(timedelta(hours=1)), "1 h ago")
        self.assertEqual(age_note(timedelta(hours=3, minutes=20)), "3 h ago")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_cache -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'soqlrunner.cache'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/cache.py` with this content:

```python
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_cache -v`

Expected: `OK` with 12 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/cache.py tests/test_cache.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: keep tool results for a day in one text file'
```

---

### Task 2: the interface reads and writes the cache

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `ResultCache`, `default_cache_path`, `age_note` from Task 1.
- Produces: `Tui._cache`, and the status line of the fields and objects views saying `cached just now`, `cached 12 min ago` or `cached 3 h ago` when an entry was used. Task 3 adds F5 to the same views.

- [ ] **Step 1: Write the failing test**

In `tests/test_tui.py`, add these two imports next to the other `soqlrunner` imports:

```python
from datetime import datetime, timedelta, timezone

from soqlrunner.cache import ResultCache, default_cache_path
```

Append this class to the end of `tests/test_tui.py`:

```python
class ResultCacheTest(TuiTestCase):
    """The results kept for a day in soql-cache.txt."""

    async def test_f7_with_a_fresh_entry_does_not_run_the_tool(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive([ENTER, ENTER, F7], settings=settings, history=history)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.fields_state, "ready")
        self.assertIn("cached just now", row_text(tui._fields_status_text()))

    async def test_f8_with_a_fresh_entry_does_not_run_the_tool(self):
        settings = make_settings(self.tmp, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive([ENTER, F8], settings=settings)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.objects_state, "ready")
        self.assertIn("cached just now", row_text(tui._objects_status_text()))

    async def test_a_successful_fetch_is_kept_in_the_file(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        cache = ResultCache(default_cache_path(settings.config_path))
        cache.load()
        self.assertEqual(
            [field.api_name for field in cache.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Name", "Amount__c", "Region__c"],
        )

    async def test_a_failed_fetch_is_not_kept(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, exit_code=1)
            ),
        )

        self.assertEqual(tui.fields_state, "failed")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.load()
        self.assertIsNone(cache.fields("ABC-DEV-UAT", "Account"))

    async def test_an_expired_entry_runs_the_tool(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        two_days_ago = datetime.now(timezone.utc) - timedelta(days=2)
        cache = ResultCache(
            default_cache_path(settings.config_path), now=lambda: two_days_ago
        )
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "ready")
        self.assertNotIn("cached", row_text(tui._fields_status_text()))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui.ResultCacheTest -v`

Expected: FAIL — `test_f7_with_a_fresh_entry_does_not_run_the_tool` and `test_f8_with_a_fresh_entry_does_not_run_the_tool` start the tool, because the interface still uses its session dictionaries.

- [ ] **Step 3: Build the cache in the interface**

In `soqlrunner/tui.py`, add the import immediately before `from .console_input import create_key_input`:

```python
from .cache import ResultCache, age_note, default_cache_path
```

In `Tui.__init__`, delete these two lines:

```python
        self._schema_cache: dict[tuple[str, str], tuple[Field, ...]] = {}
```

```python
        self._objects_cache: dict[str, tuple[Object, ...]] = {}
```

and add these three lines immediately after `self._objects_grid: TableGrid | None = None`:

```python
        # The results the tools returned, kept for a day in a file beside the
        # config; it replaces the dictionaries that held them for the session.
        self._cache = ResultCache(default_cache_path(settings.config_path))
        self._cache.load()
```

- [ ] **Step 4: Read the cache in the two pickers**

In `open_fields`, replace:

```python
        cached = self._schema_cache.get(key)
        if cached is not None:
            self._show_fields(cached)
            return
```

with:

```python
        cached = self._cache.fields(self._login, table)
        if cached is not None:
            self._show_fields(cached)
            age = self._cache.age(self._login, table)
            self._schema_message = f"cached {age_note(age)}"
            return
```

In `open_objects`, replace:

```python
        cached = self._objects_cache.get(key)
        if cached is not None:
            self._show_objects(cached)
            return
```

with:

```python
        cached = self._cache.objects(key)
        if cached is not None:
            self._show_objects(cached)
            age = self._cache.age(key)
            self._objects_message = f"cached {age_note(age)}"
            return
```

- [ ] **Step 5: Write the cache after a successful fetch**

In `_drain_schema`, replace:

```python
        if not note:
            self._schema_cache[key] = tuple(fields)
```

with:

```python
        if not note:
            self._cache.put_fields(key[0], key[1], lines)
            self._cache.save()
```

In `_drain_objects`, replace:

```python
        if not note:
            self._objects_cache[key] = tuple(objects)
```

with:

```python
        if not note:
            self._cache.put_objects(key, lines)
            self._cache.save()
```

- [ ] **Step 6: Run the interface tests**

Run: `python -m unittest tests.test_tui -v`

Expected: `OK`. The tests that drive the interface twice in one test method now find the `soql-cache.txt` the first drive wrote, and a hit gives the same rows the tool printed, so they still pass.

If one of them does fail because its second drive expected the tool to run again, give that second drive its own folder rather than weakening the cache: `(self.tmp / "second").mkdir()` and then `make_settings(self.tmp / "second", schema=True)` (or `objects=True`) with a history built from those settings. The methods that drive twice are `test_ctrl_a_leaves_ticks_the_filter_hides_alone`, `test_ctrl_end_and_ctrl_home_take_the_window_to_the_bottom_and_top`, `test_home_and_end_take_the_bar_to_the_first_and_last_column`, `test_left_and_right_move_the_bar_across_the_columns`, `test_ctrl_home_and_ctrl_end_take_the_window_to_the_top_and_bottom`, `test_f7_reads_the_schema_the_real_tool_prints`, `test_a_long_query_is_wrapped_and_not_cut` and `test_ctrl_a_does_nothing_while_loading`.

- [ ] **Step 7: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: read and write the result cache in the pickers'
```

---

### Task 3: F5 fetches again before the day is up

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Tui._cache` and the `open_fields` / `open_objects` of Task 2.
- Produces: `Tui.open_fields(refresh: bool = False)`, `Tui.open_objects(refresh: bool = False)`, `Tui.refresh_fields()`, `Tui.refresh_objects()`, and the `f5` bindings of the fields and objects views.

- [ ] **Step 1: Write the failing test**

Append these methods to the `ResultCacheTest` class in `tests/test_tui.py`:

```python
    async def test_the_hint_lines_name_f5(self):
        settings = make_settings(self.tmp, schema=True, objects=True)

        tui = await self.drive([], settings=settings)

        self.assertIn("F5 refresh", row_text(tui._fields_hint_text()))
        self.assertIn("F5 refresh", row_text(tui._objects_hint_text()))

    async def test_f5_fetches_the_fields_again_and_replaces_the_entry(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, ENTER, F7, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=schema_rows(3))),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "ready")
        kept = ResultCache(default_cache_path(settings.config_path))
        kept.load()
        self.assertEqual(
            [field.api_name for field in kept.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Field_01", "Field_02"],
        )

    async def test_f5_fetches_the_objects_again(self):
        settings = make_settings(self.tmp, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, F8, F5],
            settings=settings,
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.objects_state, "ready")

    async def test_f5_while_a_request_runs_changes_nothing(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, blocking=True)
            ),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "loading")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui.ResultCacheTest -v`

Expected: FAIL — the hint lines do not name F5, and F5 does nothing in the fields and objects views.

- [ ] **Step 3: Let the pickers open without the cache**

In `soqlrunner/tui.py`, change the two signatures:

```python
    def open_fields(self) -> None:
```

becomes

```python
    def open_fields(self, refresh: bool = False) -> None:
```

and

```python
    def open_objects(self) -> None:
```

becomes

```python
    def open_objects(self, refresh: bool = False) -> None:
```

Then change the two lookups so a refresh skips them. In `open_fields`:

```python
        cached = self._cache.fields(self._login, table)
```

becomes

```python
        cached = None if refresh else self._cache.fields(self._login, table)
```

In `open_objects`:

```python
        cached = self._cache.objects(key)
```

becomes

```python
        cached = None if refresh else self._cache.objects(key)
```

- [ ] **Step 4: Add the two refresh methods**

Add this method immediately after `open_fields` in `soqlrunner/tui.py`:

```python
    def refresh_fields(self) -> None:
        """F5 in the fields view: fetch the fields of this table again."""
        if self._schema_runner is not None and self._schema_runner.is_running:
            return
        self.open_fields(refresh=True)
```

Add this method immediately after `open_objects`:

```python
    def refresh_objects(self) -> None:
        """F5 in the objects view: fetch the objects of this login again."""
        if self._objects_runner is not None and self._objects_runner.is_running:
            return
        self.open_objects(refresh=True)
```

- [ ] **Step 5: Bind F5 in the two views**

In `_build_key_bindings`, add this to the block of field-picker bindings, right after the `escape` binding that calls `self._leave_fields()`:

```python
        @bindings.add("f5", filter=fields)
        def _fields_refresh(event):
            self.refresh_fields()
```

Add this to the block of objects-picker bindings, right after the `escape` binding that calls `self._leave_objects()`:

```python
        @bindings.add("f5", filter=objects)
        def _objects_refresh(event):
            self.refresh_objects()
```

- [ ] **Step 6: Name F5 on the two hint lines**

Replace the whole `_fields_hint_text` body with:

```python
    def _fields_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Space tick / untick   Ctrl+A all   Enter apply   Esc cancel   "
                "Up/Down move   PgUp/PgDn page   Home/End jump   F5 refresh   "
                "Ctrl+Q quit",
            )
        ]
```

Replace the whole `_objects_hint_text` body with:

```python
    def _objects_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Enter use table   Esc cancel   Arrows move   PgUp/PgDn page   "
                "Home/End column   Ctrl+Home/End row   F5 refresh   Ctrl+Q quit",
            )
        ]
```

- [ ] **Step 7: Run the tests**

Run: `python -m unittest tests.test_tui -v`

Expected: `OK`.

- [ ] **Step 8: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: fetch the kept results again with F5'
```

---

### Task 4: the README, the whole suite, and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Describe the cache file**

In `README.md`, add this section immediately after the "## The history file" section and before "## Using it":

````markdown
## The cache file

`soql-cache.txt`, next to the config file. It is written by the tool and can be
edited by hand.

```ini
[objects ABC-DEV-UAT]
fetched = 2026-12-22T09:15:00+00:00
1 = API Name   Label    Custom  Queryable  Createable  Updateable  Deletable
2 = ------------------------------------------------------------------------------
3 = Account    Account  False   True       True        True        True

[fields ABC-DEV-UAT Account]
fetched = 2026-12-22T09:15:04+00:00
1 = API Name   Type  Length  Required  Custom  Label
2 = -----------------------------------------------
3 = Id         id    18      False     False   Record ID
```

One section per entry: the objects of a login, and the fields of a login and a
table. The login and the table are percent-encoded, so any name round-trips.
`fetched` is the moment the entry was made, in UTC, and the numbered keys hold
the lines the tool printed, with `\n` for a line break. An entry is used while
it is younger than a day; an older one is fetched again and dropped the next
time the file is written. A file that cannot be read counts as empty and is
replaced by the next save.
````

- [ ] **Step 2: Name F5 in the two key tables**

In the "## The field picker" key table, add this row after the `Esc` row:

```markdown
| F5 | fetches the fields of this table again, before the day is up |
```

In the "## The objects picker" key table, add this row after the `Esc` row:

```markdown
| F5 | fetches the objects of this login again, before the day is up |
```

- [ ] **Step 3: Say where the results are kept**

In `README.md`, replace:

```markdown
The result is kept for each login and table, so pressing F7 again on the
same table opens instantly. A failed request is not kept, so F7 tries again.
```

with:

```markdown
The result is kept for each login and table in `soql-cache.txt` for a day, so
pressing F7 again on the same table opens instantly and the status line says
how old the entry is. F5 fetches it again before the day is up. A failed
request is not kept, so F7 tries again.
```

Then replace:

```markdown
The result is kept for the login, so pressing F8 again opens instantly. A
failed request is not kept, so F8 tries again.
```

with:

```markdown
The result is kept for the login in `soql-cache.txt` for a day, so pressing F8
again opens instantly and the status line says how old the entry is. F5 fetches
it again before the day is up. A failed request is not kept, so F8 tries again.
```

- [ ] **Step 4: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/cache.py soqlrunner/tui.py tests/test_cache.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Run the whole suite**

The suite takes about four and a half minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 847 tests before this plan; the new ones are added to that.

- [ ] **Step 6: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the result cache and F5'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
