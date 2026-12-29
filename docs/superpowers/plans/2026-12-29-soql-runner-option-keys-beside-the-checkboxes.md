# Option keys beside the checkboxes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Put each option key on the output view's option row, directly in front of its own checkbox, remove the line under the row, and stop the hint line from naming the option keys, so every key is on screen once.

**Architecture:** `soqlrunner/tui.py` builds the option row from `_search_flags()` as styled fragments - the key in `class:hint`, a space, then the checkbox and its word in the row's own style. `_search_keys_text()` and the one-row window under the row go, and `_output_hint_text()` drops the option keys and keeps the rest.

**Tech Stack:** Python 3.12 on Windows, prompt_toolkit 3.0.53, unittest driven headless through a pipe input and a dummy output.

## Global Constraints

- Python 3.12, prompt_toolkit 3.0.53, no new dependencies.
- `pyodbc` is never imported at module level and no test imports it.
- Files are LF with `encoding="utf-8"`; no CR bytes; there is no `.gitattributes`.
- Tests live under `tests/`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- The full suite takes about 450 s, so run it in the background and poll; a single test class runs in the foreground.
- Commit as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`. One conventional line per commit. Push to `main`, no PR, no worktree.
- Plan checkboxes stay unticked.
- The option row keeps its tail - the quit hint and the copy note - and the tail still wins when the row is cut.

---

### Task 1: The key in front of its checkbox

**Files:**
- Modify: `soqlrunner/tui.py` (`_search_keys_text` and `_search_line_text` near line 1041; the `output_view` HSplit near line 675; `_output_hint_text` near line 1089)
- Test: `tests/test_tui.py` (`OptionRowKeysTest` at the end of the file, `OutputScopeKeysTest.test_the_hint_names_the_key`, `WrapHintTest.TABLE_HINT`)

**Interfaces:**
- Consumes: nothing new.
- Produces: `Tui._search_flags() -> list[tuple[str, str]]` (flag text, key) unchanged; `Tui._search_line_text() -> StyleAndTextTuples`, now a list of fragments whose `class:hint` ones are exactly the keys; `Tui._search_keys_text` no longer exists; `Tui._status_room() -> int` unchanged.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, replace the whole `OptionRowKeysTest` class with:

```python
class OptionRowKeysTest(TuiTestCase):
    """Each option's key stands on the row, directly in front of its checkbox."""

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

    async def test_every_key_stands_in_front_of_its_own_checkbox(self):
        for chunks in ((), (F5,)):
            tui = await self.output_tui(chunks)

            row = row_text(tui._search_line_text())

            for text, key in tui._search_flags():
                self.assertIn(f"{key} {text}", row)

    async def test_the_text_view_shows_four_keys(self):
        tui = await self.output_tui()

        row = row_text(tui._search_line_text())

        for key in ("F2", "F3", "F4", "F5"):
            self.assertEqual(row.count(key), 1)
        self.assertNotIn("F6", row)

    async def test_the_table_shows_five_keys(self):
        tui = await self.output_tui([F5])

        row = row_text(tui._search_line_text())

        for key in ("F2", "F3", "F4", "F5", "F6"):
            self.assertEqual(row.count(key), 1)

    async def test_the_keys_are_dim_and_the_boxes_are_not(self):
        tui = await self.output_tui()

        fragments = tui._search_line_text()

        self.assertEqual(
            [text for style, text in fragments if style == "class:hint"],
            ["F2", "F3", "F4", "F5"],
        )
        self.assertTrue(
            any(
                "[ ] case" in text
                for style, text in fragments
                if style != "class:hint"
            )
        )

    async def test_there_is_no_second_line_under_the_row(self):
        buffer = StringIO()

        await self.output_tui(output=PlainTextOutput(buffer))

        lines = buffer.getvalue().splitlines()
        flags_at = next(index for index, line in enumerate(lines) if "[ ] case" in line)

        self.assertIn("Enter next", lines[flags_at + 1])

    async def test_the_hint_line_does_not_repeat_the_option_keys(self):
        tui = await self.output_tui()

        hint = row_text(tui._output_hint_text())

        for word in ("case", "regex", "hide", "table"):
            self.assertNotIn(word, hint)
        for key in (
            "F8 next",
            "Shift+F8 previous",
            "Ctrl+S save",
            "Ctrl+X stop",
            "Esc back",
        ):
            self.assertIn(key, hint)

        tui = await self.output_tui([F5])

        hint = row_text(tui._output_hint_text())

        self.assertNotIn("all columns", hint)
        for key in (
            "Enter cell",
            "F8 next",
            "Shift+F8 previous",
            "Ctrl+S save",
            "Ctrl+X stop",
            "Ctrl+Left/Right width",
            "Ctrl+0/F9 auto",
            "F10 true/false",
            "F1 sort",
            "F12 clear filters",
            "Esc back",
        ):
            self.assertIn(key, hint)

    async def test_the_tail_still_wins(self):
        tui = await self.output_tui()
        tui._quit_armed = True

        with mock.patch.object(
            tui.app.output, "get_size", return_value=Size(rows=40, columns=40)
        ):
            row = row_text(tui._search_line_text())

        self.assertTrue(row.endswith("   Ctrl+C again to quit"))
        self.assertIn("...", row)
```

In `OutputScopeKeysTest`, the hint no longer names the key, so the test that asserted it moves to the row:

```python
    async def test_the_row_names_the_key(self):
        tui = await self.table([])

        self.assertIn("F6 [ ] all columns", row_text(tui._search_line_text()))
```

In `WrapHintTest`, the table hint loses its option keys:

```python
    TABLE_HINT = (
        " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.OptionRowKeysTest tests.test_tui.OutputScopeKeysTest tests.test_tui.WrapHintTest`
Expected: FAIL - the row holds `[ ] case` with no key in front of it, the hint still names `F2 case` and `F6 all columns`, and the line under the row is still drawn.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, delete `_search_keys_text` and rewrite `_search_line_text`:

```python
    def _search_line_text(self) -> StyleAndTextTuples:
        view = self._output_view
        fragments: StyleAndTextTuples = [("", " ")]
        for index, (text, key) in enumerate(self._search_flags()):
            if index:
                fragments.append(("", "   "))
            fragments.append(("class:hint", key))
            fragments.append(("", f" {text}"))
        rest = f"   {view.match_count()} matches"
        if view.table:
            rest += "   arrows move the bar"
            summary = view.filter_summary()
            if summary:
                rest += f"   filter {summary}"
            summary = view.sort_summary()
            if summary:
                rest += f"   {summary}"
        note = view.error or view.message
        if note:
            rest += f"   {note}"
        fragments.append(("", rest))
        return self._status_row(fragments)
```

In the `output_view` HSplit, take the keys window out, so the output box gets its row back:

```python
                Window(FormattedTextControl(self._search_line_text), height=1),
                Window(
                    HintLines(self._output_hint_text),
```

`_output_hint_text` drops the option keys and keeps the rest:

```python
        if self._output_view.table:
            return [
                (
                    "class:hint",
                    " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
                    "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
                    "F10 true/false   F1 sort   F12 clear filters   Esc back",
                )
            ]
        return [
            (
                "class:hint",
                " Enter next   F8 next   Shift+F8 previous   Ctrl+S save   "
                "Ctrl+X stop   Esc back",
            )
        ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.OptionRowKeysTest tests.test_tui.OutputScopeKeysTest tests.test_tui.WrapHintTest`
Expected: OK. Then run in the background and poll: `python -m unittest tests.test_tui tests.test_console_input`
Expected: OK, with the same 8 skips as before.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: put each option key on the row in front of its checkbox'
```

---

### Task 2: README, the whole suite, push

**Files:**
- Modify: `README.md` (the paragraph under the output view's key table)

**Interfaces:**
- Consumes: the row from Task 1.
- Produces: nothing other tasks use.

- [ ] **Step 1: Describe the row**

Replace the paragraph that describes the line under the option row with:

```
The option row names the key that flips each box in front of it, as
`F2 [x] case   F3 [ ] regex   F4 [ ] hide   F5 [x] table   F6 [ ] all columns`.
```

- [ ] **Step 2: Run the whole suite**

Run in the background and poll: `python -m unittest discover -s tests -t .`
Expected: OK with 8 skips; the last full run was 1163 tests, and this plan replaces the nine tests of `OptionRowKeysTest` with seven.

- [ ] **Step 3: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the option keys on the option row'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

- [ ] **Step 4: Check the line endings**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []`.