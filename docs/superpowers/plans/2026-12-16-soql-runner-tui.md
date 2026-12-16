# SOQL Runner TUI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the tkinter front end of SOQL Runner with a prompt_toolkit text user interface that fuzzy-filters the login list and the per-login query history, lands a query in the editor on Enter, runs on Ctrl+Enter (and F5), and shows the child's output full screen with a search line.

**Architecture:** The core that already works stays: `settings.py` reads the config, `scriptdef.py` expands a parameter template, `history.py` stores queries per login, `runner.py` starts the child and streams its output. New pure modules hold the new rules: `fuzzy.py` (subsequence match with a score), `output.py` (captured lines plus search state, no Tk), `outputview.py` (scroll position, following, search flags, save to file). `tui.py` draws and wires keys; `console_input.py` makes Ctrl+Enter visible on Windows; `desktop.py` opens a folder. `ui.py` and `dialogs.py` are deleted in Task 2, in the same task that takes the Tk window out of `output.py`, because keeping them alive would mean writing edits that are thrown away. Between Task 2 and Task 6 the tool has no front end: the suite stays green, but `python soql_runner.py` cannot start until Task 6. That is why `soql_runner.main` imports the interface inside the function.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `configparser`, `subprocess`, `re`, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-16-soql-runner-tui-design.md`

**Project root:** `C:/Users/Scott/.minimax/agents/coder/workspace/soql-runner/`. Every command in this plan runs from that folder.

## Global Constraints

- Python 3.12 with prompt_toolkit 3.0.53 is the target. Confirm with `python --version` and `python -c "import prompt_toolkit; print(prompt_toolkit.__version__)"` before starting.
- `requirements.txt` holds exactly `prompt_toolkit>=3.0.53,<4`. It is the only third-party dependency, in the application and in the tests.
- Every test file lives under `tests/`. Every temporary fixture directory lives under `tests/.tmp/`. Nothing is written to `%TEMP%`.
- Run the whole suite with `python -m unittest discover -s tests -t .` and one module with `python -m unittest tests.test_NAME -v`. Every task leaves the whole suite green.
- `configparser` is always created with `interpolation=None` and `optionxform = str`. A SOQL query containing `%` must load, and a login name must keep its case.
- A `[DEFAULT]` section in the config file is ignored, as it is today.
- The package is `soqlrunner`. The entry script is `soql_runner.py`. Never give a module the same name as the package.
- The child process runs with the script's own folder as its working directory, and its argument list is passed to `subprocess.Popen` as a list. Never build a shell command string.
- Parameter templates are expanded by replacing the literal text `{login}` and `{soql}` inside each token after tokenising. Never use `str.format` on a query.
- Files are written with `encoding="utf-8"`. History files are written with `newline="\n"`. Config and history files are read with `encoding="utf-8-sig"`.
- Source files, comments and docs are plain ASCII. No em dashes, no curly quotes, no arrows in prose.
- Do not pop a window in front of the user. Nothing in this plan opens a GUI.
- One conventional commit per task. Nothing is pushed until the whole plan is done; Scott asked for a single commit-and-push at the end.
- This environment refuses shell deletions (`rm`, `Remove-Item`). Use `git rm` for tracked files. If `git rm` is refused too, stop and report it instead of deleting another way.

---

## File Structure

| File | Responsibility | Task |
| --- | --- | --- |
| `soqlrunner/fuzzy.py` | Subsequence match with a score and match positions. | 1 |
| `soqlrunner/output.py` | `Match`, `find_matches`, and `OutputBuffer` (captured lines plus search state). The Tk window is removed. | 2 |
| `soqlrunner/settings.py` | Logins become plain names; the `Login` dataclass goes. | 3 |
| `config/soql-runner.ini` | Sample logins become `ABC-DEV-UAT` style names. | 3 |
| `soqlrunner/console_input.py` | Windows key input that can tell Ctrl+Enter from Enter. | 4 |
| `soqlrunner/outputview.py` | The output view: scroll position, following, search flags, save to file, row rendering. | 5 |
| `soqlrunner/tui.py` | The prompt_toolkit application: layout, focus flow, key bindings, run, drain. | 6 |
| `requirements.txt` | The prompt_toolkit pin. | 6 |
| `soqlrunner/desktop.py` | Open a folder in the file manager. | 7 |
| `soql_runner.py` | Entry point without tkinter; `main` imports the interface inside the function. | 2 |
| `soqlrunner/ui.py`, `soqlrunner/dialogs.py`, `tests/test_ui.py` | Deleted. | 2 |
| `README.md` | Rewritten for the TUI. | 8 |
| `tests/test_fuzzy.py` | Fuzzy matching rules. | 1 |
| `tests/test_output.py` | `find_matches` plus `OutputBuffer`. | 2 |
| `tests/test_settings.py` | Updated for plain login names. | 3 |
| `tests/test_console_input.py` | Synthetic key records. | 4 |
| `tests/test_outputview.py` | Output view state. | 5 |
| `tests/test_tui.py` | The application, driven headless. | 6 and 7 |
| `tests/test_entry.py` | Rewritten: no tkinter, no dialogs. | 2 |

---

### Task 1: Fuzzy matching module

**Files:**
- Create: `soqlrunner/fuzzy.py`
- Test: `tests/test_fuzzy.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `fuzzy.WORD_SEPARATORS: str`, the characters that start a word.
  - `fuzzy.FuzzyMatch(text: str, score: int, positions: tuple[int, ...])`, a frozen dataclass.
  - `fuzzy.fuzzy_match(needle: str, text: str) -> FuzzyMatch | None`
  - `fuzzy.fuzzy_filter(needle: str, items: Sequence[str]) -> list[FuzzyMatch]`, best first, stable on equal scores.

- [ ] **Step 1: Write the failing test**

Create `tests/test_fuzzy.py`:

```python
"""Tests for the fuzzy matching behind the two filter boxes."""

import unittest

from soqlrunner import fuzzy


class FuzzyMatchTest(unittest.TestCase):
    def test_a_subsequence_matches(self):
        match = fuzzy.fuzzy_match("adu", "ABC-DEV-UAT")

        self.assertIsNotNone(match)
        self.assertEqual(match.text, "ABC-DEV-UAT")

    def test_a_missing_character_does_not_match(self):
        self.assertIsNone(fuzzy.fuzzy_match("adz", "ABC-DEV-UAT"))

    def test_matching_ignores_case(self):
        self.assertIsNotNone(fuzzy.fuzzy_match("ABC", "abc-dev-uat"))

    def test_positions_index_the_original_text(self):
        match = fuzzy.fuzzy_match("adu", "ABC-DEV-UAT")

        self.assertEqual(match.positions, (0, 4, 8))

    def test_spaces_in_the_needle_are_skipped(self):
        match = fuzzy.fuzzy_match("sel acc", "SELECT Id, Name FROM Account")

        self.assertIsNotNone(match)
        # The space is dropped, so "acc" takes both c's from "Account".
        self.assertEqual(match.positions, (0, 1, 2, 21, 22, 23))

    def test_an_empty_needle_matches_everything(self):
        match = fuzzy.fuzzy_match("", "anything")

        self.assertEqual(match, fuzzy.FuzzyMatch("anything", 0, ()))

    def test_a_needle_of_only_spaces_matches_everything(self):
        match = fuzzy.fuzzy_match("   ", "anything")

        self.assertEqual(match.positions, ())

    def test_the_best_alignment_is_kept(self):
        match = fuzzy.fuzzy_match("ab", "xa-ab")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (3, 4))

    def test_a_tie_keeps_the_earliest_alignment(self):
        # "b-b abc" holds "bc" at (0, 6) and at (2, 6). Both score 23, so the
        # earlier one wins.
        match = fuzzy.fuzzy_match("bc", "b-b abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (0, 6))

    def test_a_character_whose_lower_case_is_longer_keeps_its_position(self):
        # The lower case of the first character is two characters long, so
        # lowercasing the whole text would move every position along.
        match = fuzzy.fuzzy_match("b", "\u0130abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (2,))

    def test_the_needle_can_hold_a_character_whose_lower_case_is_longer(self):
        match = fuzzy.fuzzy_match("\u0130", "\u0130abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (0,))


class PositionsContractTest(unittest.TestCase):
    """The positions always point at the characters that matched."""

    CASES = (
        ("adu", "ABC-DEV-UAT"),
        ("sel acc", "SELECT Id, Name FROM Account"),
        ("ab", "xa-ab"),
        ("dev", "xx-dev"),
        ("b", "xbx"),
        ("", "anything"),
    )

    def _match(self, needle, text):
        match = fuzzy.fuzzy_match(needle, text)
        self.assertIsNotNone(match)
        return match

    def test_one_position_for_every_needle_character(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)
                wanted = needle.replace(" ", "")

                self.assertEqual(len(match.positions), len(wanted))

    def test_the_positions_are_in_order(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)

                self.assertEqual(list(match.positions), sorted(match.positions))
                self.assertEqual(len(set(match.positions)), len(match.positions))

    def test_every_position_points_at_the_matching_character(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)
                wanted = needle.replace(" ", "")

                for char, index in zip(wanted, match.positions):
                    self.assertEqual(text[index].lower(), char.lower())


class FuzzyFilterTest(unittest.TestCase):
    def test_items_that_do_not_match_are_dropped(self):
        result = fuzzy.fuzzy_filter("zz", ["abc", "abd"])

        self.assertEqual(result, [])

    def test_an_empty_filter_keeps_every_item_in_order(self):
        result = fuzzy.fuzzy_filter("", ["b", "a"])

        self.assertEqual([match.text for match in result], ["b", "a"])

    def test_a_word_start_beats_a_mid_word_match(self):
        result = fuzzy.fuzzy_filter("dev", ["xdevx", "xx-dev"])

        self.assertEqual([match.text for match in result], ["xx-dev", "xdevx"])

    def test_a_consecutive_run_beats_a_scattered_match(self):
        result = fuzzy.fuzzy_filter("bc", ["xbxc", "abc"])

        self.assertEqual([match.text for match in result], ["abc", "xbxc"])

    def test_an_earlier_match_beats_a_later_one(self):
        result = fuzzy.fuzzy_filter("b", ["xxb", "xbx"])

        self.assertEqual([match.text for match in result], ["xbx", "xxb"])

    def test_a_shorter_text_beats_a_longer_one(self):
        result = fuzzy.fuzzy_filter("ab", ["ab-longer", "ab"])

        self.assertEqual([match.text for match in result], ["ab", "ab-longer"])

    def test_equal_scores_keep_the_input_order(self):
        result = fuzzy.fuzzy_filter("b", ["cb", "ab"])

        self.assertEqual([match.text for match in result], ["cb", "ab"])

    def test_a_word_start_alignment_beats_an_earlier_mid_word_one(self):
        result = fuzzy.fuzzy_filter("ab", ["xab", "xa-ab"])

        self.assertEqual([match.text for match in result], ["xa-ab", "xab"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_fuzzy -v`

Expected: FAIL, `ModuleNotFoundError: No module named 'soqlrunner.fuzzy'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/fuzzy.py`:

```python
"""Fuzzy matching for the login and history filter boxes.

An item matches when every character the user typed appears in it, in order,
ignoring case. The score puts the obvious choice first: matches at the start of
a word and runs of adjacent characters win, gaps and long items lose.

Every alignment of the needle inside the text is scored and the best one is
kept, so a match that starts a word beats the same characters found earlier
inside a word. When two alignments score the same, the one whose positions come
first in the text wins.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

# A match right after one of these characters starts a word.
WORD_SEPARATORS = "-_. /@,("

# The score table.
MATCH_POINTS = 10
WORD_START_POINTS = 15
ADJACENT_POINTS = 10


@dataclass(frozen=True)
class FuzzyMatch:
    """One item that matched, its score, and the positions that matched."""

    text: str
    score: int
    positions: tuple[int, ...]


def _wanted(needle: str) -> list[str]:
    """The needle as it is matched: one folded character per character.

    The characters are folded one by one, so a character whose lower case is
    longer than itself never shifts the positions in the text.
    """
    return [char.lower() for char in needle if char != " "]


def _folded(text: str) -> list[str]:
    """The text as it is matched: one folded character per character."""
    return [char.lower() for char in text]


def _starts_word(text: str, index: int) -> bool:
    """True when the character at index starts a word."""
    return index == 0 or text[index - 1] in WORD_SEPARATORS


def _score(positions: Sequence[int], text: str) -> int:
    """The score of one alignment of the needle inside the text."""
    score = MATCH_POINTS * len(positions)
    gaps = 0
    for order, index in enumerate(positions):
        if _starts_word(text, index):
            score += WORD_START_POINTS
        if order == 0:
            gaps += index
        else:
            previous = positions[order - 1]
            if index == previous + 1:
                score += ADJACENT_POINTS
            else:
                gaps += index - previous - 1
    score -= gaps + len(text)
    return score


def _best_alignment(wanted: list[str], text: str) -> tuple[int, ...] | None:
    """The highest scoring alignment of the needle inside the text.

    Every alignment is considered. One pass is made over the text for each
    character of the needle, and each pass keeps the best alignment that ends
    at every position of the text.

    Only two terms of the score depend on where a match sits: the points for a
    match at the start of a word, and the points for a match that follows the
    previous one. The unmatched characters before the last match depend only on
    where that last match sits, so the best alignment is the one with the most
    points minus the position of its last match.
    """
    length = len(text)
    folded = _folded(text)
    # points[index] holds the points of the best alignment ending at index.
    points: list[int | None] = [None] * length
    places: list[tuple[int, ...] | None] = [None] * length
    for index in range(length):
        if folded[index] == wanted[0]:
            points[index] = WORD_START_POINTS if _starts_word(text, index) else 0
            places[index] = (index,)
    for order in range(1, len(wanted)):
        next_points: list[int | None] = [None] * length
        next_places: list[tuple[int, ...] | None] = [None] * length
        # The best alignment that ends at least two characters back, so the
        # match after it does not follow the previous one.
        behind_points: int | None = None
        behind_places: tuple[int, ...] | None = None
        for index in range(length):
            if index > 1 and points[index - 2] is not None:
                if behind_points is None or points[index - 2] > behind_points:
                    behind_points = points[index - 2]
                    behind_places = places[index - 2]
                elif points[index - 2] == behind_points:
                    if places[index - 2] < behind_places:
                        behind_places = places[index - 2]
            if folded[index] != wanted[order]:
                continue
            best_points: int | None = None
            best_places: tuple[int, ...] | None = None
            if index > 0 and points[index - 1] is not None:
                best_points = points[index - 1] + ADJACENT_POINTS
                best_places = places[index - 1]
            if behind_points is not None:
                if best_points is None or behind_points > best_points:
                    best_points = behind_points
                    best_places = behind_places
                elif behind_points == best_points:
                    if behind_places < best_places:
                        best_places = behind_places
            if best_points is None:
                continue
            if _starts_word(text, index):
                best_points += WORD_START_POINTS
            next_points[index] = best_points
            next_places[index] = best_places + (index,)
        points, places = next_points, next_places
    best: tuple[int, ...] | None = None
    best_key: int | None = None
    for index in range(length):
        if points[index] is None:
            continue
        key = points[index] - index
        if best_key is None or key > best_key:
            best_key = key
            best = places[index]
        elif key == best_key and places[index] < best:
            best = places[index]
    return best


def fuzzy_match(needle: str, text: str) -> FuzzyMatch | None:
    """Match one item, or return None when it does not match."""
    wanted = _wanted(needle)
    if not wanted:
        return FuzzyMatch(text=text, score=0, positions=())
    positions = _best_alignment(wanted, text)
    if positions is None:
        return None
    return FuzzyMatch(text=text, score=_score(positions, text), positions=positions)


def fuzzy_filter(needle: str, items: Sequence[str]) -> list[FuzzyMatch]:
    """Every item that matches, best first. Equal scores keep the input order."""
    matches = []
    for item in items:
        found = fuzzy_match(needle, item)
        if found is not None:
            matches.append(found)
    matches.sort(key=lambda match: -match.score)
    return matches
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_fuzzy -v`

Expected: PASS, 22 tests.

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/fuzzy.py tests/test_fuzzy.py
git commit -m "feat: add fuzzy matching for the filter boxes"
```

---

### Task 2: Captured output, and the end of the tkinter layer

**Files:**
- Modify: `soqlrunner/output.py` (the whole file is replaced)
- Modify: `tests/test_output.py` (a new test class is appended)
- Delete: `soqlrunner/ui.py`
- Delete: `soqlrunner/dialogs.py`
- Delete: `tests/test_ui.py`
- Modify: `soql_runner.py` (the whole file is replaced)
- Modify: `tests/test_entry.py` (the whole file is replaced)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces:
  - `output.Match(line_index: int, start: int, end: int)`, unchanged.
  - `output.find_matches(lines: list[str], needle: str, match_case: bool = False, use_regex: bool = False) -> list[Match]`, unchanged.
  - `output.OutputBuffer` with `append_lines(lines)`, `lines()`, `set_filter(needle, match_case, use_regex, hide_non_matching) -> str | None`, `visible_lines()`, `visible_rows() -> list[tuple[int, str]]`, `visible_row(line_index) -> int | None`, `matches()`, `current() -> Match | None`, `next_match()`, `previous_match()`.
  - `soqlrunner/output.py` no longer imports tkinter, and nothing in the repository does.
  - `soql_runner.load_config(config_path, history_path, report) -> tuple[Settings | None, str]`, which re-reads on `"retry"` and returns `(None, "exit")` for any other answer.
  - `soql_runner.main(argv=None) -> int`, which loads the config, loads the history and runs the interface. It imports `soqlrunner.tui` inside the function, so the module imports cleanly before that module exists.
  - `soql_runner.build_parser() -> argparse.ArgumentParser`, unchanged.

- [ ] **Step 1: Write the failing test**

Append this class to `tests/test_output.py`, after the existing `FindMatchesTest` class, and change that file's first line to `"""Tests for the captured output and the search that runs over it."""`:

```python
class OutputBufferTest(unittest.TestCase):
    def test_lines_are_kept_in_order(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["one", "two"])
        buffer.append_lines(["three"])

        self.assertEqual(buffer.lines(), ["one", "two", "three"])

    def test_a_needle_finds_matches(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "BETA"])

        self.assertIsNone(buffer.set_filter("beta", False, False, False))

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in buffer.matches()],
            [(1, 0, 4), (2, 0, 4)],
        )

    def test_match_case_and_regex_are_honoured(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["Beta", "id=42"])

        buffer.set_filter("beta", True, False, False)
        self.assertEqual(buffer.matches(), [])

        buffer.set_filter(r"id=\d+", False, True, False)
        self.assertEqual([m.line_index for m in buffer.matches()], [1])

    def test_next_and_previous_wrap(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["a", "a", "a"])
        buffer.set_filter("a", False, False, False)

        buffer.next_match()
        self.assertEqual(buffer.current().line_index, 0)
        buffer.next_match()
        self.assertEqual(buffer.current().line_index, 1)
        buffer.previous_match()
        self.assertEqual(buffer.current().line_index, 0)
        buffer.previous_match()
        self.assertEqual(buffer.current().line_index, 2)

    def test_previous_without_a_current_goes_to_the_last(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["a", "a"])
        buffer.set_filter("a", False, False, False)

        buffer.previous_match()

        self.assertEqual(buffer.current().line_index, 1)

    def test_hide_non_matching_shows_only_matching_lines(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "gamma"])

        buffer.set_filter("beta", False, False, True)

        self.assertEqual(buffer.visible_lines(), ["beta"])

    def test_without_hiding_every_line_is_visible(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])

        buffer.set_filter("beta", False, False, False)

        self.assertEqual(buffer.visible_lines(), ["alpha", "beta"])

    def test_visible_row_maps_a_captured_line_to_its_row(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "gamma"])
        buffer.set_filter("beta", False, False, True)

        self.assertEqual(buffer.visible_row(1), 0)
        self.assertIsNone(buffer.visible_row(0))
        self.assertEqual(buffer.visible_rows(), [(1, "beta")])

    def test_an_invalid_pattern_keeps_the_previous_filter(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("beta", False, False, False)

        error = buffer.set_filter("[", False, True, False)

        self.assertIsNotNone(error)
        self.assertEqual([m.line_index for m in buffer.matches()], [1])
        self.assertEqual(buffer.visible_lines(), ["alpha", "beta"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_output -v`

Expected: FAIL, `AttributeError: module 'soqlrunner.output' has no attribute 'OutputBuffer'`.

- [ ] **Step 3: Replace the module**

Replace the whole of `soqlrunner/output.py` with:

```python
"""The captured output of a run, and the search that runs over it.

Nothing here knows about a terminal, so the rules can be tested without one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Match:
    """One hit: the line it sits on and the span of text that matched."""

    line_index: int
    start: int
    end: int


def find_matches(
    lines: list[str],
    needle: str,
    match_case: bool = False,
    use_regex: bool = False,
) -> list[Match]:
    """Every match of needle in lines, in order.

    Raises re.error when the needle is not a valid regular expression.
    """
    if not needle:
        return []
    flags = 0 if match_case else re.IGNORECASE
    # A literal needle is escaped, so the two modes differ only in that. The
    # offsets come from the original line: lowercasing a line first would
    # move them for the few characters whose lowercase form is longer.
    pattern = re.compile(needle if use_regex else re.escape(needle), flags)
    matches = []
    for index, line in enumerate(lines):
        for found in pattern.finditer(line):
            matches.append(Match(index, found.start(), found.end()))
    return matches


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

    def append_lines(self, lines: list[str]) -> None:
        """Add the lines produced since the last call."""
        self._lines.extend(lines)
        self._recompute()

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
            find_matches(self._lines, needle, match_case, use_regex)
        except re.error as exc:
            return str(exc)
        self._needle = needle
        self._match_case = match_case
        self._use_regex = use_regex
        self._hide_non_matching = hide_non_matching
        self._position = -1
        self._recompute()
        return None

    def visible_lines(self) -> list[str]:
        """The lines the pane shows: all of them, or only the matching ones."""
        return [text for _index, text in self.visible_rows()]

    def visible_rows(self) -> list[tuple[int, str]]:
        """(captured line index, text) for each visible row, in order."""
        if self._needle and self._hide_non_matching:
            return [(index, self._lines[index]) for index in self._match_lines]
        return list(enumerate(self._lines))

    def visible_row(self, line_index: int) -> int | None:
        """The visible row a captured line sits on, or None when it is hidden."""
        for row, (index, _text) in enumerate(self.visible_rows()):
            if index == line_index:
                return row
        return None

    def matches(self) -> list[Match]:
        return list(self._matches)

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

    def _recompute(self) -> None:
        self._matches = find_matches(
            self._lines, self._needle, self._match_case, self._use_regex
        )
        self._match_lines = sorted({match.line_index for match in self._matches})
        if self._position >= len(self._matches):
            self._position = -1
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_output -v`

Expected: PASS. The `find_matches` tests and the new `OutputBufferTest` both pass.

- [ ] **Step 5: Delete the tkinter layer**

`soqlrunner/ui.py` imports `OutputWindow` from `soqlrunner/output.py`, which no longer exists, and `soql_runner.py` imports `dialogs` and `ui`. All three files go now, in the same task, rather than being kept alive with edits that would be thrown away.

Run:

```powershell
git rm soqlrunner/ui.py soqlrunner/dialogs.py tests/test_ui.py
```

If the environment refuses `git rm`, stop and report it. Do not delete the files another way.

- [ ] **Step 6: Replace the entry point**

Replace the whole of `soql_runner.py` with:

```python
"""Run the SOQL Runner.

Usage:
    python soql_runner.py
    python soql_runner.py --config C:/work/soql-runner.ini
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from soqlrunner import settings as settings_module
from soqlrunner.history import History, HistoryError
from soqlrunner.settings import Settings


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(
        prog="soql_runner.py",
        description="Run a configured Python script with a login and a SOQL query.",
    )
    parser.add_argument(
        "--config", type=Path, default=None, help="path to the configuration file"
    )
    parser.add_argument(
        "--history", type=Path, default=None, help="path to the query history file"
    )
    return parser


def load_config(config_path: Path, history_path: Path, report) -> tuple[Settings | None, str]:
    """Load the config, asking what to do when it cannot be read.

    The report callback is given the path and the message and returns "retry"
    to read the file again, or anything else to give up.
    """
    while True:
        try:
            return settings_module.load_settings(config_path, history_path), ""
        except settings_module.ConfigError as exc:
            if report(exc.path, exc.message) == "retry":
                continue
            return None, "exit"


def main(argv: list[str] | None = None) -> int:
    """Start the tool. Returns the process exit code."""
    args = build_parser().parse_args(argv)

    # The interface is imported here, not at the top of the module, so that
    # importing this module does not pull in prompt_toolkit or touch a
    # terminal. It sits after the argument parsing so that --help prints the
    # usage and exits without the interface. It also means this module imports
    # before the interface exists, which is the case between this task and
    # Task 6.
    from soqlrunner.tui import Tui, ask_config_action

    config_path = args.config or settings_module.default_config_path()
    history_path = args.history or settings_module.default_history_path(config_path)

    config, _action = load_config(config_path, history_path, ask_config_action)
    if config is None:
        return 1

    store = History(history_path, config.history_limit)
    warning = ""
    try:
        store.load()
    except HistoryError as exc:
        warning = f"The history file could not be read, so history starts empty: {exc}"

    Tui(config, store, startup_message=warning).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 7: Replace the entry point tests**

Replace `tests/test_entry.py` with:

```python
"""Tests for the entry point, without starting the interface."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import soql_runner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


class LoadConfigTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def write_config(self, text: str, name: str = "soql-runner.ini") -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_returns_the_settings_when_the_file_is_readable(self):
        config = self.write_config("[logins]\na@b.com =\n")

        result, action = soql_runner.load_config(
            config, self.tmp / "query-history.ini", lambda path, message: "exit"
        )

        self.assertIsNotNone(result)
        self.assertEqual(action, "")

    def test_a_broken_config_is_reported_and_the_tool_exits(self):
        seen = []

        def report(path, message):
            seen.append((path, message))
            return "exit"

        result, action = soql_runner.load_config(
            self.tmp / "missing.ini", self.tmp / "query-history.ini", report
        )

        self.assertIsNone(result)
        self.assertEqual(action, "exit")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], self.tmp / "missing.ini")

    def test_a_retry_loads_the_config_again(self):
        config = self.tmp / "late.ini"
        calls = []

        def report(path, message):
            calls.append(path)
            if len(calls) == 1:
                config.write_text("[logins]\na@b.com =\n", encoding="utf-8")
                return "retry"
            return "exit"

        result, action = soql_runner.load_config(
            config, self.tmp / "query-history.ini", report
        )

        self.assertIsNotNone(result)
        self.assertEqual(len(calls), 1)

    def test_any_answer_other_than_retry_ends_the_tool(self):
        calls = []

        def report(path, message):
            calls.append(path)
            return "open"

        result, action = soql_runner.load_config(
            self.tmp / "missing.ini", self.tmp / "query-history.ini", report
        )

        self.assertIsNone(result)
        self.assertEqual(action, "exit")
        self.assertEqual(len(calls), 1)


class ArgumentTest(unittest.TestCase):
    def test_the_config_and_history_paths_can_be_given(self):
        args = soql_runner.build_parser().parse_args(
            ["--config", "C:/work/one.ini", "--history", "C:/work/two.ini"]
        )

        self.assertEqual(args.config, Path("C:/work/one.ini"))
        self.assertEqual(args.history, Path("C:/work/two.ini"))

    def test_the_paths_default_to_none(self):
        args = soql_runner.build_parser().parse_args([])

        self.assertIsNone(args.config)
        self.assertIsNone(args.history)


class HelpTest(unittest.TestCase):
    def test_help_prints_the_usage_without_the_interface(self):
        # The interface does not exist yet, so this also holds the argument
        # parsing ahead of the import of the interface.
        result = subprocess.run(
            [sys.executable, "-B", str(PROJECT_ROOT / "soql_runner.py"), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage:", result.stdout)


class NoTkinterTest(unittest.TestCase):
    def test_the_entry_point_does_not_import_tkinter(self):
        source = (PROJECT_ROOT / "soql_runner.py").read_text(encoding="utf-8")

        self.assertNotIn("tkinter", source)
```

- [ ] **Step 8: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK. No test imports tkinter any more.

- [ ] **Step 9: Commit**

```powershell
git add soqlrunner/output.py tests/test_output.py soql_runner.py tests/test_entry.py
git commit -m "refactor: drop the tkinter layer and make the output buffer pure"
```

---

### Task 3: Logins become plain names

**Files:**
- Modify: `soqlrunner/settings.py`
- Modify: `tests/test_settings.py`
- Modify: `config/soql-runner.ini`

**Interfaces:**
- Consumes: nothing.
- Produces: `settings.Settings.logins: tuple[str, ...]`, in file order, case preserved. `settings.Login` no longer exists. Everything else in `settings.py` is unchanged.

- [ ] **Step 1: Update the tests**

In `tests/test_settings.py`, make these changes.

Replace the body of `test_reads_logins_scripts_and_the_limit` with:

```python
    def test_reads_logins_scripts_and_the_limit(self):
        config = self.write_config(CONFIG)

        result = settings.load_settings(config)

        self.assertEqual(list(result.logins), ["Scott@Example.com", "ops@example.com"])
        self.assertEqual(len(result.scripts), 1)
        entry = result.scripts[0]
        self.assertEqual(entry.name, "export")
        self.assertEqual(entry.params, '--login {login} --soql "{soql}"')
        self.assertEqual(entry.description, "Export records")
        self.assertIsNone(entry.python)
        self.assertEqual(
            entry.resolved_path,
            (config.parent / "scripts" / "example_export.py").resolve(),
        )
        self.assertEqual(result.history_limit, 7)
```

Replace `test_login_key_case_is_preserved` with:

```python
    def test_login_key_case_is_preserved(self):
        config = self.write_config("[logins]\nScott@Example.com = x\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins[0], "Scott@Example.com")

    def test_a_value_after_the_login_name_is_ignored(self):
        config = self.write_config("[logins]\nABC-DEV-UAT = old description\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins, ("ABC-DEV-UAT",))
```

Replace `test_a_percent_sign_in_a_value_is_allowed` with:

```python
    def test_a_percent_sign_in_a_value_is_allowed(self):
        config = self.write_config(
            "[script:export]\npath = export.py\nparams = --where Name LIKE '%x%'\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(result.scripts[0].params, "--where Name LIKE '%x%'")
```

In `test_a_byte_order_mark_does_not_break_the_file`, change the assertion to:

```python
        self.assertEqual(result.logins[0], "a@b.com")
```

In `test_keys_in_a_default_section_are_not_logins`, change the assertion to:

```python
        self.assertEqual(list(result.logins), ["a@b.com"])
```

Replace `test_a_login_that_shadows_a_default_key_is_kept` with:

```python
    def test_a_login_that_shadows_a_default_key_is_kept(self):
        config = self.write_config(
            "[DEFAULT]\na@b.com = shared\n\n[logins]\na@b.com = mine\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(list(result.logins), ["a@b.com"])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_settings -v`

Expected: FAIL with `AssertionError`, because `load_settings` still returns `Login` objects and the new assertions compare them with plain strings.

- [ ] **Step 3: Change the module**

In `soqlrunner/settings.py`:

Delete the `Login` dataclass:

```python
@dataclass(frozen=True)
class Login:
    """One login name from the config, with an optional description."""

    name: str
    description: str
```

Change the `Settings` field:

```python
    logins: tuple[str, ...]
```

Replace `_read_logins` with:

```python
def _read_logins(parser: configparser.ConfigParser) -> tuple[str, ...]:
    """The login names, in the order the file lists them.

    Only the keys are used. A value left over from the old window's
    description is ignored, so an existing config keeps working.
    """
    if not parser.has_section("logins"):
        return ()
    return tuple(parser.options("logins"))
```

- [ ] **Step 4: Update the sample config**

Replace `config/soql-runner.ini` with:

```ini
; Sample configuration for the SOQL Runner.
;
; A script path is relative to the folder this file sits in, so the example
; below reaches the scripts folder next door.
;
; [logins] holds one username per line. The equals sign is required; anything
; after it is ignored.

[settings]
history_limit = 100

[logins]
ABC-DEV-UAT =
ABC-DEV-PROD =
DEF-PROD-UAT =

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_settings -v`

Expected: PASS.

- [ ] **Step 6: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK. `tests/test_ui.py` was deleted in Task 2, and the `tests/test_entry.py` written there does not read `Settings.logins`, so neither is affected.

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/settings.py tests/test_settings.py config/soql-runner.ini
git commit -m "feat: store logins as plain usernames"
```

---

### Task 4: Windows key input that can see Ctrl+Enter

**Files:**
- Create: `soqlrunner/console_input.py`
- Test: `tests/test_console_input.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `console_input.create_key_input() -> prompt_toolkit.input.Input`. On Windows with a console on stdin it returns a `ConsoleKeyInput`; otherwise prompt_toolkit's own default input.
  - `console_input.CtrlEnterReader` and `console_input.ConsoleKeyInput`, defined only when `sys.platform == "win32"`.
  - `console_input.KeyRecordRawMode`, defined only when `sys.platform == "win32"`. It is prompt_toolkit's `raw_mode` with `ENABLE_VIRTUAL_TERMINAL_INPUT` cleared for the duration of raw mode, and the console's original mode put back when raw mode ends.
  - `CtrlEnterReader._event_to_key_presses(ev)` returns `[KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]` for a key-down Enter with either Ctrl key held, and defers every other record to its base class.

- [ ] **Step 1: Write the failing test**

Create `tests/test_console_input.py`:

```python
"""Tests for the Windows key input that can see Ctrl+Enter."""

import sys
import unittest

if sys.platform == "win32":
    from prompt_toolkit.input import win32 as win32_input
    from prompt_toolkit.input.win32 import ConsoleInputReader
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.win32_types import KEY_EVENT_RECORD

    from soqlrunner.console_input import CtrlEnterReader, KeyRecordRawMode

VK_RETURN = 0x0D


def make_record(virtual_key=VK_RETURN, char="\r", control_state=0, key_down=True):
    """A console key record, built by hand so no console is needed."""
    record = KEY_EVENT_RECORD()
    record.KeyDown = 1 if key_down else 0
    record.RepeatCount = 1
    record.VirtualKeyCode = virtual_key
    record.VirtualScanCode = 0
    record.uChar.UnicodeChar = char
    record.ControlKeyState = control_state
    return record


@unittest.skipUnless(sys.platform == "win32", "Windows console input only")
class CtrlEnterReaderTest(unittest.TestCase):
    def setUp(self):
        # The reader is never attached to a console here, so it is built
        # without its constructor. _event_to_key_presses only reads class
        # attributes.
        self.reader = CtrlEnterReader.__new__(CtrlEnterReader)

    def keys_for(self, **kwargs):
        record = make_record(**kwargs)
        return CtrlEnterReader._event_to_key_presses(self.reader, record)

    def test_left_ctrl_enter_becomes_meta_enter(self):
        keys = self.keys_for(control_state=ConsoleInputReader.LEFT_CTRL_PRESSED)

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_right_ctrl_enter_becomes_meta_enter(self):
        keys = self.keys_for(control_state=ConsoleInputReader.RIGHT_CTRL_PRESSED)

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_a_carriage_return_with_ctrl_is_caught_too(self):
        keys = self.keys_for(
            char="\r", control_state=ConsoleInputReader.LEFT_CTRL_PRESSED
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_a_line_feed_with_ctrl_is_caught_too(self):
        keys = self.keys_for(
            char="\n", control_state=ConsoleInputReader.LEFT_CTRL_PRESSED
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_plain_enter_is_left_to_the_base_class(self):
        keys = self.keys_for()

        self.assertEqual([key.key for key in keys], [Keys.ControlM])

    def test_another_key_with_ctrl_is_left_to_the_base_class(self):
        keys = self.keys_for(
            virtual_key=0x41,
            char="a",
            control_state=ConsoleInputReader.LEFT_CTRL_PRESSED,
        )

        self.assertEqual([key.key for key in keys], ["a"])


@unittest.skipUnless(sys.platform == "win32", "Windows console input only")
class KeyRecordRawModeTest(unittest.TestCase):
    """The raw mode has to take the VT input flag off the console.

    The console turns key presses into VT sequences while that flag is on,
    and a VT sequence carries no modifier flags, so Ctrl+Enter would arrive
    as a plain Enter.
    """

    ENABLE_ECHO_INPUT = 0x0004
    ENABLE_LINE_INPUT = 0x0002
    ENABLE_PROCESSED_INPUT = 0x0001
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200

    def setUp(self):
        self.kernel32 = win32_input.windll.kernel32
        self._saved = {
            name: getattr(self.kernel32, name)
            for name in ("GetStdHandle", "GetConsoleMode", "SetConsoleMode")
        }
        self.addCleanup(self._restore)
        self.mode = 0
        self.modes = []

    def _restore(self):
        for name, function in self._saved.items():
            setattr(self.kernel32, name, function)

    def _patch_kernel(self, original_mode):
        """A console that remembers its mode, without a real console."""

        def get_std_handle(_which):
            return 0

        def get_console_mode(_handle, mode_ptr):
            mode_ptr[0] = self.mode
            return 1

        def set_console_mode(_handle, mode):
            self.mode = mode.value if hasattr(mode, "value") else int(mode)
            self.modes.append(self.mode)
            return 1

        self.mode = original_mode
        self.modes = []
        self.kernel32.GetStdHandle = get_std_handle
        self.kernel32.GetConsoleMode = get_console_mode
        self.kernel32.SetConsoleMode = set_console_mode

    def test_the_vt_input_flag_is_cleared_while_raw_mode_runs(self):
        original = (
            self.ENABLE_ECHO_INPUT
            | self.ENABLE_LINE_INPUT
            | self.ENABLE_PROCESSED_INPUT
            | self.ENABLE_VIRTUAL_TERMINAL_INPUT
        )
        self._patch_kernel(original)

        with KeyRecordRawMode():
            raw_mode = self.mode

        self.assertEqual(raw_mode & self.ENABLE_VIRTUAL_TERMINAL_INPUT, 0)
        self.assertEqual(
            raw_mode
            & (
                self.ENABLE_ECHO_INPUT
                | self.ENABLE_LINE_INPUT
                | self.ENABLE_PROCESSED_INPUT
            ),
            0,
        )
        self.assertEqual(self.mode, original)
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_console_input -v`

Expected: FAIL, `ModuleNotFoundError: No module named 'soqlrunner.console_input'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/console_input.py`:

```python
"""Key input that can tell Ctrl+Enter from Enter on Windows.

prompt_toolkit's Win32Input switches the console into VT100 input mode when it
can, and that reader yields only the character, so Ctrl+Enter arrives as a
plain Enter. Reading the console's key records instead keeps the modifier
flags, so this module forces that reader and turns Ctrl+Enter into the
Escape + ControlJ pair that prompt_toolkit calls meta-enter.

The reader is not enough on its own: the console also has to stop turning key
presses into VT sequences, because a sequence carries no modifier flags.
prompt_toolkit's raw_mode only ever sets ENABLE_VIRTUAL_TERMINAL_INPUT, it
never clears it, so a console that already had the flag on would hide
Ctrl+Enter behind a plain Enter. The raw mode here clears that flag for as
long as the interface runs, and the mode the console had is put back when it
stops.
"""

from __future__ import annotations

import sys

from prompt_toolkit.input import Input

if sys.platform == "win32":
    from ctypes import pointer, windll, wintypes

    from prompt_toolkit.input.win32 import (
        ConsoleInputReader,
        Win32Input,
        raw_mode,
    )
    from prompt_toolkit.key_binding.key_processor import KeyPress
    from prompt_toolkit.keys import Keys

    VK_RETURN = 0x0D
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200

    class CtrlEnterReader(ConsoleInputReader):
        """The key record reader, with Ctrl+Enter reported as meta-enter."""

        def _event_to_key_presses(self, ev):
            if (
                ev.KeyDown
                and ev.VirtualKeyCode == VK_RETURN
                and ev.ControlKeyState
                & (self.LEFT_CTRL_PRESSED | self.RIGHT_CTRL_PRESSED)
            ):
                return [KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]
            return super()._event_to_key_presses(ev)

    class KeyRecordRawMode(raw_mode):
        """raw_mode that clears ENABLE_VIRTUAL_TERMINAL_INPUT while it runs."""

        def _patch(self) -> None:
            super()._patch()
            # super() clears echo, line and processed input, but it leaves the
            # VT input flag as the console had it. Clear that flag as well, so
            # the console writes key records instead of VT sequences.
            mode = wintypes.DWORD()
            windll.kernel32.GetConsoleMode(self.handle, pointer(mode))
            windll.kernel32.SetConsoleMode(
                self.handle, mode.value & ~ENABLE_VIRTUAL_TERMINAL_INPUT
            )

    class ConsoleKeyInput(Win32Input):
        """Win32Input that always reads key records, never VT100 sequences."""

        def __init__(self, stdin=None) -> None:
            super().__init__(stdin)
            # The flag decides which reader raw_mode sets the console up for,
            # so it has to be false before the reader is swapped.
            self._use_virtual_terminal_input = False
            self.console_input_reader.close()
            self.console_input_reader = CtrlEnterReader()

        def raw_mode(self):
            # The key records only arrive while the console is not turning key
            # presses into VT sequences, so the flag is cleared here.
            return KeyRecordRawMode()


def create_key_input() -> Input:
    """Key input that can see Ctrl+Enter, or the default input elsewhere."""
    stdin = sys.stdin
    if sys.platform != "win32" or stdin is None or not stdin.isatty():
        from prompt_toolkit.input.defaults import create_input

        return create_input()
    return ConsoleKeyInput()
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_console_input -v`

Expected: PASS, 7 tests.

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/console_input.py tests/test_console_input.py
git commit -m "feat: read Windows key records so Ctrl+Enter is visible"
```

---

### Task 5: The output view

**Files:**
- Create: `soqlrunner/outputview.py`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `output.OutputBuffer` and `output.Match` from Task 2.
- Produces: `outputview.OutputView` with:
  - attributes `buffer: OutputBuffer`, `needle: str`, `match_case: bool`, `use_regex: bool`, `hide_non_matching: bool`, `top: int`, `follow: bool`, `height: int`, `error: str`, `message: str`
  - `append_lines(lines: list[str]) -> None`
  - `rows(height: int, width: int) -> list[StyleAndTextTuples]`
  - `apply_search(needle: str) -> None`
  - `toggle_match_case() -> None`, `toggle_regex() -> None`, `toggle_hide() -> None`
  - `next_match() -> None`, `previous_match() -> None`
  - `scroll(lines: int) -> None`, `scroll_page(direction: int) -> None`
  - `save_to_file(folder: Path) -> None`

- [ ] **Step 1: Write the failing test**

Create `tests/test_outputview.py`:

```python
"""Tests for the output view: scrolling, following, searching and saving."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.outputview import OutputView

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


def row_text(row):
    return "".join(text for _style, text in row)


class OutputViewTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def filled(self, count=10):
        view = OutputView()
        view.append_lines([f"line {index}" for index in range(count)])
        return view

    def test_the_pane_shows_the_tail_while_it_follows(self):
        view = self.filled()

        rows = view.rows(3, 40)

        self.assertEqual([row_text(row) for row in rows], ["line 7", "line 8", "line 9"])

    def test_scrolling_up_stops_following(self):
        view = self.filled()
        view.rows(3, 40)

        view.scroll(-2)

        self.assertFalse(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[0]), "line 5")

    def test_scrolling_back_to_the_bottom_follows_again(self):
        view = self.filled()
        view.rows(3, 40)
        view.scroll(-2)

        view.scroll(10)
        view.append_lines(["line 10"])

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[-1]), "line 10")

    def test_a_page_scroll_moves_by_the_pane_height(self):
        view = self.filled()
        view.rows(4, 40)

        view.scroll_page(-1)

        self.assertEqual(row_text(view.rows(4, 40)[0]), "line 2")

    def test_a_match_is_marked_and_the_current_match_is_reversed(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("beta")

        rows = view.rows(2, 40)
        self.assertIn(("class:match", "beta"), rows[1])

        view.next_match()
        rows = view.rows(2, 40)
        self.assertIn(("class:reverse", "beta"), rows[1])

    def test_next_match_scrolls_the_current_match_into_view(self):
        view = self.filled(20)
        view.apply_search("line 1")
        view.rows(3, 40)

        view.next_match()

        row = view.buffer.current().line_index
        self.assertGreaterEqual(row, view.top)
        self.assertLess(row, view.top + 3)

    def test_hide_non_matching_leaves_only_matching_lines(self):
        view = OutputView()
        view.append_lines(["alpha", "beta", "gamma"])
        view.toggle_hide()

        view.apply_search("beta")

        self.assertEqual([row_text(row) for row in view.rows(3, 40)], ["beta"])

    def test_an_invalid_pattern_is_reported_and_the_old_filter_stays(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("beta")
        view.toggle_regex()

        view.apply_search("[")

        self.assertTrue(view.error)
        self.assertEqual(
            [row_text(row) for row in view.rows(2, 40)], ["alpha", "beta"]
        )

    def test_saving_writes_every_captured_line(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("alpha")

        view.save_to_file(self.tmp)

        self.assertTrue(view.message.startswith("saved "))
        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "alpha\nbeta\n")

    def test_a_second_save_in_the_same_second_gets_a_suffix(self):
        view = OutputView()
        view.append_lines(["alpha"])

        view.save_to_file(self.tmp)
        view.save_to_file(self.tmp)

        names = sorted(path.name for path in self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(names), 2)
        # The suffixed name sorts before the plain one, because "-" comes
        # before ".".
        self.assertTrue(any(name.endswith("-1.txt") for name in names))

    def test_a_save_that_cannot_be_written_reports_the_error(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("x", encoding="utf-8")
        view = OutputView()
        view.append_lines(["alpha"])

        view.save_to_file(blocker)

        self.assertTrue(view.message.startswith("could not save"))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_outputview -v`

Expected: FAIL, `ModuleNotFoundError: No module named 'soqlrunner.outputview'`.

- [ ] **Step 3: Write the module**

Create `soqlrunner/outputview.py`:

```python
"""The output view: what the pane shows, where it is scrolled to, and the search.

This holds the state a person would call "where I am in the output". It knows
nothing about keys or widgets; tui.py wires those to the methods here.
"""

from __future__ import annotations

import time
from pathlib import Path

from prompt_toolkit.formatted_text import StyleAndTextTuples

from .output import Match, OutputBuffer


def _line_fragments(
    text: str, matches: list[Match], current: Match | None
) -> StyleAndTextTuples:
    """One output line, with its matches marked and the current one reversed."""
    spans = []
    for match in matches:
        style = "class:reverse" if match == current else "class:match"
        spans.append((match.start, match.end, style))
    spans.sort()
    fragments: StyleAndTextTuples = []
    position = 0
    for start, end, style in spans:
        if start < position:
            continue
        if start > position:
            fragments.append(("", text[position:start]))
        fragments.append((style, text[start:end]))
        position = end
    if position < len(text):
        fragments.append(("", text[position:]))
    return fragments


class OutputView:
    """The state of the full-screen output view."""

    def __init__(self, buffer: OutputBuffer | None = None) -> None:
        self.buffer = buffer if buffer is not None else OutputBuffer()
        self.needle = ""
        self.match_case = False
        self.use_regex = False
        self.hide_non_matching = False
        self.top = 0
        self.follow = True
        self.height = 1
        self.error = ""
        self.message = ""

    def append_lines(self, lines: list[str]) -> None:
        self.buffer.append_lines(lines)

    def rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        """The rows to draw for a pane of this size.

        The height is only known here, so the pane's own height is recorded
        for the scrolling methods, and following the tail is applied here.
        """
        self.height = height
        visible = self.buffer.visible_rows()
        most = max(0, len(visible) - height)
        if self.follow:
            self.top = most
        self.top = min(max(self.top, 0), most)
        by_line: dict[int, list[Match]] = {}
        for match in self.buffer.matches():
            by_line.setdefault(match.line_index, []).append(match)
        current = self.buffer.current()
        rows = []
        for row in range(self.top, min(self.top + height, len(visible))):
            line_index, text = visible[row]
            rows.append(_line_fragments(text, by_line.get(line_index, []), current))
        return rows

    def apply_search(self, needle: str) -> None:
        """Run the search for this needle with the current flags."""
        self.needle = needle
        error = self.buffer.set_filter(
            needle, self.match_case, self.use_regex, self.hide_non_matching
        )
        self.error = error or ""
        self.message = ""
        self.top = 0
        # An empty search shows the tail again; a search holds the pane at the
        # first match.
        self.follow = not needle

    def toggle_match_case(self) -> None:
        self.match_case = not self.match_case
        self.apply_search(self.needle)

    def toggle_regex(self) -> None:
        self.use_regex = not self.use_regex
        self.apply_search(self.needle)

    def toggle_hide(self) -> None:
        self.hide_non_matching = not self.hide_non_matching
        self.apply_search(self.needle)

    def next_match(self) -> None:
        self.buffer.next_match()
        self._reveal_current()

    def previous_match(self) -> None:
        self.buffer.previous_match()
        self._reveal_current()

    def scroll(self, lines: int) -> None:
        """Scroll by a number of lines. At the bottom the pane follows again."""
        most = max(0, len(self.buffer.visible_rows()) - max(1, self.height))
        self.top = min(max(self.top + lines, 0), most)
        self.follow = self.top >= most

    def scroll_page(self, direction: int) -> None:
        self.scroll(direction * max(1, self.height))

    def save_to_file(self, folder: Path) -> None:
        """Write every captured line into folder and say what happened."""
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = Path(folder) / f"soql-output-{stamp}.txt"
        counter = 1
        while path.exists():
            path = Path(folder) / f"soql-output-{stamp}-{counter}.txt"
            counter += 1
        try:
            with path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write("\n".join(self.buffer.lines()) + "\n")
        except OSError as exc:
            self.message = f"could not save: {exc}"
            return
        self.message = f"saved {path}"

    def _reveal_current(self) -> None:
        current = self.buffer.current()
        if current is None:
            return
        row = self.buffer.visible_row(current.line_index)
        if row is None:
            return
        self.follow = False
        height = max(1, self.height)
        if row < self.top:
            self.top = row
        elif row >= self.top + height:
            self.top = row - height + 1
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_outputview -v`

Expected: PASS, 11 tests.

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/outputview.py tests/test_outputview.py
git commit -m "feat: add the output view state and rendering"
```

---

### Task 6: The text user interface

**Files:**
- Create: `soqlrunner/tui.py`
- Create: `requirements.txt`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `fuzzy.fuzzy_filter` and `fuzzy.FuzzyMatch` (Task 1), `output.OutputBuffer` through `outputview.OutputView` (Tasks 2 and 5), `console_input.create_key_input` (Task 4), and the existing `settings.Settings`, `history.History`, `runner.ScriptRunner`, `scriptdef.build_argv`, `scriptdef.describe_command`.
- Produces:
  - `tui.SlicedLines(rows: Callable[[int, int], list[StyleAndTextTuples]])` , a `UIControl`.
  - `tui.Tui(settings, history, runner_factory=ScriptRunner, startup_message="", input=None, output=None)`.
  - `Tui` attributes: `app`, `login_filter`, `history_filter`, `editor`, `search_field`.
  - `Tui` read-only properties: `selected_login`, `login_matches`, `login_index`, `history_matches`, `history_index`, `view` (`"main"` or `"output"`), `message`, `output_view`, `runner`.
  - `Tui` methods: `run_query()`, `stop_run()`, `quit()`, `run()`.

- [ ] **Step 1: Write the failing test**

Create `tests/test_tui.py`:

```python
"""Tests for the text user interface, driven headless.

A real prompt_toolkit Application runs against a pipe input and a dummy output,
so no terminal is touched and no window appears. Keys are sent in stages with
a pause between them, which gives the application and its background tasks time
to act.
"""

import asyncio
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from prompt_toolkit.input.defaults import create_pipe_input
from prompt_toolkit.output.base import DummyOutput

from soqlrunner.history import History
from soqlrunner.runner import RunResult
from soqlrunner.settings import ScriptEntry, Settings
from soqlrunner.tui import Tui

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"
PAUSE = 0.2

ENTER = "\r"
CTRL_ENTER = "\x1b\n"
ESCAPE = "\x1b"
UP = "\x1b[A"
DOWN = "\x1b[B"
F2 = "\x1bOQ"
F4 = "\x1bOS"
F5 = "\x1b[15~"
CTRL_Q = "\x11"
CTRL_S = "\x13"

_EOF = object()


class FakeRunner:
    """A ScriptRunner stand-in that hands its lines over in one go."""

    def __init__(self, lines=("one", "two"), exit_code=0, blocking=False):
        self.lines = list(lines)
        self.exit_code = exit_code
        self.blocking = blocking
        self.calls = []
        self.stop_calls = 0
        self.is_running = False
        self.finished = False
        self.result = None
        self._pending = None
        self._stopped = False

    def start(self, argv, cwd):
        self.calls.append((list(argv), Path(cwd)))
        self.is_running = True
        self._pending = list(self.lines) + [_EOF]

    def read_lines(self):
        if self._pending is None or (self.blocking and not self._stopped):
            return []
        out = []
        while self._pending:
            item = self._pending.pop(0)
            if item is _EOF:
                self.finished = True
                self.is_running = False
                self.result = RunResult(
                    exit_code=self.exit_code,
                    duration_seconds=0.1,
                    command=tuple(self.calls[-1][0]),
                )
                break
            out.append(item)
        return out

    def stop(self):
        self.stop_calls += 1
        self._stopped = True
        self.is_running = False


class HangingRunner(FakeRunner):
    """A child that never ends, even when it is stopped.

    `blocking=True` keeps `read_lines()` empty until the fake is stopped, and
    the `stop()` below deliberately does not stop it, so the run stays open
    for the whole test.
    """

    def __init__(self):
        super().__init__(blocking=True)

    def stop(self):
        self.stop_calls += 1


def make_settings(folder, logins=("ABC-DEV-UAT", "ABC-DEV-PROD", "DEF-PROD-UAT")):
    script_path = folder / "export.py"
    script_path.write_text("print('hello')\n", encoding="utf-8")
    script = ScriptEntry(
        name="export",
        path="export.py",
        params='--login {login} --soql "{soql}"',
        description="Example script",
        python=None,
        resolved_path=script_path,
    )
    return Settings(
        config_path=folder / "soql-runner.ini",
        history_path=folder / "query-history.ini",
        logins=tuple(logins),
        scripts=(script,),
        history_limit=100,
    )


class TuiTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)
        self.runners = []

    def factory(self, runner_class=FakeRunner):
        def make():
            runner = runner_class()
            self.runners.append(runner)
            return runner

        return make

    def history_with(self, settings, login, *queries):
        history = History(settings.history_path, settings.history_limit)
        for query in queries:
            history.add(login, query)
        return history

    async def drive(
        self,
        chunks,
        settings=None,
        history=None,
        runner_factory=None,
        startup_message="",
    ):
        settings = settings if settings is not None else make_settings(self.tmp)
        history = history if history is not None else History(
            settings.history_path, settings.history_limit
        )
        factory = runner_factory if runner_factory is not None else self.factory()
        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                runner_factory=factory,
                startup_message=startup_message,
                input=pipe_input,
                output=DummyOutput(),
            )
            task = asyncio.create_task(tui.app.run_async())
            try:
                for chunk in chunks:
                    pipe_input.send_text(chunk)
                    await asyncio.sleep(PAUSE)
                await asyncio.sleep(PAUSE)
            finally:
                if tui.app.future is not None and not tui.app.future.done():
                    tui.app.exit()
                await task
        return tui


class MainScreenTest(TuiTestCase):
    async def test_the_startup_message_reaches_the_status_line(self):
        settings = make_settings(self.tmp)

        tui = await self.drive(
            [], settings=settings, startup_message="the history file could not be read"
        )

        self.assertEqual(tui.message, "the history file could not be read")

    async def test_typing_in_the_login_filter_clears_the_startup_message(self):
        settings = make_settings(self.tmp)

        tui = await self.drive(
            ["abc"],
            settings=settings,
            startup_message="the history file could not be read",
        )

        self.assertEqual(tui.message, "")

    async def test_focus_starts_in_the_login_filter(self):
        tui = await self.drive([])

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_typing_filters_the_login_list_and_ranks_the_best_first(self):
        tui = await self.drive(["de"])

        self.assertEqual(
            [match.text for match in tui.login_matches],
            ["DEF-PROD-UAT", "ABC-DEV-UAT", "ABC-DEV-PROD"],
        )
        self.assertEqual(tui.login_index, 0)

    async def test_typing_something_that_matches_nothing_empties_the_list(self):
        tui = await self.drive(["zzz"])

        self.assertEqual(tui.login_matches, [])

    async def test_up_and_down_move_the_highlight_and_stop_at_the_ends(self):
        tui = await self.drive([DOWN, DOWN, DOWN, UP])

        self.assertEqual(tui.login_index, 1)

    async def test_up_at_the_top_stays_at_the_top(self):
        tui = await self.drive([UP])

        self.assertEqual(tui.login_index, 0)

    async def test_enter_on_a_login_loads_its_queries_newest_first(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.selected_login, "ABC-DEV-UAT")
        self.assertEqual(
            [match.text for match in tui.history_matches],
            ["SELECT Name FROM Contact", "SELECT Id FROM Account"],
        )
        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))

    async def test_enter_with_no_match_says_so_and_stays(self):
        tui = await self.drive(["zzz", ENTER])

        self.assertEqual(tui.message, "no login matches")
        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_enter_in_history_before_a_login_says_pick_one(self):
        tui = await self.drive([])

        # Nothing has focus in the history box yet, so drive the key through
        # the same path the application uses once a login is chosen and then
        # cleared: this checks the guard on the history box itself.
        tui._select_history()

        self.assertEqual(tui.message, "pick a login first")

    async def test_enter_on_a_history_row_fills_the_editor(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER, ENTER], settings=settings, history=history)

        self.assertEqual(tui.editor.text, "SELECT Id")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_enter_in_the_editor_adds_a_line(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, "abc", ENTER, "def"], settings=settings, history=history
        )

        self.assertEqual(tui.editor.text, "SELECT Idabc\ndef")

    async def test_esc_walks_focus_up_and_clears_the_top_filter(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            ["abc", ENTER, ENTER, ESCAPE, ESCAPE, ESCAPE],
            settings=settings,
            history=history,
        )

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.login_filter.text, "")
        self.assertEqual(len(tui.login_matches), 3)


class RunTest(TuiTestCase):
    async def test_ctrl_enter_runs_the_script(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertEqual(len(self.runners), 1)
        argv, cwd = self.runners[0].calls[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(settings.scripts[0].resolved_path))
        self.assertEqual(
            argv[2:], ["--login", "ABC-DEV-UAT", "--soql", "SELECT Id FROM Account"]
        )
        self.assertEqual(cwd, settings.scripts[0].resolved_path.parent)
        self.assertEqual(tui.view, "output")

    async def test_f5_runs_the_script_too(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive([ENTER, ENTER, F5], settings=settings, history=history)

        self.assertEqual(len(self.runners), 1)

    async def test_the_run_saves_the_query_in_the_history(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, " FROM Account", CTRL_ENTER],
            settings=settings,
            history=history,
        )

        saved = History(settings.history_path)
        saved.load()

        self.assertIn("SELECT Id FROM Account", saved.queries("ABC-DEV-UAT"))
        self.assertTrue(settings.history_path.is_file())

    async def test_a_blank_query_does_not_run(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", " ")

        tui = await self.drive([ENTER, ENTER, F5], settings=settings, history=history)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.message, "Enter a SOQL query first.")

    async def test_the_output_view_shows_the_streamed_lines(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertEqual(tui.output_view.buffer.lines(), ["one", "two"])

    async def test_a_second_run_is_refused_until_the_first_is_drained(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, ESCAPE, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(HangingRunner),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.message, "A run is already in progress.")

    async def test_ctrl_q_exits_and_stops_a_running_child(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, CTRL_Q],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(blocking=True)),
        )

        self.assertEqual(self.runners[0].stop_calls, 1)


class OutputViewKeysTest(TuiTestCase):
    async def run_and_then(self, chunks, runner_factory=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=runner_factory,
        )

    async def test_typing_in_the_search_line_searches(self):
        tui = await self.run_and_then(["one"])

        self.assertEqual(len(tui.output_view.buffer.matches()), 1)
        self.assertEqual(tui.output_view.error, "")

    async def test_enter_moves_to_the_next_match(self):
        tui = await self.run_and_then(["o", ENTER, ENTER])

        self.assertEqual(tui.output_view.buffer.current().line_index, 1)

    async def test_f4_hides_the_non_matching_lines(self):
        tui = await self.run_and_then(["one", F4])

        self.assertEqual(tui.output_view.buffer.visible_lines(), ["one"])

    async def test_f2_toggles_match_case(self):
        tui = await self.run_and_then(["ONE", F2])

        self.assertTrue(tui.output_view.match_case)
        self.assertEqual(tui.output_view.buffer.matches(), [])

    async def test_ctrl_s_saves_the_output_next_to_the_config(self):
        tui = await self.run_and_then([CTRL_S])

        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "one\ntwo\n")
        self.assertTrue(tui.output_view.message.startswith("saved "))

    async def test_esc_leaves_the_view_and_stops_a_running_child(self):
        tui = await self.run_and_then(
            [ESCAPE], runner_factory=self.factory(lambda: FakeRunner(blocking=True))
        )

        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners[0].stop_calls, 1)
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui -v`

Expected: FAIL, `ModuleNotFoundError: No module named 'soqlrunner.tui'`.

- [ ] **Step 3: Add the dependency file**

Create `requirements.txt`:

```text
prompt_toolkit>=3.0.53,<4
```

- [ ] **Step 4: Write the module**

Create `soqlrunner/tui.py`:

```python
"""The terminal user interface: three boxes on one screen, and the output view.

The rules that can be wrong live in other modules. This one draws, keeps the
focus where the user left it, and turns keys into calls on those modules.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.containers import ConditionalContainer
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.styles import Style
from prompt_toolkit.widgets import TextArea

from .console_input import create_key_input
from .fuzzy import FuzzyMatch, fuzzy_filter
from .history import History
from .outputview import OutputView
from .runner import ScriptRunner
from .scriptdef import build_argv, describe_command
from .settings import ScriptEntry, Settings

LOGIN_ROWS = 8
HISTORY_ROWS = 10
# A lone Esc is a prefix of the Ctrl+Enter sequence, so it waits this long
# before it is treated as Esc. The two keys of Ctrl+Enter arrive together.
KEY_TIMEOUT = 0.05
POLL_SECONDS = 0.05
STOP_WAIT_SECONDS = 5

STYLE = Style.from_dict({"match": "bold underline", "reverse": "reverse"})


class SlicedLines(UIControl):
    """Draws the rows a callable builds for the height and width it is given."""

    def __init__(self, rows: Callable[[int, int], list[StyleAndTextTuples]]) -> None:
        self._rows = rows

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(height, width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )


def _clip(text: str, width: int) -> str:
    """A row no wider than the pane, with an ellipsis when it was cut."""
    if width <= 3 or len(text) <= width:
        return text
    return text[: width - 3] + "..."


def _slice_start(count: int, index: int, height: int) -> int:
    """The first row to draw so the highlighted row is inside the slice."""
    if count <= height:
        return 0
    return max(0, min(index - height + 1, count - height))


class Tui:
    """The whole application."""

    def __init__(
        self,
        settings: Settings,
        history: History,
        runner_factory: Callable[[], ScriptRunner] = ScriptRunner,
        startup_message: str = "",
        input=None,
        output=None,
    ) -> None:
        self.settings = settings
        self.history = history
        self._runner_factory = runner_factory
        self._runner: ScriptRunner | None = None
        self._stop_thread: threading.Thread | None = None
        self._draining = False
        self._stopping = False

        self._view = "main"
        self._login: str | None = None
        self._script_index = 0
        self._login_matches: list[FuzzyMatch] = []
        self._login_index = 0
        self._history_items: list[str] = []
        self._history_matches: list[FuzzyMatch] = []
        self._history_index = 0
        self._message = startup_message
        self._status = ""
        self._last_result = ""
        self._output_view = OutputView()

        self.login_filter = TextArea(multiline=False, prompt=" Login    ")
        self.history_filter = TextArea(multiline=False, prompt=self._history_prompt)
        self.editor = TextArea(
            multiline=True, wrap_lines=True, height=Dimension(min=3, weight=6)
        )
        self.search_field = TextArea(multiline=False, prompt=" Find: ")

        self.login_filter.buffer.on_text_changed += self._on_login_filter_changed
        self.history_filter.buffer.on_text_changed += self._on_history_filter_changed
        self.editor.buffer.on_text_changed += self._on_editor_changed
        self.search_field.buffer.on_text_changed += self._on_search_changed

        main = HSplit(
            [
                Window(FormattedTextControl(self._title_text), height=1),
                self.login_filter,
                Window(
                    SlicedLines(self._login_rows),
                    height=Dimension(min=1, max=LOGIN_ROWS),
                ),
                self.history_filter,
                Window(
                    SlicedLines(self._history_rows),
                    height=Dimension(min=1, max=HISTORY_ROWS),
                ),
                Window(FormattedTextControl(lambda: [("", " SOQL")]), height=1),
                self.editor,
                Window(FormattedTextControl(self._status_text), height=1),
                Window(FormattedTextControl(self._hint_text), height=1),
            ]
        )
        output_view = HSplit(
            [
                Window(FormattedTextControl(self._output_title_text), height=1),
                Window(SlicedLines(self._output_rows)),
                self.search_field,
                Window(FormattedTextControl(self._search_line_text), height=1),
                Window(FormattedTextControl(self._output_hint_text), height=1),
            ]
        )
        root = HSplit(
            [
                ConditionalContainer(main, filter=Condition(lambda: self._view == "main")),
                ConditionalContainer(
                    output_view, filter=Condition(lambda: self._view == "output")
                ),
            ]
        )

        self.app = Application(
            layout=Layout(root, focused_element=self.login_filter),
            key_bindings=self._build_key_bindings(),
            style=STYLE,
            full_screen=True,
            mouse_support=False,
            enable_page_navigation_bindings=False,
            input=input if input is not None else create_key_input(),
            output=output,
        )
        self.app.timeoutlen = KEY_TIMEOUT
        # The input parser holds a lone Esc back as well, because it could be
        # the start of an escape sequence, so it needs the same short wait.
        self.app.ttimeoutlen = KEY_TIMEOUT

        self._on_login_filter_changed(self.login_filter.buffer)
        # The first filter pass clears the message, so the startup message is
        # set after it, to reach the user.
        self._message = startup_message
        missing = []
        if not settings.logins:
            missing.append("no logins are configured")
        if not settings.scripts:
            missing.append("no scripts are configured")
        if missing:
            self._message = (
                f"Warning: {' and '.join(missing)} in {settings.config_path}."
            )
        self._refresh_status()

    # -- read-only state ---------------------------------------------------

    @property
    def selected_login(self) -> str | None:
        return self._login

    @property
    def login_matches(self) -> list[FuzzyMatch]:
        return list(self._login_matches)

    @property
    def login_index(self) -> int:
        return self._login_index

    @property
    def history_matches(self) -> list[FuzzyMatch]:
        return list(self._history_matches)

    @property
    def history_index(self) -> int:
        return self._history_index

    @property
    def view(self) -> str:
        return self._view

    @property
    def message(self) -> str:
        return self._message

    @property
    def output_view(self) -> OutputView:
        return self._output_view

    @property
    def runner(self) -> ScriptRunner | None:
        return self._runner

    # -- what the widgets show ---------------------------------------------

    def _title_text(self) -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [("", " SOQL Runner")]
        if len(self.settings.scripts) > 1:
            script = self.settings.scripts[self._script_index]
            label = f"{script.name}: {script.description}" if script.description else script.name
            parts.append(("", f"    script: {label}"))
        return parts

    def _history_prompt(self) -> StyleAndTextTuples:
        if self._login is None:
            return [("", " History  (pick a login)  ")]
        return [("", f" History  ({self._login}, {len(self._history_items)} saved)  ")]

    def _status_text(self) -> StyleAndTextTuples:
        return [("", " " + (self._message or self._status))]

    def _hint_text(self) -> StyleAndTextTuples:
        hints = ["Enter select / down", "Esc up", "Ctrl+Enter run", "F5 run"]
        if len(self.settings.scripts) > 1:
            hints.append("F2 next script")
        hints.append("Ctrl+Q quit")
        return [("", " " + "   ".join(hints))]

    def _output_title_text(self) -> StyleAndTextTuples:
        title = f" Output - {self._login or ''}"
        if self._runner is not None and self._runner.is_running:
            title += "    running"
        elif self._last_result:
            title += f"    {self._last_result}"
        return [("", title)]

    def _search_line_text(self) -> StyleAndTextTuples:
        view = self._output_view
        flags = [
            f"[{'x' if view.match_case else ' '}] case",
            f"[{'x' if view.use_regex else ' '}] regex",
            f"[{'x' if view.hide_non_matching else ' '}] hide",
        ]
        parts = "   ".join(flags) + f"   {len(view.buffer.matches())} matches"
        note = view.error or view.message
        if note:
            parts += f"   {note}"
        return [("", " " + parts)]

    def _output_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "",
                " Enter next   Shift+Tab previous   F2 case   F3 regex   "
                "F4 hide   Ctrl+S save   Ctrl+X stop   Esc back",
            )
        ]

    def _login_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._match_rows(self._login_matches, self._login_index, height, width)

    def _history_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._match_rows(
            self._history_matches, self._history_index, height, width
        )

    def _output_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._output_view.rows(height, width)

    def _match_rows(
        self, matches: list[FuzzyMatch], index: int, height: int, width: int
    ) -> list[StyleAndTextTuples]:
        if not matches:
            return [[("", "   (no match)")]]
        start = _slice_start(len(matches), index, height)
        rows = []
        for offset, match in enumerate(matches[start : start + height]):
            rows.append(self._match_row(match, start + offset == index, width))
        return rows

    def _match_row(
        self, match: FuzzyMatch, selected: bool, width: int
    ) -> StyleAndTextTuples:
        text = _clip(match.text, max(1, width - 2))
        marked = set(match.positions)
        fragments: StyleAndTextTuples = [
            ("class:reverse" if selected else "", "> " if selected else "  ")
        ]
        for position, char in enumerate(text):
            fragments.append(("class:match" if position in marked else "", char))
        return fragments

    # -- what the buffers do when their text changes ------------------------

    def _on_login_filter_changed(self, _buffer) -> None:
        self._login_matches = fuzzy_filter(self.login_filter.text, self.settings.logins)
        self._login_index = 0
        self._message = ""

    def _on_history_filter_changed(self, _buffer) -> None:
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0
        self._message = ""

    def _on_editor_changed(self, _buffer) -> None:
        self._refresh_status()

    def _on_search_changed(self, _buffer) -> None:
        self._output_view.apply_search(self.search_field.text)

    # -- actions -----------------------------------------------------------

    def _move_highlight(self, step: int) -> None:
        if self.app.layout.has_focus(self.login_filter):
            matches, index = self._login_matches, self._login_index
            self._login_index = min(max(index + step, 0), max(len(matches) - 1, 0))
        else:
            matches, index = self._history_matches, self._history_index
            self._history_index = min(max(index + step, 0), max(len(matches) - 1, 0))

    def _select_login(self) -> None:
        if not self._login_matches:
            self._message = "no login matches"
            return
        self._login = self._login_matches[self._login_index].text
        self._message = ""
        self._reload_history()
        self.history_filter.text = ""
        self.app.layout.focus(self.history_filter)
        self._refresh_status()

    def _reload_history(self) -> None:
        if self._login is None:
            self._history_items = []
        else:
            # Newest first: the query just run is the one most likely wanted.
            self._history_items = list(reversed(self.history.queries(self._login)))
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0

    def _select_history(self) -> None:
        if self._login is None:
            self._message = "pick a login first"
            return
        if not self._history_matches:
            self._message = "no query matches"
            return
        self.editor.text = self._history_matches[self._history_index].text
        self.editor.buffer.cursor_position = len(self.editor.text)
        self._message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

    def run_query(self) -> None:
        """Run the configured script with the selected login and the query."""
        if not self.settings.logins:
            self._message = "The configuration file defines no logins."
            return
        if self._login is None:
            self._message = "Select a login first."
            return
        if not self.settings.scripts:
            self._message = "The configuration file defines no scripts."
            return
        query = self.editor.text.strip()
        if not query:
            self._message = "Enter a SOQL query first."
            return
        if self._draining or (self._runner is not None and self._runner.is_running):
            self._message = "A run is already in progress."
            return
        script = self.settings.scripts[self._script_index]
        try:
            argv = build_argv(script, self._login, query)
        except ValueError as exc:
            self._message = f"The parameter template cannot be used: {exc}"
            return

        self._open_output_view()
        problem = self._script_problem(script)
        if problem is not None:
            self._output_view.append_lines([problem])
            self._last_result = problem
            return
        runner = self._runner_factory()
        try:
            runner.start(argv, cwd=script.resolved_path.parent)
        except (OSError, RuntimeError) as exc:
            problem = f"[error] the script could not be started: {exc}"
            self._output_view.append_lines([problem])
            self._last_result = problem
            return

        self._runner = runner
        self._draining = True
        self._stopping = False
        self._message = ""
        self._status = "Running: " + " ".join(describe_command(argv).split())
        # The query is saved only once the child has really started, so a run
        # that never began does not leave the query in the history.
        if self.history.limit > 0:
            self.history.add(self._login, query)
            try:
                self.history.save()
            except OSError as exc:
                self._message = f"Could not save the history file: {exc}"
        self._reload_history()
        self.app.create_background_task(self._drain())

    def stop_run(self) -> None:
        """End the running script without blocking the interface."""
        if self._runner is None or not self._runner.is_running:
            return
        self._stopping = True
        self._stop_thread = threading.Thread(target=self._runner.stop, daemon=True)
        self._stop_thread.start()

    def quit(self) -> None:
        """Stop any run, wait for it to end, and leave the application."""
        self.stop_run()
        if self._stop_thread is not None:
            self._stop_thread.join(timeout=STOP_WAIT_SECONDS)
        self.app.exit()

    def run(self) -> None:
        """Run the application until the user quits."""
        self.app.run()

    # -- plumbing ----------------------------------------------------------

    @staticmethod
    def _script_problem(script: ScriptEntry) -> str | None:
        """A message when the script cannot be run, or None when it can."""
        if not script.resolved_path.is_file():
            return f"[error] file not found: {script.resolved_path}"
        if script.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {script.resolved_path}"
        return None

    def _open_output_view(self) -> None:
        self._output_view = OutputView()
        self.search_field.text = ""
        self._view = "output"
        self.app.layout.focus(self.search_field)

    def _leave_output(self) -> None:
        self.stop_run()
        self._view = "main"
        self.app.layout.focus(self.editor)
        self._refresh_status()

    async def _drain(self) -> None:
        """Hand the child's output to the view until the run has ended."""
        runner = self._runner
        view = self._output_view
        if runner is None:
            return
        while True:
            lines = runner.read_lines()
            if lines:
                view.append_lines(lines)
                self.app.invalidate()
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
        self._draining = False
        result = runner.result
        if self._stopping:
            view.append_lines(["[stopped by the user]"])
            self._last_result = "Stopped"
        elif result is not None:
            if result.exit_code != 0:
                view.append_lines([f"[exit code {result.exit_code}]"])
            self._last_result = (
                f"exit {result.exit_code} in {result.duration_seconds:.1f}s"
            )
        self._refresh_status()
        self.app.invalidate()

    def _refresh_status(self) -> None:
        if self._runner is not None and self._runner.is_running:
            # Editing the query during a run must not replace what is running
            # with what would run next.
            return
        parts = []
        if self._login is not None and self.settings.scripts:
            script = self.settings.scripts[self._script_index]
            try:
                argv = build_argv(script, self._login, self.editor.text)
                parts.append("Will run: " + " ".join(describe_command(argv).split()))
            except ValueError as exc:
                parts.append(f"[error] {exc}")
        if self._last_result:
            parts.append(self._last_result)
        self._status = "   |   ".join(parts)

    def _build_key_bindings(self) -> KeyBindings:
        bindings = KeyBindings()
        main = Condition(lambda: self._view == "main")
        output = Condition(lambda: self._view == "output")
        login = Condition(lambda: self.app.layout.has_focus(self.login_filter))
        history = Condition(lambda: self.app.layout.has_focus(self.history_filter))
        editor = Condition(lambda: self.app.layout.has_focus(self.editor))
        many_scripts = Condition(lambda: len(self.settings.scripts) > 1)

        @bindings.add("up", filter=main & (login | history))
        def _up(event):
            self._move_highlight(-1)

        @bindings.add("down", filter=main & (login | history))
        def _down(event):
            self._move_highlight(1)

        @bindings.add("enter", filter=main & login)
        def _enter_login(event):
            self._select_login()

        @bindings.add("enter", filter=main & history)
        def _enter_history(event):
            self._select_history()

        @bindings.add("escape", filter=main & history)
        def _escape_history(event):
            self.app.layout.focus(self.login_filter)

        @bindings.add("escape", filter=main & editor)
        def _escape_editor(event):
            self.app.layout.focus(self.history_filter)

        @bindings.add("escape", filter=main & login)
        def _escape_login(event):
            self.login_filter.text = ""

        @bindings.add("escape", "c-j", filter=main & editor)
        def _ctrl_enter(event):
            self.run_query()

        @bindings.add("f5", filter=main)
        def _f5(event):
            self.run_query()

        @bindings.add("f2", filter=main & many_scripts)
        def _next_script(event):
            self._script_index = (self._script_index + 1) % len(self.settings.scripts)
            self._refresh_status()

        @bindings.add("c-q")
        @bindings.add("c-c")
        def _quit(event):
            self.quit()

        @bindings.add("enter", filter=output)
        def _next_match(event):
            self._output_view.next_match()

        @bindings.add("s-tab", filter=output)
        def _previous_match(event):
            self._output_view.previous_match()

        @bindings.add("f2", filter=output)
        def _match_case(event):
            self._output_view.toggle_match_case()

        @bindings.add("f3", filter=output)
        def _regex(event):
            self._output_view.toggle_regex()

        @bindings.add("f4", filter=output)
        def _hide(event):
            self._output_view.toggle_hide()

        @bindings.add("c-s", filter=output)
        def _save(event):
            self._output_view.save_to_file(Path(self.settings.config_path).parent)

        @bindings.add("c-x", filter=output)
        def _stop(event):
            self.stop_run()

        @bindings.add("escape", filter=output)
        def _back(event):
            self._leave_output()

        @bindings.add("up", filter=output)
        def _scroll_up(event):
            self._output_view.scroll(-1)

        @bindings.add("down", filter=output)
        def _scroll_down(event):
            self._output_view.scroll(1)

        @bindings.add("pageup", filter=output)
        def _page_up(event):
            self._output_view.scroll_page(-1)

        @bindings.add("pagedown", filter=output)
        def _page_down(event):
            self._output_view.scroll_page(1)

        return bindings
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m unittest tests.test_tui -v`

Expected: PASS, 26 tests. If a test fails on timing, raise `PAUSE` to 0.4 rather than changing the application.

- [ ] **Step 6: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py requirements.txt
git commit -m "feat: add the prompt_toolkit text user interface"
```

---

### Task 7: The config error screen and the folder helper

**Files:**
- Create: `soqlrunner/desktop.py`
- Modify: `soqlrunner/tui.py` (one import line and one new function)
- Modify: `tests/test_tui.py` (a new test class is appended)

**Interfaces:**
- Consumes: `tui.Tui` (Task 6).
- Produces:
  - `desktop.open_folder(path: Path) -> None`, raising `OSError` when the folder does not exist or cannot be opened.
  - `tui.ask_config_action(path: Path, message: str, input=None, output=None) -> str`, returning `"retry"` or `"exit"`.

The entry point itself was written in Task 2 and already calls `ask_config_action` from inside `main`, so nothing outside `soqlrunner` changes in this task.

- [ ] **Step 1: Write the failing tests**

Append this class to `tests/test_tui.py`:

```python
class ConfigErrorScreenTest(unittest.TestCase):
    def ask(self, keys, path):
        with create_pipe_input() as pipe_input:
            pipe_input.send_text(keys)
            return ask_config_action(
                path, "file not found", input=pipe_input, output=DummyOutput()
            )

    def test_r_returns_retry(self):
        self.assertEqual(self.ask("r", Path("C:/work/soql-runner.ini")), "retry")

    def test_a_capital_r_returns_retry(self):
        self.assertEqual(self.ask("R", Path("C:/work/soql-runner.ini")), "retry")

    def test_any_other_key_exits(self):
        self.assertEqual(self.ask("x", Path("C:/work/soql-runner.ini")), "exit")

    def test_o_opens_the_folder_and_retries(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=TMP_ROOT) as folder:
            path = Path(folder) / "soql-runner.ini"
            with mock.patch("soqlrunner.tui.open_folder") as open_folder:
                choice = self.ask("o", path)

        self.assertEqual(choice, "retry")
        open_folder.assert_called_once_with(Path(folder))

    def test_o_stays_on_the_screen_when_the_folder_is_missing(self):
        missing = TMP_ROOT / "no-such-folder" / "soql-runner.ini"

        # The screen stays up after O, so the key that follows is the one
        # that ends it.
        self.assertEqual(self.ask("ox", missing), "exit")
```

Add these imports at the top of `tests/test_tui.py`, next to the existing ones:

```python
from unittest import mock

from soqlrunner.tui import Tui, ask_config_action
```

(Replace the existing `from soqlrunner.tui import Tui` line with the one above.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui -v`

Expected: ERROR, `ImportError: cannot import name 'ask_config_action' from 'soqlrunner.tui'`. The import is at the top of the file, so the whole module fails to load and unittest reports it once.

- [ ] **Step 3: Write the folder helper**

Create `soqlrunner/desktop.py`:

```python
"""Open a folder in the file manager."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_folder(path: Path) -> None:
    """Open a folder in the file explorer.

    Raises OSError when the folder does not exist or cannot be opened, so the
    caller can say so instead of doing nothing.
    """
    folder = Path(path)
    if not folder.is_dir():
        raise FileNotFoundError(f"folder not found: {folder}")
    target = str(folder)
    if sys.platform.startswith("win"):
        os.startfile(target)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])
```

- [ ] **Step 4: Add the config error screen**

In `soqlrunner/tui.py`, add this import next to the other package imports:

```python
from .desktop import open_folder
```

Append this function at the end of `soqlrunner/tui.py`:

```python
def ask_config_action(path: Path, message: str, input=None, output=None) -> str:
    """Show a configuration problem and return "retry" or "exit"."""
    state = {"choice": "exit", "note": ""}

    def text() -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [
            ("", " SOQL Runner - configuration problem\n\n"),
            ("", f" {path}\n\n {message}\n\n"),
        ]
        if state["note"]:
            parts.append(("class:reverse", f" {state['note']}\n\n"))
        parts.append(("", " R retry   O open config folder   any other key exit"))
        return parts

    bindings = KeyBindings()

    # prompt_toolkit puts the binding with the fewest "any" parts last and
    # calls that one, so the specific keys below win over this catch-all.
    @bindings.add("<any>")
    def _anything(event):
        state["choice"] = "exit"
        event.app.exit()

    @bindings.add("r")
    @bindings.add("R")
    def _retry(event):
        state["choice"] = "retry"
        event.app.exit()

    @bindings.add("o")
    @bindings.add("O")
    def _open(event):
        try:
            open_folder(Path(path).parent)
        except OSError as exc:
            state["note"] = f"the folder could not be opened: {exc}"
            return
        state["choice"] = "retry"
        event.app.exit()

    app = Application(
        layout=Layout(Window(FormattedTextControl(text))),
        key_bindings=bindings,
        style=STYLE,
        full_screen=True,
        mouse_support=False,
        input=input if input is not None else create_key_input(),
        output=output,
    )
    app.run()
    return state["choice"]
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: PASS, 31 tests.

- [ ] **Step 6: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/desktop.py soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: add the config error screen and the folder helper"
```

---

### Task 8: Rewrite the README and run the final checks

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: everything from Tasks 1 to 7.
- Produces: a README that describes the TUI, and a green suite with no tkinter import left in the tracked tree.

- [ ] **Step 1: Check nothing still imports tkinter**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0. Two files are deliberately not flagged: `tests/.tmp` is skipped because it holds the throwaway probes from the design work, which are not tracked and still import tkinter, and `tests/test_entry.py` only names tkinter in an assertion, which the import pattern does not match.

- [ ] **Step 2: Rewrite the README**

Replace `README.md` with:

```markdown
# SOQL Runner

A terminal tool for running a Python script with a login and a SOQL query
chosen from a list, and for searching what the script printed.

It does not talk to Salesforce itself. It hands the login and the query to
your own script and shows you the output.

## Running it

```powershell
pip install -r requirements.txt
python soql_runner.py
```

Python 3.12 with prompt_toolkit 3.0.53.

Options:

```powershell
python soql_runner.py --config C:/work/soql-runner.ini
python soql_runner.py --history C:/work/query-history.ini
```

## The configuration file

By default `config/soql-runner.ini`, next to this file.

```ini
[settings]
history_limit = 100

[logins]
ABC-DEV-UAT =
ABC-DEV-PROD =
DEF-PROD-UAT =

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script
```

- `[logins]` holds one username per line. The equals sign is required;
  anything after it is ignored, so a file written for the old window still
  loads.
- `[script:<name>]` holds one runnable script per section.
  - `path` is the script, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` and `{soql}` are
    replaced with the selected login and the query. Each placeholder becomes
    one argument whatever it contains, so the query needs no quoting; quotes
    around a placeholder are allowed and are removed.
  - `description` is optional and shown next to the script name.
  - `python` is optional and overrides the interpreter.
- With one script it is used without asking. With more, F2 moves to the next
  one and the title line shows which is active.
- A login named `DEFAULT` is an ordinary login in the history file. The
  parser's own default section is moved out of the way so the name is free.

## The history file

By default `config/query-history.ini`, next to the config file. It is
written by the tool and can be edited by hand.

```ini
[ABC-DEV-UAT]
1 = SELECT Id FROM Account LIMIT 10
2 = SELECT Name FROM Contact
```

One section per login, numbered in order, oldest first. A query is stored
on one line with `\n` for a line break.

## Using it

The screen has three boxes. Focus starts in the login filter.

| Key | Where | What it does |
| --- | --- | --- |
| typing | login or history filter | narrows the list by fuzzy match as you type |
| Up / Down | login or history filter | moves the highlight |
| Enter | login | picks the highlighted login and moves to its history |
| Enter | history | puts the highlighted query in the editor |
| Enter | editor | new line |
| Ctrl+Enter | editor | runs |
| F5 | three boxes | runs |
| F2 | three boxes | next script, when more than one is configured |
| Esc | history or editor | moves up one box; at the top it clears the filter |
| Ctrl+Q or Ctrl+C | anywhere | quits |

A filter matches when the letters you typed appear in order, ignoring case
and spaces, so `adu` finds `ABC-DEV-UAT` and `sel acc` finds
`SELECT Id, Name FROM Account`. The best match is highlighted first.

The output view is full screen while the script runs.

| Key | What it does |
| --- | --- |
| typing in the search line | searches the output as you type |
| Enter / Shift+Tab | next / previous match |
| F2 / F3 / F4 | match case, regex, hide non-matching lines |
| Ctrl+S | saves the whole output next to the config file |
| Ctrl+X | stops the script |
| Esc | back to the three boxes, stopping a running script |
| Up / Down / PageUp / PageDown | scrolls |

Ctrl+Enter needs a terminal that reports it. On Windows the tool reads the
console's key records so the key is seen; in other terminals F5 always works.

## Your own script

Point `path` at your script and set `params` to whatever arguments it
takes. The script is run with the Python that runs this tool, in its own
folder, and its output is captured as it is produced. Both stdout and
stderr are shown. The child is started unbuffered and in UTF-8, so a plain
`print` in your script shows up straight away and non-ASCII characters
survive.

If the output view says nothing and the script has finished, the script
is writing to a stream the tool cannot see. Print to stdout or stderr,
nothing else.

## Tests

```powershell
python -m unittest discover -s tests -t . -v
```

Everything lives in the project folder. Nothing is written to `%TEMP%`.
```

- [ ] **Step 3: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, with no test file importing tkinter.

- [ ] **Step 4: Check the tree holds only the README change**

Run: `git status -sb`

Expected: `README.md` modified and nothing else, plus this plan file when the README text was corrected against the code. The tkinter files left the index in Task 2.

- [ ] **Step 5: Commit**

```powershell
git add README.md
git add docs/superpowers/plans/2026-12-16-soql-runner-tui.md
git commit -m "docs: describe the text user interface in the README"
```

- [ ] **Step 6: Report what is left for a human**

Do not push. Report to the caller:

1. The suite result, with the test count.
2. That Ctrl+Enter in a real Windows terminal is the one thing no automated run can prove, and that F5 is the fallback key.
3. That an output line longer than the pane is clipped rather than wrapped or scrolled sideways.
4. That the old GUI's Copy all is gone; terminal selection covers it.
