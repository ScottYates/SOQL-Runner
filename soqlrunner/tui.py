"""The terminal user interface: three boxes on one screen, and the output view.

The rules that can be wrong live in other modules. This one draws, keeps the
focus where the user left it, and turns keys into calls on those modules.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.containers import ConditionalContainer, VSplit
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea

from .console_input import create_key_input
from .desktop import open_folder
from .fuzzy import FuzzyMatch, fuzzy_filter
from .history import History
from .outputview import OutputView
from .runner import ScriptRunner
from .scriptdef import build_argv, describe_command
from .settings import ScriptEntry, Settings

LOGIN_ROWS = 8
HISTORY_ROWS = 10
# A lone Esc is a prefix of the Ctrl+Enter sequence, so it waits this long
# before it is treated as Esc. The two keys of Ctrl+Enter arrive together.
KEY_TIMEOUT = 0.05
POLL_SECONDS = 0.05
STOP_WAIT_SECONDS = 5
# How far the table moves sideways on one arrow key press.
SIDE_STEP = 8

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
        "table.header": "bold",
    }
)


class SlicedLines(UIControl):
    """Draws the rows a callable builds for the height and width it is given."""

    def __init__(self, rows: Callable[[int, int], list[StyleAndTextTuples]]) -> None:
        self._rows = rows

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(height, width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )


class BoxedArea:
    """An area in a box: a top line carrying its name, two rails, a bottom line.

    The classes are chosen when the area is drawn, so the border follows the
    focus and nothing has to be kept in step by hand. A box may also carry a
    right-hand label on its top line; it is asked how much room it has and is
    dropped when there is none.
    """

    def __init__(self, body, name, area, focused=None, right=None) -> None:
        self._name = name
        self._area = area
        self._focused = focused if focused is not None else (lambda: False)
        self._right = right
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
        spare = room - get_cwidth(label)
        right = ""
        # Nine columns is the least that can carry anything readable. The
        # label is asked for the room it has, so it can drop its least
        # important parts rather than be cut in the middle of a word.
        if self._right is not None and spare >= 9:
            right = f" {self._right(spare - 2)} "
        fill = max(0, spare - get_cwidth(right))
        name_class = border if self._focused() else "class:label"
        parts: StyleAndTextTuples = [(border, "┌─"), (name_class, label)]
        parts.append((border, "─" * fill + right + "┐"))
        return parts

    def bottom_line(self, width: int) -> StyleAndTextTuples:
        return [(self.border_class(), "└" + "─" * max(0, width - 2) + "┘")]

    def _rail(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return [[(self.border_class(), "│")] for _ in range(height)]


def _clip(text: str, width: int) -> str:
    """A row no wider than the pane, with an ellipsis when it was cut."""
    if width <= 3 or len(text) <= width:
        return text
    return text[: width - 3] + "..."


def _slice_start(count: int, index: int, height: int) -> int:
    """The first row to draw so the highlighted row is inside the slice."""
    if count <= height:
        return 0
    return max(0, min(index - height + 1, count - height))


class Tui:
    """The whole application."""

    def __init__(
        self,
        settings: Settings,
        history: History,
        runner_factory: Callable[[], ScriptRunner] = ScriptRunner,
        startup_message: str = "",
        input=None,
        output=None,
    ) -> None:
        self.settings = settings
        self.history = history
        self._runner_factory = runner_factory
        self._runner: ScriptRunner | None = None
        self._stop_thread: threading.Thread | None = None
        self._draining = False
        self._stopping = False

        self._view = "main"
        self._login: str | None = None
        self._script_index = 0
        self._login_matches: list[FuzzyMatch] = []
        self._login_index = 0
        self._history_items: list[str] = []
        self._history_matches: list[FuzzyMatch] = []
        self._history_index = 0
        self._message = startup_message
        self._status = ""
        self._last_result = ""
        self._output_view = OutputView()
        # True while Ctrl+S is waiting for R, T or Esc.
        self._save_offer = False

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

        self.login_filter.buffer.on_text_changed += self._on_login_filter_changed
        self.history_filter.buffer.on_text_changed += self._on_history_filter_changed
        self.editor.buffer.on_text_changed += self._on_editor_changed
        self.search_field.buffer.on_text_changed += self._on_search_changed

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
            right=self._output_position,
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
        root = HSplit(
            [
                ConditionalContainer(main, filter=Condition(lambda: self._view == "main")),
                ConditionalContainer(
                    output_view, filter=Condition(lambda: self._view == "output")
                ),
            ]
        )

        self.app = Application(
            layout=Layout(root, focused_element=self.login_filter),
            key_bindings=self._build_key_bindings(),
            style=STYLE,
            full_screen=True,
            mouse_support=False,
            enable_page_navigation_bindings=False,
            input=input if input is not None else create_key_input(),
            output=output,
        )
        self.app.timeoutlen = KEY_TIMEOUT
        # The input parser holds a lone Esc back as well, because it could be
        # the start of an escape sequence, so it needs the same short wait.
        self.app.ttimeoutlen = KEY_TIMEOUT

        self._on_login_filter_changed(self.login_filter.buffer)
        # The first filter pass clears the message, so the startup message is
        # set after it, to reach the user.
        self._message = startup_message
        missing = []
        if not settings.logins:
            missing.append("no logins are configured")
        if not settings.scripts:
            missing.append("no scripts are configured")
        if missing:
            self._message = (
                f"Warning: {' and '.join(missing)} in {settings.config_path}."
            )
        self._refresh_status()

    # -- read-only state ---------------------------------------------------

    @property
    def selected_login(self) -> str | None:
        return self._login

    @property
    def login_matches(self) -> list[FuzzyMatch]:
        return list(self._login_matches)

    @property
    def login_index(self) -> int:
        return self._login_index

    @property
    def history_matches(self) -> list[FuzzyMatch]:
        return list(self._history_matches)

    @property
    def history_index(self) -> int:
        return self._history_index

    @property
    def view(self) -> str:
        return self._view

    @property
    def message(self) -> str:
        return self._message

    @property
    def output_view(self) -> OutputView:
        return self._output_view

    @property
    def runner(self) -> ScriptRunner | None:
        return self._runner

    # -- what the widgets show ---------------------------------------------

    def _title_text(self) -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [("class:title", " SOQL Runner")]
        if len(self.settings.scripts) > 1:
            script = self.settings.scripts[self._script_index]
            label = f"{script.name}: {script.description}" if script.description else script.name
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

    def _output_position(self, room: int) -> str:
        """Where the pane is, for the right of the output box's top line.

        room is the columns the label may use. The parts that matter least are
        dropped when they do not fit, so a short border never shows half a
        word: the position word goes first, then the sideways offset, then the
        percent, and the range of lines or rows is always kept.
        """
        view = self._output_view
        spot = view.position()
        noun = "rows" if view.table else "lines"
        if spot.total == 0:
            return _clip(f"0 {noun}", max(0, room))
        if spot.first == spot.last:
            span = f"{noun} {spot.first} of {spot.total}"
        else:
            span = f"{noun} {spot.first}-{spot.last} of {spot.total}"
        extra = [f"{spot.percent}%"]
        if spot.left:
            extra.append(f"col +{spot.left}")
        if spot.where:
            extra.append(spot.where)
        while extra:
            text = "  ".join([span, *extra])
            if get_cwidth(text) <= room:
                return text
            extra.pop()
        return _clip(span, max(0, room))

    def _search_line_text(self) -> StyleAndTextTuples:
        view = self._output_view
        flags = [
            f"[{'x' if view.match_case else ' '}] case",
            f"[{'x' if view.use_regex else ' '}] regex",
            f"[{'x' if view.hide_non_matching else ' '}] hide",
            f"[{'x' if view.table else ' '}] table",
        ]
        parts = "   ".join(flags) + f"   {view.active.match_count()} matches"
        if view.table:
            parts += "   left/right scroll sideways"
        note = view.error or view.message
        if note:
            parts += f"   {note}"
        return [("", " " + parts)]

    def _output_hint_text(self) -> StyleAndTextTuples:
        if self._save_offer:
            return [
                (
                    "class:hint",
                    " Save: R raw output (.txt)   T table (.csv)   Esc cancel",
                )
            ]
        return [
            (
                "class:hint",
                " Enter next   Shift+Tab previous   F2 case   F3 regex   "
                "F4 hide   F6 table   Ctrl+S save   Ctrl+X stop   Esc back",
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

    def _output_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._output_view.rows(height, width)

    def _match_rows(
        self,
        matches: list[FuzzyMatch],
        index: int,
        height: int,
        width: int,
        area: str,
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
            if position in marked:
                style = f"{row_class} {match_class}".strip()
            else:
                style = row_class
            fragments.append((style, char))
        if selected:
            # The highlight runs the width of the pane, not just the marker.
            fragments.append((row_class, " " * max(0, width - 2 - len(text))))
        return fragments

    # -- what the buffers do when their text changes ------------------------

    def _on_login_filter_changed(self, _buffer) -> None:
        self._login_matches = fuzzy_filter(self.login_filter.text, self.settings.logins)
        self._login_index = 0
        self._message = ""

    def _on_history_filter_changed(self, _buffer) -> None:
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0
        self._message = ""

    def _on_editor_changed(self, _buffer) -> None:
        self._refresh_status()

    def _on_search_changed(self, _buffer) -> None:
        self._output_view.apply_search(self.search_field.text)

    # -- actions -----------------------------------------------------------

    def _move_highlight(self, step: int) -> None:
        if self.app.layout.has_focus(self.login_filter):
            matches, index = self._login_matches, self._login_index
            self._login_index = min(max(index + step, 0), max(len(matches) - 1, 0))
        else:
            matches, index = self._history_matches, self._history_index
            self._history_index = min(max(index + step, 0), max(len(matches) - 1, 0))

    def _jump_highlight(self, last: bool) -> None:
        """Put the highlight on the first or the last match of the focused list."""
        if self.app.layout.has_focus(self.login_filter):
            self._login_index = max(len(self._login_matches) - 1, 0) if last else 0
        else:
            self._history_index = max(len(self._history_matches) - 1, 0) if last else 0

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

    def _reload_history(self) -> None:
        if self._login is None:
            self._history_items = []
        else:
            # Newest first: the query just run is the one most likely wanted.
            self._history_items = list(reversed(self.history.queries(self._login)))
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0

    def _select_history(self) -> None:
        if self._login is None:
            self._message = "pick a login first"
            return
        if not self._history_matches:
            self._message = "no query matches"
            return
        self.editor.text = self._history_matches[self._history_index].text
        self.editor.buffer.cursor_position = len(self.editor.text)
        self._message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

    def run_query(self) -> None:
        """Run the configured script with the selected login and the query."""
        if not self.settings.logins:
            self._message = "The configuration file defines no logins."
            return
        if self._login is None:
            self._message = "Select a login first."
            return
        if not self.settings.scripts:
            self._message = "The configuration file defines no scripts."
            return
        query = self.editor.text.strip()
        if not query:
            self._message = "Enter a SOQL query first."
            return
        if self._draining or (self._runner is not None and self._runner.is_running):
            self._message = "A run is already in progress."
            return
        script = self.settings.scripts[self._script_index]
        try:
            argv = build_argv(script, self._login, query)
        except ValueError as exc:
            self._message = f"The parameter template cannot be used: {exc}"
            return

        self._open_output_view()
        problem = self._script_problem(script)
        if problem is not None:
            self._output_view.append_lines([problem])
            self._last_result = problem
            return
        runner = self._runner_factory()
        try:
            runner.start(argv, cwd=script.resolved_path.parent)
        except (OSError, RuntimeError) as exc:
            problem = f"[error] the script could not be started: {exc}"
            self._output_view.append_lines([problem])
            self._last_result = problem
            return

        self._runner = runner
        self._draining = True
        self._stopping = False
        self._message = ""
        self._status = "Running: " + " ".join(describe_command(argv).split())
        # The query is saved only once the child has really started, so a run
        # that never began does not leave the query in the history.
        if self.history.limit > 0:
            self.history.add(self._login, query)
            try:
                self.history.save()
            except OSError as exc:
                self._message = f"Could not save the history file: {exc}"
        self._reload_history()
        self.app.create_background_task(self._drain())

    def stop_run(self) -> None:
        """End the running script without blocking the interface."""
        if self._runner is None or not self._runner.is_running:
            return
        self._stopping = True
        self._stop_thread = threading.Thread(target=self._runner.stop, daemon=True)
        self._stop_thread.start()

    def quit(self) -> None:
        """Stop any run, wait for it to end, and leave the application."""
        self.stop_run()
        if self._stop_thread is not None:
            self._stop_thread.join(timeout=STOP_WAIT_SECONDS)
        self.app.exit()

    def run(self) -> None:
        """Run the application until the user quits."""
        self.app.run()

    # -- plumbing ----------------------------------------------------------

    def _has_focus(self, widget) -> bool:
        """Whether the widget has the focus, before the application exists too."""
        app = getattr(self, "app", None)
        return app is not None and app.layout.has_focus(widget)

    @staticmethod
    def _script_problem(script: ScriptEntry) -> str | None:
        """A message when the script cannot be run, or None when it can."""
        if not script.resolved_path.is_file():
            return f"[error] file not found: {script.resolved_path}"
        if script.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {script.resolved_path}"
        return None

    def _open_output_view(self) -> None:
        self._output_view = OutputView()
        self.search_field.text = ""
        self._save_offer = False
        self._view = "output"
        self.app.layout.focus(self.search_field)

    def _leave_output(self) -> None:
        self.stop_run()
        self._save_offer = False
        self._view = "main"
        self.app.layout.focus(self.editor)
        self._refresh_status()

    async def _drain(self) -> None:
        """Hand the child's output to the view until the run has ended."""
        runner = self._runner
        view = self._output_view
        if runner is None:
            return
        while True:
            lines = runner.read_lines()
            if lines:
                view.append_lines(lines)
                self.app.invalidate()
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
        self._draining = False
        result = runner.result
        if self._stopping:
            view.append_lines(["[stopped by the user]"])
            self._last_result = "Stopped"
        elif result is not None:
            if result.exit_code != 0:
                view.append_lines([f"[exit code {result.exit_code}]"])
            self._last_result = (
                f"exit {result.exit_code} in {result.duration_seconds:.1f}s"
            )
        self._refresh_status()
        self.app.invalidate()

    def _refresh_status(self) -> None:
        if self._runner is not None and self._runner.is_running:
            # Editing the query during a run must not replace what is running
            # with what would run next.
            return
        parts = []
        if self._login is not None and self.settings.scripts:
            script = self.settings.scripts[self._script_index]
            try:
                argv = build_argv(script, self._login, self.editor.text)
                parts.append("Will run: " + " ".join(describe_command(argv).split()))
            except ValueError as exc:
                parts.append(f"[error] {exc}")
        if self._last_result:
            parts.append(self._last_result)
        self._status = "   |   ".join(parts)

    def _build_key_bindings(self) -> KeyBindings:
        bindings = KeyBindings()
        main = Condition(lambda: self._view == "main")
        output = Condition(lambda: self._view == "output")
        login = Condition(lambda: self.app.layout.has_focus(self.login_filter))
        history = Condition(lambda: self.app.layout.has_focus(self.history_filter))
        editor = Condition(lambda: self.app.layout.has_focus(self.editor))
        many_scripts = Condition(lambda: len(self.settings.scripts) > 1)

        @bindings.add("up", filter=main & (login | history))
        def _up(event):
            self._move_highlight(-1)

        @bindings.add("down", filter=main & (login | history))
        def _down(event):
            self._move_highlight(1)

        # Home and End move the highlight rather than the cursor in the filter.
        @bindings.add("home", filter=main & (login | history))
        def _list_home(event):
            self._jump_highlight(False)

        @bindings.add("end", filter=main & (login | history))
        def _list_end(event):
            self._jump_highlight(True)

        @bindings.add("enter", filter=main & login)
        def _enter_login(event):
            self._select_login()

        @bindings.add("enter", filter=main & history)
        def _enter_history(event):
            self._select_history()

        @bindings.add("escape", filter=main & history)
        def _escape_history(event):
            self.app.layout.focus(self.login_filter)

        @bindings.add("escape", filter=main & editor)
        def _escape_editor(event):
            # An empty history has nothing to pick, so the editor goes back to
            # the login box instead of into it.
            if self._history_items:
                self.app.layout.focus(self.history_filter)
            else:
                self.app.layout.focus(self.login_filter)

        @bindings.add("escape", filter=main & login)
        def _escape_login(event):
            self.login_filter.text = ""

        @bindings.add("escape", "c-j", filter=main & editor)
        def _ctrl_enter(event):
            self.run_query()

        @bindings.add("f5", filter=main)
        def _f5(event):
            self.run_query()

        @bindings.add("f2", filter=main & many_scripts)
        def _next_script(event):
            self._script_index = (self._script_index + 1) % len(self.settings.scripts)
            self._refresh_status()

        @bindings.add("c-q")
        @bindings.add("c-c")
        def _quit(event):
            self.quit()

        @bindings.add("enter", filter=output)
        def _next_match(event):
            self._output_view.next_match()

        @bindings.add("s-tab", filter=output)
        def _previous_match(event):
            self._output_view.previous_match()

        @bindings.add("f2", filter=output)
        def _match_case(event):
            self._output_view.toggle_match_case()

        @bindings.add("f3", filter=output)
        def _regex(event):
            self._output_view.toggle_regex()

        @bindings.add("f4", filter=output)
        def _hide(event):
            self._output_view.toggle_hide()

        @bindings.add("f6", filter=output)
        def _table(event):
            self._output_view.toggle_table()

        # While the table is on the arrows move the table, so they no longer
        # move the cursor in the Find line.
        @bindings.add("left", filter=output & Condition(lambda: self._output_view.table))
        def _table_left(event):
            self._output_view.scroll_side(-SIDE_STEP)

        @bindings.add("right", filter=output & Condition(lambda: self._output_view.table))
        def _table_right(event):
            self._output_view.scroll_side(SIDE_STEP)

        @bindings.add("c-s", filter=output)
        def _save(event):
            self._save_offer = True

        @bindings.add("c-x", filter=output)
        def _stop(event):
            self.stop_run()

        @bindings.add("escape", filter=output)
        def _back(event):
            self._leave_output()

        @bindings.add("up", filter=output)
        def _scroll_up(event):
            self._output_view.scroll(-1)

        @bindings.add("down", filter=output)
        def _scroll_down(event):
            self._output_view.scroll(1)

        @bindings.add("pageup", filter=output)
        def _page_up(event):
            self._output_view.scroll_page(-1)

        @bindings.add("pagedown", filter=output)
        def _page_down(event):
            self._output_view.scroll_page(1)

        # Home and End move the output rather than the cursor in the Find line.
        @bindings.add("home", filter=output)
        def _output_home(event):
            self._output_view.scroll_home()

        @bindings.add("end", filter=output)
        def _output_end(event):
            self._output_view.scroll_end()

        # The save offer. These come last on purpose: of two bindings for the
        # same key the later one wins, so while the offer is open Esc cancels
        # it instead of leaving the view, and the catch-all keeps every other
        # key out of the Find line.
        offering = Condition(lambda: self._save_offer)

        @bindings.add("r", filter=output & offering)
        @bindings.add("R", filter=output & offering)
        def _save_raw(event):
            self._save_offer = False
            self._output_view.save_to_file(self.settings.output_folder)

        @bindings.add("t", filter=output & offering)
        @bindings.add("T", filter=output & offering)
        def _save_table(event):
            self._save_offer = False
            self._output_view.save_table_csv(self.settings.output_folder)

        @bindings.add("escape", filter=output & offering)
        @bindings.add("<any>", filter=output & offering)
        def _cancel_save(event):
            self._save_offer = False

        return bindings


def ask_config_action(path: Path, message: str, input=None, output=None) -> str:
    """Show a configuration problem and return "retry" or "exit"."""
    state = {"choice": "exit", "note": ""}

    def text() -> StyleAndTextTuples:
        parts: StyleAndTextTuples = [("", f" {path}\n\n {message}\n\n")]
        if state["note"]:
            parts.append(("class:status.warn", f" {state['note']}\n\n"))
        parts.append(("", " R retry   O open config folder   any other key exit"))
        return parts

    bindings = KeyBindings()

    # prompt_toolkit puts the binding with the fewest "any" parts last and
    # calls that one, so the specific keys below win over this catch-all.
    @bindings.add("<any>")
    def _anything(event):
        state["choice"] = "exit"
        event.app.exit()

    @bindings.add("r")
    @bindings.add("R")
    def _retry(event):
        state["choice"] = "retry"
        event.app.exit()

    @bindings.add("o")
    @bindings.add("O")
    def _open(event):
        try:
            open_folder(Path(path).parent)
        except OSError as exc:
            state["note"] = f"the folder could not be opened: {exc}"
            return
        state["choice"] = "retry"
        event.app.exit()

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
        input=input if input is not None else create_key_input(),
        output=output,
    )
    app.run()
    return state["choice"]
