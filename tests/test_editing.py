"""Tests for the two cursor rules the text boxes share."""

import unittest

from prompt_toolkit.buffer import Buffer
from prompt_toolkit.layout.containers import ScrollOffsets, Window, WindowRenderInfo
from prompt_toolkit.layout.controls import BufferControl, UIContent

from soqlrunner.editing import move_wrapped_line, move_word

TEXT = "SELECT Id, Name FROM Account"


def buffer_at(text, position):
    """A buffer holding the text with the cursor at the position."""
    buffer = Buffer()
    buffer.text = text
    buffer.cursor_position = position
    return buffer


class MoveWordTest(unittest.TestCase):
    def test_a_step_right_goes_to_the_start_of_the_next_word(self):
        buffer = buffer_at(TEXT, 0)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index("Id"))

    def test_a_step_right_from_inside_a_word_leaves_the_word(self):
        buffer = buffer_at(TEXT, 3)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index("Id"))

    def test_a_step_right_stops_at_the_end_of_the_text(self):
        buffer = buffer_at(TEXT, len(TEXT))

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, len(TEXT))

    def test_a_step_left_goes_to_the_start_of_the_previous_word(self):
        buffer = buffer_at(TEXT, TEXT.index("Account"))

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, TEXT.index("FROM"))

    def test_a_step_left_from_inside_a_word_goes_to_its_start(self):
        buffer = buffer_at(TEXT, 3)

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)

    def test_a_step_left_stops_at_the_start_of_the_text(self):
        buffer = buffer_at(TEXT, 0)

        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)

    def test_a_comma_counts_as_a_word(self):
        buffer = buffer_at(TEXT, TEXT.index("Id"))

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, TEXT.index(","))

    def test_a_step_crosses_a_line_break(self):
        buffer = buffer_at("one\ntwo", 0)

        move_word(buffer, 1)

        self.assertEqual(buffer.cursor_position, 4)

    def test_nothing_happens_without_a_word(self):
        buffer = buffer_at("", 0)

        move_word(buffer, 1)
        move_word(buffer, -1)

        self.assertEqual(buffer.cursor_position, 0)


def window_with(buffer, record):
    """A window whose render record says where each display line starts."""
    window = Window(BufferControl(buffer))
    window.render_info = WindowRenderInfo(
        window=window,
        ui_content=UIContent(),
        horizontal_scroll=0,
        vertical_scroll=0,
        window_width=5,
        window_height=5,
        configured_scroll_offsets=ScrollOffsets(),
        visible_line_to_row_col=record,
        rowcol_to_yx={},
        x_offset=0,
        y_offset=0,
        wrap_lines=True,
    )
    return window


class MoveWrappedLineTest(unittest.TestCase):
    def test_a_step_down_keeps_the_column(self):
        buffer = buffer_at("abcdefghijklmno", 7)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 10)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 12)

    def test_a_step_up_keeps_the_column(self):
        buffer = buffer_at("abcdefghijklmno", 12)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 10)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 7)

    def test_a_column_past_the_end_of_the_target_line_is_clamped(self):
        buffer = buffer_at("abcdefghijkl", 11)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5), 2: (0, 6)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 5)

    def test_a_step_moves_to_the_next_line_of_text(self):
        buffer = buffer_at("abcdefghij\nklmnopqrst", 7)
        window = window_with(
            buffer, {0: (0, 0), 1: (0, 5), 2: (1, 0), 3: (1, 5)}
        )

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 13)

    def test_up_on_the_first_display_line_does_nothing(self):
        buffer = buffer_at("abcdefghijkl", 2)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5)})

        move_wrapped_line(buffer, window, -1)

        self.assertEqual(buffer.cursor_position, 2)

    def test_down_on_the_last_display_line_does_nothing(self):
        buffer = buffer_at("abcdefghijkl", 7)
        window = window_with(buffer, {0: (0, 0), 1: (0, 5)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 7)

    def test_without_a_record_it_moves_by_line_of_text(self):
        buffer = buffer_at("one\ntwo", 1)
        window = Window(BufferControl(buffer))

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 5)

    def test_when_the_cursor_line_is_not_in_the_record_it_moves_by_line_of_text(self):
        buffer = buffer_at("one\ntwo", 1)
        window = window_with(buffer, {0: (1, 0)})

        move_wrapped_line(buffer, window, 1)

        self.assertEqual(buffer.cursor_position, 5)
