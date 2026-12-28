"""Tests for the desktop helpers: the system clipboard."""

import ctypes
import unittest
from unittest import mock

from soqlrunner import desktop


class FakeFunction:
    """One function of a DLL, recording its calls and the types it is given."""

    def __init__(self, library, name):
        self._library = library
        self._name = name
        self.restype = None
        self.argtypes = None

    def __call__(self, *args):
        self._library.calls.append((self._name, args))
        return self._library.results.get(self._name, 1)


class FakeLibrary:
    """A stand-in for one of the Windows DLLs, recording the calls made on it."""

    def __init__(self, results=None):
        self.calls = []
        self.results = results or {}
        self.functions = {}

    def __getattr__(self, name):
        # A real DLL hands back the same function object every time, which is
        # what makes the types set on it stick.
        if name not in self.functions:
            self.functions[name] = FakeFunction(self, name)
        return self.functions[name]

    def names(self):
        return [name for name, _args in self.calls]


class FakeCtypes:
    """The pieces of ctypes the clipboard uses, recording the copy."""

    c_wchar = object()
    c_int = ctypes.c_int
    c_uint = ctypes.c_uint
    c_size_t = ctypes.c_size_t
    c_void_p = ctypes.c_void_p
    copied = None

    @staticmethod
    def sizeof(_kind):
        return 2

    @staticmethod
    def c_wchar_p(text):
        return text

    @staticmethod
    def memmove(target, source, size):
        FakeCtypes.copied = (target, source, size)


class CopyTextTest(unittest.TestCase):
    def test_windows_opens_empties_fills_and_closes_the_clipboard(self):
        user32 = FakeLibrary()
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 777})

        self.assertTrue(
            desktop._copy_windows("héllo", (user32, kernel32, FakeCtypes()))
        )

        self.assertEqual(
            user32.names(),
            ["OpenClipboard", "EmptyClipboard", "SetClipboardData", "CloseClipboard"],
        )
        self.assertEqual(
            kernel32.names(), ["GlobalAlloc", "GlobalLock", "GlobalUnlock"]
        )
        # CF_UNICODETEXT is 13, and the block the clipboard now owns is the one
        # that was filled.
        self.assertEqual(user32.calls[2][1], (13, 4242))
        self.assertEqual(FakeCtypes.copied, (777, "héllo\0", len("héllo\0") * 2))

    def test_windows_leaves_a_clipboard_it_could_not_open_alone(self):
        user32 = FakeLibrary({"OpenClipboard": 0})
        kernel32 = FakeLibrary()

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertEqual(user32.names(), ["OpenClipboard"])
        self.assertEqual(kernel32.names(), [])

    def test_windows_frees_a_block_it_could_not_lock(self):
        user32 = FakeLibrary()
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 0})

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertIn(("GlobalFree", (4242,)), kernel32.calls)
        self.assertNotIn("SetClipboardData", user32.names())
        self.assertIn("CloseClipboard", user32.names())

    def test_windows_frees_a_block_the_clipboard_refused(self):
        user32 = FakeLibrary({"SetClipboardData": 0})
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 777})

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertIn(("GlobalFree", (4242,)), kernel32.calls)
        self.assertIn("CloseClipboard", user32.names())

    def test_windows_frees_a_block_it_could_not_allocate(self):
        user32 = FakeLibrary()
        kernel32 = FakeLibrary({"GlobalAlloc": 0})

        self.assertFalse(
            desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))
        )

        self.assertEqual(kernel32.names(), ["GlobalAlloc"])
        self.assertIn("CloseClipboard", user32.names())

    def test_copy_text_takes_the_windows_path_on_windows(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), mock.patch.object(
            desktop, "_copy_windows", return_value=True
        ) as windows:
            self.assertTrue(desktop.copy_text("x"))

        windows.assert_called_once_with("x")

    def test_copy_text_hands_the_text_to_pbcopy_on_macos(self):
        with mock.patch.object(desktop.sys, "platform", "darwin"), mock.patch.object(
            desktop.subprocess, "run"
        ) as run:
            self.assertTrue(desktop.copy_text("héllo"))

        self.assertEqual(run.call_args.args[0], ["pbcopy"])
        self.assertEqual(run.call_args.kwargs["input"], "héllo".encode("utf-8"))

    def test_copy_text_tries_xclip_and_then_xsel_elsewhere(self):
        with mock.patch.object(desktop.sys, "platform", "linux"), mock.patch.object(
            desktop.subprocess, "run", side_effect=FileNotFoundError
        ) as run:
            self.assertFalse(desktop.copy_text("x"))

        self.assertEqual(
            [call.args[0] for call in run.call_args_list],
            [
                ["xclip", "-selection", "clipboard"],
                ["xsel", "--clipboard", "--input"],
            ],
        )

    def test_copy_text_survives_whatever_the_platform_path_raises(self):
        with mock.patch.object(desktop.sys, "platform", "win32"), mock.patch.object(
            desktop, "_copy_windows", side_effect=RuntimeError("boom")
        ):
            self.assertFalse(desktop.copy_text("x"))

    def test_windows_tells_ctypes_the_type_of_every_handle(self):
        user32 = FakeLibrary()
        kernel32 = FakeLibrary({"GlobalAlloc": 4242, "GlobalLock": 777})

        desktop._copy_windows("x", (user32, kernel32, FakeCtypes()))

        # A handle and a pointer are 64 bits wide, and ctypes passes and
        # returns them as a 32-bit int unless it is told otherwise. The block
        # then comes back mangled and GlobalLock fails on it.
        self.assertEqual(kernel32.GlobalAlloc.restype, ctypes.c_void_p)
        self.assertEqual(
            kernel32.GlobalAlloc.argtypes, [ctypes.c_uint, ctypes.c_size_t]
        )
        self.assertEqual(kernel32.GlobalLock.restype, ctypes.c_void_p)
        self.assertEqual(kernel32.GlobalLock.argtypes, [ctypes.c_void_p])
        self.assertEqual(kernel32.GlobalUnlock.argtypes, [ctypes.c_void_p])
        self.assertEqual(kernel32.GlobalFree.restype, ctypes.c_void_p)
        self.assertEqual(kernel32.GlobalFree.argtypes, [ctypes.c_void_p])
        self.assertEqual(user32.SetClipboardData.restype, ctypes.c_void_p)
        self.assertEqual(
            user32.SetClipboardData.argtypes, [ctypes.c_uint, ctypes.c_void_p]
        )
        self.assertEqual(user32.OpenClipboard.argtypes, [ctypes.c_void_p])