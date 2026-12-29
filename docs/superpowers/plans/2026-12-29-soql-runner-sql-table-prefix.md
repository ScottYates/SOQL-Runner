# SQL Server tables the tool can use Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** In the SQL Server export's table picker, draw every table whose name lacks `sql_table_prefix` in a darker grey, refuse to choose one, and say in the filter box which prefix is in force.

**Architecture:** `soqlrunner/tui.py` learns to draw a dimmed row - `_match_rows()` and `_match_row()` take an optional dimmed flag - and the SQL view passes it for table rows without the prefix. `_sql_choose()` refuses such a row with a message, and the filter box prompt becomes a callable that names the prefix while the table list is up. `soqlrunner/sqlserver.py` is untouched.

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
- The match is `has_prefix` from `soqlrunner/sqltypes.py`: it ignores case and an empty prefix turns the rule off.
- The list keeps every table and keeps its order: prefixed tables first, the rest in the server's order, and prefixed tables stay in front however the filter box is typed.

---

### Task 1: Greyed rows, the refusal, and the prompt

**Files:**
- Modify: `soqlrunner/tui.py` (`STYLE` near line 111; `_match_rows` and `_match_row` near line 1464; `self.sql_filter` near line 575; `_refresh_sql_matches` and `_move_sql` near line 2560; `_sql_choose` near line 2578; `_sql_rows` near line 2811)
- Test: `tests/test_tui.py` (`SqlSaveTest`, near line 2768)

**Interfaces:**
- Consumes: `has_prefix` (already imported in `soqlrunner/tui.py`), `self._sql_by_text` mapping a row's text to `("server", entry, None)`, `("new", None, None)` or `("table", schema, table)`.
- Produces: `_match_rows(matches, index, top, height, width, area, dimmed=None)` where `dimmed` is `Callable[[str], bool] | None`; `_match_row(match, selected, width, area, dimmed=False)`; `Tui._sql_dimmed(text) -> bool`; `Tui._sql_filter_prompt() -> StyleAndTextTuples`; the style class `row.dimmed`.

- [ ] **Step 1: Write the failing tests**

In `tests/test_tui.py`, give `SqlSaveTest.table_tui` a `prefix` argument, so a test can turn the rule off:

```python
    async def table_tui(self, chunks, connection=None, servers=None, prefix=None):
        settings = self.settings_with(servers)
        if prefix is not None:
            settings = replace(settings, sql_table_prefix=prefix)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, CTRL_S, "s", *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            sql_factory=(lambda entry: connection) if connection is not None else None,
            settle=1.0,
        )
```

Add these tests to `SqlSaveTest`:

```python
    def styles_of(self, row):
        return {style for style, _text in row}

    def rows_by_text(self, tui):
        return {
            row_text(row).strip().removeprefix("> "): self.styles_of(row)
            for row in tui._sql_rows(10, 60)
        }

    async def test_a_table_without_the_prefix_is_greyed(self):
        connection = FakeConnection(tables=[("dbo", "Orders"), ("dbo", "SFEX_Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        rows = self.rows_by_text(tui)

        self.assertIn("class:row.dimmed", rows["dbo.Orders"])
        self.assertNotIn("class:row.dimmed", rows["dbo.SFEX_Orders"])
        self.assertNotIn("class:row.dimmed", rows["+ create a new table"])

    async def test_a_greyed_row_carries_no_match_highlight(self):
        connection = FakeConnection(tables=[("dbo", "Orders"), ("dbo", "SFEX_Orders")])

        tui = await self.table_tui(
            [ENTER, "Orders"], connection=connection, servers=[self.server()]
        )

        greyed = [
            row for row in tui._sql_rows(10, 60) if "class:row.dimmed" in self.styles_of(row)
        ]

        self.assertTrue(greyed)
        for row in greyed:
            self.assertNotIn("class:match.sql", self.styles_of(row))

    async def test_the_match_ignores_case(self):
        connection = FakeConnection(tables=[("dbo", "sfex_orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertNotIn(
            "class:row.dimmed", self.rows_by_text(tui)["dbo.sfex_orders"]
        )

    async def test_an_empty_prefix_greys_nothing(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()], prefix=""
        )

        for row in tui._sql_rows(10, 60):
            self.assertNotIn("class:row.dimmed", self.styles_of(row))

    async def test_a_greyed_row_cannot_be_chosen(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_state, "tables")
        self.assertEqual(
            tui._sql_message, "only tables starting with SFEX_ can be used"
        )
        self.assertEqual(connection.batches, [])

    async def test_the_refusal_goes_when_the_filter_changes(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "x"], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_message, "")

    async def test_a_prefixed_table_comes_first_even_when_filtered(self):
        connection = FakeConnection(tables=[("dbo", "Orders"), ("dbo", "SFEX_Orders")])

        tui = await self.table_tui(
            [ENTER, "Orders"], connection=connection, servers=[self.server()]
        )

        texts = [match.text for match in tui._sql_matches]

        self.assertLess(texts.index("dbo.SFEX_Orders"), texts.index("dbo.Orders"))

    async def test_the_filter_prompt_names_the_prefix(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(
            row_text(tui._sql_filter_prompt()), " tables starting with SFEX_: "
        )

    async def test_the_filter_prompt_is_plain_on_the_server_list(self):
        tui = await self.table_tui([], servers=[self.server()])

        self.assertEqual(tui._sql_state, "server")
        self.assertEqual(row_text(tui._sql_filter_prompt()), " filter ")

    async def test_the_filter_prompt_is_plain_when_the_prefix_is_off(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()], prefix=""
        )

        self.assertEqual(row_text(tui._sql_filter_prompt()), " filter ")
```

Two existing tests reach a table the picker will no longer allow, so they change:

```python
    async def test_the_drop_guard_still_refuses_a_table_without_the_prefix(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )
        # The picker can no longer reach this, so the guard is called directly.
        tui._sql_table = ("dbo", "Orders")
        tui._sql_state = "mode"

        tui._sql_choose_recreate()

        self.assertEqual(tui._sql_state, "mode")
        self.assertEqual(
            tui._sql_message, "only tables starting with SFEX_ can be dropped"
        )
        self.assertEqual(connection.batches, [])
```

replaces `test_a_table_without_the_prefix_cannot_be_dropped`, and

```python
    async def test_ctrl_arrows_leave_the_sql_prompt_alone(self):
        connection = FakeConnection(tables=[("dbo", "SFEX_Orders")])

        tui = await self.table_tui(
            [ENTER, "SFEX_Orders", ENTER, CTRL_LEFT],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "verify")
        self.assertEqual(tui.sql_filter.text, "SFEX_Orders")
```

replaces the existing `test_ctrl_arrows_leave_the_sql_prompt_alone`, which drove `dbo.Orders`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.SqlSaveTest`
Expected: FAIL - the rows carry no `class:row.dimmed`, Enter on `dbo.Orders` still reaches the verify step, `_sql_filter_prompt` does not exist, and the two rewritten tests fail against the old behaviour.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, add the style beside `row.selected`:

```python
        "row.selected": "reverse",
        "row.dimmed": "fg:#767676",
```

`_match_rows` and `_match_row` take the dimmed flag:

```python
    def _match_rows(
        self,
        matches: list[FuzzyMatch],
        index: int,
        top: int,
        height: int,
        width: int,
        area: str,
        dimmed: Callable[[str], bool] | None = None,
    ) -> list[StyleAndTextTuples]:
        if not matches:
            return [[("", "   (no match)")]]
        rows = []
        for offset, match in enumerate(matches[top : top + height]):
            rows.append(
                self._match_row(
                    match,
                    top + offset == index,
                    width,
                    area,
                    dimmed is not None and dimmed(match.text),
                )
            )
        return rows

    def _match_row(
        self,
        match: FuzzyMatch,
        selected: bool,
        width: int,
        area: str,
        dimmed: bool = False,
    ) -> StyleAndTextTuples:
        text = _clip(match.text, max(1, width - 2))
        # A row that cannot be chosen shows no match highlight at all, so the
        # whole of it reads as switched off.
        marked = set() if dimmed else set(match.positions)
        row_class = "class:row.selected" if selected else ""
        if dimmed:
            row_class = f"{row_class} class:row.dimmed".strip()
        match_class = f"class:match.{area}"
        fragments: StyleAndTextTuples = [
            (row_class, "> " if selected else "  ")
        ]
        for position, char in enumerate(text):
            if position in marked:
                style = f"{row_class} {match_class}".strip()
            else:
                style = row_class
            fragments.append((style, char))
        if selected:
            # The highlight runs the width of the pane, not just the marker.
            fragments.append((row_class, " " * max(0, width - 2 - len(text))))
        return fragments
```

The SQL view passes the flag:

```python
    def _sql_dimmed(self, text: str) -> bool:
        """Whether a row of the SQL list is a table the tool may not use."""
        choice = self._sql_by_text.get(text)
        if choice is None or choice[0] != "table":
            return False
        return not has_prefix(choice[2], self.settings.sql_table_prefix)
```

and in `_sql_rows`:

```python
        if self._sql_state in ("server", "tables"):
            return self._match_rows(
                self._sql_matches,
                self._sql_index,
                self._sql_top,
                height,
                width,
                "sql",
                dimmed=self._sql_dimmed,
            )
```

`_sql_choose` refuses a table without the prefix, after the `new` branch and before it sets `_sql_table`:

```python
        if not has_prefix(second, self.settings.sql_table_prefix):
            self._sql_message = (
                "only tables starting with "
                f"{self.settings.sql_table_prefix} can be used"
            )
            return
```

The message is about the row that was just tried, so it goes when the list is rebuilt or the bar moves. The same method keeps the tables the tool may use in front, whatever the filter scored, and the sort is stable so the filter's own ranking stands inside each group:

```python
    def _refresh_sql_matches(self) -> None:
        matches = fuzzy_filter(self.sql_filter.text, self._sql_items)
        # Usable tables first, however the filter ranked them.
        matches.sort(key=lambda match: self._sql_dimmed(match.text))
        self._sql_matches = matches
        self._sql_index = 0
        self._sql_top = 0
        self._sql_message = ""

    def _move_sql(self, step: int) -> None:
        count = len(self._sql_matches)
        self._sql_index = min(max(self._sql_index + step, 0), max(count - 1, 0))
        self._sql_top = _reveal(
            count, self._sql_index, self._sql_top, self._sql_height
        )
        self._sql_message = ""
```

The filter box prompt names the prefix while the table list is up:

```python
        self.sql_filter = TextArea(
            multiline=False, prompt=self._sql_filter_prompt
        )
```

```python
    def _sql_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the SQL filter box: what may be chosen."""
        prefix = self.settings.sql_table_prefix
        if self._sql_state == "tables" and prefix:
            return [("class:label", f" tables starting with {prefix}: ")]
        return [("class:label", " filter ")]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.SqlSaveTest`
Expected: OK. Then run in the background and poll: `python -m unittest tests.test_tui tests.test_console_input`
Expected: OK, with the same 8 skips as before.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'feat: grey the SQL Server tables the tool may not use'
```

---

### Task 2: README, the whole suite, push

**Files:**
- Modify: `README.md` (the SQL Server section, after the paragraph that starts `Every table the tool creates starts with a prefix`)

**Interfaces:**
- Consumes: the behaviour from Task 1.
- Produces: nothing other tasks use.

- [ ] **Step 1: Describe the picker**

Add this paragraph directly after the one that describes the prefix:

```
The picker lists every table in the database, the ones with the prefix first,
but only a table whose name starts with the prefix can be chosen. The others
are shown in a darker grey, and the filter box says which prefix is in force.
A prefix written as nothing turns this off as well, so every table can be
chosen.
```

- [ ] **Step 2: Run the whole suite**

Run in the background and poll: `python -m unittest discover -s tests -t .`
Expected: OK with 8 skips; the last full run was 1161 tests.

- [ ] **Step 3: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m 'docs: describe the tables the SQL Server export can use'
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