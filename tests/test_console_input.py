"""Tests for the Windows key input that can see Ctrl+Enter."""

import sys
import unittest
from collections import defaultdict
from types import SimpleNamespace

from prompt_toolkit.data_structures import Point
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import MouseButton, MouseEventType, MouseModifier

from soqlrunner.console_input import (
    ALT_PRESSED,
    CTRL_PRESSED,
    ENABLE_MOUSE_INPUT,
    ENABLE_QUICK_EDIT_MODE,
    NUMLOCK_ON,
    SHIFT_PRESSED,
    VK_F8,
    VK_SPACE,
    ConsoleMouseInput,
    console_mouse_input,
    ctrl_digit_presses,
    ctrl_space_presses,
    mouse_aware,
    mouse_data_with_state,
    mouse_input_mode,
    shift_f8_presses,
    windows_mouse,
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

    def test_shift_f8_in_the_reader_becomes_escape_then_f8(self):
        keys = self.keys_for(
            virtual_key=VK_F8,
            char="\x00",
            control_state=ConsoleInputReader.SHIFT_PRESSED,
        )

        self.assertEqual([key.key for key in keys], [Keys.Escape, Keys.F8])

    def test_ctrl_space_in_the_reader_becomes_control_at(self):
        keys = self.keys_for(
            virtual_key=VK_SPACE,
            char="\x00",
            control_state=ConsoleInputReader.LEFT_CTRL_PRESSED,
        )

        self.assertEqual([key.key for key in keys], [Keys.ControlAt])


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


class ShiftF8Test(unittest.TestCase):
    """Shift+F8 has to be told from F8 before the interface can bind both."""

    def test_shift_f8_is_escape_then_f8(self):
        presses = shift_f8_presses(VK_F8, SHIFT_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.Escape, Keys.F8])

    def test_f8_on_its_own_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, 0))

    def test_another_key_with_shift_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(0x41, SHIFT_PRESSED))

    def test_ctrl_shift_f8_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, SHIFT_PRESSED | CTRL_PRESSED))

    def test_alt_shift_f8_is_left_alone(self):
        self.assertIsNone(shift_f8_presses(VK_F8, SHIFT_PRESSED | ALT_PRESSED))

    def test_shift_f3_is_no_longer_special(self):
        self.assertIsNone(shift_f8_presses(0x72, SHIFT_PRESSED))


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


class CtrlSpaceTest(unittest.TestCase):
    """Ctrl+Space has to be turned into a press before it can be bound."""

    def test_ctrl_space_is_control_at(self):
        presses = ctrl_space_presses(VK_SPACE, CTRL_PRESSED)

        self.assertEqual([press.key for press in presses], [Keys.ControlAt])

    def test_a_space_without_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_space_presses(VK_SPACE, 0))

    def test_another_key_with_ctrl_is_left_alone(self):
        self.assertIsNone(ctrl_space_presses(0x41, CTRL_PRESSED))

    def test_ctrl_shift_space_is_left_alone(self):
        self.assertIsNone(ctrl_space_presses(VK_SPACE, CTRL_PRESSED | SHIFT_PRESSED))

    def test_ctrl_alt_space_is_left_alone(self):
        self.assertIsNone(ctrl_space_presses(VK_SPACE, CTRL_PRESSED | ALT_PRESSED))


class MouseInputModeTest(unittest.TestCase):
    """The console only hands mouse events over when Quick Edit is off."""

    OTHER = 0x0001

    def test_mouse_input_is_turned_on_and_quick_edit_off(self):
        mode = mouse_input_mode(True, ENABLE_QUICK_EDIT_MODE | self.OTHER)

        self.assertEqual(mode & ENABLE_MOUSE_INPUT, ENABLE_MOUSE_INPUT)
        self.assertEqual(mode & ENABLE_QUICK_EDIT_MODE, 0)
        self.assertEqual(mode & self.OTHER, self.OTHER)

    def test_mouse_input_is_turned_off_again(self):
        mode = mouse_input_mode(False, ENABLE_MOUSE_INPUT | self.OTHER)

        self.assertEqual(mode & ENABLE_MOUSE_INPUT, 0)
        self.assertEqual(mode & self.OTHER, self.OTHER)


class ConsoleMouseInputTest(unittest.TestCase):
    """The switch remembers the mode, so it can put it back."""

    def setUp(self):
        self.mode = 0x0001
        self.written = []
        self.switch = ConsoleMouseInput(lambda: self.mode, self.written.append)

    def test_turning_it_on_writes_the_mode_once(self):
        self.switch.set(True)

        self.assertEqual(self.written, [ENABLE_MOUSE_INPUT | 0x0001])

    def test_turning_it_on_twice_keeps_the_first_mode(self):
        self.switch.set(True)
        self.mode = 0x0002  # something else moved the console on meanwhile

        self.switch.set(True)

        self.assertEqual(len(self.written), 1)

    def test_turning_it_off_puts_the_mode_back(self):
        self.switch.set(True)

        self.switch.set(False)

        self.assertEqual(self.written[-1], 0x0001)

    def test_turning_it_off_twice_writes_nothing_more(self):
        self.switch.set(True)
        self.switch.set(False)

        self.switch.set(False)

        self.assertEqual(len(self.written), 2)

    def test_turning_it_off_without_on_writes_nothing(self):
        self.switch.set(False)

        self.assertEqual(self.written, [])


class MouseAwareOutputTest(unittest.TestCase):
    """The output's own mouse support still runs."""

    class FakeOutput:
        def __init__(self):
            self.calls = []

        def enable_mouse_support(self):
            self.calls.append("enable")

        def disable_mouse_support(self):
            self.calls.append("disable")

    class FakeSwitch:
        def __init__(self):
            self.calls = []

        def set(self, on):
            self.calls.append(on)

    def test_enabling_asks_the_console_as_well(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()
        mouse_aware(output, switch)

        output.enable_mouse_support()

        self.assertEqual(switch.calls, [True])
        self.assertEqual(output.calls, ["enable"])

    def test_disabling_puts_the_console_back(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()
        mouse_aware(output, switch)

        output.disable_mouse_support()

        self.assertEqual(switch.calls, [False])
        self.assertEqual(output.calls, ["disable"])

    def test_the_output_stays_the_same_object(self):
        output, switch = self.FakeOutput(), self.FakeSwitch()

        self.assertIs(mouse_aware(output, switch), output)


class MouseDataWithStateTest(unittest.TestCase):
    def test_the_state_is_added_to_the_data(self):
        self.assertEqual(
            mouse_data_with_state("LEFT;MOUSE_DOWN;7;5", CTRL_PRESSED),
            f"LEFT;MOUSE_DOWN;7;5;{CTRL_PRESSED}",
        )


class WindowsMouseTest(unittest.TestCase):
    """The console's mouse events keep their modifier flags."""

    def app(self, seen, rows_above=0, height_known=True):
        """An application whose pane handler sits at console column 7, row 5."""

        class Handlers:
            def __init__(self):
                self.mouse_handlers = defaultdict(
                    lambda: defaultdict(lambda: lambda event: NotImplemented)
                )

        class Output:
            def get_win32_screen_buffer_info(self):
                return SimpleNamespace(dwCursorPosition=SimpleNamespace(Y=rows_above))

        class Renderer:
            def __init__(self):
                self.height_is_known = height_known
                self._cursor_pos = Point(x=0, y=0)
                self.mouse_handlers = Handlers()
                self.output = Output()

        class App:
            def __init__(self):
                self.renderer = Renderer()

        made = App()
        handlers = made.renderer.mouse_handlers.mouse_handlers

        def handler(event):
            seen.append(event)
            return None

        handlers[5 - rows_above][7] = handler
        return made

    def test_a_plain_click_has_no_modifier(self):
        seen = []

        result = windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;7;5;0")

        self.assertIsNone(result)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].position, Point(x=7, y=5))
        self.assertEqual(seen[0].button, MouseButton.LEFT)
        self.assertEqual(seen[0].event_type, MouseEventType.MOUSE_DOWN)
        self.assertEqual(seen[0].modifiers, frozenset())

    def test_ctrl_click_carries_the_modifier(self):
        seen = []

        windows_mouse(self.app(seen), f"LEFT;MOUSE_DOWN;7;5;{CTRL_PRESSED}")

        self.assertEqual(seen[0].modifiers, frozenset({MouseModifier.CONTROL}))

    def test_data_without_a_state_is_plain(self):
        seen = []

        windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;7;5")

        self.assertEqual(seen[0].modifiers, frozenset())

    def test_the_rows_above_the_layout_come_off(self):
        seen = []

        windows_mouse(self.app(seen, rows_above=2), "LEFT;MOUSE_DOWN;7;5;0")

        self.assertEqual(seen[0].position, Point(x=7, y=3))

    def test_a_click_nothing_handles_is_not_handled(self):
        seen = []

        result = windows_mouse(self.app(seen), "LEFT;MOUSE_DOWN;1;1;0")

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])

    def test_data_that_cannot_be_read_is_not_handled(self):
        seen = []

        result = windows_mouse(self.app(seen), "nonsense")

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])

    def test_an_unknown_height_is_not_handled(self):
        seen = []

        result = windows_mouse(
            self.app(seen, height_known=False), "LEFT;MOUSE_DOWN;7;5;0"
        )

        self.assertIs(result, NotImplemented)
        self.assertEqual(seen, [])


@unittest.skipIf(sys.platform == "win32", "the console switch is real on Windows")
class ConsoleMouseInputOffWindowsTest(unittest.TestCase):
    def test_there_is_no_switch(self):
        self.assertIsNone(console_mouse_input())
