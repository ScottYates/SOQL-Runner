# Every Hotkey and a Status Bar That Never Cuts — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every key name drawn anywhere in the tool is drawn in `class:hotkey`, and no status row loses text — a row that does not fit one row wraps onto up to three.

**Architecture:** A new `_hotkey_fragments(text, style)` turns a string written with braces around its keys — `{Ctrl+S} save` — into fragments, marking what is inside the braces and dropping the braces, so the words on screen never change. A new `StatusLines` control wraps a status row with a new `_wrap_status_fragments()`, which breaks a part too long for the row at its spaces instead of cutting it; hint lines keep `HintLines` and their own rule that a part is never broken.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`StyleAndTextTuples`, `UIControl`, `UIContent`, `Dimension`, `get_cwidth`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-29-soql-runner-hotkeys-and-status-design.md`.
- A key is marked where it is written, with braces. Nothing is guessed: text that is not written with braces is never marked, so dynamic text — errors, notes, `Will run: ...`, `Enter a SOQL query first.` — keeps one style.
- The words on screen do not change anywhere. Only the style of key names does, and no key changes what it does.
- `hotkey` is `ansicyan bold` and already exists in `STYLE`.
- `Esc` is a hotkey like every other key, on the save line included. The earlier design that left it dim is superseded.
- Status rows wrap to at most `HINT_ROWS` (3) rows; a row that needs more has its last line cut short with an ellipsis. Nothing is dropped before that.
- Hint lines keep `HintLines`: a hint's parts are never broken.
- Box contents, box title lines and the Find and filter prompts still clip.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Tests live in `tests/test_tui.py`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: mark the keys on every hint line

**Files:**
- Modify: `soqlrunner/tui.py` — new `_hotkey_fragments()` beside `_wrap_hint_fragments()`; `_hint_text`, `_output_hint_text`, `_cell_hint_text`, `_fields_hint_text`, `_objects_hint_text`, `_sql_hint_text`
- Test: `tests/test_tui.py` — import line at `tests/test_tui.py:43`; new classes `HotkeyFragmentsTest` and `HotkeyHintsTest` after `WrapHintFragmentsTest`; `SaveHotkeysTest` updated in place

**Interfaces:**
- Consumes: `STYLE`'s `hotkey` class; `_wrap_hint_fragments()` and `HintLines` from the save-hotkeys work.
- Produces: `_hotkey_fragments(text: str, style: str = "class:hint") -> StyleAndTextTuples` — the text as fragments, every `{...}` run in `class:hotkey` and the braces removed; a `{` with no `}` is drawn as itself. Every hint callable returns such fragments.

- [ ] **Step 1: Write the failing tests**

Add `_hotkey_fragments` to the import block at `tests/test_tui.py:43`:

```python
from soqlrunner.tui import (
    HintLines,
    STYLE,
    Tui,
    _clip_fragments,
    _hotkey_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    ask_config_action,
)
```

Add these two classes after `WrapHintFragmentsTest`:

```python
class HotkeyFragmentsTest(unittest.TestCase):
    """A key is marked where it is written, and the braces never show."""

    def test_text_with_no_braces_keeps_one_style(self):
        self.assertEqual(
            _hotkey_fragments(" Enter   Esc"), [("class:hint", " Enter   Esc")]
        )

    def test_a_key_in_braces_becomes_a_hotkey(self):
        self.assertEqual(
            _hotkey_fragments(" {Ctrl+S} save"),
            [("class:hint", " "), ("class:hotkey", "Ctrl+S"), ("class:hint", " save")],
        )

    def test_the_braces_never_reach_the_screen(self):
        self.assertEqual(
            row_text(_hotkey_fragments(" {Y} use it   {N} choose another")),
            " Y use it   N choose another",
        )

    def test_a_brace_with_no_partner_is_drawn_as_itself(self):
        self.assertEqual(
            _hotkey_fragments(" {oops"), [("class:hint", " {oops")]
        )

    def test_the_style_it_is_given_is_kept(self):
        self.assertEqual(
            _hotkey_fragments(" {R} retry", ""),
            [("", " "), ("class:hotkey", "R"), ("", " retry")],
        )


class HotkeyHintsTest(TuiTestCase):
    """Every key a hint line names is a hotkey, and the words do not change."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'

    def keys(self, fragments):
        return [text for style, text in fragments if style == "class:hotkey"]

    async def output_tui(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_main_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "Esc",
                "Ctrl+Enter",
                "F5",
                "F7",
                "F8",
                "Ctrl+Delete",
                "Ctrl+Q",
            ],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter select / down   Esc up   Ctrl+Enter run   F5 run   F7 fields   "
            "F8 objects   Ctrl+Delete delete   Ctrl+Q quit",
        )

    async def test_the_table_hint_marks_every_key(self):
        tui = await self.output_tui([F5])

        fragments = tui._output_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "F8",
                "Shift+F8",
                "Ctrl+S",
                "Ctrl+X",
                "Ctrl+Left/Right",
                "Ctrl+0/F9",
                "F10",
                "F1",
                "F12",
                "Esc",
            ],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
            "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
            "F10 true/false   F1 sort   F12 clear filters   Esc back",
        )

    async def test_the_text_hint_marks_every_key(self):
        tui = await self.output_tui()

        fragments = tui._output_hint_text()

        self.assertEqual(
            self.keys(fragments),
            ["Enter", "F8", "Shift+F8", "Ctrl+S", "Ctrl+X", "Esc"],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter next   F8 next   Shift+F8 previous   Ctrl+S save   "
            "Ctrl+X stop   Esc back",
        )

    async def test_the_fields_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._fields_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Space",
                "Ctrl+A",
                "Enter",
                "Esc",
                "Up/Down",
                "Left/Right",
                "PgUp/PgDn",
                "Home/End",
                "F7",
                "F5",
                "Ctrl+Q",
            ],
        )

    async def test_the_cell_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._cell_hint_text()

        self.assertEqual(self.keys(fragments), ["Up/Down", "PgUp/PgDn", "Enter", "Esc"])
        self.assertEqual(
            row_text(fragments),
            " Up/Down scroll   PgUp/PgDn page   Enter or Esc close",
        )

    async def test_the_objects_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._objects_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "Esc",
                "Arrows",
                "PgUp/PgDn",
                "Home/End",
                "Ctrl+Home/End",
                "F1",
                "F7",
                "F5",
                "Ctrl+Q",
            ],
        )

    async def test_the_sql_hints_mark_every_key(self):
        tui = await self.drive([])
        expected = {
            "server": ["Enter", "Esc", "Arrows", "PgUp/PgDn", "Ctrl+Q"],
            "tables": ["Enter", "Esc", "Arrows", "PgUp/PgDn", "Ctrl+Q"],
            "name": ["Enter", "Esc"],
            "verify": ["Y", "N", "Esc"],
            "mode": ["I", "D", "Esc"],
            "sending": ["Esc", "Ctrl+Q"],
        }

        for state, keys in expected.items():
            tui._sql_state = state

            self.assertEqual(self.keys(tui._sql_hint_text()), keys, state)

    async def test_a_status_message_is_never_marked(self):
        tui = await self.drive([])
        tui._message = "Enter a SOQL query first."

        fragments = tui._status_text()

        self.assertEqual(self.keys(fragments), [])
        self.assertEqual(row_text(fragments), " Enter a SOQL query first.")
```

Replace the three key tests of `SaveHotkeysTest` (the class stays where it is) with these:

```python
    async def test_the_keys_are_hotkeys(self):
        tui = await self.offer()

        keys = [
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        ]

        self.assertEqual(keys, ["R", "T", "S", "Esc"])

    async def test_no_other_character_is_a_hotkey(self):
        tui = await self.offer()

        styled = "".join(
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        )

        self.assertEqual(styled, "RTSEsc")

    async def test_esc_is_a_hotkey_too(self):
        tui = await self.offer()

        esc = [
            style for style, text in tui._output_hint_text() if "Esc" in text
        ]

        self.assertEqual(esc, ["class:hotkey"])
```

Leave `test_the_line_still_reads_the_same` and `test_the_hotkey_style_is_bold_cyan` as they are.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HotkeyFragmentsTest tests.test_tui.HotkeyHintsTest tests.test_tui.SaveHotkeysTest`
Expected: FAIL — `ImportError: cannot import name '_hotkey_fragments' from 'soqlrunner.tui'` (the import line fails first, so every test in the module errors).

- [ ] **Step 3: Write the implementation**

Add this module-level function after `_wrap_hint_fragments()` in `soqlrunner/tui.py`:

```python
def _hotkey_fragments(text: str, style: str = "class:hint") -> StyleAndTextTuples:
    """The text as fragments, every key written in braces in class:hotkey.

    A key is marked where it is read: {Ctrl+S} save. The braces never reach
    the screen, so the words drawn are the words written without them. A brace
    with no partner is drawn as itself, and text written without braces keeps
    the one style it was given.
    """
    fragments: StyleAndTextTuples = []
    rest = text
    while "{" in rest:
        start = rest.index("{")
        end = rest.find("}", start)
        if end == -1:
            break
        if start:
            fragments.append((style, rest[:start]))
        fragments.append(("class:hotkey", rest[start + 1 : end]))
        rest = rest[end + 1 :]
    if rest:
        fragments.append((style, rest))
    return fragments
```

Replace the six hint callables with these:

```python
    def _hint_text(self) -> StyleAndTextTuples:
        hints = [
            "{Enter} select / down",
            "{Esc} up",
            "{Ctrl+Enter} run",
            "{F5} run",
            "{F7} fields",
            "{F8} objects",
            "{Ctrl+Delete} delete",
        ]
        if len(self.settings.scripts) > 1:
            hints.append("{F2} next script")
        hints.append("{Ctrl+Q} quit")
        return _hotkey_fragments(" " + "   ".join(hints))
```

```python
    def _output_hint_text(self) -> StyleAndTextTuples:
        if self._save_offer:
            return _hotkey_fragments(
                " Save: {R} raw output (.txt)   {T} table (.csv)   "
                "{S} SQL Server   {Esc} cancel"
            )
        if self._output_view.table:
            return _hotkey_fragments(
                " {Enter} cell   {F8} next   {Shift+F8} previous   {Ctrl+S} save   "
                "{Ctrl+X} stop   {Ctrl+Left/Right} width   {Ctrl+0/F9} auto   "
                "{F10} true/false   {F1} sort   {F12} clear filters   {Esc} back"
            )
        return _hotkey_fragments(
            " {Enter} next   {F8} next   {Shift+F8} previous   {Ctrl+S} save   "
            "{Ctrl+X} stop   {Esc} back"
        )
```

```python
    def _cell_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Up/Down} scroll   {PgUp/PgDn} page   {Enter} or {Esc} close"
        )
```

```python
    def _fields_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Space} tick / untick   {Ctrl+A} all   {Enter} apply   {Esc} cancel   "
            "{Up/Down} move   {Left/Right} column   {PgUp/PgDn} page   "
            "{Home/End} jump   {F7} all columns   {F5} refresh   {Ctrl+Q} quit"
        )
```

```python
    def _objects_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Enter} use table   {Esc} cancel   {Arrows} move   {PgUp/PgDn} page   "
            "{Home/End} column   {Ctrl+Home/End} row   {F1} sort   "
            "{F7} all columns   {F5} refresh   {Ctrl+Q} quit"
        )
```

```python
    def _sql_hint_text(self) -> StyleAndTextTuples:
        if self._sql_state in ("server", "tables"):
            return _hotkey_fragments(
                " {Enter} choose   {Esc} cancel   {Arrows} move   "
                "{PgUp/PgDn} page   {Ctrl+Q} quit"
            )
        if self._sql_state == "name":
            return _hotkey_fragments(" {Enter} create and send   {Esc} cancel")
        if self._sql_state == "verify":
            return _hotkey_fragments(
                " {Y} use it   {N} choose another   {Esc} cancel"
            )
        if self._sql_state == "mode":
            return _hotkey_fragments(
                " {I} insert as is   {D} drop and recreate   {Esc} cancel"
            )
        return _hotkey_fragments(" {Esc} cancel   {Ctrl+Q} quit")
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.HotkeyFragmentsTest tests.test_tui.HotkeyHintsTest tests.test_tui.SaveHotkeysTest tests.test_tui.WrapHintFragmentsTest tests.test_tui.HintLinesTest`
Expected: PASS — 25 tests, OK (5 in `HotkeyFragmentsTest`, 8 in `HotkeyHintsTest`, 5 in `SaveHotkeysTest`, 4 in `WrapHintFragmentsTest`, 3 in `HintLinesTest`).

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: pick out every key on the hint lines"
```

---

### Task 2: the option row, the quit note, the SQL prompts and the start-up screen

**Files:**
- Modify: `soqlrunner/tui.py` — `_search_line_text`, `_quit_hint`, `_sql_prompt_lines`, `_sql_rows`, `ask_config_action` (new module-level `_config_action_text`)
- Test: `tests/test_tui.py` — import line; new class `HotkeyRowsTest` after `HotkeyHintsTest`; `OptionRowKeysTest.test_the_keys_are_dim_and_the_boxes_are_not` replaced; the two `_sql_prompt_lines` assertions in `SqlSaveTest` updated

**Interfaces:**
- Consumes: `_hotkey_fragments()` from Task 1; `_clip_fragments()`.
- Produces: `_config_action_text(path: Path, message: str, note: str) -> StyleAndTextTuples`; `_sql_prompt_lines() -> list[StyleAndTextTuples]` (each line already styled, dynamic text never parsed).

- [ ] **Step 1: Write the failing tests**

Add `_config_action_text` to the import block:

```python
from soqlrunner.tui import (
    HintLines,
    STYLE,
    Tui,
    _clip_fragments,
    _config_action_text,
    _hotkey_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    ask_config_action,
)
```

Add this class after `HotkeyHintsTest`:

```python
class HotkeyRowsTest(TuiTestCase):
    """The keys on the rows that are not hint lines are hotkeys too."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'

    def keys(self, fragments):
        return [text for style, text in fragments if style == "class:hotkey"]

    async def output_tui(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_option_row_marks_its_keys_and_arrows(self):
        tui = await self.output_tui([F5])

        fragments = tui._search_line_text()

        self.assertEqual(
            self.keys(fragments), ["F2", "F3", "F4", "F5", "F6", "arrows"]
        )
        self.assertIn("arrows move the bar", row_text(fragments))

    async def test_a_note_in_the_option_row_is_not_marked(self):
        tui = await self.output_tui()
        tui._output_view.message = "not a true/false column"

        fragments = tui._search_line_text()

        self.assertEqual(self.keys(fragments), ["F2", "F3", "F4", "F5"])
        self.assertIn("not a true/false column", row_text(fragments))

    async def test_the_quit_note_marks_ctrl_c(self):
        tui = await self.drive([])
        tui._quit_armed = True

        fragments = tui._status_text()

        self.assertEqual(self.keys(fragments), ["Ctrl+C"])
        self.assertEqual(
            [text for style, text in fragments if style == "class:status.warn"],
            ["   ", " again to quit"],
        )

    async def test_the_sql_prompt_lines_mark_their_keys(self):
        tui = await self.drive([])
        tui._sql_state = "verify"
        tui._sql_table = ("dbo", "SFEX_Orders")
        tui._sql_entry = None

        lines = tui._sql_prompt_lines()

        self.assertEqual(
            [self.keys(line) for line in lines],
            [[], [], ["Y", "N", "Esc"]],
        )
        self.assertIn("Y use it   N choose another   Esc cancel", row_text(lines[2]))

    async def test_the_configuration_screen_marks_its_keys(self):
        fragments = _config_action_text(
            Path("C:/work/soql-runner.ini"), "file not found", ""
        )

        self.assertEqual(
            [text for style, text in fragments if style == "class:hotkey"], ["R", "O"]
        )
        self.assertIn(
            " R retry   O open config folder   any other key exit", row_text(fragments)
        )
```

Replace `OptionRowKeysTest.test_the_keys_are_dim_and_the_boxes_are_not` with:

```python
    async def test_the_keys_are_hotkeys_and_the_boxes_are_not(self):
        tui = await self.output_tui()

        fragments = tui._search_line_text()

        self.assertEqual(
            [text for style, text in fragments if style == "class:hotkey"],
            ["F2", "F3", "F4", "F5"],
        )
        self.assertTrue(
            any(
                "[ ] case" in text
                for style, text in fragments
                if style != "class:hotkey"
            )
        )
```

Update the two places in `SqlSaveTest` that join `_sql_prompt_lines()`, which now returns fragments:

```python
        self.assertIn(
            "D drop and recreate",
            " ".join(row_text(line) for line in tui._sql_prompt_lines()),
        )
```

```python
            seen.append(" ".join(row_text(line) for line in self._sql_prompt_lines()))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HotkeyRowsTest tests.test_tui.OptionRowKeysTest`
Expected: FAIL — `ImportError: cannot import name '_config_action_text' from 'soqlrunner.tui'`.

- [ ] **Step 3: Write the implementation**

Replace `_search_line_text` with:

```python
    def _search_line_text(self) -> StyleAndTextTuples:
        """The option row: each flag with the key that flips it in front of it."""
        view = self._output_view
        fragments: StyleAndTextTuples = [("", " ")]
        for index, (text, key) in enumerate(self._search_flags()):
            if index:
                fragments.append(("", "   "))
            fragments.append(("class:hotkey", key))
            fragments.append(("", f" {text}"))
        fragments.extend(_hotkey_fragments(f"   {view.match_count()} matches", ""))
        if view.table:
            fragments.extend(_hotkey_fragments("   {arrows} move the bar", ""))
            summary = view.filter_summary()
            if summary:
                fragments.append(("", f"   filter {summary}"))
            summary = view.sort_summary()
            if summary:
                fragments.append(("", f"   {summary}"))
        note = view.error or view.message
        if note:
            fragments.append(("", f"   {note}"))
        return self._status_row(fragments)
```

Replace `_quit_hint` with:

```python
    def _quit_hint(self) -> StyleAndTextTuples:
        """What a status line adds while one more Ctrl+C would quit."""
        if not self._quit_armed:
            return []
        return [
            ("class:status.warn", "   "),
            ("class:hotkey", "Ctrl+C"),
            ("class:status.warn", " again to quit"),
        ]
```

Replace `_sql_prompt_lines` and the branch of `_sql_rows` that draws it:

```python
    def _sql_prompt_lines(self) -> list[StyleAndTextTuples]:
        entry = self._sql_entry
        database = entry.database if entry is not None else ""
        table = self._sql_table
        prefix = self.settings.sql_table_prefix
        if self._sql_state == "loading":
            return [[("", f"loading the tables of {database} ...")]]
        if self._sql_state == "failed":
            return [[("", self._sql_note or "the server could not be reached")]]
        if self._sql_state == "name":
            lines = [f"Name the new table in {database}.", ""]
            if prefix:
                lines.append(f"It is created as {prefix}<name>.")
            lines.append("Type a name, or schema.name, then press {Enter}.")
            lines.append("{Esc} cancels.")
            return [_hotkey_fragments(line, "") for line in lines]
        if self._sql_state == "verify" and table is not None:
            return [
                [("", f"{table[0]}.{table[1]} already exists in {database}.")],
                [("", "")],
                _hotkey_fragments(
                    "{Y} use it   {N} choose another   {Esc} cancel", ""
                ),
            ]
        if self._sql_state == "mode" and table is not None:
            lines: list[StyleAndTextTuples] = [
                [("", "How should the rows go in?")],
                [("", "")],
            ]
            if has_prefix(table[1], prefix):
                lines.append(
                    _hotkey_fragments(
                        "{I} insert as is   {D} drop and recreate   {Esc} cancel", ""
                    )
                )
                lines.append(
                    _hotkey_fragments(
                        "{D} removes the table and makes it again from these rows.",
                        "",
                    )
                )
            else:
                lines.append(
                    _hotkey_fragments("{I} insert as is   {Esc} cancel", "")
                )
                lines.append([("", f"only tables starting with {prefix} can be dropped")])
            return lines
        if self._sql_state == "sending" and table is not None:
            lines = [f"sending the rows to {table[0]}.{table[1]} ..."]
            if self._sql_progress:
                lines.append(self._sql_progress)
            return [[("", line)] for line in lines]
        return []
```

Add this module-level helper beside `_hotkey_fragments`:

```python
def _indent_fragments(
    fragments: StyleAndTextTuples, text: str
) -> StyleAndTextTuples:
    """The fragments with text put in front of the first one."""
    if not fragments:
        return [("", text)]
    style, first = fragments[0]
    return [(style, text + first), *fragments[1:]]
```

Replace the branch of `_sql_rows` that draws the prompt lines — the lines already carry their styles, and the old code put three spaces in front of each:

```python
        return [
            _clip_fragments(_indent_fragments(line, "   "), max(1, width - 2))
            for line in self._sql_prompt_lines()[:height]
        ]
```

Add the module-level helper just above `ask_config_action` and use it there:

```python
def _config_action_text(path: Path, message: str, note: str) -> StyleAndTextTuples:
    """The configuration-problem screen: the problem, then the keys that answer it."""
    parts: StyleAndTextTuples = [("", f" {path}\n\n {message}\n\n")]
    if note:
        parts.append(("class:status.warn", f" {note}\n\n"))
    parts.extend(
        _hotkey_fragments(" {R} retry   {O} open config folder   any other key exit", "")
    )
    return parts
```

```python
    def text() -> StyleAndTextTuples:
        return _config_action_text(path, message, state["note"])
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.HotkeyRowsTest tests.test_tui.OptionRowKeysTest tests.test_tui.SqlSaveTest tests.test_tui.ConfigErrorScreenTest`
Expected: PASS. `SqlSaveTest` takes about 80 seconds.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: pick out the keys on the option row, the quit note and the prompts"
```

---

### Task 3: status rows wrap and never cut

**Files:**
- Modify: `soqlrunner/tui.py` — new `_status_parts()`, `_status_words()`, `_cells_width()`, `_wrap_status_fragments()`, `StatusLines`; the layout at `soqlrunner/tui.py:750-820`; `_status_row()`; `_status_room()` removed
- Test: `tests/test_tui.py` — import line; new classes `WrapStatusFragmentsTest` and `StatusLinesTest`; `StatusTailTest` rewritten; `StatusRoomTest` deleted; two tests of `OptionRowKeysTest` updated

**Interfaces:**
- Consumes: `_hint_cells()`, `_hint_text()`, `_hint_fragments()`, `_strip_cells()`, `_clip_fragments()`, `HINT_ROWS` from the wrapper work.
- Produces: `_wrap_status_fragments(fragments: StyleAndTextTuples, width: int) -> list[StyleAndTextTuples]`; `StatusLines(row: Callable[[], StyleAndTextTuples])` with `_rows(width)`, `preferred_height(...)` and `create_content(width, height)`; `_status_row()` returns the row's fragments followed by the tail, cutting nothing.

- [ ] **Step 1: Write the failing tests**

Add `StatusLines` and `_wrap_status_fragments` to the import block:

```python
from soqlrunner.tui import (
    HintLines,
    STYLE,
    StatusLines,
    Tui,
    _clip_fragments,
    _config_action_text,
    _hotkey_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    _wrap_status_fragments,
    ask_config_action,
)
```

Add these two classes after `HotkeyRowsTest`:

```python
class WrapStatusFragmentsTest(unittest.TestCase):
    """A status row keeps every word: it wraps instead of being cut."""

    def plain(self, line):
        return "".join(text for _style, text in line)

    def test_a_row_that_fits_stays_on_one_line(self):
        lines = _wrap_status_fragments([("", " 4 fields   1 in the query")], 80)

        self.assertEqual([self.plain(line) for line in lines], [" 4 fields   1 in the query"])

    def test_a_part_that_fits_a_row_of_its_own_is_kept_whole(self):
        fragments = [
            ("", " 4 fields   1 in the query"),
            ("class:status.warn", "   "),
            ("class:hotkey", "Ctrl+C"),
            ("class:status.warn", " again to quit"),
        ]

        lines = _wrap_status_fragments(fragments, 30)

        self.assertEqual(
            [self.plain(line) for line in lines],
            [" 4 fields   1 in the query", " Ctrl+C again to quit"],
        )

    def test_a_part_too_long_for_the_row_is_broken_at_its_spaces(self):
        text = " Will run: python C:/work/export.py --login ABC-DEV-UAT"

        lines = _wrap_status_fragments([("", text)], 30)

        self.assertEqual(" ".join(self.plain(line) for line in lines).split(), text.split())
        self.assertGreater(len(lines), 1)

    def test_a_key_keeps_its_style_on_every_row(self):
        fragments = [
            ("", " {arrows} move the bar and "),
            ("class:hotkey", "F8"),
            ("", " goes to the next one"),
        ]

        lines = _wrap_status_fragments(fragments, 20)

        self.assertGreater(len(lines), 1)
        for line in lines:
            for style, text in line:
                if text.strip() in ("arrows", "F8"):
                    self.assertEqual(style, "class:hotkey")

    def test_a_word_too_long_for_the_row_is_cut_short(self):
        lines = _wrap_status_fragments([("", " Will run: " + "x" * 100)], 40)

        self.assertTrue(self.plain(lines[-1]).endswith("..."))

    def test_a_row_that_needs_more_than_three_lines_is_cut_short(self):
        text = "   ".join(f"part {index} word" for index in range(20))

        lines = _wrap_status_fragments([("", text)], 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(self.plain(lines[-1]).endswith("..."))

    def test_no_line_is_wider_than_the_pane(self):
        text = "   ".join(f"part {index} word" for index in range(20))

        for width in (10, 20, 40, 80):
            for line in _wrap_status_fragments([("", text)], width):
                self.assertLessEqual(len(self.plain(line)), width)


class StatusLinesTest(unittest.TestCase):
    """The status control takes the rows its text needs."""

    def test_a_row_that_fits_is_one_row(self):
        control = StatusLines(lambda: [("", " 4 fields   1 in the query")])

        content = control.create_content(80, 3)

        self.assertEqual(content.line_count, 1)
        self.assertEqual(content.get_line(0), [("", " 4 fields   1 in the query")])

    def test_the_height_is_the_rows_the_text_needs(self):
        control = StatusLines(lambda: [("", " A one   B two   C three")])

        self.assertEqual(control.preferred_height(12, 3, False, None), 3)
```

Replace `StatusTailTest` with:

```python
class StatusTailTest(TuiTestCase):
    """A status row keeps its tail and loses no word: the row wraps instead."""

    async def main_tui(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive([ENTER, ENTER], settings=settings, history=history)

    async def test_a_row_too_long_for_one_row_keeps_every_word(self):
        tui = await self.main_tui()
        tui._status = (
            "Will run: python C:/work/export.py --login ABC-DEV-UAT "
            "--soql SELECT Id FROM Account"
        )
        tui._quit_armed = True

        rows = StatusLines(tui._status_text).create_content(40, 3)
        lines = [row_text(rows.get_line(index)) for index in range(rows.line_count)]

        self.assertGreater(len(lines), 1)
        self.assertEqual(
            " ".join(lines).split(),
            [*tui._status.split(), "Ctrl+C", "again", "to", "quit"],
        )
        self.assertNotIn("...", " ".join(lines))

    async def test_the_tail_sits_at_the_end_of_the_last_row(self):
        tui = await self.main_tui()
        tui._status = "Will run: python C:/work/export.py --login ABC-DEV-UAT"
        tui._quit_armed = True

        rows = StatusLines(tui._status_text).create_content(40, 3)
        lines = [row_text(rows.get_line(index)) for index in range(rows.line_count)]

        self.assertTrue(lines[-1].endswith("Ctrl+C again to quit"))

    async def test_a_row_with_no_tail_is_left_alone(self):
        tui = await self.main_tui()
        tui._status = "Will run: " + "x" * 10

        self.assertEqual(row_text(tui._status_text()), " Will run: xxxxxxxxxx")
```

Delete the whole `StatusRoomTest` class — `_status_room()` goes with it.

Replace the last two tests of `OptionRowKeysTest` with:

```python
    async def test_the_option_row_sits_above_the_hint_line(self):
        for chunks in ((), (F5,)):
            lines = await self.output_screen(chunks)
            flags_at = next(
                index for index, line in enumerate(lines) if "[ ] case" in line
            )
            hint_at = next(
                index for index, line in enumerate(lines) if "F8 next" in line
            )

            self.assertIn("F2 [ ] case", lines[flags_at])
            self.assertLess(flags_at, hint_at)

    async def test_the_tail_is_appended_whole(self):
        tui = await self.output_tui()
        tui._quit_armed = True

        row = row_text(tui._search_line_text())

        self.assertTrue(row.endswith("   Ctrl+C again to quit"))
        self.assertNotIn("...", row)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.WrapStatusFragmentsTest tests.test_tui.StatusLinesTest tests.test_tui.StatusTailTest`
Expected: FAIL — `ImportError: cannot import name 'StatusLines' from 'soqlrunner.tui'`.

- [ ] **Step 3: Write the implementation**

Add these module-level functions after `_wrap_hint_fragments()` in `soqlrunner/tui.py`:

```python
def _status_parts(fragments: StyleAndTextTuples) -> list[list[tuple[str, str]]]:
    """The parts of a status row: the ones the three spaces between them mark out."""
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
    return parts


def _status_words(part: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """The words of a part, every character keeping the style it was drawn in."""
    words: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    for style, character in part:
        if character == " ":
            if current:
                words.append(current)
                current = []
            continue
        current.append((style, character))
    if current:
        words.append(current)
    return words


def _cells_width(cells: list[tuple[str, str]]) -> int:
    """The columns the cells take."""
    return get_cwidth(_hint_text(cells))


def _wrap_status_fragments(
    fragments: StyleAndTextTuples, width: int
) -> list[StyleAndTextTuples]:
    """A status row broken into lines, every word kept.

    The parts are the ones the three spaces between them mark out, as they are
    for a hint, and a part that fits a row of its own is kept whole. A part too
    long for the row is broken at its spaces across rows, so no word is cut
    short. A row that needs more lines than HINT_ROWS has its last line cut
    with an ellipsis. Every line starts with a space, and the styles are the
    ones the text was written with.
    """
    base = fragments[0][0] if fragments else ""
    lines: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = [(base, " ")]
    used = 1

    def newline() -> None:
        nonlocal current, used
        lines.append(current)
        current = [(base, " ")]
        used = 1

    for part in _status_parts(fragments):
        words = _status_words(part)
        if not words:
            continue
        whole = sum(_cells_width(word) for word in words) + len(words) - 1
        if used > 1 and used + 3 + whole > width and 1 + whole <= width:
            newline()
        for position, word in enumerate(words):
            gap = 0 if used == 1 else (3 if position == 0 else 1)
            if used > 1 and used + gap + _cells_width(word) > width:
                newline()
                gap = 0
            if gap:
                current.extend([(base, " ")] * gap)
                used += gap
            current.extend(word)
            used += _cells_width(word)
    if used > 1 or not lines:
        lines.append(current)
    if len(lines) > HINT_ROWS:
        rest = [_strip_cells(line) for line in lines[HINT_ROWS - 1 :]]
        joined = [(base, " ")]
        for number, line in enumerate(rest):
            if number:
                joined.extend([(base, " ")] * 3)
            joined.extend(line)
        lines = [*lines[: HINT_ROWS - 1], joined]
    return [_clip_fragments(_hint_fragments(line), width) for line in lines]
```

Add this control right after `HintLines`:

```python
class StatusLines(UIControl):
    """Draws a status row wrapped to the width it is given.

    The row takes the rows it needs, up to HINT_ROWS, and no word is cut short
    before that.
    """

    def __init__(self, row: Callable[[], StyleAndTextTuples]) -> None:
        self._row = row

    def _rows(self, width: int) -> list[StyleAndTextTuples]:
        return _wrap_status_fragments(self._row(), width)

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

Replace `_status_row` and delete `_status_room`:

```python
    def _status_row(self, fragments: StyleAndTextTuples) -> StyleAndTextTuples:
        """A status row: its own text, then the tail, wrapped by the control."""
        return [*fragments, *self._status_tail()]
```

Change the layout so every status row and the main hint line take the rows they need:

```python
        main = HSplit(
            [
                Window(FormattedTextControl(self._title_text), height=1),
                OneThirdRow([self.login_box, self.history_box]),
                self.editor_box,
                Window(
                    StatusLines(self._status_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
```

and in the same way, in `output_view`, `fields_view`, `cell_view`, `objects_view` and `sql_view`, replace each

```python
                Window(FormattedTextControl(self._search_line_text), height=1),
```

with

```python
                Window(
                    StatusLines(self._search_line_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
```

doing the same for `self._fields_status_text`, `self._cell_legend_text`, `self._objects_status_text` and `self._sql_status_text`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.WrapStatusFragmentsTest tests.test_tui.StatusLinesTest tests.test_tui.StatusTailTest tests.test_tui.OptionRowKeysTest`
Expected: PASS.

- [ ] **Step 5: Run the whole module to catch the tests this moves**

Run in the background (about 440 seconds): `python -m unittest tests.test_tui`
Expected: OK. If a test fails, read it before changing anything: it is either a real regression, or a test that asserted the old cutting. The second kind is moved to the new behaviour — the row keeps every word and the tail is appended whole — and the move is named in the commit message.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: wrap a status row instead of cutting it short"
```

---

### Task 4: the README, the whole suite, then push

**Files:**
- Modify: `README.md` — one paragraph after the option-row paragraph in "Using it"

**Interfaces:**
- Consumes: the three commits from Tasks 1 to 3.
- Produces: `origin/main` at the same commit as `HEAD`.

- [ ] **Step 1: Add the README paragraph**

After the paragraph that ends `F5 [x] table   F6 [ ] all columns`.` add:

```markdown
Every key the tool names is drawn in bold bright cyan, so the keys on a hint
line read as keys to press. A status line that does not fit the terminal wraps
onto up to three rows instead of being cut short.
```

- [ ] **Step 2: Run the whole suite**

Run in the background (about 470 seconds): `python -m unittest discover -s tests -t .`
Expected: OK, with 1207 tests and 8 skips (1183 today, plus 27 new, less the 3 that went with the old behaviour), and no failures or errors.

- [ ] **Step 3: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the picked-out keys and the wrapping status lines"
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' \"$GITHUB_TOKEN\" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

---

## Notes from the build

The plan was followed task by task; these are the places where the build taught it something, recorded here so the document matches the code.

- **Task 2 normalised the SQL prompt lines further than the plan's code block.** `_sql_prompt_lines()` returns one row of fragments per line, and every line that carries the database's or the prefix's own words is built as plain text rather than through `_hotkey_fragments()`, so nothing the server or the settings say can be read as a key. A new `_indent_fragments()` puts the three spaces in front of a row, which the plan's block did not have.
- **Task 3 needed the main view's rows to be counted, not assumed.** `OneThirdRow` took `FIXED_ROWS` (3) as the rows the title, the status line and the hint line spend. The hint line now takes two rows at 80 columns, so the editor was squeezed by a row. `OneThirdRow` takes a `fixed_rows` callable and the Tui passes `_main_strip_rows(width)`, which counts the rows the status line and the hint line need at that width. `FIXED_ROWS` stays as the fallback.
- **The short-terminal threshold moved by one row.** At 80 columns the strip takes four rows, so a 12-row terminal no longer has room for the row of boxes; 13 rows still draws them. `MainLayoutTest` says so, and `test_twelve_rows_leaves_no_room_for_the_boxes` was added.
- **`test_a_long_query_is_wrapped_and_not_cut` no longer leans on the diff stream.** It searched the output buffer for the whole query and passed only because the unchanged rails between the editor's two rows were not written again. The rails are now stripped before the search.
- **The suite has 1208 tests, not the 1207 the plan predicted** — one more, the twelve-row test above.