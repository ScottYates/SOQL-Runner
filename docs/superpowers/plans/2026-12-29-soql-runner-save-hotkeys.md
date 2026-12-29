# Save Hotkeys Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The three keys that choose a save — `R`, `T` and `S` — are drawn bold and bright cyan on the save line, so they read as keys to press.

**Architecture:** A new `_wrap_hint_fragments()` wraps a hint whose parts carry their own styles, laying the words out exactly as `_wrap_hint()` does today and cutting with the existing `_clip_fragments()`. `HintLines` uses it only when the hint carries more than one style, so every other hint keeps its current path. `_output_hint_text()` returns the save offer as fragments with the three letters in `class:hotkey`.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`StyleAndTextTuples`, `UIControl`, `Style.from_dict`, `get_cwidth`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-29-soql-runner-save-hotkeys-design.md`. The save line's words, order and keys do not change: ` Save: R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel`.
- Only `R`, `T` and `S` are drawn in `class:hotkey`; every other character on the line, `Esc` included, stays in `class:hint`.
- `hotkey` is `ansicyan bold`.
- Only the save offer changes. The table hint, the text hint and the fields, cell, objects and SQL hints are single-style `class:hint` and must keep going through `_wrap_hint`.
- The words on screen must not change: for any hint, the text of the lines `_wrap_hint_fragments` draws is the text `_wrap_hint` gives for the same words.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Tests live in `tests/test_tui.py`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- `README.md` is not touched.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: the styled wrapper

**Files:**
- Modify: `soqlrunner/tui.py:162-193` (`HintLines`), and beside `_wrap_hint` at `soqlrunner/tui.py:386` (the new module-level functions)
- Test: `tests/test_tui.py` (import line at `tests/test_tui.py:43`; new classes after `WrapHintTest`, before `HintOnScreenTest`)

**Interfaces:**
- Consumes: `_wrap_hint(text, width) -> list[str]`, `_clip_fragments(fragments, width) -> StyleAndTextTuples`, `HINT_ROWS = 3`, `get_cwidth`.
- Produces: `_wrap_hint_fragments(fragments: StyleAndTextTuples, width: int) -> list[StyleAndTextTuples]` — one list of `(style, text)` fragments per line, each line at most `width` columns wide; module-level helpers `_hint_cells`, `_hint_text`, `_hint_fragments`, `_hint_row`, `_strip_cells`; `HintLines._rows(width) -> list[StyleAndTextTuples]`. `HintLines._text()` is removed — nothing else calls it.

- [ ] **Step 1: Write the failing tests**

Add `HintLines` and `_wrap_hint_fragments` to the import at `tests/test_tui.py:43`:

```python
from soqlrunner.tui import (
    HintLines,
    Tui,
    _clip_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    ask_config_action,
)
```

Add these two classes between `WrapHintTest` and `HintOnScreenTest`:

```python
class WrapHintFragmentsTest(unittest.TestCase):
    """The styled wrapper draws the lines _wrap_hint draws, and keeps styles."""

    TABLE_HINT = (
        " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )

    def plain(self, line):
        return "".join(text for _style, text in line)

    def test_a_one_style_hint_lays_out_as_the_plain_wrapper_does(self):
        for width in range(4, 121):
            lines = _wrap_hint_fragments([("class:hint", self.TABLE_HINT)], width)

            self.assertEqual(
                [self.plain(line) for line in lines],
                _wrap_hint(self.TABLE_HINT, width),
                width,
            )

    def test_a_long_one_style_hint_lays_out_as_the_plain_wrapper_does(self):
        text = "   ".join(f"part {index}" for index in range(10))

        for width in range(4, 121):
            lines = _wrap_hint_fragments([("class:hint", text)], width)

            self.assertEqual(
                [self.plain(line) for line in lines], _wrap_hint(text, width), width
            )

    def test_a_hint_of_two_rows_keeps_its_hotkeys_on_both(self):
        fragments = [
            ("class:hint", " Save: "),
            ("class:hotkey", "R"),
            ("class:hint", " raw output (.txt)   "),
            ("class:hotkey", "T"),
            ("class:hint", " table (.csv)"),
        ]

        lines = _wrap_hint_fragments(fragments, 40)

        self.assertEqual(
            [self.plain(line) for line in lines],
            [" Save: R raw output (.txt)", " T table (.csv)"],
        )
        self.assertEqual(
            [text for style, text in lines[0] if style == "class:hotkey"], ["R"]
        )
        self.assertEqual(
            [text for style, text in lines[1] if style == "class:hotkey"], ["T"]
        )

    def test_a_hint_too_long_for_three_rows_is_cut_short(self):
        fragments = []
        for index in range(10):
            fragments.append(("class:hint", f"part {index} "))
            fragments.append(("class:hotkey", "K"))
            fragments.append(("class:hint", "   " if index < 9 else ""))

        lines = _wrap_hint_fragments(fragments, 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(self.plain(lines[-1]).endswith("..."))
        for line in lines:
            self.assertLessEqual(len(self.plain(line)), 20)
            for style, text in line:
                if text.strip(" .") == "K":
                    self.assertEqual(style, "class:hotkey")


class HintLinesTest(unittest.TestCase):
    """The hint control draws a one-style hint the way it always did."""

    def test_a_one_style_hint_is_drawn_in_that_one_style(self):
        control = HintLines(lambda: [("class:hint", " Enter   Esc")])

        content = control.create_content(80, 3)

        self.assertEqual(content.line_count, 1)
        self.assertEqual(content.get_line(0), [("class:hint", " Enter   Esc")])

    def test_a_one_style_hint_takes_the_rows_it_needs(self):
        control = HintLines(lambda: [("class:hint", " A one   B two   C three")])

        self.assertEqual(control.preferred_height(12, 3, False, None), 3)

    def test_a_styled_hint_keeps_each_style(self):
        control = HintLines(
            lambda: [
                ("class:hint", " Save: "),
                ("class:hotkey", "R"),
                ("class:hint", " raw output"),
            ]
        )

        content = control.create_content(80, 3)

        self.assertEqual(
            content.get_line(0),
            [
                ("class:hint", " Save: "),
                ("class:hotkey", "R"),
                ("class:hint", " raw output"),
            ],
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.WrapHintFragmentsTest tests.test_tui.HintLinesTest`
Expected: FAIL — `ImportError: cannot import name '_wrap_hint_fragments' from 'soqlrunner.tui'` (the import line fails first, so every test in the module errors).

- [ ] **Step 3: Write the implementation**

Add these module-level functions right after `_wrap_hint` in `soqlrunner/tui.py`:

```python
def _hint_cells(fragments: StyleAndTextTuples) -> list[tuple[str, str]]:
    """The characters of a hint, each with the style it was drawn in."""
    return [(style, character) for style, text in fragments for character in text]


def _hint_text(cells: list[tuple[str, str]]) -> str:
    """The words of the cells, without their styles."""
    return "".join(character for _style, character in cells)


def _hint_fragments(cells: list[tuple[str, str]]) -> StyleAndTextTuples:
    """The cells as fragments, neighbouring characters of a style joined."""
    fragments: StyleAndTextTuples = []
    for style, character in cells:
        if fragments and fragments[-1][0] == style:
            fragments[-1] = (style, fragments[-1][1] + character)
        else:
            fragments.append((style, character))
    return fragments


def _hint_row(parts: list[list[tuple[str, str]]], base: str) -> list[tuple[str, str]]:
    """The cells of one line: a space, then the parts three spaces apart."""
    cells = [(base, " ")]
    for number, part in enumerate(parts):
        if number:
            cells.extend([(base, " ")] * 3)
        cells.extend(part)
    return cells


def _strip_cells(cells: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The cells without the whitespace at either end."""
    start = 0
    end = len(cells)
    while start < end and cells[start][1].isspace():
        start += 1
    while end > start and cells[end - 1][1].isspace():
        end -= 1
    return cells[start:end]


def _wrap_hint_fragments(
    fragments: StyleAndTextTuples, width: int
) -> list[StyleAndTextTuples]:
    """A hint of styled parts broken into lines, as _wrap_hint breaks words.

    The parts are the ones the three spaces between them mark out, every line
    starts with a space, and a hint that needs more lines than HINT_ROWS has
    its last line cut short with an ellipsis. Each part keeps its own styles;
    the space a line starts with and the three spaces between parts take the
    style of the hint's first fragment.
    """
    base = fragments[0][0] if fragments else "class:hint"
    text = "".join(part for _style, part in fragments)
    lead = len(text) - len(text.lstrip())
    cells = _hint_cells(fragments)[lead : lead + len(text.strip())]
    words = _hint_text(cells)
    parts: list[list[tuple[str, str]]] = []
    index = 0
    while True:
        cut = words.find("   ", index)
        if cut == -1:
            parts.append(cells[index:])
            break
        parts.append(cells[index:cut])
        index = cut + 3
    lines: list[list[tuple[str, str]]] = []
    current: list[list[tuple[str, str]]] = []
    for part in parts:
        joined = "   ".join(_hint_text(each) for each in [*current, part])
        if current and get_cwidth(" " + joined) > width:
            lines.append(_hint_row(current, base))
            current = [part]
        else:
            current.append(part)
    if current:
        lines.append(_hint_row(current, base))
    if len(lines) > HINT_ROWS:
        rest = [_strip_cells(line) for line in lines[HINT_ROWS - 1 :]]
        lines = [*lines[: HINT_ROWS - 1], _hint_row(rest, base)]
    return [_clip_fragments(_hint_fragments(line), width) for line in lines]
```

Replace the body of `HintLines` (`soqlrunner/tui.py:162-193`) with:

```python
class HintLines(UIControl):
    """Draws a hint wrapped to the width it is given.

    The rows the hint needs are asked for by the window, so a hint that does
    not fit on one line takes the rows it needs, up to HINT_ROWS. A hint
    whose fragments carry more than one style keeps each part's style; a hint
    of one style is drawn in that style, the way it always was.
    """

    def __init__(self, hint: Callable[[], StyleAndTextTuples]) -> None:
        self._hint = hint

    def _rows(self, width: int) -> list[StyleAndTextTuples]:
        fragments = self._hint()
        if len({style for style, _text in fragments}) > 1:
            return _wrap_hint_fragments(fragments, width)
        style = fragments[0][0] if fragments else "class:hint"
        text = "".join(part for _style, part in fragments)
        return [[(style, line)] for line in _wrap_hint(text, width)]

    def preferred_height(
        self,
        width: int,
        max_available_height: int,
        wrap_lines: bool,
        get_line_prefix,
    ) -> int:
        return len(self._rows(width))

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.WrapHintFragmentsTest tests.test_tui.HintLinesTest tests.test_tui.WrapHintTest tests.test_tui.ClipFragmentsTest`
Expected: PASS — 17 tests, OK (4 new, 3 new, 6 in `WrapHintTest`, 4 in `ClipFragmentsTest`).

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: wrap a hint whose parts carry their own styles"
```

---

### Task 2: the save line picks out its three keys

**Files:**
- Modify: `soqlrunner/tui.py:83-116` (`STYLE`), `soqlrunner/tui.py:1080-1088` (`_output_hint_text`)
- Test: `tests/test_tui.py` (import line; new class `SaveHotkeysTest` after `SqlSaveTest`)

**Interfaces:**
- Consumes: `_wrap_hint_fragments` and `HintLines._rows` from Task 1; the `class:hotkey` style.
- Produces: `Tui._output_hint_text()` returns the save offer as seven fragments, the three letters in `class:hotkey`.

- [ ] **Step 1: Write the failing tests**

Add `STYLE` to the import from `soqlrunner.tui` (keep the names alphabetical as in Task 1, `STYLE` after `HintLines`):

```python
from soqlrunner.tui import (
    HintLines,
    STYLE,
    Tui,
    _clip_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    ask_config_action,
)
```

Add this class after `SqlSaveTest`:

```python
class SaveHotkeysTest(TuiTestCase):
    """The save line picks out the three keys that choose a save."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'
    OFFER = " Save: R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel"

    async def offer(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, CTRL_S],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_three_keys_are_hotkeys(self):
        tui = await self.offer()

        keys = [
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        ]

        self.assertEqual(keys, ["R", "T", "S"])

    async def test_no_other_character_is_a_hotkey(self):
        tui = await self.offer()

        styled = "".join(
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        )

        self.assertEqual(styled, "RTS")

    async def test_esc_stays_dim(self):
        tui = await self.offer()

        styles = [style for style, text in tui._output_hint_text() if "Esc" in text]

        self.assertEqual(styles, ["class:hint"])

    async def test_the_line_still_reads_the_same(self):
        tui = await self.offer()

        self.assertEqual(row_text(tui._output_hint_text()), self.OFFER)

    async def test_the_hotkey_style_is_bold_cyan(self):
        attrs = STYLE.get_attrs_for_style_str("class:hotkey")

        self.assertEqual(attrs.color, "ansicyan")
        self.assertTrue(attrs.bold)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.SaveHotkeysTest`
Expected: FAIL — four errors from `test_the_three_keys_are_hotkeys`, `test_no_other_character_is_a_hotkey`, `test_esc_stays_dim` and `test_the_hotkey_style_is_bold_cyan` (`AssertionError: [] != ['R', 'T', 'S']` and `Attrs(color='', ...)`); `test_the_line_still_reads_the_same` passes already, because the line's words do not change.

- [ ] **Step 3: Write the implementation**

Add the style to `STYLE` in `soqlrunner/tui.py`, right after `"hint": "dim",`:

```python
        "hotkey": "ansicyan bold",
```

Replace the save offer branch of `_output_hint_text` with:

```python
        if self._save_offer:
            return [
                ("class:hint", " Save: "),
                ("class:hotkey", "R"),
                ("class:hint", " raw output (.txt)   "),
                ("class:hotkey", "T"),
                ("class:hint", " table (.csv)   "),
                ("class:hotkey", "S"),
                ("class:hint", " SQL Server   Esc cancel"),
            ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.SaveHotkeysTest`
Expected: PASS — 5 tests, OK.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: pick out the save hotkeys on the save line"
```

---

### Task 3: the whole suite, then push

**Files:**
- Modify: none. `README.md` is not touched: no key, word or order changes, only how three letters are drawn.

**Interfaces:**
- Consumes: the two commits from Tasks 1 and 2.
- Produces: `origin/main` at the same commit as `HEAD`.

- [ ] **Step 1: Run the whole suite**

Run in the background (it takes about 470 seconds): `python -m unittest discover -s tests -t .`
Expected: OK, with the count 1171 plus the 12 new tests (1183 tests, 8 skips) and no failures or errors.

- [ ] **Step 2: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 3: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' \"$GITHUB_TOKEN\" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.