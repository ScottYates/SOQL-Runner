# Output Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the saved-output folder configurable, make searching a very large output fast, and add a JSON table view, while repairing the two end-to-end tests the config rename broke.

**Architecture:** `soqlrunner/settings.py` gains an `output_dir` setting and an `output_folder` property. `soqlrunner/output.py` stops rescanning the whole buffer: it scans once per search, scans only new lines on append, reuses the previous candidates while a literal needle grows, and caches the row list and the per-line match map. `soqlrunner/jsontable.py` is a new pure module that turns captured JSON into table lines; `soqlrunner/outputview.py` swaps between the raw buffer and a table buffer.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-output-polish-design.md`.
- Config changes go in `config/soql-runner-example.ini` only. `config/soql-runner.ini` is never created or edited.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` and keep the repository's CRLF line endings.
- Search behaviour does not change: same matches, same counts, same keys.
- No new dependency.
- One conventional commit per task. Nothing is pushed until the last task.

---

### Task 1: repair the suite after the config rename

**Files:**
- Modify: `tests/test_end_to_end.py:12`
- Modify: `config/soql-runner-example.ini`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces: a green suite, an example config that runs, and output files ignored in any folder.

- [ ] **Step 1: Point the end-to-end tests at the example**

In `tests/test_end_to_end.py`, replace line 12:

```python
CONFIG_PATH = PROJECT_ROOT / "config" / "soql-runner-example.ini"
```

- [ ] **Step 2: Make the example runnable**

In `config/soql-runner-example.ini`, replace the `[script:export]` section so it points at
the script that is in the repo and passes the arguments that script takes:

```ini
[script:export]
path        = ..\scripts\example_export.py
params      = --login {login} --soql "{soql}"
description = SOQL quary
```

- [ ] **Step 3: Ignore saved output in any folder**

Append to `.gitignore`:

```
soql-output-*.txt
```

- [ ] **Step 4: Run the suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 185 tests. Before this task it is 183 passing and 2 errors.

- [ ] **Step 5: Commit**

```powershell
git add tests/test_end_to_end.py config/soql-runner-example.ini .gitignore
git commit -m "test: point the end-to-end tests at the example config and make it runnable"
```

---

### Task 2: the saved output folder comes from the .ini

**Files:**
- Modify: `soqlrunner/settings.py`
- Modify: `soqlrunner/outputview.py:122-136`
- Modify: `soqlrunner/tui.py` (the `c-s` binding)
- Modify: `config/soql-runner-example.ini`, `README.md`
- Test: `tests/test_settings.py`, `tests/test_outputview.py`

**Interfaces:**
- Consumes: `Settings` as it is today.
- Produces: `Settings.output_dir: Path | None` and the property
  `Settings.output_folder -> Path`; `OutputView.save_to_file(folder)` creates the
  folder when it is missing.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_settings.py`:

```python
    def test_output_dir_defaults_to_the_config_folder(self):
        with TemporaryDirectory(dir=TMP_ROOT) as folder:
            path = Path(folder) / "soql-runner.ini"
            path.write_text("[logins]\nA =\n", encoding="utf-8")

            settings = load_settings(path)

            self.assertIsNone(settings.output_dir)
            self.assertEqual(settings.output_folder, Path(folder))

    def test_a_relative_output_dir_resolves_against_the_config_folder(self):
        with TemporaryDirectory(dir=TMP_ROOT) as folder:
            path = Path(folder) / "soql-runner.ini"
            path.write_text("[settings]\noutput_dir = out\n", encoding="utf-8")

            settings = load_settings(path)

            self.assertEqual(settings.output_folder, Path(folder) / "out")

    def test_an_absolute_output_dir_is_used_as_it_stands(self):
        with TemporaryDirectory(dir=TMP_ROOT) as folder:
            path = Path(folder) / "soql-runner.ini"
            target = Path(folder) / "elsewhere"
            path.write_text(f"[settings]\noutput_dir = {target}\n", encoding="utf-8")

            settings = load_settings(path)

            self.assertEqual(settings.output_folder, target)
```

Add to `tests/test_outputview.py`:

```python
    def test_saving_creates_the_folder_when_it_is_missing(self):
        view = OutputView()
        view.append_lines(["one", "two"])
        folder = self.tmp / "not-there-yet"

        view.save_to_file(folder)

        saved = list(folder.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "one\ntwo\n")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_settings tests.test_outputview -v`

Expected: FAIL, with `AttributeError: 'Settings' object has no attribute 'output_dir'`
and a missing folder.

- [ ] **Step 3: Read the setting**

In `soqlrunner/settings.py`, add the field and the property, and read the key:

```python
@dataclass(frozen=True)
class Settings:
    """Everything the tool needs to start."""

    config_path: Path
    history_path: Path
    logins: tuple[str, ...]
    scripts: tuple[ScriptEntry, ...]
    history_limit: int
    output_dir: Path | None = None

    @property
    def output_folder(self) -> Path:
        """Where saved output goes: the configured folder, or the config's own."""
        if self.output_dir is not None:
            return self.output_dir
        return Path(self.config_path).parent


def _read_output_dir(parser: configparser.ConfigParser, config_path: Path) -> Path | None:
    """The saved-output folder, or None when the config does not name one."""
    if not parser.has_section("settings"):
        return None
    raw = (parser.get("settings", "output_dir", fallback="") or "").strip()
    if not raw:
        return None
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    return (Path(config_path).parent / candidate).resolve()
```

and pass `output_dir=_read_output_dir(parser, config_path)` in `load_settings`.

- [ ] **Step 4: Create the folder when saving**

In `soqlrunner/outputview.py`, at the top of `save_to_file`:

```python
    def save_to_file(self, folder: Path) -> None:
        """Write every captured line into folder and say what happened."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        path = Path(folder) / f"soql-output-{stamp}.txt"
```

- [ ] **Step 5: Save into the configured folder**

In `soqlrunner/tui.py`, change the `c-s` binding body to:

```python
            self._output_view.save_to_file(self.settings.output_folder)
```

- [ ] **Step 6: Document the key**

In `config/soql-runner-example.ini`, under `[settings]`, add a commented line:

```ini
; output_dir = output
```

In `README.md`, in "The configuration file", add to the `[settings]` example and the
bullet list:

```markdown
- `output_dir` is optional and says where Ctrl+S saves the output. A relative
  path is relative to the folder holding the config file; the default is that
  folder itself. The folder is created when it does not exist.
```

- [ ] **Step 7: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 190 tests.

- [ ] **Step 8: Commit**

```powershell
git add soqlrunner/settings.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_settings.py tests/test_outputview.py config/soql-runner-example.ini README.md
git commit -m "feat: take the saved output folder from the config file"
```

---

### Task 3: make searching a large output fast

**Files:**
- Modify: `soqlrunner/output.py`
- Modify: `soqlrunner/outputview.py:58-78`
- Modify: `soqlrunner/tui.py` (the flags line)
- Test: `tests/test_output.py`, `tests/test_outputview.py`

**Interfaces:**
- Consumes: `OutputBuffer` and `OutputView` as they are today.
- Produces: `compile_needle(needle, match_case, use_regex)`,
  `OutputBuffer.matches_by_line() -> dict[int, list[Match]]`,
  `OutputBuffer.match_count() -> int`, and a cached `visible_rows()`.

- [ ] **Step 1: Measure the cost before the change**

Write `tests/.tmp/bench_search.py` (git-ignored) that builds a buffer of 200,000 lines of
about 100 characters with a known needle on every 500th line, then times
`set_filter` for one needle, a second `set_filter` with the needle one character
longer, `append_lines` of 1,000 lines, and `OutputView.rows(40, 100)`. Print the four
times. Run it and keep the numbers for the report.

- [ ] **Step 2: Write the failing tests**

Add to `tests/test_output.py`:

```python
    def test_a_growing_needle_finds_the_same_matches_as_a_full_scan(self):
        buffer = OutputBuffer()
        buffer.append_lines(["alpha beta", "BETA gamma", "delta", "beta"])
        for needle in ("b", "be", "bet", "beta"):
            buffer.set_filter(needle, False, False, False)
            self.assertEqual(
                buffer.matches(),
                find_matches(buffer.lines(), needle),
                needle,
            )

    def test_appending_after_a_search_finds_the_new_matches(self):
        buffer = OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("beta", False, False, False)

        buffer.append_lines(["beta again", "gamma"])

        self.assertEqual(
            [match.line_index for match in buffer.matches()], [1, 2]
        )

    def test_a_needle_that_grows_past_the_candidates_still_matches_everywhere(self):
        buffer = OutputBuffer()
        buffer.append_lines(["xbeta", "betax"])
        buffer.set_filter("beta", False, False, False)
        buffer.set_filter("betax", False, False, False)

        self.assertEqual([match.line_index for match in buffer.matches()], [1])

    def test_matches_by_line_groups_the_matches(self):
        buffer = OutputBuffer()
        buffer.append_lines(["aa", "a"])
        buffer.set_filter("a", False, False, False)

        self.assertEqual(sorted(buffer.matches_by_line()), [0, 1])
        self.assertEqual(buffer.match_count(), 3)
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python -m unittest tests.test_output -v`

Expected: FAIL, with `AttributeError: 'OutputBuffer' object has no attribute 'matches_by_line'`.

- [ ] **Step 4: Rewrite the search in `soqlrunner/output.py`**

Replace the module with:

```python
"""The captured output of a run, and the search that runs over it.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    """One hit: the line it sits on and the span of text that matched."""

    line_index: int
    start: int
    end: int


def compile_needle(
    needle: str, match_case: bool = False, use_regex: bool = False
) -> re.Pattern | None:
    """The pattern for a needle, or None when there is nothing to search for.

    Raises re.error when the needle is not a valid regular expression.
    """
    if not needle:
        return None
    flags = 0 if match_case else re.IGNORECASE
    # A literal needle is escaped, so the two modes differ only in that. The
    # offsets come from the original line: lowercasing a line first would
    # move them for the few characters whose lowercase form is longer.
    return re.compile(needle if use_regex else re.escape(needle), flags)


def _scan(pattern: re.Pattern, lines: list[str], indexes) -> list[Match]:
    matches = []
    for index in indexes:
        for found in pattern.finditer(lines[index]):
            matches.append(Match(index, found.start(), found.end()))
    return matches


def find_matches(
    lines: list[str],
    needle: str,
    match_case: bool = False,
    use_regex: bool = False,
) -> list[Match]:
    """Every match of needle in lines, in order.

    Raises re.error when the needle is not a valid regular expression.
    """
    pattern = compile_needle(needle, match_case, use_regex)
    if pattern is None:
        return []
    return _scan(pattern, lines, range(len(lines)))


class OutputBuffer:
    """Every line a run produced, plus the search state over those lines."""

    def __init__(self) -> None:
        self._lines: list[str] = []
        self._matches: list[Match] = []
        self._match_lines: list[int] = []
        self._position = -1
        self._needle = ""
        self._match_case = False
        self._use_regex = False
        self._hide_non_matching = False
        self._pattern: re.Pattern | None = None
        self._scanned = 0
        self._rows: list[tuple[int, str]] | None = None
        self._by_line: dict[int, list[Match]] | None = None

    def append_lines(self, lines: list[str]) -> None:
        """Add the lines produced since the last call."""
        first_new = len(self._lines)
        self._lines.extend(lines)
        if self._pattern is not None:
            # Only the new lines can hold new matches, so the rest is left alone.
            found = _scan(self._pattern, self._lines, range(first_new, len(self._lines)))
            if found:
                self._matches.extend(found)
                self._match_lines.extend(sorted({match.line_index for match in found}))
        self._scanned = len(self._lines)
        self._invalidate()

    def lines(self) -> list[str]:
        """Everything captured so far, whatever the filter."""
        return list(self._lines)

    def set_filter(
        self,
        needle: str,
        match_case: bool,
        use_regex: bool,
        hide_non_matching: bool,
    ) -> str | None:
        """Apply a search.

        Returns the pattern's error text and changes nothing when the pattern
        cannot be used, and None when the filter was applied.
        """
        try:
            pattern = compile_needle(needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        candidates = self._candidates(needle, match_case, use_regex)
        self._needle = needle
        self._match_case = match_case
        self._use_regex = use_regex
        self._hide_non_matching = hide_non_matching
        self._pattern = pattern
        self._position = -1
        if pattern is None:
            self._matches = []
            self._match_lines = []
        else:
            indexes = candidates if candidates is not None else range(len(self._lines))
            self._matches = _scan(pattern, self._lines, indexes)
            self._match_lines = sorted({match.line_index for match in self._matches})
        self._scanned = len(self._lines)
        self._invalidate()
        return None

    def visible_lines(self) -> list[str]:
        """The lines the pane shows: all of them, or only the matching ones."""
        return [text for _index, text in self.visible_rows()]

    def visible_rows(self) -> list[tuple[int, str]]:
        """(captured line index, text) for each visible row, in order.

        The list is rebuilt only when the lines or the search change; treat it
        as read-only.
        """
        if self._rows is None:
            if self._needle and self._hide_non_matching:
                self._rows = [(index, self._lines[index]) for index in self._match_lines]
            else:
                self._rows = list(enumerate(self._lines))
        return self._rows

    def visible_row(self, line_index: int) -> int | None:
        """The visible row a captured line sits on, or None when it is hidden."""
        if self._needle and self._hide_non_matching:
            position = bisect_left(self._match_lines, line_index)
            if position < len(self._match_lines) and self._match_lines[position] == line_index:
                return position
            return None
        if 0 <= line_index < len(self._lines):
            return line_index
        return None

    def matches(self) -> list[Match]:
        return list(self._matches)

    def match_count(self) -> int:
        return len(self._matches)

    def matches_by_line(self) -> dict[int, list[Match]]:
        """The matches grouped by the line they sit on, in line order."""
        if self._by_line is None:
            by_line: dict[int, list[Match]] = {}
            for match in self._matches:
                by_line.setdefault(match.line_index, []).append(match)
            self._by_line = by_line
        return self._by_line

    def current(self) -> Match | None:
        if 0 <= self._position < len(self._matches):
            return self._matches[self._position]
        return None

    def next_match(self) -> None:
        self._goto(1)

    def previous_match(self) -> None:
        self._goto(-1)

    def _goto(self, step: int) -> None:
        if not self._matches:
            return
        if self._position < 0:
            # Nothing is selected yet, so the first Next goes to the first
            # match and the first Previous goes to the last one.
            self._position = 0 if step > 0 else len(self._matches) - 1
        else:
            self._position = (self._position + step) % len(self._matches)

    def _candidates(
        self, needle: str, match_case: bool, use_regex: bool
    ) -> list[int] | None:
        """The lines worth scanning, or None when everything must be scanned.

        A line that matches a longer literal needle must contain the shorter
        one, so while the user keeps typing only the lines that already matched
        can produce a new match.
        """
        if (
            not needle
            or not self._needle
            or use_regex
            or self._use_regex
            or match_case != self._match_case
            or not needle.startswith(self._needle)
            or self._scanned != len(self._lines)
        ):
            return None
        return list(self._match_lines)

    def _invalidate(self) -> None:
        self._rows = None
        self._by_line = None
```

- [ ] **Step 5: Use the cached lookups when drawing**

In `soqlrunner/outputview.py`, replace the body of `rows`:

```python
    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size.

        The height is only known here, so the pane's own height is recorded
        for the scrolling methods, and following the tail is applied here.
        """
        self.height = height
        active = self.active
        visible = active.visible_rows()
        most = max(0, len(visible) - height)
        if self.follow:
            self.top = most
        self.top = min(max(self.top, 0), most)
        by_line = active.matches_by_line()
        current = active.current()
        rows = []
        for row in range(self.top, min(self.top + height, len(visible))):
            line_index, text = visible[row]
            rows.append(_line_fragments(text, by_line.get(line_index, []), current))
        return rows
```

and add the `active` property (Task 4 gives it a table to point at; for now it is the
raw buffer):

```python
    @property
    def active(self) -> OutputBuffer:
        """The buffer the pane is showing."""
        return self.buffer
```

In `soqlrunner/tui.py`, change the match count in `_search_line_text` to
`view.active.match_count()`.

- [ ] **Step 6: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 198 tests.

- [ ] **Step 7: Measure again and record both sets of numbers**

Run `tests/.tmp/bench_search.py` again. Expected: the growing-needle search and the
append drop by a large factor; the draw time drops too. Put both sets of numbers in
the report.

- [ ] **Step 8: Commit**

```powershell
git add soqlrunner/output.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_output.py
git commit -m "perf: stop rescanning the whole output on every search and draw"
```

---

### Task 4: the JSON table

**Files:**
- Create: `soqlrunner/jsontable.py`
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`
- Test: `tests/test_jsontable.py`, `tests/test_outputview.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputBuffer`, `OutputView` from Task 3.
- Produces: `table_lines(text: str) -> list[str] | None`; `OutputView.table: bool`,
  `OutputView.toggle_table()`, `OutputView.active` pointing at the table buffer when
  the table is on.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_jsontable.py`:

```python
"""The JSON table: which columns, which rows, and when there is no table."""

import unittest

from soqlrunner.jsontable import table_lines

SAMPLE = """
[
  {
    "attributes": {
      "type": "Opportunity",
      "url": "/services/data/v48.0/sobjects/Opportunity/0063k00000vxnbmBAD"
    },
    "Id": "0063k00000vxnbmBAD",
    "Name": "ISI - 12/31/2003 - TESTING Center, Inc."
  },
  {
    "attributes": {
      "type": "Opportunity",
      "url": "/services/data/v48.0/sobjects/Opportunity/0063k00000vxnbnBAD"
    },
    "Id": "0063k00000vxnbnBAD",
    "Name": "ISI - 10/27/2003 - TESTING Paper Inc"
  }
]
"""


class TableLinesTest(unittest.TestCase):
    def test_the_columns_are_the_top_level_scalar_fields(self):
        lines = table_lines(SAMPLE)

        self.assertEqual(lines[0].split(" | ")[0].strip(), "Id")
        self.assertEqual([name.strip() for name in lines[0].split("|")], ["Id", "Name"])
        self.assertNotIn("attributes", lines[0])

    def test_every_record_becomes_a_row(self):
        lines = table_lines(SAMPLE)

        self.assertEqual(len(lines), 4)
        self.assertIn("0063k00000vxnbmBAD", lines[2])
        self.assertIn("ISI - 10/27/2003 - TESTING Paper Inc", lines[3])

    def test_the_columns_line_up(self):
        lines = table_lines(SAMPLE)

        widths = {len(part) for part in lines[0].split(" | ")}
        self.assertEqual(len(widths), 1)

    def test_a_records_object_is_accepted(self):
        self.assertIsNotNone(table_lines('{"records": [{"Id": "1"}]}'))

    def test_text_that_is_not_json_has_no_table(self):
        self.assertIsNone(table_lines("one\ntwo\n"))

    def test_a_list_of_scalars_has_no_table(self):
        self.assertIsNone(table_lines("[1, 2, 3]"))

    def test_a_list_of_objects_with_only_nested_fields_has_no_table(self):
        self.assertIsNone(table_lines('[{"attributes": {"type": "x"}}]'))
```

Add to `tests/test_outputview.py`:

```python
    def test_the_table_shows_the_columns_and_the_rows(self):
        view = OutputView()
        view.append_lines(SAMPLE.strip().splitlines())

        view.toggle_table()

        self.assertTrue(view.table)
        self.assertIn("Id", view.active.lines()[0])
        self.assertEqual(view.active.lines()[1].count("-"), len(view.active.lines()[1]))

    def test_the_table_says_when_the_output_is_not_json(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.toggle_table()

        self.assertFalse(view.table)
        self.assertEqual(view.message, "not a JSON list of records")

    def test_toggling_twice_goes_back_to_the_text(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}]'])

        view.toggle_table()
        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIs(view.active, view.buffer)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_jsontable tests.test_outputview -v`

Expected: FAIL, with `ModuleNotFoundError: No module named 'soqlrunner.jsontable'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/jsontable.py`:

```python
"""Turn captured JSON into table lines.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import json


def table_lines(text: str) -> list[str] | None:
    """The table for a JSON list of objects, or None when text is not one.

    Columns are the top-level fields whose values are not objects or lists, in
    the order the first record lists them, so a Salesforce record's
    "attributes" block does not become a column. An object holding a "records"
    list is accepted as well.
    """
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if isinstance(data, dict):
        data = data.get("records")
    if not isinstance(data, list) or not data:
        return None
    records = [item for item in data if isinstance(item, dict)]
    if not records:
        return None
    columns: list[str] = []
    for record in records:
        for key, value in record.items():
            if key in columns or isinstance(value, (dict, list)):
                continue
            columns.append(key)
    if not columns:
        return None
    widths = {name: len(name) for name in columns}
    cells = []
    for record in records:
        row = []
        for name in columns:
            value = record.get(name, "")
            cell = "" if value is None else str(value)
            row.append(cell)
            widths[name] = max(widths[name], len(cell))
        cells.append(row)
    lines = [" | ".join(name.ljust(widths[name]) for name in columns)]
    lines.append("-+-".join("-" * widths[name] for name in columns))
    for row in cells:
        lines.append(" | ".join(cell.ljust(widths[name]) for cell, name in zip(row, columns)))
    return lines
```

- [ ] **Step 4: Give the view a table**

In `soqlrunner/outputview.py`, import the module and the buffer, add the state, the
`active` property, `toggle_table` and the rebuild:

```python
from .jsontable import table_lines
from .output import Match, OutputBuffer
```

```python
    def __init__(self, buffer: OutputBuffer | None = None) -> None:
        self.buffer = buffer if buffer is not None else OutputBuffer()
        self.table_buffer: OutputBuffer | None = None
        self.table = False
        ...

    @property
    def active(self) -> OutputBuffer:
        """The buffer the pane is showing: the table when it is on."""
        if self.table and self.table_buffer is not None:
            return self.table_buffer
        return self.buffer

    def append_lines(self, lines: list[str]) -> None:
        self.buffer.append_lines(lines)
        if self.table:
            self._rebuild_table()

    def toggle_table(self) -> None:
        """Switch between the captured text and a table built from it."""
        if self.table:
            self.table = False
            self.table_buffer = None
            self.apply_search(self.needle)
            return
        if not self._rebuild_table():
            self.message = "not a JSON list of records"

    def _rebuild_table(self) -> bool:
        """Rebuild the table from the captured text; False when there is none."""
        lines = table_lines("\n".join(self.buffer.lines()))
        if lines is None:
            self.table = False
            self.table_buffer = None
            self.apply_search(self.needle)
            return False
        self.table_buffer = OutputBuffer()
        self.table_buffer.append_lines(lines)
        self.table = True
        self.apply_search(self.needle)
        return True
```

and make `apply_search`, `scroll`, `scroll_page` and `_reveal_current` use
`self.active` instead of `self.buffer`. `save_to_file` keeps using `self.buffer`, so
Ctrl+S still saves the raw output.

- [ ] **Step 5: Bind F6 and show the state**

In `soqlrunner/tui.py`:

```python
        @bindings.add("f6", filter=output)
        def _table(event):
            self._output_view.toggle_table()
```

Add `[x] table` to the flags in `_search_line_text` and `F6 table` to
`_output_hint_text`.

- [ ] **Step 6: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 214 tests.

- [ ] **Step 7: Document it**

In `README.md`, in the output view key table, add:

```markdown
| F6 | turns a JSON list of records into a table, and back |
```

and a sentence under the table:

```markdown
The table shows one column per top-level field that is not an object or a
list, so a Salesforce record's `attributes` block is left out. Ctrl+S still
saves the raw output.
```

- [ ] **Step 8: Commit**

```powershell
git add soqlrunner/jsontable.py soqlrunner/outputview.py soqlrunner/tui.py tests/test_jsontable.py tests/test_outputview.py README.md
git commit -m "feat: add a JSON table view to the output"
```

---

### Task 5: final checks

**Files:**
- Modify: none expected.

- [ ] **Step 1: Run the tkinter scan**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0.

- [ ] **Step 2: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 3: Check the tree**

Run: `git status -sb`

Expected: nothing modified.

- [ ] **Step 4: Report to the caller**

Report the suite count, the before and after search timings, and that
`config/soql-runner.ini` was never touched.

---

### Task 6: follow-up, locate the JSON and scroll the table sideways

Asked after Task 5 shipped: "for the F6 table function, have it locate the start
of the JSON in the output first so that it does not try to decode other text.
also allow for side scrolling with left and right arrows in table mode."

**Files:**
- Modify: `soqlrunner/jsontable.py`
- Modify: `soqlrunner/output.py`
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`, the design spec
- Test: `tests/test_jsontable.py`, `tests/test_outputview.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `table_lines`, `OutputBuffer`, `OutputView` from Tasks 3 and 4.
- Produces: `_find_records(text) -> list | None`, `OutputBuffer.widest_line() -> int`,
  `OutputView.left`, `OutputView.width`, `OutputView.scroll_side(columns)`, and the
  `left` / `right` key bindings filtered on the table being on.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_jsontable.py`: text before the JSON, text after it, brackets in
the text before it, a `records` object after text, and output with no JSON at all.

Add `TableSideScrollTest` to `tests/test_outputview.py`: the table scrolls
sideways, stops at both edges, does not move in the text view, and resets when
the table is switched off.

Add to `tests/test_tui.py`: the arrows scroll the table sideways, and do not
scroll the text view.

- [ ] **Step 2: Locate the JSON**

In `soqlrunner/jsontable.py`, replace the single `json.loads` with `_find_records`:
try every `[` and `{` in order with `json.JSONDecoder().raw_decode`, skip a
decoded value whole, and take the first value that is a list holding at least
one object or a dict with a `records` list. Return None otherwise.

- [ ] **Step 3: Cache the widest line**

In `soqlrunner/output.py`, add `widest_line()`, computed once and dropped only
in `append_lines`.

- [ ] **Step 4: Scroll sideways**

In `soqlrunner/outputview.py`, add `left`, `width` and `scroll_side(columns)`,
which does nothing unless the table is on and clamps to `widest_line() - width`.
`rows()` records the width, clamps `left` and slices the styled fragments in
table mode; `left` resets when the table is rebuilt or switched off.

- [ ] **Step 5: Bind the arrows**

In `soqlrunner/tui.py`, add `SIDE_STEP = 8` and the `left` / `right` bindings,
filtered on `output` and on the table being on, and add
`left/right scroll sideways` to the flags line while the table is on.

- [ ] **Step 6: Document it**

Update the README key table and the table paragraph, and the design spec's
section 3, testing list and "Not in scope".

- [ ] **Step 7: Run the suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 225 tests.
