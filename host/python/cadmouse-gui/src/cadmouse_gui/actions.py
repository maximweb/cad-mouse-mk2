"""Callbacks of the buttons that talk to the device over the settings port."""

import base64
import binascii
from datetime import datetime
import json
import math
import time

from dash import ALL, Input, Output, State, ctx, dcc, html, no_update

from cadmouse.settings import PARAMETER_TYPES

from .capture_session import DEFAULT_FOLDER
from .common import result_line
from .device import MAINTENANCE
from .settings_page import setting_value_from_control, setting_value_to_control
from .try_view import changed_powers

# section of a result: element that shows it
RESULT_AREAS = {
    "connection": "connection-result", "settings": "settings-result", "calibration": "calibration-result",
    "maintenance": "maintenance-result", "monitor": "monitor-result", "limits": "limits-apply-result",
    "try": "try-save-result",
}
_SECTIONS = {
    "connect": "connection", "discovered-port": "connection", "confirm-auto-connect": "connection",
    "disconnect": "connection", "header-disconnect": "connection", "read-settings": "settings", "apply-settings": "settings",
    "discard-settings": "settings", "upload-settings": "settings", "download-settings": "settings",
    "calibration-status": "calibration", "calibration-data": "calibration", "confirm-calibration": "calibration",
    "confirm-maintenance": "maintenance", "monitor-start": "monitor", "monitor-stop": "monitor",
}


def outcome(section, text, ok=True, data=None):
    """Describe a finished action for the section that started it; `time` makes repeats visible."""
    return {"section": section, "ok": ok, "text": text, "data": data, "time": time.time()}


def calibration_value(name, value):
    """Show a calibration value with its unit; rotation offsets are sent in radians.

    Args:
        name: Field of a calibration reply.
        value: Its text as received.

    Returns:
        The text to show, which is the received one for fields without a unit.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if name.startswith("moment_"):
        return f"{number:.4f} A·m²"
    if name.startswith("offset_r"):
        return f"{math.degrees(number):.3f}°"
    if name.startswith("offset_"):
        return f"{number:.3f} mm"
    return str(value)


def _data_table(data):
    return html.Table(html.Tbody([
        html.Tr([html.Th(key.replace("_", " ")), html.Td(calibration_value(key, value))])
        for key, value in data.items()
    ]), className="data-table")


def register(app, controller, capture):
    """Connect the device actions to the app."""

    def form(ids, settings):
        return [setting_value_to_control(item["name"], settings.get(item["name"])) for item in ids]

    def changes_text(applied):
        return ", ".join(f"{name}={value}" for name, value in applied.items())

    @app.callback(
        Output("action-result", "data"),
        Output("loaded-settings", "data"),
        Output({"type": "setting", "name": ALL}, "value"),
        Output("download", "data"),
        Output("port", "value"),
        Input("connect", "n_clicks"), Input("disconnect", "n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        Input("read-settings", "n_clicks"), Input("apply-settings", "n_clicks"),
        Input("discard-settings", "n_clicks"),
        Input("calibration-status", "n_clicks"), Input("calibration-data", "n_clicks"),
        Input("confirm-calibration", "submit_n_clicks"), Input("confirm-maintenance", "submit_n_clicks"),
        Input("monitor-start", "n_clicks"), Input("monitor-stop", "n_clicks"),
        Input("upload-settings", "contents"), Input("download-settings", "n_clicks"),
        Input("discovered-port", "data"), Input("header-disconnect", "n_clicks"),
        State("port", "value"), State("pending-maintenance", "data"),
        State("interval", "value"), State("window", "value"),
        State("loaded-settings", "data"),
        State({"type": "setting", "name": ALL}, "id"),
        State({"type": "setting", "name": ALL}, "value"),
        prevent_initial_call=True,
    )
    def action(_connect, _disconnect, _auto_connect, _read, _apply, _discard, _status, _data, _calibrate,
               _maintenance, _start, _stop, upload, _download, discovered, _header, port, maintenance,
               interval, window, loaded, ids, values):
        trigger = ctx.triggered_id
        section = _SECTIONS[trigger]
        unchanged = [no_update] * len(ids)
        cleared = [None] * len(ids)
        connected_port = None

        def done(text, loaded_value=no_update, fields=unchanged, download=no_update, port_value=no_update,
                 ok=True, data=None):
            return outcome(section, text, ok, data), loaded_value, fields, download, port_value

        try:
            if trigger in ("connect", "discovered-port", "confirm-auto-connect"):
                if trigger == "confirm-auto-connect":
                    connected_port = controller.call("auto-connect")["port"]
                else:
                    target = port if trigger == "connect" else discovered["port"]
                    controller.call("connect", target)
                    connected_port = target
                settings = controller.call("settings")
                return done(f"Connected to {connected_port}; settings loaded.", settings, form(ids, settings),
                            port_value=no_update if trigger == "connect" else connected_port)
            if trigger in ("disconnect", "header-disconnect"):
                return done(controller.call("disconnect"), None, cleared)
            if trigger == "discard-settings":
                if loaded is None:
                    raise ValueError("There is nothing to return to.")
                return done("Changes discarded.", fields=form(ids, loaded))
            if trigger == "read-settings":
                settings = controller.call("settings")
                return done("Settings read from device.", settings, form(ids, settings))
            if trigger == "apply-settings":
                if loaded is None:
                    raise ValueError("Read settings before applying changes.")
                patch = {}
                for item, value in zip(ids, values):
                    name = item["name"]
                    value = setting_value_from_control(name, value)
                    if name in loaded and value != loaded[name]:
                        patch[name] = value
                if not patch:
                    raise ValueError("No settings have changed.")
                applied = controller.call("apply", patch)
                try:
                    settings = controller.call("settings")
                except (RuntimeError, ValueError, OSError) as error:
                    raise RuntimeError(
                        f"Settings applied: {changes_text(applied)}; readback failed: {error}"
                    ) from error
                return done(f"Applied and read back: {changes_text(applied)}", settings, form(ids, settings))
            if trigger in ("calibration-status", "calibration-data", "confirm-calibration"):
                name = {"calibration-status": "status", "calibration-data": "data",
                        "confirm-calibration": "start"}[trigger]
                result = controller.call("calibration", name)
                text = {"status": "Status read.", "data": "Data read.",
                        "start": "Calibration started. Move the knob through its range."}[name]
                return done(text, data=result if isinstance(result, dict) else None)
            if trigger == "confirm-maintenance":
                if not maintenance:
                    raise ValueError("Select a maintenance action.")
                controller.call("maintenance", maintenance, True)
                text = f"{MAINTENANCE[maintenance][0]}: done."
                try:
                    settings = controller.call("settings")
                except (RuntimeError, ValueError, OSError):
                    return done(f"{text} Reload the settings once the device is back.", None, cleared)
                return done(text, settings, form(ids, settings))
            if trigger in ("monitor-start", "monitor-stop"):
                return done(controller.call("monitor", trigger == "monitor-start", interval, window))
            if trigger == "upload-settings":
                if not upload or loaded is None:
                    raise ValueError("Read device settings before loading a JSON patch.")
                _, encoded = upload.split(",", 1)
                patch = json.loads(base64.b64decode(encoded, validate=True))
                if not isinstance(patch, dict):
                    raise ValueError("Settings JSON must be an object.")
                unknown = set(patch) - set(PARAMETER_TYPES)
                if unknown:
                    raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
                return done("Loaded into the form; press Apply to write.", fields=[
                    setting_value_to_control(item["name"], patch[item["name"]]) if item["name"] in patch else value
                    for item, value in zip(ids, values)
                ])
            settings = controller.call("settings")
            return done("Downloaded the current device settings.", download=dcc.send_string(
                json.dumps(settings, indent=2, sort_keys=True) + "\n", "cadmouse-settings.json"))
        except (RuntimeError, ValueError, OSError, TypeError, binascii.Error) as error:
            if connected_port is not None:
                return done(f"Connected to {connected_port}, but settings could not be read: {error}", None,
                            cleared, port_value=no_update if trigger == "connect" else connected_port, ok=False)
            if trigger in ("connect", "discovered-port") and controller.connection()[0] is None:
                return done(str(error), None, cleared, ok=False)
            return done(str(error), None if trigger == "apply-settings" else no_update, ok=False)

    @app.callback(
        Output("action-result", "data", allow_duplicate=True),
        Output("loaded-settings", "data", allow_duplicate=True),
        Output({"type": "setting", "name": ALL}, "value", allow_duplicate=True),
        Input("limits-apply", "n_clicks"),
        State("limits-suggestion", "data"),
        State({"type": "setting", "name": ALL}, "id"),
        prevent_initial_call=True,
    )
    def apply_limits(_clicks, suggestion, ids):
        unchanged = [no_update] * len(ids)
        try:
            if not suggestion:
                raise ValueError("Run a session or show a saved one first.")
            result = controller.call("apply-limits", suggestion["rows"], suggestion["path"])
            if not result["applied"]:
                return outcome("limits", "The device already has these limits."), no_update, unchanged
            settings = controller.call("settings")
        except (RuntimeError, ValueError, OSError) as error:
            return outcome("limits", str(error), False), no_update, unchanged
        message = f"Applied: {changes_text(result['applied'])}. Previous settings saved to {result['backup']}"
        return outcome("limits", message), settings, form(ids, settings)

    @app.callback(
        Output("action-result", "data", allow_duplicate=True),
        Output("loaded-settings", "data", allow_duplicate=True),
        Output({"type": "setting", "name": ALL}, "value", allow_duplicate=True),
        Input("try-save", "n_clicks"),
        State({"type": "setting", "name": ALL}, "id"),
        prevent_initial_call=True,
    )
    def save_powers(_clicks, ids):
        unchanged = [no_update] * len(ids)
        try:
            changes = changed_powers(capture.snapshot())
            if not changes:
                raise ValueError("Nothing to save.")
            backup = DEFAULT_FOLDER / f"try-backup-{datetime.now():%Y%m%d-%H%M%S}.json"
            result = controller.call("apply-backed-up", changes, backup)
            if not result["applied"]:
                return outcome("try", "The device already has these values."), no_update, unchanged
            settings = controller.call("settings")
        except (RuntimeError, ValueError, OSError) as error:
            return outcome("try", str(error), False), no_update, unchanged
        message = f"Saved: {changes_text(result['applied'])}. Previous settings saved to {result['backup']}"
        return outcome("try", message), settings, form(ids, settings)

    @app.callback(
        [Output(area, "children") for area in RESULT_AREAS.values()],
        Input("action-result", "data"),
        prevent_initial_call=True,
    )
    def show_result(result):
        line = result_line(result["text"], result["ok"])
        if result["data"]:
            line = [line, _data_table(result["data"])]
        return [line if section == result["section"] else no_update for section in RESULT_AREAS]
