"""Open a folder in the file manager."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_folder(path: Path) -> None:
    """Open a folder in the file explorer.

    Raises OSError when the folder does not exist or cannot be opened, so the
    caller can say so instead of doing nothing.
    """
    folder = Path(path)
    if not folder.is_dir():
        raise FileNotFoundError(f"folder not found: {folder}")
    target = str(folder)
    if sys.platform.startswith("win"):
        os.startfile(target)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def copy_text(text: str) -> bool:
    """Put text on the system clipboard and say whether it got there.

    Never raises: a clipboard the app cannot reach is not worth an error, and
    the caller keeps its own copy of the text either way.
    """
    try:
        if sys.platform.startswith("win"):
            return _copy_windows(text)
        if sys.platform == "darwin":
            return _copy_command(["pbcopy"], text)
        return _copy_command(
            ["xclip", "-selection", "clipboard"], text
        ) or _copy_command(["xsel", "--clipboard", "--input"], text)
    except Exception:
        return False


def _copy_command(argv: list[str], text: str) -> bool:
    """Hand the text to a command that takes it on its standard input."""
    try:
        subprocess.run(
            argv,
            input=text.encode("utf-8"),
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def _windows_libraries():
    """The pieces of ctypes the Windows clipboard needs."""
    import ctypes

    return ctypes.windll.user32, ctypes.windll.kernel32, ctypes


def _declare_clipboard_signatures(user32, kernel32, ctypes) -> None:
    """Tell ctypes what the clipboard calls take and what they return.

    Left alone, ctypes passes and returns every argument as a C int, which
    truncates the 64-bit handles and pointers Windows really uses: the block
    comes back as a mangled handle, GlobalLock fails on it, and the copy
    fails without a sound.
    """
    user32.OpenClipboard.restype = ctypes.c_int
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.argtypes = []
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.CloseClipboard.restype = ctypes.c_int
    user32.CloseClipboard.argtypes = []
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]


def _copy_windows(text: str, libraries=None) -> bool:
    """Put the text on the Windows clipboard as CF_UNICODETEXT.

    `libraries` is the `(user32, kernel32, ctypes)` triple the caller wants
    used, so a test can hand over fakes; the real ones are loaded when it is
    left out.
    """
    user32, kernel32, ctypes = (
        libraries if libraries is not None else _windows_libraries()
    )
    _declare_clipboard_signatures(user32, kernel32, ctypes)
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        data = text + "\0"
        size = len(data) * ctypes.sizeof(ctypes.c_wchar)
        handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not handle:
            return False
        lock = kernel32.GlobalLock(handle)
        if not lock:
            kernel32.GlobalFree(handle)
            return False
        try:
            ctypes.memmove(lock, ctypes.c_wchar_p(data), size)
        finally:
            kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            # The clipboard never took the block, so it is still ours to free.
            kernel32.GlobalFree(handle)
            return False
        return True
    finally:
        user32.CloseClipboard()
