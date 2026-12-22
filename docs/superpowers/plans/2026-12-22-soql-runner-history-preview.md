# History preview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** while the history box has the focus, the query editor shows the full text of the row under the bar — on entering the box and on every change of the selection — and the text the editor held comes back when the box is left without picking a query.

**Architecture:** `soqlrunner/tui.py` only. `_preview_history()` stops refusing to write over text that is not a preview and writes only while the history box has the focus; the first write over the user's own text keeps that text and the place of the cursor in a new `_browsing`; a new `_leave_history()` puts them back where the focus leaves the box without a pick; entering the box previews at once; Enter and F5 in the box forget the kept text.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`Application.layout.has_focus`, `TextArea`, `Buffer.cursor_position`), `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-history-preview-design.md`. It supersedes the history preview rules of `docs/superpowers/specs/2026-12-17-soql-runner-main-screen-and-fields-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The login box, the history filter and its fuzzy match, the keys of the history box, the history file and Ctrl+Delete do not change.
- The preview keeps its look: the whole query, wrapped, with the cursor at its start.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: the row under the bar always shows, and your text comes back

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Tui._preview`, `Tui._preview_history()`, `Tui._select_login()`, `Tui._select_history()`, `Tui.open_fields()`, `Tui.open_objects()`, and the `escape` bindings of the history box and the editor.
- Produces: `Tui._browsing: tuple[str, int] | None` and `Tui._leave_history() -> None`. Task 2 clears `_browsing` in `run_query()`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, in the `HistoryPreviewTest` class, replace these two methods:

```python
    async def test_a_query_typed_in_the_editor_is_left_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui.editor.text = "SELECT Id FROM Contact"
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Contact")
```

with

```python
    async def test_a_query_typed_in_the_editor_comes_back(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui.editor.text = "SELECT Id FROM Contact"
        tui._move_highlight(1)

        # The bar is in the box, so the row under it shows whatever the editor
        # held.
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

        tui._leave_history()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Contact")
```

and replace

```python
    async def test_a_query_picked_with_enter_is_left_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, ENTER, DOWN], settings=settings, history=history)

        # Enter took the newest query, so the bar moving on must not replace it.
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")
```

with

```python
    async def test_enter_keeps_the_row_that_was_picked(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, DOWN, ENTER, ESCAPE, UP, ESCAPE],
            settings=settings,
            history=history,
        )

        # Enter took the second row; back in the box the bar showed the first,
        # and leaving without picking brought the picked query back.
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
```

Then add these four methods to the end of the `HistoryPreviewTest` class:

```python
    async def test_esc_from_the_editor_shows_the_row_at_once(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, ENTER, "typed", ESCAPE], settings=settings, history=history
        )

        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_leaving_the_box_brings_the_text_and_the_cursor_back(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, ENTER, "typed", ESCAPE, ESCAPE],
            settings=settings,
            history=history,
        )

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contacttyped")
        self.assertEqual(
            tui.editor.buffer.cursor_position, len("SELECT Name FROM Contacttyped")
        )

    async def test_a_filter_that_matches_nothing_writes_nothing_and_still_restores(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, ENTER, "typed", ESCAPE, "zzz", ESCAPE],
            settings=settings,
            history=history,
        )

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contacttyped")

    async def test_f7_brings_the_text_back(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(
            settings,
            "ABC-DEV-UAT",
            "SELECT Id FROM Account",
            "SELECT Name FROM Contact",
        )

        tui = await self.drive(
            [ENTER, ENTER, "typed", ESCAPE, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contacttyped")
```

The rows are newest first, so row 0 is `SELECT Name FROM Contact` and row 1 is `SELECT Id FROM Account`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: FAIL. `test_a_query_typed_in_the_editor_comes_back` errors with `AttributeError: 'Tui' object has no attribute '_leave_history'`; `test_esc_from_the_editor_shows_the_row_at_once`, `test_leaving_the_box_brings_the_text_and_the_cursor_back` and `test_a_filter_that_matches_nothing_writes_nothing_and_still_restores` fail on the editor text. `test_enter_keeps_the_row_that_was_picked` and `test_f7_brings_the_text_back` pass already; they guard the new rule once it is in.

- [ ] **Step 3: Keep the editor's text while the box is browsed**

In `soqlrunner/tui.py`, in `Tui.__init__`, add these three lines immediately after `self._preview: str | None = None`:

```python
        # The editor text and the place of its cursor, kept while the history
        # box is browsed so that leaving the box without picking a query puts
        # them back. None when there is nothing to put back.
        self._browsing: tuple[str, int] | None = None
```

Replace the whole `_preview_history` method with:

```python
    def _preview_history(self) -> None:
        """Show the query under the history bar in the editor.

        It writes while the history box has the focus, whatever the editor
        holds. The first time it writes over text that is the user's own it
        keeps that text and the place of the cursor, so that leaving the box
        without picking a query can put them back.
        """
        if not self.app.layout.has_focus(self.history_filter):
            return
        if not self._history_matches:
            return
        if self._preview is None and self.editor.text and self._browsing is None:
            self._browsing = (self.editor.text, self.editor.buffer.cursor_position)
        text = self._history_matches[self._history_index].text
        self._preview = text
        self.editor.text = text
        self.editor.buffer.cursor_position = 0
```

Add this method immediately after `_preview_history`:

```python
    def _leave_history(self) -> None:
        """The focus has left the history box without a query being picked.

        Text kept on the way in goes back, with the cursor where it was. It is
        the user's own again, so the preview stops here.
        """
        if self._browsing is None:
            return
        text, position = self._browsing
        self._browsing = None
        self._preview = None
        self.editor.text = text
        self.editor.buffer.cursor_position = position
```

- [ ] **Step 4: Preview on the way in, and put the text back on the way out**

In `_select_login`, replace

```python
        if self._history_items:
            self.app.layout.focus(self.history_filter)
        else:
            self.app.layout.focus(self.editor)
```

with

```python
        if self._history_items:
            self.app.layout.focus(self.history_filter)
            self._preview_history()
        else:
            self.app.layout.focus(self.editor)
```

In `_select_history`, replace

```python
        # Enter takes the query, so from here on the text is the user's own.
        self._preview = None
```

with

```python
        # Enter takes the query, so from here on the text is the user's own.
        self._preview = None
        self._browsing = None
```

In `open_fields`, add `self._leave_history()` immediately before `self._view = "fields"`:

```python
        self._leave_history()
        self._view = "fields"
        self.app.layout.focus(self.fields_filter)
```

In `open_objects`, add `self._leave_history()` immediately before `self._view = "objects"`:

```python
        self._leave_history()
        self._view = "objects"
        self.app.layout.focus(self.objects_filter)
```

In `_build_key_bindings`, replace the history and editor escape bindings with:

```python
        @bindings.add("escape", filter=main & history)
        def _escape_history(event):
            self._leave_history()
            self.app.layout.focus(self.login_filter)

        @bindings.add("escape", filter=main & editor)
        def _escape_editor(event):
            # An empty history has nothing to pick, so the editor goes back to
            # the login box instead of into it.
            if self._history_items:
                self.app.layout.focus(self.history_filter)
                self._preview_history()
            else:
                self.app.layout.focus(self.login_filter)
```

The early returns of `open_fields` and `open_objects` — no tool configured, no login, no table, a problem with the tool — keep the focus in the history box, so they must not call `_leave_history()`.

- [ ] **Step 5: Run the preview tests**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: `OK` with 12 tests.

- [ ] **Step 6: Run the whole interface module**

The module takes about five minutes, so run it in the background and poll:

```bash
python -m unittest tests.test_tui
```

Expected: `OK`. If a test in another class fails because it relied on the old rule — a query typed in the editor staying put when the bar moves in the history box — change that test to the new rule and name it in the commit message. Do not weaken the new rule to keep an old test green.

- [ ] **Step 7: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: show the row under the history bar whenever the box has the focus'
```

---

### Task 2: F5 in the history box keeps the row that ran

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Tui._browsing` and `Tui._preview` from Task 1.
- Produces: nothing other modules use. `run_query()` forgets the kept text when the run starts in the history box.

- [ ] **Step 1: Write the failing tests**

Add these two methods to the end of the `HistoryPreviewTest` class in `tests/test_tui.py`:

```python
    async def test_f5_in_the_box_keeps_the_row_that_ran(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, ENTER, "typed", ESCAPE, F5, ESCAPE, ESCAPE, ESCAPE],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

        # F5 ran the row on show, so that row is the user's own now: browsing
        # again and leaving the box does not bring the typed text back.
        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_f5_in_the_editor_leaves_the_text_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive(
            [ENTER, ENTER, "typed", F5, ESCAPE],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

        self.assertEqual(tui.editor.text, "SELECT Name FROM Contacttyped")
        self.assertEqual(
            tui.editor.buffer.cursor_position, len("SELECT Name FROM Contacttyped")
        )
```

The keys of the first test: Enter picks the login, Enter picks the newest row, `typed` is typed after it, Esc goes to the history box, F5 runs the row on show, Esc leaves the output view, Esc goes back to the history box, Esc leaves it for the login box.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: FAIL — `test_f5_in_the_box_keeps_the_row_that_ran` finds `SELECT Name FROM Contacttyped` in the editor, because the text kept on the way into the box is still there and comes back when the box is left. `test_f5_in_the_editor_leaves_the_text_alone` passes; it guards the focus check in `_preview_history`, which keeps a run from the editor from writing the newest row over the query and moving the cursor to its start.

- [ ] **Step 3: Forget the kept text when a run starts in the box**

In `run_query` in `soqlrunner/tui.py`, add these four lines immediately before `self._open_output_view()`:

```python
        if self.app.layout.has_focus(self.history_filter):
            # F5 in the history box ran the row on show, so that row stays in
            # the editor and nothing is put back over it.
            self._browsing = None
            self._preview = None
```

Every earlier return in `run_query` — no login, no script, a blank query, a run already in progress, a bad parameter template — leaves the box as it was.

- [ ] **Step 4: Run the preview tests**

Run: `python -m unittest tests.test_tui.HistoryPreviewTest -v`

Expected: `OK` with 14 tests.

- [ ] **Step 5: Run the whole interface module**

```bash
python -m unittest tests.test_tui
```

Run it in the background and poll. Expected: `OK`.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: keep the row that F5 ran in the history box'
```

---

### Task 3: the README, the whole suite, and the push

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: nothing.
- Produces: nothing other modules use.

- [ ] **Step 1: Rewrite the preview paragraph**

In `README.md`, replace:

```markdown
While the bar is on a history row and the editor is empty, the whole query under the bar shows in
the editor, wrapped, and it follows every move of the bar. Text you type in the editor, or a query
you pick with Enter, ends the preview; it starts again when the editor is empty. Leaving the
history box with Esc leaves the previewed query in the editor.
```

with:

```markdown
While the history box has the focus, the whole query under the bar shows in the editor, wrapped,
and it follows every move of the bar; it is there as soon as the box is entered, whether a login
was just picked or Esc came from the editor. A query you typed or picked with Enter is put back,
with the cursor where it was, when you leave the box without picking: Esc, F7 or F8. Enter keeps
the row you picked, and F5 in the box runs the row on show and keeps it.
```

- [ ] **Step 2: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 3: Run the whole suite**

The suite takes about five minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 917 tests before this plan; the new ones are added to that.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the history preview that always shows the row'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
