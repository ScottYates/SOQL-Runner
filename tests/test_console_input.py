"""Tests for the Windows key input that can see Ctrl+Enter."""

import sys
import unittest

if sys.platform == "win32":
    from prompt_toolkit.input.win32 import ConsoleInputReader
    from prompt_toolkit.keys import Keys
    from prompt_toolkit.win32_types import KEY_EVENT_RECORD

    from soqlrunner.console_input import CtrlEnterReader

VK_RETURN = 0x0D


def make_record(virtual_key=VK_RETURN, char="\r", control_state=0, key_down=True):
    """A console key record, built by hand so no console is needed."""
    record = KEY_EVENT_RECORD()
    record.KeyDown = 1 if key_down else 0
    record.RepeatCount = 1
    record.VirtualKeyCode = virtual_key
    record.VirtualScanCode = 0
    record.uChar.UnicodeChar = char
    record.ControlKeyState = control_state
    return record


@unittest.skipUnless(sys.platform == "win32", "Windows console input only")
class CtrlEnterReaderTest(unittest.TestCase):
    def setUp(self):
        # The reader is never attached to a console here, so it is built
        # without its constructor. _event_to_key_presses only reads class
        # attributes.
        self.reader = CtrlEnterReader.__new__(CtrlEnterReader)

    def keys_for(self, **kwargs):
        record = make_record(**kwargs)
        return CtrlEnterReader._event_to_key_presses(self.reader, record)

    def test_left_ctrl_enter_becomes_meta_enter(self):
        keys = self.keys_for(control_state=ConsoleInputReader.LEFT_CTRL_PRESSED)

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_right_ctrl_enter_becomes_meta_enter(self):
        keys = self.keys_for(control_state=ConsoleInputReader.RIGHT_CTRL_PRESSED)

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_a_carriage_return_with_ctrl_is_caught_too(self):
        keys = self.keys_for(
            char="\r", control_state=ConsoleInputReader.LEFT_CTRL_PRESSED
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_a_line_feed_with_ctrl_is_caught_too(self):
        keys = self.keys_for(
            char="\n", control_state=ConsoleInputReader.LEFT_CTRL_PRESSED
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.ControlJ])

    def test_plain_enter_is_left_to_the_base_class(self):
        keys = self.keys_for()

        self.assertEqual([key.key for key in keys], [Keys.ControlM])

    def test_another_key_with_ctrl_is_left_to_the_base_class(self):
        keys = self.keys_for(
            virtual_key=0x41,
            char="a",
            control_state=ConsoleInputReader.LEFT_CTRL_PRESSED,
        )

        self.assertEqual([key.key for key in keys], ["a"])
