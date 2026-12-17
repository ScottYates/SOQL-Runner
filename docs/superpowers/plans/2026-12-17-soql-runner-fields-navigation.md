# Field Picker Navigation and Select All Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the F7 field picker, Up and Down move the bar one row inside the visible page, PageUp and PageDown move a screen at a time, and Ctrl+A ticks or unticks every field shown.

**Architecture:** The fields list stops deriving its window from the highlighted index and keeps its own `_schema_top`, moving it only when the bar would leave the pane. The pane height is recorded on each draw, so the key handlers know what one screen is. Select all works on `_schema_matches`, the rows on screen, and never touches a field already in the query.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-17-soql-runner-fields-navigation-design.md`.
- No new dependency.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` with LF line endings, which is what every tracked file in this repository uses. There is no `.gitattributes`; do not run the CRLF normaliser the older plans mention.
- The login and history boxes keep `_slice_start`; only the fields view changes.
- One conventional commit per task, pushed to `main` once that task's tests pass.
- Never append `2>&1` to a `python -m unittest` command; PowerShell 5.1 has no `&&`.
- In this sandbox pip's default mirror refuses connections; install with `pip install --index-url https://pypi.org/simple -r requirements.txt` before running the suite.

---

### Task 1: the bar moves inside the page

**Files:**
- Modify: `soqlrunner/tui.py` (`__init__` schema state, the properties after `fields_ticks`, `_fields_rows`, `_field_rows`, `_move_field`, `_jump_field`, `_refresh_fields_matches`, `_show_fields`)
- Modify: `README.md` (the field picker key table)
- Test: `tests/test_tui.py` (module helpers after `SPACE = " "`, new cases at the end of `FieldsViewTest`)

**Interfaces:**
- Consumes: `self._schema_matches`, `self._schema_index`, `self._schema_top`, `self._schema_state`, `self._schema_fields`, `self._schema_by_name`.
- Produces: `Tui._schema_height: int` (1 until the pane has been drawn), the read-only properties `Tui.fields_top -> int` and `Tui.fields_height -> int`, `Tui._reveal_field() -> None`, `Tui._move_field(step: int) -> None` (the bar moves inside the window), `Tui._jump_field(last: bool) -> None` (the window goes to the top or the bottom). The test helpers `schema_rows(count, first="Id") -> list[str]` and `selected_row(rows) -> int | None` live at module level in `tests/test_tui.py`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add these helpers directly after `SPACE = " "`:

```python
def schema_rows(count, first="Id"):
    """A schema table with `count` fields, so paging has room to work."""
    rows = [
        "API Name   Type       Length  Required  Custom  Label",
        "------------------------------------------------------",
    ]
    for number in range(count):
        name = first if number == 0 else f"Field_{number:02d}"
        rows.append(f"{name}  string  255  False  False  {name}")
    return rows


def selected_row(rows):
    """Where the highlighted row sits in a drawn list, or None."""
    for offset, row in enumerate(rows):
        if any("row.selected" in style for style, _text in row):
            return offset
    return None
```

Then add these cases at the end of `FieldsViewTest`, before `class RealSchemaToolTest`:

```python
    async def test_down_moves_the_bar_inside_the_page(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)  # the pane is five rows tall
        tui._move_field(1)
        tui._move_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 2)
        self.assertIn("Id", row_text(rows[0]))

    async def test_the_window_scrolls_only_when_the_bar_reaches_the_bottom(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(4):
            tui._move_field(1)

        self.assertEqual(tui.fields_index, 4)
        self.assertEqual(tui.fields_top, 0)

        tui._move_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 1)
        self.assertEqual(selected_row(rows), 4)

    async def test_up_scrolls_the_window_back_at_the_top_edge(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(6):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 2)

        tui._move_field(-1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 2)
        self.assertEqual(selected_row(rows), 3)

        for _ in range(3):
            tui._move_field(-1)
        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 2)

        tui._move_field(-1)

        self.assertEqual(tui.fields_index, 1)
        self.assertEqual(tui.fields_top, 1)

    async def test_down_on_the_last_row_and_up_on_the_first_do_nothing(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._jump_field(True)
        last = tui.fields_index
        tui._move_field(1)

        self.assertEqual(tui.fields_index, last)
        self.assertEqual(tui.fields_top, 15)

        tui._jump_field(False)
        tui._move_field(-1)

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)

    async def test_home_and_end_take_the_window_to_the_top_and_bottom(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._jump_field(True)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 19)
        self.assertEqual(tui.fields_top, 15)
        self.assertEqual(selected_row(rows), 4)
        self.assertIn("Field_19", row_text(rows[4]))

        tui._jump_field(False)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 0)
        self.assertIn("Id", row_text(rows[0]))

    async def test_a_filter_puts_the_window_back_at_the_top(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(8):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 4)

        tui.fields_filter.text = "Field_1"

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)

    async def test_reopening_the_picker_puts_the_window_back_at_the_top(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(8):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 4)

        tui.open_fields()  # the schema is cached, so this opens at once

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: the seven new cases FAIL with `AttributeError: 'Tui' object has no attribute 'fields_top'`. The other cases still pass.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add the recorded height to `__init__` directly after `self._schema_top = 0`:

```python
        # How many rows the pane holds, known only once it has been drawn.
        self._schema_height = 1
```

Add the two properties directly after the `fields_ticks` property:

```python
    @property
    def fields_top(self) -> int:
        return self._schema_top

    @property
    def fields_height(self) -> int:
        return self._schema_height
```

Record the height at the top of `_fields_rows`, before the `loading` check:

```python
        # The pane's own height is only known here, so it is kept for the keys
        # that move by a page.
        self._schema_height = max(1, height)
```

Replace the body of `_field_rows` so the window comes from `_schema_top` rather than from the index:

```python
    def _field_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        matches = self._schema_matches
        if not matches:
            return [[("", "   (no match)")]]
        top = self._schema_top
        name_width = min(max(len(field.api_name) for field in self._schema_fields), 40)
        type_width = min(max(len(field.type) for field in self._schema_fields), 16)
        rows = []
        for offset, match in enumerate(matches[top : top + height]):
            field = self._schema_by_name[match.text]
            rows.append(
                self._field_row(
                    field,
                    top + offset == self._schema_index,
                    width,
                    name_width,
                    type_width,
                )
            )
        return rows
```

Replace `_move_field` and `_jump_field` with these, and add `_reveal_field` above them:

```python
    def _reveal_field(self) -> None:
        """Move the window only as far as it takes to show the bar."""
        height = self._schema_height
        most = max(len(self._schema_matches) - height, 0)
        top = min(max(self._schema_top, 0), most)
        if self._schema_index < top:
            top = self._schema_index
        elif self._schema_index >= top + height:
            top = self._schema_index - height + 1
        self._schema_top = min(max(top, 0), most)

    def _move_field(self, step: int) -> None:
        if self._schema_state == "failed":
            self._schema_top = max(0, self._schema_top + step)
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_matches)
        self._schema_index = min(max(self._schema_index + step, 0), max(count - 1, 0))
        self._reveal_field()

    def _jump_field(self, last: bool) -> None:
        if self._schema_state == "failed":
            # The rows clamp the offset to what fits, so a large number is
            # the bottom of the output.
            self._schema_top = 10**6 if last else 0
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_matches)
        if last:
            self._schema_index = max(count - 1, 0)
            self._schema_top = max(count - self._schema_height, 0)
        else:
            self._schema_index = 0
            self._schema_top = 0
```

Put the window back at the top whenever the matches are rebuilt, by adding `self._schema_top = 0` to `_refresh_fields_matches`. `_show_fields` calls it and `open_fields` already sets `_schema_top = 0`, so neither needs another change:

```python
    def _refresh_fields_matches(self) -> None:
        self._schema_matches = fuzzy_filter(
            self.fields_filter.text, [field.api_name for field in self._schema_fields]
        )
        self._schema_index = 0
        self._schema_top = 0
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: OK, 30 tests.

- [ ] **Step 5: Document the bar in the README**

In `README.md`, in the field picker key table, replace this row:

```
| Up / Down, Home / End | moves the highlight, jumps to the first or last row |
```

with these two:

```
| Up / Down | moves the highlight one row; the list scrolls only when the highlight reaches the top or bottom edge |
| Home / End | jumps to the first or last row, and takes the list to the top or the bottom |
```

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py README.md
git commit -m "feat: move the field picker bar inside the page"
git push origin main
```

---

### Task 2: page through the list

**Files:**
- Modify: `soqlrunner/tui.py` (`_page_field` next to `_move_field`, the fields key bindings, `_fields_hint_text`)
- Modify: `README.md` (the field picker key table)
- Test: `tests/test_tui.py` (two key constants after `SPACE = " "`, new cases at the end of `FieldsViewTest`)

**Interfaces:**
- Consumes: `Tui._schema_height`, `Tui._reveal_field()`, `Tui.fields_top`, `Tui.fields_height` from Task 1; the test helpers `schema_rows` and `selected_row`.
- Produces: `Tui._page_field(direction: int) -> None`, where `direction` is -1 for up and 1 for down, and the `pageup` and `pagedown` bindings in the fields view.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the two key constants directly after `SPACE = " "`:

```python
PAGE_UP = "\x1b[5~"
PAGE_DOWN = "\x1b[6~"
```

Then add these cases at the end of `FieldsViewTest`:

```python
    async def test_page_down_moves_one_screen_and_keeps_the_bar_in_place(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._move_field(1)
        tui._move_field(1)  # the bar sits on the third row of the page
        tui._page_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 7)
        self.assertEqual(tui.fields_top, 5)
        self.assertEqual(selected_row(rows), 2)

    async def test_page_up_moves_back_one_screen(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._move_field(1)
        tui._move_field(1)
        tui._page_field(1)
        tui._page_field(-1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 2)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 2)

    async def test_paging_stops_at_both_ends(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._page_field(-1)

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)

        for _ in range(10):
            tui._page_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 19)
        self.assertEqual(tui.fields_top, 15)
        self.assertEqual(selected_row(rows), 4)

    async def test_the_page_keys_move_one_screen(self):
        # The keys go through the real application, so the page is whatever
        # the pane was drawn at. The list is long enough that the window is
        # never clamped short of a full page.
        tui = await self.open_fields(
            chunks=[PAGE_DOWN],
            runner_factory=self.schema_runner(lines=schema_rows(400)),
        )

        self.assertEqual(tui.fields_index, tui.fields_height)
        self.assertEqual(tui.fields_top, tui.fields_index)

    async def test_paging_does_nothing_while_loading(self):
        tui = await self.open_fields(
            chunks=[PAGE_DOWN],
            runner_factory=self.schema_runner(blocking=True),
        )

        self.assertEqual(tui.fields_state, "loading")
        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)

    async def test_paging_scrolls_the_raw_output_when_the_tool_failed(self):
        lines = [f"line {number}" for number in range(40)]
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=lines, exit_code=1)
        )

        tui._fields_rows(5, 80)
        tui._page_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_state, "failed")
        self.assertEqual(tui.fields_top, 5)
        # The reason is the first line, so row five is the fifth printed line.
        self.assertIn("line 4", row_text(rows[0]))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: FAIL. The cases that call `_page_field` raise `AttributeError: 'Tui' object has no attribute '_page_field'`, and the key-driven cases fail because the index stays at 0.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add `_page_field` directly after `_move_field`:

```python
    def _page_field(self, direction: int) -> None:
        if self._schema_state == "failed":
            self._schema_top = max(0, self._schema_top + direction * self._schema_height)
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_matches)
        index = min(
            max(self._schema_index + direction * self._schema_height, 0),
            max(count - 1, 0),
        )
        moved = index - self._schema_index
        self._schema_index = index
        most = max(count - self._schema_height, 0)
        self._schema_top = min(max(self._schema_top + moved, 0), most)
        self._reveal_field()
```

Add the two bindings in the fields block, directly after the `end` binding:

```python
        @bindings.add("pageup", filter=fields)
        def _fields_page_up(event):
            self._page_field(-1)

        @bindings.add("pagedown", filter=fields)
        def _fields_page_down(event):
            self._page_field(1)
```

Change `_fields_hint_text` to:

```python
    def _fields_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Space tick   Enter insert   Esc cancel   Up/Down move   "
                "PgUp/PgDn page   Home/End jump   Ctrl+Q quit",
            )
        ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: OK, 36 tests.

- [ ] **Step 5: Document the page keys in the README**

In `README.md`, in the field picker key table, add this row directly after the `Home / End` row:

```
| PageUp / PageDown | moves the highlight one screen of rows, up or down |
```

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py README.md
git commit -m "feat: page through the field picker"
git push origin main
```

---

### Task 3: tick every field shown

**Files:**
- Modify: `soqlrunner/tui.py` (`_toggle_all_fields` next to `_toggle_field`, the fields key bindings, `_fields_hint_text`)
- Modify: `README.md` (the field picker key table)
- Test: `tests/test_tui.py` (the `CTRL_A` constant after `SPACE = " "`, new cases at the end of `FieldsViewTest`)

**Interfaces:**
- Consumes: `self._schema_matches`, `self._schema_present`, `self._schema_ticks`, `self._schema_state`, `self._schema_message`.
- Produces: `Tui._toggle_all_fields() -> None` and the `c-a` binding in the fields view.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add the key constant directly after `SPACE = " "`:

```python
CTRL_A = "\x01"
```

Then add these cases at the end of `FieldsViewTest`:

```python
    async def test_ctrl_a_ticks_every_field_shown(self):
        tui = await self.open_fields(chunks=[CTRL_A])

        # Id is already in the query, so it is never ticked.
        self.assertEqual(tui.fields_ticks, {"Name", "Amount__c", "Region__c"})
        self.assertEqual(tui.fields_message, "")

    async def test_ctrl_a_unticks_when_everything_shown_is_ticked(self):
        tui = await self.open_fields(chunks=[CTRL_A, CTRL_A])

        self.assertEqual(tui.fields_ticks, set())

    async def test_ctrl_a_ticks_only_the_rows_a_filter_shows(self):
        tui = await self.open_fields(chunks=["reg", CTRL_A])

        self.assertEqual(tui.fields_ticks, {"Region__c"})

    async def test_ctrl_a_leaves_ticks_the_filter_hides_alone(self):
        tui = await self.open_fields(chunks=[DOWN, SPACE, "reg", CTRL_A, CTRL_A])

        # Name was ticked before the filter and is hidden by it, so the second
        # Ctrl+A unticks only Region__c.
        self.assertEqual(tui.fields_ticks, {"Name"})

    async def test_ctrl_a_with_nothing_to_tick_does_nothing(self):
        tui = await self.open_fields(
            query="SELECT Id, Name, Amount__c, Region__c FROM Account",
            chunks=[CTRL_A],
        )

        self.assertEqual(tui.fields_ticks, set())

    async def test_ctrl_a_does_nothing_while_loading(self):
        tui = await self.open_fields(
            chunks=[CTRL_A],
            runner_factory=self.schema_runner(blocking=True),
        )

        self.assertEqual(tui.fields_state, "loading")
        self.assertEqual(tui.fields_ticks, set())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: FAIL. Every new case reports an empty `fields_ticks`, because nothing handles Ctrl+A yet.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add `_toggle_all_fields` directly after `_toggle_field`:

```python
    def _toggle_all_fields(self) -> None:
        if self._schema_state != "ready" or not self._schema_matches:
            return
        tickable = [
            match.text
            for match in self._schema_matches
            if match.text.lower() not in self._schema_present
        ]
        if not tickable:
            return
        if all(name in self._schema_ticks for name in tickable):
            for name in tickable:
                self._schema_ticks.discard(name)
        else:
            self._schema_ticks.update(tickable)
        self._schema_message = ""
```

Clearing the message is deliberate: it drops a stale note such as `Id is already in the query.`, exactly as Space does after a successful tick. No new message is set, so the tick count on the status line is the only feedback.

Add the binding in the fields block, directly after the `pagedown` binding:

```python
        @bindings.add("c-a", filter=fields)
        def _fields_toggle_all(event):
            self._toggle_all_fields()
```

Change `_fields_hint_text` to:

```python
    def _fields_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Space tick   Ctrl+A all   Enter insert   Esc cancel   "
                "Up/Down move   PgUp/PgDn page   Home/End jump   Ctrl+Q quit",
            )
        ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.FieldsViewTest -v`

Expected: OK, 42 tests.

- [ ] **Step 5: Document Ctrl+A in the README**

In `README.md`, in the field picker key table, add this row directly after the `Space` row:

```
| Ctrl+A | ticks every field shown, or unticks them when they are all ticked; with a filter it covers the matching rows only, and a field already in the query is never ticked |
```

Then add this sentence at the end of the field picker section:

```
While the picker is open Ctrl+A ticks fields instead of moving to the start of the filter line.
```

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py README.md
git commit -m "feat: tick every field shown with Ctrl+A"
git push origin main
```

---

### Task 4: final checks

**Files:**
- Modify: none expected.

**Interfaces:**
- Consumes: the whole suite.
- Produces: nothing.

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK with 7 skips, which are the Windows console input tests. 398 tests before this plan, 417 after it.

- [ ] **Step 2: Check the line endings of every file touched**

Run: `python -c "import pathlib,sys; bad=[p for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/tui.py tests/test_tui.py README.md`

Expected: prints `CR byte in: []` and exits 0.

- [ ] **Step 3: Check the tree**

Run: `git status -sb`

Expected: `## main...origin/main` with nothing to commit, because each task pushed its own commit.

- [ ] **Step 4: Report to the caller**

Report the suite count, that the bar now moves inside the page and the window follows it only at the edges, the page keys and Ctrl+A, and that the real console key path has not been exercised by machine.
