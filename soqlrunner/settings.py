"""Read the SOQL Runner configuration file.

The file is an INI file read with interpolation disabled, so a SOQL query
containing a percent sign is safe, and with option key casing left alone,
so a login name keeps the case it was written with.
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_NAME = "soql-runner.ini"
DEFAULT_HISTORY_NAME = "query-history.ini"
DEFAULT_HISTORY_LIMIT = 100
DEFAULT_SQL_DRIVER = "ODBC Driver 18 for SQL Server"
DEFAULT_SQL_TABLE_PREFIX = "SFEX_"
DEFAULT_SQL_BATCH_SIZE = 1000
DEFAULT_SQL_TEXT_STEP = 50


class ConfigError(Exception):
    """The configuration file is missing or cannot be parsed."""

    def __init__(self, path: Path, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = Path(path)
        self.message = message


@dataclass(frozen=True)
class ScriptEntry:
    """One runnable script from the config."""

    name: str
    path: str
    params: str
    description: str
    python: str | None
    resolved_path: Path


@dataclass(frozen=True)
class SchemaEntry:
    """The tool that prints the schema of a table."""

    path: str
    params: str
    python: str | None
    resolved_path: Path


@dataclass(frozen=True)
class ObjectsEntry:
    """The tool that prints the list of objects."""

    path: str
    params: str
    python: str | None
    resolved_path: Path


@dataclass(frozen=True)
class SqlServerEntry:
    """One SQL Server the table can be sent to."""

    name: str
    server: str
    database: str
    user: str | None
    password: str | None
    driver: str
    encrypt: bool
    trust_server_certificate: bool
    # True when the section wrote a driver of its own. A driver that is
    # written is used as it stands; otherwise the newest one installed is.
    driver_configured: bool = False


@dataclass(frozen=True)
class Settings:
    """Everything the tool needs to start."""

    config_path: Path
    history_path: Path
    logins: tuple[str, ...]
    scripts: tuple[ScriptEntry, ...]
    history_limit: int
    output_dir: Path | None = None
    schema: SchemaEntry | None = None
    objects: ObjectsEntry | None = None
    servers: tuple[SqlServerEntry, ...] = ()
    sql_table_prefix: str = DEFAULT_SQL_TABLE_PREFIX
    sql_batch_size: int = DEFAULT_SQL_BATCH_SIZE
    sql_text_step: int = DEFAULT_SQL_TEXT_STEP

    @property
    def output_folder(self) -> Path:
        """Where saved output goes: the configured folder, or the config's own."""
        if self.output_dir is not None:
            return self.output_dir
        return Path(self.config_path).parent


def make_parser() -> configparser.ConfigParser:
    """A parser configured for this tool's files."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    return parser


def default_config_path() -> Path:
    """Where the config file lives when nothing is passed on the command line."""
    return PROJECT_ROOT / "config" / DEFAULT_CONFIG_NAME


def default_history_path(config_path: Path) -> Path:
    """The history file sits next to the config file."""
    return Path(config_path).parent / DEFAULT_HISTORY_NAME


def resolve_script_path(config_path: Path, raw_path: str) -> Path:
    """A relative script path is relative to the folder holding the config."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return (Path(config_path).parent / candidate).resolve()


def _read_logins(parser: configparser.ConfigParser) -> tuple[str, ...]:
    """The login names, in the order the file lists them.

    Only the keys are used. A value left over from the old window's
    description is ignored, so an existing config keeps working.
    """
    if not parser.has_section("logins"):
        return ()
    return tuple(parser.options("logins"))


def _read_scripts(parser: configparser.ConfigParser, config_path: Path) -> tuple[ScriptEntry, ...]:
    # Imported here because scriptdef imports this module for ScriptEntry.
    from .scriptdef import tokenize_params

    scripts = []
    for section in parser.sections():
        if not section.startswith("script:"):
            continue
        name = section.split(":", 1)[1].strip()
        if not name:
            continue
        raw_path = (parser.get(section, "path", fallback="") or "").strip()
        if not raw_path:
            raise ConfigError(config_path, f"section [{section}] has no 'path'")
        python = (parser.get(section, "python", fallback="") or "").strip()
        params = parser.get(section, "params", fallback="")
        try:
            tokenize_params(params)
        except ValueError as exc:
            # An unbalanced quote would otherwise crash the window at startup.
            raise ConfigError(
                config_path, f"section [{section}] has an unusable params template: {exc}"
            ) from exc
        scripts.append(
            ScriptEntry(
                name=name,
                path=raw_path,
                params=params,
                description=parser.get(section, "description", fallback=""),
                python=python or None,
                resolved_path=resolve_script_path(config_path, raw_path),
            )
        )
    return tuple(scripts)


def _read_schema(parser: configparser.ConfigParser, config_path: Path) -> SchemaEntry | None:
    """The schema tool, or None when the config does not name one.

    The section is read the way a script section is: a missing path or a
    parameter template that cannot be tokenised is a configuration error, so
    the problem shows up at startup rather than when F7 is pressed.
    """
    if not parser.has_section("schema"):
        return None
    from .scriptdef import tokenize_params

    raw_path = (parser.get("schema", "path", fallback="") or "").strip()
    if not raw_path:
        raise ConfigError(config_path, "section [schema] has no 'path'")
    python = (parser.get("schema", "python", fallback="") or "").strip()
    params = parser.get("schema", "params", fallback="")
    try:
        tokenize_params(params)
    except ValueError as exc:
        raise ConfigError(
            config_path, f"section [schema] has an unusable params template: {exc}"
        ) from exc
    return SchemaEntry(
        path=raw_path,
        params=params,
        python=python or None,
        resolved_path=resolve_script_path(config_path, raw_path),
    )


def _read_objects(parser: configparser.ConfigParser, config_path: Path) -> ObjectsEntry | None:
    """The objects tool, or None when the config does not name one.

    The section is read the way the schema section is: a missing path or a
    parameter template that cannot be tokenised is a configuration error, so
    the problem shows up at startup rather than when F8 is pressed.
    """
    if not parser.has_section("objects"):
        return None
    from .scriptdef import tokenize_params

    raw_path = (parser.get("objects", "path", fallback="") or "").strip()
    if not raw_path:
        raise ConfigError(config_path, "section [objects] has no 'path'")
    python = (parser.get("objects", "python", fallback="") or "").strip()
    params = parser.get("objects", "params", fallback="")
    try:
        tokenize_params(params)
    except ValueError as exc:
        raise ConfigError(
            config_path, f"section [objects] has an unusable params template: {exc}"
        ) from exc
    return ObjectsEntry(
        path=raw_path,
        params=params,
        python=python or None,
        resolved_path=resolve_script_path(config_path, raw_path),
    )


def _option(parser: configparser.ConfigParser, section: str, key: str) -> str:
    """An option of a section, whatever case its key was written in.

    The parser keeps a key as it was written, so that a login name such as
    Scott@Example.com keeps its case. A section written in capitals, as
    [SQLSERVER:UAT] with SERVER and DATABASE, therefore has to be looked for
    without regard to case here. Nothing else reads keys this way.
    """
    for name, value in parser.items(section):
        if name.lower() == key:
            return value
    return ""


def _read_flag(
    parser: configparser.ConfigParser,
    section: str,
    key: str,
    default: bool,
    config_path: Path,
) -> bool:
    """A yes or no option, or the default when it is left out."""
    raw = (_option(parser, section, key) or "").strip().lower()
    if not raw:
        return default
    if raw in ("yes", "true", "on", "1"):
        return True
    if raw in ("no", "false", "off", "0"):
        return False
    raise ConfigError(config_path, f"section [{section}] has an unusable {key}: {raw!r}")


def _read_sql_servers(
    parser: configparser.ConfigParser, config_path: Path
) -> tuple[SqlServerEntry, ...]:
    """The SQL Servers, in the order the file lists them.

    The section name and its keys are read without regard to case, so a
    section written as [SQLSERVER:UAT] with SERVER and DATABASE is used as
    it stands; the name after the colon keeps the case it was written with.

    A section with no server or no database is a configuration error, so the
    problem shows up at startup rather than when the table is sent.
    """
    servers = []
    for section in parser.sections():
        if not section.lower().startswith("sqlserver:"):
            continue
        name = section.split(":", 1)[1].strip()
        if not name:
            continue
        server = (_option(parser, section, "server") or "").strip()
        if not server:
            raise ConfigError(config_path, f"section [{section}] has no 'server'")
        database = (_option(parser, section, "database") or "").strip()
        if not database:
            raise ConfigError(config_path, f"section [{section}] has no 'database'")
        user = (_option(parser, section, "user") or "").strip() or None
        # A password is taken as it is written, spaces included.
        password = _option(parser, section, "password") or None
        driver = (_option(parser, section, "driver") or "").strip()
        servers.append(
            SqlServerEntry(
                name=name,
                server=server,
                database=database,
                user=user,
                password=password,
                driver=driver or DEFAULT_SQL_DRIVER,
                driver_configured=bool(driver),
                encrypt=_read_flag(parser, section, "encrypt", True, config_path),
                trust_server_certificate=_read_flag(
                    parser, section, "trust_server_certificate", True, config_path
                ),
            )
        )
    return tuple(servers)


def _read_sql_table_prefix(parser: configparser.ConfigParser) -> str:
    """The prefix every table the tool creates or clears has to start with.

    A key that is left out means SFEX_; a key written with nothing after it
    turns the rule off.
    """
    if not parser.has_section("settings") or not parser.has_option(
        "settings", "sql_table_prefix"
    ):
        return DEFAULT_SQL_TABLE_PREFIX
    return parser.get("settings", "sql_table_prefix").strip()


def _read_whole_number(
    parser: configparser.ConfigParser, key: str, default: int, config_path: Path
) -> int:
    """A whole number of at least one from [settings], or the default.

    The key is read whatever case it was written in. A value that is not a
    number, or is below one, is a configuration error, so it shows up at
    startup rather than when the table is sent.
    """
    if not parser.has_section("settings"):
        return default
    raw = (_option(parser, "settings", key) or "").strip()
    if not raw:
        return default
    try:
        number = int(raw)
    except ValueError as exc:
        raise ConfigError(config_path, f"{key} is not a number: {raw!r}") from exc
    if number < 1:
        raise ConfigError(config_path, f"{key} must be at least 1: {number}")
    return number


def _read_sql_batch_size(parser: configparser.ConfigParser, config_path: Path) -> int:
    """How many rows go to the server in one batch."""
    return _read_whole_number(parser, "sql_batch_size", DEFAULT_SQL_BATCH_SIZE, config_path)


def _read_sql_text_step(parser: configparser.ConfigParser, config_path: Path) -> int:
    """The step a text column's length is rounded up to."""
    return _read_whole_number(parser, "sql_text_step", DEFAULT_SQL_TEXT_STEP, config_path)


def _read_history_limit(parser: configparser.ConfigParser, config_path: Path) -> int:
    if not parser.has_section("settings"):
        return DEFAULT_HISTORY_LIMIT
    raw = (parser.get("settings", "history_limit", fallback="") or "").strip()
    if not raw:
        return DEFAULT_HISTORY_LIMIT
    try:
        limit = int(raw)
    except ValueError as exc:
        raise ConfigError(config_path, f"history_limit is not a number: {raw!r}") from exc
    if limit < 0:
        raise ConfigError(config_path, f"history_limit must not be negative: {limit}")
    return limit


def _read_output_dir(parser: configparser.ConfigParser, config_path: Path) -> Path | None:
    """The saved-output folder, or None when the config does not name one.

    A relative value is relative to the folder holding the config file, the
    same rule as a script path.
    """
    if not parser.has_section("settings"):
        return None
    raw = (parser.get("settings", "output_dir", fallback="") or "").strip()
    if not raw:
        return None
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate
    return (Path(config_path).parent / candidate).resolve()


def load_settings(config_path: Path, history_path: Path | None = None) -> Settings:
    """Read the config file. Raises ConfigError when it cannot be used."""
    config_path = Path(config_path)
    if not config_path.is_file():
        raise ConfigError(config_path, "file not found")
    parser = make_parser()
    try:
        with config_path.open("r", encoding="utf-8-sig") as handle:
            parser.read_file(handle)
    except configparser.Error as exc:
        raise ConfigError(config_path, str(exc)) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(config_path, str(exc)) from exc
    # A [DEFAULT] section would otherwise leak its keys into every other
    # section: its options would be listed as logins, and a script section
    # with no path of its own would silently inherit one. The tool ignores it.
    parser.defaults().clear()
    return Settings(
        config_path=config_path,
        history_path=Path(history_path) if history_path else default_history_path(config_path),
        logins=_read_logins(parser),
        scripts=_read_scripts(parser, config_path),
        history_limit=_read_history_limit(parser, config_path),
        output_dir=_read_output_dir(parser, config_path),
        schema=_read_schema(parser, config_path),
        objects=_read_objects(parser, config_path),
        servers=_read_sql_servers(parser, config_path),
        sql_table_prefix=_read_sql_table_prefix(parser),
        sql_batch_size=_read_sql_batch_size(parser, config_path),
        sql_text_step=_read_sql_text_step(parser, config_path),
    )
