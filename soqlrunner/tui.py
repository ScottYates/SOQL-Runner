"""The terminal user interface: three boxes on one screen, and the output view.

The rules that can be wrong live in other modules. This one draws, keeps the
focus where the user left it, and turns keys into calls on those modules.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from prompt_toolkit.application import Application
from prompt_toolkit.buffer import CompletionState
from prompt_toolkit.clipboard import ClipboardData
from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.filters import Condition
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import HSplit, Layout, Window
from prompt_toolkit.layout.containers import (
    ConditionalContainer,
    Float,
    FloatContainer,
    VSplit,
)
from prompt_toolkit.layout.controls import FormattedTextControl, UIContent, UIControl
from prompt_toolkit.layout.dimension import Dimension
from prompt_toolkit.layout.menus import CompletionsMenu
from prompt_toolkit.mouse_events import MouseButton, MouseEventType, MouseModifier
from prompt_toolkit.styles import Style
from prompt_toolkit.utils import get_cwidth
from prompt_toolkit.widgets import TextArea

from .cache import ResultCache, age_note, default_cache_path
from .complete import SchemaCompleter
from .console_input import (
    console_mouse_input,
    create_key_input,
    mouse_aware,
    windows_mouse,
)
from .desktop import copy_text, open_folder
from .editing import move_word, move_wrapped_line
from .fuzzy import FuzzyMatch, fuzzy_filter, fuzzy_ranks
from .highlight import SoqlLexer
from .history import History
from .objects import COLUMNS as OBJECT_COLUMNS, Object, object_table, parse_objects
from .outputview import OutputView
from . import sqlserver
from .sqltypes import has_prefix, prefixed_name, quote_identifier, split_table_name
from .tablegrid import EMPTY_CELL, TableGrid, describe_sort
from .celltext import (
    NON_ASCII,
    SPACE,
    describe_char,
    line_spans,
    marked_line,
    wrap_value,
)
from .runner import ScriptRunner
from .schema import Field, parse_schema
from .scriptdef import build_argv, build_objects_argv, build_schema_argv, describe_command
from .settings import ObjectsEntry, SchemaEntry, ScriptEntry, Settings, SqlServerEntry
from .soql import (
    add_fields,
    field_names,
    remove_fields,
    set_table,
    table_name,
    table_problem,
)

# The rows a main view spends outside the two lists when nothing says
# otherwise: the title line, the status line and the hint line.
FIXED_ROWS = 3
# The editor box needs its top and bottom lines and three lines of text.
EDITOR_BOX_ROWS = 5
# A box asks for every row it is offered. prompt_toolkit grows a container only
# as far as its children's preferred size in the render it makes while the
# application is closing, so a box that states only a minimum is drawn short
# in that last frame and records the wrong height.
ANY_ROWS = 10**6
# A box in the row is its top line, its filter line, one line of the list and
# its bottom line.
ROW_BOX_ROWS = 4
# A lone Esc is a prefix of the Ctrl+Enter sequence, so it waits this long
# before it is treated as Esc. The two keys of Ctrl+Enter arrive together.
KEY_TIMEOUT = 0.05
POLL_SECONDS = 0.05
# The frames the working indicator turns through while data is being pulled.
WORKING_FRAMES = "|/-\\"
# How long one frame of the working indicator stays on screen.
WORKING_FRAME_SECONDS = 0.15
# How long one Ctrl+C keeps the quit armed, unless another key comes first.
QUIT_ARM_SECONDS = 3
STOP_WAIT_SECONDS = 5
# The first entry of the table list: it starts a new table instead of
# choosing one that is already there.
NEW_TABLE = "+ create a new table"
# The columns the fields picker can filter on, in the order they are drawn.
FIELDS_COLUMNS = ("API Name", "Type", "Label")


def _field_values(field: Field) -> tuple[str, str, str]:
    """The values of a field, in the order FIELDS_COLUMNS names them."""
    return (field.api_name, field.type, field.label)

STYLE = Style.from_dict(
    {
        "title": "bold",
        "label": "dim",
        "idle": "dim",
        "hint": "dim",
        "hotkey": "ansicyan bold",
        "status.warn": "ansiyellow",
        "border.login": "ansicyan",
        "border.login.focus": "ansicyan bold",
        "border.history": "ansimagenta",
        "border.history.focus": "ansimagenta bold",
        "border.editor": "ansigreen",
        "border.editor.focus": "ansigreen bold",
        "border.output": "ansiyellow",
        "border.output.focus": "ansiyellow bold",
        "border.fields": "ansiblue",
        "border.fields.focus": "ansiblue bold",
        "border.objects": "ansiwhite",
        "border.objects.focus": "ansiwhite bold",
        "border.error": "ansiyellow",
        "match.login": "ansicyan bold",
        "match.sql": "ansicyan bold",
        "match.history": "ansimagenta bold",
        "match.editor": "ansigreen bold",
        "soql.keyword": "ansicyan bold",
        "soql.string": "ansigreen",
        "soql.number": "ansiyellow",
        "completion-menu": "bg:#1c1c1c #d0d0d0",
        "completion-menu.completion.current": "bg:#005f87 #ffffff",
        "completion-menu.meta.completion": "bg:#1c1c1c #808080",
        "completion-menu.meta.completion.current": "bg:#005f87 #d0d0d0",
        "row.selected": "reverse",
        "row.dimmed": "fg:#767676",
        "cell.selected": "reverse",
        "cell.space": "bg:#3c3c3c",
        "cell.marked": "bg:#3c3c3c",
        "cell.nonascii": "bg:#6b4f1d",
        "table.header": "bold",
        "field.required": "bold",
        "field.present": "dim",
    }
)

# The most rows a hint may take; a longer one has its last line cut short.
HINT_ROWS = 3

# The most rows the completion list of the editor may show.
COMPLETION_ROWS = 8

# How long the box must sit unchanged before a list it lacks is fetched.
FETCH_PAUSE = 1.0
# How often the box is looked at for a list it lacks.
WATCH_SECONDS = 0.5


class SlicedLines(UIControl):
    """Draws the rows a callable builds for the height and width it is given.

    A pane whose owner wants to know about clicks is handed `on_click`, which
    is called with the pane column and line of the press and whether Ctrl was
    held.
    """

    def __init__(
        self,
        rows: Callable[[int, int], list[StyleAndTextTuples]],
        on_click: Callable[[int, int, bool], None] | None = None,
    ) -> None:
        self._rows = rows
        self._on_click = on_click

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(height, width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )

    def mouse_handler(self, mouse_event):
        """A press of the left button, when the owner wants to know about it."""
        if self._on_click is None:
            return NotImplemented
        if mouse_event.event_type != MouseEventType.MOUSE_DOWN:
            return NotImplemented
        if mouse_event.button != MouseButton.LEFT:
            return NotImplemented
        self._on_click(
            mouse_event.position.x,
            mouse_event.position.y,
            MouseModifier.CONTROL in mouse_event.modifiers,
        )
        return None


class HintLines(UIControl):
    """Draws a hint wrapped to the width it is given.

    The rows the hint needs are asked for by the window, so a hint that does
    not fit on one line takes the rows it needs, up to HINT_ROWS. A hint
    whose fragments carry more than one style keeps each part's style; a hint
    of one style is drawn in that style, the way it always was.
    """

    def __init__(self, hint: Callable[[], StyleAndTextTuples]) -> None:
        self._hint = hint

    def _rows(self, width: int) -> list[StyleAndTextTuples]:
        fragments = self._hint()
        if len({style for style, _text in fragments}) > 1:
            return _wrap_hint_fragments(fragments, width)
        style = fragments[0][0] if fragments else "class:hint"
        text = "".join(part for _style, part in fragments)
        return [[(style, line)] for line in _wrap_hint(text, width)]

    def preferred_height(
        self,
        width: int,
        max_available_height: int,
        wrap_lines: bool,
        get_line_prefix,
    ) -> int:
        return len(self._rows(width))

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )


class StatusLines(UIControl):
    """Draws a status row wrapped to the width it is given.

    The row takes the rows it needs, up to HINT_ROWS, and no word is cut short
    before that.
    """

    def __init__(self, row: Callable[[], StyleAndTextTuples]) -> None:
        self._row = row

    def _rows(self, width: int) -> list[StyleAndTextTuples]:
        return _wrap_status_fragments(self._row(), width)

    def preferred_height(
        self,
        width: int,
        max_available_height: int,
        wrap_lines: bool,
        get_line_prefix,
    ) -> int:
        return len(self._rows(width))

    def create_content(self, width: int, height: int) -> UIContent:
        rows = self._rows(width)
        return UIContent(
            get_line=lambda index: rows[index] if index < len(rows) else [],
            line_count=len(rows),
            show_cursor=False,
        )


class LegendLines(UIControl):
    """Draws a row of fragments exactly as they were written, cut to the width.

    A legend carries swatches - a space drawn with a background of its own -
    and the wrapping a status row gets re-flows every space and would paint the
    gaps with the swatch's style, so this one keeps what it is given.
    """

    def __init__(self, row: Callable[[], StyleAndTextTuples]) -> None:
        self._row = row

    def preferred_height(
        self,
        width: int,
        max_available_height: int,
        wrap_lines: bool,
        get_line_prefix,
    ) -> int:
        return 1

    def create_content(self, width: int, height: int) -> UIContent:
        line = _clip_fragments(self._row(), width)
        return UIContent(
            get_line=lambda index: line if index == 0 else [],
            line_count=1,
            show_cursor=False,
        )


def _every_row(dimension: Dimension) -> Dimension:
    """The same dimension, preferring every row it is offered."""
    return Dimension(
        min=dimension.min,
        max=dimension.max,
        weight=dimension.weight,
        preferred=ANY_ROWS,
    )


class _Stack(HSplit):
    """A stack of rows that prefers every row it is offered."""

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        return _every_row(super().preferred_height(width, max_available_height))


class _Row(VSplit):
    """The same for the rails and the body inside a box."""

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        return _every_row(super().preferred_height(width, max_available_height))


class OneThirdRow(VSplit):
    """The row of two boxes: one third of the height, never the editor's rows.

    prompt_toolkit hands out every child's minimum first and only then shares
    what is left by weight, so a weight of one against two is not a third. An
    exact height is.

    The rows the rest of the view spends are asked for rather than assumed,
    because the status line and the hint line take the rows their text needs.
    """

    def __init__(
        self,
        children: list,
        fixed_rows: Callable[[int], int] | None = None,
    ) -> None:
        super().__init__(children)
        self._fixed_rows = (
            fixed_rows if fixed_rows is not None else (lambda width: FIXED_ROWS)
        )

    def preferred_height(self, width: int, max_available_height: int) -> Dimension:
        room = max_available_height - self._fixed_rows(width)
        if room < ROW_BOX_ROWS + EDITOR_BOX_ROWS:
            # Too short for both boxes to be drawn: the editor keeps its rows
            # and the row takes what is left, which is what it has always done.
            rows = max(room - EDITOR_BOX_ROWS, 0)
            return Dimension(max=rows, weight=2, preferred=rows)
        rows = max(room // 3, ROW_BOX_ROWS)
        rows = min(rows, room - EDITOR_BOX_ROWS)
        return Dimension(min=rows, max=rows)


class BoxedArea:
    """An area in a box: a top line carrying its name, two rails, a bottom line.

    The classes are chosen when the area is drawn, so the border follows the
    focus and nothing has to be kept in step by hand. A box may also carry a
    right-hand label on its top line; it is asked how much room it has and is
    dropped when there is none.
    """

    def __init__(
        self, body, name, area, focused=None, right=None, width=None, height=None
    ) -> None:
        self._name = name
        self._area = area
        self._can_focus = focused is not None
        self._focused = focused if focused is not None else (lambda: False)
        self._right = right
        # The size the box was last drawn at, known only when it is drawn.
        self.width = 1
        self.height = 1
        self.container = _Stack(
            [
                Window(
                    SlicedLines(lambda height, width: [self.top_line(width)]),
                    height=1,
                ),
                _Row(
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
            ],
            width=width,
            height=height,
        )

    def __pt_container__(self):
        return self.container

    def name(self) -> str:
        return self._name()

    def border_class(self) -> str:
        """The class the border is drawn in.

        A box that can take the focus is dim while another one holds it, and
        keeps its own colour and its bold border while it has the focus. A box
        that never takes the focus — the output, the cell and the problem
        screen — keeps its colour, because there is nothing to tell it apart
        from.
        """
        if self._focused():
            return f"class:border.{self._area}.focus"
        if not self._can_focus:
            return f"class:border.{self._area}"
        return "class:idle"

    def top_line(self, width: int) -> StyleAndTextTuples:
        self.width = width
        border = self.border_class()
        if self._focused():
            label = f" ▶ {self.name()} "
        else:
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
        # The rails sit between the top and bottom lines, so the box is two
        # rows taller than they are.
        self.height = height + 2
        return [[(self.border_class(), "│")] for _ in range(height)]


def _scope_prompt(names: list[str]) -> str:
    """How a prompt names the columns a filter matches."""
    if len(names) == 1:
        return names[0]
    if len(names) <= 3:
        return ", ".join(names)
    return f"{len(names)} columns"


def _clip(text: str, width: int) -> str:
    """A row no wider than the pane, with an ellipsis when it was cut."""
    if width <= 3 or len(text) <= width:
        return text
    return text[: width - 3] + "..."


def _clip_fragments(
    fragments: StyleAndTextTuples, width: int
) -> StyleAndTextTuples:
    """A row of styled fragments no wider than the pane, cut with an ellipsis."""
    total = sum(get_cwidth(text) for _style, text in fragments)
    if total <= width:
        return list(fragments)
    ellipsis = "..." if width > 3 else ""
    room = max(width - len(ellipsis), 0)
    kept: StyleAndTextTuples = []
    used = 0
    for style, text in fragments:
        if used >= room:
            break
        size = get_cwidth(text)
        if used + size <= room:
            kept.append((style, text))
            used += size
            continue
        piece = ""
        for character in text:
            character_width = get_cwidth(character)
            if used + character_width > room:
                break
            piece += character
            used += character_width
        if piece:
            kept.append((style, piece))
        break
    if ellipsis:
        kept.append((kept[-1][0] if kept else "", ellipsis))
    return kept


def _wrap_hint(text: str, width: int) -> list[str]:
    """A hint broken into lines of at most width columns, at most HINT_ROWS.

    The parts are the ones the three spaces between them mark out, so a key
    and what it does stay together. Every line starts with a space, the way
    the one line did. A hint that needs more lines than that has its last
    line cut short with an ellipsis.
    """
    parts = text.strip().split("   ")
    lines: list[str] = []
    current: list[str] = []
    for part in parts:
        if current and get_cwidth(" " + "   ".join([*current, part])) > width:
            lines.append(" " + "   ".join(current))
            current = [part]
        else:
            current.append(part)
    if current:
        lines.append(" " + "   ".join(current))
    if len(lines) > HINT_ROWS:
        rest = "   ".join(line.strip() for line in lines[HINT_ROWS - 1 :])
        lines = [*lines[: HINT_ROWS - 1], _clip(" " + rest, width)]
    return [_clip(line, width) for line in lines]


def _hint_cells(fragments: StyleAndTextTuples) -> list[tuple[str, str]]:
    """The characters of a hint, each with the style it was drawn in."""
    return [(style, character) for style, text in fragments for character in text]


def _hint_text(cells: list[tuple[str, str]]) -> str:
    """The words of the cells, without their styles."""
    return "".join(character for _style, character in cells)


def _hint_fragments(cells: list[tuple[str, str]]) -> StyleAndTextTuples:
    """The cells as fragments, neighbouring characters of a style joined."""
    fragments: StyleAndTextTuples = []
    for style, character in cells:
        if fragments and fragments[-1][0] == style:
            fragments[-1] = (style, fragments[-1][1] + character)
        else:
            fragments.append((style, character))
    return fragments


def _hint_row(parts: list[list[tuple[str, str]]], base: str) -> list[tuple[str, str]]:
    """The cells of one line: a space, then the parts three spaces apart."""
    cells = [(base, " ")]
    for number, part in enumerate(parts):
        if number:
            cells.extend([(base, " ")] * 3)
        cells.extend(part)
    return cells


def _strip_cells(cells: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The cells without the whitespace at either end."""
    start = 0
    end = len(cells)
    while start < end and cells[start][1].isspace():
        start += 1
    while end > start and cells[end - 1][1].isspace():
        end -= 1
    return cells[start:end]


def _wrap_hint_fragments(
    fragments: StyleAndTextTuples, width: int
) -> list[StyleAndTextTuples]:
    """A hint of styled parts broken into lines, as _wrap_hint breaks words.

    The parts are the ones the three spaces between them mark out, every line
    starts with a space, and a hint that needs more lines than HINT_ROWS has
    its last line cut short with an ellipsis. Each part keeps its own styles;
    the space a line starts with and the three spaces between parts take the
    style of the hint's first fragment.
    """
    base = fragments[0][0] if fragments else "class:hint"
    text = "".join(part for _style, part in fragments)
    lead = len(text) - len(text.lstrip())
    cells = _hint_cells(fragments)[lead : lead + len(text.strip())]
    words = _hint_text(cells)
    parts: list[list[tuple[str, str]]] = []
    index = 0
    while True:
        cut = words.find("   ", index)
        if cut == -1:
            parts.append(cells[index:])
            break
        parts.append(cells[index:cut])
        index = cut + 3
    lines: list[list[tuple[str, str]]] = []
    current: list[list[tuple[str, str]]] = []
    for part in parts:
        joined = "   ".join(_hint_text(each) for each in [*current, part])
        if current and get_cwidth(" " + joined) > width:
            lines.append(_hint_row(current, base))
            current = [part]
        else:
            current.append(part)
    if current:
        lines.append(_hint_row(current, base))
    if len(lines) > HINT_ROWS:
        rest = [_strip_cells(line) for line in lines[HINT_ROWS - 1 :]]
        lines = [*lines[: HINT_ROWS - 1], _hint_row(rest, base)]
    return [_clip_fragments(_hint_fragments(line), width) for line in lines]


def _status_parts(fragments: StyleAndTextTuples) -> list[list[tuple[str, str]]]:
    """The parts of a status row: the ones the three spaces between them mark out."""
    text = "".join(part for _style, part in fragments)
    lead = len(text) - len(text.lstrip())
    cells = _hint_cells(fragments)[lead : lead + len(text.strip())]
    words = _hint_text(cells)
    parts: list[list[tuple[str, str]]] = []
    index = 0
    while True:
        cut = words.find("   ", index)
        if cut == -1:
            parts.append(cells[index:])
            break
        parts.append(cells[index:cut])
        index = cut + 3
    return parts


def _status_words(part: list[tuple[str, str]]) -> list[list[tuple[str, str]]]:
    """The words of a part, every character keeping the style it was drawn in."""
    words: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    for style, character in part:
        if character == " ":
            if current:
                words.append(current)
                current = []
            continue
        current.append((style, character))
    if current:
        words.append(current)
    return words


def _cells_width(cells: list[tuple[str, str]]) -> int:
    """The columns the cells take."""
    return get_cwidth(_hint_text(cells))


def _wrap_status_fragments(
    fragments: StyleAndTextTuples, width: int
) -> list[StyleAndTextTuples]:
    """A status row broken into lines, every word kept.

    The parts are the ones the three spaces between them mark out, as they are
    for a hint, and a part that fits a row of its own is kept whole. A part too
    long for the row is broken at its spaces across rows, so no word is cut
    short. A row that needs more lines than HINT_ROWS has its last line cut
    with an ellipsis. Every line starts with a space, and the styles are the
    ones the text was written with.
    """
    base = fragments[0][0] if fragments else ""
    lines: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = [(base, " ")]
    used = 1

    def newline() -> None:
        nonlocal current, used
        lines.append(current)
        current = [(base, " ")]
        used = 1

    for part in _status_parts(fragments):
        words = _status_words(part)
        if not words:
            continue
        whole = sum(_cells_width(word) for word in words) + len(words) - 1
        if used > 1 and used + 3 + whole > width and 1 + whole <= width:
            newline()
        for position, word in enumerate(words):
            gap = 0 if used == 1 else (3 if position == 0 else 1)
            if used > 1 and used + gap + _cells_width(word) > width:
                newline()
                gap = 0
            if gap:
                current.extend([(base, " ")] * gap)
                used += gap
            current.extend(word)
            used += _cells_width(word)
    if used > 1 or not lines:
        lines.append(current)
    if len(lines) > HINT_ROWS:
        rest = [_strip_cells(line) for line in lines[HINT_ROWS - 1 :]]
        joined = [(base, " ")]
        for number, line in enumerate(rest):
            if number:
                joined.extend([(base, " ")] * 3)
            joined.extend(line)
        lines = [*lines[: HINT_ROWS - 1], joined]
    return [_clip_fragments(_hint_fragments(line), width) for line in lines]

def _hotkey_fragments(text: str, style: str = "class:hint") -> StyleAndTextTuples:
    """The text as fragments, every key written in braces in class:hotkey.

    A key is marked where it is read: {Ctrl+S} save. The braces never reach
    the screen, so the words drawn are the words written without them. A brace
    with no partner is drawn as itself, and text written without braces keeps
    the one style it was given.
    """
    fragments: StyleAndTextTuples = []
    rest = text
    while "{" in rest:
        start = rest.index("{")
        end = rest.find("}", start)
        if end == -1:
            break
        if start:
            fragments.append((style, rest[:start]))
        fragments.append(("class:hotkey", rest[start + 1 : end]))
        rest = rest[end + 1 :]
    if rest:
        fragments.append((style, rest))
    return fragments


def _working_frame(at: float) -> str:
    """The frame of the working indicator at a moment of the clock."""
    return WORKING_FRAMES[int(at / WORKING_FRAME_SECONDS) % len(WORKING_FRAMES)]


def _indent_fragments(
    fragments: StyleAndTextTuples, text: str
) -> StyleAndTextTuples:
    """The fragments with text put in front of the first one."""
    if not fragments:
        return [("", text)]
    style, first = fragments[0]
    return [(style, text + first), *fragments[1:]]


def _reveal(count: int, index: int, top: int, height: int) -> int:
    """The first row to draw so the bar is visible, moving the window only at the edges."""
    most = max(count - height, 0)
    top = min(max(top, 0), most)
    if index < top:
        top = index
    elif index >= top + height:
        top = index - height + 1
    return min(max(top, 0), most)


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
        sql_factory: Callable[[SqlServerEntry], object] | None = None,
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
        self._login_top = 0
        self._login_height = 1
        self._history_top = 0
        self._history_height = 1
        self._message = startup_message
        # The query the history preview last wrote into the editor, or None
        # when the editor holds text that is the user's own.
        self._preview: str | None = None
        # The text an accepted name left behind. The list stays shut for it
        # until the next keystroke changes it.
        self._completion_held = ""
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
        # The editor text and the place of its cursor, kept while the history
        # box is browsed so that leaving the box without picking a query puts
        # them back. None when there is nothing to put back.
        self._browsing: tuple[str, int] | None = None
        self._status = ""
        self._last_result = ""
        # How the last run ended, for the output box alone.
        self._last_exit = ""
        self._output_view = OutputView()
        # The column widths set by hand for the current login, by column name.
        # The output view is handed the mapping itself, so a width changed in
        # the table is already here when the application quits.
        self._column_widths: dict[str, int] = {}
        self._output_view.widths = self._column_widths
        # True while Ctrl+S is waiting for R, T, S or Esc.
        self._save_offer = False
        # The cell dialog: the whole value of the cell under the bar.
        self._cell_title = ""
        self._cell_value = ""
        self._cell_top = 0
        self._cell_height = 1
        # The place in the value the cursor sits on, the width the pane was
        # last drawn at, and whether the cell holds nothing at all.
        self._cell_index = 0
        self._cell_width = 80
        self._cell_empty = False

        # Sending the table to SQL Server. The state is one of idle, server,
        # loading, tables, name, verify, mode, sending or failed.
        self._sql_state = "idle"
        self._sql_factory = (
            sql_factory if sql_factory is not None else sqlserver.connect
        )
        self._sql_entry: SqlServerEntry | None = None
        self._sql_table: tuple[str, str] | None = None
        self._sql_create = False
        self._sql_recreate = False
        self._sql_items: list[str] = []
        self._sql_by_text: dict[str, tuple] = {}
        self._sql_matches: list[FuzzyMatch] = []
        self._sql_index = 0
        self._sql_top = 0
        self._sql_height = 1
        self._sql_note = ""
        self._sql_message = ""
        self._sql_progress = ""

        # The schema tool and the field picker. The state is one of idle,
        # loading, ready or failed; a failed request is never cached, so F7
        # tries again.
        self._schema_runner: ScriptRunner | None = None
        self._schema_stop_thread: threading.Thread | None = None
        self._schema_lines: list[str] = []
        self._schema_fields: tuple[Field, ...] = ()
        self._schema_state = "idle"
        self._schema_note = ""
        self._schema_table = ""
        self._schema_key: tuple[str, str] | None = None
        self._schema_ticks: set[str] = set()
        # The fields in the query that Space has marked for removal.
        self._schema_removed: set[str] = set()
        self._schema_present: set[str] = set()
        # The fields the filter leaves, in the order it ranks them, and the
        # column the cursor is on: the filter matches that column alone.
        self._schema_shown: list[Field] = []
        self._schema_column = 0
        self._schema_all_columns = False
        self._schema_index = 0
        self._schema_top = 0
        # How many rows the pane holds, known only once it has been drawn.
        self._schema_height = 1
        self._schema_message = ""

        # The objects tool and the objects picker. The state is one of idle,
        # loading, ready or failed; a failed request is never cached, so F8
        # tries again.
        self._objects_runner: ScriptRunner | None = None
        self._objects_stop_thread: threading.Thread | None = None
        self._objects_lines: list[str] = []
        self._objects_items: tuple[Object, ...] = ()
        self._objects_state = "idle"
        self._objects_note = ""
        self._objects_login: str | None = None
        # The objects the filter leaves, in the order it ranks them, and the
        # column the bar is on.
        self._objects_shown: list[Object] = []
        self._objects_column = 0
        self._objects_all_columns = False
        # The columns the filter matches besides the bar's, and the column the
        # run of marked columns is measured from.
        self._objects_marked: set[int] = set()
        self._objects_anchor = 0
        self._objects_index = 0
        self._objects_top = 0
        self._objects_height = 1
        self._objects_message = ""
        # The table the list is drawn with; None while the request is loading
        # or has failed.
        self._objects_grid: TableGrid | None = None
        # The sort of the objects table, by column name. Every grid built here
        # is handed it, so a rebuild keeps it.
        self._objects_sort_column: str | None = None
        self._objects_sort_descending = False
        # The results the tools returned, kept for a day in a file beside the
        # config; it replaces the dictionaries that held them for the session.
        self._cache = ResultCache(default_cache_path(settings.config_path))
        self._cache.load()

        self.login_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
        self.history_filter = TextArea(
            multiline=False, prompt=[("class:label", " filter ")]
        )
        self.editor = TextArea(
            multiline=True,
            wrap_lines=True,
            height=Dimension(min=3, weight=6),
            lexer=SoqlLexer(),
            completer=SchemaCompleter(self._completion_sources),
        )
        self.search_field = TextArea(multiline=False, prompt=self._search_prompt)
        self.fields_filter = TextArea(
            multiline=False, prompt=self._fields_filter_prompt
        )
        self.objects_filter = TextArea(
            multiline=False, prompt=self._objects_filter_prompt
        )
        self.sql_filter = TextArea(
            multiline=False, prompt=self._sql_filter_prompt
        )
        self.sql_name = TextArea(
            multiline=False, prompt=[("class:label", " table ")]
        )

        self.login_filter.buffer.on_text_changed += self._on_login_filter_changed
        self.history_filter.buffer.on_text_changed += self._on_history_filter_changed
        self.editor.buffer.on_text_changed += self._on_editor_changed
        self.search_field.buffer.on_text_changed += self._on_search_changed
        self.fields_filter.buffer.on_text_changed += self._on_fields_filter_changed
        self.objects_filter.buffer.on_text_changed += self._on_objects_filter_changed
        self.sql_filter.buffer.on_text_changed += self._on_sql_filter_changed

        self.login_box = BoxedArea(
            HSplit(
                [
                    self.login_filter,
                    Window(
                        SlicedLines(self._login_rows),
                        height=Dimension(min=1, preferred=ANY_ROWS),
                    ),
                ]
            ),
            lambda: "Login",
            "login",
            lambda: self._has_focus(self.login_filter),
            width=Dimension(weight=1),
        )
        self.history_box = BoxedArea(
            HSplit(
                [
                    self.history_filter,
                    Window(
                        SlicedLines(self._history_rows),
                        height=Dimension(min=1, preferred=ANY_ROWS),
                    ),
                ]
            ),
            self._history_name,
            "history",
            lambda: self._has_focus(self.history_filter),
            width=Dimension(weight=2),
        )
        self.editor_box = BoxedArea(
            self.editor,
            lambda: "SOQL",
            "editor",
            lambda: self._has_focus(self.editor),
            height=Dimension(weight=1),
        )
        self._output_pane = SlicedLines(self._output_rows, on_click=self._output_click)
        self.output_box = BoxedArea(
            Window(self._output_pane),
            self._output_name,
            "output",
            right=self._output_position,
        )
        self.fields_box = BoxedArea(
            Window(SlicedLines(self._fields_rows)),
            self._fields_name,
            "fields",
            lambda: self._has_focus(self.fields_filter),
        )
        self.cell_box = BoxedArea(
            Window(SlicedLines(self._cell_rows)),
            self._cell_name,
            "output",
        )
        self._objects_pane = SlicedLines(
            self._objects_rows, on_click=self._objects_click
        )
        self.objects_box = BoxedArea(
            Window(self._objects_pane),
            self._objects_name,
            "objects",
            lambda: self._has_focus(self.objects_filter),
        )
        self.sql_box = BoxedArea(
            Window(SlicedLines(self._sql_rows)),
            self._sql_title,
            "sql",
            lambda: self._has_focus(self.sql_filter) or self._has_focus(self.sql_name),
        )

        main = HSplit(
            [
                Window(FormattedTextControl(self._title_text), height=1),
                OneThirdRow(
                    [self.login_box, self.history_box],
                    fixed_rows=self._main_strip_rows,
                ),
                self.editor_box,
                Window(
                    StatusLines(self._status_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        output_view = HSplit(
            [
                self.output_box,
                self.search_field,
                Window(
                    StatusLines(self._search_line_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._output_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        fields_view = HSplit(
            [
                self.fields_box,
                self.fields_filter,
                Window(
                    StatusLines(self._fields_status_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._fields_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        cell_view = HSplit(
            [
                self.cell_box,
                Window(
                    StatusLines(self._cell_inspect_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    LegendLines(self._cell_legend_text),
                    height=1,
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._cell_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        objects_view = HSplit(
            [
                self.objects_box,
                self.objects_filter,
                Window(
                    StatusLines(self._objects_status_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._objects_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        sql_view = HSplit(
            [
                self.sql_box,
                self.sql_filter,
                ConditionalContainer(
                    self.sql_name, filter=Condition(lambda: self._sql_state == "name")
                ),
                Window(
                    StatusLines(self._sql_status_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
                Window(
                    HintLines(self._sql_hint_text),
                    height=Dimension(min=1, max=HINT_ROWS),
                    dont_extend_height=True,
                ),
            ]
        )
        root = HSplit(
            [
                ConditionalContainer(main, filter=Condition(lambda: self._view == "main")),
                ConditionalContainer(
                    output_view, filter=Condition(lambda: self._view == "output")
                ),
                ConditionalContainer(
                    fields_view, filter=Condition(lambda: self._view == "fields")
                ),
                ConditionalContainer(
                    cell_view, filter=Condition(lambda: self._view == "cell")
                ),
                ConditionalContainer(
                    objects_view, filter=Condition(lambda: self._view == "objects")
                ),
                ConditionalContainer(
                    sql_view, filter=Condition(lambda: self._view == "sql")
                ),
            ]
        )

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
            key_bindings=self._build_key_bindings(),
            style=STYLE,
            full_screen=True,
            mouse_support=Condition(lambda: self._table_on_screen()),
            enable_page_navigation_bindings=False,
            input=input if input is not None else create_key_input(),
            output=output,
            before_render=self._start_fetches,
        )
        self.app.timeoutlen = KEY_TIMEOUT
        # Clicks only reach the record reader this tool uses on Windows when
        # the console hands mouse events over, which prompt_toolkit's Windows
        # Terminal output never asks for.
        mouse_input = console_mouse_input()
        if mouse_input is not None:
            mouse_aware(self.app.output, mouse_input)
        # The input parser holds a lone Esc back as well, because it could be
        # the start of an escape sequence, so it needs the same short wait.
        self.app.ttimeoutlen = KEY_TIMEOUT
        # A single Ctrl+C copies and arms the quit; a second one in a row
        # quits. The arm is dropped by any other key, or by the timer.
        self._quit_armed = False
        self._quit_timer = None
        self._ctrl_c_handled = False
        self._copy_failed = False
        self.app.key_processor.after_key_press += self._after_key_press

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
    def login_top(self) -> int:
        return self._login_top

    @property
    def history_top(self) -> int:
        return self._history_top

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

    @property
    def fields_state(self) -> str:
        """idle, loading, ready or failed."""
        return self._schema_state

    @property
    def fields_message(self) -> str:
        return self._schema_message

    @property
    def fields_index(self) -> int:
        return self._schema_index

    @property
    def fields_ticks(self) -> set[str]:
        return set(self._schema_ticks)

    @property
    def fields_removed(self) -> set[str]:
        return self._schema_removed

    @property
    def fields_top(self) -> int:
        return self._schema_top

    @property
    def fields_height(self) -> int:
        return self._schema_height

    @property
    def objects_state(self) -> str:
        """idle, loading, ready or failed."""
        return self._objects_state

    @property
    def objects_message(self) -> str:
        return self._objects_message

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

    @property
    def objects_shown(self) -> list[Object]:
        return self._objects_shown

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

    def _quit_hint(self) -> StyleAndTextTuples:
        """What a status line adds while one more Ctrl+C would quit."""
        if not self._quit_armed:
            return []
        return [
            ("class:status.warn", "   "),
            ("class:hotkey", "Ctrl+C"),
            ("class:status.warn", " again to quit"),
        ]

    def _status_tail(self) -> StyleAndTextTuples:
        """What every status line adds at its end: a failed copy, then the hint."""
        tail: StyleAndTextTuples = []
        if self._copy_failed:
            tail.append(("class:status.warn", "   Could not reach the clipboard"))
        tail.extend(self._quit_hint())
        return tail

    def _main_strip_rows(self, width: int) -> int:
        """The rows the main view spends outside the two lists at this width.

        The title takes one, and the status line and the hint line take the
        rows their text needs.
        """
        return (
            1
            + len(_wrap_status_fragments(self._status_text(), width))
            + len(_wrap_hint_fragments(self._hint_text(), width))
        )

    def _status_row(self, fragments: StyleAndTextTuples) -> StyleAndTextTuples:
        """A status row: its own text, then the tail, wrapped by the control."""
        return [*fragments, *self._status_tail()]

    def _status_text(self) -> StyleAndTextTuples:
        if self._message:
            return self._status_row([("class:status.warn", " " + self._message)])
        return self._status_row([("", " " + self._status)])

    def _hint_text(self) -> StyleAndTextTuples:
        hints = [
            "{Enter} select / down",
            "{Esc} up",
            "{Ctrl+Enter} run",
            "{F5} run",
            "{F7} fields",
            "{F8} objects",
            "{Ctrl+Delete} delete",
        ]
        if len(self.settings.scripts) > 1:
            hints.append("{F2} next script")
        hints.append("{Ctrl+Q} quit")
        fragments = _hotkey_fragments(" " + "   ".join(hints))
        note = self._fetch_hint()
        if note:
            fragments.append(("", f"   {note}"))
        return fragments

    def _output_name(self) -> str:
        title = f"Output - {self._login or ''}"
        if self._runner is not None and self._runner.is_running:
            title += f"    working {_working_frame(time.monotonic())}"
        elif self._last_result:
            title += f"    {self._last_result}"
        elif self._last_exit:
            title += f"    {self._last_exit}"
        return title

    def _output_position(self, room: int) -> str:
        """Where the pane is, for the right of the output box's top line.

        room is the columns the label may use. The parts that matter least are
        dropped when they do not fit, so a short border never shows half a
        word: in the table the columns on screen go first, and the range of
        rows is always kept.
        """
        view = self._output_view
        spot = view.position()
        if view.table:
            if spot.total == 0:
                return _clip("0 rows", max(0, room))
            if spot.first == spot.last:
                span = f"rows {spot.first} of {spot.total}"
            else:
                span = f"rows {spot.first}-{spot.last} of {spot.total}"
            if spot.columns:
                if spot.first_column == spot.last_column:
                    columns = f"cols {spot.first_column} of {spot.columns}"
                else:
                    columns = (
                        f"cols {spot.first_column}-{spot.last_column} "
                        f"of {spot.columns}"
                    )
                if get_cwidth(f"{span}   {columns}") <= room:
                    return f"{span}   {columns}"
            return _clip(span, max(0, room))
        noun = "lines"
        if spot.total == 0:
            return _clip(f"0 {noun}", max(0, room))
        if spot.first == spot.last:
            span = f"{noun} {spot.first} of {spot.total}"
        else:
            span = f"{noun} {spot.first}-{spot.last} of {spot.total}"
        extra = [f"{spot.percent}%"]
        if spot.where:
            extra.append(spot.where)
        while extra:
            text = "  ".join([span, *extra])
            if get_cwidth(text) <= room:
                return text
            extra.pop()
        return _clip(span, max(0, room))

    def _search_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the Find line: the column it searches.

        The prompt is read again on every draw, so the name follows the bar.
        """
        view = self._output_view
        grid = view.grid
        if not view.table or grid is None or not grid.columns:
            return [("class:label", " Find: ")]
        if view.search_all_columns:
            return [("class:label", " Find in all columns: ")]
        return [("class:label", f" Find in {_scope_prompt(view.scope_names())}: ")]

    def _search_flags(self) -> list[tuple[str, str]]:
        """The option row's flags, each with the key that flips it."""
        view = self._output_view
        flags = [
            (f"[{'x' if view.match_case else ' '}] case", "F2"),
            (f"[{'x' if view.use_regex else ' '}] regex", "F3"),
            (f"[{'x' if view.hide_non_matching else ' '}] hide", "F4"),
            (f"[{'x' if view.table else ' '}] table", "F5"),
        ]
        if view.table:
            flags.append(
                (f"[{'x' if view.search_all_columns else ' '}] all columns", "F6")
            )
            flags.append(
                (f"[{'x' if view.non_ascii_only else ' '}] non-ASCII rows", "Ctrl+N")
            )
        return flags

    def _search_line_text(self) -> StyleAndTextTuples:
        """The option row: each flag with the key that flips it in front of it."""
        view = self._output_view
        fragments: StyleAndTextTuples = [("", " ")]
        for index, (text, key) in enumerate(self._search_flags()):
            if index:
                fragments.append(("", "   "))
            fragments.append(("class:hotkey", key))
            fragments.append(("", f" {text}"))
        fragments.extend(_hotkey_fragments(f"   {view.match_count()} matches", ""))
        if view.table:
            fragments.extend(_hotkey_fragments("   {arrows} move the bar", ""))
            summary = view.filter_summary()
            if summary:
                fragments.append(("", f"   filter {summary}"))
            summary = view.sort_summary()
            if summary:
                fragments.append(("", f"   {summary}"))
        note = view.error or view.message
        if note:
            fragments.append(("", f"   {note}"))
        return self._status_row(fragments)

    def _output_hint_text(self) -> StyleAndTextTuples:
        if self._save_offer:
            return _hotkey_fragments(
                " Save: {R} raw output (.txt)   {T} table (.csv)   "
                "{S} SQL Server   {Esc} cancel"
            )
        if self._output_view.table:
            return _hotkey_fragments(
                " {Enter} cell   {F8} next   {Shift+F8} previous   {Ctrl+S} save   "
                "{Ctrl+X} stop   {Ctrl+Left/Right} width   {Ctrl+0/F9} auto   "
                "{F10} true/false   {F1} sort   {F12} clear filters   {Esc} back"
            )
        return _hotkey_fragments(
            " {Enter} next   {F8} next   {Shift+F8} previous   {Ctrl+S} save   "
            "{Ctrl+X} stop   {Esc} back"
        )

    def _cell_name(self) -> str:
        return self._cell_title

    def _cell_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Left/Right} character   {Up/Down} line   {Home/End} line ends   "
            "{PgUp/PgDn} page   {Enter} or {Esc} close"
        )

    def _cell_legend_text(self) -> StyleAndTextTuples:
        """What the marks in the value mean."""
        return self._status_row(
            [
                (SPACE, " "),
                ("class:hint", "   space or tab   "),
                (NON_ASCII, "é"),
                ("class:hint", " non-ASCII"),
            ]
        )

    def _cell_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own size is only known here, so it is kept for the keys
        # that move the cursor, and the cursor is brought into view.
        self._cell_height = max(1, height)
        self._cell_width = max(1, width)
        lines = wrap_value(self._cell_value, self._cell_width)
        spans = line_spans(self._cell_value, self._cell_width)
        self._reveal_cell_cursor(spans)
        rows = []
        for place in range(
            self._cell_top, min(self._cell_top + self._cell_height, len(lines))
        ):
            start, end = spans[place]
            cursor = None
            if not self._cell_empty and start <= self._cell_index < end:
                cursor = self._cell_index - start
            rows.append(marked_line(lines[place], cursor))
        return rows

    def _cell_inspect_text(self) -> StyleAndTextTuples:
        """What the character under the cursor is."""
        if self._cell_empty:
            return self._status_row([("class:hint", "   the cell is empty")])
        char = self._cell_value[self._cell_index]
        return self._status_row([("", "   " + describe_char(char))])

    def open_cell(self) -> None:
        """Enter on a cell of the table: show its whole value."""
        cell = self._output_view.selected_cell()
        if cell is None:
            return
        self._cell_title, self._cell_value = cell
        self._cell_top = 0
        self._cell_index = 0
        self._cell_empty = self._cell_value == EMPTY_CELL
        self._view = "cell"

    def close_cell(self) -> None:
        """Leave the dialog; the bar stays where it was."""
        self._view = "output"
        self.app.layout.focus(self.search_field)

    def _cell_places(self) -> list[int]:
        """Every place of the value the cursor can sit on: all but the line breaks."""
        if self._cell_empty:
            return []
        return [
            index for index, char in enumerate(self._cell_value) if char != "\n"
        ]

    def _cell_line(self, spans: list[tuple[int, int]]) -> int:
        """The line the cursor is on."""
        for index, (start, end) in enumerate(spans):
            if start <= self._cell_index < end:
                return index
        return 0

    def _move_cell_cursor(self, step: int) -> None:
        """Left and Right: move the cursor one character."""
        places = self._cell_places()
        if not places:
            return
        if step > 0:
            later = [place for place in places if place > self._cell_index]
            self._cell_index = later[0] if later else places[-1]
            return
        earlier = [place for place in places if place < self._cell_index]
        self._cell_index = earlier[-1] if earlier else places[0]

    def _move_cell_cursor_line(self, step: int) -> None:
        """Up and Down: move the cursor a line, keeping its place in the line."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        line = self._cell_line(spans)
        target = line + step
        while 0 <= target < len(spans) and spans[target][0] == spans[target][1]:
            target += step
        if not 0 <= target < len(spans):
            return
        start, end = spans[target]
        offset = self._cell_index - spans[line][0]
        self._cell_index = min(start + offset, end - 1)

    def _jump_cell_cursor(self, last: bool) -> None:
        """Home and End: the first or last character of the cursor's line."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        start, end = spans[self._cell_line(spans)]
        if end > start:
            self._cell_index = end - 1 if last else start

    def _jump_cell_cursor_edge(self, last: bool) -> None:
        """Ctrl+Home and Ctrl+End: the first or last character of the value."""
        places = self._cell_places()
        if not places:
            return
        self._cell_index = places[-1] if last else places[0]

    def _page_cell_cursor(self, direction: int) -> None:
        """PgUp and PgDn: move the cursor a pane of lines."""
        if self._cell_empty:
            return
        spans = line_spans(self._cell_value, self._cell_width)
        if not spans:
            return
        line = self._cell_line(spans)
        room = max(1, self._cell_height)
        target = min(max(line + direction * room, 0), len(spans) - 1)
        start, end = spans[target]
        if end == start:
            return
        offset = self._cell_index - spans[line][0]
        self._cell_index = min(start + offset, end - 1)

    def _reveal_cell_cursor(self, spans: list[tuple[int, int]]) -> None:
        """Scroll just far enough to show the line the cursor is on."""
        line = self._cell_line(spans)
        room = max(1, self._cell_height)
        most = max(len(spans) - room, 0)
        self._cell_top = min(max(self._cell_top, 0), most)
        if line < self._cell_top:
            self._cell_top = line
        elif line >= self._cell_top + room:
            self._cell_top = line - room + 1

    def _fields_name(self) -> str:
        if self._schema_state == "ready":
            return (
                f"Fields - {self._schema_table} "
                f"({len(self._schema_shown)} of {len(self._schema_fields)})"
            )
        if self._schema_state == "loading":
            return f"Fields - {self._schema_table} (loading)"
        if self._schema_state == "failed":
            return f"Fields - {self._schema_table} (no schema)"
        return "Fields"

    def _fields_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the fields filter: the column it matches."""
        if self._schema_all_columns:
            return [("class:label", " filter all columns ")]
        return [("class:label", f" filter {FIELDS_COLUMNS[self._schema_column]} ")]

    def _fields_status_text(self) -> StyleAndTextTuples:
        parts = []
        if self._schema_state == "ready":
            parts.append(f"{len(self._schema_fields)} fields")
            parts.append(f"{self._fields_would_hold()} in the query")
        if self._schema_message:
            parts.append(self._schema_message)
        return self._status_row([("", " " + "   ".join(parts))])

    def _fields_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Space} tick / untick   {Ctrl+A} all   {Enter} apply   {Esc} cancel   "
            "{Up/Down} move   {Left/Right} column   {PgUp/PgDn} page   "
            "{Home/End} jump   {F7} all columns   {F5} refresh   {Ctrl+Q} quit"
        )

    def _fields_would_hold(self) -> int:
        """How many fields the query would hold if Enter were pressed now."""
        removed = {name.lower() for name in self._schema_removed}
        kept = sum(1 for name in self._schema_present if name not in removed)
        return kept + len(self._schema_ticks)

    def _fields_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own height is only known here, so it is kept for the keys
        # that move by a page.
        if self._schema_state == "loading":
            self._schema_height = max(1, height)
            return [[("", f"   loading the schema of {self._schema_table} ...")]]
        if self._schema_state == "failed":
            self._schema_height = max(1, height)
            # The reason first, then whatever the tool printed, so a tool that
            # failed can be seen without leaving the view.
            lines = [self._schema_note, *self._schema_lines]
            start = max(0, min(self._schema_top, max(0, len(lines) - height)))
            return [
                [("", _clip("   " + line, max(1, width - 2)))]
                for line in lines[start : start + height]
            ]
        if self._schema_state != "ready":
            self._schema_height = max(1, height)
            return self._field_rows(height, width)
        # The header and the rule are frozen at the top, so the pane spends two
        # rows on them and the keys that move by a page move by what is left.
        self._schema_height = max(1, height - 2)
        rows = [self._fields_header(width)]
        room = height - 2
        if room >= 0:
            rows.append(self._fields_rule(width))
        if room >= 1:
            rows.extend(self._field_rows(room, width))
        return rows

    def _field_widths(self) -> tuple[int, int]:
        """How wide the API name and the type are in every row of the list."""
        names = (len(field.api_name) for field in self._schema_fields)
        types = (len(field.type) for field in self._schema_fields)
        name_width = min(max(names, default=len(FIELDS_COLUMNS[0])), 40)
        type_width = min(max(types, default=len(FIELDS_COLUMNS[1])), 16)
        return name_width, type_width

    def _fields_header(self, width: int) -> StyleAndTextTuples:
        """The column names, laid out the way a field row is.

        The column the cursor is on carries the classes the table views give
        the head of the bar's column, so the column the filter matches can be
        seen in the list and not only in the prompt.
        """
        name_width, type_width = self._field_widths()
        widths = (name_width, type_width, len(FIELDS_COLUMNS[2]))
        parts: StyleAndTextTuples = [("class:table.header", "     ")]
        for index, title in enumerate(FIELDS_COLUMNS):
            style = "class:table.header"
            if index == self._schema_column:
                style += " class:cell.selected"
            text = f"{title:<{widths[index]}}"
            if index < len(FIELDS_COLUMNS) - 1:
                text += "  "
            parts.append((style, text))
        full = _clip("".join(text for _style, text in parts), max(1, width - 2))
        header: StyleAndTextTuples = []
        place = 0
        for style, text in parts:
            piece = full[place : place + len(text)]
            if piece:
                header.append((style, piece))
            place += len(text)
        return header

    def _fields_rule(self, width: int) -> StyleAndTextTuples:
        """The dashes under the column names, as wide as a row."""
        return [("", "-" * max(1, width - 2))]

    def _field_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        shown = self._schema_shown
        if not shown:
            return [[("", "   (no match)")]]
        top = self._schema_top
        name_width, type_width = self._field_widths()
        rows = []
        for offset, field in enumerate(shown[top : top + height]):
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

    def _field_row(
        self, field: Field, selected: bool, width: int, name_width: int, type_width: int
    ) -> StyleAndTextTuples:
        present = field.api_name.lower() in self._schema_present
        if present:
            box = "[ ]" if field.api_name in self._schema_removed else "[x]"
        elif field.api_name in self._schema_ticks:
            box = "[x]"
        else:
            box = "[ ]"
        row_class = "class:row.selected" if selected else ""
        if present:
            name_class = "class:field.present"
        elif field.required:
            name_class = "class:field.required"
        else:
            name_class = ""
        head = f" {box} "
        name = f"{field.api_name:<{name_width}}"
        rest = f"  {field.type:<{type_width}}  {field.label}"
        limit = max(1, width - 2)
        full = _clip(head + name + rest, limit)
        # The highlight runs the width of the pane, not just the text.
        pad = " " * max(0, limit - len(full)) if selected else ""
        return [
            (row_class, full[: len(head)]),
            (f"{row_class} {name_class}".strip(), full[len(head) : len(head) + len(name)]),
            (row_class, full[len(head) + len(name) :] + pad),
        ]

    def _objects_name(self) -> str:
        if self._objects_state == "ready":
            return (
                f"Objects - {self._objects_login} "
                f"({len(self._objects_shown)} of {len(self._objects_items)})"
            )
        if self._objects_state == "loading":
            return f"Objects - {self._objects_login} (loading)"
        if self._objects_state == "failed":
            return f"Objects - {self._objects_login} (no list)"
        return "Objects"

    def _objects_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the objects filter: the columns it matches."""
        if self._objects_all_columns:
            return [("class:label", " filter all columns ")]
        column = min(self._objects_column, len(OBJECT_COLUMNS) - 1)
        marked = {
            index for index in self._objects_marked if index < len(OBJECT_COLUMNS)
        }
        names = [OBJECT_COLUMNS[index] for index in sorted(marked | {column})]
        return [("class:label", f" filter {_scope_prompt(names)} ")]

    def _objects_status_text(self) -> StyleAndTextTuples:
        parts = []
        if self._objects_state == "ready":
            parts.append(f"{len(self._objects_items)} objects")
            if self._objects_grid is not None and self._objects_grid.has_selection():
                # The whole value, so a cell cut short in the table can still
                # be read.
                parts.append(self._objects_grid.selected_value())
            if self._objects_grid is not None:
                summary = describe_sort(self._objects_grid.sort_state())
                if summary:
                    parts.append(summary)
        if self._objects_message:
            parts.append(self._objects_message)
        return self._status_row([("", " " + "   ".join(parts))])

    def _objects_hint_text(self) -> StyleAndTextTuples:
        return _hotkey_fragments(
            " {Enter} use table   {Esc} cancel   {Arrows} move   {PgUp/PgDn} page   "
            "{Home/End} column   {Ctrl+Home/End} row   {F1} sort   "
            "{F7} all columns   {F5} refresh   {Ctrl+Q} quit"
        )

    def _objects_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        # The pane's own height is only known here, so it is kept for the keys
        # that move by a page.
        self._objects_height = max(1, height)
        if self._objects_state == "loading":
            return [[("", f"   loading the objects of {self._objects_login} ...")]]
        if self._objects_state == "failed":
            # The reason first, then whatever the tool printed, so a tool that
            # failed can be seen without leaving the view.
            lines = [self._objects_note, *self._objects_lines]
            start = max(0, min(self._objects_top, max(0, len(lines) - height)))
            return [
                [("", _clip("   " + line, max(1, width - 2)))]
                for line in lines[start : start + height]
            ]
        if self._objects_grid is None:
            return [[("", "   (no match)")]]
        rows = self._objects_grid.rows(height, width)
        if not self._objects_grid.row_count:
            rows.append([("", "   (no match)")])
        return rows

    def _login_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._login_height = max(1, height)
        return self._match_rows(
            self._login_matches,
            self._login_index,
            self._login_top,
            height,
            width,
            "login",
        )

    def _history_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._history_height = max(1, height)
        if self._login is None:
            return [[("", "   (pick a login)")]]
        if not self._history_items:
            return [[("", "   (no queries yet)")]]
        return self._match_rows(
            self._history_matches,
            self._history_index,
            self._history_top,
            height,
            width,
            "history",
        )

    def _output_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        return self._output_view.rows(height, width)

    def _table_on_screen(self) -> bool:
        """Whether a table is being drawn, which is when clicks reach it."""
        if self._view == "output":
            return self._output_view.table
        if self._view == "objects":
            return self._objects_state == "ready" and self._objects_grid is not None
        return False

    def _output_click(self, x: int, y: int, control: bool) -> None:
        """A click in the output pane: the table's bar, or a column to toggle."""
        if not self._output_view.table:
            return
        self._output_view.click(x, y, control)

    def _objects_click(self, x: int, y: int, control: bool) -> None:
        """A click in the objects pane: the bar, or a column to toggle."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        column = grid.column_at(x)
        if column is None:
            return
        if control:
            self._toggle_object_column(column)
            return
        keep = None
        place = grid.row_index
        position = grid.row_at(y)
        if position is not None:
            shown = grid.shown_rows()
            if 0 <= position < len(shown):
                keep = self._objects_shown[shown[position]]
                place = position
        self._objects_marked = set()
        self._objects_anchor = column
        self._objects_column = column
        self._refresh_objects_matches(keep=keep, place=place)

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

    # -- what the buffers do when their text changes ------------------------

    def _on_login_filter_changed(self, _buffer) -> None:
        self._login_matches = fuzzy_filter(self.login_filter.text, self.settings.logins)
        self._login_index = 0
        self._login_top = 0
        self._message = ""

    def _on_history_filter_changed(self, _buffer) -> None:
        self._history_matches = fuzzy_filter(
            self.history_filter.text, self._history_items
        )
        self._history_index = 0
        self._history_top = 0
        self._message = ""
        self._preview_history()

    def _on_editor_changed(self, _buffer) -> None:
        if self._preview is not None and self.editor.text != self._preview:
            self._preview = None
        self._editor_changed_at = time.monotonic()
        self._fetch_note = ""
        self._refresh_status()

    def _completion_sources(
        self, requested: bool
    ) -> tuple[Sequence[Field], Sequence[Object]]:
        """The cached fields of the query's table and the cached objects of the login.

        Nothing is fetched here: an entry that is not in the cache, or is older
        than a day, offers nothing, and so does a query with no table in it.
        `requested` is True when the user asked for the list with Tab; typing
        does not open it again for the text an accepted name left behind.
        """
        if not requested and self.editor.text == self._completion_held:
            return (), ()
        if self._login is None:
            return (), ()
        table = table_name(self.editor.text)
        fields = () if table is None else (self._cache.fields(self._login, table) or ())
        objects = self._cache.objects(self._login) or ()
        return fields, objects

    def _take_completion(self) -> None:
        """Put the marked name into the query and close the list."""
        buffer = self.editor.buffer
        state = buffer.complete_state
        if state is None or state.complete_index is None:
            return
        buffer.apply_completion(state.completions[state.complete_index])
        self._completion_held = buffer.text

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

    def _on_search_changed(self, _buffer) -> None:
        self._output_view.apply_search(self.search_field.text)

    def _on_fields_filter_changed(self, _buffer) -> None:
        self._refresh_fields_matches()

    def _on_objects_filter_changed(self, _buffer) -> None:
        self._refresh_objects_matches()

    # -- actions -----------------------------------------------------------

    def _move_highlight(self, step: int) -> None:
        if self.app.layout.has_focus(self.login_filter):
            count = len(self._login_matches)
            self._login_index = min(max(self._login_index + step, 0), max(count - 1, 0))
            self._login_top = _reveal(
                count, self._login_index, self._login_top, self._login_height
            )
        else:
            count = len(self._history_matches)
            self._history_index = min(
                max(self._history_index + step, 0), max(count - 1, 0)
            )
            self._history_top = _reveal(
                count, self._history_index, self._history_top, self._history_height
            )
            self._preview_history()

    def _page_highlight(self, direction: int) -> None:
        """Move the highlight of the focused list a page of its rows."""
        if self.app.layout.has_focus(self.login_filter):
            self._move_highlight(direction * self._login_height)
        else:
            self._move_highlight(direction * self._history_height)

    def _jump_highlight(self, last: bool) -> None:
        """Put the highlight on the first or the last match of the focused list."""
        if self.app.layout.has_focus(self.login_filter):
            count = len(self._login_matches)
            self._login_index = max(count - 1, 0) if last else 0
            self._login_top = max(count - self._login_height, 0) if last else 0
        else:
            count = len(self._history_matches)
            self._history_index = max(count - 1, 0) if last else 0
            self._history_top = max(count - self._history_height, 0) if last else 0
            self._preview_history()

    def _preview_history(self) -> None:
        """Show the query under the history bar in the editor.

        It writes while the history box has the focus, whatever the editor
        holds. The first time it writes over text that is the user's own it
        keeps that text and the place of the cursor, so that leaving the box
        without picking a query can put them back.
        """
        if not self.app.layout.has_focus(self.history_filter):
            return
        if not self._history_matches:
            return
        if self._preview is None and self.editor.text and self._browsing is None:
            self._browsing = (self.editor.text, self.editor.buffer.cursor_position)
        text = self._history_matches[self._history_index].text
        self._preview = text
        self.editor.text = text
        self.editor.buffer.cursor_position = 0

    def _leave_history(self) -> None:
        """The focus has left the history box without a query being picked.

        Text kept on the way in goes back, with the cursor where it was. It is
        the user's own again, so the preview stops here.
        """
        if self._browsing is None:
            return
        text, position = self._browsing
        self._browsing = None
        self._preview = None
        self.editor.text = text
        self.editor.buffer.cursor_position = position

    def _select_login(self) -> None:
        if not self._login_matches:
            self._message = "no login matches"
            return
        if self._login is not None:
            # A width changed since the login was picked lives in this
            # dictionary and nowhere else until the application quits, so it
            # is handed to the history before the widths are read back. That
            # is what keeps a column put back to automatic from coming back
            # when the same login is picked again.
            self.history.set_widths(self._login, self._column_widths)
        self._login = self._login_matches[self._login_index].text
        self._message = ""
        self._column_widths.clear()
        self._column_widths.update(self.history.widths(self._login))
        self._reload_history()
        self.history_filter.text = ""
        # With nothing saved there is no row to pick, so the editor is next.
        if self._history_items:
            self.app.layout.focus(self.history_filter)
            self._preview_history()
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
        self._history_top = 0
        self._preview_history()

    def _select_history(self) -> None:
        if self._login is None:
            self._message = "pick a login first"
            return
        if not self._history_matches:
            self._message = "no query matches"
            return
        # Enter takes the query, so from here on the text is the user's own.
        self._preview = None
        self._browsing = None
        self.editor.text = self._history_matches[self._history_index].text
        self.editor.buffer.cursor_position = len(self.editor.text)
        self._message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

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

        if self.app.layout.has_focus(self.history_filter):
            # F5 in the history box ran the row on show, so that row stays in
            # the editor and nothing is put back over it.
            self._browsing = None
            self._preview = None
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

    def _selected_text(self) -> str:
        """What is selected in the text box that has the focus."""
        buffer = getattr(self.app.layout.current_control, "buffer", None)
        if buffer is None or buffer.selection_state is None:
            return ""
        start, end = buffer.document.selection_range()
        return buffer.text[start:end] if end > start else ""

    def _ctrl_c(self, event) -> None:
        """Ctrl+C: copy what is selected, or quit when one press is armed."""
        if self._quit_armed:
            self.quit()
            return
        text = self._selected_text()
        if text:
            event.app.clipboard.set_data(ClipboardData(text))
            self._copy_failed = not copy_text(text)
        self._ctrl_c_handled = True
        self._arm_quit()

    def _arm_quit(self) -> None:
        """Make the next Ctrl+C quit, unless another key or the timer drops it."""
        self._quit_armed = True
        self._quit_timer = asyncio.get_running_loop().call_later(
            QUIT_ARM_SECONDS, self._drop_quit
        )

    def _drop_quit(self) -> None:
        """Forget the armed quit, so the next Ctrl+C starts over."""
        if self._quit_timer is not None:
            self._quit_timer.cancel()
            self._quit_timer = None
        self._copy_failed = False
        if not self._quit_armed:
            return
        self._quit_armed = False
        self.app.invalidate()

    def _after_key_press(self, _sender) -> None:
        """Any key but Ctrl+C drops the armed quit."""
        if self._ctrl_c_handled:
            self._ctrl_c_handled = False
            return
        if self._quit_armed:
            self._drop_quit()

    def quit(self) -> None:
        """Stop any run, wait for it to end, and leave the application."""
        self.stop_run()
        self.stop_schema()
        self.stop_objects()
        for thread in (
            self._stop_thread,
            self._schema_stop_thread,
            self._objects_stop_thread,
        ):
            if thread is not None:
                thread.join(timeout=STOP_WAIT_SECONDS)
        self._save_widths()
        self.app.exit()

    def _save_widths(self) -> None:
        """Write the history file with this login's column widths in it."""
        if self._login is None or self.history.limit <= 0:
            return
        self.history.set_widths(self._login, self._column_widths)
        try:
            self.history.save()
        except OSError as exc:
            self._message = f"Could not save the history file: {exc}"
            self._refresh_status()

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
        self._output_view.widths = self._column_widths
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

    # -- the schema tool and the field picker ------------------------------

    @staticmethod
    def _schema_problem(entry: SchemaEntry) -> str | None:
        """A message when the schema tool cannot be run, or None when it can."""
        if not entry.resolved_path.is_file():
            return f"[error] file not found: {entry.resolved_path}"
        if entry.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {entry.resolved_path}"
        return None

    def open_fields(self, refresh: bool = False) -> None:
        """F7: ask the schema tool about the query's table and open the picker.

        The tool runs in the background and the picker opens at once, so the
        interface stays live while the schema is fetched.
        """
        entry = self.settings.schema
        if entry is None:
            self._message = "No schema tool is configured."
            return
        if self._login is None:
            self._message = "Select a login first."
            return
        table = table_name(self.editor.text)
        if table is None:
            self._message = "No table name found in the query."
            return
        key = (self._login, table)
        running = self._schema_runner is not None and self._schema_runner.is_running
        if running and self._schema_key != key:
            self._message = "A schema request is already running."
            return
        problem = self._schema_problem(entry)
        if problem is not None:
            self._message = problem
            return

        self._schema_table = table
        self._schema_key = key
        self._schema_ticks = set()
        self._schema_removed = set()
        self._schema_present = {name.lower() for name in field_names(self.editor.text)}
        self._schema_lines = []
        self._schema_note = ""
        self._schema_message = ""
        self._schema_top = 0
        self._schema_index = 0
        self._schema_fields = ()
        self._schema_shown = []
        # A view always opens with the filter on the column the cursor is on,
        # whatever F7 left behind, so the scope goes back before the filter is
        # cleared and the list rebuilt from it.
        self._schema_all_columns = False
        # Clearing the filter rebuilds the matches from the fields above, so
        # it comes after them.
        self.fields_filter.text = ""
        self._message = ""
        self._leave_history()
        self._view = "fields"
        self.app.layout.focus(self.fields_filter)

        cached = None if refresh else self._cache.fields(self._login, table)
        if cached is not None:
            self._show_fields(cached)
            age = self._cache.age(self._login, table)
            self._schema_message = f"cached {age_note(age)}"
            return
        if running:
            # The same request is still in flight; its drain fills the view in.
            self._schema_state = "loading"
            return

        runner = self._runner_factory()
        try:
            runner.start(
                build_schema_argv(entry, self._login, table),
                cwd=entry.resolved_path.parent,
            )
        except (OSError, RuntimeError) as exc:
            self._view = "main"
            self.app.layout.focus(self.editor)
            self._message = f"[error] the schema tool could not be started: {exc}"
            return
        self._schema_runner = runner
        self._schema_state = "loading"
        self.app.create_background_task(self._drain_schema())

    def refresh_fields(self) -> None:
        """F5 in the fields view: fetch the fields of this table again."""
        if self._schema_runner is not None and self._schema_runner.is_running:
            return
        self.open_fields(refresh=True)

    async def _drain_schema(self) -> None:
        """Collect the schema tool's output and turn it into fields."""
        runner = self._schema_runner
        key = self._schema_key
        if runner is None or key is None:
            return
        lines: list[str] = []
        while True:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
        result = runner.result
        fields = parse_schema(lines)
        if result is not None and result.exit_code != 0:
            note = f"The schema tool ended with exit code {result.exit_code}."
        elif not fields:
            note = "No schema table was found in the tool output."
        else:
            note = ""
        if not note:
            self._cache.put_fields(key[0], key[1], lines)
            self._cache.save()
        if self._fetch_running == "fields":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("fields", *key)) == self.editor.text:
                self._fetch_note = f"could not fetch the fields of {key[1]}"
            self._refresh_completions()
        if self._schema_key != key:
            # The picker has moved on to another table, so this result only
            # stays in the cache.
            return
        self._schema_lines = lines
        if note:
            self._schema_state = "failed"
            self._schema_note = note
            self._schema_fields = ()
            self._schema_shown = []
        else:
            self._show_fields(tuple(fields))
        self.app.invalidate()

    def _show_fields(self, fields: tuple[Field, ...]) -> None:
        self._schema_fields = tuple(fields)
        self._schema_state = "ready"
        self._schema_note = ""
        self._schema_index = 0
        self._refresh_fields_matches()

    def _refresh_fields_matches(
        self, keep: Field | None = None, place: int | None = None
    ) -> None:
        """List the fields the filter leaves, in the order it ranks them.

        The filter looks at the column the cursor is on, or at every column
        when the scope is all of them. `keep` is the field the bar was on and
        `place` the place it sat at; both are left out when the filter text
        changed.
        """
        rows = [
            _field_values(field)
            if self._schema_all_columns
            else [_field_values(field)[self._schema_column]]
            for field in self._schema_fields
        ]
        ranks = fuzzy_ranks(self.fields_filter.text, rows)
        self._schema_shown = [self._schema_fields[index] for index in ranks]
        if keep is not None and keep in self._schema_shown:
            self._schema_index = self._schema_shown.index(keep)
        elif place is not None:
            self._schema_index = min(place, max(len(self._schema_shown) - 1, 0))
        else:
            self._schema_index = 0
            self._schema_top = 0
        self._reveal_field()

    def _move_field_column(self, step: int) -> None:
        """Left and Right: move the cursor to another column to filter on."""
        if self._schema_state != "ready":
            return
        column = min(max(self._schema_column + step, 0), len(FIELDS_COLUMNS) - 1)
        if column == self._schema_column:
            return
        self._schema_column = column
        if not self.fields_filter.text:
            return
        keep = self._schema_shown[self._schema_index] if self._schema_shown else None
        self._refresh_fields_matches(keep=keep, place=self._schema_index)

    def _toggle_fields_scope(self) -> None:
        """F7: match every column, or only the one the cursor is on."""
        if self._schema_state != "ready":
            return
        self._schema_all_columns = not self._schema_all_columns
        keep = self._schema_shown[self._schema_index] if self._schema_shown else None
        self._refresh_fields_matches(keep=keep, place=self._schema_index)

    def _reveal_field(self) -> None:
        """Move the window only as far as it takes to show the bar."""
        self._schema_top = _reveal(
            len(self._schema_shown),
            self._schema_index,
            self._schema_top,
            self._schema_height,
        )

    def _move_field(self, step: int) -> None:
        if self._schema_state == "failed":
            self._schema_top = max(0, self._schema_top + step)
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_shown)
        self._schema_index = min(max(self._schema_index + step, 0), max(count - 1, 0))
        self._reveal_field()

    def _page_field(self, direction: int) -> None:
        if self._schema_state == "failed":
            self._schema_top = max(0, self._schema_top + direction * self._schema_height)
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_shown)
        index = min(
            max(self._schema_index + direction * self._schema_height, 0),
            max(count - 1, 0),
        )
        moved = index - self._schema_index
        self._schema_index = index
        most = max(count - self._schema_height, 0)
        self._schema_top = min(max(self._schema_top + moved, 0), most)
        self._reveal_field()

    def _jump_field(self, last: bool) -> None:
        if self._schema_state == "failed":
            # The rows clamp the offset to what fits, so a large number is
            # the bottom of the output.
            self._schema_top = 10**6 if last else 0
            return
        if self._schema_state != "ready":
            return
        count = len(self._schema_shown)
        if last:
            self._schema_index = max(count - 1, 0)
            self._schema_top = max(count - self._schema_height, 0)
        else:
            self._schema_index = 0
            self._schema_top = 0

    def _refresh_objects_matches(
        self, keep: Object | None = None, place: int | None = None
    ) -> None:
        """List the objects the filter leaves, in the order it ranks them.

        The filter looks at the marked columns together with the one the bar is
        on, or at every column when the scope is all of them. `keep` is the
        object the bar was on and
        `place` the place it sat at, so a change of column can hold the bar
        still; both are left out when the filter text changed.
        """
        columns, rows = object_table(self._objects_items)
        column = min(self._objects_column, max(len(columns) - 1, 0))
        if self._objects_all_columns:
            values = rows
        else:
            scope = sorted(self._objects_marked | {column})
            values = [[row[index] for index in scope] for row in rows]
        ranks = fuzzy_ranks(self.objects_filter.text, values)
        self._objects_shown = [self._objects_items[index] for index in ranks]
        self._objects_index = 0
        self._objects_top = 0
        if self._objects_state != "ready":
            self._objects_grid = None
            return
        grid = TableGrid(*object_table(self._objects_shown))
        grid.set_sort(self._objects_sort_column, self._objects_sort_descending)
        # A sort by a column this table does not hold cannot be kept.
        self._objects_sort_column, self._objects_sort_descending = grid.sort_state()
        grid.column_index = column
        grid.set_marks(self._objects_marked, self._objects_anchor)
        shown = grid.shown_rows()
        if keep is not None and keep in self._objects_shown:
            data_row = self._objects_shown.index(keep)
            if data_row in shown:
                grid.row_index = shown.index(data_row)
        elif place is not None:
            grid.row_index = min(place, max(len(shown) - 1, 0))
        self._objects_grid = grid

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

    def _move_object_column(self, step: int) -> None:
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        self._set_objects_column(grid.column_index + step, grid)

    def _jump_object_column(self, last: bool) -> None:
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.columns:
            return
        self._set_objects_column(grid.column_count - 1 if last else 0, grid)

    def _set_objects_column(self, column: int, grid: TableGrid) -> None:
        """Put the bar on a column, clear the marks and run the filter again."""
        column = min(max(column, 0), max(grid.column_count - 1, 0))
        self._objects_marked = set()
        self._objects_anchor = column
        self._filter_objects_on(column, grid)

    def _filter_objects_on(self, column: int, grid: TableGrid) -> None:
        """Run the filter against a column, keeping the bar where it can be."""
        if not self.objects_filter.text:
            # Nothing to run again, so the grid is left as it is.
            grid.column_index = column
            self._objects_column = column
            grid.set_marks(self._objects_marked, self._objects_anchor)
            return
        keep = None
        place = grid.row_index
        if grid.has_selection():
            keep = self._objects_shown[grid.shown_rows()[grid.row_index]]
        self._objects_column = column
        self._refresh_objects_matches(keep=keep, place=place)

    def _extend_object_column(self, step: int) -> None:
        """Shift+Left / Shift+Right: mark the run from the anchor to the bar."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.columns:
            return
        column = min(max(grid.column_index + step, 0), grid.column_count - 1)
        low, high = sorted((self._objects_anchor, column))
        self._objects_marked = set(range(low, high + 1))
        self._filter_objects_on(column, grid)

    def _toggle_object_column(self, column: int) -> None:
        """Ctrl+click: add a column to the marked ones, or take it out."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None:
            return
        if not 0 <= column < grid.column_count or column == grid.column_index:
            return
        if column in self._objects_marked:
            self._objects_marked.discard(column)
        else:
            self._objects_marked.add(column)
        self._filter_objects_on(grid.column_index, grid)

    def _toggle_objects_scope(self) -> None:
        """F7: match every column, or only the one the bar is on."""
        grid = self._objects_grid
        self._objects_all_columns = not self._objects_all_columns
        if self._objects_state != "ready" or grid is None:
            self._refresh_objects_matches()
            return
        keep = None
        place = grid.row_index
        if grid.has_selection():
            keep = self._objects_shown[grid.shown_rows()[grid.row_index]]
        self._refresh_objects_matches(keep=keep, place=place)

    def _cycle_object_sort(self) -> None:
        """F1: put the column under the bar on its next sort."""
        grid = self._objects_grid
        if grid is None or not grid.columns:
            return
        self._objects_sort_column, self._objects_sort_descending = grid.cycle_sort()

    def _choose_object(self) -> None:
        """Enter: put the object under the bar in the query as its table."""
        grid = self._objects_grid
        if self._objects_state != "ready" or grid is None or not grid.has_selection():
            return
        # The bar's place among the rows shown is not the row it came from
        # once a sort has moved them, so the row is asked of the grid.
        name = self._objects_shown[grid.shown_rows()[grid.row_index]].api_name
        query = self.editor.text
        if not query.strip():
            # Nothing to put the table into, so a query is started from it.
            query = f"SELECT Id FROM {name}"
            cursor = len(query)
        else:
            result = set_table(query, name)
            if result is None:
                # set_table() refuses for exactly the reasons table_problem()
                # names, so the note always says why.
                self._objects_message = table_problem(query) or (
                    "The query has no SELECT to put a table in."
                )
                return
            query, cursor = result
        self.editor.text = query
        self.editor.buffer.cursor_position = cursor
        self._leave_objects()

    def _toggle_field(self) -> None:
        if self._schema_state != "ready" or not self._schema_shown:
            return
        name = self._schema_shown[self._schema_index].api_name
        if name.lower() in self._schema_present:
            # A field in the query opens ticked, so Space marks it for removal
            # and Space again puts it back.
            if name in self._schema_removed:
                self._schema_removed.discard(name)
            else:
                self._schema_removed.add(name)
        elif name in self._schema_ticks:
            self._schema_ticks.discard(name)
        else:
            self._schema_ticks.add(name)
        self._schema_message = ""

    def _toggle_all_fields(self) -> None:
        if self._schema_state != "ready" or not self._schema_shown:
            return
        shown = [field.api_name for field in self._schema_shown]
        if all(self._field_ticked(name) for name in shown):
            for name in shown:
                if name.lower() in self._schema_present:
                    self._schema_removed.add(name)
                else:
                    self._schema_ticks.discard(name)
        else:
            for name in shown:
                if name.lower() in self._schema_present:
                    self._schema_removed.discard(name)
                else:
                    self._schema_ticks.add(name)
        self._schema_message = ""

    def _field_ticked(self, name: str) -> bool:
        """Whether the box of a field is ticked, in the query or not."""
        if name.lower() in self._schema_present:
            return name not in self._schema_removed
        return name in self._schema_ticks

    def _insert_fields(self) -> None:
        if self._schema_state != "ready":
            return
        removals = [
            field.api_name
            for field in self._schema_fields
            if field.api_name in self._schema_removed
        ]
        additions = [
            field.api_name
            for field in self._schema_fields
            if field.api_name in self._schema_ticks
        ]
        text = self.editor.text
        cursor = None
        # The fields marked for removal come out first, so that a field added
        # by the same Enter is not removed again.
        result = remove_fields(text, removals)
        if result is not None:
            text, cursor = result
        result = add_fields(text, additions)
        if result is not None:
            text, cursor = result
        if cursor is None:
            self._schema_message = "Nothing to change."
            return
        self.editor.text = text
        self.editor.buffer.cursor_position = cursor
        self._leave_fields()

    def _leave_fields(self) -> None:
        # The tool is left to finish, so its result is cached for the next F7.
        self._view = "main"
        self._schema_message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

    def stop_schema(self) -> None:
        """End the schema tool without blocking the interface."""
        runner = self._schema_runner
        if runner is None or not runner.is_running:
            return
        self._schema_stop_thread = threading.Thread(target=runner.stop, daemon=True)
        self._schema_stop_thread.start()

    # -- the objects tool and the objects picker ---------------------------

    @staticmethod
    def _objects_problem(entry: ObjectsEntry) -> str | None:
        """A message when the objects tool cannot be run, or None when it can."""
        if not entry.resolved_path.is_file():
            return f"[error] file not found: {entry.resolved_path}"
        if entry.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {entry.resolved_path}"
        return None

    def open_objects(self, refresh: bool = False) -> None:
        """F8: ask the objects tool for the list of objects and open the picker.

        The tool runs in the background and the picker opens at once, so the
        interface stays live while the list is fetched.
        """
        entry = self.settings.objects
        if entry is None:
            self._message = "No objects tool is configured."
            return
        if self._login is None:
            self._message = "Select a login first."
            return
        key = self._login
        running = self._objects_runner is not None and self._objects_runner.is_running
        if running and self._objects_login != key:
            self._message = "An objects request is already running."
            return
        problem = self._objects_problem(entry)
        if problem is not None:
            self._message = problem
            return

        self._objects_login = key
        self._objects_lines = []
        self._objects_note = ""
        self._objects_message = ""
        self._objects_top = 0
        self._objects_index = 0
        self._objects_items = ()
        self._objects_shown = []
        self._objects_grid = None
        # A view always opens with the filter on the column the bar is on,
        # whatever F7 left behind, so the scope goes back before the filter is
        # cleared and the list rebuilt from it.
        self._objects_all_columns = False
        self._objects_marked = set()
        self._objects_anchor = self._objects_column
        # Clearing the filter rebuilds the matches from the items above, so it
        # comes after them.
        self.objects_filter.text = ""
        self._message = ""
        self._leave_history()
        self._view = "objects"
        self.app.layout.focus(self.objects_filter)

        cached = None if refresh else self._cache.objects(key)
        if cached is not None:
            self._show_objects(cached)
            age = self._cache.age(key)
            self._objects_message = f"cached {age_note(age)}"
            return
        if running:
            # The same request is still in flight; its drain fills the view in.
            self._objects_state = "loading"
            return

        runner = self._runner_factory()
        try:
            runner.start(
                build_objects_argv(entry, self._login),
                cwd=entry.resolved_path.parent,
            )
        except (OSError, RuntimeError) as exc:
            self._view = "main"
            self.app.layout.focus(self.editor)
            self._message = f"[error] the objects tool could not be started: {exc}"
            return
        self._objects_runner = runner
        self._objects_state = "loading"
        self.app.create_background_task(self._drain_objects())

    def refresh_objects(self) -> None:
        """F5 in the objects view: fetch the objects of this login again."""
        if self._objects_runner is not None and self._objects_runner.is_running:
            return
        self.open_objects(refresh=True)

    async def _drain_objects(self) -> None:
        """Collect the objects tool's output and turn it into objects."""
        runner = self._objects_runner
        key = self._objects_login
        if runner is None or key is None:
            return
        lines: list[str] = []
        while True:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
        result = runner.result
        objects = parse_objects(lines)
        if result is not None and result.exit_code != 0:
            note = f"The objects tool ended with exit code {result.exit_code}."
        elif not objects:
            note = "No objects table was found in the tool output."
        else:
            note = ""
        if not note:
            self._cache.put_objects(key, lines)
            self._cache.save()
        if self._fetch_running == "objects":
            self._fetch_running = ""
            if note and self._fetch_tried.get(("objects", key)) == self.editor.text:
                self._fetch_note = "could not fetch the object list"
            self._refresh_completions()
        if self._objects_login != key:
            # The picker has moved on to another login, so this result only
            # stays in the cache.
            return
        self._objects_lines = lines
        if note:
            self._objects_state = "failed"
            self._objects_note = note
            self._objects_items = ()
            self._objects_shown = []
            self._objects_grid = None
        else:
            self._show_objects(tuple(objects))
        self.app.invalidate()

    def _show_objects(self, objects: tuple[Object, ...]) -> None:
        self._objects_items = tuple(objects)
        self._objects_state = "ready"
        self._objects_note = ""
        self._objects_index = 0
        self._refresh_objects_matches()

    def _leave_objects(self) -> None:
        # The tool is left to finish, so its result is cached for the next F8.
        self._view = "main"
        self._objects_message = ""
        self.app.layout.focus(self.editor)
        self._refresh_status()

    def stop_objects(self) -> None:
        """End the objects tool without blocking the interface."""
        runner = self._objects_runner
        if runner is None or not runner.is_running:
            return
        self._objects_stop_thread = threading.Thread(target=runner.stop, daemon=True)
        self._objects_stop_thread.start()

    async def _drain(self) -> None:
        """Hand the child's output to the view until the run has ended."""
        runner = self._runner
        view = self._output_view
        if runner is None:
            return
        shown = _working_frame(time.monotonic())
        while True:
            lines = runner.read_lines()
            if lines:
                view.append_lines(lines)
                self.app.invalidate()
            if runner.finished:
                break
            await asyncio.sleep(POLL_SECONDS)
            # The working indicator turns while the child is out, so the screen
            # is redrawn even when no line has arrived.
            frame = _working_frame(time.monotonic())
            if frame != shown:
                shown = frame
                self.app.invalidate()
        self._draining = False
        result = runner.result
        if self._stopping:
            view.append_lines(["[stopped by the user]"])
            self._last_result = "Stopped"
        elif result is not None:
            if result.exit_code != 0:
                view.append_lines([f"[exit code {result.exit_code}]"])
            # How the run ended belongs on the output box, not in the status
            # line of the main view, so it is kept apart from what a stop or a
            # problem leaves behind.
            self._last_result = ""
            self._last_exit = (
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
                build_argv(script, self._login, self.editor.text)
            except ValueError as exc:
                # A parameter template that cannot be read is still worth
                # saying, but the command itself is not shown.
                parts.append(f"[error] {exc}")
        if self._last_result:
            parts.append(self._last_result)
        self._status = "   |   ".join(parts)

    # -- sending the table to SQL Server ----------------------------------

    @staticmethod
    def _sql_server_text(entry: SqlServerEntry) -> str:
        return f"{entry.name}   {entry.server} / {entry.database}"

    def open_sql(self) -> None:
        """S in the save offer: choose a server and send the table to it."""
        servers = list(self.settings.servers)
        if not servers:
            self._output_view.message = "no SQL Server is configured"
            return
        self._sql_items = [self._sql_server_text(entry) for entry in servers]
        self._sql_by_text = {
            self._sql_server_text(entry): ("server", entry, None) for entry in servers
        }
        self._sql_entry = None
        self._sql_table = None
        self._sql_note = ""
        self._sql_message = ""
        self._sql_state = "server"
        self.sql_filter.text = ""
        self._refresh_sql_matches()
        self._view = "sql"
        self.app.layout.focus(self.sql_filter)

    def _refresh_sql_matches(self) -> None:
        matches = fuzzy_filter(self.sql_filter.text, self._sql_items)
        # The tables the tool may use come first, however the filter ranked
        # them. The sort is stable, so the ranking stands inside each group.
        matches.sort(key=lambda match: self._sql_dimmed(match.text))
        self._sql_matches = matches
        self._sql_index = 0
        self._sql_top = 0
        self._sql_message = ""

    def _on_sql_filter_changed(self, _buffer) -> None:
        self._refresh_sql_matches()

    def _move_sql(self, step: int) -> None:
        count = len(self._sql_matches)
        self._sql_index = min(max(self._sql_index + step, 0), max(count - 1, 0))
        self._sql_top = _reveal(
            count, self._sql_index, self._sql_top, self._sql_height
        )
        self._sql_message = ""

    def _page_sql(self, direction: int) -> None:
        self._move_sql(direction * self._sql_height)

    def _sql_choose(self) -> None:
        """Enter on a row of the server list or of the table list."""
        if not self._sql_matches:
            return
        choice = self._sql_by_text.get(self._sql_matches[self._sql_index].text)
        if choice is None:
            return
        kind, first, second = choice
        if kind == "server":
            self._sql_entry = first
            self._sql_start_tables()
            return
        if kind == "new":
            self._sql_create = True
            self._sql_state = "name"
            self._sql_message = ""
            self.sql_name.text = ""
            self.app.layout.focus(self.sql_name)
            return
        if not has_prefix(second, self.settings.sql_table_prefix):
            self._sql_message = (
                "only tables starting with "
                f"{self.settings.sql_table_prefix} can be used"
            )
            return
        self._sql_table = (first, second)
        self._sql_create = False
        self._sql_state = "verify"
        self._sql_message = ""
        self.app.layout.focus(self.sql_filter)

    def _sql_start_tables(self) -> None:
        self._sql_state = "loading"
        self._sql_note = ""
        self._sql_message = ""
        self._sql_items = []
        self._sql_by_text = {}
        self._refresh_sql_matches()
        self.app.create_background_task(self._drain_sql_tables())

    def _sql_list_tables(self, entry: SqlServerEntry) -> list[tuple[str, str]]:
        connection = self._sql_factory(entry)
        try:
            return sqlserver.list_tables(connection)
        finally:
            connection.close()

    async def _drain_sql_tables(self) -> None:
        entry = self._sql_entry
        if entry is None:
            return
        try:
            tables = await asyncio.to_thread(self._sql_list_tables, entry)
        except Exception as exc:
            self._sql_state = "failed"
            self._sql_note = str(exc) or exc.__class__.__name__
            self.app.invalidate()
            return
        if self._sql_entry is not entry:
            return
        self._sql_items = [NEW_TABLE]
        self._sql_by_text = {NEW_TABLE: ("new", None, None)}
        prefix = self.settings.sql_table_prefix
        # The tables this tool made are the ones most likely to be wanted, so
        # they come first; the rest keep the order the server gave.
        for schema, table in sorted(tables, key=lambda item: not has_prefix(item[1], prefix)):
            text = f"{schema}.{table}"
            self._sql_items.append(text)
            self._sql_by_text[text] = ("table", schema, table)
        self._sql_state = "tables"
        self.sql_filter.text = ""
        self._refresh_sql_matches()
        self.app.invalidate()

    def _sql_name_entered(self) -> None:
        """Enter on the name of a new table."""
        try:
            schema, name = split_table_name(self.sql_name.text)
            quote_identifier(schema)
            quote_identifier(name)
        except ValueError as exc:
            self._sql_message = str(exc)
            return
        table = prefixed_name(name, self.settings.sql_table_prefix)
        self._sql_message = ""
        self.app.layout.focus(self.sql_filter)
        # A name that is already in the database is treated like a table
        # picked from the list, so it is verified and never created over.
        wanted = f"{schema}.{table}".casefold()
        for item in self._sql_items:
            if item.casefold() == wanted:
                schema, _, table = item.partition(".")
                self._sql_table = (schema, table)
                self._sql_create = False
                self._sql_state = "verify"
                return
        self._sql_table = (schema, table)
        self._sql_create = True
        self._sql_start_send(recreate=False)

    def _sql_verify(self, yes: bool) -> None:
        """Y or N on the prompt that names a table that already exists."""
        if not yes:
            self._sql_state = "tables"
            self.sql_filter.text = ""
            self._refresh_sql_matches()
            return
        self._sql_state = "mode"
        self._sql_message = ""

    def _sql_choose_recreate(self) -> None:
        """D on the insert choice; only a table with the prefix may be dropped."""
        table = self._sql_table
        prefix = self.settings.sql_table_prefix
        if table is not None and not has_prefix(table[1], prefix):
            self._sql_message = f"only tables starting with {prefix} can be dropped"
            return
        self._sql_start_send(recreate=True)

    def _sql_start_send(self, recreate: bool) -> None:
        self._sql_recreate = recreate
        self._sql_state = "sending"
        self._sql_message = ""
        self._sql_progress = ""
        self.app.create_background_task(self._drain_sql_send())

    def _sql_report_progress(self, done: int, total: int) -> None:
        """Called from the thread that sends, once a batch has gone in."""
        self._sql_progress = f"{done:,} of {total:,} rows"
        self.app.invalidate()

    def _sql_send(self, entry, schema, table, columns, rows) -> sqlserver.Sent:
        connection = self._sql_factory(entry)
        try:
            return sqlserver.send(
                connection,
                schema,
                table,
                columns,
                rows,
                create=self._sql_create,
                recreate=self._sql_recreate,
                prefix=self.settings.sql_table_prefix,
                progress=self._sql_report_progress,
                batch=self.settings.sql_batch_size,
                step=self.settings.sql_text_step,
            )
        finally:
            connection.close()

    async def _drain_sql_send(self) -> None:
        entry = self._sql_entry
        table = self._sql_table
        if entry is None or table is None:
            return
        data = self._output_view.export_table()
        if data is None:
            self._sql_state = "failed"
            self._sql_note = "not a JSON list of records"
            self.app.invalidate()
            return
        columns, rows = data
        try:
            sent = await asyncio.to_thread(
                self._sql_send, entry, table[0], table[1], columns, rows
            )
        except Exception as exc:
            self._sql_state = "failed"
            self._sql_note = str(exc) or exc.__class__.__name__
            self.app.invalidate()
            return
        note = f"sent {sent.rows} rows to {table[0]}.{sent.table}"
        if sent.renamed:
            renamed = ", ".join(f"{old} is {new}" for old, new in sent.renamed)
            note += f" ({renamed})"
        self._output_view.message = note
        self._leave_sql()
        self.app.invalidate()

    def _leave_sql(self) -> None:
        self._view = "output"
        self._sql_state = "idle"
        self._sql_message = ""
        self.app.layout.focus(self.search_field)

    def _sql_title(self) -> str:
        entry = self._sql_entry
        if entry is None:
            return "SQL Server"
        if self._sql_state == "loading":
            return f"SQL Server - {entry.name} (loading)"
        if self._sql_state == "tables":
            return (
                f"SQL Server - {entry.name} "
                f"({len(self._sql_matches)} of {len(self._sql_items)})"
            )
        return f"SQL Server - {entry.name}"

    def _sql_prompt_lines(self) -> list[StyleAndTextTuples]:
        """The lines the SQL box shows when it is not a list.

        Only the lines written here are marked: a line that carries the
        database's or the prefix's own words is left in one style, so nothing
        the server or the settings say is ever read as a key.
        """
        entry = self._sql_entry
        database = entry.database if entry is not None else ""
        table = self._sql_table
        prefix = self.settings.sql_table_prefix
        if self._sql_state == "loading":
            return [[("", f"loading the tables of {database} ...")]]
        if self._sql_state == "failed":
            return [[("", self._sql_note or "the server could not be reached")]]
        if self._sql_state == "name":
            lines: list[StyleAndTextTuples] = [
                [("", f"Name the new table in {database}.")],
                [("", "")],
            ]
            if prefix:
                lines.append([("", f"It is created as {prefix}<name>.")])
            lines.append(
                _hotkey_fragments(
                    "Type a name, or schema.name, then press {Enter}.", ""
                )
            )
            lines.append(_hotkey_fragments("{Esc} cancels.", ""))
            return lines
        if self._sql_state == "verify" and table is not None:
            return [
                [("", f"{table[0]}.{table[1]} already exists in {database}.")],
                [("", "")],
                _hotkey_fragments(
                    "{Y} use it   {N} choose another   {Esc} cancel", ""
                ),
            ]
        if self._sql_state == "mode" and table is not None:
            lines = [
                [("", "How should the rows go in?")],
                [("", "")],
            ]
            if has_prefix(table[1], prefix):
                lines.append(
                    _hotkey_fragments(
                        "{I} insert as is   {D} drop and recreate   {Esc} cancel", ""
                    )
                )
                lines.append(
                    _hotkey_fragments(
                        "{D} removes the table and makes it again from these rows.",
                        "",
                    )
                )
            else:
                lines.append(_hotkey_fragments("{I} insert as is   {Esc} cancel", ""))
                lines.append(
                    [("", f"only tables starting with {prefix} can be dropped")]
                )
            return lines
        if self._sql_state == "sending" and table is not None:
            lines = [f"sending the rows to {table[0]}.{table[1]} ..."]
            if self._sql_progress:
                lines.append(self._sql_progress)
            return [[("", line)] for line in lines]
        return []

    def _sql_dimmed(self, text: str) -> bool:
        """Whether a row of the SQL list is a table the tool may not use."""
        choice = self._sql_by_text.get(text)
        if choice is None or choice[0] != "table":
            return False
        return not has_prefix(choice[2], self.settings.sql_table_prefix)

    def _sql_filter_prompt(self) -> StyleAndTextTuples:
        """What sits in front of the SQL filter box: what may be chosen."""
        prefix = self.settings.sql_table_prefix
        if self._sql_state == "tables" and prefix:
            return [("class:label", f" tables starting with {prefix}: ")]
        return [("class:label", " filter ")]

    def _sql_rows(self, height: int, width: int) -> list[StyleAndTextTuples]:
        self._sql_height = max(1, height)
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
        return [
            _clip_fragments(_indent_fragments(line, "   "), max(1, width - 2))
            for line in self._sql_prompt_lines()[:height]
        ]

    def _sql_status_text(self) -> StyleAndTextTuples:
        return self._status_row([("", " " + self._sql_message)])

    def _sql_hint_text(self) -> StyleAndTextTuples:
        if self._sql_state in ("server", "tables"):
            return _hotkey_fragments(
                " {Enter} choose   {Esc} cancel   {Arrows} move   "
                "{PgUp/PgDn} page   {Ctrl+Q} quit"
            )
        if self._sql_state == "name":
            return _hotkey_fragments(" {Enter} create and send   {Esc} cancel")
        if self._sql_state == "verify":
            return _hotkey_fragments(
                " {Y} use it   {N} choose another   {Esc} cancel"
            )
        if self._sql_state == "mode":
            return _hotkey_fragments(
                " {I} insert as is   {D} drop and recreate   {Esc} cancel"
            )
        return _hotkey_fragments(" {Esc} cancel   {Ctrl+Q} quit")

    def _build_key_bindings(self) -> KeyBindings:
        bindings = KeyBindings()
        main = Condition(lambda: self._view == "main")
        output = Condition(lambda: self._view == "output")
        login = Condition(lambda: self.app.layout.has_focus(self.login_filter))
        history = Condition(lambda: self.app.layout.has_focus(self.history_filter))
        editor = Condition(lambda: self.app.layout.has_focus(self.editor))
        # The completion list of the editor. While the editor holds a list with
        # names in it, Up and Down walk the list instead of moving a line, Tab
        # and Enter take the marked name, and Esc closes the list instead of
        # leaving the editor.
        menu_open = Condition(
            lambda: bool(
                self.editor.buffer.complete_state
                and self.editor.buffer.complete_state.completions
            )
        )
        menu_marked = Condition(
            lambda: self.editor.buffer.complete_state is not None
            and self.editor.buffer.complete_state.complete_index is not None
        )
        many_scripts = Condition(lambda: len(self.settings.scripts) > 1)

        @bindings.add("up", filter=main & (login | history))
        def _up(event):
            self._move_highlight(-1)

        @bindings.add("down", filter=main & (login | history))
        def _down(event):
            self._move_highlight(1)

        # Home and End move the highlight rather than the cursor in the filter.
        @bindings.add("home", filter=main & (login | history))
        @bindings.add("c-home", filter=main & (login | history))
        def _list_home(event):
            self._jump_highlight(False)

        @bindings.add("end", filter=main & (login | history))
        @bindings.add("c-end", filter=main & (login | history))
        def _list_end(event):
            self._jump_highlight(True)

        @bindings.add("pageup", filter=main & (login | history))
        def _list_page_up(event):
            self._page_highlight(-1)

        @bindings.add("pagedown", filter=main & (login | history))
        def _list_page_down(event):
            self._page_highlight(1)

        @bindings.add("enter", filter=main & login)
        def _enter_login(event):
            self._select_login()

        @bindings.add("enter", filter=main & history)
        def _enter_history(event):
            self._select_history()

        # Ctrl+Delete takes the query under the bar out of the history file;
        # Delete on its own still edits the filter line.
        @bindings.add("c-delete", filter=main & history)
        def _delete_history(event):
            self._delete_history_entry()

        @bindings.add("escape", filter=main & history)
        def _escape_history(event):
            self._leave_history()
            self.app.layout.focus(self.login_filter)

        @bindings.add("escape", filter=main & editor & ~menu_open)
        def _escape_editor(event):
            # An empty history has nothing to pick, so the editor goes back to
            # the login box instead of into it.
            if self._history_items:
                self.app.layout.focus(self.history_filter)
                self._preview_history()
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

        @bindings.add("f7", filter=main)
        def _f7(event):
            self.open_fields()

        @bindings.add("f8", filter=main)
        def _f8(event):
            self.open_objects()

        @bindings.add("f2", filter=main & many_scripts)
        def _next_script(event):
            self._script_index = (self._script_index + 1) % len(self.settings.scripts)
            self._refresh_status()

        @bindings.add("c-q")
        def _quit(event):
            self.quit()

        # Eager, so Ctrl+C is never held back as the start of prompt_toolkit's
        # Ctrl+C then > sequence. A held-back key is handed over when the wait
        # runs out, after the key press that follows it has already ended, and
        # the armed quit would be dropped before this handler ever saw it.
        @bindings.add("c-c", eager=True)
        def _copy_or_quit(event):
            self._ctrl_c(event)

        table = Condition(lambda: self._output_view.table)

        @bindings.add("enter", filter=output & ~table)
        def _next_match(event):
            self._output_view.next_match()

        @bindings.add("enter", filter=output & table)
        def _open_cell(event):
            self.open_cell()

        @bindings.add("f8", filter=output)
        def _find_next(event):
            self._output_view.next_match()

        @bindings.add("s-tab", filter=output)
        @bindings.add("escape", "f8", filter=output)
        def _find_previous(event):
            self._output_view.previous_match()

        @bindings.add("f3", filter=output)
        def _regex(event):
            self._output_view.toggle_regex()

        @bindings.add("f2", filter=output)
        def _match_case(event):
            self._output_view.toggle_match_case()

        @bindings.add("f4", filter=output)
        def _hide(event):
            self._output_view.toggle_hide()

        @bindings.add("f5", filter=output)
        def _table(event):
            self._output_view.toggle_table()

        # Ctrl+R used to be regex. It is dropped, and bound to nothing so that
        # prompt_toolkit's own reverse incremental search does not start in
        # the Find line.
        @bindings.add("c-r", filter=output)
        def _no_regex_key(event):
            pass

        # While the table is on the arrows move the bar between the cells, so
        # they no longer scroll the text or move the cursor in the Find line.
        @bindings.add("up", filter=output & table)
        def _bar_up(event):
            self._output_view.select_row(-1)

        @bindings.add("down", filter=output & table)
        def _bar_down(event):
            self._output_view.select_row(1)

        @bindings.add("left", filter=output & table)
        def _bar_left(event):
            self._output_view.select_column(-1)

        @bindings.add("right", filter=output & table)
        def _bar_right(event):
            self._output_view.select_column(1)

        @bindings.add("s-left", filter=output & table)
        def _bar_extend_left(event):
            self._output_view.extend_column(-1)

        @bindings.add("s-right", filter=output & table)
        def _bar_extend_right(event):
            self._output_view.extend_column(1)

        @bindings.add("c-right", filter=output & table)
        def _grow_column(event):
            self._output_view.grow_column()

        @bindings.add("c-left", filter=output & table)
        def _shrink_column(event):
            self._output_view.shrink_column()

        # Windows Terminal binds Ctrl+0 to its own reset-font-size action and
        # never passes the key on, so F9 does the same job and always arrives.
        @bindings.add("c-0", filter=output & table)
        @bindings.add("f9", filter=output & table)
        def _reset_column(event):
            self._output_view.reset_column()

        @bindings.add("f10", filter=output & table)
        def _cycle_filter(event):
            self._output_view.cycle_filter()

        @bindings.add("f1", filter=output & table)
        def _cycle_sort(event):
            self._output_view.cycle_sort()

        @bindings.add("f6", filter=output & table)
        def _all_columns(event):
            self._output_view.toggle_search_scope()

        @bindings.add("f12", filter=output & table)
        def _clear_filters(event):
            self._output_view.clear_filters()

        @bindings.add("c-n", filter=output & table)
        def _non_ascii_rows(event):
            self._output_view.toggle_non_ascii()

        @bindings.add("pageup", filter=output & table)
        def _bar_page_up(event):
            self._output_view.select_page(-1)

        @bindings.add("pagedown", filter=output & table)
        def _bar_page_down(event):
            self._output_view.select_page(1)

        @bindings.add("home", filter=output & table)
        def _bar_first_column(event):
            self._output_view.select_column_edge(False)

        @bindings.add("end", filter=output & table)
        def _bar_last_column(event):
            self._output_view.select_column_edge(True)

        # Ctrl+Home and Ctrl+End are the row keys in the table, because Home
        # and End already move across the columns.
        @bindings.add("c-home", filter=output & table)
        def _bar_first_row(event):
            self._output_view.select_row_edge(False)

        @bindings.add("c-end", filter=output & table)
        def _bar_last_row(event):
            self._output_view.select_row_edge(True)

        @bindings.add("c-s", filter=output)
        def _save(event):
            self._save_offer = True

        @bindings.add("c-x", filter=output)
        def _stop(event):
            self.stop_run()

        @bindings.add("escape", filter=output)
        def _back(event):
            self._leave_output()

        @bindings.add("up", filter=output & ~table)
        def _scroll_up(event):
            self._output_view.scroll(-1)

        @bindings.add("down", filter=output & ~table)
        def _scroll_down(event):
            self._output_view.scroll(1)

        @bindings.add("pageup", filter=output & ~table)
        def _page_up(event):
            self._output_view.scroll_page(-1)

        @bindings.add("pagedown", filter=output & ~table)
        def _page_down(event):
            self._output_view.scroll_page(1)

        # Home and End move the output rather than the cursor in the Find line.
        @bindings.add("home", filter=output & ~table)
        @bindings.add("c-home", filter=output & ~table)
        def _output_home(event):
            self._output_view.scroll_home()

        @bindings.add("end", filter=output & ~table)
        @bindings.add("c-end", filter=output & ~table)
        def _output_end(event):
            self._output_view.scroll_end()

        # The field picker. The application-level keys win over the filter
        # line's own, so Space ticks and Enter inserts instead of being typed.
        fields = Condition(lambda: self._view == "fields")

        @bindings.add("up", filter=fields)
        def _fields_up(event):
            self._move_field(-1)

        @bindings.add("down", filter=fields)
        def _fields_down(event):
            self._move_field(1)

        @bindings.add("left", filter=fields)
        def _fields_left(event):
            self._move_field_column(-1)

        @bindings.add("right", filter=fields)
        def _fields_right(event):
            self._move_field_column(1)

        @bindings.add("home", filter=fields)
        @bindings.add("c-home", filter=fields)
        def _fields_home(event):
            self._jump_field(False)

        @bindings.add("end", filter=fields)
        @bindings.add("c-end", filter=fields)
        def _fields_end(event):
            self._jump_field(True)

        @bindings.add("pageup", filter=fields)
        def _fields_page_up(event):
            self._page_field(-1)

        @bindings.add("pagedown", filter=fields)
        def _fields_page_down(event):
            self._page_field(1)

        @bindings.add("c-a", filter=fields)
        def _fields_toggle_all(event):
            self._toggle_all_fields()

        @bindings.add(" ", filter=fields)
        def _fields_tick(event):
            self._toggle_field()

        @bindings.add("enter", filter=fields)
        def _fields_insert(event):
            self._insert_fields()

        @bindings.add("escape", filter=fields)
        def _fields_cancel(event):
            self._leave_fields()

        @bindings.add("f5", filter=fields)
        def _fields_refresh(event):
            self.refresh_fields()

        @bindings.add("f7", filter=fields)
        def _fields_all_columns(event):
            self._toggle_fields_scope()

        # The objects picker. The application-level keys win over the filter
        # line's own, so the keys below move the bar instead of being typed.
        objects = Condition(lambda: self._view == "objects")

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

        @bindings.add("s-left", filter=objects)
        def _objects_extend_left(event):
            self._extend_object_column(-1)

        @bindings.add("s-right", filter=objects)
        def _objects_extend_right(event):
            self._extend_object_column(1)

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

        @bindings.add("pageup", filter=objects)
        def _objects_page_up(event):
            self._page_object(-1)

        @bindings.add("pagedown", filter=objects)
        def _objects_page_down(event):
            self._page_object(1)

        @bindings.add("enter", filter=objects)
        def _objects_choose(event):
            self._choose_object()

        @bindings.add("escape", filter=objects)
        def _objects_cancel(event):
            self._leave_objects()

        @bindings.add("f5", filter=objects)
        def _objects_refresh(event):
            self.refresh_objects()

        @bindings.add("f1", filter=objects)
        def _objects_sort(event):
            self._cycle_object_sort()

        @bindings.add("f7", filter=objects)
        def _objects_all_columns(event):
            self._toggle_objects_scope()

        # The cell dialog. The catch-all keeps every other key out of the
        # Find line while the dialog is open; the named keys below still win.
        cell = Condition(lambda: self._view == "cell")

        @bindings.add("up", filter=cell)
        def _cell_up(event):
            self._move_cell_cursor_line(-1)

        @bindings.add("down", filter=cell)
        def _cell_down(event):
            self._move_cell_cursor_line(1)

        @bindings.add("left", filter=cell)
        def _cell_left(event):
            self._move_cell_cursor(-1)

        @bindings.add("right", filter=cell)
        def _cell_right(event):
            self._move_cell_cursor(1)

        @bindings.add("home", filter=cell)
        def _cell_line_home(event):
            self._jump_cell_cursor(False)

        @bindings.add("end", filter=cell)
        def _cell_line_end(event):
            self._jump_cell_cursor(True)

        @bindings.add("pageup", filter=cell)
        def _cell_page_up(event):
            self._page_cell_cursor(-1)

        @bindings.add("pagedown", filter=cell)
        def _cell_page_down(event):
            self._page_cell_cursor(1)

        @bindings.add("enter", filter=cell)
        @bindings.add("escape", filter=cell)
        def _cell_close(event):
            self.close_cell()

        @bindings.add("c-home", filter=cell)
        def _cell_home(event):
            self._jump_cell_cursor_edge(False)

        @bindings.add("c-end", filter=cell)
        def _cell_end(event):
            self._jump_cell_cursor_edge(True)

        @bindings.add("<any>", filter=cell)
        def _cell_ignore(event):
            pass

        # Sending the table to SQL Server. The prompts take a single key and
        # every other key is swallowed, so it cannot reach the filter line.
        sql = Condition(lambda: self._view == "sql")
        sql_list = Condition(
            lambda: self._view == "sql" and self._sql_state in ("server", "tables")
        )
        sql_naming = Condition(
            lambda: self._view == "sql" and self._sql_state == "name"
        )
        sql_verify = Condition(
            lambda: self._view == "sql" and self._sql_state == "verify"
        )
        sql_mode = Condition(
            lambda: self._view == "sql" and self._sql_state == "mode"
        )

        @bindings.add("up", filter=sql_list)
        def _sql_up(event):
            self._move_sql(-1)

        @bindings.add("down", filter=sql_list)
        def _sql_down(event):
            self._move_sql(1)

        @bindings.add("pageup", filter=sql_list)
        def _sql_page_up(event):
            self._page_sql(-1)

        @bindings.add("pagedown", filter=sql_list)
        def _sql_page_down(event):
            self._page_sql(1)

        @bindings.add("enter", filter=sql_list)
        def _sql_enter(event):
            self._sql_choose()

        @bindings.add("enter", filter=sql_naming)
        def _sql_name_enter(event):
            self._sql_name_entered()

        @bindings.add("<any>", filter=sql_verify | sql_mode)
        def _sql_ignore(event):
            pass

        @bindings.add("y", filter=sql_verify)
        @bindings.add("Y", filter=sql_verify)
        def _sql_yes(event):
            self._sql_verify(True)

        @bindings.add("n", filter=sql_verify)
        @bindings.add("N", filter=sql_verify)
        def _sql_no(event):
            self._sql_verify(False)

        @bindings.add("i", filter=sql_mode)
        @bindings.add("I", filter=sql_mode)
        def _sql_insert(event):
            self._sql_start_send(recreate=False)

        @bindings.add("d", filter=sql_mode)
        @bindings.add("D", filter=sql_mode)
        def _sql_recreate(event):
            self._sql_choose_recreate()

        @bindings.add("escape", filter=sql)
        def _sql_cancel(event):
            self._leave_sql()

        # The cursor keys of the text boxes. A binding with fewer <any> parts
        # beats a catch-all whatever order they were added in, so the views and
        # the prompts that must keep a key are left out by the filter here.
        text_boxes = (
            self.login_filter,
            self.history_filter,
            self.editor,
            self.search_field,
            self.fields_filter,
            self.objects_filter,
            self.sql_filter,
            self.sql_name,
        )
        in_text_box = Condition(
            lambda: any(self.app.layout.has_focus(box) for box in text_boxes)
        )
        text_keys = in_text_box & Condition(
            lambda: self._view not in ("output", "cell")
            and not (self._view == "sql" and self._sql_state in ("verify", "mode"))
        )

        @bindings.add("c-left", filter=text_keys)
        def _word_left(event):
            move_word(event.current_buffer, -1)

        @bindings.add("c-right", filter=text_keys)
        def _word_right(event):
            move_word(event.current_buffer, 1)

        @bindings.add("up", filter=main & editor & ~menu_open)
        def _editor_up(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, -1)

        @bindings.add("down", filter=main & editor & ~menu_open)
        def _editor_down(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, 1)

        @bindings.add("up", filter=main & editor & menu_open)
        def _menu_up(event):
            self.editor.buffer.complete_previous()

        @bindings.add("down", filter=main & editor & menu_open)
        def _menu_down(event):
            self.editor.buffer.complete_next()

        @bindings.add("c-i", filter=main & editor)
        def _menu_tab(event):
            buffer = self.editor.buffer
            state = buffer.complete_state
            if state is not None and state.complete_index is not None:
                self._take_completion()
            elif state is not None and state.completions:
                buffer.complete_next()
            else:
                buffer.start_completion(select_first=True)

        @bindings.add("enter", filter=main & editor & menu_marked)
        def _menu_enter(event):
            self._take_completion()

        @bindings.add("escape", filter=main & editor & menu_open)
        def _menu_escape(event):
            self.editor.buffer.complete_state = None

        @bindings.add("pageup", filter=main & editor & menu_open)
        def _menu_page_up(event):
            self._page_completion(-1)

        @bindings.add("pagedown", filter=main & editor & menu_open)
        def _menu_page_down(event):
            self._page_completion(1)

        # Ctrl+Space, which Windows sends as c-@. prompt_toolkit's own binding
        # for that key starts a selection, which is no use in the query.
        @bindings.add("c-@", filter=main & editor)
        def _menu_ctrl_space(event):
            if self.editor.buffer.complete_state is None:
                self.editor.buffer.start_completion(select_first=True)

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

        @bindings.add("s", filter=output & offering)
        @bindings.add("S", filter=output & offering)
        def _save_sql(event):
            self._save_offer = False
            self.open_sql()

        @bindings.add("escape", filter=output & offering)
        @bindings.add("<any>", filter=output & offering)
        def _cancel_save(event):
            self._save_offer = False

        # The Windows console reports its own mouse events, with the modifier
        # flags prompt_toolkit's own binding drops.
        @bindings.add(Keys.WindowsMouseEvent)
        def _windows_mouse(event):
            return windows_mouse(event.app, event.data)

        return bindings


def _config_action_text(path: Path, message: str, note: str) -> StyleAndTextTuples:
    """The configuration-problem screen: the problem, then the keys that answer it."""
    parts: StyleAndTextTuples = [("", f" {path}\n\n {message}\n\n")]
    if note:
        parts.append(("class:status.warn", f" {note}\n\n"))
    parts.extend(
        _hotkey_fragments(" {R} retry   {O} open config folder   any other key exit", "")
    )
    return parts

def ask_config_action(path: Path, message: str, input=None, output=None) -> str:
    """Show a configuration problem and return "retry" or "exit"."""
    state = {"choice": "exit", "note": ""}

    def text() -> StyleAndTextTuples:
        return _config_action_text(path, message, state["note"])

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
