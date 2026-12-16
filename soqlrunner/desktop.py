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
