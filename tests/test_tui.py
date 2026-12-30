"""Tests for the text user interface, driven headless.

A real prompt_toolkit Application runs against a pipe input and a dummy output,
so no terminal is touched and no window appears. Keys are sent in stages with
a pause between them, which gives the application and its background tasks time
to act.
"""

import asyncio
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from prompt_toolkit.data_structures import Point, Size
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import (
    MouseButton,
    MouseEvent,
    MouseEventType,
    MouseModifier,
)
from prompt_toolkit.input.defaults import create_pipe_input
from prompt_toolkit.output.base import DummyOutput
from prompt_toolkit.output.plain_text import PlainTextOutput

from soqlrunner import celltext
from soqlrunner.cache import ResultCache, default_cache_path
from soqlrunner.highlight import (
    KEYWORD_STYLE,
    NUMBER_STYLE,
    STRING_STYLE,
    SoqlLexer,
)
from soqlrunner.history import History
from soqlrunner.runner import RunResult, ScriptRunner
from soqlrunner.settings import (
    ObjectsEntry,
    SchemaEntry,
    ScriptEntry,
    Settings,
    SqlServerEntry,
)
from tests.test_sqlserver import FakeConnection
from soqlrunner.tui import (
    HintLines,
    LegendLines,
    STYLE,
    StatusLines,
    Tui,
    WORKING_FRAMES,
    WORKING_FRAME_SECONDS,
    _clip_fragments,
    _config_action_text,
    _hotkey_fragments,
    _wrap_hint,
    _wrap_hint_fragments,
    _wrap_status_fragments,
    _working_frame,
    ask_config_action,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"
PAUSE = 0.2

ENTER = "\r"
CTRL_ENTER = "\x1b\n"
ESCAPE = "\x1b"
UP = "\x1b[A"
DOWN = "\x1b[B"
LEFT = "\x1b[D"
RIGHT = "\x1b[C"
F1 = "\x1bOP"
F2 = "\x1bOQ"
F4 = "\x1bOS"
F5 = "\x1b[15~"
F6 = "\x1b[17~"
F7 = "\x1b[18~"
F8 = "\x1b[19~"
F9 = "\x1b[20~"
F10 = "\x1b[21~"
F12 = "\x1b[24~"
F3 = "\x1bOR"
# Shift+F8 arrives as Escape then F8; see soqlrunner/console_input.py.
SHIFT_F8 = "\x1b" + F8
CTRL_Q = "\x11"
CTRL_C = "\x03"
S_LEFT = "\x1b[1;2D"
S_RIGHT = "\x1b[1;2C"
CTRL_R = "\x12"
CTRL_S = "\x13"
HOME = "\x1b[H"
END = "\x1b[F"
CTRL_HOME = "\x1b[1;5H"
CTRL_END = "\x1b[1;5F"
CTRL_LEFT = "\x1b[1;5D"
DELETE = "\x1b[3~"
CTRL_DELETE = "\x1b[3;5~"
CTRL_RIGHT = "\x1b[1;5C"
CTRL_0 = "\x1b[1;5p"
TAB = "\t"
PAGEUP = "\x1b[5~"
PAGEDOWN = "\x1b[6~"

_EOF = object()


def row_text(row):
    """The text of one rendered row, without its styles."""
    return "".join(text for _style, text in row)


class ShortOutput(DummyOutput):
    """A terminal that is only this many rows tall."""

    def __init__(self, rows: int) -> None:
        self.rows = rows

    def get_size(self) -> Size:
        return Size(rows=self.rows, columns=80)


class FakeRunner:
    """A ScriptRunner stand-in that hands its lines over in one go."""

    def __init__(self, lines=("one", "two"), exit_code=0, blocking=False):
        self.lines = list(lines)
        self.exit_code = exit_code
        self.blocking = blocking
        self.calls = []
        self.stop_calls = 0
        self.is_running = False
        self.finished = False
        self.result = None
        self._pending = None
        self._stopped = False

    def start(self, argv, cwd):
        self.calls.append((list(argv), Path(cwd)))
        self.is_running = True
        self._pending = list(self.lines) + [_EOF]

    def read_lines(self):
        if self._pending is None or (self.blocking and not self._stopped):
            return []
        out = []
        while self._pending:
            item = self._pending.pop(0)
            if item is _EOF:
                self.finished = True
                self.is_running = False
                self.result = RunResult(
                    exit_code=self.exit_code,
                    duration_seconds=0.1,
                    command=tuple(self.calls[-1][0]),
                )
                break
            out.append(item)
        return out

    def stop(self):
        self.stop_calls += 1
        self._stopped = True
        self.is_running = False


class HangingRunner(FakeRunner):
    """A child that never ends, even when it is stopped.

    `blocking=True` keeps `read_lines()` empty until the fake is stopped, and
    the `stop()` below deliberately does not stop it, so the run stays open
    for the whole test.
    """

    def __init__(self):
        super().__init__(blocking=True)

    def stop(self):
        self.stop_calls += 1


def make_settings(
    folder,
    logins=("ABC-DEV-UAT", "ABC-DEV-PROD", "DEF-PROD-UAT"),
    schema=False,
    objects=False,
):
    script_path = folder / "export.py"
    script_path.write_text("print('hello')\n", encoding="utf-8")
    script = ScriptEntry(
        name="export",
        path="export.py",
        params='--login {login} --soql "{soql}"',
        description="Example script",
        python=None,
        resolved_path=script_path,
    )
    schema_entry = None
    if schema:
        schema_path = folder / "schema.py"
        schema_path.write_text("print('schema')\n", encoding="utf-8")
        schema_entry = SchemaEntry(
            path="schema.py",
            params="--login {login} --table {table}",
            python=None,
            resolved_path=schema_path,
        )
    objects_entry = None
    if objects:
        objects_path = folder / "objects.py"
        objects_path.write_text("print('objects')\n", encoding="utf-8")
        objects_entry = ObjectsEntry(
            path="objects.py",
            params="--login {login}",
            python=None,
            resolved_path=objects_path,
        )
    return Settings(
        config_path=folder / "soql-runner.ini",
        history_path=folder / "query-history.ini",
        logins=tuple(logins),
        scripts=(script,),
        history_limit=100,
        schema=schema_entry,
        objects=objects_entry,
    )


class TuiTestCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)
        self.runners = []

    def factory(self, runner_class=FakeRunner):
        def make():
            runner = runner_class()
            self.runners.append(runner)
            return runner

        return make

    def history_with(self, settings, login, *queries):
        history = History(settings.history_path, settings.history_limit)
        for query in queries:
            history.add(login, query)
        return history

    async def drive(
        self,
        chunks,
        settings=None,
        history=None,
        runner_factory=None,
        startup_message="",
        output=None,
        sql_factory=None,
        settle=None,
    ):
        settings = settings if settings is not None else make_settings(self.tmp)
        history = history if history is not None else History(
            settings.history_path, settings.history_limit
        )
        factory = runner_factory if runner_factory is not None else self.factory()
        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                runner_factory=factory,
                startup_message=startup_message,
                input=pipe_input,
                output=output if output is not None else DummyOutput(),
                sql_factory=sql_factory,
            )
            task = asyncio.create_task(tui.app.run_async())
            try:
                for chunk in chunks:
                    pipe_input.send_text(chunk)
                    await asyncio.sleep(PAUSE)
                await asyncio.sleep(settle if settle is not None else PAUSE)
            finally:
                if tui.app.future is not None and not tui.app.future.done():
                    tui.app.exit()
                await task
        return tui


class MainScreenTest(TuiTestCase):
    async def test_the_startup_message_reaches_the_status_line(self):
        settings = make_settings(self.tmp)

        tui = await self.drive(
            [], settings=settings, startup_message="the history file could not be read"
        )

        self.assertEqual(tui.message, "the history file could not be read")

    async def test_typing_in_the_login_filter_clears_the_startup_message(self):
        settings = make_settings(self.tmp)

        tui = await self.drive(
            ["abc"],
            settings=settings,
            startup_message="the history file could not be read",
        )

        self.assertEqual(tui.message, "")

    async def test_focus_starts_in_the_login_filter(self):
        tui = await self.drive([])

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_typing_filters_the_login_list_and_ranks_the_best_first(self):
        tui = await self.drive(["de"])

        self.assertEqual(
            [match.text for match in tui.login_matches],
            ["DEF-PROD-UAT", "ABC-DEV-UAT", "ABC-DEV-PROD"],
        )
        self.assertEqual(tui.login_index, 0)

    async def test_typing_something_that_matches_nothing_empties_the_list(self):
        tui = await self.drive(["zzz"])

        self.assertEqual(tui.login_matches, [])

    async def test_up_and_down_move_the_highlight_and_stop_at_the_ends(self):
        tui = await self.drive([DOWN, DOWN, DOWN, UP])

        self.assertEqual(tui.login_index, 1)

    async def test_up_at_the_top_stays_at_the_top(self):
        tui = await self.drive([UP])

        self.assertEqual(tui.login_index, 0)

    async def test_enter_on_a_login_loads_its_queries_newest_first(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.selected_login, "ABC-DEV-UAT")
        self.assertEqual(
            [match.text for match in tui.history_matches],
            ["SELECT Name FROM Contact", "SELECT Id FROM Account"],
        )
        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))

    async def test_enter_with_no_match_says_so_and_stays(self):
        tui = await self.drive(["zzz", ENTER])

        self.assertEqual(tui.message, "no login matches")
        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_enter_in_history_before_a_login_says_pick_one(self):
        tui = await self.drive([])

        # Nothing has focus in the history box yet, so drive the key through
        # the same path the application uses once a login is chosen and then
        # cleared: this checks the guard on the history box itself.
        tui._select_history()

        self.assertEqual(tui.message, "pick a login first")

    async def test_enter_on_a_history_row_fills_the_editor(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER, ENTER], settings=settings, history=history)

        self.assertEqual(tui.editor.text, "SELECT Id")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_enter_in_the_editor_adds_a_line(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, "abc", ENTER, "def"], settings=settings, history=history
        )

        self.assertEqual(tui.editor.text, "SELECT Idabc\ndef")

    async def test_esc_walks_focus_up_and_clears_the_top_filter(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            ["abc", ENTER, ENTER, ESCAPE, ESCAPE, ESCAPE],
            settings=settings,
            history=history,
        )

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.login_filter.text, "")
        self.assertEqual(len(tui.login_matches), 3)

    async def test_end_jumps_to_the_last_login(self):
        tui = await self.drive([DOWN, END])

        self.assertEqual(tui.login_index, 2)

    async def test_home_jumps_to_the_first_login(self):
        tui = await self.drive([DOWN, DOWN, HOME])

        self.assertEqual(tui.login_index, 0)

    async def test_end_jumps_to_the_last_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER, END], settings=settings, history=history)

        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))
        self.assertEqual(tui.history_index, 1)

    async def test_home_jumps_to_the_first_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER, DOWN, HOME], settings=settings, history=history)

        self.assertEqual(tui.history_index, 0)

    async def test_ctrl_end_jumps_to_the_last_login(self):
        tui = await self.drive([DOWN, CTRL_END])

        self.assertEqual(tui.login_index, 2)

    async def test_ctrl_home_jumps_to_the_first_login(self):
        tui = await self.drive([DOWN, DOWN, CTRL_HOME])

        self.assertEqual(tui.login_index, 0)

    async def test_ctrl_end_jumps_to_the_last_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive([ENTER, CTRL_END], settings=settings, history=history)

        self.assertEqual(tui.history_index, 1)

    async def test_ctrl_home_jumps_to_the_first_history_row(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings, "ABC-DEV-UAT", "SELECT Id FROM Account", "SELECT Name FROM Contact"
        )

        tui = await self.drive(
            [ENTER, DOWN, CTRL_HOME], settings=settings, history=history
        )

        self.assertEqual(tui.history_index, 0)

    async def test_home_does_not_move_the_cursor_in_the_filter(self):
        tui = await self.drive(["abc", HOME])

        self.assertEqual(tui.login_filter.text, "abc")
        self.assertEqual(tui.login_filter.buffer.cursor_position, 3)

    async def test_ctrl_home_goes_to_the_start_of_the_query(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_HOME], settings=settings, history=history
        )

        self.assertEqual(tui.editor.text, "SELECT Id")
        self.assertEqual(tui.editor.buffer.cursor_position, 0)

    async def test_ctrl_end_goes_to_the_end_of_the_query(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_HOME, CTRL_END], settings=settings, history=history
        )

        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT Id"))

    async def test_home_still_goes_to_the_start_of_the_editor_line(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, "abc", ENTER, "def", HOME],
            settings=settings,
            history=history,
        )

        self.assertEqual(tui.editor.text, "SELECT Idabc\ndef")
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT Idabc\n"))

    async def test_end_still_goes_to_the_end_of_the_editor_line(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, "abc", ENTER, "def", HOME, END],
            settings=settings,
            history=history,
        )

        self.assertEqual(tui.editor.text, "SELECT Idabc\ndef")
        self.assertEqual(tui.editor.buffer.cursor_position, len(tui.editor.text))


class RunTest(TuiTestCase):
    async def test_ctrl_enter_runs_the_script(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertEqual(len(self.runners), 1)
        argv, cwd = self.runners[0].calls[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(settings.scripts[0].resolved_path))
        self.assertEqual(
            argv[2:], ["--login", "ABC-DEV-UAT", "--soql", "SELECT Id FROM Account"]
        )
        self.assertEqual(cwd, settings.scripts[0].resolved_path.parent)
        self.assertEqual(tui.view, "output")

    async def test_f5_runs_the_script_too(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive([ENTER, ENTER, F5], settings=settings, history=history)

        self.assertEqual(len(self.runners), 1)

    async def test_the_run_saves_the_query_in_the_history(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, " FROM Account", CTRL_ENTER],
            settings=settings,
            history=history,
        )

        saved = History(settings.history_path)
        saved.load()

        self.assertIn("SELECT Id FROM Account", saved.queries("ABC-DEV-UAT"))
        self.assertTrue(settings.history_path.is_file())

    async def test_running_the_same_query_twice_saves_it_once(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, ESCAPE, F5],
            settings=settings,
            history=history,
        )

        self.assertEqual(len(self.runners), 2)
        saved = History(settings.history_path)
        saved.load()
        self.assertEqual(saved.queries("ABC-DEV-UAT"), ["SELECT Id"])

    async def test_a_blank_query_does_not_run(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", " ")

        tui = await self.drive([ENTER, ENTER, F5], settings=settings, history=history)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.message, "Enter a SOQL query first.")

    async def test_the_output_view_shows_the_streamed_lines(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertEqual(tui.output_view.buffer.lines(), ["one", "two"])

    async def test_the_status_line_does_not_report_how_the_run_ended(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertNotIn("exit", row_text(tui._status_text()))

    async def test_the_output_box_still_says_how_the_run_ended(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertIn("exit 0 in", tui._output_name())

    async def test_the_output_box_says_working_while_the_data_is_pulled(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(HangingRunner),
        )

        self.assertIn("working", tui._output_name())

    async def test_the_output_box_stops_saying_working_when_the_run_ends(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER], settings=settings, history=history
        )

        self.assertNotIn("working", tui._output_name())

    async def test_the_working_indicator_keeps_redrawing_while_it_waits(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        redraws = []

        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                runner_factory=self.factory(HangingRunner),
                input=pipe_input,
                output=DummyOutput(),
            )
            original = tui.app.invalidate
            tui.app.invalidate = lambda: (redraws.append(1), original())[1]
            task = asyncio.create_task(tui.app.run_async())
            try:
                for chunk in (ENTER, ENTER, CTRL_ENTER):
                    pipe_input.send_text(chunk)
                    await asyncio.sleep(PAUSE)
                redraws.clear()
                await asyncio.sleep(1.0)
            finally:
                if tui.app.future is not None and not tui.app.future.done():
                    tui.app.exit()
                await task

        self.assertGreaterEqual(len(redraws), 3)

    async def test_a_second_run_is_refused_until_the_first_is_drained(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, ESCAPE, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(HangingRunner),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.message, "A run is already in progress.")

    async def test_ctrl_q_exits_and_stops_a_running_child(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, CTRL_Q],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(blocking=True)),
        )

        self.assertEqual(self.runners[0].stop_calls, 1)


class OutputViewKeysTest(TuiTestCase):
    async def run_and_then(self, chunks, runner_factory=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=runner_factory,
        )

    async def test_typing_in_the_search_line_searches(self):
        tui = await self.run_and_then(["one"])

        self.assertEqual(len(tui.output_view.buffer.matches()), 1)
        self.assertEqual(tui.output_view.error, "")

    async def test_enter_moves_to_the_next_match(self):
        tui = await self.run_and_then(["o", ENTER, ENTER])

        self.assertEqual(tui.output_view.buffer.current().line_index, 1)

    async def test_f4_hides_the_non_matching_lines(self):
        tui = await self.run_and_then(["one", F4])

        self.assertEqual(tui.output_view.buffer.visible_lines(), ["one"])

    async def test_f2_toggles_match_case(self):
        tui = await self.run_and_then(["ONE", F2])

        self.assertTrue(tui.output_view.match_case)
        self.assertEqual(tui.output_view.buffer.matches(), [])

    async def test_ctrl_s_offers_the_choice_and_writes_nothing_yet(self):
        tui = await self.run_and_then([CTRL_S])

        self.assertEqual(list(self.tmp.glob("soql-output-*")), [])
        self.assertIn("raw output", row_text(tui._output_hint_text()))

    async def test_r_saves_the_raw_output_and_closes_the_offer(self):
        tui = await self.run_and_then([CTRL_S, "r"])

        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "one\ntwo\n")
        self.assertTrue(tui.output_view.message.startswith("saved "))
        self.assertNotIn("raw output", row_text(tui._output_hint_text()))

    async def test_t_saves_the_table_as_csv(self):
        tui = await self.run_and_then(
            [CTRL_S, "t"],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['[{"Id": "1", "Name": "a"}]'])
            ),
        )

        saved = list(self.tmp.glob("soql-output-*.csv"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(
            saved[0].read_text(encoding="utf-8-sig").splitlines(),
            ["Id,Name", "1,a"],
        )
        self.assertEqual(list(self.tmp.glob("soql-output-*.txt")), [])

    async def test_t_on_output_that_is_not_json_says_so(self):
        tui = await self.run_and_then([CTRL_S, "t"])

        self.assertEqual(list(self.tmp.glob("soql-output-*")), [])
        self.assertEqual(tui.output_view.message, "not a JSON list of records")

    async def test_esc_cancels_the_offer_and_stays_in_the_view(self):
        tui = await self.run_and_then([CTRL_S, ESCAPE])

        self.assertEqual(tui.view, "output")
        self.assertEqual(list(self.tmp.glob("soql-output-*")), [])

    async def test_another_key_cancels_the_offer_and_is_not_typed(self):
        tui = await self.run_and_then([CTRL_S, "x"])

        self.assertEqual(tui.search_field.text, "")
        self.assertEqual(list(self.tmp.glob("soql-output-*")), [])
        self.assertNotIn("raw output", row_text(tui._output_hint_text()))

    async def test_esc_leaves_the_view_and_stops_a_running_child(self):
        tui = await self.run_and_then(
            [ESCAPE], runner_factory=self.factory(lambda: FakeRunner(blocking=True))
        )

        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners[0].stop_calls, 1)
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_f5_shows_the_formatted_output_first(self):
        tui = await self.run_and_then(
            [F5],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['{"Id": "006", "Name": "First"}'])
            ),
        )

        self.assertEqual(tui.output_view.view_name(), "formatted")
        rows = [row_text(row) for row in tui.output_view.rows(6, 40)]
        self.assertEqual(rows[1], '  "Id":   "006",')

    async def test_f5_twice_turns_json_output_into_a_table(self):
        tui = await self.run_and_then(
            [F5, F5],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['[{"Id": "1", "Name": "a"}]'])
            ),
        )

        self.assertTrue(tui.output_view.table)
        self.assertIn("Name", row_text(tui.output_view.rows(6, 40)[0]))

    async def test_the_option_row_names_the_view(self):
        tui = await self.run_and_then(
            [F5],
            runner_factory=self.factory(
                lambda: FakeRunner(lines=['[{"Id": "1", "Name": "a"}]'])
            ),
        )

        self.assertIn("view: formatted", row_text(tui._search_line_text()))

    async def test_the_arrows_move_the_bar_in_the_table(self):
        records = '[{"Id": "1", "Name": "a"}, {"Id": "2", "Name": "b"}]'

        tui = await self.run_and_then(
            [F5, F5, RIGHT, DOWN],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        grid = tui.output_view.grid
        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    async def test_the_arrows_still_scroll_the_text_view(self):
        tui = await self.run_and_then([UP], runner_factory=self.many_lines())

        self.assertFalse(tui.output_view.table)
        self.assertFalse(tui.output_view.follow)

    def many_lines(self):
        return self.factory(
            lambda: FakeRunner(lines=[f"line {index}" for index in range(100)])
        )

    async def test_home_goes_to_the_top_of_the_output(self):
        tui = await self.run_and_then([HOME], runner_factory=self.many_lines())

        self.assertFalse(tui.output_view.follow)
        self.assertEqual(tui.output_view.top, 0)

    async def test_end_goes_to_the_bottom_of_the_output(self):
        # Scrolling up first is what makes this prove something: without an
        # End binding the pane would still be sitting above the tail.
        tui = await self.run_and_then([UP, UP, END], runner_factory=self.many_lines())
        view = tui.output_view

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(view.height, 80)[-1]), "line 99")

    async def test_home_and_end_move_the_bar_across_the_columns(self):
        records = '[{"A": "1", "B": "2", "C": "3"}]'

        tui = await self.run_and_then(
            [F5, F5, END],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(tui.output_view.grid.column_index, 2)

        tui = await self.run_and_then(
            [F5, F5, END, HOME],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(tui.output_view.grid.column_index, 0)

    async def test_ctrl_home_goes_to_the_top_of_the_output(self):
        tui = await self.run_and_then([CTRL_HOME], runner_factory=self.many_lines())

        self.assertFalse(tui.output_view.follow)
        self.assertEqual(tui.output_view.top, 0)

    async def test_ctrl_end_goes_to_the_bottom_of_the_output(self):
        tui = await self.run_and_then(
            [UP, UP, CTRL_END], runner_factory=self.many_lines()
        )
        view = tui.output_view

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(view.height, 80)[-1]), "line 99")

    async def test_ctrl_home_and_ctrl_end_move_the_bar_through_the_rows(self):
        records = '[{"A": "1", "B": "2"}, {"A": "3", "B": "4"}, {"A": "5", "B": "6"}]'

        tui = await self.run_and_then(
            [F5, F5, RIGHT, CTRL_END],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(
            (tui.output_view.grid.row_index, tui.output_view.grid.column_index), (2, 1)
        )

        tui = await self.run_and_then(
            [F5, F5, RIGHT, CTRL_END, CTRL_HOME],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )
        self.assertEqual(
            (tui.output_view.grid.row_index, tui.output_view.grid.column_index), (0, 1)
        )

    async def test_f8_moves_to_the_next_match(self):
        tui = await self.run_and_then(["o", F8, F8])

        self.assertEqual(tui.output_view.buffer.current().line_index, 1)

    async def test_shift_f8_moves_to_the_previous_match(self):
        tui = await self.run_and_then(["o", F8, F8, SHIFT_F8])

        self.assertEqual(tui.output_view.buffer.current().line_index, 0)

    async def test_f3_toggles_regex(self):
        tui = await self.run_and_then(["o|n", F3])

        self.assertTrue(tui.output_view.use_regex)
        self.assertGreater(tui.output_view.buffer.match_count(), 0)

    async def test_ctrl_r_no_longer_toggles_regex(self):
        tui = await self.run_and_then(["o|n", CTRL_R])

        self.assertFalse(tui.output_view.use_regex)
        self.assertEqual(tui.search_field.text, "o|n")
        self.assertFalse(tui.app.layout.is_searching)

    async def test_f8_steps_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F5, F5, F8],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 1)

    async def test_page_down_moves_the_bar_a_screen_of_rows(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(40)) + "]"

        # PAGE_DOWN is defined further down this file, next to the field picker.
        tui = await self.run_and_then(
            [F5, F5, PAGE_DOWN],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertGreater(tui.output_view.grid.row_index, 0)

    async def test_shift_f8_steps_back_through_the_table_cells(self):
        records = '[{"Name": "alpha"}, {"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["alpha", F5, F5, F8, SHIFT_F8],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertEqual(tui.output_view.grid.row_index, 0)

    async def test_f3_toggles_regex_in_the_table(self):
        records = '[{"Name": "alpha"}]'

        tui = await self.run_and_then(
            ["al.ha", F5, F5, F3],
            runner_factory=self.factory(lambda: FakeRunner(lines=[records])),
        )

        self.assertTrue(tui.output_view.use_regex)
        self.assertEqual(tui.output_view.match_count(), 1)


class OutputBorderTest(TuiTestCase):
    async def run_lines(self, chunks=(), lines=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        lines = lines if lines is not None else [f"line {index}" for index in range(100)]
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=lines)),
        )

    async def test_the_border_shows_the_position(self):
        tui = await self.run_lines()

        top = row_text(tui.output_box.top_line(120))

        self.assertIn("lines ", top)
        self.assertIn("of 100", top)
        self.assertIn("100%", top)
        self.assertTrue(top.endswith("following ┐"))

    async def test_the_border_says_rows_in_the_table(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(30)) + "]"

        tui = await self.run_lines([F5, F5], lines=[records])

        top = row_text(tui.output_box.top_line(120))
        self.assertIn("rows ", top)
        self.assertIn("of 30", top)
        self.assertIn("cols 1 of 1", top)

    async def test_a_tight_label_drops_the_columns_before_the_rows(self):
        records = "[" + ", ".join('{"Id": "%03d"}' % index for index in range(30)) + "]"

        tui = await self.run_lines([F5, F5], lines=[records])

        tight = tui._output_position(12)

        self.assertTrue(tight.startswith("rows "))
        self.assertNotIn("cols", tight)

    async def test_a_very_tight_label_keeps_only_the_range(self):
        wide = '[{"Id": "0063k00000vxnbmBAD", "Name": "%s"}]' % ("x" * 100)

        tui = await self.run_lines([F5, F5], lines=[wide])

        self.assertTrue(tui._output_position(12).startswith("rows "))
        self.assertTrue(tui._output_position(6).endswith("..."))

    async def test_a_narrow_border_drops_the_position(self):
        tui = await self.run_lines()

        narrow = row_text(tui.output_box.top_line(45))

        self.assertIn("following", row_text(tui.output_box.top_line(120)))
        self.assertNotIn("following", narrow)
        self.assertTrue(narrow.endswith("┐"))

    async def test_the_login_box_has_no_position(self):
        tui = await self.drive([])

        top = row_text(tui.login_box.top_line(80))

        self.assertTrue(top.endswith("┐"))
        self.assertNotIn("%", top)


class ConfigErrorScreenTest(unittest.TestCase):
    def ask(self, keys, path):
        with create_pipe_input() as pipe_input:
            pipe_input.send_text(keys)
            return ask_config_action(
                path, "file not found", input=pipe_input, output=DummyOutput()
            )

    def test_r_returns_retry(self):
        self.assertEqual(self.ask("r", Path("C:/work/soql-runner.ini")), "retry")

    def test_a_capital_r_returns_retry(self):
        self.assertEqual(self.ask("R", Path("C:/work/soql-runner.ini")), "retry")

    def test_any_other_key_exits(self):
        self.assertEqual(self.ask("x", Path("C:/work/soql-runner.ini")), "exit")

    def test_o_opens_the_folder_and_retries(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=TMP_ROOT) as folder:
            path = Path(folder) / "soql-runner.ini"
            with mock.patch("soqlrunner.tui.open_folder") as open_folder:
                choice = self.ask("o", path)

        self.assertEqual(choice, "retry")
        open_folder.assert_called_once_with(Path(folder))

    def test_o_stays_on_the_screen_when_the_folder_is_missing(self):
        missing = TMP_ROOT / "no-such-folder" / "soql-runner.ini"

        # The screen stays up after O, so the key that follows is the one
        # that ends it.
        self.assertEqual(self.ask("ox", missing), "exit")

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


class BoxesAndColourTest(TuiTestCase):
    async def test_the_three_areas_are_boxed(self):
        buffer = StringIO()

        await self.drive([], output=PlainTextOutput(buffer))

        screen = buffer.getvalue()
        self.assertIn("┌─ ▶ Login ", screen)
        self.assertIn("┌─ History (pick a login) ", screen)
        self.assertIn("┌─ SOQL ", screen)
        self.assertIn("└", screen)
        self.assertIn("│", screen)

    async def test_the_focused_area_is_the_bold_one(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.history_box.border_class(), "class:border.history.focus")
        self.assertEqual(tui.login_box.border_class(), "class:idle")
        self.assertEqual(tui.editor_box.border_class(), "class:idle")

    async def test_each_area_has_its_own_colour(self):
        from soqlrunner.tui import STYLE

        colours = {
            area: STYLE.get_attrs_for_style_str(f"class:border.{area}.focus").color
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
        # A box that can take the focus is dim, and carries no colour, while
        # another one holds it.
        idle = STYLE.get_attrs_for_style_str("class:idle")
        self.assertEqual(idle.color, "")
        self.assertTrue(idle.dim)

    async def test_the_focused_box_carries_the_marker_and_the_others_do_not(self):
        tui = await self.drive([])

        self.assertIn("┌─ ▶ Login ", row_text(tui.login_box.top_line(80)))
        self.assertNotIn("▶", row_text(tui.history_box.top_line(80)))
        self.assertNotIn("▶", row_text(tui.editor_box.top_line(80)))

    async def test_the_marker_is_drawn_in_the_border_class(self):
        tui = await self.drive([])

        marked = [style for style, text in tui.login_box.top_line(80) if "▶" in text]

        self.assertEqual(marked, ["class:border.login.focus"])

    async def test_a_box_that_never_takes_the_focus_keeps_its_colour(self):
        tui = await self.drive([])

        self.assertEqual(tui.output_box.border_class(), "class:border.output")
        self.assertEqual(tui.cell_box.border_class(), "class:border.output")

    async def test_a_narrow_box_clips_the_marker_with_its_name(self):
        tui = await self.drive([])

        top = row_text(tui.login_box.top_line(8))

        self.assertIn("▶", top)
        self.assertNotIn("Login", top)
        self.assertTrue(top.endswith("┐"))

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


class MainLayoutTest(TuiTestCase):
    async def test_the_login_and_history_boxes_share_a_row(self):
        tui = await self.drive([])

        self.assertEqual(tui.login_box.height, tui.history_box.height)
        self.assertLess(tui.login_box.width, tui.history_box.width)
        self.assertEqual(
            tui.login_box.width + tui.history_box.width, tui.editor_box.width
        )

    async def test_the_row_of_boxes_takes_one_third_of_the_height(self):
        tui = await self.drive([])

        row = tui.login_box.height
        editor = tui.editor_box.height
        strip = tui._main_strip_rows(80)

        # The headless terminal is 40 rows and 80 columns. The title takes one
        # row, the status line one and the hint line two, because its text does
        # not fit one row; the row and the editor share the rest.
        self.assertEqual(strip, 4)
        self.assertEqual(row + editor, 40 - strip)
        self.assertEqual(row, 12)
        self.assertEqual(editor, 24)

    async def test_the_row_is_a_third_at_every_height(self):
        for rows, row, editor in ((30, 8, 18), (24, 6, 14), (20, 5, 11), (16, 4, 8)):
            with self.subTest(rows=rows):
                tui = await self.drive([], output=ShortOutput(rows))

                self.assertEqual(tui.login_box.height, row)
                self.assertEqual(tui.editor_box.height, editor)

    async def test_the_row_keeps_four_rows_when_a_third_is_less(self):
        for rows, editor in ((14, 6), (13, 5)):
            with self.subTest(rows=rows):
                tui = await self.drive([], output=ShortOutput(rows))

                self.assertEqual(tui.login_box.height, 4)
                self.assertEqual(tui.editor_box.height, editor)

    async def test_below_twelve_rows_nothing_changes(self):
        tui = await self.drive([], output=ShortOutput(11))

        # The boxes are not drawn at all, so their height is still the one they
        # start with, and the editor keeps its five rows.
        self.assertEqual(tui.login_box.height, 1)
        self.assertEqual(tui.editor_box.height, 5)

    async def test_the_login_box_takes_a_third_of_the_width(self):
        tui = await self.drive([])

        login = tui.login_box.width
        history = tui.history_box.width

        self.assertLessEqual(abs(history - 2 * login), 2)

    async def test_the_editor_keeps_its_three_lines_on_a_short_terminal(self):
        tui = await self.drive([], output=ShortOutput(13))

        self.assertEqual(tui.editor_box.height, 5)
        self.assertEqual(tui.login_box.height, 4)

    async def test_twelve_rows_leaves_no_room_for_the_boxes(self):
        tui = await self.drive([], output=ShortOutput(12))

        # The strip takes four rows at this width and the editor keeps its
        # five, so the row of boxes has nothing left to be drawn in. Nothing
        # on the status bar is cut short to make room for it.
        self.assertEqual(tui.editor_box.height, 5)
        self.assertEqual(tui.login_box.height, 1)

    async def test_the_boxes_are_drawn_side_by_side_with_the_editor_below(self):
        buffer = StringIO()

        await self.drive([], output=PlainTextOutput(buffer))

        lines = buffer.getvalue().split("\n")
        top = next(index for index, line in enumerate(lines) if "┌─ ▶ Login " in line)
        editor = next(index for index, line in enumerate(lines) if "┌─ SOQL " in line)

        self.assertIn("┌─ History", lines[top])
        self.assertGreater(editor, top)

    async def test_the_frame_the_application_closes_on_draws_the_boxes(self):
        # prompt_toolkit renders once more while the application closes, and
        # that frame stops at the sizes the boxes prefer. The boxes have to be
        # in it, or the screen is left without them when the tool exits.
        buffer = StringIO()
        settings = make_settings(self.tmp)
        history = History(settings.history_path, settings.history_limit)

        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                input=pipe_input,
                output=PlainTextOutput(buffer),
            )
            task = asyncio.create_task(tui.app.run_async())
            await asyncio.sleep(PAUSE)
            mark = buffer.tell()
            tui.app.exit()
            await task

        tail = buffer.getvalue()[mark:]
        self.assertIn("┌─ ▶ Login", tail)
        self.assertIn("┌─ History", tail)
        self.assertIn("┌─ SOQL", tail)


class ListWindowTest(TuiTestCase):
    def many_logins(self):
        return make_settings(self.tmp, logins=tuple(f"LOGIN-{n:02d}" for n in range(20)))

    def many_queries(self, settings):
        queries = [
            f"SELECT Id FROM Account WHERE Name = 'query {n:02d}'" for n in range(20)
        ]
        return self.history_with(settings, "ABC-DEV-UAT", *queries)

    async def test_down_moves_the_login_bar_inside_the_page(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)  # the list is five rows tall
        tui._move_highlight(1)
        tui._move_highlight(1)

        self.assertEqual(tui.login_index, 2)
        self.assertEqual(tui.login_top, 0)

    async def test_the_login_window_scrolls_only_at_the_bottom_edge(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(4):
            tui._move_highlight(1)

        self.assertEqual(tui.login_index, 4)
        self.assertEqual(tui.login_top, 0)

        tui._move_highlight(1)

        self.assertEqual(tui.login_index, 5)
        self.assertEqual(tui.login_top, 1)

    async def test_up_scrolls_the_login_window_back_at_the_top_edge(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(6):
            tui._move_highlight(1)
        self.assertEqual(tui.login_top, 2)

        for _ in range(4):
            tui._move_highlight(-1)

        self.assertEqual(tui.login_index, 2)
        self.assertEqual(tui.login_top, 2)

        tui._move_highlight(-1)

        self.assertEqual(tui.login_index, 1)
        self.assertEqual(tui.login_top, 1)

    async def test_home_and_end_take_the_login_window_to_the_top_and_bottom(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        tui._jump_highlight(True)

        self.assertEqual(tui.login_index, 19)
        self.assertEqual(tui.login_top, 15)

        tui._jump_highlight(False)

        self.assertEqual(tui.login_index, 0)
        self.assertEqual(tui.login_top, 0)

    async def test_a_login_filter_puts_the_window_back_at_the_top(self):
        tui = await self.drive([], settings=self.many_logins())

        tui._login_rows(5, 40)
        for _ in range(8):
            tui._move_highlight(1)
        self.assertEqual(tui.login_top, 4)

        tui.login_filter.text = "LOGIN-1"

        self.assertEqual(tui.login_index, 0)
        self.assertEqual(tui.login_top, 0)

    async def test_down_moves_the_history_bar_inside_the_page(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        tui._move_highlight(1)
        tui._move_highlight(1)

        self.assertEqual(tui.history_index, 2)
        self.assertEqual(tui.history_top, 0)

    async def test_the_history_window_scrolls_only_at_the_bottom_edge(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        for _ in range(4):
            tui._move_highlight(1)

        self.assertEqual(tui.history_index, 4)
        self.assertEqual(tui.history_top, 0)

        tui._move_highlight(1)

        self.assertEqual(tui.history_index, 5)
        self.assertEqual(tui.history_top, 1)

    async def test_home_and_end_take_the_history_window_to_the_top_and_bottom(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        tui._jump_highlight(True)

        self.assertEqual(tui.history_index, 19)
        self.assertEqual(tui.history_top, 15)

        tui._jump_highlight(False)

        self.assertEqual(tui.history_index, 0)
        self.assertEqual(tui.history_top, 0)

    async def test_a_history_filter_puts_the_window_back_at_the_top(self):
        settings = make_settings(self.tmp)
        tui = await self.drive(
            [ENTER], settings=settings, history=self.many_queries(settings)
        )

        tui._history_rows(5, 60)
        for _ in range(8):
            tui._move_highlight(1)
        self.assertEqual(tui.history_top, 4)

        tui.history_filter.text = "query 1"

        self.assertEqual(tui.history_index, 0)
        self.assertEqual(tui.history_top, 0)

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


class EmptyHistoryTest(TuiTestCase):
    async def test_enter_on_a_login_with_no_queries_goes_to_the_editor(self):
        settings = make_settings(self.tmp)
        history = History(settings.history_path, settings.history_limit)

        tui = await self.drive([ENTER], settings=settings, history=history)

        self.assertEqual(tui.selected_login, "ABC-DEV-UAT")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_esc_from_the_editor_goes_back_to_the_login(self):
        tui = await self.drive([ENTER])
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

        tui = await self.drive([ENTER, ESCAPE])

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_esc_from_the_editor_goes_to_the_history_when_there_are_queries(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, ESCAPE], settings=settings, history=history
        )

        self.assertTrue(tui.app.layout.has_focus(tui.history_filter))

    async def test_the_history_box_says_when_there_are_no_queries(self):
        tui = await self.drive([ENTER])

        self.assertEqual(
            tui.history_box.name(), "History (ABC-DEV-UAT, no queries yet)"
        )
        self.assertEqual(row_text(tui._history_rows(1, 40)[0]), "   (no queries yet)")

    async def test_the_history_box_says_pick_a_login_before_one_is_chosen(self):
        tui = await self.drive([])

        self.assertEqual(tui.history_box.name(), "History (pick a login)")
        self.assertEqual(row_text(tui._history_rows(1, 40)[0]), "   (pick a login)")


class HistoryPreviewTest(TuiTestCase):
    def settings_and_history(self):
        settings = make_settings(self.tmp)
        history = self.history_with(
            settings,
            "ABC-DEV-UAT",
            "SELECT Id FROM Account",
            "SELECT Name FROM Contact",
        )
        return settings, history

    async def test_the_bar_fills_an_empty_editor(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)

        # The newest query is the first row of the list.
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")
        self.assertEqual(tui.editor.buffer.cursor_position, 0)

    async def test_the_preview_follows_the_bar(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, DOWN], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

        tui = await self.drive([ENTER, END], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

        tui = await self.drive([ENTER, END, HOME], settings=settings, history=history)
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

    async def test_a_filter_that_matches_nothing_leaves_the_editor_alone(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, "zzz"], settings=settings, history=history)

        self.assertEqual(tui.history_matches, [])
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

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

    async def test_the_preview_starts_again_when_the_editor_is_emptied(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER], settings=settings, history=history)
        tui.editor.text = ""
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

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

    async def test_leaving_the_history_box_keeps_the_preview(self):
        settings, history = self.settings_and_history()

        tui = await self.drive([ENTER, ESCAPE], settings=settings, history=history)

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))
        self.assertEqual(tui.editor.text, "SELECT Name FROM Contact")

        # Back in the history box with the text untouched, the preview follows
        # the bar again.
        tui.app.layout.focus(tui.history_filter)
        tui._move_highlight(1)

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_a_long_query_is_wrapped_and_not_cut(self):
        query = (
            "SELECT Id, Name, Amount__c, Region__c FROM Account "
            "WHERE Name = 'a value long enough to need more than one line'"
        )
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", query)
        buffer = StringIO()

        tui = await self.drive(
            [ENTER],
            settings=settings,
            history=history,
            output=PlainTextOutput(buffer),
        )

        self.assertEqual(tui.editor.text, query)
        frame = "".join(buffer.getvalue().split())
        # The editor wraps the query across its rows, and the rails between
        # those rows are not part of the text.
        for rail in "│┌┐└┘─":
            frame = frame.replace(rail, "")
        self.assertIn("".join(query.split()), frame)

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


# What the example schema tool prints: a header, a rule, then one row per
# field. Id is already in the query used by most of the tests below.
SCHEMA_ROWS = [
    "API Name   Type       Length  Required  Custom  Label",
    "------------------------------------------------------",
    "Id         id         18      False     False   Record ID",
    "Name       string     255     True      False   Name",
    "Amount__c  currency   0       False     True    Amount",
    "Region__c  picklist   255     False     True    Region",
]

SPACE = " "
PAGE_UP = "\x1b[5~"
PAGE_DOWN = "\x1b[6~"
CTRL_A = "\x01"
CTRL_N = "\x0e"
CTRL_SPACE = "\x00"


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


class FieldsViewTest(TuiTestCase):
    def schema_settings(self):
        return make_settings(self.tmp, schema=True)

    def schema_runner(self, lines=None, exit_code=0, blocking=False):
        rows = SCHEMA_ROWS if lines is None else lines
        return self.factory(
            lambda: FakeRunner(lines=rows, exit_code=exit_code, blocking=blocking)
        )

    async def open_fields(
        self,
        chunks=(),
        query="SELECT Id FROM Account",
        runner_factory=None,
        settings=None,
    ):
        settings = settings if settings is not None else self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", query)
        factory = runner_factory if runner_factory is not None else self.schema_runner()
        return await self.drive(
            [ENTER, ENTER, F7, *chunks],
            settings=settings,
            history=history,
            runner_factory=factory,
        )

    async def test_the_hint_line_offers_f7(self):
        tui = await self.drive([])

        self.assertIn("F7 fields", row_text(tui._hint_text()))

    async def test_f7_without_a_login_says_so(self):
        tui = await self.drive([F7], settings=self.schema_settings())

        self.assertEqual(tui.message, "Select a login first.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f7_without_a_table_says_so(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive([ENTER, ENTER, F7], settings=settings, history=history)

        self.assertEqual(tui.message, "No table name found in the query.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f7_without_a_schema_section_says_so(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive([ENTER, ENTER, F7], settings=settings, history=history)

        self.assertEqual(tui.message, "No schema tool is configured.")
        self.assertEqual(self.runners, [])

    async def test_f7_with_a_missing_tool_file_says_so(self):
        settings = replace(
            self.schema_settings(),
            schema=SchemaEntry(
                path="gone.py",
                params="--table {table}",
                python=None,
                resolved_path=self.tmp / "gone.py",
            ),
        )
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive([ENTER, ENTER, F7], settings=settings, history=history)

        self.assertIn("file not found", tui.message)
        self.assertEqual(self.runners, [])

    async def test_f7_starts_the_tool_with_the_login_and_the_table(self):
        settings = self.schema_settings()

        tui = await self.open_fields(settings=settings)

        self.assertEqual(len(self.runners), 1)
        argv, cwd = self.runners[0].calls[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(settings.schema.resolved_path))
        self.assertEqual(argv[2:], ["--login", "ABC-DEV-UAT", "--table", "Account"])
        self.assertEqual(cwd, settings.schema.resolved_path.parent)
        self.assertEqual(tui.view, "fields")

    async def test_the_list_appears_when_the_tool_ends(self):
        tui = await self.open_fields()

        self.assertEqual(tui.fields_state, "ready")
        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertEqual(len(rows), 6)
        self.assertTrue(rows[2].startswith(" [x] Id"))
        self.assertIn("Record ID", rows[2])
        self.assertIn("Region", rows[5])

    async def test_the_box_names_the_table(self):
        tui = await self.open_fields()

        self.assertIn("Account", tui.fields_box.name())

    async def test_the_view_shows_the_loading_line_while_the_tool_runs(self):
        tui = await self.open_fields(runner_factory=self.schema_runner(blocking=True))

        self.assertEqual(tui.fields_state, "loading")
        self.assertIn("loading", row_text(tui._fields_rows(5, 60)[0]))

    async def test_a_second_f7_on_the_same_table_starts_no_second_tool(self):
        tui = await self.open_fields(chunks=[ESCAPE, F7])

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.fields_state, "ready")

    async def test_a_request_for_another_table_is_refused_while_one_runs(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7, ESCAPE],
            settings=settings,
            history=history,
            runner_factory=self.schema_runner(blocking=True),
        )
        tui.editor.text = "SELECT Id FROM Contact"
        tui.open_fields()

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.message, "A schema request is already running.")

    async def test_a_failed_request_is_tried_again(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        await self.drive(
            [ENTER, ENTER, F7, ESCAPE, F7],
            settings=settings,
            history=history,
            runner_factory=self.schema_runner(lines=["nothing here"]),
        )

        self.assertEqual(len(self.runners), 2)

    async def test_space_ticks_and_enter_inserts_in_schema_order(self):
        tui = await self.open_fields(
            chunks=[DOWN, DOWN, DOWN, SPACE, HOME, DOWN, SPACE, ENTER]
        )

        self.assertEqual(tui.editor.text, "SELECT Id, Name, Region__c FROM Account")
        self.assertEqual(tui.view, "main")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(
            tui.editor.buffer.cursor_position, len("SELECT Id, Name, Region__c")
        )

    async def test_space_unticks_a_field_in_the_query(self):
        tui = await self.open_fields(chunks=[SPACE])

        self.assertEqual(tui.fields_removed, {"Id"})
        self.assertEqual(tui.fields_message, "")

    async def test_space_again_puts_a_field_in_the_query_back(self):
        tui = await self.open_fields(chunks=[SPACE, SPACE])

        self.assertEqual(tui.fields_removed, set())

    async def test_a_field_in_the_query_in_another_case_opens_ticked(self):
        tui = await self.open_fields(query="SELECT id FROM Account")

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertTrue(rows[2].startswith(" [x] Id"))

    async def test_enter_with_nothing_to_change_leaves_the_query_alone(self):
        tui = await self.open_fields(chunks=[ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.fields_message, "Nothing to change.")

    async def test_esc_cancels_and_leaves_the_query_alone(self):
        tui = await self.open_fields(chunks=[DOWN, SPACE, ESCAPE])

        self.assertEqual(tui.view, "main")
        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_a_field_in_the_query_shows_an_empty_box_when_unticked(self):
        tui = await self.open_fields(chunks=[SPACE])

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertTrue(rows[2].startswith(" [ ] Id"))

    async def test_enter_takes_a_field_out_of_the_query(self):
        tui = await self.open_fields(chunks=[SPACE, ENTER])

        self.assertEqual(tui.editor.text, "SELECT  FROM Account")
        self.assertEqual(tui.view, "main")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT "))

    async def test_enter_removes_and_adds_in_one_go(self):
        tui = await self.open_fields(chunks=[SPACE, DOWN, SPACE, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Name FROM Account")
        self.assertEqual(tui.editor.buffer.cursor_position, len("SELECT Name"))

    async def test_the_status_line_counts_the_fields_enter_would_leave(self):
        tui = await self.open_fields(chunks=[SPACE, DOWN, SPACE])

        self.assertEqual(
            row_text(tui._fields_status_text()), " 4 fields   1 in the query"
        )

    async def test_the_hint_line_offers_tick_untick_and_apply(self):
        tui = await self.open_fields()

        hint = row_text(tui._fields_hint_text())

        self.assertIn("Space tick / untick", hint)
        self.assertIn("Enter apply", hint)

    async def test_the_filter_narrows_the_list(self):
        tui = await self.open_fields(chunks=[DOWN, SPACE, "reg"])

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertEqual(len(rows), 3)
        self.assertIn("Region__c", rows[2])
        self.assertEqual(tui.fields_ticks, {"Name"})

    async def test_a_tick_survives_the_filter_and_is_inserted(self):
        tui = await self.open_fields(chunks=[DOWN, SPACE, "reg", ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id, Name FROM Account")

    async def test_home_and_end_jump_in_the_list(self):
        tui = await self.open_fields(chunks=[END])
        self.assertEqual(tui.fields_index, 3)

        tui = await self.open_fields(chunks=[END, HOME])
        self.assertEqual(tui.fields_index, 0)

    async def test_ctrl_end_and_ctrl_home_take_the_window_to_the_bottom_and_top(self):
        tui = await self.open_fields(chunks=[CTRL_END])

        self.assertEqual(tui.fields_index, 3)

        tui = await self.open_fields(chunks=[CTRL_END, CTRL_HOME])

        self.assertEqual(tui.fields_index, 0)

    async def test_a_tool_that_fails_shows_the_reason_and_its_output(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(
                lines=["login: ABC-DEV-UAT", "no schema for Account"], exit_code=1
            )
        )

        self.assertEqual(tui.fields_state, "failed")
        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertIn("exit code 1", rows[0])
        self.assertIn("no schema for Account", "".join(rows))

    async def test_output_with_no_table_is_a_failure(self):
        tui = await self.open_fields(runner_factory=self.schema_runner(lines=["nothing here"]))

        self.assertEqual(tui.fields_state, "failed")
        rows = [row_text(row) for row in tui._fields_rows(10, 80)]
        self.assertIn("No schema table", rows[0])

    async def test_quitting_stops_the_tool(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        await self.drive(
            [ENTER, ENTER, F7, CTRL_Q],
            settings=settings,
            history=history,
            runner_factory=self.schema_runner(blocking=True),
        )

        self.assertEqual(self.runners[0].stop_calls, 1)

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
        self.assertEqual(selected_row(rows), 4)
        self.assertIn("Id", row_text(rows[2]))

    async def test_the_window_scrolls_only_when_the_bar_reaches_the_bottom(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(4):
            tui._move_field(1)

        self.assertEqual(tui.fields_index, 4)
        self.assertEqual(tui.fields_top, 2)

        tui._move_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 3)
        self.assertEqual(selected_row(rows), 4)

    async def test_up_scrolls_the_window_back_at_the_top_edge(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(6):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 4)

        tui._move_field(-1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 4)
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
        self.assertEqual(tui.fields_top, 17)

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
        self.assertEqual(tui.fields_top, 17)
        self.assertEqual(selected_row(rows), 4)
        self.assertIn("Field_19", row_text(rows[4]))

        tui._jump_field(False)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)
        self.assertEqual(selected_row(rows), 2)
        self.assertIn("Id", row_text(rows[2]))

    async def test_a_filter_puts_the_window_back_at_the_top(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        for _ in range(8):
            tui._move_field(1)
        self.assertEqual(tui.fields_top, 6)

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
        self.assertEqual(tui.fields_top, 6)

        tui.open_fields()  # the schema is cached, so this opens at once

        self.assertEqual(tui.fields_index, 0)
        self.assertEqual(tui.fields_top, 0)

    async def test_page_down_moves_one_screen_and_keeps_the_bar_in_place(self):
        tui = await self.open_fields(
            runner_factory=self.schema_runner(lines=schema_rows(20))
        )

        tui._fields_rows(5, 80)
        tui._move_field(1)
        tui._move_field(1)  # the bar sits on the third row of the page
        tui._page_field(1)
        rows = tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_index, 5)
        self.assertEqual(tui.fields_top, 3)
        self.assertEqual(selected_row(rows), 4)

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
        self.assertEqual(selected_row(rows), 4)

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
        self.assertEqual(tui.fields_top, 17)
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

    async def test_ctrl_a_ticks_every_field_shown(self):
        tui = await self.open_fields(chunks=[CTRL_A])

        # Id is in the query, so it is already ticked and stays out of the ticks.
        self.assertEqual(tui.fields_ticks, {"Name", "Amount__c", "Region__c"})
        self.assertEqual(tui.fields_removed, set())
        self.assertEqual(tui.fields_message, "")

    async def test_ctrl_a_unticks_when_everything_shown_is_ticked(self):
        tui = await self.open_fields(chunks=[CTRL_A, CTRL_A])

        self.assertEqual(tui.fields_ticks, set())
        # Id is in the query, so unticking it marks it for removal.
        self.assertEqual(tui.fields_removed, {"Id"})

    async def test_ctrl_a_ticks_only_the_rows_a_filter_shows(self):
        tui = await self.open_fields(chunks=["reg", CTRL_A])

        self.assertEqual(tui.fields_ticks, {"Region__c"})

    async def test_ctrl_a_leaves_ticks_the_filter_hides_alone(self):
        tui = await self.open_fields(chunks=[DOWN, SPACE, "reg", CTRL_A])

        # Name was ticked before the filter and is hidden by it, so Ctrl+A adds
        # Region__c and leaves Name alone.
        self.assertEqual(tui.fields_ticks, {"Name", "Region__c"})

        tui = await self.open_fields(chunks=[DOWN, SPACE, "reg", CTRL_A, CTRL_A])

        # The second Ctrl+A unticks only the row on screen.
        self.assertEqual(tui.fields_ticks, {"Name"})

    async def test_ctrl_a_marks_every_field_in_the_query_for_removal(self):
        tui = await self.open_fields(
            query="SELECT Id, Name, Amount__c, Region__c FROM Account",
            chunks=[CTRL_A],
        )

        # Every row shown is in the query and therefore ticked, so Ctrl+A
        # unticks them all.
        self.assertEqual(tui.fields_ticks, set())
        self.assertEqual(
            tui.fields_removed, {"Id", "Name", "Amount__c", "Region__c"}
        )

    async def test_ctrl_a_puts_a_field_in_the_query_back(self):
        tui = await self.open_fields(chunks=[SPACE, CTRL_A])

        self.assertEqual(tui.fields_removed, set())
        self.assertEqual(tui.fields_ticks, {"Name", "Amount__c", "Region__c"})

    async def test_ctrl_a_does_nothing_while_loading(self):
        tui = await self.open_fields(
            chunks=[CTRL_A],
            runner_factory=self.schema_runner(blocking=True),
        )

        self.assertEqual(tui.fields_state, "loading")
        self.assertEqual(tui.fields_ticks, set())


# What the example objects tool prints: a header, a rule, then one row per
# object.
OBJECTS_ROWS = [
    "API Name                Label                     Custom  Queryable  Createable  Updateable  Deletable",
    "----------------------------------------------------------------------------------------------------",
    "Account                 Account                   False   True       True        True        True",
    "AccountHistory          Account History           False   True       False       False       False",
    "Custom_Object__c        Custom Object             True    True       True        True        True",
]


class ObjectsViewTest(TuiTestCase):
    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    def objects_runner(self, lines=None, exit_code=0, blocking=False):
        rows = OBJECTS_ROWS if lines is None else lines
        return self.factory(
            lambda: FakeRunner(lines=rows, exit_code=exit_code, blocking=blocking)
        )

    async def open_objects(self, chunks=(), runner_factory=None, settings=None):
        settings = settings if settings is not None else self.objects_settings()
        factory = runner_factory if runner_factory is not None else self.objects_runner()
        return await self.drive(
            [ENTER, F8, *chunks], settings=settings, runner_factory=factory
        )

    async def test_the_hint_line_offers_f8(self):
        tui = await self.drive([])

        self.assertIn("F8 objects", row_text(tui._hint_text()))

    async def test_f8_without_a_login_says_so(self):
        tui = await self.drive([F8], settings=self.objects_settings())

        self.assertEqual(tui.message, "Select a login first.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f8_without_an_objects_section_says_so(self):
        tui = await self.drive([ENTER, F8])

        self.assertEqual(tui.message, "No objects tool is configured.")
        self.assertEqual(tui.view, "main")
        self.assertEqual(self.runners, [])

    async def test_f8_with_a_missing_tool_file_says_so(self):
        settings = replace(
            self.objects_settings(),
            objects=ObjectsEntry(
                path="gone.py",
                params="--login {login}",
                python=None,
                resolved_path=self.tmp / "gone.py",
            ),
        )

        tui = await self.drive([ENTER, F8], settings=settings)

        self.assertIn("file not found", tui.message)
        self.assertEqual(self.runners, [])

    async def test_f8_starts_the_tool_with_the_login(self):
        settings = self.objects_settings()

        tui = await self.open_objects(settings=settings)

        self.assertEqual(len(self.runners), 1)
        argv, cwd = self.runners[0].calls[0]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(settings.objects.resolved_path))
        self.assertEqual(argv[2:], ["--login", "ABC-DEV-UAT"])
        self.assertEqual(cwd, settings.objects.resolved_path.parent)
        self.assertEqual(tui.view, "objects")

    async def test_the_list_appears_when_the_tool_ends(self):
        tui = await self.open_objects()

        self.assertEqual(tui.objects_state, "ready")
        rows = [row_text(row) for row in tui._objects_rows(10, 120)]
        # The header, its rule, then one line per object.
        self.assertEqual(len(rows), 5)
        self.assertIn("Account", rows[2])
        self.assertIn("True", rows[2])
        self.assertIn("Custom_Object__c", rows[4])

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

    async def test_the_box_names_the_login_and_the_count(self):
        tui = await self.open_objects()

        self.assertIn("ABC-DEV-UAT", tui.objects_box.name())
        self.assertIn("3", tui.objects_box.name())

    async def test_the_view_shows_the_loading_line_while_the_tool_runs(self):
        tui = await self.open_objects(runner_factory=self.objects_runner(blocking=True))

        self.assertEqual(tui.objects_state, "loading")
        self.assertIn("loading", row_text(tui._objects_rows(5, 60)[0]))

    async def test_a_second_f8_on_the_same_login_starts_no_second_tool(self):
        tui = await self.open_objects(chunks=[ESCAPE, F8])

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.view, "objects")
        self.assertEqual(tui.objects_state, "ready")

    async def test_a_failed_request_is_tried_again(self):
        await self.drive(
            [ENTER, F8, ESCAPE, F8],
            settings=self.objects_settings(),
            runner_factory=self.objects_runner(lines=["nothing here"]),
        )

        self.assertEqual(len(self.runners), 2)

    async def test_a_tool_that_fails_shows_the_reason_and_its_output(self):
        tui = await self.open_objects(
            runner_factory=self.objects_runner(
                lines=["login: ABC-DEV-UAT", "no objects"], exit_code=1
            )
        )

        self.assertEqual(tui.objects_state, "failed")
        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertIn("exit code 1", rows[0])
        self.assertIn("no objects", "".join(rows))

    async def test_output_with_no_table_is_a_failure(self):
        tui = await self.open_objects(
            runner_factory=self.objects_runner(lines=["nothing here"])
        )

        self.assertEqual(tui.objects_state, "failed")
        rows = [row_text(row) for row in tui._objects_rows(10, 80)]
        self.assertIn("No objects table", rows[0])

    async def test_the_filter_narrows_the_list(self):
        tui = await self.open_objects(chunks=["hist"])

        rows = [row_text(row) for row in tui._objects_rows(10, 120)]

        # The header and its rule stay; one object is left under them.
        self.assertEqual(len(rows), 3)
        self.assertIn("AccountHistory", rows[2])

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

    async def test_home_and_end_take_the_bar_to_the_first_and_last_column(self):
        tui = await self.open_objects(chunks=[END])

        self.assertEqual(tui._objects_grid.column_index, 6)

        tui = await self.open_objects(chunks=[END, HOME])

        self.assertEqual(tui._objects_grid.column_index, 0)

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

    async def test_esc_cancels_and_leaves_the_query_alone(self):
        tui = await self.open_objects(chunks=[ESCAPE])

        self.assertEqual(tui.view, "main")
        self.assertEqual(tui.editor.text, "")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_enter_swaps_the_table_in_the_query(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT Id FROM Contact"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertEqual(tui.view, "main")
        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(
            tui.editor.buffer.cursor_position, len("SELECT Id FROM Account")
        )

    async def test_enter_adds_a_from_when_the_query_has_none(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT Id"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_enter_fills_an_empty_editor(self):
        tui = await self.open_objects()

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")

    async def test_enter_leaves_a_query_with_no_select_alone(self):
        tui = await self.open_objects()
        tui.editor.text = "FROM Contact"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "FROM Contact")
        self.assertEqual(tui.view, "objects")
        self.assertEqual(
            tui.objects_message, "The query has no SELECT to put a table in."
        )
    async def test_enter_names_the_table_after_a_bare_from(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT id, name from"

        tui._choose_object()

        self.assertEqual(tui.editor.text, "SELECT id, name from Account")
        self.assertEqual(tui.view, "main")
        self.assertEqual(tui.editor.buffer.cursor_position, len(tui.editor.text))

    async def test_enter_says_when_the_from_holds_something_else(self):
        tui = await self.open_objects()
        tui.editor.text = "SELECT Id FROM (SELECT Name FROM Contact)"

        tui._choose_object()

        self.assertEqual(tui.view, "objects")
        self.assertEqual(
            tui.objects_message,
            "The query's FROM already holds something a table name cannot replace.",
        )

    async def test_enter_through_the_keyboard_uses_the_row_under_the_bar(self):
        tui = await self.open_objects(chunks=[DOWN, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM AccountHistory")
        self.assertEqual(tui.view, "main")

    async def test_quitting_stops_the_tool(self):
        settings = self.objects_settings()

        await self.drive(
            [ENTER, F8, CTRL_Q],
            settings=settings,
            runner_factory=self.objects_runner(blocking=True),
        )

        self.assertEqual(self.runners[0].stop_calls, 1)


class RealSchemaToolTest(TuiTestCase):
    """The whole path with a real child process, not a stand-in."""

    async def test_f7_reads_the_schema_the_real_tool_prints(self):
        tool = PROJECT_ROOT / "scripts" / "example_schema.py"
        settings = replace(
            make_settings(self.tmp, schema=True),
            schema=SchemaEntry(
                path=str(tool),
                params="--login {login} --table {table}",
                python=None,
                resolved_path=tool,
            ),
        )
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        # The extra keys are pauses: the tool is a real Python process, so it
        # needs longer than the usual gap between two keys to start and finish.
        tui = await self.drive(
            [ENTER, ENTER, F7, DOWN, DOWN, DOWN],
            settings=settings,
            history=history,
            runner_factory=ScriptRunner,
        )

        self.assertEqual(tui.fields_state, "ready")
        rows = [row_text(row) for row in tui._fields_rows(20, 100)]
        self.assertTrue(rows[2].startswith(" [x] Id"))
        self.assertIn("External_Id__c", "".join(rows))


class CellDialogTest(TuiTestCase):
    RECORDS = '[{"Id": "006", "Name": "First"}, {"Id": "007", "Name": "Second"}]'

    async def table_tui(self, chunks=(), records=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        lines = [records if records is not None else self.RECORDS]
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=lines)),
        )

    async def test_enter_on_a_cell_opens_the_dialog(self):
        tui = await self.table_tui([ENTER])

        self.assertEqual(tui.view, "cell")
        self.assertIn("Id", tui._cell_name())
        self.assertIn("row 1 of 2", tui._cell_name())
        self.assertEqual(tui._cell_value, "006")

    async def test_esc_closes_the_dialog_and_keeps_the_bar(self):
        tui = await self.table_tui([DOWN, ENTER, ESCAPE])

        self.assertEqual(tui.view, "output")
        self.assertEqual(tui.output_view.grid.row_index, 1)

    async def test_enter_closes_the_dialog_too(self):
        tui = await self.table_tui([ENTER, ENTER])

        self.assertEqual(tui.view, "output")

    async def test_a_key_in_the_dialog_is_not_typed_into_the_find_line(self):
        tui = await self.table_tui([ENTER, "x"])

        self.assertEqual(tui.view, "cell")
        self.assertEqual(tui.search_field.text, "")

    async def test_the_cursor_starts_on_the_first_character(self):
        tui = await self.table_tui([ENTER])

        self.assertEqual(tui._cell_index, 0)
        self.assertIn("DIGIT ZERO", row_text(tui._cell_inspect_text()))

    async def test_right_and_left_move_the_cursor(self):
        tui = await self.table_tui([ENTER, RIGHT, RIGHT])

        self.assertEqual(tui._cell_index, 2)
        self.assertIn("DIGIT SIX", row_text(tui._cell_inspect_text()))

        tui = await self.table_tui([ENTER, RIGHT, LEFT])

        self.assertEqual(tui._cell_index, 0)

    async def test_the_cursor_stops_at_both_ends(self):
        tui = await self.table_tui([ENTER, LEFT, LEFT])

        self.assertEqual(tui._cell_index, 0)

        tui = await self.table_tui([ENTER, RIGHT, RIGHT, RIGHT, RIGHT])

        self.assertEqual(tui._cell_index, 2)

    async def test_the_character_under_the_cursor_is_drawn_as_selected(self):
        records = '[{"Name": "café"}]'

        tui = await self.table_tui([ENTER, RIGHT, RIGHT, RIGHT], records=records)

        rows = tui._cell_rows(5, 80)

        self.assertEqual(
            rows[0],
            [("", "caf"), (celltext.NON_ASCII + " " + celltext.CURSOR, "é")],
        )

    async def test_down_moves_the_cursor_a_line(self):
        # Long enough to overflow the pane, so the value has many lines.
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER, DOWN, DOWN], records=records)

        spans = celltext.line_spans(tui._cell_value, tui._cell_width)

        self.assertEqual(tui._cell_index, spans[2][0])

    async def test_the_pane_follows_the_cursor(self):
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER] + [DOWN] * 12, records=records)

        tui._cell_rows(5, 80)
        spans = celltext.line_spans(tui._cell_value, 80)
        line = next(
            index
            for index, (start, end) in enumerate(spans)
            if start <= tui._cell_index < end
        )

        self.assertGreaterEqual(line, tui._cell_top)
        self.assertLess(line, tui._cell_top + 5)

    async def test_page_down_and_page_up_move_the_cursor_a_pane_of_lines(self):
        long_value = "word " * 4000
        records = '[{"Name": "%s"}]' % long_value

        tui = await self.table_tui([ENTER, PAGEDOWN], records=records)

        spans = celltext.line_spans(tui._cell_value, tui._cell_width)
        room = max(1, tui._cell_height)

        self.assertEqual(tui._cell_index, spans[room][0])

        tui = await self.table_tui([ENTER, PAGEDOWN, PAGEUP], records=records)

        self.assertEqual(tui._cell_index, 0)

    async def test_home_and_end_go_to_the_ends_of_the_line(self):
        records = '[{"Name": "abcdef"}]'

        tui = await self.table_tui([ENTER, END], records=records)

        self.assertEqual(tui._cell_index, 5)

        tui = await self.table_tui([ENTER, END, HOME], records=records)

        self.assertEqual(tui._cell_index, 0)

    async def test_ctrl_home_and_ctrl_end_go_to_the_ends_of_the_value(self):
        records = '[{"Name": "abcdef"}]'

        tui = await self.table_tui([ENTER, CTRL_END], records=records)

        self.assertEqual(tui._cell_index, 5)

        tui = await self.table_tui([ENTER, CTRL_END, CTRL_HOME], records=records)

        self.assertEqual(tui._cell_index, 0)

    async def test_an_empty_cell_has_no_cursor(self):
        records = '[{"Id": "006", "Name": ""}]'

        tui = await self.table_tui([RIGHT, ENTER], records=records)

        self.assertTrue(tui._cell_empty)
        self.assertIn("the cell is empty", row_text(tui._cell_inspect_text()))

    async def test_the_hint_line_names_the_cursor_keys(self):
        tui = await self.table_tui([ENTER])

        hint = row_text(tui._cell_hint_text())

        self.assertIn("Left/Right", hint)
        self.assertIn("Home/End", hint)

    async def test_an_empty_cell_says_so(self):
        records = '[{"Id": "006", "Name": ""}]'

        tui = await self.table_tui([RIGHT, ENTER], records=records)

        self.assertEqual(tui._cell_value, "(empty)")

    async def test_a_space_in_the_value_is_marked(self):
        records = '[{"Name": "First Second"}]'

        tui = await self.table_tui([ENTER], records=records)

        rows = tui._cell_rows(5, 80)

        # The cursor sits on the first character, so that one is drawn as
        # selected; the space keeps its own mark.
        self.assertEqual(
            rows[0],
            [
                (celltext.CURSOR, "F"),
                ("", "irst"),
                (celltext.SPACE, " "),
                ("", "Second"),
            ],
        )

    async def test_a_non_ascii_character_in_the_value_is_marked(self):
        records = '[{"Name": "café"}]'

        tui = await self.table_tui([ENTER], records=records)

        rows = tui._cell_rows(5, 80)

        self.assertEqual(
            rows[0],
            [(celltext.CURSOR, "c"), ("", "af"), (celltext.NON_ASCII, "é")],
        )

    async def test_the_legend_says_what_the_marks_mean(self):
        tui = await self.table_tui([ENTER])

        legend = tui._cell_legend_text()
        styles = [style for style, _text in legend]

        self.assertIn("space or tab", row_text(legend))
        self.assertIn("non-ASCII", row_text(legend))
        self.assertIn(celltext.SPACE, styles)
        self.assertIn(celltext.NON_ASCII, styles)

    async def test_the_legend_marks_one_space_and_the_letter_only(self):
        tui = await self.table_tui([ENTER])

        legend = tui._cell_legend_text()
        marked = [
            (style, text)
            for style, text in legend
            if style in (celltext.SPACE, celltext.NON_ASCII)
        ]

        self.assertEqual(marked, [(celltext.SPACE, " "), (celltext.NON_ASCII, "é")])

    async def test_the_legend_row_draws_one_grey_cell_and_one_amber_cell(self):
        tui = await self.table_tui([ENTER])

        row = LegendLines(tui._cell_legend_text).create_content(80, 1).get_line(0)
        grey = sum(len(text) for style, text in row if style == celltext.SPACE)
        amber = sum(len(text) for style, text in row if style == celltext.NON_ASCII)

        self.assertIn("space or tab", row_text(row))
        self.assertEqual(grey, 1)
        self.assertEqual(amber, 1)

    async def test_enter_without_a_table_does_nothing(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

        self.assertEqual(tui.view, "output")
        self.assertFalse(tui.output_view.table)


class ColumnWidthKeysTest(TuiTestCase):
    RECORDS = '[{"Id": "1", "Name": "a"}]'

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_ctrl_right_grows_the_column_under_the_bar(self):
        tui = await self.table([CTRL_RIGHT])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_ctrl_left_narrows_the_column_under_the_bar(self):
        tui = await self.table([CTRL_LEFT])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_ctrl_0_puts_the_column_back_to_automatic(self):
        tui = await self.table([CTRL_RIGHT, CTRL_0])

        self.assertEqual(tui.output_view.grid.manual_widths(), {})

    async def test_f9_puts_the_column_back_to_automatic(self):
        tui = await self.table([CTRL_RIGHT, F9])

        self.assertEqual(tui.output_view.grid.manual_widths(), {})

    async def test_the_width_survives_leaving_the_view_and_running_again(self):
        tui = await self.table([CTRL_RIGHT, ESCAPE, CTRL_ENTER, F5, F5])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_quitting_writes_the_widths_into_the_history_file(self):
        tui = await self.table([CTRL_RIGHT, CTRL_Q])

        reloaded = History(tui.settings.history_path, tui.settings.history_limit)
        reloaded.load()

        self.assertIn("Id", reloaded.widths("ABC-DEV-UAT"))

    async def test_a_width_change_survives_picking_the_login_again(self):
        tui = await self.table([CTRL_RIGHT, ESCAPE, ESCAPE, ESCAPE, ENTER])

        self.assertIn("Id", tui.output_view.grid.manual_widths())

    async def test_a_reset_survives_picking_the_login_again(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        history.set_widths("ABC-DEV-UAT", {"Id": 20})

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_0, ESCAPE, ESCAPE, ESCAPE, ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertEqual(tui.output_view.grid.manual_widths(), {})

    async def test_the_hint_line_names_the_width_keys(self):
        tui = await self.table([])

        self.assertIn("Ctrl+0", row_text(tui._output_hint_text()))

class BooleanFilterKeysTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "a", "Active": true, "Deleted": false},'
        ' {"Id": "2", "Name": "b", "Active": false, "Deleted": false},'
        ' {"Id": "3", "Name": "c", "Active": true, "Deleted": true}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_f10_filters_the_column_under_the_bar(self):
        tui = await self.table([RIGHT, RIGHT, F10])

        self.assertEqual(tui.output_view.filters, {"Active": "true"})
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 2])

    async def test_f10_cycles_through_false_and_back_to_both(self):
        tui = await self.table([RIGHT, RIGHT, F10, F10])

        self.assertEqual(tui.output_view.filters, {"Active": "false"})
        self.assertEqual(tui.output_view.grid.shown_rows(), [1])

    async def test_f10_on_a_column_that_is_not_true_false_says_so(self):
        tui = await self.table([F10])

        self.assertEqual(tui.output_view.filters, {})
        self.assertIn(
            "not a true/false column", row_text(tui._search_line_text())
        )

    async def test_two_columns_can_be_filtered_together(self):
        tui = await self.table([RIGHT, RIGHT, F10, RIGHT, F10])

        self.assertEqual(
            tui.output_view.filters, {"Active": "true", "Deleted": "true"}
        )
        self.assertEqual(tui.output_view.grid.shown_rows(), [2])

    async def test_f12_clears_every_filter(self):
        tui = await self.table([RIGHT, RIGHT, F10, F12])

        self.assertEqual(tui.output_view.filters, {})
        self.assertEqual(len(tui.output_view.grid.shown_rows()), 3)
        self.assertIn("filters cleared", row_text(tui._search_line_text()))

    async def test_the_search_line_names_the_filters(self):
        tui = await self.table([RIGHT, RIGHT, F10])

        self.assertIn("filter Active=true", row_text(tui._search_line_text()))

    async def test_the_hint_line_names_the_filter_keys(self):
        tui = await self.table([])

        self.assertIn("F10", row_text(tui._output_hint_text()))


class NonAsciiRowsKeysTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "plain"},'
        ' {"Id": "2", "Name": "café"},'
        ' {"Id": "3", "Name": "other"}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_ctrl_n_keeps_only_the_rows_with_a_non_ascii_value(self):
        tui = await self.table([CTRL_N])

        self.assertTrue(tui.output_view.non_ascii_only)
        self.assertEqual(tui.output_view.grid.shown_rows(), [1])
        self.assertIn("non-ASCII rows only", row_text(tui._search_line_text()))

    async def test_ctrl_n_again_shows_every_row(self):
        tui = await self.table([CTRL_N, CTRL_N])

        self.assertFalse(tui.output_view.non_ascii_only)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])
        self.assertIn("all rows", row_text(tui._search_line_text()))

    async def test_ctrl_n_does_nothing_in_the_text_view(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, CTRL_N],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertFalse(tui.output_view.non_ascii_only)
        self.assertIsNone(tui.output_view.grid)

    async def test_the_option_row_names_the_key_and_ticks_the_flag(self):
        tui = await self.table([])

        self.assertIn("Ctrl+N [ ] non-ASCII rows", row_text(tui._search_line_text()))

        tui = await self.table([CTRL_N])

        self.assertIn("Ctrl+N [x] non-ASCII rows", row_text(tui._search_line_text()))

    async def test_the_hint_line_does_not_repeat_the_key(self):
        tui = await self.table([])

        self.assertNotIn("non-ASCII", row_text(tui._output_hint_text()))


class SqlSaveTest(TuiTestCase):
    RECORDS = (
        '[{"Id": "1", "Name": "a", "Active": true},'
        ' {"Id": "2", "Name": "b", "Active": false}]'
    )

    def server(self):
        return SqlServerEntry(
            name="Reporting",
            server="SQL01",
            database="Reporting",
            user="scott",
            password="secret",
            driver="ODBC Driver 18 for SQL Server",
            encrypt=True,
            trust_server_certificate=True,
        )

    def settings_with(self, servers=None):
        settings = make_settings(self.tmp)
        if servers is not None:
            settings = replace(settings, servers=tuple(servers))
        return settings

    async def table_tui(self, chunks, connection=None, servers=None, prefix=None):
        settings = self.settings_with(servers)
        if prefix is not None:
            settings = replace(settings, sql_table_prefix=prefix)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_S, "s", *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            sql_factory=(lambda entry: connection) if connection is not None else None,
            settle=1.0,
        )

    async def test_the_offer_names_the_sql_server_choice(self):
        settings = self.settings_with()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_S],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertIn("S SQL Server", row_text(tui._output_hint_text()))

    async def test_s_without_a_server_says_so(self):
        tui = await self.table_tui([])

        self.assertEqual(tui.view, "output")
        self.assertIn(
            "no SQL Server is configured", row_text(tui._search_line_text())
        )

    async def test_choosing_a_server_loads_its_tables(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_state, "tables")
        self.assertIn("+ create a new table", tui._sql_items)
        self.assertIn("dbo.Orders", tui._sql_items)

    async def test_a_new_table_is_created_with_the_prefix_and_filled(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])

        tui = await self.table_tui(
            [ENTER, ENTER, "Orders", ENTER],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui.view, "output")
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())
        self.assertTrue(connection.committed)
        self.assertIn(
            "sent 2 rows to dbo.SFEX_Orders", row_text(tui._search_line_text())
        )

    async def test_a_table_that_exists_is_verified_first(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "n"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "tables")
        self.assertEqual(connection.batches, [])

    async def test_saying_yes_goes_on_to_the_insert_choice(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "mode")

    async def test_insert_as_is_does_not_drop(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "i"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertNotIn("DROP", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())

    async def test_drop_and_recreate_replaces_the_table(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "d"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertIn("DROP TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("CREATE TABLE [dbo].[SFEX_Orders]", connection.sql())
        self.assertIn("INSERT INTO [dbo].[SFEX_Orders]", connection.sql())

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

    async def test_the_insert_choice_offers_drop_and_recreate(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar"), ("Active", "bit")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertIn(
            "D drop and recreate",
            " ".join(row_text(line) for line in tui._sql_prompt_lines()),
        )

    async def test_a_missing_column_stops_the_send(self):
        connection = FakeConnection(
            tables=[("dbo", "SFEX_Orders")],
            columns=[("Id", "nvarchar"), ("Name", "nvarchar")],
        )

        tui = await self.table_tui(
            [ENTER, DOWN, ENTER, "y", "i"],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "failed")
        self.assertIn("has no column Active", tui._sql_note)
        self.assertEqual(connection.batches, [])

    async def test_a_server_that_cannot_be_reached_says_why(self):
        connection = FakeConnection(error="the server said no")

        tui = await self.table_tui(
            [ENTER], connection=connection, servers=[self.server()]
        )

        self.assertEqual(tui._sql_state, "failed")
        self.assertIn("the server said no", tui._sql_note)

    async def test_tables_with_the_prefix_are_listed_first(self):
        connection = FakeConnection(
            tables=[("dbo", "Orders"), ("sales", "SFEX_Leads"), ("dbo", "SFEX_Orders")]
        )

        tui = await self.table_tui([ENTER], connection=connection, servers=[self.server()])

        self.assertEqual(
            tui._sql_items,
            [
                "+ create a new table",
                "sales.SFEX_Leads",
                "dbo.SFEX_Orders",
                "dbo.Orders",
            ],
        )

    async def test_the_send_shows_how_far_it_has_got(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])
        seen = []
        original = Tui._sql_report_progress

        def spy(self, done, total):
            result = original(self, done, total)
            seen.append(" ".join(row_text(line) for line in self._sql_prompt_lines()))
            return result

        with mock.patch.object(Tui, "_sql_report_progress", spy):
            await self.table_tui(
                [ENTER, ENTER, "Orders", ENTER],
                connection=connection,
                servers=[self.server()],
            )

        self.assertTrue(any("2 of 2 rows" in text for text in seen), seen)

    async def test_the_batch_size_comes_from_the_settings(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])
        settings = replace(self.settings_with([self.server()]), sql_batch_size=1)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_S, "s", ENTER, ENTER, "Orders", ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            sql_factory=lambda entry: connection,
            settle=1.0,
        )

        self.assertEqual(len(connection.batches), 2)

    async def test_the_text_step_comes_from_the_settings(self):
        connection = FakeConnection(tables=[("dbo", "Orders")])
        settings = replace(self.settings_with([self.server()]), sql_text_step=10)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_S, "s", ENTER, ENTER, "Orders", ENTER],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            sql_factory=lambda entry: connection,
            settle=1.0,
        )

        self.assertIn("nvarchar(10)", connection.sql())

    async def test_ctrl_arrows_move_by_word_in_the_sql_filter(self):
        tui = await self.table_tui(["abc def", CTRL_LEFT], servers=[self.server()])

        self.assertEqual(tui.sql_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_table_name_box(self):
        connection = FakeConnection(tables=[])

        tui = await self.table_tui(
            [ENTER, ENTER, "abc def", CTRL_LEFT],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui.sql_name.buffer.cursor_position, 4)

    async def test_ctrl_arrows_leave_the_sql_prompt_alone(self):
        connection = FakeConnection(tables=[("dbo", "SFEX_Orders")])

        tui = await self.table_tui(
            [ENTER, "SFEX_Orders", ENTER, CTRL_LEFT],
            connection=connection,
            servers=[self.server()],
        )

        self.assertEqual(tui._sql_state, "verify")
        self.assertEqual(tui.sql_filter.text, "SFEX_Orders")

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
            row
            for row in tui._sql_rows(10, 60)
            if "class:row.dimmed" in self.styles_of(row)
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


class SaveHotkeysTest(TuiTestCase):
    """The save line picks out the three keys that choose a save."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'
    OFFER = " Save: R raw output (.txt)   T table (.csv)   S SQL Server   Esc cancel"

    async def offer(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, CTRL_S],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_keys_are_hotkeys(self):
        tui = await self.offer()

        keys = [
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        ]

        self.assertEqual(keys, ["R", "T", "S", "Esc"])

    async def test_no_other_character_is_a_hotkey(self):
        tui = await self.offer()

        styled = "".join(
            text
            for style, text in tui._output_hint_text()
            if style == "class:hotkey"
        )

        self.assertEqual(styled, "RTSEsc")

    async def test_esc_is_a_hotkey_too(self):
        tui = await self.offer()

        esc = [style for style, text in tui._output_hint_text() if "Esc" in text]

        self.assertEqual(esc, ["class:hotkey"])

    async def test_the_line_still_reads_the_same(self):
        tui = await self.offer()

        self.assertEqual(row_text(tui._output_hint_text()), self.OFFER)

    async def test_the_hotkey_style_is_bold_cyan(self):
        attrs = STYLE.get_attrs_for_style_str("class:hotkey")

        self.assertEqual(attrs.color, "ansicyan")
        self.assertTrue(attrs.bold)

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
        self.assertEqual(history.queries("ABC-DEV-UAT"), ["SELECT 1"])
        self.assertFalse(settings.history_path.exists())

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
        self.assertEqual(history.queries("ABC-DEV-UAT"), ["SELECT 1"])
        self.assertFalse(settings.history_path.exists())

    async def test_ctrl_delete_does_nothing_in_the_editor(self):
        settings, history = self.settings_and_history("SELECT 1", "SELECT 2")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_DELETE], settings=settings, history=history
        )

        self.assertTrue(tui.app.layout.has_focus(tui.editor))
        self.assertEqual(history.queries("ABC-DEV-UAT"), ["SELECT 1", "SELECT 2"])
        self.assertFalse(settings.history_path.exists())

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

    async def test_the_hint_line_names_ctrl_delete(self):
        tui = await self.drive([])

        self.assertIn("Ctrl+Delete delete", row_text(tui._hint_text()))


class TextEditingKeysTest(TuiTestCase):
    """The cursor keys of the text boxes, driven headless."""

    LONG = (
        "SELECT Id, Name, Phone, BillingStreet, BillingCity, BillingState "
        "FROM Account WHERE Name LIKE 'x'"
    )

    def starts(self, tui):
        """Where each display line of the query box starts in the text."""
        info = tui.editor.window.render_info
        return [
            info.visible_line_to_row_col[key]
            for key in sorted(info.visible_line_to_row_col)
        ]

    async def editor_tui(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.LONG)
        return await self.drive(
            [ENTER, ENTER, *chunks], settings=settings, history=history
        )

    async def test_up_moves_to_the_same_column_on_the_line_above(self):
        tui = await self.editor_tui([UP])

        starts = self.starts(tui)
        self.assertEqual(len(starts), 2)
        column = len(self.LONG) - starts[1][1]
        self.assertEqual(tui.editor.buffer.cursor_position, starts[0][1] + column)

    async def test_down_brings_the_cursor_back(self):
        tui = await self.editor_tui([UP, DOWN])

        self.assertEqual(tui.editor.buffer.cursor_position, len(self.LONG))

    async def test_up_on_the_first_display_line_does_nothing(self):
        tui = await self.editor_tui([UP, UP])

        starts = self.starts(tui)
        column = len(self.LONG) - starts[1][1]
        self.assertEqual(tui.editor.buffer.cursor_position, starts[0][1] + column)

    async def test_left_and_right_move_by_character(self):
        tui = await self.editor_tui([LEFT, LEFT, RIGHT])

        self.assertEqual(tui.editor.buffer.cursor_position, len(self.LONG) - 1)

    async def test_ctrl_right_moves_to_the_start_of_the_next_word(self):
        tui = await self.editor_tui([CTRL_HOME, CTRL_RIGHT])

        self.assertEqual(tui.editor.buffer.cursor_position, self.LONG.index("Id"))

    async def test_ctrl_left_stops_at_the_closing_quote(self):
        tui = await self.editor_tui([CTRL_LEFT])

        # A run of punctuation is a word of its own, the way a comma is in
        # tests/test_editing.py, so the closing quote is the previous word.
        self.assertEqual(tui.editor.buffer.cursor_position, len(self.LONG) - 1)

    async def test_ctrl_left_moves_to_the_start_of_the_previous_word(self):
        tui = await self.editor_tui([CTRL_LEFT, CTRL_LEFT, CTRL_LEFT])

        self.assertEqual(tui.editor.buffer.cursor_position, self.LONG.rindex("'x'"))

    async def test_ctrl_arrows_move_by_word_in_the_login_filter(self):
        tui = await self.drive(["ABC DEF", CTRL_LEFT])

        self.assertEqual(tui.login_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_history_filter(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, "abc def", CTRL_LEFT], settings=settings, history=history
        )

        self.assertEqual(tui.history_filter.buffer.cursor_position, 4)

    async def test_ctrl_arrows_move_by_word_in_the_fields_filter(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        # Space ticks a field in the picker, so the filter line takes a dash
        # where the other boxes take a space.
        tui = await self.drive(
            [ENTER, ENTER, F7, "abc-def", CTRL_LEFT],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        self.assertEqual(
            tui.fields_filter.buffer.cursor_position, "abc-def".index("def")
        )

    async def test_ctrl_arrows_move_by_word_in_the_objects_filter(self):
        settings = make_settings(self.tmp, objects=True)

        tui = await self.drive(
            [ENTER, F8, "abc def", CTRL_LEFT],
            settings=settings,
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

        self.assertEqual(tui.objects_filter.buffer.cursor_position, 4)


class ResultCacheTest(TuiTestCase):
    """The results kept for a day in soql-cache.txt."""

    async def test_f7_with_a_fresh_entry_does_not_run_the_tool(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive([ENTER, ENTER, F7], settings=settings, history=history)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.view, "fields")
        self.assertEqual(tui.fields_state, "ready")
        self.assertIn("cached just now", row_text(tui._fields_status_text()))

    async def test_f8_with_a_fresh_entry_does_not_run_the_tool(self):
        settings = make_settings(self.tmp, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive([ENTER, F8], settings=settings)

        self.assertEqual(self.runners, [])
        self.assertEqual(tui.objects_state, "ready")
        self.assertIn("cached just now", row_text(tui._objects_status_text()))

    async def test_a_successful_fetch_is_kept_in_the_file(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        cache = ResultCache(default_cache_path(settings.config_path))
        cache.load()
        self.assertEqual(
            [field.api_name for field in cache.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Name", "Amount__c", "Region__c"],
        )

    async def test_a_failed_fetch_is_not_kept(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, exit_code=1)
            ),
        )

        self.assertEqual(tui.fields_state, "failed")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.load()
        self.assertIsNone(cache.fields("ABC-DEV-UAT", "Account"))

    async def test_an_expired_entry_runs_the_tool(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        two_days_ago = datetime.now(timezone.utc) - timedelta(days=2)
        cache = ResultCache(
            default_cache_path(settings.config_path), now=lambda: two_days_ago
        )
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "ready")
        self.assertNotIn("cached", row_text(tui._fields_status_text()))

    async def test_the_hint_lines_name_f5(self):
        settings = make_settings(self.tmp, schema=True, objects=True)

        tui = await self.drive([], settings=settings)

        self.assertIn("F5 refresh", row_text(tui._fields_hint_text()))
        self.assertIn("F5 refresh", row_text(tui._objects_hint_text()))

    async def test_f5_fetches_the_fields_again_and_replaces_the_entry(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, ENTER, F7, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=schema_rows(3))),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "ready")
        kept = ResultCache(default_cache_path(settings.config_path))
        kept.load()
        self.assertEqual(
            [field.api_name for field in kept.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Field_01", "Field_02"],
        )

    async def test_f5_fetches_the_objects_again(self):
        settings = make_settings(self.tmp, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()

        tui = await self.drive(
            [ENTER, F8, F5],
            settings=settings,
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.objects_state, "ready")

    async def test_f5_while_a_request_runs_changes_nothing(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, blocking=True)
            ),
        )

        self.assertEqual(len(self.runners), 1)
        self.assertEqual(tui.fields_state, "loading")


class ObjectsSortTest(TuiTestCase):
    """F1 sorts the objects table, and Enter follows the bar."""

    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    async def open_objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=self.objects_settings(),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_f1_sorts_the_column_under_the_bar(self):
        tui = await self.open_objects([F1])

        self.assertEqual(tui._objects_grid.sort_state(), ("API Name", False))
        self.assertEqual(tui._objects_grid.shown_rows(), [0, 1, 2])

    async def test_f1_cycles_to_descending_and_back_to_unsorted(self):
        tui = await self.open_objects([F1, F1])

        self.assertEqual(tui._objects_grid.sort_state(), ("API Name", True))
        self.assertEqual(tui._objects_grid.shown_rows(), [2, 1, 0])

        tui = await self.open_objects([F1, F1, F1])

        self.assertEqual(tui._objects_grid.sort_state(), (None, False))
        self.assertEqual(tui._objects_grid.shown_rows(), [0, 1, 2])

    async def test_the_sort_survives_typing_in_the_filter(self):
        tui = await self.open_objects([F1, F1, "acc"])

        grid = tui._objects_grid
        names = [grid.cell(row, 0) for row in grid.shown_rows()]

        self.assertEqual(grid.sort_state(), ("API Name", True))
        self.assertEqual(len(names), 2)
        self.assertEqual(names, sorted(names, reverse=True))

    async def test_a_sort_by_a_column_that_is_gone_is_dropped(self):
        tui = await self.open_objects()
        tui._objects_sort_column = "Gone"

        tui._refresh_objects_matches()

        self.assertEqual(tui._objects_grid.sort_state(), (None, False))
        self.assertIsNone(tui._objects_sort_column)

    async def test_enter_uses_the_object_under_the_bar_after_a_sort(self):
        tui = await self.open_objects([F1, F1, CTRL_HOME, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM Custom_Object__c")
        self.assertEqual(tui.view, "main")

    async def test_the_status_line_names_the_sort(self):
        tui = await self.open_objects([F1])

        self.assertIn("sorted API Name asc", row_text(tui._objects_status_text()))

    async def test_the_hint_line_names_the_sort_key(self):
        tui = await self.open_objects()

        self.assertIn("F1 sort", row_text(tui._objects_hint_text()))

    async def test_the_sorted_column_is_marked_in_the_header(self):
        tui = await self.open_objects([F1])

        header = row_text(tui._objects_rows(4, 120)[0])

        self.assertIn("API Name", header)
        self.assertEqual(header.count("▲"), 1)


class SortMarkerTest(TuiTestCase):
    """The output table marks the column it is sorted by."""

    RECORDS = (
        '[{"Id": "1", "Name": "Widget"},'
        ' {"Id": "2", "Name": "Gadget"},'
        ' {"Id": "3", "Name": "Doodad"}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_header_marks_the_column_sorted_ascending(self):
        tui = await self.table([RIGHT, F1])

        header = row_text(tui._output_rows(10, 80)[0])

        self.assertEqual(header.count("▲"), 1)

    async def test_the_header_marks_the_column_sorted_descending(self):
        tui = await self.table([RIGHT, F1, F1])

        header = row_text(tui._output_rows(10, 80)[0])

        self.assertEqual(header.count("▼"), 1)


class WrapHintTest(unittest.TestCase):
    """A hint is broken into lines that fit the pane."""

    TABLE_HINT = (
        " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )

    def test_a_short_hint_stays_on_one_line(self):
        self.assertEqual(_wrap_hint(" Enter   Esc", 80), [" Enter   Esc"])

    def test_the_parts_are_kept_whole(self):
        self.assertEqual(
            _wrap_hint(" A one   B two   C three", 12),
            [" A one", " B two", " C three"],
        )

    def test_a_part_too_long_for_a_line_is_cut_short(self):
        self.assertEqual(_wrap_hint(" A very long part indeed", 10), [" A very..."])

    def test_no_line_is_wider_than_the_pane(self):
        for width in (40, 60, 80, 100, 120):
            for line in _wrap_hint(self.TABLE_HINT, width):
                self.assertLessEqual(len(line), width)

    def test_the_sort_key_is_kept_at_eighty_columns(self):
        lines = _wrap_hint(self.TABLE_HINT, 80)

        self.assertLessEqual(len(lines), 3)
        self.assertIn("F1 sort", " ".join(lines))

    def test_a_hint_that_needs_more_lines_is_cut_short(self):
        text = "   ".join(f"part {index}" for index in range(10))

        lines = _wrap_hint(text, 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[-1].endswith("..."))
        self.assertLessEqual(len(lines[-1]), 20)


class WrapHintFragmentsTest(unittest.TestCase):
    """The styled wrapper draws the lines _wrap_hint draws, and keeps styles."""

    TABLE_HINT = (
        " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
        "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
        "F10 true/false   F1 sort   F12 clear filters   Esc back"
    )

    def plain(self, line):
        return "".join(text for _style, text in line)

    def test_a_one_style_hint_lays_out_as_the_plain_wrapper_does(self):
        for width in range(4, 121):
            lines = _wrap_hint_fragments([("class:hint", self.TABLE_HINT)], width)

            self.assertEqual(
                [self.plain(line) for line in lines],
                _wrap_hint(self.TABLE_HINT, width),
                width,
            )

    def test_a_long_one_style_hint_lays_out_as_the_plain_wrapper_does(self):
        text = "   ".join(f"part {index}" for index in range(10))

        for width in range(4, 121):
            lines = _wrap_hint_fragments([("class:hint", text)], width)

            self.assertEqual(
                [self.plain(line) for line in lines], _wrap_hint(text, width), width
            )

    def test_a_hint_of_two_rows_keeps_its_hotkeys_on_both(self):
        fragments = [
            ("class:hint", " Save: "),
            ("class:hotkey", "R"),
            ("class:hint", " raw output (.txt)   "),
            ("class:hotkey", "T"),
            ("class:hint", " table (.csv)"),
        ]

        lines = _wrap_hint_fragments(fragments, 40)

        self.assertEqual(
            [self.plain(line) for line in lines],
            [" Save: R raw output (.txt)", " T table (.csv)"],
        )
        self.assertEqual(
            [text for style, text in lines[0] if style == "class:hotkey"], ["R"]
        )
        self.assertEqual(
            [text for style, text in lines[1] if style == "class:hotkey"], ["T"]
        )

    def test_a_hint_too_long_for_three_rows_is_cut_short(self):
        fragments = []
        for index in range(10):
            fragments.append(("class:hint", f"part {index} "))
            fragments.append(("class:hotkey", "K"))
            fragments.append(("class:hint", "   " if index < 9 else ""))

        lines = _wrap_hint_fragments(fragments, 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(self.plain(lines[-1]).endswith("..."))
        for line in lines:
            self.assertLessEqual(len(self.plain(line)), 20)
            for style, text in line:
                if text.strip(" .") == "K":
                    self.assertEqual(style, "class:hotkey")


class HotkeyFragmentsTest(unittest.TestCase):
    """A key is marked where it is written, and the braces never show."""

    def test_text_with_no_braces_keeps_one_style(self):
        self.assertEqual(
            _hotkey_fragments(" Enter   Esc"), [("class:hint", " Enter   Esc")]
        )

    def test_a_key_in_braces_becomes_a_hotkey(self):
        self.assertEqual(
            _hotkey_fragments(" {Ctrl+S} save"),
            [("class:hint", " "), ("class:hotkey", "Ctrl+S"), ("class:hint", " save")],
        )

    def test_the_braces_never_reach_the_screen(self):
        self.assertEqual(
            row_text(_hotkey_fragments(" {Y} use it   {N} choose another")),
            " Y use it   N choose another",
        )

    def test_a_brace_with_no_partner_is_drawn_as_itself(self):
        self.assertEqual(_hotkey_fragments(" {oops"), [("class:hint", " {oops")])

    def test_the_style_it_is_given_is_kept(self):
        self.assertEqual(
            _hotkey_fragments(" {R} retry", ""),
            [("", " "), ("class:hotkey", "R"), ("", " retry")],
        )


class WorkingFrameTest(unittest.TestCase):
    """The working indicator turns with the clock."""

    def test_the_frame_turns_with_the_clock(self):
        self.assertEqual(_working_frame(0.0), WORKING_FRAMES[0])
        self.assertEqual(_working_frame(WORKING_FRAME_SECONDS), WORKING_FRAMES[1])
        self.assertEqual(
            _working_frame(WORKING_FRAME_SECONDS * len(WORKING_FRAMES)),
            WORKING_FRAMES[0],
        )

    def test_every_moment_shows_a_frame(self):
        for moment in (0.0, 0.01, 1.0, 12.34, 999.9):
            with self.subTest(moment=moment):
                self.assertIn(_working_frame(moment), WORKING_FRAMES)


class HotkeyHintsTest(TuiTestCase):
    """Every key a hint line names is a hotkey, and the words do not change."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'

    def keys(self, fragments):
        return [text for style, text in fragments if style == "class:hotkey"]

    async def output_tui(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_main_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "Esc",
                "Ctrl+Enter",
                "F5",
                "F7",
                "F8",
                "Ctrl+Delete",
                "Ctrl+Q",
            ],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter select / down   Esc up   Ctrl+Enter run   F5 run   F7 fields   "
            "F8 objects   Ctrl+Delete delete   Ctrl+Q quit",
        )

    async def test_the_table_hint_marks_every_key(self):
        tui = await self.output_tui([F5, F5])

        fragments = tui._output_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "F8",
                "Shift+F8",
                "Ctrl+S",
                "Ctrl+X",
                "Ctrl+Left/Right",
                "Ctrl+0/F9",
                "F10",
                "F1",
                "F12",
                "Esc",
            ],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter cell   F8 next   Shift+F8 previous   Ctrl+S save   "
            "Ctrl+X stop   Ctrl+Left/Right width   Ctrl+0/F9 auto   "
            "F10 true/false   F1 sort   F12 clear filters   Esc back",
        )

    async def test_the_text_hint_marks_every_key(self):
        tui = await self.output_tui()

        fragments = tui._output_hint_text()

        self.assertEqual(
            self.keys(fragments),
            ["Enter", "F8", "Shift+F8", "Ctrl+S", "Ctrl+X", "Esc"],
        )
        self.assertEqual(
            row_text(fragments),
            " Enter next   F8 next   Shift+F8 previous   Ctrl+S save   "
            "Ctrl+X stop   Esc back",
        )

    async def test_the_fields_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._fields_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Space",
                "Ctrl+A",
                "Enter",
                "Esc",
                "Up/Down",
                "Left/Right",
                "PgUp/PgDn",
                "Home/End",
                "F7",
                "F5",
                "Ctrl+Q",
            ],
        )

    async def test_the_cell_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._cell_hint_text()

        self.assertEqual(
            self.keys(fragments),
            ["Left/Right", "Up/Down", "Home/End", "PgUp/PgDn", "Enter", "Esc"],
        )
        self.assertEqual(
            row_text(fragments),
            " Left/Right character   Up/Down line   Home/End line ends   "
            "PgUp/PgDn page   Enter or Esc close",
        )

    async def test_the_objects_hint_marks_every_key(self):
        tui = await self.drive([])

        fragments = tui._objects_hint_text()

        self.assertEqual(
            self.keys(fragments),
            [
                "Enter",
                "Esc",
                "Arrows",
                "PgUp/PgDn",
                "Home/End",
                "Ctrl+Home/End",
                "F1",
                "F7",
                "F5",
                "Ctrl+Q",
            ],
        )

    async def test_the_sql_hints_mark_every_key(self):
        tui = await self.drive([])
        expected = {
            "server": ["Enter", "Esc", "Arrows", "PgUp/PgDn", "Ctrl+Q"],
            "tables": ["Enter", "Esc", "Arrows", "PgUp/PgDn", "Ctrl+Q"],
            "name": ["Enter", "Esc"],
            "verify": ["Y", "N", "Esc"],
            "mode": ["I", "D", "Esc"],
            "sending": ["Esc", "Ctrl+Q"],
        }

        for state, keys in expected.items():
            tui._sql_state = state

            self.assertEqual(self.keys(tui._sql_hint_text()), keys, state)

    async def test_a_status_message_is_never_marked(self):
        tui = await self.drive([])
        tui._message = "Enter a SOQL query first."

        fragments = tui._status_text()

        self.assertEqual(self.keys(fragments), [])
        self.assertEqual(row_text(fragments), " Enter a SOQL query first.")

class HotkeyRowsTest(TuiTestCase):
    """The keys on the rows that are not hint lines are hotkeys too."""

    RECORDS = '[{"Id": "1", "Name": "a"}]'

    def keys(self, fragments):
        return [text for style, text in fragments if style == "class:hotkey"]

    async def output_tui(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_the_option_row_marks_its_keys_and_arrows(self):
        tui = await self.output_tui([F5, F5])

        fragments = tui._search_line_text()

        self.assertEqual(
            self.keys(fragments),
            ["F2", "F3", "F4", "F5", "F6", "Ctrl+N", "arrows"],
        )
        self.assertIn("arrows move the bar", row_text(fragments))

    async def test_a_note_in_the_option_row_is_not_marked(self):
        tui = await self.output_tui()
        tui._output_view.message = "not a true/false column"

        fragments = tui._search_line_text()

        self.assertEqual(self.keys(fragments), ["F2", "F3", "F4", "F5"])
        self.assertIn("not a true/false column", row_text(fragments))

    async def test_the_quit_note_marks_ctrl_c(self):
        tui = await self.drive([])
        tui._quit_armed = True

        fragments = tui._status_text()

        self.assertEqual(self.keys(fragments), ["Ctrl+C"])
        self.assertEqual(
            [text for style, text in fragments if style == "class:status.warn"],
            ["   ", " again to quit"],
        )

    async def test_the_sql_prompt_lines_mark_their_keys(self):
        tui = await self.drive([])
        tui._sql_state = "verify"
        tui._sql_table = ("dbo", "SFEX_Orders")
        tui._sql_entry = None

        lines = tui._sql_prompt_lines()

        self.assertEqual(
            [self.keys(line) for line in lines],
            [[], [], ["Y", "N", "Esc"]],
        )
        self.assertIn("Y use it   N choose another   Esc cancel", row_text(lines[2]))

    async def test_the_configuration_screen_marks_its_keys(self):
        fragments = _config_action_text(
            Path("C:/work/soql-runner.ini"), "file not found", ""
        )

        self.assertEqual(
            [text for style, text in fragments if style == "class:hotkey"], ["R", "O"]
        )
        self.assertIn(
            " R retry   O open config folder   any other key exit", row_text(fragments)
        )

class WrapStatusFragmentsTest(unittest.TestCase):
    """A status row keeps every word: it wraps instead of being cut."""

    def plain(self, line):
        return "".join(text for _style, text in line)

    def test_a_row_that_fits_stays_on_one_line(self):
        lines = _wrap_status_fragments([("", " 4 fields   1 in the query")], 80)

        self.assertEqual(
            [self.plain(line) for line in lines], [" 4 fields   1 in the query"]
        )

    def test_a_part_that_fits_a_row_of_its_own_is_kept_whole(self):
        fragments = [
            ("", " 4 fields   1 in the query"),
            ("class:status.warn", "   "),
            ("class:hotkey", "Ctrl+C"),
            ("class:status.warn", " again to quit"),
        ]

        lines = _wrap_status_fragments(fragments, 30)

        self.assertEqual(
            [self.plain(line) for line in lines],
            [" 4 fields   1 in the query", " Ctrl+C again to quit"],
        )

    def test_a_part_too_long_for_the_row_is_broken_at_its_spaces(self):
        text = " Will run: python C:/work/export.py --login ABC-DEV-UAT"

        lines = _wrap_status_fragments([("", text)], 30)

        self.assertEqual(
            " ".join(self.plain(line) for line in lines).split(), text.split()
        )
        self.assertGreater(len(lines), 1)

    def test_a_key_keeps_its_style_on_every_row(self):
        fragments = [
            ("", " {arrows} move the bar and "),
            ("class:hotkey", "F8"),
            ("", " goes to the next one"),
        ]

        lines = _wrap_status_fragments(fragments, 20)

        self.assertGreater(len(lines), 1)
        for line in lines:
            for style, text in line:
                if text.strip() in ("arrows", "F8"):
                    self.assertEqual(style, "class:hotkey")

    def test_a_word_too_long_for_the_row_is_cut_short(self):
        lines = _wrap_status_fragments([("", " Will run: " + "x" * 100)], 40)

        self.assertTrue(self.plain(lines[-1]).endswith("..."))

    def test_a_row_that_needs_more_than_three_lines_is_cut_short(self):
        text = "   ".join(f"part {index} word" for index in range(20))

        lines = _wrap_status_fragments([("", text)], 20)

        self.assertEqual(len(lines), 3)
        self.assertTrue(self.plain(lines[-1]).endswith("..."))

    def test_no_line_is_wider_than_the_pane(self):
        text = "   ".join(f"part {index} word" for index in range(20))

        for width in (10, 20, 40, 80):
            for line in _wrap_status_fragments([("", text)], width):
                self.assertLessEqual(len(self.plain(line)), width)


class StatusLinesTest(unittest.TestCase):
    """The status control takes the rows its text needs."""

    def test_a_row_that_fits_is_one_row(self):
        control = StatusLines(lambda: [("", " 4 fields   1 in the query")])

        content = control.create_content(80, 3)

        self.assertEqual(content.line_count, 1)
        self.assertEqual(content.get_line(0), [("", " 4 fields   1 in the query")])

    def test_the_height_is_the_rows_the_text_needs(self):
        control = StatusLines(lambda: [("", " A one   B two   C three")])

        self.assertEqual(control.preferred_height(12, 3, False, None), 3)

class HintLinesTest(unittest.TestCase):
    """The hint control draws a one-style hint the way it always did."""

    def test_a_one_style_hint_is_drawn_in_that_one_style(self):
        control = HintLines(lambda: [("class:hint", " Enter   Esc")])

        content = control.create_content(80, 3)

        self.assertEqual(content.line_count, 1)
        self.assertEqual(content.get_line(0), [("class:hint", " Enter   Esc")])

    def test_a_one_style_hint_takes_the_rows_it_needs(self):
        control = HintLines(lambda: [("class:hint", " A one   B two   C three")])

        self.assertEqual(control.preferred_height(12, 3, False, None), 3)

    def test_a_styled_hint_keeps_each_style(self):
        control = HintLines(
            lambda: [
                ("class:hint", " Save: "),
                ("class:hotkey", "R"),
                ("class:hint", " raw output"),
            ]
        )

        content = control.create_content(80, 3)

        self.assertEqual(
            content.get_line(0),
            [
                ("class:hint", " Save: "),
                ("class:hotkey", "R"),
                ("class:hint", " raw output"),
            ],
        )


class HintOnScreenTest(TuiTestCase):
    """The keys are on screen in a terminal 80 columns wide."""

    RECORDS = '[{"Id": "1", "Name": "b"}, {"Id": "2", "Name": "a"}]'

    async def test_the_sort_key_is_on_screen_in_the_table_view(self):
        buffer = StringIO()
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            output=PlainTextOutput(buffer),
        )

        self.assertIn("F1 sort", buffer.getvalue())

    async def test_the_sort_key_is_on_screen_in_the_objects_picker(self):
        buffer = StringIO()

        await self.drive(
            [ENTER, F8],
            settings=make_settings(self.tmp, objects=True),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
            output=PlainTextOutput(buffer),
        )

        self.assertIn("F1 sort", buffer.getvalue())


class SortKeysTest(TuiTestCase):
    """F1 sorts the column under the bar in the table view."""

    RECORDS = (
        '[{"Id": "1", "Name": "b"},'
        ' {"Id": "2", "Name": "a"},'
        ' {"Id": "3", "Name": "c"}]'
    )

    async def table(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_f1_sorts_the_column_under_the_bar(self):
        tui = await self.table([F1])

        self.assertEqual(tui.output_view.sort_column, "Id")
        self.assertFalse(tui.output_view.sort_descending)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])

    async def test_f1_cycles_through_descending_and_back_to_unsorted(self):
        tui = await self.table([RIGHT, F1, F1])

        self.assertEqual(tui.output_view.sort_column, "Name")
        self.assertTrue(tui.output_view.sort_descending)
        self.assertEqual(tui.output_view.grid.shown_rows(), [2, 0, 1])

        tui = await self.table([RIGHT, F1, F1, F1])

        self.assertIsNone(tui.output_view.sort_column)
        self.assertEqual(tui.output_view.grid.shown_rows(), [0, 1, 2])

    async def test_f1_does_nothing_in_the_text_view(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")

        tui = await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F1],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

        self.assertFalse(tui.output_view.table)
        self.assertIsNone(tui.output_view.sort_column)

    async def test_the_search_line_names_the_sort(self):
        tui = await self.table([F1])

        self.assertIn("sorted Id asc", row_text(tui._search_line_text()))

    async def test_the_hint_line_names_the_sort_key(self):
        tui = await self.table([])

        self.assertIn("F1 sort", row_text(tui._output_hint_text()))


class OutputScopeKeysTest(TuiTestCase):
    """F6 in the output table switches between the bar's column and all of them."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    async def table(self, chunks=()):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
        )

    async def test_f6_switches_to_all_columns(self):
        tui = await self.table([F6])

        self.assertTrue(tui.output_view.search_all_columns)

    async def test_the_prompt_names_the_column(self):
        tui = await self.table([])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")

    async def test_the_prompt_follows_the_bar(self):
        tui = await self.table([RIGHT])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Name: ")

    async def test_the_prompt_says_all_columns(self):
        tui = await self.table([F6])

        self.assertEqual(row_text(tui._search_prompt()), " Find in all columns: ")

    async def test_the_search_line_shows_the_scope(self):
        tui = await self.table([F6])

        self.assertIn("[x] all columns", row_text(tui._search_line_text()))

    async def test_the_row_names_the_key(self):
        tui = await self.table([])

        self.assertIn("F6 [ ] all columns", row_text(tui._search_line_text()))

    async def test_a_new_run_opens_column_limited(self):
        tui = await self.table([F6, ESCAPE, CTRL_ENTER, F5, F5])

        self.assertFalse(tui.output_view.search_all_columns)
        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")

    async def test_f7_no_longer_switches_to_all_columns(self):
        tui = await self.table([F7])

        self.assertFalse(tui.output_view.search_all_columns)


class ObjectsColumnFilterTest(TuiTestCase):
    """The objects filter looks at the column the bar is on."""

    def objects_settings(self):
        return make_settings(self.tmp, objects=True)

    async def open_objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=self.objects_settings(),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_the_filter_matches_the_api_name_by_default(self):
        tui = await self.open_objects(["acc"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Account", "AccountHistory"])

    async def test_the_filter_matches_the_label_when_the_bar_is_on_it(self):
        tui = await self.open_objects([RIGHT, "history"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["AccountHistory"])

    async def test_the_filter_matches_a_flag_column(self):
        tui = await self.open_objects([RIGHT, RIGHT, "true"])

        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Custom_Object__c"])

    async def test_the_column_survives_a_rebuild(self):
        tui = await self.open_objects([RIGHT])

        tui._refresh_objects_matches()

        self.assertEqual(tui._objects_grid.column_index, 1)

    async def test_the_bar_stays_on_its_object_when_the_column_changes(self):
        tui = await self.open_objects(["acc", DOWN, RIGHT])

        grid = tui._objects_grid
        names = [item.api_name for item in tui.objects_shown]
        self.assertEqual(names, ["Account", "AccountHistory"])
        self.assertEqual(grid.row_index, 1)

    async def test_enter_uses_the_object_under_the_bar(self):
        tui = await self.open_objects(["acc", DOWN, RIGHT, ENTER])

        self.assertEqual(tui.editor.text, "SELECT Id FROM AccountHistory")

    async def test_f7_matches_every_column(self):
        tui = await self.open_objects([F7, "true"])

        names = sorted(item.api_name for item in tui.objects_shown)
        self.assertEqual(names, ["Account", "AccountHistory", "Custom_Object__c"])

    async def test_the_prompt_names_the_column(self):
        tui = await self.open_objects([])

        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter API Name ")

    async def test_the_prompt_follows_the_bar(self):
        tui = await self.open_objects([RIGHT])

        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter Label ")

    async def test_the_prompt_says_all_columns(self):
        tui = await self.open_objects([F7])

        self.assertEqual(
            row_text(tui._objects_filter_prompt()), " filter all columns "
        )

    async def test_the_hint_names_the_key(self):
        tui = await self.open_objects([])

        self.assertIn("F7 all columns", row_text(tui._objects_hint_text()))

    async def test_the_picker_opens_column_limited_after_f7(self):
        tui = await self.open_objects([F7, ESCAPE, F8])

        self.assertFalse(tui._objects_all_columns)
        self.assertEqual(row_text(tui._objects_filter_prompt()), " filter API Name ")

    async def test_the_filter_is_column_limited_again_when_the_picker_reopens(self):
        tui = await self.open_objects([F7, ESCAPE, F8, "true"])

        # Every column would match "true" in a flag; the API name holds none.
        self.assertEqual([item.api_name for item in tui.objects_shown], [])


class FieldsColumnFilterTest(TuiTestCase):
    """The fields filter looks at the column the cursor is on."""

    def schema_settings(self):
        return make_settings(self.tmp, schema=True)

    async def open_fields(self, chunks=()):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive(
            [ENTER, ENTER, F7, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )

    async def test_the_filter_matches_the_api_name_by_default(self):
        tui = await self.open_fields(["amount"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Amount__c"])

    async def test_right_moves_the_cursor_to_the_type(self):
        tui = await self.open_fields([RIGHT])

        self.assertEqual(tui._schema_column, 1)
        self.assertEqual(row_text(tui._fields_filter_prompt()), " filter Type ")

    async def test_the_filter_matches_the_type(self):
        tui = await self.open_fields([RIGHT, "pick"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Region__c"])

    async def test_the_filter_matches_the_label(self):
        tui = await self.open_fields([RIGHT, RIGHT, "record"])

        self.assertEqual([f.api_name for f in tui._schema_shown], ["Id"])

    async def test_left_stops_at_the_first_column(self):
        tui = await self.open_fields([LEFT])

        self.assertEqual(tui._schema_column, 0)

    async def test_right_stops_at_the_last_column(self):
        tui = await self.open_fields([RIGHT, RIGHT, RIGHT])

        self.assertEqual(tui._schema_column, 2)

    async def test_f7_matches_every_column(self):
        tui = await self.open_fields([F7, "record"])

        self.assertTrue(tui._schema_all_columns)
        self.assertEqual([f.api_name for f in tui._schema_shown], ["Id"])

    async def test_the_hint_names_the_keys(self):
        tui = await self.open_fields([])

        hint = row_text(tui._fields_hint_text())
        self.assertIn("Left/Right column", hint)
        self.assertIn("F7 all columns", hint)

    async def test_the_picker_opens_column_limited_after_f7(self):
        tui = await self.open_fields([F7, ESCAPE, F7])

        self.assertFalse(tui._schema_all_columns)
        self.assertEqual(row_text(tui._fields_filter_prompt()), " filter API Name ")

    async def test_the_filter_is_column_limited_again_when_the_picker_reopens(self):
        tui = await self.open_fields([F7, ESCAPE, F7, "record"])

        # Every column would match "record" in the label of Id; the API name
        # of no field holds it.
        self.assertEqual([field.api_name for field in tui._schema_shown], [])


class FieldsHeaderTest(TuiTestCase):
    """The fields picker names its columns at the top and keeps them there."""

    def schema_settings(self):
        return make_settings(self.tmp, schema=True)

    async def open_fields(self, chunks=(), lines=None):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        rows = SCHEMA_ROWS if lines is None else lines
        return await self.drive(
            [ENTER, ENTER, F7, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=rows)),
        )

    async def test_the_header_names_the_three_columns(self):
        tui = await self.open_fields()

        header = row_text(tui._fields_rows(10, 80)[0])

        self.assertTrue(header.startswith("     API Name"))
        self.assertIn("Type", header)
        self.assertTrue(header.endswith("Label"))

    async def test_the_header_and_the_rule_are_the_first_two_rows(self):
        tui = await self.open_fields()

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertEqual(set(rows[1]), {"-"})
        self.assertTrue(rows[2].startswith(" [x] Id"))

    async def test_the_header_stays_while_the_list_scrolls(self):
        tui = await self.open_fields(lines=schema_rows(20))

        tui._fields_rows(5, 80)
        for _ in range(6):
            tui._move_field(1)
        rows = [row_text(row) for row in tui._fields_rows(5, 80)]

        self.assertTrue(rows[0].startswith("     API Name"))
        self.assertEqual(tui.fields_top, 4)
        self.assertIn("Field_04", rows[2])

    async def test_the_cursor_column_is_marked_in_the_header(self):
        tui = await self.open_fields()

        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertEqual(marked, ["API Name"])

        tui._move_field_column(1)
        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertEqual(marked, ["Type"])

    async def test_the_mark_stays_on_the_cursor_column_when_f7_matches_every_column(self):
        tui = await self.open_fields([RIGHT, F7])

        header = tui._fields_rows(10, 80)[0]
        marked = [text.strip() for style, text in header if "cell.selected" in style]

        self.assertTrue(tui._schema_all_columns)
        self.assertEqual(marked, ["Type"])

    async def test_the_pane_spends_two_rows_on_the_header(self):
        tui = await self.open_fields(lines=schema_rows(20))

        tui._fields_rows(5, 80)

        self.assertEqual(tui.fields_height, 3)

        tui._move_field(1)
        tui._page_field(1)

        self.assertEqual(tui.fields_index, 4)

    async def test_a_one_row_pane_shows_the_header_alone(self):
        tui = await self.open_fields()

        rows = [row_text(row) for row in tui._fields_rows(1, 80)]

        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith("     API Name"))

    async def test_the_loading_pane_draws_no_header(self):
        settings = self.schema_settings()
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=SCHEMA_ROWS, blocking=True)
            ),
        )
        rows = [row_text(row) for row in tui._fields_rows(5, 60)]

        self.assertEqual(tui.fields_state, "loading")
        self.assertEqual(len(rows), 1)
        self.assertIn("loading", rows[0])

    async def test_the_failed_pane_draws_no_header(self):
        tui = await self.open_fields(lines=["nothing here"])

        rows = [row_text(row) for row in tui._fields_rows(5, 60)]

        self.assertEqual(tui.fields_state, "failed")
        self.assertIn("No schema table", rows[0])

    async def test_no_match_sits_under_the_header(self):
        tui = await self.open_fields(["zzz"])

        rows = [row_text(row) for row in tui._fields_rows(10, 80)]

        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[0].startswith("     API Name"))
        self.assertIn("(no match)", rows[2])


class CopyAndQuitKeysTest(TuiTestCase):
    """Ctrl+C copies what is selected; two in a row quit."""

    QUERY = "SELECT Id FROM Account"

    def hanging(self):
        return self.factory(lambda: HangingRunner())

    async def editor_tui(self, chunks):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.QUERY)
        return await self.drive(
            [ENTER, ENTER, *chunks], settings=settings, history=history
        )

    async def output_tui(self, chunks, runner_factory=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=runner_factory
            if runner_factory is not None
            else self.factory(lambda: FakeRunner(lines=["one", "two"])),
        )

    async def test_ctrl_c_copies_the_selection_in_the_editor(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        # The cursor sits at the end of the query, so three Shift+Lefts take
        # the last three characters.
        self.assertEqual(tui.app.clipboard.get_data().text, "unt")
        copy.assert_called_once_with("unt")

    async def test_the_selection_stays_after_the_copy(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.editor.buffer.document.selection_range(), (19, 22))

    async def test_ctrl_c_copies_the_selection_in_a_filter_box(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.drive(["abc", S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "bc")
        copy.assert_called_once_with("bc")

    async def test_ctrl_c_copies_the_selection_in_the_find_line(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True) as copy:
            tui = await self.output_tui(["one", S_LEFT, S_LEFT, CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "ne")
        copy.assert_called_once_with("ne")

    async def test_ctrl_c_with_nothing_selected_copies_nothing(self):
        with mock.patch("soqlrunner.tui.copy_text") as copy:
            tui = await self.editor_tui([CTRL_C])

        self.assertEqual(tui.app.clipboard.get_data().text, "")
        copy.assert_not_called()

    async def test_one_ctrl_c_does_not_quit(self):
        tui = await self.output_tui([CTRL_C, "x"], runner_factory=self.hanging())

        # The script is still running, and the key after Ctrl+C was acted on.
        self.assertEqual(self.runners[0].stop_calls, 0)
        self.assertEqual(tui.view, "output")

    async def test_two_ctrl_c_in_a_row_quit(self):
        await self.output_tui([CTRL_C, CTRL_C], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 1)

    async def test_two_ctrl_c_in_a_row_quit_with_a_selection(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True), mock.patch.object(
            Tui, "quit"
        ) as quit_call:
            await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C, CTRL_C])

        quit_call.assert_called_once()

    async def test_a_key_between_the_two_presses_stops_the_quit(self):
        await self.output_tui([CTRL_C, "x", CTRL_C], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 0)

    async def test_the_armed_quit_runs_out(self):
        with mock.patch("soqlrunner.tui.QUIT_ARM_SECONDS", 0.1):
            tui = await self.drive([CTRL_C], settle=0.8)

        self.assertFalse(tui._quit_armed)

    async def test_ctrl_q_still_quits_at_once(self):
        await self.output_tui([CTRL_Q], runner_factory=self.hanging())

        self.assertEqual(self.runners[0].stop_calls, 1)

    async def test_the_hint_says_a_second_ctrl_c_quits(self):
        tui = await self.drive([CTRL_C])

        self.assertIn("Ctrl+C again to quit", row_text(tui._status_text()))

    async def test_the_hint_is_gone_once_another_key_is_pressed(self):
        tui = await self.drive([CTRL_C, "a"])

        self.assertNotIn("Ctrl+C again to quit", row_text(tui._status_text()))

    async def test_every_status_line_carries_the_hint(self):
        settings = make_settings(self.tmp, schema=True)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")

        tui = await self.drive(
            [ENTER, ENTER, F7, CTRL_C],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=SCHEMA_ROWS)),
        )
        # The picker is open and the key armed the quit, so this is the hint
        # the fields picker shows.
        self.assertIn("Ctrl+C again to quit", row_text(tui._fields_status_text()))

        tui = await self.drive([])
        tui._quit_armed = True
        for line in (
            tui._status_text(),
            tui._search_line_text(),
            tui._fields_status_text(),
            tui._cell_legend_text(),
            tui._objects_status_text(),
            tui._sql_status_text(),
        ):
            self.assertIn("Ctrl+C again to quit", row_text(line))


class ClipFragmentsTest(unittest.TestCase):
    """The row cutter keeps whole fragments and marks a cut with an ellipsis."""

    def test_a_row_that_fits_is_untouched(self):
        self.assertEqual(
            _clip_fragments([("", "ab"), ("x", "cd")], 4), [("", "ab"), ("x", "cd")]
        )

    def test_a_cut_is_marked_with_an_ellipsis(self):
        self.assertEqual(
            _clip_fragments([("", "abcdefgh")], 6), [("", "abc"), ("", "...")]
        )

    def test_a_row_too_narrow_for_an_ellipsis_is_just_cut(self):
        self.assertEqual(_clip_fragments([("", "abcdefgh")], 2), [("", "ab")])

    def test_a_wide_character_is_never_cut_in_half(self):
        self.assertEqual(_clip_fragments([("", "漢字")], 3), [("", "漢")])


class StatusTailTest(TuiTestCase):
    """A status row keeps its tail and loses no word: the row wraps instead."""

    async def main_tui(self):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive([ENTER, ENTER], settings=settings, history=history)

    async def test_a_row_too_long_for_one_row_keeps_every_word(self):
        tui = await self.main_tui()
        tui._status = (
            "Will run: python C:/work/export.py --login ABC-DEV-UAT "
            "--soql SELECT Id FROM Account"
        )
        tui._quit_armed = True

        rows = StatusLines(tui._status_text).create_content(40, 3)
        lines = [row_text(rows.get_line(index)) for index in range(rows.line_count)]

        self.assertGreater(len(lines), 1)
        self.assertEqual(
            " ".join(lines).split(),
            [*tui._status.split(), "Ctrl+C", "again", "to", "quit"],
        )
        self.assertNotIn("...", " ".join(lines))

    async def test_the_tail_sits_at_the_end_of_the_last_row(self):
        tui = await self.main_tui()
        tui._status = "Will run: python C:/work/export.py --login ABC-DEV-UAT"
        tui._quit_armed = True

        rows = StatusLines(tui._status_text).create_content(40, 3)
        lines = [row_text(rows.get_line(index)) for index in range(rows.line_count)]

        self.assertTrue(lines[-1].endswith("Ctrl+C again to quit"))

    async def test_a_row_with_no_tail_is_left_alone(self):
        tui = await self.main_tui()
        tui._status = "Will run: " + "x" * 10

        self.assertEqual(row_text(tui._status_text()), " Will run: xxxxxxxxxx")


class StatusCommandTest(TuiTestCase):
    """The status row does not show the command that would run."""

    async def editor_tui(self, settings):
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id FROM Account")
        return await self.drive([ENTER, ENTER], settings=settings, history=history)

    async def test_the_command_is_not_shown(self):
        tui = await self.editor_tui(make_settings(self.tmp))

        row = row_text(tui._status_text())

        self.assertNotIn("Will run", row)
        self.assertNotIn("export.py", row)

    async def test_a_broken_parameter_template_still_says_so(self):
        settings = make_settings(self.tmp)
        script = replace(settings.scripts[0], params='--login {login} --soql "{soql}')
        settings = replace(settings, scripts=(script,))

        tui = await self.editor_tui(settings)

        self.assertIn("[error]", row_text(tui._status_text()))


class CopyFailureNoteTest(TuiTestCase):
    """A copy that cannot reach the system clipboard says so in the status line."""

    QUERY = "SELECT Id FROM Account"

    async def editor_tui(self, chunks, settle=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", self.QUERY)
        return await self.drive(
            [ENTER, ENTER, *chunks], settings=settings, history=history, settle=settle
        )

    async def test_a_copy_that_cannot_reach_the_clipboard_says_so(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        row = row_text(tui._status_text())
        self.assertIn("Could not reach the clipboard", row)
        self.assertIn("Ctrl+C again to quit", row)
        # The app's own clipboard still holds the text.
        self.assertEqual(tui.app.clipboard.get_data().text, "unt")

    async def test_the_note_is_gone_once_another_key_is_pressed(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C, "x"])

        self.assertNotIn("Could not reach the clipboard", row_text(tui._status_text()))

    async def test_the_note_runs_out_with_the_quit_hint(self):
        with mock.patch("soqlrunner.tui.QUIT_ARM_SECONDS", 0.1), mock.patch(
            "soqlrunner.tui.copy_text", return_value=False
        ):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C], settle=0.8)

        self.assertNotIn("Could not reach the clipboard", row_text(tui._status_text()))

    async def test_no_note_when_nothing_is_selected(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=False) as copy:
            tui = await self.editor_tui([CTRL_C])

        copy.assert_not_called()
        self.assertNotIn("Could not reach the clipboard", row_text(tui._status_text()))

    async def test_no_note_when_the_copy_reached_the_clipboard(self):
        with mock.patch("soqlrunner.tui.copy_text", return_value=True):
            tui = await self.editor_tui([S_LEFT, S_LEFT, S_LEFT, CTRL_C])

        self.assertNotIn("Could not reach the clipboard", row_text(tui._status_text()))

    async def test_every_status_line_carries_the_note(self):
        tui = await self.editor_tui([])
        tui._quit_armed = True
        tui._copy_failed = True

        for line in (
            tui._status_text(),
            tui._search_line_text(),
            tui._fields_status_text(),
            tui._cell_legend_text(),
            tui._objects_status_text(),
            tui._sql_status_text(),
        ):
            self.assertIn("Could not reach the clipboard", row_text(line))


class MarkedColumnsTest(TuiTestCase):
    """The columns a filter matches, in the output table and the objects picker."""

    RECORDS = (
        '[{"Id": "1", "Name": "alpha", "Amount": "10"},'
        ' {"Id": "2", "Name": "beta", "Amount": "20"},'
        ' {"Id": "3", "Name": "gamma", "Amount": "30"}]'
    )
    WIDE = '[{"A": "1", "B": "2", "C": "3", "D": "4"}]'
    # The second row holds "a" in Amount alone, so an export that follows the
    # marked columns keeps it while one that only looks at the bar's column
    # drops it.
    CSV_RECORDS = (
        '[{"Id": "1", "Name": "alpha", "Amount": "10"},'
        ' {"Id": "2", "Name": "zed", "Amount": "xray"}]'
    )

    async def table(self, chunks=(), records=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, F5, F5, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(
                lambda: FakeRunner(lines=[records or self.RECORDS])
            ),
        )

    async def test_the_search_stays_on_the_bar_column(self):
        tui = await self.table(["30"])

        # 30 is in the Amount column, and the bar is on Id.
        self.assertEqual(tui._output_view.grid.match_count(), 0)

    async def test_shift_right_marks_the_next_column(self):
        tui = await self.table([S_RIGHT])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.marked, {0, 1})

    async def test_the_search_covers_the_marked_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, "30"])

        grid = tui._output_view.grid
        self.assertEqual(grid.marked, {0, 1, 2})
        self.assertEqual(grid.match_count(), 1)

    async def test_a_plain_arrow_clears_the_marks(self):
        tui = await self.table([S_RIGHT, LEFT])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.marked, set())

    async def test_the_prompt_names_one_column(self):
        tui = await self.table([])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id: ")

    async def test_the_prompt_names_the_marked_columns(self):
        tui = await self.table([S_RIGHT])

        self.assertEqual(row_text(tui._search_prompt()), " Find in Id, Name: ")

    async def test_the_prompt_counts_more_than_three_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, S_RIGHT], records=self.WIDE)

        self.assertEqual(row_text(tui._search_prompt()), " Find in 4 columns: ")

    async def test_f6_still_means_every_column(self):
        tui = await self.table([S_RIGHT, F6])

        self.assertTrue(tui._output_view.search_all_columns)
        self.assertEqual(row_text(tui._search_prompt()), " Find in all columns: ")

    async def test_the_csv_follows_the_marked_columns(self):
        tui = await self.table([S_RIGHT, S_RIGHT, "a", F4], records=self.CSV_RECORDS)

        _columns, rows = tui._output_view.export_table()

        # The bar sits on Name, where the first match is; the second row only
        # matches in Amount, which is marked, so it is exported as well.
        self.assertEqual(rows, [["1", "alpha", "10"], ["2", "zed", "xray"]])

    async def objects(self, chunks=()):
        return await self.drive(
            [ENTER, F8, *chunks],
            settings=make_settings(self.tmp, objects=True),
            runner_factory=self.factory(lambda: FakeRunner(lines=OBJECTS_ROWS)),
        )

    async def test_shift_right_marks_the_next_column_in_the_picker(self):
        tui = await self.objects([S_RIGHT])

        self.assertEqual(tui._objects_marked, {0, 1})
        self.assertEqual(tui._objects_grid.marked, {0, 1})

    async def test_the_picker_filter_stays_on_the_bar_column(self):
        tui = await self.objects(["true"])

        # The API name of no object holds "true".
        self.assertEqual([item.api_name for item in tui._objects_shown], [])

    async def test_the_picker_filter_covers_the_marked_columns(self):
        tui = await self.objects([S_RIGHT, S_RIGHT, "true"])

        self.assertEqual(tui._objects_marked, {0, 1, 2})
        self.assertEqual(
            [item.api_name for item in tui._objects_shown], ["Custom_Object__c"]
        )

    async def test_a_plain_arrow_clears_the_picker_marks(self):
        tui = await self.objects([S_RIGHT, S_RIGHT, LEFT])

        self.assertEqual(tui._objects_marked, set())
        self.assertEqual(tui._objects_grid.column_index, 1)

    async def test_the_picker_prompt_names_the_marked_columns(self):
        tui = await self.objects([S_RIGHT])

        self.assertEqual(
            row_text(tui._objects_filter_prompt()), " filter API Name, Label "
        )

    async def test_f7_still_matches_every_column_in_the_picker(self):
        tui = await self.objects([S_RIGHT, F7, "true"])

        self.assertTrue(tui._objects_all_columns)
        self.assertEqual(
            sorted(item.api_name for item in tui._objects_shown),
            ["Account", "AccountHistory", "Custom_Object__c"],
        )

    async def test_reopening_the_picker_clears_the_marks(self):
        tui = await self.objects([S_RIGHT, ESCAPE, F8])

        self.assertEqual(tui._objects_marked, set())

    def click(self, pane, x, y, control=False):
        """Press the left button at a pane position; the handler's answer."""
        modifiers = frozenset({MouseModifier.CONTROL}) if control else frozenset()
        return pane.mouse_handler(
            MouseEvent(
                Point(x=x, y=y),
                MouseEventType.MOUSE_DOWN,
                MouseButton.LEFT,
                modifiers,
            )
        )

    def x_in(self, grid, column):
        """A pane column that falls inside a drawn column."""
        return sum(grid.display_width(index) + len(" | ") for index in range(column))

    async def test_a_click_puts_the_bar_on_the_cell(self):
        tui = await self.table([S_RIGHT])
        grid = tui._output_view.grid

        self.assertIsNone(self.click(tui._output_pane, x=5, y=3))

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 1)
        self.assertEqual(grid.marked, set())

    async def test_a_click_on_the_header_keeps_the_row(self):
        tui = await self.table([DOWN])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=13, y=0)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.row_index, 1)

    async def test_ctrl_click_toggles_the_column(self):
        tui = await self.table([])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=13, y=3, control=True)

        self.assertEqual(grid.marked, {2})
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.row_index, 0)

    async def test_a_click_outside_the_columns_does_nothing(self):
        tui = await self.table([])
        grid = tui._output_view.grid

        self.click(tui._output_pane, x=60, y=3)

        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.row_index, 0)

    async def test_only_the_left_button_is_handled(self):
        tui = await self.table([])

        event = MouseEvent(
            Point(x=5, y=3), MouseEventType.MOUSE_DOWN, MouseButton.RIGHT, frozenset()
        )

        self.assertIs(tui._output_pane.mouse_handler(event), NotImplemented)

    async def test_a_click_puts_the_bar_on_an_object(self):
        tui = await self.objects([])

        self.click(tui._objects_pane, x=0, y=3)

        # The click rebuilds the table, so the grid is read after it.
        grid = tui._objects_grid
        self.assertEqual(grid.row_index, 1)
        self.assertEqual(grid.column_index, 0)

    async def test_ctrl_click_toggles_an_object_column(self):
        tui = await self.objects([])
        grid = tui._objects_grid

        self.click(tui._objects_pane, x=self.x_in(grid, 1), y=3, control=True)

        self.assertEqual(tui._objects_marked, {1})
        self.assertEqual(grid.column_index, 0)

    async def test_mouse_support_is_on_only_while_a_table_is_on_screen(self):
        tui = await self.table([])

        self.assertTrue(tui.app.mouse_support())

        tui = await self.drive([])

        self.assertFalse(tui.app.mouse_support())

    async def test_a_click_through_the_terminal_reaches_the_table(self):
        # The pane starts one column and one row into the screen, behind the
        # box's rail and top line, and the terminal counts from one: pane
        # column 5, line 3 is screen column 7, row 5.
        tui = await self.table(["\x1b[<0;7;5M"])

        grid = tui._output_view.grid
        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 1)

    async def test_the_windows_mouse_key_goes_to_the_console_reader(self):
        tui = await self.drive([])
        event = mock.Mock(app=tui.app, data="LEFT;MOUSE_DOWN;7;5;8")
        bindings = tui._build_key_bindings().get_bindings_for_keys(
            (Keys.WindowsMouseEvent,)
        )

        with mock.patch("soqlrunner.tui.windows_mouse", return_value=None) as handled:
            result = bindings[-1].handler(event)

        handled.assert_called_once_with(tui.app, "LEFT;MOUSE_DOWN;7;5;8")
        self.assertIsNone(result)

    async def test_the_output_switches_the_console_mouse_input(self):
        switch = mock.Mock()

        with mock.patch("soqlrunner.tui.console_mouse_input", return_value=switch):
            tui = await self.drive([])

        tui.app.output.enable_mouse_support()
        tui.app.output.disable_mouse_support()

        self.assertEqual(switch.set.call_args_list, [mock.call(True), mock.call(False)])





class OptionRowKeysTest(TuiTestCase):
    """Each option's key stands on the row, directly in front of its checkbox."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    async def output_tui(self, chunks=(), output=None):
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        return await self.drive(
            [ENTER, ENTER, CTRL_ENTER, *chunks],
            settings=settings,
            history=history,
            runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
            output=output,
        )

    async def test_every_key_stands_in_front_of_its_own_checkbox(self):
        for chunks in ((), (F5,)):
            tui = await self.output_tui(chunks)

            row = row_text(tui._search_line_text())

            for text, key in tui._search_flags():
                self.assertIn(f"{key} {text}", row)

    async def test_the_text_view_shows_four_keys(self):
        tui = await self.output_tui()

        row = row_text(tui._search_line_text())

        for key in ("F2", "F3", "F4", "F5"):
            self.assertEqual(row.count(key), 1)
        self.assertNotIn("F6", row)

    async def test_the_table_shows_six_keys(self):
        tui = await self.output_tui([F5, F5])

        row = row_text(tui._search_line_text())

        for key in ("F2", "F3", "F4", "F5", "F6", "Ctrl+N"):
            self.assertEqual(row.count(key), 1)

    async def test_the_keys_are_hotkeys_and_the_boxes_are_not(self):
        tui = await self.output_tui()

        fragments = tui._search_line_text()

        self.assertEqual(
            [text for style, text in fragments if style == "class:hotkey"],
            ["F2", "F3", "F4", "F5"],
        )
        self.assertTrue(
            any(
                "[ ] case" in text
                for style, text in fragments
                if style != "class:hotkey"
            )
        )

    async def output_screen(self, chunks=()):
        """Every row of the output view as it is drawn, with no gaps."""
        settings = make_settings(self.tmp)
        history = self.history_with(settings, "ABC-DEV-UAT", "SELECT Id")
        with create_pipe_input() as pipe_input:
            tui = Tui(
                settings,
                history,
                runner_factory=self.factory(lambda: FakeRunner(lines=[self.RECORDS])),
                input=pipe_input,
                output=DummyOutput(),
            )
            task = asyncio.create_task(tui.app.run_async())
            try:
                for chunk in [ENTER, ENTER, CTRL_ENTER, *chunks]:
                    pipe_input.send_text(chunk)
                    await asyncio.sleep(PAUSE)
                await asyncio.sleep(PAUSE)
                screen = tui.app.renderer.last_rendered_screen
                rows = screen.data_buffer
                lines = [
                    "".join(rows[y][x].char for x in sorted(rows[y]))
                    for y in range(screen.height)
                ]
            finally:
                if tui.app.future is not None and not tui.app.future.done():
                    tui.app.exit()
                await task
        return lines

    async def test_the_option_row_sits_above_the_hint_line(self):
        for chunks in ((), (F5,)):
            lines = await self.output_screen(chunks)
            flags_at = next(
                index for index, line in enumerate(lines) if "[ ] case" in line
            )
            hint_at = next(
                index for index, line in enumerate(lines) if "F8 next" in line
            )

            self.assertIn("F2 [ ] case", lines[flags_at])
            self.assertLess(flags_at, hint_at)

    async def test_the_hint_line_does_not_repeat_the_option_keys(self):
        tui = await self.output_tui()

        hint = row_text(tui._output_hint_text())

        for word in ("case", "regex", "hide", "table"):
            self.assertNotIn(word, hint)
        for key in (
            "F8 next",
            "Shift+F8 previous",
            "Ctrl+S save",
            "Ctrl+X stop",
            "Esc back",
        ):
            self.assertIn(key, hint)

        tui = await self.output_tui([F5, F5])

        hint = row_text(tui._output_hint_text())

        self.assertNotIn("all columns", hint)
        for key in (
            "Enter cell",
            "F8 next",
            "Shift+F8 previous",
            "Ctrl+S save",
            "Ctrl+X stop",
            "Ctrl+Left/Right width",
            "Ctrl+0/F9 auto",
            "F10 true/false",
            "F1 sort",
            "F12 clear filters",
            "Esc back",
        ):
            self.assertIn(key, hint)

    async def test_the_tail_is_appended_whole(self):
        tui = await self.output_tui()
        tui._quit_armed = True

        row = row_text(tui._search_line_text())

        self.assertTrue(row.endswith("   Ctrl+C again to quit"))
        self.assertNotIn("...", row)

class EditorCompletionTest(TuiTestCase):
    """The names the editor offers while a query is typed."""

    def cached_settings(self, fields=True, objects=True):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        if fields:
            cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        if objects:
            cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()
        return settings

    def offered(self, tui):
        """The names in the list, or none when it is closed."""
        state = tui.editor.buffer.complete_state
        return [] if state is None else [item.text for item in state.completions]

    async def test_a_field_name_is_offered(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertIn("Name", self.offered(tui))

    async def test_a_table_name_is_offered(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT Id FROM Acco"], settings=settings)

        self.assertIn("Account", self.offered(tui))

    async def test_a_keyword_is_offered_with_nothing_cached(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "sel"], settings=settings)

        self.assertIn("SELECT", self.offered(tui))

    async def test_no_field_is_offered_when_the_schema_is_not_cached(self):
        settings = self.cached_settings(fields=False)

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertNotIn("Name", self.offered(tui))

    async def test_typing_starts_no_tool(self):
        settings = self.cached_settings()

        await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertEqual(self.runners, [])

    async def test_an_empty_word_offers_nothing(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT "], settings=settings)

        self.assertEqual(self.offered(tui), [])

    async def test_a_word_inside_a_quoted_string_offers_nothing(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Name = 'Nam"], settings=settings
        )

        self.assertEqual(self.offered(tui), [])

    async def test_only_the_editor_completes(self):
        settings = self.cached_settings()

        tui = await self.drive(["ABC"], settings=settings)

        self.assertIsNone(tui.login_filter.buffer.complete_state)

    def marked(self, tui):
        """Where the mark sits in the list, or None when nothing is marked."""
        state = tui.editor.buffer.complete_state
        return None if state is None else state.complete_index

    async def test_down_marks_the_first_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", DOWN], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Name")
        self.assertEqual(self.marked(tui), 0)

    async def test_up_marks_the_last_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", UP], settings=settings
        )

        self.assertGreater(len(self.offered(tui)), 1)
        self.assertEqual(self.marked(tui), len(self.offered(tui)) - 1)

    async def test_enter_takes_the_marked_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", DOWN, ENTER],
            settings=settings,
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Name")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_tab_takes_the_marked_name(self):
        settings = self.cached_settings()

        first = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c"], settings=settings
        )
        name = self.offered(first)[0]
        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", DOWN, TAB], settings=settings
        )

        self.assertEqual(tui.editor.text, f"SELECT Id FROM Account WHERE {name}")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_tab_marks_the_first_name_when_none_is_marked(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", TAB], settings=settings
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_tab_opens_the_list_when_it_is_closed(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", LEFT, TAB],
            settings=settings,
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_the_list_stays_shut_after_a_name_is_taken(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Acco", DOWN, ENTER], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_the_next_keystroke_brings_the_list_back(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Acco", DOWN, ENTER, " Re"], settings=settings
        )

        self.assertIn("Region__c", self.offered(tui))

    async def test_esc_closes_the_list_and_keeps_the_editor(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", ESCAPE], settings=settings
        )

        self.assertIsNone(tui.editor.buffer.complete_state)
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_esc_leaves_the_editor_when_no_list_is_open(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT ", ESCAPE], settings=settings)

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_enter_with_nothing_marked_makes_a_new_line(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", ENTER], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Nam\n")

    async def test_up_moves_a_line_when_no_list_is_open(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "zzz", ENTER, "zzz", UP], settings=settings)

        self.assertEqual(tui.editor.text, "zzz\nzzz")
        self.assertEqual(tui.editor.buffer.cursor_position, 3)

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
    async def test_ctrl_space_with_no_word_offers_the_tables(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT id, name from ", CTRL_SPACE], settings=settings
        )

        self.assertIn("Account", self.offered(tui))


class EditorHighlightTest(TuiTestCase):
    """The colours of the SOQL box."""

    async def test_the_editor_carries_the_soql_lexer(self):
        tui = await self.drive([ENTER, "SELECT"], settings=make_settings(self.tmp))

        self.assertIsInstance(tui.editor.lexer, SoqlLexer)

    async def test_a_typed_query_comes_back_coloured(self):
        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Name = 'x' LIMIT 1"],
            settings=make_settings(self.tmp),
        )

        pieces = tui.editor.lexer.lex_document(tui.editor.buffer.document)(0)

        self.assertEqual([style for style, _text in pieces].count(KEYWORD_STYLE), 4)
        self.assertIn((STRING_STYLE, "'x'"), pieces)
        self.assertIn((NUMBER_STYLE, "1"), pieces)

    def test_the_colours_are_in_the_style(self):
        rules = dict(STYLE.style_rules)

        self.assertEqual(rules["soql.keyword"], "ansicyan bold")
        self.assertEqual(rules["soql.string"], "ansigreen")
        self.assertEqual(rules["soql.number"], "ansiyellow")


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

    def offered(self, tui):
        """The names in the list, or none when it is closed."""
        state = tui.editor.buffer.complete_state
        return [] if state is None else [item.text for item in state.completions]

    def marked(self, tui):
        """The place of the marked name, or None when none is marked."""
        state = tui.editor.buffer.complete_state
        return None if state is None else state.complete_index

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
