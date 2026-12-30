# Ctrl+Space and Background Fetching in the SOQL Box — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ctrl+Space opens the completion list in the SOQL box, and while the box has the focus the tool fetches the lists the completion list lacks - the object list first, then the fields of the query's table - saying so in the hint and rebuilding an open list when the names arrive.

**Architecture:** One new key binding opens the list. A watcher started with the application's `before_render` looks every half second and, once the box has sat unchanged for a second, calls `_maybe_fetch()`, which starts the objects tool and then the schema tool through the runners the F7 and F8 pickers already use. Each attempt is remembered against the query text it was made at, so a failure is not tried again until the query changes. The drains of those runners drop the running note and call `_refresh_completions()`, which rebuilds an open list in place and keeps the marked name.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`KeyBindings`, `before_render`, `CompletionState`, `CompleteEvent`, `DynamicCompleter`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-ctrl-space-and-background-fetch-design.md`.
- Ctrl+Space is bound by the key prompt_toolkit reports for it, `c-@`, which is what Windows sends.
- In the SOQL box Ctrl+Space opens the list and marks the first name; with a list open it does nothing; it never arms a selection; it does not change the query text. Every other box keeps the key.
- `FETCH_PAUSE = 1.0` and `WATCH_SECONDS = 0.5`.
- A fetch runs only while the SOQL box has the focus on the main screen and a login is picked.
- The object list is fetched before the fields; the fields wait until the objects step is settled.
- Only one background fetch runs at a time, and it uses the runners of the F7 and F8 pickers, so a tool that is already running is never started again.
- A failed fetch writes nothing to the cache and is not tried again until the query text changes.
- The hint wording is exactly: `fetching the object list ...`, `fetching the fields of <table> ...`, `could not fetch the object list`, `could not fetch the fields of <table>`, `no objects tool is configured`, `no schema tool is configured`.
- An open list is rebuilt in place and keeps the marked name when it is still offered; a closed list stays closed; a rebuilt list with no names closes.
- The rules of the list, F7, F8 and the page keys are untouched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes in its last step.

---

### Task 1: Ctrl+Space opens the list

**Files:**
- Modify: `soqlrunner/tui.py` - the bindings of the list, after `_menu_page_down` (`soqlrunner/tui.py:3872`)
- Test: `tests/test_tui.py` - the constant `CTRL_SPACE` beside `CTRL_A` (`tests/test_tui.py:1681`) and four tests at the end of `EditorCompletionTest`

**Interfaces:**
- Consumes: `main`, `editor` and the other conditions of `_build_key_bindings`; `self.offered(tui)` and `self.marked(tui)` in `EditorCompletionTest`.
- Produces: a `c-@` binding for the editor; nothing later tasks need.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the constant directly after `CTRL_A = "\x01"`:

```python
CTRL_SPACE = "\x00"
```

Then add these four tests at the end of `EditorCompletionTest`:

```python
    async def test_ctrl_space_opens_the_list_and_marks_the_first_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Acco", DOWN, ENTER, CTRL_SPACE],
            settings=settings,
        )

        self.assertIn("Account", self.offered(tui))
        self.assertEqual(self.marked(tui), 0)

    async def test_ctrl_space_leaves_an_open_list_alone(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", DOWN, CTRL_SPACE],
            settings=settings,
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_ctrl_space_does_not_arm_a_selection(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", CTRL_SPACE],
            settings=settings,
        )

        self.assertIsNone(tui.editor.buffer.selection_state)

    async def test_ctrl_space_leaves_the_query_alone(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "SELECT Id", CTRL_SPACE], settings=settings)

        self.assertEqual(tui.editor.text, "SELECT Id")
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT Id"))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`

Expected: FAILED, two failures of 30 tests. `test_ctrl_space_opens_the_list_and_marks_the_first_name` fails with `AssertionError: 'Account' not found in []` and `test_ctrl_space_does_not_arm_a_selection` fails because a `SelectionState` is armed. The other two pass already: they are the guards that the change must not break.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, directly after the `_menu_page_down` binding, add:

```python
        # Ctrl+Space, which Windows sends as c-@. prompt_toolkit's own binding
        # for that key starts a selection, which is no use in the query.
        @bindings.add("c-@", filter=main & editor)
        def _menu_ctrl_space(event):
            if self.editor.buffer.complete_state is None:
                self.editor.buffer.start_completion(select_first=True)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`

Expected: PASS, 30 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: open the completion list with Ctrl+Space"
```

---

### Task 2: the lists the box fetches for itself

**Files:**
- Modify: `soqlrunner/tui.py`
  - the imports (`soqlrunner/tui.py:8-11`)
  - the module constants beside `COMPLETION_ROWS` (`soqlrunner/tui.py:138`)
  - the state of the Tui beside `_completion_held` (`soqlrunner/tui.py:737`)
  - the `Application` call (`soqlrunner/tui.py:1073`)
  - `_hint_text` (`soqlrunner/tui.py:1286`)
  - `_on_editor_changed` (`soqlrunner/tui.py:1844`)
  - the methods after `_page_completion` (`soqlrunner/tui.py:1879`)
  - `_drain_schema` (`soqlrunner/tui.py:2325`) and `_drain_objects` (`soqlrunner/tui.py:2810`)
- Test: `tests/test_tui.py` - `ToolRunner` and `EditorFetchTest` at the end of the file

**Interfaces:**
- Consumes: `self._runner_factory()`, `build_objects_argv`, `build_schema_argv`, `self._objects_problem`, `self._schema_problem`, `self._cache.objects`, `self._cache.fields`, `table_name`, `self._objects_runner`, `self._objects_login`, `self._schema_runner`, `self._schema_key`, `_drain_objects`, `_drain_schema`.
- Produces: `FETCH_PAUSE`, `WATCH_SECONDS`, `Tui._start_fetches(sender)`, `Tui._watch_fetches()`, `Tui._maybe_fetch()`, `Tui._fetch_busy()`, `Tui._fetch_settled(key)`, `Tui._fetch_objects(login)`, `Tui._fetch_fields(login, table)`, `Tui._fetch_hint()`, and the state `Tui._fetch_running`, `Tui._fetch_note`, `Tui._fetch_table`, `Tui._fetch_tried`, `Tui._watching`, `Tui._editor_changed_at`.

- [ ] **Step 1: Write the failing tests**

Add these at the end of `tests/test_tui.py`:

```python
class ToolRunner(FakeRunner):
    """A runner that prints the output of whichever tool was started."""

    def __init__(self, schema=SCHEMA_ROWS, objects=OBJECTS_ROWS, exit_code=0,
                 blocking=False):
        super().__init__(lines=(), exit_code=exit_code, blocking=blocking)
        self._schema = schema
        self._objects = objects

    def start(self, argv, cwd):
        self.lines = list(
            self._schema if "schema" in Path(argv[1]).name else self._objects
        )
        super().start(argv, cwd)


class EditorFetchTest(TuiTestCase):
    """The lists the box fetches for itself while a query is typed."""

    # The watcher looks every half second and waits a second of stillness, so
    # a fetch starts about a second and a half after the last keystroke.
    SETTLE = 3.5

    def tool_factory(self, schema=SCHEMA_ROWS, objects=OBJECTS_ROWS, exit_code=0,
                     blocking=False):
        def make():
            runner = ToolRunner(schema, objects, exit_code, blocking)
            self.runners.append(runner)
            return runner

        return make

    def started(self):
        """The scripts the runners were asked to run, in order."""
        return [
            Path(argv[1]).name
            for runner in self.runners
            for argv, _cwd in runner.calls
        ]

    def hint_text(self, tui):
        return "".join(text for _style, text in tui._hint_text())

    async def test_the_object_list_is_fetched_first_and_the_hint_says_so(self):
        settings = make_settings(self.tmp, schema=True, objects=True)

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account"],
            settings=settings,
            runner_factory=self.tool_factory(blocking=True),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), ["objects.py"])
        self.assertIn("fetching the object list", self.hint_text(tui))

    async def test_the_fields_follow_the_objects(self):
        settings = make_settings(self.tmp, schema=True, objects=True)

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account"],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), ["objects.py", "schema.py"])

    async def test_the_fields_of_the_query_table_are_fetched(self):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account"],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), ["schema.py"])
        self.assertIsNotNone(tui._cache.fields("ABC-DEV-UAT", "Account"))

    async def test_nothing_is_fetched_when_the_cache_holds_the_lists(self):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        await self.drive(
            [ENTER, "SELECT Id FROM Account"],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), [])

    async def test_nothing_is_fetched_when_the_box_does_not_have_the_focus(self):
        settings = make_settings(self.tmp, schema=True, objects=True)

        await self.drive(
            [ENTER, "SELECT Id FROM Account ", ESCAPE],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), [])

    async def test_a_failed_fetch_is_not_tried_again_until_the_query_changes(self):
        settings = make_settings(self.tmp, objects=True)

        tui = await self.drive(
            [ENTER, "SELECT Id"],
            settings=settings,
            runner_factory=self.tool_factory(exit_code=1),
            settle=self.SETTLE,
        )

        self.assertEqual(self.started(), ["objects.py"])
        self.assertIn("could not fetch the object list", self.hint_text(tui))
        self.assertTrue(tui._fetch_settled(("objects", "ABC-DEV-UAT")))

        tui.editor.text = "SELECT Id "

        self.assertFalse(tui._fetch_settled(("objects", "ABC-DEV-UAT")))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorFetchTest`

Expected: FAILED, four failures of 6 tests. No watcher exists, so no tool is ever started: the three tests that wait for one fail with `[] != ['objects.py']` or `[] != ['schema.py']`, and `test_a_failed_fetch_is_not_tried_again_until_the_query_changes` fails on the same assertion before it reaches `_fetch_settled`. The two tests that expect nothing to be fetched pass already: they are the guards that the change must not break.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, make these edits.

1. Add the import after `import threading`:

```python
import time
```

2. Directly after `COMPLETION_ROWS = 8`, add:

```python
# How long the box must sit unchanged before a list it lacks is fetched.
FETCH_PAUSE = 1.0
# How often the box is looked at for a list it lacks.
WATCH_SECONDS = 0.5
```

3. Directly after `self._completion_held = ""`, add:

```python
        # The lists the box fetches for itself. _fetch_running is the tool that
        # is out, _fetch_note what the hint says about a fetch that did not
        # work, and _fetch_table the table of a fields fetch. Every attempt is
        # remembered against the query text it was made at, so a failure is not
        # tried again until the query changes.
        self._fetch_running = ""
        self._fetch_note = ""
        self._fetch_table = ""
        self._fetch_tried: dict[tuple[str, ...], str] = {}
        self._watching = False
        self._editor_changed_at = time.monotonic()
```

4. In the `Application` call, add the hook that starts the watcher:

```python
            input=input if input is not None else create_key_input(),
            output=output,
            before_render=self._start_fetches,
        )
```

5. Replace the last line of `_hint_text` so that it carries the note:

```python
        hints.append("{Ctrl+Q} quit")
        fragments = _hotkey_fragments(" " + "   ".join(hints))
        note = self._fetch_hint()
        if note:
            fragments.append(("", f"   {note}"))
        return fragments
```

6. In `_on_editor_changed`, add the two lines that record the change and drop a failure note:

```python
    def _on_editor_changed(self, _buffer) -> None:
        if self._preview is not None and self.editor.text != self._preview:
            self._preview = None
        self._editor_changed_at = time.monotonic()
        self._fetch_note = ""
        self._refresh_status()
```

7. Directly after `_page_completion`, add the watcher and the two fetches:

```python
    def _start_fetches(self, _sender) -> None:
        """Start the watcher that fetches the lists the box lacks, once."""
        if self._watching:
            return
        self._watching = True
        self.app.create_background_task(self._watch_fetches())

    async def _watch_fetches(self) -> None:
        """Look for a list the box lacks, once the box has sat still."""
        while True:
            await asyncio.sleep(WATCH_SECONDS)
            if time.monotonic() - self._editor_changed_at < FETCH_PAUSE:
                continue
            self._maybe_fetch()

    def _fetch_busy(self) -> bool:
        """Whether a fetch of the box's own, or of a picker's, is still out."""
        if self._fetch_running:
            return True
        for runner in (self._schema_runner, self._objects_runner):
            if runner is not None and runner.is_running:
                return True
        return False

    def _fetch_settled(self, key: tuple[str, ...]) -> bool:
        """Whether a list is cached, or was tried for the query as it is now."""
        if key[0] == "objects":
            if self._cache.objects(key[1]) is not None:
                return True
        elif self._cache.fields(key[1], key[2]) is not None:
            return True
        return self._fetch_tried.get(key) == self.editor.text

    def _maybe_fetch(self) -> None:
        """Start the fetch of a list the box lacks: objects before fields."""
        if self._view != "main" or not self.app.layout.has_focus(self.editor):
            return
        if self._login is None or self._fetch_busy():
            return
        if not self._fetch_settled(("objects", self._login)):
            self._fetch_objects(self._login)
            return
        table = table_name(self.editor.text)
        if table is None:
            return
        if not self._fetch_settled(("fields", self._login, table)):
            self._fetch_fields(self._login, table)

    def _fetch_objects(self, login: str) -> None:
        """Start the objects tool for the box's own list, without a picker."""
        self._fetch_tried[("objects", login)] = self.editor.text
        entry = self.settings.objects
        if entry is None:
            self._fetch_note = "no objects tool is configured"
            return
        if self._objects_problem(entry) is not None:
            self._fetch_note = "could not fetch the object list"
            return
        runner = self._runner_factory()
        try:
            runner.start(
                build_objects_argv(entry, login), cwd=entry.resolved_path.parent
            )
        except (OSError, RuntimeError):
            self._fetch_note = "could not fetch the object list"
            return
        self._objects_runner = runner
        self._objects_login = login
        self._fetch_running = "objects"
        self._fetch_table = ""
        self.app.create_background_task(self._drain_objects())

    def _fetch_fields(self, login: str, table: str) -> None:
        """Start the schema tool for the box's own list, without a picker."""
        self._fetch_tried[("fields", login, table)] = self.editor.text
        entry = self.settings.schema
        if entry is None:
            self._fetch_note = "no schema tool is configured"
            return
        if self._schema_problem(entry) is not None:
            self._fetch_note = f"could not fetch the fields of {table}"
            return
        runner = self._runner_factory()
        try:
            runner.start(
                build_schema_argv(entry, login, table), cwd=entry.resolved_path.parent
            )
        except (OSError, RuntimeError):
            self._fetch_note = f"could not fetch the fields of {table}"
            return
        self._schema_runner = runner
        self._schema_key = (login, table)
        self._schema_table = table
        self._fetch_running = "fields"
        self._fetch_table = table
        self.app.create_background_task(self._drain_schema())

    def _fetch_hint(self) -> str:
        """What the hint line says about a fetch, when there is anything."""
        if self._fetch_running == "objects":
            return "fetching the object list ..."
        if self._fetch_running == "fields":
            return f"fetching the fields of {self._fetch_table} ..."
        return self._fetch_note
```

8. In `_drain_schema`, directly after the lines that write the cache, add the bookkeeping of a fetch the box made for itself:

```python
        if not note:
            self._cache.put_fields(key[0], key[1], lines)
            self._cache.save()
        if self._fetch_running == "fields":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("fields", *key)) == self.editor.text:
                self._fetch_note = f"could not fetch the fields of {key[1]}"
```

9. In `_drain_objects`, directly after the lines that write the cache, add the same for the object list:

```python
        if not note:
            self._cache.put_objects(key, lines)
            self._cache.save()
        if self._fetch_running == "objects":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("objects", key)) == self.editor.text:
                self._fetch_note = "could not fetch the object list"
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorFetchTest`

Expected: PASS, 6 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: fetch the lists the SOQL box lacks in the background"
```

---

### Task 3: an open list is rebuilt when a fetch returns

**Files:**
- Modify: `soqlrunner/tui.py`
  - the imports (`soqlrunner/tui.py:14-16`)
  - the methods after `_fetch_hint`
  - the two drains, where Task 2 added the bookkeeping
- Test: `tests/test_tui.py` - three more tests in `EditorFetchTest`

**Interfaces:**
- Consumes: `self.editor.buffer` (`complete_state`, `document`, `completer`), `CompletionState` from `prompt_toolkit.buffer`, `CompleteEvent` from `prompt_toolkit.completion`.
- Produces: `Tui._refresh_completions() -> None`.

- [ ] **Step 1: Write the failing tests**

Add these three tests at the end of `EditorFetchTest`, and the two helpers they use directly after `hint_text`:

```python
    def offered(self, tui):
        """The names in the list, or none when it is closed."""
        state = tui.editor.buffer.complete_state
        return [] if state is None else [item.text for item in state.completions]

    def marked(self, tui):
        """The place of the marked name, or None when none is marked."""
        state = tui.editor.buffer.complete_state
        return None if state is None else state.complete_index

    async def test_an_open_list_is_rebuilt_when_the_fields_come_back(self):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Re"],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertIn("Region__c", self.offered(tui))

    async def test_a_closed_list_stays_closed(self):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Re", ESCAPE],
            settings=settings,
            runner_factory=self.tool_factory(),
            settle=self.SETTLE,
        )

        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_the_mark_stays_on_the_name_it_was_on(self):
        settings = make_settings(self.tmp, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Re", DOWN], settings=settings
        )
        state = tui.editor.buffer.complete_state
        before = state.completions[state.complete_index].text

        tui._cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        tui._refresh_completions()

        state = tui.editor.buffer.complete_state
        self.assertIn("Region__c", [item.text for item in state.completions])
        self.assertEqual(state.completions[state.complete_index].text, before)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorFetchTest`

Expected: FAILED, two failures and one error of 9 tests. `test_an_open_list_is_rebuilt_when_the_fields_come_back` fails with `AssertionError: 'Region__c' not found in [...]` because the list still holds only what was cached when it was built; `test_the_mark_stays_on_the_name_it_was_on` errors with `AttributeError: 'Tui' object has no attribute '_refresh_completions'`. `test_a_closed_list_stays_closed` passes already: it is the guard that the change must not break.

- [ ] **Step 3: Write the implementation**

1. In `soqlrunner/tui.py`, add the two imports so that the block of prompt_toolkit imports reads:

```python
from prompt_toolkit.application import Application
from prompt_toolkit.buffer import CompletionState
from prompt_toolkit.clipboard import ClipboardData
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.filters import Condition
```

2. Directly after `_fetch_hint`, add:

```python
    def _refresh_completions(self) -> None:
        """Rebuild an open completion list from the cache, keeping the mark.

        The list is rebuilt for the word it was opened for, because a marked
        name is written into the query as it is marked and would otherwise be
        taken for a word the user typed. A list that is closed is left closed,
        and a list that comes back with no names in it closes.
        """
        buffer = self.editor.buffer
        state = buffer.complete_state
        if state is None:
            return
        document = state.original_document
        marked = None
        if state.complete_index is not None:
            marked = state.completions[state.complete_index].text
        completions = list(
            buffer.completer.get_completions(
                document, CompleteEvent(completion_requested=True)
            )
        )
        if not completions:
            buffer.complete_state = None
            self.app.invalidate()
            return
        index = None
        if marked is not None:
            index = next(
                (
                    place
                    for place, item in enumerate(completions)
                    if item.text == marked
                ),
                None,
            )
            if index is None:
                index = min(state.complete_index, len(completions) - 1)
        buffer.complete_state = CompletionState(
            original_document=document,
            completions=completions,
            complete_index=index,
        )
        buffer.go_to_completion(index)
        self.app.invalidate()
```

3. In `_drain_schema`, add the rebuild to the bookkeeping Task 2 left:

```python
        if self._fetch_running == "fields":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("fields", *key)) == self.editor.text:
                self._fetch_note = f"could not fetch the fields of {key[1]}"
            self._refresh_completions()
```

4. In `_drain_objects`, add it there as well:

```python
        if self._fetch_running == "objects":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("objects", key)) == self.editor.text:
                self._fetch_note = "could not fetch the object list"
            self._refresh_completions()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorFetchTest`

Expected: PASS, 9 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: rebuild an open completion list when a fetch returns"
```

---

### Task 4: the README, the whole suite, the push

**Files:**
- Modify: `README.md` - the key table of "Using it", the paragraph of "Completing names in the query", and a new section

**Interfaces:**
- Consumes: the commits of Tasks 1 to 3.
- Produces: the push.

- [ ] **Step 1: Add the key row**

In the key table of "Using it", directly after the row

```markdown
| PgUp / PgDn | editor | moves a page through the completion list while it is open |
```

add

```markdown
| Ctrl+Space | editor | opens the completion list and marks the first name |
```

- [ ] **Step 2: Rewrite the paragraph that says nothing is fetched**

In "Completing names in the query", replace the paragraph that begins "The list only uses what the cache already holds" with

```markdown
The list offers what the cache already holds, the entries F7 and F8 keep for a
day, and fetches what it lacks while you type. A query with no `FROM` in it yet
offers keywords and table names only, and a word inside a quoted string offers
nothing.
```

- [ ] **Step 3: Add the section**

Directly before the line `## Sending the table to SQL Server`, add

```markdown
## Fetching names while you type

While the SOQL box has the focus, the tool looks about once a second for a
list it cannot offer. When the login's object list is not cached, it starts
the objects tool; once that has come back, it starts the schema tool for the
table the query names, if those fields are not cached either. Nothing is
fetched while you are still typing, and a tool that is already running is
never started again: F7 and F8 share the same run.

The hint line ends with `fetching the object list ...` or `fetching the fields
of <table> ...` while one runs. When a list comes back and the completion list
is open, the list is rebuilt in place and the name you had marked stays
marked. A list you closed stays closed.

A tool that cannot be started, ends with an error, or prints no table writes
nothing to the cache. The hint says what could not be fetched, and it is not
tried again until the query changes.
```

- [ ] **Step 4: Run the tests of the change**

Run: `python -m unittest tests.test_tui.EditorCompletionTest tests.test_tui.EditorFetchTest`

Expected: PASS, 39 tests.

- [ ] **Step 5: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 6: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe Ctrl+Space and the background fetch"
```

- [ ] **Step 7: Run the whole suite**

Run in the background, for it takes about eight minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 8 skips. Do not push until it has finished and passed.

- [ ] **Step 8: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.

## Notes from the build

- `_refresh_completions()` rebuilds the list for `state.original_document`, not for the buffer's text, and calls `buffer.go_to_completion(index)` afterwards. prompt_toolkit writes a marked name into the query as it is marked, so the buffer's own text is the marked name and not the word the user typed; the first draft used it and the test that keeps a mark found the mistake.
- The comment that introduces the fetch state in Task 2 is written without backticks around the attribute names, which is how it was built.
- Ctrl+Space never reached the interface on Windows. The console sends it as a key record with no character, and prompt_toolkit's record reader drops a key with no character unless its virtual key code is in its own table, which the space bar is not. `console_input.ctrl_space_presses()` now turns that record into `Keys.ControlAt`, beside the helpers that already do the same for Ctrl+Enter, Ctrl with a digit and Shift+F8. The key binding in Task 1 was right; the key never arrived.
- The status row no longer shows `Will run: ...`. A parameter template that cannot be read still shows its `[error]`, because that is a fault in the configuration rather than a preview of the run.
- Ctrl+Space still showed nothing at `SELECT id, name from `, and so did Tab. The completer offered nothing when no word sat before the cursor, and prompt_toolkit resets the completion state when a completer yields nothing, so the key looked dead. `SchemaCompleter` now offers every name the source has when the list was asked for and no word is typed; typing still opens nothing, and a cursor inside a quoted string still offers nothing.