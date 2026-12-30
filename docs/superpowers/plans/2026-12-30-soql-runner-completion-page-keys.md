# Page Keys in the Completion List — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PgUp and PgDn move the mark a page through the completion list of the SOQL editor while that list is open.

**Architecture:** The Tui keeps the completion menu it already builds, so a new `_completion_rows()` can read how many rows the list was last drawn with, falling back to the list's maximum. `_page_completion(direction)` moves the mark by that many names with `Buffer.go_to_completion()`, clamping at both ends. Two bindings, `pageup` and `pagedown`, are filtered to the editor with the list open, so a closed list is untouched.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`CompletionsMenu`, `Buffer.go_to_completion`, `WindowRenderInfo`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-completion-page-keys-design.md`.
- A page is the number of rows the list is showing, at most eight, read from the list as last drawn; when that cannot be read, eight is used.
- The mark stops at the first and the last name; it does not wrap.
- With nothing marked, PgDn marks the first name and PgUp the last.
- With the list closed, PgUp and PgDn do nothing.
- The page keys of the login and history boxes, and of every other view, are untouched.
- The main hint line is not touched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan does not push. The page keys and the SOQL highlighting that follows are pushed together, after the second change has run the whole suite.

---

### Task 1: the page keys of the list

**Files:**
- Modify: `soqlrunner/tui.py`
  - the module constants beside `HINT_ROWS` (`soqlrunner/tui.py:127`)
  - the `Application` call that builds the menu (`soqlrunner/tui.py:1060`)
  - `_take_completion` (`soqlrunner/tui.py:1859`)
  - the bindings of the list, after `_menu_escape` (`soqlrunner/tui.py:3834`)
- Test: `tests/test_tui.py` — six new tests in `EditorCompletionTest`

**Interfaces:**
- Consumes: `self.editor.buffer.complete_state` (`completions`, `complete_index`), `Buffer.go_to_completion(index)`, the `menu_open` condition in `_build_key_bindings`, `self.offered(tui)` and `self.marked(tui)` in the test class.
- Produces: `COMPLETION_ROWS = 8`, `Tui._completion_menu`, `Tui._completion_rows() -> int`, `Tui._page_completion(direction: int) -> None`.

- [ ] **Step 1: Write the failing tests**

Add these six tests at the end of `EditorCompletionTest` in `tests/test_tui.py`:

```python
    async def test_page_down_marks_the_first_name_when_none_is_marked(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", PAGE_DOWN], settings=settings
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_page_up_marks_the_last_name_when_none_is_marked(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", PAGE_UP], settings=settings
        )

        self.assertEqual(self.marked(tui), len(self.offered(tui)) - 1)

    async def test_page_down_moves_the_mark_a_page(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", DOWN, PAGE_DOWN],
            settings=settings,
        )

        # The list is drawn eight rows tall and holds eleven names.
        self.assertEqual(self.marked(tui), 8)

    async def test_the_page_keys_stop_at_the_ends(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", PAGE_DOWN, PAGE_DOWN, PAGE_DOWN],
            settings=settings,
        )

        self.assertEqual(self.marked(tui), len(self.offered(tui)) - 1)

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", PAGE_UP, PAGE_UP, PAGE_UP],
            settings=settings,
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_a_page_uses_the_maximum_when_the_drawn_height_is_unknown(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", DOWN], settings=settings
        )
        tui._completion_menu.content.render_info = None

        tui._page_completion(1)

        self.assertEqual(self.marked(tui), 8)

    async def test_the_page_keys_do_nothing_when_no_list_is_open(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "zzz", PAGE_DOWN, PAGE_UP], settings=settings)

        self.assertEqual(tui.editor.text, "zzz")
        self.assertEqual(tui.editor.buffer.cursor_position, 3)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: FAILED — four failures and one error, of 26 tests. Nothing walks the list by page yet, so the mark never moves: `test_page_down_marks_the_first_name_when_none_is_marked`, `test_page_up_marks_the_last_name_when_none_is_marked`, `test_page_down_moves_the_mark_a_page` and `test_the_page_keys_stop_at_the_ends` fail, and `test_a_page_uses_the_maximum_when_the_drawn_height_is_unknown` errors with `AttributeError: 'Tui' object has no attribute '_completion_menu'`. `test_the_page_keys_do_nothing_when_no_list_is_open` passes already: prompt_toolkit's own PgUp and PgDn do nothing in a buffer with no history, so it is the guard that the change keeps that true.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, make these edits.

1. Beside `HINT_ROWS = 3`, add the list's maximum:

```python
# The most rows the completion list of the editor may show.
COMPLETION_ROWS = 8
```

2. Keep the menu on the Tui and hand it to the float. Replace

```python
        self.app = Application(
            layout=Layout(
                FloatContainer(
                    root,
                    floats=[
                        Float(
                            xcursor=True,
                            ycursor=True,
                            content=CompletionsMenu(max_height=8, scroll_offset=1),
                        )
                    ],
                ),
                focused_element=self.login_filter,
            ),
```

with

```python
        # The completion list, kept so the page keys can ask how many rows it
        # is showing.
        self._completion_menu = CompletionsMenu(
            max_height=COMPLETION_ROWS, scroll_offset=1
        )
        self.app = Application(
            layout=Layout(
                FloatContainer(
                    root,
                    floats=[
                        Float(xcursor=True, ycursor=True, content=self._completion_menu)
                    ],
                ),
                focused_element=self.login_filter,
            ),
```

3. Directly after `_take_completion`, add the two methods:

```python
    def _completion_rows(self) -> int:
        """How many rows the completion list is showing."""
        info = self._completion_menu.content.render_info
        if info is None:
            return COMPLETION_ROWS
        return max(1, info.window_height)

    def _page_completion(self, direction: int) -> None:
        """Move the mark in the completion list a page of its rows."""
        state = self.editor.buffer.complete_state
        if state is None or not state.completions:
            return
        last = len(state.completions) - 1
        index = state.complete_index
        if index is None:
            target = 0 if direction > 0 else last
        else:
            target = min(max(index + direction * self._completion_rows(), 0), last)
        self.editor.buffer.go_to_completion(target)
```

4. Directly after the `_menu_escape` binding, add the two page bindings:

```python
        @bindings.add("pageup", filter=main & editor & menu_open)
        def _menu_page_up(event):
            self._page_completion(-1)

        @bindings.add("pagedown", filter=main & editor & menu_open)
        def _menu_page_down(event):
            self._page_completion(1)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: PASS, 26 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: page through the completion list with PgUp and PgDn"
```

---

### Task 2: the README

**Files:**
- Modify: `README.md` — one row in the "Using it" key table and one paragraph in "Completing names in the query"

**Interfaces:**
- Consumes: the commit from Task 1.
- Produces: a commit; nothing is pushed here.

- [ ] **Step 1: Add the key row**

In the key table of "Using it", directly after the row

```markdown
| Tab | editor | opens the completion list, marks the first name and takes the marked one |
```

add

```markdown
| PgUp / PgDn | editor | moves a page through the completion list while it is open |
```

- [ ] **Step 2: Add the paragraph**

In "Completing names in the query", directly after the paragraph that begins "The list only uses what the cache already holds", add

```markdown
While the list is open, PgUp and PgDn move a page through it, as many names as
the list is showing, and stop at the first and the last name.
```

- [ ] **Step 3: Run the tests of the change**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: PASS, 26 tests.

- [ ] **Step 4: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: list the page keys of the completion list"
```
