"""Start the configured script and stream its output back.

The child runs in the background; its output is handed over line by line
through a queue so the UI can pick it up on its own schedule.
"""

from __future__ import annotations

import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

_EOF = object()


@dataclass(frozen=True)
class RunResult:
    """How the run ended."""

    exit_code: int
    duration_seconds: float
    command: tuple[str, ...]


class ScriptRunner:
    """Runs one script at a time."""

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._result: RunResult | None = None
        self._finished = False
        self._started_at = 0.0

    @property
    def finished(self) -> bool:
        """True once every line of output has been handed over."""
        return self._finished

    @property
    def result(self) -> RunResult | None:
        """The outcome of the run, available once it has finished."""
        return self._result

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self, argv: list[str], cwd: Path) -> None:
        """Start the child process. Raises RuntimeError if one is already running."""
        if self.is_running:
            raise RuntimeError("a run is already in progress")
        lines: queue.Queue = queue.Queue()
        self._lines = lines
        self._result = None
        self._finished = False
        self._started_at = time.monotonic()
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        self._process = process
        # The thread is given the process, the queue and the start time of this
        # run, so a later run cannot take them over mid-flight.
        threading.Thread(
            target=self._pump,
            args=(process, lines, self._started_at),
            daemon=True,
        ).start()

    def _pump(
        self,
        process: subprocess.Popen,
        lines: queue.Queue,
        started_at: float,
    ) -> None:
        stdout = process.stdout
        if stdout is not None:
            try:
                for line in stdout:
                    lines.put(line.rstrip("\r\n"))
            finally:
                # The pipe is closed here so the file handle is not left open
                # for the garbage collector to complain about.
                stdout.close()
        code = process.wait()
        result = RunResult(
            exit_code=code,
            duration_seconds=time.monotonic() - started_at,
            command=tuple(process.args),
        )
        if self._process is process:
            self._result = result
        lines.put(_EOF)

    def read_lines(self) -> list[str]:
        """The lines produced since the last call, in order."""
        out: list[str] = []
        while True:
            try:
                item = self._lines.get_nowait()
            except queue.Empty:
                break
            if item is _EOF:
                self._finished = True
                break
            out.append(item)
        return out

    def stop(self) -> None:
        """End the running child process."""
        process = self._process
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
