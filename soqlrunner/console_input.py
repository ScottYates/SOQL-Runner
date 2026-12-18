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

import os
import sys

from prompt_toolkit.input import Input
from prompt_toolkit.key_binding.key_processor import KeyPress
from prompt_toolkit.keys import Keys

# The console reports Shift+F3 as a plain F3, and prompt_toolkit has no key
# name for it, so the pair Escape then F3 stands for it.
VK_F3 = 0x72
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


def key_log(message: str) -> None:
    """Append one line to the file named by SOQL_RUNNER_KEYLOG, when it is set.

    This is a temporary aid for finding out what a console sends for a key and
    what the interface then does with it. With the variable unset it does
    nothing at all.
    """
    path = os.environ.get("SOQL_RUNNER_KEYLOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(message + "\n")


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


def shift_f3_presses(
    virtual_key_code: int, control_key_state: int
) -> list[KeyPress] | None:
    """The key presses for Shift+F3 on its own, or None for any other key.

    Without this F3 and Shift+F3 cannot be told apart, because the console
    reports both as F3 and prompt_toolkit has no Shift+F3. Escape followed by
    F3 is a pair prompt_toolkit already understands, and the interface binds
    it to find-previous. Ctrl and Alt are left alone, so Ctrl+Shift+F3 still
    reaches whatever the terminal does with it.
    """
    if virtual_key_code != VK_F3:
        return None
    if not control_key_state & SHIFT_PRESSED:
        return None
    if control_key_state & (CTRL_PRESSED | ALT_PRESSED):
        return None
    return [KeyPress(Keys.Escape, ""), KeyPress(Keys.F3, "")]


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

        def _event_to_key_presses(self, ev):
            presses = self._presses(ev)
            key_log(
                "keydown vk=0x%02X state=0x%04X uchar=%r -> %s"
                % (
                    ev.VirtualKeyCode,
                    ev.ControlKeyState,
                    ev.uChar.UnicodeChar,
                    " ".join(
                        str(getattr(press.key, "value", press.key))
                        for press in presses
                    ),
                )
            )
            return presses

        def _presses(self, ev):
            if ev.KeyDown:
                presses = shift_f3_presses(ev.VirtualKeyCode, ev.ControlKeyState)
                if presses is not None:
                    return presses
                presses = ctrl_digit_presses(ev.VirtualKeyCode, ev.ControlKeyState)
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
            key_log("console mode before clearing VT input: 0x%04X" % mode.value)
            windll.kernel32.SetConsoleMode(
                self.handle, mode.value & ~ENABLE_VIRTUAL_TERMINAL_INPUT
            )
            windll.kernel32.GetConsoleMode(self.handle, pointer(mode))
            key_log("console mode after clearing VT input: 0x%04X" % mode.value)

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

        key_log("input: the default reader, not the key record reader")
        return create_input()
    key_log("input: the key record reader")
    return ConsoleKeyInput()
