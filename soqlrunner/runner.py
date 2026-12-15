"""Start the configured script and stream its output back.

The child runs in the background; its output is handed over line by line
through a queue so the UI can pick it up on its own schedule.
"""

from __future__ import annotations

import os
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
        self._lock = threading.Lock()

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
        """Start the child process.

        Raises RuntimeError if one is already running, and lets the operating
        system's own error through if the process cannot be started at all.
        The previous run's result is left alone in that case, so a failed
        start cannot lose it.

        A run has to be drained to finished before another one is started,
        otherwise the output of the first run is thrown away.
        """
        if self.is_running:
            raise RuntimeError("a run is already in progress")
        environment = dict(os.environ)
        # A Python child block buffers stdout when it is a pipe, so its output
        # would only appear once the script finished. These two settings make
        # the output arrive as it is produced, and make the child's encoding
        # agree with what this module decodes.
        environment["PYTHONUNBUFFERED"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        started_at = time.monotonic()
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
            env=environment,
        )
        # The state is only replaced once the child is really running, so a
        # failed start leaves the previous run's result alone. The swap and
        # the pump's publishing of a result take the same lock, so a
        # superseded run's pump can never publish over the new one.
        lines: queue.Queue = queue.Queue()
        with self._lock:
            self._lines = lines
            self._process = process
            self._result = None
            self._finished = False
        # The thread is given the process, the queue and the start time of
        # this run, so a later run cannot take them over mid-flight.
        threading.Thread(
            target=self._pump,
            args=(process, lines, started_at),
            daemon=True,
        ).start()

    def _pump(
        self,
        process: subprocess.Popen,
        lines: queue.Queue,
        started_at: float,
    ) -> None:
        stdout = process.stdout
        code = -1
        try:
            if stdout is not None:
                try:
                    for line in stdout:
                        lines.put(line.rstrip("\r\n"))
                finally:
                    # The pipe is closed here so the file handle is not left
                    # open for the garbage collector to complain about.
                    stdout.close()
            code = process.wait()
        except Exception as exc:
            # Whatever went wrong, the run still has to end, so the caller
            # gets a result and the end of the output.
            lines.put(f"[the output could not be read: {exc}]")
            code = process.poll()
            if code is None:
                process.kill()
                code = process.wait()
        result = RunResult(
            exit_code=code,
            duration_seconds=time.monotonic() - started_at,
            command=tuple(process.args),
        )
        with self._lock:
            if self._process is process:
                self._result = result
        lines.put(_EOF)

    def read_lines(self) -> list[str]:
        """The lines produced since the last call, in order."""
        out: list[str] = []
        with self._lock:
            pending = self._lines
        while True:
            try:
                item = pending.get_nowait()
            except queue.Empty:
                break
            if item is _EOF:
                with self._lock:
                    if pending is self._lines:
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
