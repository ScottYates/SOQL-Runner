"""The main window: logins and history on the left, the query on the right."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import dialogs
from .history import History
from .output import OutputWindow
from .runner import ScriptRunner
from .scriptdef import build_argv, describe_command
from .settings import Login, ScriptEntry, Settings


def _one_line(text: str, width: int = 58) -> str:
    """A single short line for the history list."""
    flat = " ".join(text.split())
    if len(flat) <= width:
        return flat
    return flat[: width - 3] + "..."


class MainWindow:
    """Wires the widgets to the core."""

    def __init__(self, master: tk.Misc, settings: Settings, history: History) -> None:
        self.settings = settings
        self.history = history
        self._runner = ScriptRunner()
        self._output: OutputWindow | None = None
        self._stopping = False
        self._last_result = ""
        self._poll_id: str | None = None

        self.master = master
        master.title("SOQL Runner")
        master.geometry("1100x700")
        master.protocol("WM_DELETE_WINDOW", self._on_close)

        self._script_var = tk.StringVar(value="")
        self._status_var = tk.StringVar(value="")
        self._warning_var = tk.StringVar(value="")

        panes = ttk.PanedWindow(master, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(panes, padding=4)
        right = ttk.Frame(panes, padding=4)
        panes.add(left, weight=1)
        panes.add(right, weight=2)

        ttk.Label(left, text="Logins").pack(anchor="w")
        login_box = ttk.Frame(left)
        login_box.pack(fill="x")
        self._login_list = tk.Listbox(login_box, height=8, exportselection=False)
        self._login_list.pack(side="left", fill="both", expand=True)
        login_scroll = ttk.Scrollbar(login_box, orient="vertical", command=self._login_list.yview)
        login_scroll.pack(side="right", fill="y")
        self._login_list.configure(yscrollcommand=login_scroll.set)
        self._login_list.bind("<<ListboxSelect>>", self._on_login_selected)
        ttk.Label(
            left, textvariable=self._warning_var, foreground="#b00020", wraplength=320
        ).pack(anchor="w")

        ttk.Label(left, text="History").pack(anchor="w", pady=(10, 0))
        history_box = ttk.Frame(left)
        history_box.pack(fill="both", expand=True)
        self._history_list = tk.Listbox(history_box, height=10, exportselection=False)
        self._history_list.pack(side="left", fill="both", expand=True)
        history_scroll = ttk.Scrollbar(history_box, orient="vertical", command=self._history_list.yview)
        history_scroll.pack(side="right", fill="y")
        self._history_list.configure(yscrollcommand=history_scroll.set)
        self._history_list.bind("<Double-Button-1>", self._on_history_picked)
        ttk.Button(left, text="Clear history", command=self._on_clear_history).pack(
            anchor="e", pady=(6, 0)
        )

        script_row = ttk.Frame(right)
        script_row.pack(fill="x")
        if len(self.settings.scripts) > 1:
            ttk.Label(script_row, text="Script:").pack(side="left")
            self._script_box = ttk.Combobox(
                script_row, textvariable=self._script_var, state="readonly", width=32
            )
            self._script_box.bind("<<ComboboxSelected>>", lambda _event: self._refresh_status())
            self._script_box.pack(side="left", padx=(6, 0))
            self._script_box["values"] = [self._script_label(s) for s in self.settings.scripts]
            self._script_var.set(self._script_box["values"][0])

        ttk.Label(right, text="SOQL").pack(anchor="w", pady=(10, 0))
        self._editor = ScrolledText(right, wrap="none", font=("Consolas", 11), height=14)
        self._editor.pack(fill="both", expand=True)
        self._editor.bind("<<Modified>>", self._on_editor_modified)

        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Run", command=self.on_run).pack(side="left")
        ttk.Button(buttons, text="Clear editor", command=self._on_clear_editor).pack(
            side="left", padx=(6, 0)
        )
        master.bind("<F5>", lambda _event: self.on_run())

        # The command line can be long, so the label wraps inside the pane
        # instead of asking for a wider window.
        ttk.Label(right, textvariable=self._status_var, wraplength=700).pack(
            anchor="w", pady=(8, 0)
        )

        for login in self.settings.logins:
            self._login_list.insert("end", self._login_label(login))
        if self.settings.logins:
            self._login_list.selection_set(0)
            self._on_login_selected()
        missing = []
        if not self.settings.logins:
            missing.append("no logins are configured")
        if not self.settings.scripts:
            missing.append("no scripts are configured")
        if missing:
            self._warning_var.set(
                f"Warning: {' and '.join(missing)} in {self.settings.config_path}."
            )
        self._refresh_status()

    @staticmethod
    def _login_label(login: Login) -> str:
        if login.description:
            return f"{login.name} - {login.description}"
        return login.name

    @staticmethod
    def _script_label(script: ScriptEntry) -> str:
        if script.description:
            return f"{script.name}: {script.description}"
        return script.name

    def selected_login(self) -> Login | None:
        """The login the user picked, if any."""
        selection = self._login_list.curselection()
        if not selection:
            return None
        index = selection[0]
        if index >= len(self.settings.logins):
            return None
        return self.settings.logins[index]

    def selected_script(self) -> ScriptEntry | None:
        """The script the user picked, if any."""
        if not self.settings.scripts:
            return None
        if len(self.settings.scripts) == 1:
            return self.settings.scripts[0]
        label = self._script_var.get()
        for script in self.settings.scripts:
            if self._script_label(script) == label:
                return script
        return self.settings.scripts[0]

    def query_text(self) -> str:
        """The query in the editor."""
        return self._editor.get("1.0", "end-1c")

    def _on_login_selected(self, _event=None) -> None:
        self._refresh_history(self.selected_login())
        self._refresh_status()

    def _refresh_history(self, login: Login | None) -> None:
        self._history_list.delete(0, "end")
        if login is None:
            return
        for query in self.history.queries(login.name):
            self._history_list.insert("end", _one_line(query))

    def _on_history_picked(self, _event=None) -> None:
        selection = self._history_list.curselection()
        login = self.selected_login()
        if not selection or login is None:
            return
        queries = self.history.queries(login.name)
        index = selection[0]
        if index >= len(queries):
            return
        self.set_query(queries[index])

    def set_query(self, text: str) -> None:
        """Put a query in the editor."""
        self._editor.delete("1.0", "end")
        self._editor.insert("1.0", text)
        self._editor.edit_modified(False)
        self._refresh_status()

    def _on_editor_modified(self, _event=None) -> None:
        if self._editor.edit_modified():
            self._editor.edit_modified(False)
            self._refresh_status()

    def _on_clear_editor(self) -> None:
        self.set_query("")

    def _on_clear_history(self) -> None:
        login = self.selected_login()
        if login is None:
            return
        if not messagebox.askyesno(
            "SOQL Runner", f"Delete the saved queries for {login.name}?", parent=self.master
        ):
            return
        self.history.clear(login.name)
        try:
            self.history.save()
        except OSError as exc:
            dialogs.warn(self.master, f"Could not save the history file:\n{exc}")
        self._refresh_history(login)

    def _refresh_status(self) -> None:
        """The command line for the next run, plus the result of the last one."""
        if self._runner.is_running:
            # Editing the query during a run must not replace what is running
            # with what would run next.
            return
        login = self.selected_login()
        script = self.selected_script()
        if login is None or script is None:
            self._status_var.set(self._last_result)
            return
        try:
            argv = build_argv(script, login.name, self.query_text())
        except ValueError as exc:
            # A hand-edited params template can still be wrong here, so the
            # window says so instead of closing.
            self._status_var.set(f"[error] {exc}")
            return
        # Flattened to one line, so a multi-line query does not make the label
        # ask for a tall strip of window.
        text = "Will run: " + " ".join(describe_command(argv).split())
        if self._last_result:
            text += "   |   " + self._last_result
        self._status_var.set(text)

    def on_run(self) -> None:
        """Run the configured script with the login and the query."""
        if not self.settings.logins:
            dialogs.warn(self.master, "The configuration file defines no logins.")
            return
        login = self.selected_login()
        if login is None:
            dialogs.warn(self.master, "Select a login first.")
            return
        if not self.settings.scripts:
            dialogs.warn(self.master, "The configuration file defines no scripts.")
            return
        script = self.selected_script()
        if script is None:
            dialogs.warn(self.master, "Select a script first.")
            return
        query = self.query_text().strip()
        if not query:
            dialogs.warn(self.master, "Enter a SOQL query first.")
            return
        if self._runner.is_running:
            dialogs.warn(self.master, "A run is already in progress.")
            return

        try:
            argv = build_argv(script, login.name, query)
        except ValueError as exc:
            dialogs.warn(self.master, f"The parameter template cannot be used:\n\n{exc}")
            return

        # A previous run's poll is still scheduled, and it would drain this
        # run as well and report its end twice. It is cancelled before the new
        # output window exists, so it cannot write into it.
        if self._poll_id is not None:
            self.master.after_cancel(self._poll_id)
            self._poll_id = None

        # A second run replaces the first run's output window.
        if self._output is not None:
            self._output.window.destroy()
        self._stopping = False
        self._last_result = ""
        self._output = OutputWindow(self.master, f"Output - {login.name}")
        self._output.set_stop_callback(self.stop_run)
        self._output.window.protocol("WM_DELETE_WINDOW", self._on_output_closed)
        self._output.enable_stop()

        problem = self._script_problem(script)
        if problem is not None:
            self._output.append_lines([problem])
            self._output.disable_stop()
            self._last_result = problem
            self._refresh_status()
            return

        try:
            self._runner.start(argv, cwd=script.resolved_path.parent)
        except (OSError, RuntimeError) as exc:
            # The child could not be started at all, for example because the
            # configured interpreter does not exist. Say so where the output
            # would have been, and take the Stop button away.
            problem = f"[error] the script could not be started: {exc}"
            self._output.append_lines([problem])
            self._output.disable_stop()
            self._last_result = problem
            self._refresh_status()
            return

        # The query is saved only once the run has really started, so a run
        # that never began does not leave the query in the history.
        if self.history.limit > 0:
            self.history.add(login.name, query)
            try:
                self.history.save()
            except OSError as exc:
                dialogs.warn(self.master, f"Could not save the history file:\n{exc}")
            self._refresh_history(login)

        # Flattened to one line, so a multi-line query does not make the label
        # ask for a tall strip of window.
        self._status_var.set("Running: " + " ".join(describe_command(argv).split()))
        self._poll()

    @staticmethod
    def _script_problem(script: ScriptEntry) -> str | None:
        """A message when the script cannot be run, or None when it can."""
        if not script.resolved_path.is_file():
            return f"[error] file not found: {script.resolved_path}"
        if script.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {script.resolved_path}"
        return None

    def _poll(self) -> None:
        lines = self._runner.read_lines()
        if lines and self._output is not None:
            self._output.append_lines(lines)
        if self._runner.finished:
            self._poll_id = None
            result = self._runner.result
            if result is not None:
                if self._stopping:
                    # The user ended the run, so its exit code says nothing
                    # about the script. Say what happened instead of it.
                    if self._output is not None:
                        self._output.append_lines(["[stopped by the user]"])
                        self._output.disable_stop()
                    self._last_result = "Stopped"
                else:
                    if self._output is not None:
                        if result.exit_code != 0:
                            self._output.append_lines([f"[exit code {result.exit_code}]"])
                        self._output.set_result(result)
                    self._last_result = (
                        f"Finished: exit {result.exit_code} in {result.duration_seconds:.1f}s"
                    )
                self._refresh_status()
            return
        self._poll_id = self.master.after(60, self._poll)

    def stop_run(self) -> None:
        """End the running script."""
        if not self._runner.is_running:
            # The run already ended, so there is nothing to stop and its
            # result must not be reported as stopped.
            return
        self._stopping = True
        self._runner.stop()

    def _on_output_closed(self) -> None:
        """Closing the output window ends a run that is still going."""
        if self._runner.is_running:
            self.stop_run()
        if self._output is not None:
            self._output.window.destroy()
        self._output = None

    def _on_close(self) -> None:
        """Closing the main window ends a run that is still going."""
        if self._runner.is_running:
            self.stop_run()
        self.master.destroy()
