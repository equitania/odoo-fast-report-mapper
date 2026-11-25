# Copyright 2014-now Equitania Software GmbH - Pforzheim - Germany
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

"""
Machine-readable NDJSON event emitter for odoo-fast-report-mapper.

When the CLI is invoked with ``--json`` the tool emits one JSON object per line
(newline-delimited JSON / NDJSON) on stdout instead of human-readable log lines.
This gives GUI front-ends (e.g. the Tauri wrapper ``odoo-fr-mapper-gui``) a stable,
parseable integration surface — no need to scrape colored log output.

Event schema (the GUI contract). Every object carries an ``"event"`` key:

    {"event": "connection", "status": "ok",  "server": "...", "database": "...",
     "user": "...", "version": "18", "workflow": 0, "error": null}
    {"event": "connection", "status": "error", "error": "..."}
    {"event": "start",   "workflow": 0, "total": 42}
    {"event": "report",  "index": 3, "total": 42, "name": "eq_fr_core_sale_order",
     "status": "ok", "error": null}
    {"event": "report",  "index": 4, "total": 42, "name": "eq_fr_core_invoice",
     "status": "failed", "error": "Dependencies not installed"}
    {"event": "summary", "total": 42, "failed": 1,
     "failures": [{"name": "eq_fr_core_invoice", "error": "..."}]}
    {"event": "done",    "status": "success"}

``done.status`` is the authoritative outcome for consumers and mirrors the process
exit code:

    success           -> exit 0
    config_error      -> exit 2   (missing/invalid .env or env vars)
    aborted           -> exit 3   (user declined the confirmation prompt)
    partial_failure   -> exit 4   (some reports failed to map)
    error             -> exit 1   (unexpected/uncaught failure)

A disabled emitter (``enabled=False``) is a cheap no-op, so the same call sites work
whether or not ``--json`` was requested.
"""

from __future__ import annotations

import json
import sys
from typing import IO, Any

# done.status  ->  process exit code
EXIT_CODES: dict[str, int] = {
    "success": 0,
    "error": 1,
    "config_error": 2,
    "aborted": 3,
    "partial_failure": 4,
}


class EventEmitter:
    """Emit structured NDJSON events on a stream when enabled.

    Args:
        enabled: When ``False`` every :meth:`emit` call is a no-op. This lets the
            default (human-readable) CLI path share the exact same call sites as the
            ``--json`` path without branching at every emission point.
        stream: Target stream. Defaults to ``sys.stdout``. Resolved lazily on each
            emit so tests can monkey-patch ``sys.stdout`` (e.g. Click's CliRunner)
            after the emitter was constructed.
    """

    def __init__(self, enabled: bool = False, stream: IO[str] | None = None) -> None:
        self.enabled = enabled
        self._stream = stream

    def emit(self, event: str, **fields: Any) -> None:
        """Write a single ``{"event": event, **fields}`` JSON object + newline.

        No-op when the emitter is disabled. Output is flushed immediately so a GUI
        consuming the pipe sees each event as it happens (live progress), and
        ``ensure_ascii=False`` keeps German umlauts and other Unicode intact.
        """
        if not self.enabled:
            return
        stream = self._stream if self._stream is not None else sys.stdout
        payload: dict[str, Any] = {"event": event, **fields}
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
        stream.flush()
