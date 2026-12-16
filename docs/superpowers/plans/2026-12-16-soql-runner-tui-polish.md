# TUI Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Box the three areas of the SOQL Runner text interface, give each area its own colour with the focused one in bold, and send the user straight to the editor when a login has no saved queries.

**Architecture:** `soqlrunner/tui.py` gains one small container, `BoxedArea`, that wraps a body in a top line carrying the area name, two side rails and a bottom line. The border classes are chosen when the area is drawn, so the border follows the focus without any state of its own. All colour lives in the module's `STYLE` table as named ANSI colours.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-tui-polish-design.md`.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Every file is written `encoding="utf-8"` and keeps the repository's CRLF line endings.
- No hex colours: every colour is a named ANSI colour.
- No new dependency; `requirements.txt` stays `prompt_toolkit>=3.0.53,<4`.
- Keys, filter behaviour, run logic, output view keys, the configuration file and the history file do not change.
- One conventional commit per task. Nothing is pushed until the last task.

---

### Task 1: boxes and colour

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `SlicedLines` and `Tui` as they exist today.
- Produces: `BoxedArea(body, name, area, focused)` with public methods `name() -> str`,
  `border_class() -> str`, `top_line(width) -> StyleAndTextTuples` and
  `bottom_line(width) -> StyleAndTextTuples`; `Tui.login_box`, `Tui.history_box`,
  `Tui.editor_box` and `Tui.output_box`; the `STYLE` table above; `Tui._history_name() -> str`;
  `Tui._output_name() -> str`.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_tui.py`: the imports `from io import StringIO` and
`from prompt_toolkit.output.plain_text import PlainTextOutput`, an `output=None`
parameter on `TuiTestCase.drive` that defaults to `DummyOutput()`, a module level
helper, and this test class.

```python
def row_text(row):
    """The text of one rendered row, without its styles."""
    return "".join(text for _style, text in row)


class BoxesAndColourTest(TuiTestCase):
    async def test_the_three_areas_are_boxed(self):
        buffer = StringIO()

        await self.drive([], output=PlainTextOutput(buffer))

        screen = buffer.getvalue()
        self.assertIn("┌─ Login ", screen)
        self.assertIn("┌─ History (pick a login) ", screen)
        self.assertIn("┌─ SOQL ", screen)
        self.assertIn("└", screen)
        self.assertIn("│", screen)

    async def test_the_focused_area_is_the_bold_one(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.history_box.border_class(), "class:border.history.focus")
        self.assertEqual(tui.login_box.border_class(), "class:border.login")
        self.assertEqual(tui.editor_box.border_class(), "class:border.editor")

    async def test_each_area_has_its_own_colour(self):
        from soqlrunner.tui import STYLE

        colours = {
            area: STYLE.get_attrs_for_style_str(f"class:border.{area}").color
            for area in ("login", "history", "editor", "output")
        }

        self.assertEqual(
            colours,
            {
                "login": "ansicyan",
                "history": "ansimagenta",
                "editor": "ansigreen",
                "output": "ansiyellow",
            },
        )
        self.assertTrue(
            STYLE.get_attrs_for_style_str("class:border.login.focus").bold
        )
        self.assertFalse(STYLE.get_attrs_for_style_str("class:border.login").bold)

    async def test_the_highlighted_row_is_reverse_across_its_width(self):
        tui = await self.drive([])

        row = tui._login_rows(1, 20)[0]

        self.assertEqual(len(row_text(row)), 20)
        self.assertTrue(all("class:row.selected" in style for style, _text in row))

    async def test_the_output_view_is_boxed(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        buffer = StringIO()

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER],
            settings=settings,
            history=history,
            output=PlainTextOutput(buffer),
        )

        self.assertIn("┌─ Output - ABC-DEV-UAT ", buffer.getvalue())

    def test_the_problem_screen_is_boxed(self):
        buffer = StringIO()

        with create_pipe_input() as pipe_input:
            pipe_input.send_text("x")
            ask_config_action(
                Path("C:/work/soql-runner.ini"),
                "file not found",
                input=pipe_input,
                output=PlainTextOutput(buffer),
            )

        self.assertIn("┌─ SOQL Runner - configuration problem ", buffer.getvalue())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.BoxesAndColourTest -v`

Expected: FAIL, with `AttributeError: 'Tui' object has no attribute 'login_box'` or a
missing box character in the captured screen.

- [ ] **Step 3: Add the style table and the box container**

In `soqlrunner/tui.py`, replace the `STYLE` line and add `VSplit` and `get_cwidth` to the
imports.

```python
from prompt_toolkit.layout.containers import ConditionalContainer, VSplit
from prompt_toolkit.utils import get_cwidth

STYLE = Style.from_dict(
    {
        "title": "bold",
        "label": "dim",
        "hint": "dim",
        "status.warn": "ansiyellow",
        "border.login": "ansicyan",
        "border.login.focus": "ansicyan bold",
        "border.history": "ansimagenta",
        "border.history.focus": "ansimagenta bold",
        "border.editor": "ansigreen",
        "border.editor.focus": "ansigreen bold",
        "border.output": "ansiyellow",
        "border.output.focus": "ansiyellow bold",
        "border.error": "ansiyellow",
        "match.login": "ansicyan bold",
        "match.history": "ansimagenta bold",
        "row.selected": "reverse",
    }
)
```

Add this class after `SlicedLines`:

```python
class BoxedArea:
    """An area in a box: a top line carrying its name, two rails, a bottom line.

    The classes are chosen when the area is drawn, so the border follows the
    focus and nothing has to be kept in step by hand.
    """

    def __init__(self, body, name, area, focused=None) -> None:
        self._name = name
        self._area = area
        self._focused = focused if focused is not None else (lambda: False)
        self.container = HSplit(
            [
                Window(
                    SlicedLines(lambda height, width: [self.top_line(width)]),
                    height=1,
                ),
                VSplit(
                    [
                        Window(SlicedLines(self._rail), width=1),
                        body,
                        Window(SlicedLines(self._rail), width=1),
                    ]
                ),
                Window(
                    SlicedLines(lambda height, width: [self.bottom_line(width)]),
                    height=1,
                ),
            ]
        )

    def __pt_container__(self):
        return self.container

    def name(self) -> str:
        return self._name()

    def border_class(self) -> str:
        return f"class:border.{self._area}" + (".focus" if self._focused() else "")

    def top_line(self, width: int) -> StyleAndTextTuples:
        border = self.border_class()
        label = f" {self.name()} "
        room = width - 3
        if get_cwidth(label) > room:
            label = _clip(label, max(0, room))
        fill = max(0, room - get_cwidth(label))
        name_class = border if self._focused() else "class:label"
        return [(border, "┌─"), (name_class, label), (border, "─" * fill + "┐")]

    def bottom_line(self, width: int) -> StyleAndTextTuples:
        return [(self.border_class(), "└" + "─" * max(0, width - 2) + "┘")]

    def _rail(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return [[(self.border_class(), "│")] for _ in range(height)]
```

- [ ] **Step 4: Rebuild the layout around the boxes**

In `Tui.__init__`, replace the two prompt arguments, the `main` and `output_view`
containers, and the `root`:

```python
        self.login_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
        self.history_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
        self.editor = TextArea(
            multiline=True, wrap_lines=True, height=Dimension(min=3, weight=6)
        )
        self.search_field = TextArea(
            multiline=False, prompt=[("class:label", " Find: ")]
        )
```

```python
        self.login_box = BoxedArea(
            HSplit(
                [
                    self.login_filter,
                    Window(
                        SlicedLines(self._login_rows),
                        height=Dimension(min=1, max=LOGIN_ROWS),
                    ),
                ]
            ),
            lambda: "Login",
            "login",
            lambda: self._has_focus(self.login_filter),
        )
        self.history_box = BoxedArea(
            HSplit(
                [
                    self.history_filter,
                    Window(
                        SlicedLines(self._history_rows),
                        height=Dimension(min=1, max=HISTORY_ROWS),
                    ),
                ]
            ),
            self._history_name,
            "history",
            lambda: self._has_focus(self.history_filter),
        )
        self.editor_box = BoxedArea(
            self.editor,
            lambda: "SOQL",
            "editor",
            lambda: self._has_focus(self.editor),
        )
        self.output_box = BoxedArea(
            Window(SlicedLines(self._output_rows)),
            self._output_name,
            "output",
        )

        main = HSplit(
            [
                Window(FormattedTextControl(self._title_text), height=1),
                self.login_box,
                self.history_box,
                self.editor_box,
                Window(FormattedTextControl(self._status_text), height=1),
                Window(FormattedTextControl(self._hint_text), height=1),
            ]
        )
        output_view = HSplit(
            [
                self.output_box,
                self.search_field,
                Window(FormattedTextControl(self._search_line_text), height=1),
                Window(FormattedTextControl(self._output_hint_text), height=1),
            ]
        )
```

Add the focus helper next to the other plumbing:

```python
    def _has_focus(self, widget) -> bool:
        """Whether the widget has the focus, before the application exists too."""
        app = getattr(self, "app", None)
        return app is not None and app.layout.has_focus(widget)
```

- [ ] **Step 5: Restyle the text and the rows**

Replace `_title_text`, `_history_prompt`, `_status_text`, `_hint_text`,
`_output_title_text`, `_output_hint_text`, `_login_rows`, `_history_rows`,
`_match_rows` and `_match_row` with:

```python
    def _title_text(self) -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [("class:title", " SOQL Runner")]
        if len(self.settings.scripts) > 1:
            script = self.settings.scripts[self._script_index]
            label = (
                f"{script.name}: {script.description}"
                if script.description
                else script.name
            )
            parts.append(("", f"    script: {label}"))
        return parts

    def _history_name(self) -> str:
        if self._login is None:
            return "History (pick a login)"
        if not self._history_items:
            return f"History ({self._login}, no queries yet)"
        return f"History ({self._login}, {len(self._history_items)} saved)"

    def _status_text(self) -> StyleAndTextTuples:
        if self._message:
            return [("class:status.warn", " " + self._message)]
        return [("", " " + self._status)]

    def _hint_text(self) -> StyleAndTextTuples:
        hints = ["Enter select / down", "Esc up", "Ctrl+Enter run", "F5 run"]
        if len(self.settings.scripts) > 1:
            hints.append("F2 next script")
        hints.append("Ctrl+Q quit")
        return [("class:hint", " " + "   ".join(hints))]

    def _output_name(self) -> str:
        title = f"Output - {self._login or ''}"
        if self._runner is not None and self._runner.is_running:
            title += "    running"
        elif self._last_result:
            title += f"    {self._last_result}"
        return title

    def _output_hint_text(self) -> StyleAndTextTuples:
        return [
            (
                "class:hint",
                " Enter next   Shift+Tab previous   F2 case   F3 regex   "
                "F4 hide   Ctrl+S save   Ctrl+X stop   Esc back",
            )
        ]

    def _login_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._match_rows(
            self._login_matches, self._login_index, height, width, "login"
        )

    def _history_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        if self._login is None:
            return [[("", "   (pick a login)")]]
        if not self._history_items:
            return [[("", "   (no queries yet)")]]
        return self._match_rows(
            self._history_matches, self._history_index, height, width, "history"
        )

    def _match_rows(
        self, matches: list[FuzzyMatch], index: int, height: int, width: int, area: str
    ) -> list[StyleAndTextTuples]:
        if not matches:
            return [[("", "   (no match)")]]
        start = _slice_start(len(matches), index, height)
        rows = []
        for offset, match in enumerate(matches[start : start + height]):
            rows.append(
                self._match_row(match, start + offset == index, width, area)
            )
        return rows

    def _match_row(
        self, match: FuzzyMatch, selected: bool, width: int, area: str
    ) -> StyleAndTextTuples:
        text = _clip(match.text, max(1, width - 2))
        marked = set(match.positions)
        row_class = "class:row.selected" if selected else ""
        match_class = f"class:match.{area}"
        fragments: StyleAndTextTuples = [
            (row_class, "> " if selected else "  ")
        ]
        for position, char in enumerate(text):
            style = f"{row_class} {match_class}".strip() if position in marked else row_class
            fragments.append((style, char))
        if selected:
            fragments.append((row_class, " " * max(0, width - 2 - len(text))))
        return fragments
```

In `ask_config_action`, drop the first line of `text()` (the box carries the title) and
style the note with `class:status.warn` instead of `class:reverse`, and wrap the window:

```python
    def text() -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [("", f" {path}\n\n {message}\n\n")]
        if state["note"]:
            parts.append(("class:status.warn", f" {state['note']}\n\n"))
        parts.append(("", " R retry   O open config folder   any other key exit"))
        return parts
```

```python
    app = Application(
        layout=Layout(
            BoxedArea(
                Window(FormattedTextControl(text)),
                lambda: "SOQL Runner - configuration problem",
                "error",
            )
        ),
        key_bindings=bindings,
        style=STYLE,
        full_screen=True,
        mouse_support=False,
        enable_page_navigation_bindings=False,
        input=input if input is not None else create_key_input(),
        output=output,
    )
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: PASS, 37 tests (31 before, 6 new).

- [ ] **Step 7: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 180 tests.

- [ ] **Step 8: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: box the interface areas and colour them by area"
```

---

### Task 2: a login with no saved queries goes to the editor

**Files:**
- Modify: `soqlrunner/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Tui._select_login`, the `escape` binding for the editor,
  `Tui._history_items` and the `row_text` test helper from Task 1.
- Produces: no new name; the behaviour changes.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_tui.py`:

```python
class EmptyHistoryTest(TuiTestCase):
    async def test_enter_on_a_login_with_no_queries_goes_to_the_editor(self):
        settings = make_settings(self.tmp)
        history = History(settings.history_path, settings.history_limit)

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.selected_login, "ABC-DEV-UAT")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_esc_from_the_editor_goes_back_to_the_login(self):
        tui = await self.drive([ENTER, ESCAPE])

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_esc_from_the_editor_goes_to_the_history_when_there_are_queries(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER, ENTER, ESCAPE], settings=settings, history=history)

        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))

    async def test_the_history_box_says_when_there_are_no_queries(self):
        tui = await self.drive([ENTER])

        self.assertEqual(tui.history_box.name(), "History (ABC-DEV-UAT, no queries yet)")
        self.assertEqual(row_text(tui._history_rows(1, 40)[0]), "   (no queries yet)")

    async def test_the_history_box_says_pick_a_login_before_one_is_chosen(self):
        tui = await self.drive([])

        self.assertEqual(tui.history_box.name(), "History (pick a login)")
        self.assertEqual(row_text(tui._history_rows(1, 40)[0]), "   (pick a login)")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EmptyHistoryTest -v`

Expected: FAIL, because focus lands in the history filter and the row still reads
`(no match)`.

- [ ] **Step 3: Change where focus goes**

In `soqlrunner/tui.py`, replace the tail of `_select_login` and the editor's `escape`
binding:

```python
    def _select_login(self) -> None:
        if not self._login_matches:
            self._message = "no login matches"
            return
        self._login = self._login_matches[self._login_index].text
        self._message = ""
        self._reload_history()
        self.history_filter.text = ""
        # With nothing saved there is no row to pick, so the editor is next.
        if self._history_items:
            self.app.layout.focus(self.history_filter)
        else:
            self.app.layout.focus(self.editor)
        self._refresh_status()
```

```python
        @bindings.add("escape", filter=main & editor)
        def _escape_editor(event):
            if self._history_items:
                self.app.layout.focus(self.history_filter)
            else:
                self.app.layout.focus(self.login_filter)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui -v`

Expected: PASS, 42 tests.

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 185 tests.

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/tui.py tests/test_tui.py
git commit -m "feat: go straight to the editor when a login has no saved queries"
```

---

### Task 3: README and final checks

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: everything from Tasks 1 and 2.
- Produces: a README that describes the boxes and the empty history, and a green suite.

- [ ] **Step 1: Update the README**

In `README.md`, in the "Using it" section, replace the sentence that starts the section
and the Esc row of the key table:

```markdown
The screen has three boxed areas, each with its own colour; the focused one has a
bold border. Focus starts in the login filter.
```

```markdown
| Esc | history or editor | moves up one box; with no saved queries the editor goes straight back to the login box; at the top it clears the filter |
```

Add this paragraph after the key table:

```markdown
A login with no saved queries puts you straight in the editor, and the history
box says `(no queries yet)`. The query you run is saved to that login's history
as usual.
```

- [ ] **Step 2: Check nothing still imports tkinter**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0.

- [ ] **Step 3: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK, 185 tests.

- [ ] **Step 4: Check the tree holds only the README change**

Run: `git status -sb`

Expected: `README.md` modified and nothing else.

- [ ] **Step 5: Commit**

```powershell
git add README.md
git commit -m "docs: describe the boxed areas and the empty history in the README"
```

- [ ] **Step 6: Report what is left for a human**

Do not push. Report to the caller:

1. The suite result with the test count.
2. That the boxes cost three rows, so a very short terminal shows a smaller editor.
3. That the colours are named ANSI colours, so the terminal theme decides the shades.
4. That Ctrl+Enter in a real Windows terminal is still the one thing no automated run
   can prove, and that F5 is the fallback key.
