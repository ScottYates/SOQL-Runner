"""Key input that can tell Ctrl+Enter from Enter on Windows.

prompt_toolkit's Win32Input switches the console into VT100 input mode when it
can, and that reader yields only the character, so Ctrl+Enter arrives as a
plain Enter. Reading the console's key records instead keeps the modifier
flags, so this module forces that reader and turns Ctrl+Enter into the
Escape + ControlJ pair that prompt_toolkit calls meta-enter.

The reader is not enough on its own: the console also has to stop turning key
presses into VT sequences, because a sequence carries no modifier flags.
prompt_toolkit's raw_mode only ever sets ENABLE_VIRTUAL_TERMINAL_INPUT, it
never clears it, so a console that already had the flag on would hide
Ctrl+Enter behind a plain Enter. The raw mode here clears that flag for as
long as the interface runs, and the mode the console had is put back when it
stops.
"""

from __future__ import annotations

import sys

from prompt_toolkit.data_structures import Point
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding.key_processor import KeyPress
from prompt_toolkit.keys import Keys
from prompt_toolkit.mouse_events import (
    MouseButton,
    MouseEvent,
    MouseEventType,
    MouseModifier,
)

# The console reports Shift+F8 as a plain F8, and prompt_toolkit has no key
# name for it, so the pair Escape then F8 stands for it.
VK_F8 = 0x77
# The console reports Ctrl+Space as a key with no character, and
# prompt_toolkit's record reader drops a key with no character unless its
# virtual key code is in its own table, which the space bar is not.
VK_SPACE = 0x20
SHIFT_PRESSED = 0x0010
CTRL_PRESSED = 0x0008 | 0x0004
ALT_PRESSED = 0x0002 | 0x0001

# The console reports Ctrl with a digit as an empty character, and
# prompt_toolkit's record reader drops a key with no character unless its
# virtual key code is in its own table, which digits are not.
CTRL_DIGIT_KEYS = {
    0x30: Keys.Control0,
    0x31: Keys.Control1,
    0x32: Keys.Control2,
    0x33: Keys.Control3,
    0x34: Keys.Control4,
    0x35: Keys.Control5,
    0x36: Keys.Control6,
    0x37: Keys.Control7,
    0x38: Keys.Control8,
    0x39: Keys.Control9,
}


# The numpad is digits only while NumLock is on; with it off the same keys
# are navigation, so they are left to the console.
NUMLOCK_ON = 0x0020
NUMPAD_DIGIT_KEYS = {
    0x60: Keys.Control0,
    0x61: Keys.Control1,
    0x62: Keys.Control2,
    0x63: Keys.Control3,
    0x64: Keys.Control4,
    0x65: Keys.Control5,
    0x66: Keys.Control6,
    0x67: Keys.Control7,
    0x68: Keys.Control8,
    0x69: Keys.Control9,
}


def ctrl_digit_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key press for Ctrl with a digit, or None for any other key.

    Without this Ctrl+0 never reaches the interface: the console sends no
    character for it and the reader drops a key with no character, and the
    reader's own table has no digit in it, the numpad's included. A numpad
    digit counts only while NumLock is on, because with it off the key is
    navigation rather than a digit. Ctrl and a digit with Shift or Alt as well
    is left alone, so nothing the console already handles is taken over.
    """
    key = CTRL_DIGIT_KEYS.get(virtual_key_code)
    if key is None and control_key_state & NUMLOCK_ON:
        key = NUMPAD_DIGIT_KEYS.get(virtual_key_code)
    if key is None:
        return None
    if not control_key_state & CTRL_PRESSED:
        return None
    if control_key_state & (SHIFT_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(key, "")]


def shift_f8_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key presses for Shift+F8 on its own, or None for any other key.

    Without this F8 and Shift+F8 cannot be told apart, because the console
    reports both as F8 and prompt_toolkit has no Shift+F8. Escape followed by
    F8 is a pair prompt_toolkit already understands, and the interface binds
    it to find-previous. Ctrl and Alt are left alone, so Ctrl+Shift+F8 still
    reaches whatever the terminal does with it.
    """
    if virtual_key_code != VK_F8:
        return None
    if not control_key_state & SHIFT_PRESSED:
        return None
    if control_key_state & (CTRL_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(Keys.Escape, ""), KeyPress(Keys.F8, "")]


def ctrl_space_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key press for Ctrl+Space on its own, or None for any other key.

    Without this Ctrl+Space never reaches the interface: the console sends no
    character for it, so prompt_toolkit's record reader drops the key, and the
    SOQL box can never open its list with it. Ctrl+Space with Shift or Alt as
    well is left alone, so nothing the console already handles is taken over.
    """
    if virtual_key_code != VK_SPACE:
        return None
    if not control_key_state & CTRL_PRESSED:
        return None
    if control_key_state & (SHIFT_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(Keys.ControlAt, "")]


# The console's input mode flags for mouse events. Quick Edit has to be off
# as well: while it is on the console keeps clicks for its own selection and
# never reports them.
ENABLE_MOUSE_INPUT = 0x0010
ENABLE_QUICK_EDIT_MODE = 0x0040


def mouse_input_mode(on: bool, current: int) -> int:
    """The console input mode with mouse input on, or off again."""
    if on:
        return (current | ENABLE_MOUSE_INPUT) & ~ENABLE_QUICK_EDIT_MODE
    return current & ~ENABLE_MOUSE_INPUT


class ConsoleMouseInput:
    """Turns the console's mouse input on and puts the mode back afterwards.

    prompt_toolkit's Windows Terminal output only writes the escape codes
    that ask for mouse reporting. The console still has to be told to hand
    mouse events to the record reader this tool uses, or a click never
    arrives.
    """

    def __init__(self, read_mode, write_mode) -> None:
        self._read_mode = read_mode
        self._write_mode = write_mode
        self._before: int | None = None

    def set(self, on: bool) -> None:
        """Turn mouse input on, or put the mode back the way it was."""
        if on:
            if self._before is not None:
                return
            self._before = self._read_mode()
            self._write_mode(mouse_input_mode(True, self._before))
            return
        if self._before is None:
            return
        self._write_mode(self._before)
        self._before = None


def console_mouse_input() -> ConsoleMouseInput | None:
    """The switch for the real console on Windows, or None anywhere else."""
    if sys.platform != "win32":
        return None
    from ctypes import byref, windll, wintypes

    from prompt_toolkit.win32_types import STD_INPUT_HANDLE

    handle = wintypes.HANDLE(windll.kernel32.GetStdHandle(STD_INPUT_HANDLE))

    def read_mode() -> int:
        mode = wintypes.DWORD()
        windll.kernel32.GetConsoleMode(handle, byref(mode))
        return mode.value

    def write_mode(mode: int) -> None:
        windll.kernel32.SetConsoleMode(handle, wintypes.DWORD(mode))

    return ConsoleMouseInput(read_mode, write_mode)


def mouse_aware(output, mouse_input):
    """An output whose mouse support also switches the console's mouse input.

    The two methods are set on the output itself rather than on a wrapper, so
    the output stays the object prompt_toolkit recognises and its own mouse
    handling still runs.
    """
    enable = output.enable_mouse_support
    disable = output.disable_mouse_support

    def enable_mouse_support() -> None:
        mouse_input.set(True)
        enable()

    def disable_mouse_support() -> None:
        mouse_input.set(False)
        disable()

    output.enable_mouse_support = enable_mouse_support
    output.disable_mouse_support = disable_mouse_support
    return output


def mouse_data_with_state(data: str, control_key_state: int) -> str:
    """The console's mouse event data with its modifier flags added."""
    return f"{data};{control_key_state}"


def windows_mouse(app, data: str):
    """The handler for a mouse event read from the Windows console.

    prompt_toolkit's own binding for these drops the modifier flags the
    console reports, so Ctrl+click would arrive as a plain click. Returns
    NotImplemented when the event cannot be read or nothing handles it.
    """
    pieces = data.split(";")
    if len(pieces) < 4:
        return NotImplemented
    try:
        button = MouseButton(pieces[0])
        event_type = MouseEventType(pieces[1])
        x = int(pieces[2])
        y = int(pieces[3])
        state = int(pieces[4]) if len(pieces) > 4 else 0
    except ValueError:
        return NotImplemented
    renderer = app.renderer
    if not renderer.height_is_known:
        return NotImplemented
    # The console counts the rows of its buffer that are showing, so the rows
    # above the layout have to come off.
    info = getattr(renderer.output, "get_win32_screen_buffer_info", None)
    if info is not None:
        y -= info().dwCursorPosition.Y - renderer._cursor_pos.y
    modifiers = (
        frozenset({MouseModifier.CONTROL}) if state & CTRL_PRESSED else frozenset()
    )
    handler = renderer.mouse_handlers.mouse_handlers[y][x]
    return handler(MouseEvent(Point(x=x, y=y), event_type, button, modifiers))


if sys.platform == "win32":
    from ctypes import pointer, windll, wintypes

    from prompt_toolkit.input.win32 import (
        ConsoleInputReader,
        Win32Input,
        raw_mode,
    )

    VK_RETURN = 0x0D
    ENABLE_VIRTUAL_TERMINAL_INPUT = 0x0200

    class CtrlEnterReader(ConsoleInputReader):
        """The key record reader, with Ctrl+Enter reported as meta-enter."""

        def _handle_mouse(self, ev):
            """The console's mouse events, with the modifier flags it reports."""
            return [
                KeyPress(
                    press.key,
                    mouse_data_with_state(press.data, ev.ControlKeyState),
                )
                if press.key == Keys.WindowsMouseEvent
                else press
                for press in super()._handle_mouse(ev)
            ]

        def _event_to_key_presses(self, ev):
            if ev.KeyDown:
                presses = shift_f8_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
                presses = ctrl_digit_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
                presses = ctrl_space_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
            if (
                ev.KeyDown
                and ev.VirtualKeyCode == VK_RETURN
                and ev.ControlKeyState
                & (self.LEFT_CTRL_PRESSED | self.RIGHT_CTRL_PRESSED)
            ):
                return [KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]
            return super()._event_to_key_presses(ev)

    class KeyRecordRawMode(raw_mode):
        """raw_mode that clears ENABLE_VIRTUAL_TERMINAL_INPUT while it runs."""

        def _patch(self) -> None:
            super()._patch()
            # super() clears echo, line and processed input, but it leaves the
            # VT input flag as the console had it. Clear that flag as well, so
            # the console writes key records instead of VT sequences.
            mode = wintypes.DWORD()
            windll.kernel32.GetConsoleMode(self.handle, pointer(mode))
            windll.kernel32.SetConsoleMode(
                self.handle, mode.value & ~ENABLE_VIRTUAL_TERMINAL_INPUT
            )

    class ConsoleKeyInput(Win32Input):
        """Win32Input that always reads key records, never VT100 sequences."""

        def __init__(self, stdin=None) -> None:
            super().__init__(stdin)
            # The flag decides which reader raw_mode sets the console up for,
            # so it has to be false before the reader is swapped.
            self._use_virtual_terminal_input = False
            self.console_input_reader.close()
            self.console_input_reader = CtrlEnterReader()

        def raw_mode(self):
            # The key records only arrive while the console is not turning key
            # presses into VT sequences, so the flag is cleared here.
            return KeyRecordRawMode()


def create_key_input() -> Input:
    """Key input that can see Ctrl+Enter, or the default input elsewhere."""
    stdin = sys.stdin
    if sys.platform != "win32" or stdin is None or not stdin.isatty():
        from prompt_toolkit.input.defaults import create_input

        return create_input()
    return ConsoleKeyInput()
