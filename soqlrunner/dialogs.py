"""Modal prompts and opening a folder in the file explorer."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk


def warn(parent: tk.Misc, message: str) -> None:
    """Tell the user about something that stopped the current action."""
    messagebox.showwarning("SOQL Runner", message, parent=parent)


def open_folder(path: Path) -> None:
    """Open a folder in the file explorer."""
    folder = str(Path(path))
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except (OSError, AttributeError):
        pass


def config_error_dialog(parent: tk.Misc, path: Path, message: str) -> str:
    """Ask what to do about a config file that cannot be read.

    Returns "retry", "open" or "exit".
    """
    window = tk.Toplevel(parent)
    window.title("SOQL Runner - configuration problem")
    window.transient(parent)
    choice = tk.StringVar(value="exit")

    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(
        frame,
        text=f"The configuration file could not be read:\n\n{path}\n\n{message}",
        wraplength=520,
        justify="left",
    ).pack(anchor="w")

    row = ttk.Frame(frame)
    row.pack(fill="x", pady=(16, 0))

    def choose(value: str) -> None:
        choice.set(value)
        window.destroy()

    ttk.Button(row, text="Retry", command=lambda: choose("retry")).pack(side="right")
    ttk.Button(row, text="Open config folder", command=lambda: choose("open")).pack(
        side="right", padx=6
    )
    ttk.Button(row, text="Exit", command=lambda: choose("exit")).pack(side="right")

    window.grab_set()
    parent.wait_window(window)
    return choice.get()
