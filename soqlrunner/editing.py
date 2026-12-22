"""The two cursor rules the text boxes share.

Both take a prompt_toolkit buffer and move its cursor. Neither knows about
keys or views, so the rules can be read and tested on their own.
"""

from __future__ import annotations

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.layout.containers import Window


def move_word(buffer: Buffer, step: int) -> None:
    """Put the cursor at the start of the previous or the next word.

    A step of -1 is Ctrl+Left and a step of 1 is Ctrl+Right, the way Windows
    does it. The cursor stays where it is when there is no word left in that
    direction.
    """
    document = buffer.document
    if step < 0:
        offset = document.find_previous_word_beginning(count=1)
    else:
        offset = document.find_next_word_beginning(count=1)
    if offset is None:
        return
    buffer.cursor_position += offset


def move_wrapped_line(buffer: Buffer, window: Window, step: int) -> None:
    """Move the cursor one display line up or down, keeping its column.

    A long query is one line of text that the box wraps over several display
    lines, so moving by line of text does nothing there. The window's render
    record says where each display line starts: the cursor goes to the same
    column on the line above or below, clamped to the end of that line.

    Without a record, or when the line the cursor is on or the line it would
    move to is not in the record, the cursor moves by line of text instead.
    """
    info = window.render_info
    if info is None:
        _move_text_line(buffer, step)
        return
    document = buffer.document
    row = document.cursor_position_row
    column = document.cursor_position_col
    lines = [
        info.visible_line_to_row_col[key]
        for key in sorted(info.visible_line_to_row_col)
    ]
    current = None
    for index, (line_row, start) in enumerate(lines):
        if line_row == row and start <= column:
            current = index
    if current is None:
        _move_text_line(buffer, step)
        return
    target = current + step
    if not 0 <= target < len(lines):
        _move_text_line(buffer, step)
        return
    target_row, target_start = lines[target]
    offset = column - lines[current][1]
    if target + 1 < len(lines) and lines[target + 1][0] == target_row:
        # The line goes on below, so its last place is one before that start.
        limit = lines[target + 1][1] - 1
    else:
        limit = len(document.lines[target_row])
    limit = max(limit, target_start)
    new_column = max(target_start, min(target_start + offset, limit))
    buffer.preferred_column = None
    buffer.cursor_position = document.translate_row_col_to_index(
        target_row, new_column
    )


def _move_text_line(buffer: Buffer, step: int) -> None:
    """Move the cursor one line of text up or down, keeping its column."""
    if step < 0:
        buffer.cursor_up()
    else:
        buffer.cursor_down()
