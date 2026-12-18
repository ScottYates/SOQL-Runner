"""Tests for the Windows key input that can see Ctrl+Enter."""

import os
import sys
import tempfile
import unittest

from prompt_toolkit.keys import Keys

from soqlrunner.console_input import (
    ALT_PRESSED,
    CTRL_PRESSED,
    NUMLOCK_ON,
    SHIFT_PRESSED,
    VK_F3,
    ctrl_digit_presses,
    key_log,
    shift_f3_presses,
)

if sys.platform == "win32":
    from prompt_toolkit.input import win32 as win32_input
    from prompt_toolkit.input.win32 import ConsoleInputReader
    from prompt_toolkit.win32_types import KEY_EVENT_RECORD

    from soqlrunner.console_input import CtrlEnterReader, KeyRecordRawMode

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

    def test_shift_f3_in_the_reader_becomes_escape_then_f3(self):
        keys = self.keys_for(
            virtual_key=VK_F3,
            char="\x00",
            control_state=ConsoleInputReader.SHIFT_PRESSED,
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.F3])


@unittest.skipUnless(sys.platform == "win32", "Windows console input only")
class KeyRecordRawModeTest(unittest.TestCase):
    """The raw mode has to take the VT input flag off the console.

    The console turns key presses into VT sequences while that flag is on,
    and a VT sequence carries no modifier flags, so Ctrl+Enter would arrive
    as a plain Enter.
    """

    ENABLE_ECHO_INPUT = 0x0004
    ENABLE_LINE_INPUT = 0x0002
    ENABLE_PROCESSED_INPUT = 0x0001
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200

    def setUp(self):
        self.kernel32 = win32_input.windll.kernel32
        self._saved = {
            name: getattr(self.kernel32, name)
            for name in ("GetStdHandle", "GetConsoleMode", "SetConsoleMode")
        }
        self.addCleanup(self._restore)
        self.mode = 0
        self.modes = []

    def _restore(self):
        for name, function in self._saved.items():
            setattr(self.kernel32, name, function)

    def _patch_kernel(self, original_mode):
        """A console that remembers its mode, without a real console."""

        def get_std_handle(_which):
            return 0

        def get_console_mode(_handle, mode_ptr):
            mode_ptr[0] = self.mode
            return 1

        def set_console_mode(_handle, mode):
            self.mode = mode.value if hasattr(mode, "value") else int(mode)
            self.modes.append(self.mode)
            return 1

        self.mode = original_mode
        self.modes = []
        self.kernel32.GetStdHandle = get_std_handle
        self.kernel32.GetConsoleMode = get_console_mode
        self.kernel32.SetConsoleMode = set_console_mode

    def test_the_vt_input_flag_is_cleared_while_raw_mode_runs(self):
        original = (
            self.ENABLE_ECHO_INPUT
            | self.ENABLE_LINE_INPUT
            | self.ENABLE_PROCESSED_INPUT
            | self.ENABLE_VIRTUAL_TERMINAL_INPUT
        )
        self._patch_kernel(original)

        with KeyRecordRawMode():
            raw_mode = self.mode

        self.assertEqual(raw_mode & self.ENABLE_VIRTUAL_TERMINAL_INPUT, 0)
        self.assertEqual(
            raw_mode
            & (
                self.ENABLE_ECHO_INPUT
                | self.ENABLE_LINE_INPUT
                | self.ENABLE_PROCESSED_INPUT
            ),
            0,
        )
        self.assertEqual(self.mode, original)


class ShiftF3Test(unittest.TestCase):
    """Shift+F3 has to be told from F3 before the interface can bind both."""

    def test_shift_f3_is_escape_then_f3(self):
        presses = shift_f3_presses(VK_F3, SHIFT_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Escape, Keys.F3])

    def test_f3_on_its_own_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, 0))

    def test_another_key_with_shift_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(0x41, SHIFT_PRESSED))

    def test_ctrl_shift_f3_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, SHIFT_PRESSED | CTRL_PRESSED))

    def test_alt_shift_f3_is_left_alone(self):
        self.assertIsNone(shift_f3_presses(VK_F3, SHIFT_PRESSED | ALT_PRESSED))


class KeyLogTest(unittest.TestCase):
    """The temporary key log writes only when the variable names a file."""

    def test_nothing_is_written_without_the_variable(self):
        os.environ.pop("SOQL_RUNNER_KEYLOG", None)

        key_log("ignored")

    def test_a_line_is_appended_when_the_variable_is_set(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "keys.log")
            os.environ["SOQL_RUNNER_KEYLOG"] = path
            try:
                key_log("one")
                key_log("two")
            finally:
                os.environ.pop("SOQL_RUNNER_KEYLOG", None)

            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), "one\ntwo\n")


class CtrlDigitTest(unittest.TestCase):
    """Ctrl with a digit has to be turned into a press before it can be bound."""

    def test_ctrl_0_is_control_0(self):
        presses = ctrl_digit_presses(0x30, CTRL_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Control0])

    def test_ctrl_9_is_control_9(self):
        presses = ctrl_digit_presses(0x39, CTRL_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Control9])

    def test_ctrl_numpad_0_with_numlock_is_control_0(self):
        presses = ctrl_digit_presses(0x60, CTRL_PRESSED | NUMLOCK_ON)

        self.assertEqual([press.key for press in presses], [Keys.Control0])

    def test_ctrl_numpad_9_with_numlock_is_control_9(self):
        presses = ctrl_digit_presses(0x69, CTRL_PRESSED | NUMLOCK_ON)

        self.assertEqual([press.key for press in presses], [Keys.Control9])

    def test_ctrl_numpad_0_without_numlock_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x60, CTRL_PRESSED))

    def test_a_numpad_digit_without_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x60, NUMLOCK_ON))

    def test_a_digit_without_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, 0))

    def test_another_key_with_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x41, CTRL_PRESSED))

    def test_ctrl_shift_0_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, CTRL_PRESSED | SHIFT_PRESSED))

    def test_ctrl_alt_0_is_left_alone(self):
        self.assertIsNone(ctrl_digit_presses(0x30, CTRL_PRESSED | ALT_PRESSED))
