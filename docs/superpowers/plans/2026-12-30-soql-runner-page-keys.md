# Page Keys in the Login and History Boxes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PgUp and PgDn move the highlight a page in the login box and the history box, the only two list boxes that do not page today.

**Architecture:** A new `_page_highlight(direction)` moves the bar of whichever of the two boxes has the focus by that box's own height, reusing `_move_highlight()` so the clamping, the scrolling and the history preview behave exactly as they do for Up and Down. Two bindings, `pageup` and `pagedown`, are filtered to `main & (login | history)`, so the editor is untouched.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`KeyBindings`, `Condition`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-page-keys-design.md`.
- A page is the number of rows the focused box shows.
- The bar stops at the first and the last match; it does not wrap around.
- Paging moves within what the filter shows, exactly as Up and Down do.
- In the history box the preview in the editor follows the bar.
- The keys work only while the login box or the history box has the focus. In the editor PgUp and PgDn still do nothing.
- The main screen's hint line is not touched.
- No other key changes, and no other box changes.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Tests live in `tests/test_tui.py`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: the page keys in the two boxes

**Files:**
- Modify: `soqlrunner/tui.py` — `_page_highlight()` beside `_move_highlight()` (around `soqlrunner/tui.py:1821`); two bindings after the `end` binding in `_build_key_bindings` (around `soqlrunner/tui.py:3211`)
- Test: `tests/test_tui.py` — six new tests in `ListWindowTest` (the class at `tests/test_tui.py:1201`, which already has `many_logins()` and `many_queries(settings)`)

**Interfaces:**
- Consumes: `Tui._move_highlight(step: int)`, `Tui._login_height`, `Tui._history_height`, `self.login_filter`, `self.history_filter`; the test constants `PAGE_UP = "\x1b[5~"` and `PAGE_DOWN = "\x1b[6~"` (defined at `tests/test_tui.py:1606`, next to the field picker).
- Produces: `Tui._page_highlight(direction: int) -> None`, where `direction` is `-1` for PgUp and `1` for PgDn.

- [ ] **Step 1: Write the failing tests**

Add these six tests at the end of `ListWindowTest`:

```python
    async def test_page_down_moves_the_login_bar_a_page(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)  # the list is five rows tall
        tui._page_highlight(1)

        self.assertEqual(tui.login_index, 5)
        self.assertEqual(tui.login_top, 1)

        tui._page_highlight(-1)

        self.assertEqual(tui.login_index, 0)
        self.assertEqual(tui.login_top, 0)

    async def test_page_down_moves_the_history_bar_and_the_preview(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        tui._page_highlight(1)

        self.assertEqual(tui.history_index, 5)
        self.assertEqual(tui.editor.text, tui.history_matches[tui.history_index].text)

    async def test_the_page_keys_move_the_login_bar_a_page(self):
        tui = await self.drive([PAGE_DOWN], settings=self.many_logins())

        self.assertEqual(tui.login_index, tui._login_height)

        tui = await self.drive([PAGE_DOWN, PAGE_UP], settings=self.many_logins())

        self.assertEqual(tui.login_index, 0)

    async def test_the_page_keys_stop_at_the_ends(self):
        tui = await self.drive([PAGE_UP], settings=self.many_logins())

        self.assertEqual(tui.login_index, 0)

        tui = await self.drive(
            [PAGE_DOWN, PAGE_DOWN, PAGE_DOWN], settings=self.many_logins()
        )

        self.assertEqual(tui.login_index, 19)

    async def test_the_page_keys_move_within_the_matches(self):
        tui = await self.drive(
            ["LOGIN-1", PAGE_DOWN, PAGE_DOWN, PAGE_DOWN],
            settings=self.many_logins(),
        )

        self.assertLess(len(tui.login_matches), 20)
        self.assertEqual(tui.login_index, len(tui.login_matches) - 1)

    async def test_the_page_keys_leave_the_editor_alone(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER, ENTER, PAGE_DOWN, PAGE_UP],
            settings=settings,
            history=self.many_queries(settings),
        )

        self.assertEqual(tui.history_index, 0)
        self.assertEqual(tui.editor.text, tui.history_matches[0].text)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ListWindowTest`
Expected: FAIL — five of the six. The two tests that call the method fail with `AttributeError: 'Tui' object has no attribute '_page_highlight'`; the three that send the keys fail because the bar does not move. `test_the_page_keys_leave_the_editor_alone` passes already, because the editor has no page bindings today — it is the guard that the new bindings stay filtered to the two boxes.

- [ ] **Step 3: Write the implementation**

Add this method directly after `_move_highlight` and before `_jump_highlight` in `soqlrunner/tui.py`:

```python
    def _page_highlight(self, direction: int) -> None:
        """Move the highlight of the focused list a page of its rows."""
        if self.app.layout.has_focus(self.login_filter):
            self._move_highlight(direction * self._login_height)
        else:
            self._move_highlight(direction * self._history_height)
```

Add these two bindings directly after the `end` binding in `_build_key_bindings`:

```python
        @bindings.add("pageup", filter=main & (login | history))
        def _list_page_up(event):
            self._page_highlight(-1)

        @bindings.add("pagedown", filter=main & (login | history))
        def _list_page_down(event):
            self._page_highlight(1)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ListWindowTest`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: page the login and history boxes with PgUp and PgDn"
```

---

### Task 2: the README, the whole suite, then push

**Files:**
- Modify: `README.md` — one row in the "Using it" key table

**Interfaces:**
- Consumes: the commit from Task 1.
- Produces: `origin/main` at the same commit as `HEAD`.

- [ ] **Step 1: Add the README row**

In the key table of "Using it", directly after the row

```markdown
| Up / Down | login or history filter | moves the highlight |
```

add

```markdown
| PgUp / PgDn | login or history filter | moves the highlight a page |
```

- [ ] **Step 2: Run the whole suite**

Run in the background (about 480 seconds): `python -m unittest discover -s tests -t .`
Expected: OK, with 1214 tests and 8 skips (1208 today plus the 6 new ones), and no failures or errors.

- [ ] **Step 3: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 4: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: list the page keys of the login and history boxes"
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' \"$GITHUB_TOKEN\" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.