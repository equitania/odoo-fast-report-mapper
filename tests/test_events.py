# Copyright 2014-now Equitania Software GmbH - Pforzheim - Germany
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

"""Tests for the NDJSON EventEmitter (odoo_fast_report_mapper._events)."""

import io
import json

from odoo_fast_report_mapper._events import EXIT_CODES, EventEmitter


class TestEventEmitterDisabled:
    """A disabled emitter must be a pure no-op."""

    def test_disabled_emits_nothing(self):
        stream = io.StringIO()
        emitter = EventEmitter(enabled=False, stream=stream)
        emitter.emit("connection", status="ok")
        assert stream.getvalue() == ""

    def test_default_is_disabled(self):
        stream = io.StringIO()
        emitter = EventEmitter(stream=stream)
        emitter.emit("report", index=1, total=1, name="x", status="ok")
        assert stream.getvalue() == ""


class TestEventEmitterEnabled:
    """An enabled emitter writes one JSON object per line."""

    def test_emits_single_ndjson_line(self):
        stream = io.StringIO()
        emitter = EventEmitter(enabled=True, stream=stream)
        emitter.emit("done", status="success")
        assert stream.getvalue() == '{"event": "done", "status": "success"}\n'

    def test_event_key_first_and_fields_included(self):
        stream = io.StringIO()
        emitter = EventEmitter(enabled=True, stream=stream)
        emitter.emit("report", index=3, total=42, name="eq_fr_x", status="failed", error="boom")
        obj = json.loads(stream.getvalue())
        assert obj == {
            "event": "report",
            "index": 3,
            "total": 42,
            "name": "eq_fr_x",
            "status": "failed",
            "error": "boom",
        }

    def test_multiple_events_are_newline_delimited(self):
        stream = io.StringIO()
        emitter = EventEmitter(enabled=True, stream=stream)
        emitter.emit("start", workflow=0, total=2)
        emitter.emit("done", status="success")
        lines = stream.getvalue().splitlines()
        assert len(lines) == 2
        assert [json.loads(line)["event"] for line in lines] == ["start", "done"]

    def test_unicode_is_preserved(self):
        stream = io.StringIO()
        emitter = EventEmitter(enabled=True, stream=stream)
        emitter.emit("report", name="Größenübersicht", status="ok")
        assert "Größenübersicht" in stream.getvalue()
        assert json.loads(stream.getvalue())["name"] == "Größenübersicht"


class TestExitCodes:
    """The done.status -> exit code contract."""

    def test_exit_code_mapping(self):
        assert EXIT_CODES["success"] == 0
        assert EXIT_CODES["error"] == 1
        assert EXIT_CODES["config_error"] == 2
        assert EXIT_CODES["aborted"] == 3
        assert EXIT_CODES["partial_failure"] == 4
