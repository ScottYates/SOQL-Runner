"""The two cursor rules the text boxes share.

Both take a prompt_toolkit buffer and move its cursor. Neither knows about
keys or views, so the rules can be read and tested on their own.
"""

from __future__ import annotations

from prompt_toolkit.buffer import Buffer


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
