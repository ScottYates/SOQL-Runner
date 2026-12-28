# Option keys on F2 to F6 and the keys line Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the output view's option keys to F2 to F6 in checkbox order and the match keys to F8 / Shift+F8, drop Ctrl+R and F7 in the output view, and draw the key that flips each option under its own checkbox.

**Architecture:** `soqlrunner/tui.py` binds the new keys and draws a second one-row window under the option row, built from one `_search_flags()` list so the row and the line under it cannot drift apart. `soqlrunner/console_input.py` turns Shift+F8 into Escape then F8, the way it turns Shift+F3 today. No new modules, no new dependencies.

**Tech Stack:** Python 3.12 on Windows, prompt_toolkit 3.0.53, unittest driven headless through a pipe input and a dummy output.

## Global Constraints

- Python 3.12, prompt_toolkit 3.0.53, no new dependencies.
- `pyodbc` is never imported at module level and no test imports it.
- Files are LF with `encoding="utf-8"`; no CR bytes; there is no `.gitattributes`.
- Tests live under `tests/`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- The full suite takes about 433 s, so run it in the background and poll; a single test class runs in the foreground.
- Commit as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`. One conventional line per commit. Push to `main`, no PR, no worktree.
- Plan checkboxes stay unticked.
- The keys line belongs to the output view only and carries no tail of its own: no quit hint, no copy note.

---

### Task 1: Shift+F8 arrives as Escape then F8

**Files:**
- Modify: `soqlrunner/console_input.py:33-35` (the constant and its comment), `:98-115` (`shift_f3_presses`), `:271` (the call in `CtrlEnterReader._event_to_key_presses`)
- Test: `tests/test_console_input.py:19,26` (the import block), `:102-109` (the reader test), `:186-204` (`ShiftF3Test`)

**Interfaces:**
- Consumes: nothing.
- Produces: `VK_F8 = 0x77` and `shift_f8_presses(virtual_key_code: int, control_key_state: int) -> list[KeyPress] | None` in `soqlrunner.console_input`. Task 2 binds the pair `("escape", "f8")` to find-previous. `VK_F3` and `shift_f3_presses` are gone, and Shift+F3 is no longer special.

- [ ] **Step 1: Write the failing tests**

In `tests/test_console_input.py`, change the import block: `VK_F3,` becomes `VK_F8,` and `shift_f3_presses,` becomes `shift_f8_presses,`. Keep the list in its sorted order.

Replace the reader test:

```python
    def test_shift_f8_in_the_reader_becomes_escape_then_f8(self):
        keys = self.keys_for(
            virtual_key=VK_F8,
            char="\x00",
            control_state=ConsoleInputReader.SHIFT_PRESSED,
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.F8])
```

Replace the whole `ShiftF3Test` class:

```python
class ShiftF8Test(unittest.TestCase):
    """Shift+F8 has to be told from F8 before the interface can bind both."""

    def test_shift_f8_is_escape_then_f8(self):
        presses = shift_f8_presses(VK_F8, SHIFT_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Escape, Keys.F8])

    def test_f8_on_its_own_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, 0))

    def test_another_key_with_shift_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(0x41, SHIFT_PRESSED))

    def test_ctrl_shift_f8_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, SHIFT_PRESSED | CTRL_PRESSED))

    def test_alt_shift_f8_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, SHIFT_PRESSED | ALT_PRESSED))

    def test_shift_f3_is_no_longer_special(self):
        self.assertIsNone(shift_f8_presses(0x72, SHIFT_PRESSED))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_console_input`
Expected: FAIL at import with `ImportError: cannot import name 'VK_F8'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/console_input.py`, replace the constant and its comment:

```python
# The console reports Shift+F8 as a plain F8, and prompt_toolkit has no key
# name for it, so the pair Escape then F8 stands for it.
VK_F8 = 0x77
```

Replace the function:

```python
def shift_f8_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key presses for Shift+F8 on its own, or None for any other key.

    Without this F8 and Shift+F8 cannot be told apart, because the console
    reports both as F8 and prompt_toolkit has no Shift+F8. Escape followed by
    F8 is a pair prompt_toolkit already understands, and the interface binds
    it to find-previous. Ctrl and Alt are left alone, so Ctrl+Shift+F8 still
    reaches whatever the terminal does with it.
    """
    if virtual_key_code != VK_F8:
        return None
    if not control_key_state & SHIFT_PRESSED:
        return None
    if control_key_state & (CTRL_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(Keys.Escape, ""), KeyPress(Keys.F8, "")]
```

In `CtrlEnterReader._event_to_key_presses`, change the call to `presses = shift_f8_presses(ev.VirtualKeyCode, ev.ControlKeyState)`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_console_input`
Expected: OK (the reader test skips off Windows; `ShiftF8Test` runs everywhere).

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/console_input.py tests/test_console_input.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: read Shift+F8 as Escape then F8'
```

---

### Task 2: The option keys move to F2 to F6 and the match keys to F8 / Shift+F8

**Files:**
- Modify: `soqlrunner/tui.py` (`_build_key_bindings`, output-view bindings near lines 2928-3004; `_output_hint_text` near line 1054)
- Test: `tests/test_tui.py` (the key constants near lines 66-73, `OutputViewKeysTest`, `OutputBorderTest`, `CellDialogTest`, `ColumnWidthKeysTest`, `BooleanFilterKeysTest`, `SqlSaveTest`, `SortMarkerTest`, `HintOnScreenTest`, `SortKeysTest`, `OutputScopeKeysTest`, `MarkedColumnsTest`, `WrapHintTest`)

**Interfaces:**
- Consumes: `("escape", "f8")` from Task 1 for Shift+F8.
- Produces: the output view's bindings - `f2` match case, `f3` regex, `f4` hide, `f5` table, `f6` all columns (table only), `f8` next match, `s-tab` and `("escape", "f8")` previous match, `c-r` bound to nothing. Task 3 shows these key names under the checkboxes and must use the same strings: `F2`, `F3`, `F4`, `F5`, `F6`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, replace the Shift+F3 constant and its comment with:

```python
# Shift+F8 arrives as Escape then F8; see soqlrunner/console_input.py.
SHIFT_F8 = "\x1b" + F8
```

`CTRL_R` stays: the old key still has to be shown to do nothing. Delete `SHIFT_F3`; nothing else may use it.

In `OutputViewKeysTest`, move every key that moved. These tests turn the table on with `F6`; that key is now `F5`:

```python
    async def test_f5_turns_json_output_into_a_table(self):
        tui = await self.run_and_then(
            [F5],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['[{"Id": "1", "Name": "a"}]'])
            ),
        )

        self.assertTrue(tui.output_view.table)
        self.assertIn("Name", row_text(tui.output_view.rows(6, 40)[0]))
```

and `[F6, RIGHT, DOWN]` becomes `[F5, RIGHT, DOWN]`; `[F6, END]` and `[F6, END, HOME]` become `[F5, END]` and `[F5, END, HOME]`; `[F6, RIGHT, CTRL_END]` and `[F6, RIGHT, CTRL_END, CTRL_HOME]` become `[F5, RIGHT, CTRL_END]` and `[F5, RIGHT, CTRL_END, CTRL_HOME]`; `[F6, PAGE_DOWN]` becomes `[F5, PAGE_DOWN]`.

The match and regex tests become:

```python
    async def test_f8_moves_to_the_next_match(self):
        tui = await self.run_and_then(["o", F8, F8])

        self.assertEqual(tui.output_view.buffer.current().line_index, 1)

    async def test_shift_f8_moves_to_the_previous_match(self):
        tui = await self.run_and_then(["o", F8, F8, SHIFT_F8])

        self.assertEqual(tui.output_view.buffer.current().line_index, 0)

    async def test_f3_toggles_regex(self):
        tui = await self.run_and_then(["o|n", F3])

        self.assertTrue(tui.output_view.use_regex)
        self.assertGreater(tui.output_view.buffer.match_count(), 0)

    async def test_ctrl_r_no_longer_toggles_regex(self):
        tui = await self.run_and_then(["o|n", CTRL_R])

        self.assertFalse(tui.output_view.use_regex)
        self.assertEqual(tui.search_field.text, "o|n")
        self.assertFalse(tui.app.layout.is_searching)

    async def test_f8_steps_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F5, F8],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 1)

    async def test_shift_f8_steps_back_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F5, F8, SHIFT_F8],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 0)

    async def test_f3_toggles_regex_in_the_table(self):
        records = '[{"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["al.ha", F5, F3],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertTrue(tui.output_view.use_regex)
        self.assertEqual(tui.output_view.match_count(), 1)
```

`test_f3_no_longer_toggles_regex` is deleted: F3 is regex now, and `test_f3_toggles_regex` covers it.

Every other class that opens the table with `F6` moves to `F5`, and nothing else in those tests changes: `OutputBorderTest` (`[F6]` in `run_lines` calls), `CellDialogTest`, `ColumnWidthKeysTest` (including `[CTRL_RIGHT, ESCAPE, CTRL_ENTER, F6]` and `[ENTER, ENTER, CTRL_ENTER, F6, CTRL_0, ...]`), `BooleanFilterKeysTest`, `SqlSaveTest`, `SortMarkerTest`, `HintOnScreenTest`, `SortKeysTest`, `MarkedColumnsTest`. F5 and F8 in the main view, the fields picker and the objects picker stay as they are.

`OutputScopeKeysTest` moves from F7 to F6 and its `table()` helper from `F6` to `F5`:

```python
class OutputScopeKeysTest(TuiTestCase):
    """F6 in the output table switches between the bar's column and all of them."""
```

with `[ENTER, ENTER, CTRL_ENTER, F5, *chunks]` in `table()`, `test_f6_switches_to_all_columns` driving `[F6]`, `test_the_prompt_says_all_columns` and `test_the_search_line_shows_the_scope` driving `[F6]`, `test_the_hint_names_the_key` asserting `"F6 all columns"`, and `test_a_new_run_opens_column_limited` driving `[F6, ESCAPE, CTRL_ENTER, F5]`. Add one test for the dropped key:

```python
    async def test_f7_no_longer_switches_to_all_columns(self):
        tui = await self.table([F7])

        self.assertFalse(tui.output_view.search_all_columns)
```

In `MarkedColumnsTest`, `test_f7_still_means_every_column` becomes `test_f6_still_means_every_column` driving `[S_RIGHT, F6]`; its `self.table(...)` helper opens the table with `F5`.

In `WrapHintTest`, the table hint becomes:

```python
    TABLE_HINT = (
        " Enter cell   F8 next   Shift+F8 previous   F2 case   "
        "F3 regex   F4 hide   F5 table   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.OutputViewKeysTest tests.test_tui.OutputScopeKeysTest`
Expected: FAIL - `test_f5_turns_json_output_into_a_table` finds no table, `test_f8_moves_to_the_next_match` does not move, `test_f3_toggles_regex` leaves regex off, `test_ctrl_r_no_longer_toggles_regex` fails on the search that Ctrl+R starts.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, replace the output-view bindings in `_build_key_bindings`:

```python
        @bindings.add("f8", filter=output)
        def _find_next(event):
            self._output_view.next_match()

        @bindings.add("s-tab", filter=output)
        @bindings.add("escape", "f8", filter=output)
        def _find_previous(event):
            self._output_view.previous_match()

        @bindings.add("f3", filter=output)
        def _regex(event):
            self._output_view.toggle_regex()

        @bindings.add("f2", filter=output)
        def _match_case(event):
            self._output_view.toggle_match_case()

        @bindings.add("f4", filter=output)
        def _hide(event):
            self._output_view.toggle_hide()

        @bindings.add("f5", filter=output)
        def _table(event):
            self._output_view.toggle_table()

        # Ctrl+R used to be regex. It is dropped, and bound to nothing so that
        # prompt_toolkit's own reverse incremental search does not start in
        # the Find line.
        @bindings.add("c-r", filter=output)
        def _no_regex_key(event):
            pass
```

The all-columns binding, which sits further down among the table keys, becomes:

```python
        @bindings.add("f6", filter=output & table)
        def _all_columns(event):
            self._output_view.toggle_search_scope()
```

Nothing is left on `f3` for find-next, on `f6` for the table, or on `f7` in the output view. The `f7` bindings for the main view, the fields picker and the objects picker are untouched.

In `_output_hint_text`, the table hint becomes:

```python
                    " Enter cell   F8 next   Shift+F8 previous   F2 case   "
                    "F3 regex   F4 hide   F5 table   Ctrl+S save   "
                    "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
                    "F10 true/false   F1 sort   F6 all columns   "
                    "F12 clear filters   Esc back",
```

and the text hint:

```python
                " Enter next   F8 next   Shift+F8 previous   F2 case   "
                "F3 regex   F4 hide   F5 table   Ctrl+S save   "
                "Ctrl+X stop   Esc back",
```

- [ ] **Step 4: Run the tests to verify they pass**

Run in the background and poll: `python -m unittest tests.test_tui tests.test_console_input`
Expected: OK, with the same skips as before.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: move the option keys to F2 to F6 and the match keys to F8'
```

---

### Task 3: The key under each option checkbox

**Files:**
- Modify: `soqlrunner/tui.py` (`_status_row` and the new `_status_room` near line 884; `_search_line_text` near line 1030; the new `_search_flags` and `_search_keys_text` beside it; the `output_view` HSplit near line 670)
- Test: `tests/test_tui.py` (new classes `StatusRoomTest` and `OptionRowKeysTest`)

**Interfaces:**
- Consumes: the key names `F2`, `F3`, `F4`, `F5`, `F6` from Task 2.
- Produces: `Tui._search_flags() -> list[tuple[str, str]]` (flag text, key), `Tui._search_keys_text() -> StyleAndTextTuples`, `Tui._status_room() -> int`. `_search_line_text()` keeps its text exactly as it is; `_status_row()` keeps its behaviour exactly as it is.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_tui.py`:

```python
class StatusRoomTest(TuiTestCase):
    """A status row's own text is cut to the columns the tail leaves."""

    async def main_tui(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive([ENTER, ENTER], settings=settings, history=history)

    async def test_the_room_is_the_whole_row_without_a_tail(self):
        tui = await self.main_tui()

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=40)
        ):
            self.assertEqual(tui._status_room(), 40)

    async def test_the_room_is_the_row_less_the_tail(self):
        tui = await self.main_tui()
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=40)
        ):
            self.assertEqual(tui._status_room(), 40 - len("   Ctrl+C again to quit"))

    async def test_the_room_is_nothing_when_the_tail_fills_the_row(self):
        tui = await self.main_tui()
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=10)
        ):
            self.assertEqual(tui._status_room(), 0)


class OptionRowKeysTest(TuiTestCase):
    """The key that flips each option sits under its own checkbox."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    async def output_tui(self, chunks=(), output=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            output=output,
        )

    def assert_keys_under_flags(self, tui):
        flags = row_text(tui._search_line_text())
        keys = row_text(tui._search_keys_text())

        for text, key in tui._search_flags():
            column = flags.index(text)
            self.assertEqual(keys[column : column + len(key)], key)

    async def test_every_key_starts_under_its_own_flag_in_the_text_view(self):
        tui = await self.output_tui()

        self.assert_keys_under_flags(tui)

    async def test_every_key_starts_under_its_own_flag_in_the_table(self):
        tui = await self.output_tui([F5])

        self.assert_keys_under_flags(tui)

    async def test_the_text_view_shows_four_keys(self):
        tui = await self.output_tui()

        keys = row_text(tui._search_keys_text())

        for key in ("F2", "F3", "F4", "F5"):
            self.assertIn(key, keys)
        self.assertNotIn("F6", keys)

    async def test_the_table_adds_the_all_columns_key(self):
        tui = await self.output_tui([F5])

        self.assertIn("F6", row_text(tui._search_keys_text()))

    async def test_the_keys_are_drawn_in_the_hint_colour(self):
        tui = await self.output_tui()

        self.assertEqual(
            {style for style, _text in tui._search_keys_text()}, {"class:hint"}
        )

    async def test_the_flags_row_is_unchanged(self):
        tui = await self.output_tui()

        self.assertTrue(
            row_text(tui._search_line_text()).startswith(
                " [ ] case   [ ] regex   [ ] hide   [ ] table   "
            )
        )

        tui = await self.output_tui([F5])

        self.assertTrue(
            row_text(tui._search_line_text()).startswith(
                " [ ] case   [ ] regex   [ ] hide   [x] table   [ ] all columns   "
            )
        )

    async def test_the_keys_line_carries_no_tail(self):
        tui = await self.output_tui()
        tui._quit_armed = True
        tui._copy_failed = True

        keys = row_text(tui._search_keys_text())

        self.assertNotIn("Ctrl+C again to quit", keys)
        self.assertNotIn("Could not reach the clipboard", keys)

    async def test_a_cut_flags_row_takes_its_keys_with_it(self):
        tui = await self.output_tui()
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=30)
        ):
            flags = row_text(tui._search_line_text())
            keys = row_text(tui._search_keys_text())

        self.assertTrue(flags.endswith("   Ctrl+C again to quit"))
        # The tail takes 24 of the 30 columns, so the flags row shows six and
        # the keys line may not reach past them.
        self.assertLessEqual(len(keys), 6)
        self.assertNotIn("F3", keys)

    async def test_the_keys_line_is_drawn_under_the_flags_row(self):
        for chunks in ((), (F5,)):
            buffer = StringIO()

            await self.output_tui(chunks, output=PlainTextOutput(buffer))

            lines = buffer.getvalue().splitlines()
            flags_at = next(
                index for index, line in enumerate(lines) if "[ ] case" in line
            )

            self.assertIn("F2", lines[flags_at + 1])
            self.assertIn("F3", lines[flags_at + 1])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.StatusRoomTest tests.test_tui.OptionRowKeysTest`
Expected: FAIL with `AttributeError: 'Tui' object has no attribute '_status_room'` and `'Tui' object has no attribute '_search_keys_text'`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add `_status_room` beside `_status_row` and let `_status_row` use it:

```python
    def _status_room(self) -> int:
        """The columns a status row's own text may use."""
        width = self.app.output.get_size().columns
        tail = self._status_tail()
        if not tail:
            return width
        tail_width = sum(get_cwidth(text) for _style, text in tail)
        if tail_width >= width:
            return 0
        return width - tail_width

    def _status_row(self, fragments: StyleAndTextTuples) -> StyleAndTextTuples:
        """A status line: its own text cut short to leave room for the tail."""
        tail = self._status_tail()
        if not tail:
            return fragments
        room = self._status_room()
        if room <= 0:
            return _clip_fragments(tail, self.app.output.get_size().columns)
        return [*_clip_fragments(fragments, room), *tail]
```

Replace `_search_line_text` and add the two new methods beside it:

```python
    def _search_flags(self) -> list[tuple[str, str]]:
        """The option row's flags, each with the key that flips it."""
        view = self._output_view
        flags = [
            (f"[{'x' if view.match_case else ' '}] case", "F2"),
            (f"[{'x' if view.use_regex else ' '}] regex", "F3"),
            (f"[{'x' if view.hide_non_matching else ' '}] hide", "F4"),
            (f"[{'x' if view.table else ' '}] table", "F5"),
        ]
        if view.table:
            flags.append(
                (f"[{'x' if view.search_all_columns else ' '}] all columns", "F6")
            )
        return flags

    def _search_line_text(self) -> StyleAndTextTuples:
        view = self._output_view
        parts = "   ".join(text for text, _key in self._search_flags())
        parts += f"   {view.match_count()} matches"
        if view.table:
            parts += "   arrows move the bar"
            summary = view.filter_summary()
            if summary:
                parts += f"   filter {summary}"
            summary = view.sort_summary()
            if summary:
                parts += f"   {summary}"
        note = view.error or view.message
        if note:
            parts += f"   {note}"
        return self._status_row([("", " " + parts)])

    def _search_keys_text(self) -> StyleAndTextTuples:
        """The key under each flag, at the column where its own flag starts."""
        keys = [key.ljust(get_cwidth(text)) for text, key in self._search_flags()]
        line = " " + "   ".join(keys)
        return _clip_fragments([("class:hint", line)], self._status_room())
```

In the `output_view` HSplit, put the keys line directly under the flags row:

```python
                Window(FormattedTextControl(self._search_line_text), height=1),
                Window(FormattedTextControl(self._search_keys_text), height=1),
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.StatusRoomTest tests.test_tui.OptionRowKeysTest`
Expected: OK. Then run in the background and poll: `python -m unittest tests.test_tui tests.test_console_input`
Expected: OK, with the same skips as before.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: show the key that flips each option under its checkbox'
```

---

### Task 4: README, the whole suite, push

**Files:**
- Modify: `README.md` (the output view's key table near lines 199-219; the prose near lines 227, 229, 267, 289-291, 298)

**Interfaces:**
- Consumes: the keys from Task 2 and the keys line from Task 3.
- Produces: nothing other tasks use.

- [ ] **Step 1: Move the keys in the README**

In the output view's key table:

```
| F8 / Shift+F8 | next / previous match; Shift+Tab also goes back |
| F2 / F3 / F4 | match case, regex, hide non-matching lines |
| F5 | turns a JSON list of records into a table, and back |
| F6 | in the table, switches the search between the column under the bar and every column |
```

In the prose, `F7 searches every column instead` becomes `F6 searches every column instead`, `whatever F7 left behind` becomes `whatever F6 left behind`, `with F6;` becomes `with F5;`, `F3 moves to the next match and Shift+F3 to the previous one` becomes `F8 moves to the next match and Shift+F8 to the previous one`, `With no search running F3 and Shift+F3 do nothing` becomes `With no search running F8 and Shift+F8 do nothing`, and `press F6 to get the cursor back` becomes `press F5 to get the cursor back`. Every other `F7` and `F8` in the README belongs to the main view, the fields picker or the objects picker and stays.

- [ ] **Step 2: Describe the keys line**

Add this paragraph directly under the output view's key table, before `The table shows one column per top-level field`:

```
Under the option row, a dim line names the key that flips each box: F2 case,
F3 regex, F4 hide, F5 table and, while the table is on, F6 all columns.
```

- [ ] **Step 3: Run the whole suite**

Run in the background and poll: `python -m unittest discover -s tests -t .`
Expected: OK with the same 8 skips as the last full run, which was 1149 tests before this plan.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the option keys and the line under the option row'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

- [ ] **Step 5: Check the line endings**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py soqlrunner/console_input.py tests/test_tui.py tests/test_console_input.py README.md
```

Expected: `CR byte in: []`.