# SOQL Runner objects table Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the objects picker draws its list with the same `TableGrid` the data table uses, with the seven column names above a rule and a bar that moves across the columns.

**Architecture:** `soqlrunner/objects.py` gains the display names and a function that turns objects into the columns and rows a grid is built from. `soqlrunner/tui.py` keeps one `TableGrid` for the objects the filter currently matches, asks it for the rows instead of drawing its own, and hands the row and column keys to it.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, unittest. No new dependencies.

## Global Constraints

- Files are LF, written with `encoding="utf-8"`.
- No new dependencies.
- Tests live under `tests/` and run with `python -m unittest discover -s tests -t .`. Never append `2>&1` to a `python -m unittest` command.
- The table shows seven columns named `API Name`, `Label`, `Custom`, `Queryable`, `Createable`, `Updateable`, `Deletable`, with the flags drawn as `True` and `False`.
- `TableGrid` is reused as it stands. Nothing in `soqlrunner/tablegrid.py` is changed, copied or forked.
- The filter line, the box title, the loading line, the failed view and what Enter does with the object all stay as they are.
- The width keys (Ctrl+Left, Ctrl+Right, Ctrl+0, F9), the find keys (F3, Shift+F3, Ctrl+R, F2, F4) and the cell dialog are not brought over.
- Commits are made as the repo's author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: `COLUMNS` and `object_table`

**Files:**
- Modify: `soqlrunner/objects.py` — a new `COLUMNS` tuple and a new `object_table` function
- Test: `tests/test_objects.py` — a new `ObjectTableTest` class

**Interfaces:**
- Consumes: `Object` and `parse_objects`, already in `soqlrunner/objects.py`.
- Produces: `COLUMNS: tuple[str, ...]` and `object_table(objects: Iterable[Object]) -> tuple[list[str], list[list[str]]]`. Task 2 builds a grid from the pair it returns.

- [ ] **Step 1: Write the failing tests**

In `tests/test_objects.py`, change the import:

```python
from soqlrunner.objects import COLUMNS, Object, object_table, parse_objects
```

and add this class after `ParseObjectsTest`, before the `if __name__ == "__main__":` block:

```python
class ObjectTableTest(unittest.TestCase):
    def test_the_columns_are_the_seven_names_in_order(self):
        self.assertEqual(
            list(COLUMNS),
            [
                "API Name",
                "Label",
                "Custom",
                "Queryable",
                "Createable",
                "Updateable",
                "Deletable",
            ],
        )

    def test_an_object_becomes_one_row_of_seven_cells(self):
        columns, rows = object_table(
            [Object("Account", "Account", False, True, True, True, True)]
        )

        self.assertEqual(columns, list(COLUMNS))
        self.assertEqual(
            rows,
            [["Account", "Account", "False", "True", "True", "True", "True"]],
        )

    def test_the_rows_keep_the_order_of_the_objects(self):
        objects = parse_objects(SAMPLE)

        columns, rows = object_table(objects)

        self.assertEqual(len(rows), len(objects))
        self.assertEqual(
            [row[0] for row in rows], [item.api_name for item in objects]
        )
        self.assertEqual(rows[3][1], "Account Contact Relationship")

    def test_no_objects_gives_no_rows(self):
        columns, rows = object_table([])

        self.assertEqual(columns, list(COLUMNS))
        self.assertEqual(rows, [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_objects -v`

Expected: ERROR on every test in the module — `ImportError: cannot import name 'COLUMNS' from 'soqlrunner.objects'`.

- [ ] **Step 3: Add the names and the function**

In `soqlrunner/objects.py`, after the `HEADER` tuple, add:

```python
# The names drawn above the columns of the objects list. They are the header
# words the parser requires of the tool, written the way the example tool
# writes them.
COLUMNS = (
    "API Name",
    "Label",
    "Custom",
    "Queryable",
    "Createable",
    "Updateable",
    "Deletable",
)
```

and at the end of the module, after `parse_objects`, add:

```python
def object_table(objects: Iterable[Object]) -> tuple[list[str], list[list[str]]]:
    """The column names and the cell rows of these objects.

    The shape is the one `jsontable.table_data` returns, so a grid is built
    from it the same way: `TableGrid(*object_table(objects))`.
    """
    rows = [
        [
            item.api_name,
            item.label,
            str(item.custom),
            str(item.queryable),
            str(item.createable),
            str(item.updateable),
            str(item.deletable),
        ]
        for item in objects
    ]
    return list(COLUMNS), rows
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_objects -v`

Expected: OK, 21 tests — the 17 that were there and the 4 new ones.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/objects.py tests/test_objects.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: turn objects into table columns and rows'
```

---
### Task 2: The picker draws a table grid

**Files:**
- Modify: `soqlrunner/tui.py` — the imports, `_objects_grid`, `_refresh_objects_matches`, `open_objects`, `_drain_objects`, the `objects_index`, `objects_top` and `objects_height` properties, `_objects_rows`, `_move_object`, `_page_object`, `_jump_object` and `_choose_object`; `_object_rows`, `_object_row` and `_reveal_object` are deleted
- Test: `tests/test_tui.py` — a `selected_line` helper and `ObjectsViewTest`

**Interfaces:**
- Consumes: `COLUMNS` and `object_table(objects)` from Task 1; `TableGrid(columns, rows)`, whose `rows(height, width)`, `move_row(step)`, `page_row(direction)`, `jump_row(last)`, `row_index`, `top` and `row_count` this task uses.
- Produces: `Tui._objects_grid: TableGrid | None`, built by `_refresh_objects_matches` and `None` while the request is loading or has failed. Task 3 adds the column keys and the status line.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, add this helper right after `selected_row`:

```python
def selected_line(rows):
    """Where the bar sits in a drawn table, or None.

    The head of the selected column is marked as well, so the header line
    does not count.
    """
    for offset, row in enumerate(rows):
        for style, _text in row:
            if "cell.selected" in style and "table.header" not in style:
                return offset
    return None
```

In `ObjectsViewTest`, replace `test_the_list_appears_when_the_tool_ends` with:

```python
    async def test_the_list_appears_when_the_tool_ends(self):
        tui = await self.open_objects()

        self.assertEqual(tui.objects_state, "ready")
        rows = [row_text(row) for row in tui._objects_rows(10, 120)]
        # The header, its rule, then one line per object.
        self.assertEqual(len(rows), 5)
        self.assertIn("Account", rows[2])
        self.assertIn("True", rows[2])
        self.assertIn("Custom_Object__c", rows[4])
```

add this new test after it:

```python
    async def test_the_list_shows_the_column_names(self):
        tui = await self.open_objects()

        rows = [row_text(row) for row in tui._objects_rows(10, 120)]

        for name in (
            "API Name",
            "Label",
            "Custom",
            "Queryable",
            "Createable",
            "Updateable",
            "Deletable",
        ):
            self.assertIn(name, rows[0])
        self.assertTrue(rows[1].startswith("---"))
```

replace `test_the_filter_narrows_the_list` with:

```python
    async def test_the_filter_narrows_the_list(self):
        tui = await self.open_objects(chunks=["hist"])

        rows = [row_text(row) for row in tui._objects_rows(10, 120)]

        # The header and its rule stay; one object is left under them.
        self.assertEqual(len(rows), 3)
        self.assertIn("AccountHistory", rows[2])
```

and replace the five tests that draw a two-row pane — `test_down_moves_the_bar_inside_the_page`, `test_the_window_scrolls_only_when_the_bar_reaches_the_bottom`, `test_home_and_end_take_the_window_to_the_top_and_bottom`, `test_ctrl_home_and_ctrl_end_take_the_window_to_the_top_and_bottom` and `test_page_down_moves_one_screen` — with these. The pane is four lines tall, which is the header, the rule and two objects:

```python
    async def test_down_moves_the_bar_inside_the_page(self):
        tui = await self.open_objects()

        tui._objects_rows(4, 120)  # two objects fit under the header
        tui._move_object(1)
        rows = tui._objects_rows(4, 120)

        self.assertEqual(tui.objects_index, 1)
        self.assertEqual(tui.objects_top, 0)
        self.assertEqual(selected_line(rows), 3)

    async def test_the_window_scrolls_only_when_the_bar_reaches_the_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(4, 120)
        tui._move_object(1)
        self.assertEqual(tui.objects_top, 0)

        tui._move_object(1)
        rows = tui._objects_rows(4, 120)

        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)
        self.assertEqual(selected_line(rows), 3)

    async def test_home_and_end_take_the_window_to_the_top_and_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(4, 120)
        tui._jump_object(True)
        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)

        tui._jump_object(False)
        self.assertEqual(tui.objects_index, 0)
        self.assertEqual(tui.objects_top, 0)

    async def test_ctrl_home_and_ctrl_end_take_the_window_to_the_top_and_bottom(self):
        tui = await self.open_objects()

        tui._objects_rows(4, 120)
        tui._jump_object(True)
        self.assertEqual(tui.objects_index, 2)

        tui._jump_object(False)
        self.assertEqual(tui.objects_index, 0)

        tui = await self.open_objects(chunks=[CTRL_END])
        self.assertEqual(tui.objects_index, 2)

        tui = await self.open_objects(chunks=[CTRL_END, CTRL_HOME])
        self.assertEqual(tui.objects_index, 0)

    async def test_page_down_moves_one_screen(self):
        tui = await self.open_objects()

        tui._objects_rows(4, 120)
        tui._page_object(1)

        self.assertEqual(tui.objects_index, 2)
        self.assertEqual(tui.objects_top, 1)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: FAIL on the tests above — the list still has no header, the pane still shows one line per object, and `selected_line` finds nothing.

- [ ] **Step 3: Build the grid and draw it**

In `soqlrunner/tui.py`, change the two imports:

```python
from .objects import Object, object_table, parse_objects
```

```python
from .tablegrid import TableGrid, wrap_text
```

In `__init__`, after `self._objects_message = ""`, add:

```python
        # The table the list is drawn with; None while the request is loading
        # or has failed.
        self._objects_grid: TableGrid | None = None
```

Replace `_refresh_objects_matches` with:

```python
    def _refresh_objects_matches(self) -> None:
        self._objects_matches = fuzzy_filter(
            self.objects_filter.text, [item.api_name for item in self._objects_items]
        )
        self._objects_index = 0
        self._objects_top = 0
        if self._objects_state == "ready":
            self._objects_grid = TableGrid(
                *object_table(
                    [
                        self._objects_by_name[match.text]
                        for match in self._objects_matches
                    ]
                )
            )
        else:
            self._objects_grid = None
```

In `open_objects`, after `self._objects_matches = []`, add:

```python
        self._objects_grid = None
```

In `_drain_objects`, in the branch that sets `self._objects_state = "failed"`, after `self._objects_matches = []`, add:

```python
            self._objects_grid = None
```

Replace the `objects_index`, `objects_top` and `objects_height` properties with:

```python
    @property
    def objects_index(self) -> int:
        if self._objects_grid is not None:
            return self._objects_grid.row_index
        return self._objects_index

    @property
    def objects_top(self) -> int:
        if self._objects_grid is not None:
            return self._objects_grid.top
        return self._objects_top

    @property
    def objects_height(self) -> int:
        if self._objects_grid is not None:
            return self._objects_grid.height
        return self._objects_height
```

Replace the last line of `_objects_rows`, `return self._object_rows(height, width)`, with:

```python
        if self._objects_grid is None:
            return [[("", "   (no match)")]]
        rows = self._objects_grid.rows(height, width)
        if not self._objects_grid.row_count:
            rows.append([("", "   (no match)")])
        return rows
```

Delete `_object_rows`, `_object_row` and `_reveal_object` whole.

Replace `_move_object`, `_page_object` and `_jump_object` with:

```python
    def _move_object(self, step: int) -> None:
        if self._objects_state == "failed":
            self._objects_top = max(0, self._objects_top + step)
            return
        if self._objects_state != "ready" or self._objects_grid is None:
            return
        self._objects_grid.move_row(step)

    def _page_object(self, direction: int) -> None:
        if self._objects_state == "failed":
            self._objects_top = max(0, self._objects_top + direction * self._objects_height)
            return
        if self._objects_state != "ready" or self._objects_grid is None:
            return
        self._objects_grid.page_row(direction)

    def _jump_object(self, last: bool) -> None:
        if self._objects_state == "failed":
            # The rows clamp the offset to what fits, so a large number is
            # the bottom of the output.
            self._objects_top = 10**6 if last else 0
            return
        if self._objects_state != "ready" or self._objects_grid is None:
            return
        self._objects_grid.jump_row(last)
```

In `_choose_object`, change the line that reads the name so the bar's row is the one that counts:

```python
        name = self._objects_matches[self.objects_index].text
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: OK, 26 tests.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. It takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: draw the objects list as a table with headers'
```

---
### Task 3: The column keys, the status line and the hint

**Files:**
- Modify: `soqlrunner/tui.py` — `_move_object_column`, `_jump_object_column`, the objects key bindings, `_objects_status_text` and `_objects_hint_text`
- Test: `tests/test_tui.py` — `ObjectsViewTest`

**Interfaces:**
- Consumes: `Tui._objects_grid` from Task 2, and `TableGrid.move_column(step)`, `jump_column(last)`, `column_index`, `has_selection()` and `selected_value()`.
- Produces: nothing later tasks use.

- [ ] **Step 1: Write the failing tests**

In `ObjectsViewTest`, replace `test_home_and_end_take_the_window_to_the_top_and_bottom` with:

```python
    async def test_home_and_end_take_the_bar_to_the_first_and_last_column(self):
        tui = await self.open_objects(chunks=[END])

        self.assertEqual(tui._objects_grid.column_index, 6)

        tui = await self.open_objects(chunks=[END, HOME])

        self.assertEqual(tui._objects_grid.column_index, 0)
```

and add these three tests after it:

```python
    async def test_left_and_right_move_the_bar_across_the_columns(self):
        tui = await self.open_objects(chunks=[RIGHT])

        self.assertEqual(tui._objects_grid.column_index, 1)

        tui = await self.open_objects(chunks=[RIGHT, RIGHT, LEFT])

        self.assertEqual(tui._objects_grid.column_index, 1)

    async def test_enter_uses_the_row_under_the_bar_after_the_bar_moved_column(self):
        tui = await self.open_objects(chunks=[DOWN, RIGHT, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM AccountHistory")
        self.assertEqual(tui.view, "main")

    async def test_the_status_line_shows_the_whole_value_of_the_cell_under_the_bar(self):
        tui = await self.open_objects(chunks=[DOWN, RIGHT])

        text = row_text(tui._objects_status_text())

        self.assertIn("3 objects", text)
        self.assertIn("Account History", text)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: FAIL on the four tests above — Left and Right do nothing, Home and End still move the row, and the status line holds only the count.

- [ ] **Step 3: Add the column keys and the two lines**

In `soqlrunner/tui.py`, add these two methods after `_jump_object`:

```python
    def _move_object_column(self, step: int) -> None:
        if self._objects_state != "ready" or self._objects_grid is None:
            return
        self._objects_grid.move_column(step)

    def _jump_object_column(self, last: bool) -> None:
        if self._objects_state != "ready" or self._objects_grid is None:
            return
        self._objects_grid.jump_column(last)
```

Replace the objects key bindings from `@bindings.add("up", filter=objects)` down to the binding that calls `self._jump_object(True)` with:

```python
        @bindings.add("up", filter=objects)
        def _objects_up(event):
            self._move_object(-1)

        @bindings.add("down", filter=objects)
        def _objects_down(event):
            self._move_object(1)

        @bindings.add("left", filter=objects)
        def _objects_left(event):
            self._move_object_column(-1)

        @bindings.add("right", filter=objects)
        def _objects_right(event):
            self._move_object_column(1)

        # Home and End are the column keys and Ctrl+Home and Ctrl+End the row
        # keys, as in the data table.
        @bindings.add("home", filter=objects)
        def _objects_first_column(event):
            self._jump_object_column(False)

        @bindings.add("c-home", filter=objects)
        def _objects_first_row(event):
            self._jump_object(False)

        @bindings.add("end", filter=objects)
        def _objects_last_column(event):
            self._jump_object_column(True)

        @bindings.add("c-end", filter=objects)
        def _objects_last_row(event):
            self._jump_object(True)
```

Replace `_objects_status_text` with:

```python
    def _objects_status_text(self) -> StyleAndTextTuples:
        parts = []
        if self._objects_state == "ready":
            parts.append(f"{len(self._objects_items)} objects")
            if self._objects_grid is not None and self._objects_grid.has_selection():
                # The whole value, so a cell cut short in the table can still
                # be read.
                parts.append(self._objects_grid.selected_value())
        if self._objects_message:
            parts.append(self._objects_message)
        return [("", " " + "   ".join(parts))]
```

Replace `_objects_hint_text` with:

```python
    def _objects_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Enter use table   Esc cancel   Arrows move   PgUp/PgDn page   "
                "Home/End column   Ctrl+Home/End row   Ctrl+Q quit",
            )
        ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.ObjectsViewTest -v`

Expected: OK, 29 tests.

- [ ] **Step 5: Run the whole module**

Run: `python -m unittest tests.test_tui`

Expected: OK. It takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: move the objects bar across the columns'
```

---

### Task 4: The README

**Files:**
- Modify: `README.md` — the objects picker's key table, and a new paragraph after it

**Interfaces:**
- Consumes: nothing from the code.
- Produces: nothing.

- [ ] **Step 1: Replace the key rows**

The field picker's key table opens with the same four rows, so the block to replace is the one that ends with the objects picker's own Enter row. In `README.md`, in "The objects picker", replace:

```markdown
| Up / Down | moves the highlight one row; the list scrolls only when the highlight reaches the top or bottom edge |
| Home / End | jumps to the first or last row, and takes the list to the top or the bottom |
| Ctrl+Home / Ctrl+End | the same as Home / End |
| PageUp / PageDown | moves the highlight one screen of rows, up or down |
| Enter | puts the highlighted object in the query as its table |
```

with:

```markdown
| Up / Down | moves the bar one row; the table scrolls only when the bar reaches the top or bottom edge |
| Left / Right | moves the bar one column; the table scrolls sideways when the bar leaves the pane |
| Home / End | puts the bar on the first or last column of the row |
| Ctrl+Home / Ctrl+End | puts the bar on the first or last row, the column unchanged |
| PageUp / PageDown | moves the bar one screen of rows, up or down |
| Enter | puts the object on the bar's row in the query as its table |
```

- [ ] **Step 2: Describe the table**

After the key table and before the paragraph that starts "Enter replaces the name after `FROM`", add:

```markdown
The list is drawn as a table by the same code that draws the output table: the
seven column names sit above a rule, a bar sits on one cell, and the head of
the bar's column is marked. The status line under the list shows the whole
value of the cell under the bar, so a name or a label that is cut short with
`>` can still be read. Left and Right move the bar, so they no longer move the
cursor inside the filter line; Ctrl+Left and Ctrl+Right still move it by word.
When the request failed, Ctrl+Home and Ctrl+End still take the tool's output to
the top and the bottom.
```

- [ ] **Step 3: Check the file**

Run: `python -c "import pathlib; text = pathlib.Path('README.md').read_text(encoding='utf-8'); assert 'puts the highlighted object' not in text; assert 'The list is drawn as a table' in text; print('README ok')"`

Expected: `README ok`.

- [ ] **Step 4: Commit**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the objects list as a table'
```

---

## Finishing

- [ ] **Step 1: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 8 skips. The suite takes about three minutes, so run it in the background and read its output when it ends.

- [ ] **Step 2: Push**

```bash
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0	0`.
