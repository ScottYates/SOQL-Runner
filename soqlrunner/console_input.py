"""Key input that can tell Ctrl+Enter from Enter on Windows.

prompt_toolkit's Win32Input switches the console into VT100 input mode when it
can, and that reader yields only the character, so Ctrl+Enter arrives as a
plain Enter. Reading the console's key records instead keeps the modifier
flags, so this module forces that reader and turns Ctrl+Enter into the
Escape + ControlJ pair that prompt_toolkit calls meta-enter.
"""

from __future__ import annotations

import sys

from prompt_toolkit.input import Input

if sys.platform == "win32":
    from prompt_toolkit.input.win32 import ConsoleInputReader, Win32Input
    from prompt_toolkit.key_binding.key_processor import KeyPress
    from prompt_toolkit.keys import Keys

    VK_RETURN = 0x0D

    class CtrlEnterReader(ConsoleInputReader):
        """The key record reader, with Ctrl+Enter reported as meta-enter."""

        def _event_to_key_presses(self, ev):
            if (
                ev.KeyDown
                and ev.VirtualKeyCode == VK_RETURN
                and ev.ControlKeyState
                & (self.LEFT_CTRL_PRESSED | self.RIGHT_CTRL_PRESSED)
            ):
                return [KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]
            return super()._event_to_key_presses(ev)

    class ConsoleKeyInput(Win32Input):
        """Win32Input that always reads key records, never VT100 sequences."""

        def __init__(self, stdin=None) -> None:
            super().__init__(stdin)
            # The flag decides which reader raw_mode sets the console up for,
            # so it has to be false before the reader is swapped.
            self._use_virtual_terminal_input = False
            self.console_input_reader.close()
            self.console_input_reader = CtrlEnterReader()


def create_key_input() -> Input:
    """Key input that can see Ctrl+Enter, or the default input elsewhere."""
    stdin = sys.stdin
    if sys.platform != "win32" or stdin is None or not stdin.isatty():
        from prompt_toolkit.input.defaults import create_input

        return create_input()
    return ConsoleKeyInput()
