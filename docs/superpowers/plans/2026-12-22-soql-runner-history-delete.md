# History delete Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+Delete in the history box removes the saved query under the bar at once and rewrites the history file straight away.

**Architecture:** `soqlrunner/history.py` gains `remove(login, query)`, which takes one query out of a login's list and says whether anything went. `soqlrunner/tui.py` gains `_delete_history_entry()`, bound to `c-delete` with the same condition as the other history keys: it reads the row under the bar, calls `remove`, reloads the list with the filter kept, keeps the bar on the row that slid up into its place, and saves the file.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`. No new dependencies.

## Global Constraints

- Design spec: `docs/superpowers/specs/2026-12-22-soql-runner-history-delete-design.md`.
- Files are written with `encoding="utf-8"` and LF line endings; no CR byte may appear in a file.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Tests live in `tests/` and use `unittest`; scratch files go under the git-ignored `tests/.tmp/`. Run them from the repo root with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- Ctrl+Delete removes the entry only while the history box has the focus. Delete on its own still edits the filter line, and Ctrl+Delete everywhere else is untouched.
- The row removed is the one under the bar, so with a filter only what is shown goes.
- The history file is rewritten immediately; a file that cannot be written leaves the entry deleted for the session and says so in the status line.
- The editor is never wiped, the column widths stay, and the other logins are untouched.
- Commit as the repo author with `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m '...'`. One commit per task. Push only in the last task.
- `prompt_toolkit` disappears when the sandbox resets. Reinstall before running the tests: `cd /workspace/SOQL-Runner && pip install --index-url https://pypi.org/simple --trusted-host pypi.org --trusted-host files.pythonhosted.org -r requirements.txt`.

---

### Task 1: taking one query out of the history

**Files:**
- Modify: `soqlrunner/history.py`
- Test: `tests/test_history.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `History.remove(login: str, query: str) -> bool`, which returns whether the query was there. Task 2 calls it.

- [ ] **Step 1: Write the failing test**

Append this class to the end of `tests/test_history.py`:

```python
class RemoveTest(HistoryTestCase):
    def test_an_entry_that_is_there_goes(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")

        self.assertTrue(store.remove("a@b.com", "one"))

        self.assertEqual(store.queries("a@b.com"), ["two"])

    def test_an_entry_that_is_not_there_leaves_the_list_alone(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")

        self.assertFalse(store.remove("a@b.com", "two"))
        self.assertFalse(store.remove("nobody", "one"))

        self.assertEqual(store.queries("a@b.com"), ["one"])

    def test_only_that_login_goes_and_the_widths_stay(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("c@d.com", "one")
        store.set_widths("a@b.com", {"Id": 12})

        store.remove("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), [])
        self.assertEqual(store.queries("c@d.com"), ["one"])
        self.assertEqual(store.widths("a@b.com"), {"Id": 12})

    def test_the_entry_is_gone_from_the_file_after_a_save(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")
        store.save()

        store.remove("a@b.com", "one")
        store.save()

        reloaded = history.History(self.path, limit=10)
        reloaded.load()
        self.assertEqual(reloaded.queries("a@b.com"), ["two"])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_history -v`

Expected: FAIL — the four new tests end in `AttributeError: 'History' object has no attribute 'remove'`.

- [ ] **Step 3: Write the method**

In `soqlrunner/history.py`, add this method to the `History` class immediately after `clear`:

```python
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_history -v`

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/history.py tests/test_history.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: take one query out of the history'
```

---

### Task 2: Ctrl+Delete in the history box

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `History.remove` from Task 1.
- Produces: `Tui._delete_history_entry()`, and the `c-delete` binding of the history box.

- [ ] **Step 1: Add the two key constants**

In `tests/test_tui.py`, add these two lines immediately after the line `CTRL_LEFT = "\x1b[1;5D"`:

```python
DELETE = "\x1b[3~"
CTRL_DELETE = "\x1b[3;5~"
```

- [ ] **Step 2: Write the failing test**

Append this class to the end of `tests/test_tui.py`:

```python
class HistoryDeleteTest(TuiTestCase):
    """Ctrl+Delete takes the query under the history bar out of the file."""

    def settings_and_history(self, *queries):
        settings = make_settings(self.tmp)
        return settings, self.history_with(settings, "ABC-DEV-UAT", *queries)

    def reloaded(self, settings):
        store = History(settings.history_path, settings.history_limit)
        store.load()
        return store

    async def test_ctrl_delete_removes_the_row_under_the_bar(self):
        settings, history = self.settings_and_history(
            "SELECT 1", "SELECT 2", "SELECT 3"
        )

        tui = await self.drive(
            [ENTER, CTRL_DELETE], settings=settings, history=history
        )

        # The list shows the newest first, so SELECT 3 was under the bar.
        self.assertEqual(
            [match.text for match in tui.history_matches], ["SELECT 2", "SELECT 1"]
        )
        self.assertEqual(tui.message, "Deleted 1 saved query from ABC-DEV-UAT.")
        self.assertEqual(
            self.reloaded(settings).queries("ABC-DEV-UAT"), ["SELECT 1", "SELECT 2"]
        )

    async def test_the_bar_stays_on_the_row_that_takes_its_place(self):
        settings, history = self.settings_and_history(
            "SELECT 1", "SELECT 2", "SELECT 3"
        )

        tui = await self.drive(
            [ENTER, DOWN, CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.history_index, 1)
        self.assertEqual(tui.history_matches[1].text, "SELECT 1")

    async def test_the_bar_moves_up_when_the_last_row_goes(self):
        settings, history = self.settings_and_history("SELECT 1", "SELECT 2")

        tui = await self.drive(
            [ENTER, DOWN, CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual([match.text for match in tui.history_matches], ["SELECT 2"])
        self.assertEqual(tui.history_index, 0)

    async def test_the_preview_follows_the_bar(self):
        settings, history = self.settings_and_history("SELECT 1", "SELECT 2")

        tui = await self.drive(
            [ENTER, CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.editor.text, "SELECT 1")

    async def test_the_editor_keeps_its_text_when_the_last_row_goes(self):
        settings, history = self.settings_and_history("SELECT 1")

        tui = await self.drive(
            [ENTER, CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(tui.editor.text, "SELECT 1")

    async def test_with_a_filter_only_the_visible_row_goes(self):
        settings, history = self.settings_and_history(
            "SELECT Alpha", "SELECT Beta", "SELECT Gamma"
        )

        tui = await self.drive(
            [ENTER, "gam", CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(
            self.reloaded(settings).queries("ABC-DEV-UAT"),
            ["SELECT Alpha", "SELECT Beta"],
        )

    async def test_a_filter_that_matches_nothing_does_nothing(self):
        settings, history = self.settings_and_history("SELECT 1")

        tui = await self.drive(
            [ENTER, "zzz", CTRL_DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.message, "")
        self.assertEqual(self.reloaded(settings).queries("ABC-DEV-UAT"), ["SELECT 1"])

    async def test_delete_on_its_own_still_edits_the_filter_line(self):
        settings, history = self.settings_and_history("SELECT 1")

        tui = await self.drive(
            [ENTER, "abc", LEFT, DELETE], settings=settings, history=history
        )

        self.assertEqual(tui.history_filter.text, "ab")

    async def test_ctrl_delete_does_nothing_in_the_login_box(self):
        settings, history = self.settings_and_history("SELECT 1")

        tui = await self.drive([CTRL_DELETE], settings=settings, history=history)

        self.assertEqual(tui.message, "")
        self.assertEqual(self.reloaded(settings).queries("ABC-DEV-UAT"), ["SELECT 1"])

    async def test_ctrl_delete_does_nothing_in_the_editor(self):
        settings, history = self.settings_and_history("SELECT 1", "SELECT 2")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_DELETE], settings=settings, history=history
        )

        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(
            self.reloaded(settings).queries("ABC-DEV-UAT"), ["SELECT 1", "SELECT 2"]
        )

    async def test_an_empty_history_does_nothing(self):
        settings = make_settings(self.tmp)
        history = History(settings.history_path, settings.history_limit)

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui._delete_history_entry()

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(tui.message, "")

    async def test_a_file_that_cannot_be_written_says_so(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("not a folder\n", encoding="utf-8")
        settings = replace(
            make_settings(self.tmp), history_path=blocker / "query-history.ini"
        )
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT 1", "SELECT 2")

        tui = await self.drive(
            [ENTER, CTRL_DELETE], settings=settings, history=history
        )

        self.assertIn("Could not save the history file", tui.message)
        self.assertEqual([match.text for match in tui.history_matches], ["SELECT 1"])
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui.HistoryDeleteTest -v`

Expected: FAIL — Ctrl+Delete does nothing, so the rows and the file stay as they were.

- [ ] **Step 4: Write the method**

In `soqlrunner/tui.py`, add this method immediately after `_select_history` and before `run_query`:

```python
    def _delete_history_entry(self) -> None:
        """Ctrl+Delete: take the query under the history bar out of the file."""
        if self._login is None or not self._history_matches:
            return
        query = self._history_matches[self._history_index].text
        if not self.history.remove(self._login, query):
            return
        index = self._history_index
        top = self._history_top
        self._reload_history()
        # The bar stays on the row that slid up into its place.
        self._history_index = min(index, max(len(self._history_matches) - 1, 0))
        self._history_top = _reveal(
            len(self._history_matches), self._history_index, top, self._history_height
        )
        self._preview_history()
        try:
            self.history.save()
        except OSError as exc:
            self._message = f"Could not save the history file: {exc}"
            self._refresh_status()
            return
        self._message = f"Deleted 1 saved query from {self._login}."
```

- [ ] **Step 5: Bind the key**

In `_build_key_bindings`, add this block immediately after the `_enter_history` binding:

```python
        # Ctrl+Delete takes the query under the bar out of the history file;
        # Delete on its own still edits the filter line.
        @bindings.add("c-delete", filter=main & history)
        def _delete_history(event):
            self._delete_history_entry()
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `python -m unittest tests.test_tui.HistoryDeleteTest -v`

Expected: `OK` with 12 tests.

- [ ] **Step 7: Run the interface tests**

Run: `python -m unittest tests.test_tui -v`

Expected: `OK`.

- [ ] **Step 8: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: delete a saved query with Ctrl+Delete'
```

---

### Task 3: the hint line, the README, the whole suite, and the push

**Files:**
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: the binding of Task 2.
- Produces: nothing other modules use.

- [ ] **Step 1: Write the failing test**

Append this method to the `HistoryDeleteTest` class in `tests/test_tui.py`:

```python
    async def test_the_hint_line_names_ctrl_delete(self):
        tui = await self.drive([])

        self.assertIn("Ctrl+Delete delete", row_text(tui._hint_text()))
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest tests.test_tui.HistoryDeleteTest -v`

Expected: FAIL — the hint line does not name the key yet.

- [ ] **Step 3: Name the key on the hint line**

In `_hint_text` in `soqlrunner/tui.py`, change the list of hints from:

```python
        hints = [
            "Enter select / down",
            "Esc up",
            "Ctrl+Enter run",
            "F5 run",
            "F7 fields",
            "F8 objects",
        ]
```

to:

```python
        hints = [
            "Enter select / down",
            "Esc up",
            "Ctrl+Enter run",
            "F5 run",
            "F7 fields",
            "F8 objects",
            "Ctrl+Delete delete",
        ]
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest tests.test_tui.HistoryDeleteTest -v`

Expected: `OK` with 13 tests.

- [ ] **Step 5: Name the key in the README**

In the key table of the "## Using it" section of `README.md`, add this row immediately after the row `| Enter | history | puts the highlighted query in the editor |`:

```markdown
| Ctrl+Delete | history | deletes the highlighted saved query and rewrites the history file |
```

Then, in the "## The history file" section, replace:

```markdown
Before a query is saved it is tidied: carriage returns are removed, trailing
```

with:

```markdown
Ctrl+Delete in the history box deletes the query under the bar and rewrites the
file at once. Delete on its own still edits the filter line.

Before a query is saved it is tidied: carriage returns are removed, trailing
```

- [ ] **Step 6: Check the files**

Run:

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/history.py soqlrunner/tui.py tests/test_history.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 7: Run the whole suite**

The suite takes about four and a half minutes, so run it in the background and poll:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. The suite had 847 tests before this plan; the new ones are added to that.

- [ ] **Step 8: Commit and push**

```bash
git add README.md soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: name Ctrl+Delete in the hint line and the README'
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0<TAB>0`.
