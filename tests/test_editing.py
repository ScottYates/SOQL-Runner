"""Tests for the two cursor rules the text boxes share."""

import unittest

from prompt_toolkit.buffer import Buffer

from soqlrunner.editing import move_word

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
