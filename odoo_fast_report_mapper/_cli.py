# Copyright 2014-now Equitania Software GmbH - Pforzheim - Germany
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from __future__ import annotations

import json
import logging
import os
from typing import Any, NoReturn

import click

from . import _utils
from .__version__ import __author__, __url__, __version__
from ._events import EXIT_CODES, EventEmitter
from ._exceptions import OdooConnectionError
from ._logging import disable_console_logging, get_logger, setup_logging

# Setup logging
setup_logging(level=logging.INFO)
logger = get_logger(__name__)

WORKFLOW_LABELS = {
    0: "Mapping only",
    1: "Testing only",
    2: "Mapping + Testing",
}


def print_banner() -> None:
    """Print professional banner with version information"""
    banner = """
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║              ⚡ Odoo FastReport Mapper & Testing Tool ⚡                     ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
    click.echo(banner)
    click.echo(f"  Version: {__version__}")
    click.echo(f"  Author:  {__author__}")
    click.echo(f"  URL:     {__url__}")
    click.echo()
    click.echo("  FastReport Integration for Odoo - Mapping, Testing & Validation")
    click.echo()


def init_callback(ctx: click.Context, param: click.Parameter, value: bool) -> None:
    """Handle --init flag before other prompts."""
    if not value:
        return
    target_dir = os.getcwd()
    try:
        env_file = _utils.generate_env_template(target_dir)
        click.echo(f"  Created .env template at: {env_file}")
        click.echo("  Edit the file with your Odoo connection details")
    except FileExistsError as e:
        click.echo(f"  Warning: {e}")
    ctx.exit()


def _resolve_selection(selection: str, count: int) -> list[int] | None:
    """Parse a selection string into a list of valid 1-based indices.

    Args:
        selection: Either ``"all"`` (case-insensitive) or a comma-separated list of
            1-based indices (e.g. ``"1,3,5"``).
        count: Total number of selectable items.

    Returns:
        List of valid 1-based indices (out-of-range indices are dropped), or ``None``
        if the string could not be parsed as integers.
    """
    if selection.strip().lower() == "all":
        return list(range(1, count + 1))
    try:
        indices = [int(x.strip()) for x in selection.split(",")]
    except ValueError:
        return None
    return [i for i in indices if 1 <= i <= count]


def _get_selection_string(select_ids: str | None, non_interactive: bool) -> str:
    """Resolve the selection string without blocking when running non-interactively.

    Precedence: an explicit ``--select-ids`` value wins; otherwise ``"all"`` in
    non-interactive mode; otherwise fall back to the interactive prompt.
    """
    if select_ids is not None:
        return select_ids
    if non_interactive:
        return "all"
    selection: str = click.prompt("  Select reports (e.g. 1,3,5 or 'all')", type=str, default="all")
    return selection


def _run_list_yaml_json(ctx: click.Context, yaml_path: str) -> NoReturn:
    """--list-yaml-json: offline metadata dump for GUI file pickers. No banner, no connection."""
    try:
        items = _utils.list_yaml_reports(yaml_path)
    except Exception as e:  # any parse/path failure is surfaced as JSON, never as a traceback
        click.echo(json.dumps({"error": str(e)}, ensure_ascii=False))
        ctx.exit(EXIT_CODES["config_error"])
    yaml_rows = [{"filename": i["filename"], "report_name": i["report_name"], "model": i["model"]} for i in items]
    click.echo(json.dumps(yaml_rows, ensure_ascii=False))
    ctx.exit(EXIT_CODES["success"])


def _echo_config_error_help(error_msg: str, env_path: str | None) -> None:
    """Explain a configuration error to a human, with guidance matched to its cause."""
    click.echo("\n" + "=" * 80)
    click.echo("  Failed to load connection configuration")
    click.echo("=" * 80)
    click.echo(f"  Reason: {error_msg}")
    click.echo()
    if ".env file not found" in error_msg:
        # File missing
        search_loc = env_path if env_path else f"{os.getcwd()}/.env"
        click.echo(f"  The .env file does not exist at: {search_loc}")
        click.echo("  Run 'odoo-fr-mapper --init' to generate a .env template.")
    elif "Missing required environment variables" in error_msg or "Missing authentication" in error_msg:
        # File loaded but incomplete
        click.echo("  The .env file was found but is missing one or more required entries.")
        click.echo("  Edit the file and add the variables listed above.")
    elif "Invalid ODOO_PORT" in error_msg or "ODOO_WORKFLOW" in error_msg:
        # Bad value in .env
        click.echo("  A value in your .env file is invalid. Correct it and retry.")
    else:
        # Fallback for any other ValueError
        click.echo("  Inspect the message above for the root cause.")
    click.echo()


TLS_INSPECTION_HINT = (
    "The server certificate could not be verified. If the server itself has a valid certificate, "
    "TLS inspection by a firewall, proxy or antivirus on this network is the usual cause: it presents "
    "its own certificate instead. Ask the network admin for an exception for the Odoo host, or add the "
    "inspecting CA certificate to the system trust store. Do not disable certificate verification."
)


def _connection_hint(message: str) -> str | None:
    """Return actionable guidance for well-known connection failures, if any."""
    if "CERTIFICATE_VERIFY_FAILED" in message:
        return TLS_INSPECTION_HINT
    return None


def _exit_connection_failed(ctx: click.Context, emitter: EventEmitter, message: str, exit_key: str) -> NoReturn:
    """Report a failed connection setup, version gate or login on the active channel and exit with ``exit_key``."""
    hint = _connection_hint(message)
    logger.error(message)
    if hint:
        emitter.emit("connection", status="error", error=message, hint=hint)
    else:
        emitter.emit("connection", status="error", error=message)
    emitter.emit("done", status=exit_key)
    if not emitter.enabled:
        click.echo(f"\n  ✗ {message}\n")
        if hint:
            click.echo(f"  Hint: {hint}\n")
    ctx.exit(EXIT_CODES[exit_key])


def _echo_connection_summary(connection: Any, env_file_used: str) -> None:
    """Print the boxed connection summary (human mode only)."""
    workflow_label = WORKFLOW_LABELS.get(connection.workflow, f"Unknown ({connection.workflow})")
    # Never echo any part of the key — terminal history and CI logs may leak it
    auth_label = "API-Key (set, ****)" if connection.auth_method == "api_key" else "Password"

    rows = [
        ("  .env:     ", env_file_used),
        ("  Server:   ", connection.url),
        ("  Port:     ", str(connection.port)),
        ("  Database: ", connection.database),
        ("  User:     ", connection.username),
        ("  Auth:     ", auth_label),
        ("  Workflow: ", workflow_label),
    ]
    title = "  Connection Summary"
    # Compute inner width from longest row, with a sensible floor for aesthetics
    inner_width = max(len(title), max(len(label) + len(value) for label, value in rows))
    inner_width = max(inner_width, 65)
    horiz = "─" * (inner_width + 2)

    click.echo(f"  ┌{horiz}┐")
    click.echo(f"  │ {title.ljust(inner_width)} │")
    click.echo(f"  ├{horiz}┤")
    for label, value in rows:
        click.echo(f"  │ {(label + value).ljust(inner_width)} │")
    click.echo(f"  └{horiz}┘")
    click.echo()


def _echo_table(heading: str, columns: list[tuple[str, int]], rows: list[tuple[str, ...]]) -> None:
    """Print a numbered selection table; ``columns`` is a list of (title, width)."""
    click.echo(f"\n  {heading}\n")
    click.echo(f"  {'#':>3}  " + " ".join(f"{title:<{width}}" for title, width in columns))
    click.echo(f"  {'---':>3}  " + " ".join("─" * width for _, width in columns))
    for i, row in enumerate(rows, 1):
        cells = " ".join(f"{value:<{width}}" for value, (_, width) in zip(row, columns, strict=True))
        click.echo(f"  {i:>3}  {cells}")
    click.echo()


def _exit_nothing_to_do(ctx: click.Context, emitter: EventEmitter, message: str) -> NoReturn:
    """Exit successfully when there is nothing to process."""
    emitter.emit("done", status="success")
    if not emitter.enabled:
        click.echo(message)
    ctx.exit(EXIT_CODES["success"])


def _select_indices(
    ctx: click.Context, emitter: EventEmitter, select_ids: str | None, non_interactive: bool, count: int
) -> list[int]:
    """Return the chosen 1-based indices, or exit if the selection is invalid or empty."""
    indices = _resolve_selection(_get_selection_string(select_ids, non_interactive), count)
    if not indices:
        if emitter.enabled:
            emitter.emit("done", status="error")
            ctx.exit(EXIT_CODES["config_error"])
        click.echo("  Invalid selection. Aborting." if indices is None else "  No reports selected. Aborting.")
        ctx.exit(EXIT_CODES["success"])
    return indices


def _collect_yaml_from_odoo(
    ctx: click.Context,
    emitter: EventEmitter,
    connection: Any,
    yaml_path: str,
    select_ids: str | None,
    non_interactive: bool,
) -> int:
    """Collect mode: export selected FastReport entries from Odoo to YAML. Returns the report count."""
    logger.info("Collecting YAML report entries...")

    available_reports = connection.list_fast_reports()
    if not available_reports:
        _exit_nothing_to_do(ctx, emitter, "  No FastReport entries found in database.")

    if not emitter.enabled:
        _echo_table(
            f"Found {len(available_reports)} FastReport(s):",
            [("Report Name", 40), ("Model", 25), ("Company", 20)],
            [(r["report_name"], r["model"], r["company"]) for r in available_reports],
        )

    indices = _select_indices(ctx, emitter, select_ids, non_interactive, len(available_reports))
    selected_ids = [available_reports[i - 1]["id"] for i in indices]

    logger.info(f"Collecting {len(selected_ids)} selected report(s)...")
    # Suppress the tqdm bar in --json mode so it does not corrupt the NDJSON stream.
    extra = {"show_progress": False} if emitter.enabled else {}
    connection.collect_report_entries(yaml_path, report_ids=selected_ids, **extra)
    return len(selected_ids)


def _load_selected_reports(
    ctx: click.Context, emitter: EventEmitter, yaml_path: str, select_ids: str | None, non_interactive: bool
) -> list[Any]:
    """--select: show the YAML files, let the user pick, and build the chosen reports."""
    report_items = _utils.list_yaml_reports(yaml_path)
    if not report_items:
        _exit_nothing_to_do(ctx, emitter, "  No YAML report files found.")

    if not emitter.enabled:
        _echo_table(
            f"Found {len(report_items)} YAML report(s):",
            [("Filename", 40), ("Report Name", 35), ("Model", 25)],
            [(item["filename"], item["report_name"], item["model"]) for item in report_items],
        )

    indices = _select_indices(ctx, emitter, select_ids, non_interactive, len(report_items))
    selected_yamls = [report_items[i - 1]["yaml_object"] for i in indices]

    logger.info(f"Processing {len(selected_yamls)} selected report(s)...")
    return _utils.build_reports_from_yaml_objects(selected_yamls)


def _run_workflow(connection: Any, reports: list[Any], emitter: EventEmitter) -> list[tuple[str, str]]:
    """Run mapping and/or testing as configured by ODOO_WORKFLOW. Returns the failed reports."""
    failed_reports: list[tuple[str, str]] = []
    if connection.workflow not in WORKFLOW_LABELS:
        logger.error("Invalid workflow configuration parameter value!")
        raise ValueError("Workflow must be 0 (mapping), 1 (testing), or 2 (both)")
    if connection.workflow in (0, 2):
        logger.info("Starting report mapping...")
        failed_reports += connection.map_reports(reports, emit=emitter)
    if connection.workflow in (1, 2):
        logger.info(f"Testing report rendering for database: {connection.database}")
        failed_reports += connection.test_fast_report_rendering(reports, emit=emitter) or []
    return failed_reports


def _report_outcome(
    emitter: EventEmitter, total_reports: int, failed_reports: list[tuple[str, str]], yaml_path: str
) -> None:
    """Final outcome — summary + terminal 'done' event (json) or human banner."""
    if emitter.enabled:
        emitter.emit(
            "summary",
            total=total_reports,
            failed=len(failed_reports),
            failures=[{"name": name, "error": error} for name, error in failed_reports],
        )
        emitter.emit("done", status="partial_failure" if failed_reports else "success")
    elif failed_reports:
        click.echo()
        click.echo(f"  ⚠ {len(failed_reports)} of {total_reports} report(s) failed:")
        for name, error in failed_reports:
            # Truncate long error messages
            short_error = error[:80] + "..." if len(error) > 80 else error
            click.echo(f"    - {name}: {short_error}")
        click.echo()
        click.echo("  Tip: Re-run failed reports individually with:")
        click.echo(f"    odoo-fr-mapper --yaml_path={yaml_path} --select")
        click.echo()
    else:
        logger.info("✅ Processing completed successfully!")
        click.echo("\n" + "=" * 80)
        click.echo("  ✅ All operations completed successfully!")
        click.echo("=" * 80 + "\n")


@click.command()
@click.version_option(version=__version__)
@click.option(
    "--init",
    is_flag=True,
    callback=init_callback,
    expose_value=False,
    is_eager=True,
    help="Generate .env template in current directory and exit.",
)
@click.option(
    "--yaml_path",
    help="Path to folder containing YAML report definition files.",
    prompt="Please enter the path to your YAML reports folder",
)
@click.option(
    "--env_path",
    default=None,
    help="Path to .env file or directory containing it. Default: current directory.",
)
@click.option(
    "--select",
    is_flag=True,
    default=False,
    help="Show interactive table of YAML files and select which to process (e.g. 1,3,5 or 'all').",
)
@click.option(
    "--select-ids",
    "select_ids",
    default=None,
    help="Non-interactive selection: comma-separated 1-based indices (e.g. 1,3,5) or 'all'. "
    "Bypasses the interactive selection prompt for --select and collect mode.",
)
@click.option(
    "--non-interactive",
    "-y",
    "non_interactive",
    is_flag=True,
    default=False,
    help="Skip the confirmation prompt (assume yes). Selection defaults to 'all' unless --select-ids is given.",
)
@click.option(
    "--json",
    "json_output",
    is_flag=True,
    default=False,
    help="Emit machine-readable NDJSON events on stdout instead of human logs. Implies --non-interactive.",
)
@click.option(
    "--check-connection",
    "check_connection",
    is_flag=True,
    default=False,
    help="Log in, report connection status, then exit without mapping or testing.",
)
@click.option(
    "--list-yaml-json",
    "list_yaml_json",
    is_flag=True,
    default=False,
    help="Print YAML report files in --yaml_path as a JSON array and exit (no Odoo connection).",
)
@click.pass_context
def start_odoo_fast_report_mapper(
    ctx: click.Context,
    yaml_path: str,
    env_path: str | None,
    select: bool,
    select_ids: str | None,
    non_interactive: bool,
    json_output: bool,
    check_connection: bool,
    list_yaml_json: bool,
) -> None:
    """Odoo FastReport Mapper - Map, test and manage FastReport entries in Odoo.

    \b
    WORKFLOWS (configured via ODOO_WORKFLOW in .env):
      0 = Mapping only (default) - Create/update ir.actions.report records
      1 = Testing only           - Test FastReport rendering via API
      2 = Mapping + Testing      - Both operations sequentially

    \b
    QUICK START:
      1. Generate config:  odoo-fr-mapper --init
      2. Edit .env with your Odoo connection credentials
      3. Map all reports:  odoo-fr-mapper --yaml_path=./reports_yaml
      4. Map selected:     odoo-fr-mapper --yaml_path=./reports_yaml --select
      5. Custom .env path: odoo-fr-mapper --env_path=./connections/ --yaml_path=./yaml/

    \b
    NON-INTERACTIVE / MACHINE-READABLE MODE (for GUI front-ends & scripting):
      --non-interactive, -y   Skip the confirmation prompt (assume yes).
      --select-ids 1,3,5      Pick reports without the interactive table ('all' allowed).
      --json                  Emit NDJSON events on stdout (implies --non-interactive).
      --check-connection      Log in, report status, exit — backs a GUI "Test" button.
      --list-yaml-json        Dump YAML files in --yaml_path as JSON (no connection).

    \b
    EXIT CODES:
      0 success · 1 unexpected error · 2 configuration/connection error
      3 aborted (confirmation declined) · 4 partial failure (some reports failed)

    \b
    .ENV CONFIGURATION — Server (required):
      ODOO_URL          Odoo server URL (e.g. https://odoo.example.com)
      ODOO_PORT         Server port (443 for HTTPS, 8069 for HTTP)
      ODOO_USER         Odoo username (login email)
      ODOO_DATABASE     Database name
      ODOO_LANGUAGE     Locale code (de_DE, en_US, fr_FR; legacy: ger, eng)

    \b
    .ENV CONFIGURATION — Authentication (REQUIRED — set ONE of these):
      ODOO_PASSWORD     Classic username + password (works with all Odoo versions)
      ODOO_API_KEY      API key (Odoo >= 14, recommended for v16+)
                        Create via Odoo: Preferences → Account Security → New API Key
                        If both are set, ODOO_API_KEY takes precedence with a warning.
                        Pre-login version check rejects API-key auth on Odoo < 14.

    \b
    .ENV CONFIGURATION — Workflow (optional):
      ODOO_WORKFLOW     0=mapping, 1=testing, 2=both (default: 0)
      ODOO_COLLECT_YAML Export reports FROM Odoo to YAML (default: False)
      ODOO_DISABLE_QWEB Disable QWeb reports after mapping (default: True)

    \b
    .ENV FILE LOCATION (--env_path):
      Default:  ./env  (relative to current working directory)
      Override: --env_path can be EITHER a directory OR a file path:
                --env_path=./connections/          → loads ./connections/.env
                --env_path=/abs/path/to/file.env   → loads that exact file
                --env_path=../other-project/.env   → loads relative file

    \b
    INTERACTIVE SELECTION (--select):
      Shows a table of all YAML files with filename, report name, and model.
      Enter comma-separated indices (e.g. 1,3,5) or 'all' to process.
      Without --select, all YAML files in the folder are processed.

    \b
    YAML COLLECTION MODE (ODOO_COLLECT_YAML=True):
      Exports existing FastReport entries from Odoo to YAML files.
      Shows interactive selection of available reports before export.
    """
    if list_yaml_json:
        _run_list_yaml_json(ctx, yaml_path)

    # --json implies non-interactive and routes human logs off stdout so the NDJSON
    # event stream stays clean and parseable.
    if json_output:
        non_interactive = True
        disable_console_logging()
    emitter = EventEmitter(enabled=json_output)

    if not json_output:
        print_banner()

    # Create connection from .env file
    try:
        connection, env_file_used = _utils.create_connection_from_env(env_path=env_path)
    except ValueError as e:
        error_msg = str(e)
        logger.error(f"Configuration error: {error_msg}")
        emitter.emit("connection", status="error", error=error_msg)
        emitter.emit("done", status="config_error")
        if not json_output:
            _echo_config_error_help(error_msg, env_path)
        ctx.exit(EXIT_CODES["config_error"])
    except OdooConnectionError as e:
        # The server could not be reached at all (TLS, DNS, refused) — the configuration
        # loaded fine, so skip the .env guidance and report it as a connection error.
        _exit_connection_failed(ctx, emitter, str(e), "config_error")

    if not json_output:
        _echo_connection_summary(connection, env_file_used)

    # Confirmation prompt — skipped when running non-interactively (or in --json mode).
    if not non_interactive and not click.confirm("  Proceed?", default=True):
        click.echo("\n  Aborted.")
        ctx.exit(EXIT_CODES["aborted"])

    # Pre-login version gate: block API-key auth against Odoo < 14
    try:
        connection.check_api_key_compatibility()
    except ValueError as e:
        _exit_connection_failed(ctx, emitter, str(e), "config_error")

    # Login to Odoo
    try:
        connection.login()
    except OdooConnectionError as e:
        _exit_connection_failed(ctx, emitter, str(e), "error")

    # Connection established — announce it on the machine-readable channel.
    emitter.emit(
        "connection",
        status="ok",
        server=connection.url,
        port=connection.port,
        database=connection.database,
        user=connection.username,
        version=connection.version,
        workflow=connection.workflow,
        error=None,
    )

    # --check-connection: stop right after a successful login (backs the GUI "Test" button).
    if check_connection:
        _exit_nothing_to_do(ctx, emitter, "  ✓ Connection successful.\n")

    failed_reports: list[tuple[str, str]] = []
    if connection.collect_yaml:
        total_reports = _collect_yaml_from_odoo(ctx, emitter, connection, yaml_path, select_ids, non_interactive)
    else:
        if select:
            reports = _load_selected_reports(ctx, emitter, yaml_path, select_ids, non_interactive)
        else:
            reports = _utils.collect_all_reports(yaml_path)
        total_reports = len(reports)
        emitter.emit("start", workflow=connection.workflow, total=total_reports)
        failed_reports = _run_workflow(connection, reports, emitter)

    if connection.disable_qweb:
        logger.info("Disabling QWeb reports...")
        connection.disable_qweb_reports()

    _report_outcome(emitter, total_reports, failed_reports, yaml_path)
    ctx.exit(EXIT_CODES["partial_failure"] if failed_reports else EXIT_CODES["success"])


if __name__ == "__main__":
    start_odoo_fast_report_mapper()
