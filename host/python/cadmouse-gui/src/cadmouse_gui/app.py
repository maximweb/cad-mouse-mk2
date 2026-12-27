"""Local Dash dashboard: the frame around the pages, and what they share."""

from pathlib import Path
import time

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update
from flask import jsonify
from werkzeug.serving import WSGIRequestHandler

from cadmouse import limits, view

from . import actions
from .capture_session import DEFAULT_FOLDER, CaptureSession
from .capture_view import capture_figure, capture_status
from .controller import DeviceController
from .device import MAINTENANCE, device_page
from .limits_view import guide_text, suggestion_table
from .monitor import monitor_page
from .overview import PAGE_SUMMARIES, overview_page, settings_snapshot
from .plots import graph, live_values
from .settings_page import setting_value_from_control, settings_page
from .try_view import changed_powers, try_status
from .tune import tune_page

PAGES = ("overview", "device", "settings", "monitor", "tune")
_ACTIVITIES = {"capture": "recording", "limits": "limit search", "try": "try view"}
_RUNNING = ("starting", "recording", "stopping")
# Seconds for one repetition of the move shown during a limit session, and the parts of it
# spent going out and held there.
_MOVE_CYCLE, _MOVE_OUT, _MOVE_HELD = 2.4, 0.8, 0.8
# Buttons that need the settings port; the others work without a connection.
_DEVICE_BUTTONS = (
    "read-settings", "download-settings", "upload-button", "apply-settings", "calibration-status",
    "calibration-data", "calibration-start", *[f"maintenance-{action}" for action in MAINTENANCE], "monitor-start",
)


class DashboardRequestHandler(WSGIRequestHandler):
    """Keep HTTP failures visible without logging successful dashboard requests."""

    def log_request(self, code="-", size="-"):
        if not str(code).startswith(("2", "3")):
            super().log_request(code, size)


def field_class(name):
    """Return the class of a setting's wrapper, which depends on where it is placed."""
    if name.startswith("NORMALIZATION_"):
        return "normalization-setting"
    if name.startswith("LED_INPUT_GLOW_") and name.endswith(("_POS_COLOR", "_NEG_COLOR")):
        return "led-palette-control"
    return "setting-field"


def move_output(move, seconds):
    """Return the six values that show a move at a moment of its repetition."""
    _, axis, sign = limits.MOVES[move]
    phase = seconds % _MOVE_CYCLE
    if phase < _MOVE_OUT:
        amount = phase / _MOVE_OUT
    elif phase < _MOVE_OUT + _MOVE_HELD:
        amount = 1.0
    else:
        amount = (_MOVE_CYCLE - phase) / (_MOVE_CYCLE - _MOVE_OUT - _MOVE_HELD)
    output = [0.0] * 6
    output[axis] = sign * amount
    return output


def recent_sessions(folder=DEFAULT_FOLDER):
    """Return dropdown options for the newest limit sessions."""
    paths = sorted(Path(folder).glob("limits-*.csv"), reverse=True)[:20]
    return [{"label": path.name, "value": str(path)} for path in paths]


def _theme_control():
    return html.Div([
        html.Button(icon, id=f"theme-{name}", type="button", title=title, className="theme-option",
                    **{"aria-label": f"{name.title()} theme", "aria-pressed": name == "auto"})
        for name, icon, title in (("auto", "◐", "Auto: follow the system"), ("light", "☼", "Light theme"),
                                  ("dark", "☾", "Dark theme"))
    ], className="theme-control", role="group", **{"aria-label": "Color theme"})


def _layout():
    contents = {
        "overview": overview_page(), "device": device_page(), "settings": settings_page(),
        "monitor": monitor_page(), "tune": tune_page(),
    }
    titles = {"overview": "Overview", **{name: title for name, title, _ in PAGE_SUMMARIES}}
    return html.Div([
        html.Header([
            html.Div([
                html.H1("CAD Mouse MK2"),
                html.Span(id="connection-status", className="connection-status"),
                html.Button("Auto-connect", id="header-connect", type="button", className="header-button",
                            title="Same as Auto-connect on the Device page"),
                html.Button("Disconnect", id="header-disconnect", type="button", className="header-button",
                            title="Same as Disconnect on the Device page", style={"display": "none"}),
                html.Span(id="header-message", className="header-message"),
                html.Span([
                    html.Span(id="capture-banner-text"),
                    html.Button("Stop", id="global-stop"),
                ], id="capture-banner", className="capture-banner", style={"display": "none"}),
            ], className="header-state"),
            _theme_control(),
        ]),
        html.Div([
            html.Nav([
                html.Button(titles[name], id=f"nav-{name}", type="button", className="nav-item") for name in PAGES
            ], **{"aria-label": "Pages"}),
            html.Main([
                html.Div(contents[name], id=f"page-{name}", className="page",
                         style={} if name == "overview" else {"display": "none"})
                for name in PAGES
            ]),
        ], className="shell"),
        html.Footer([
            html.Div([
                html.Button("Activity ▴", id="log-toggle", type="button"),
                html.Span(id="log-last"),
                dcc.Checklist(id="log-polling", options=[{"label": "Show polling", "value": "polling"}], value=[]),
            ], className="log-bar"),
            html.Div(id="log-entries", className="log-entries", style={"display": "none"}),
        ]),
        dcc.Store(id="theme-mode", data="auto"),
        dcc.Store(id="resolved-theme", data="light"),
        dcc.Store(id="page", data="overview"),
        dcc.Store(id="shown"),
        dcc.Store(id="action-result"),
        dcc.Store(id="loaded-settings"),
    ], id="dashboard", className="theme-auto")


def _register_shell(app, controller, capture):
    """Theme, navigation, header, availability of the buttons and the activity log."""

    @app.callback(
        Output("theme-mode", "data"),
        Input("theme-auto", "n_clicks"), Input("theme-light", "n_clicks"), Input("theme-dark", "n_clicks"),
        prevent_initial_call=True,
    )
    def choose_theme(_auto, _light, _dark):
        return ctx.triggered_id.removeprefix("theme-")

    app.clientside_callback(
        """function(mode) {
            const preference = window.matchMedia("(prefers-color-scheme: dark)");
            window.cadmouseThemeMode = mode;
            if (!window.cadmouseThemeListenerInstalled) {
                preference.addEventListener("change", function(event) {
                    if (window.cadmouseThemeMode === "auto") {
                        window.dash_clientside.set_props("resolved-theme", {
                            data: event.matches ? "dark" : "light"
                        });
                    }
                });
                window.cadmouseThemeListenerInstalled = true;
            }
            return mode === "auto" ? (preference.matches ? "dark" : "light") : mode;
        }""",
        Output("resolved-theme", "data"),
        Input("theme-mode", "data"),
    )

    @app.callback(
        Output("dashboard", "className"),
        *[Output(f"theme-{name}", "className") for name in ("auto", "light", "dark")],
        *[Output(f"theme-{name}", "aria-pressed") for name in ("auto", "light", "dark")],
        Input("theme-mode", "data"),
    )
    def set_theme_class(mode):
        names = ("auto", "light", "dark")
        return (f"theme-{mode}", *["theme-option active" if mode == name else "theme-option" for name in names],
                *[mode == name for name in names])

    @app.callback(
        Output("page", "data"),
        *[Input(f"nav-{name}", "n_clicks") for name in PAGES],
        *[Input(f"go-{name}", "n_clicks") for name, _, _ in PAGE_SUMMARIES],
        prevent_initial_call=True,
    )
    def choose_page(*_clicks):
        return ctx.triggered_id.split("-", 1)[1]

    @app.callback(
        *[Output(f"page-{name}", "style") for name in PAGES],
        *[Output(f"nav-{name}", "className") for name in PAGES],
        Output("limits-recent", "options"),
        Input("page", "data"),
    )
    def show_page(page):
        return (*[{} if name == page else {"display": "none"} for name in PAGES],
                *["nav-item active" if name == page else "nav-item" for name in PAGES],
                recent_sessions() if page == "tune" else no_update)

    for tabs, names in (("monitor", ("live", "record")), ("tune", ("limits", "try"))):
        _register_tabs(app, tabs, names)

    # Plots drawn while hidden have no width to go by; this makes them measure again.
    app.clientside_callback(
        """function() {
            setTimeout(function() { window.dispatchEvent(new Event("resize")); }, 50);
            return Date.now();
        }""",
        Output("shown", "data"),
        Input("page", "data"), Input("monitor-tab", "data"), Input("tune-tab", "data"),
    )

    @app.callback(
        *[Output(name, "disabled") for name in _DEVICE_BUTTONS],
        Output("monitor-stop", "disabled"), Output("refresh-ports", "disabled"), Output("probe-ports", "disabled"),
        Output("auto-connect", "disabled"), Output("connect", "disabled"), Output("disconnect", "disabled"),
        Output("limits-apply", "disabled"),
        Output("settings-why", "children"), Output("calibration-why", "children"),
        Output("maintenance-why", "children"), Output("monitor-why", "children"),
        Output("connection-why", "children"),
        Output("connection-status", "children"), Output("connection-status", "className"),
        Output("capture-banner", "style"), Output("capture-banner-text", "children"),
        Output("overview-device", "children"),
        Output("header-connect", "style"), Output("header-connect", "disabled"),
        Output("header-disconnect", "style"), Output("header-disconnect", "disabled"),
        Input("capture-tick", "n_intervals"), Input("action-result", "data"), Input("limits-suggestion", "data"),
    )
    def availability(_tick, _result, suggestion):
        port, monitoring = controller.connection()
        state = capture.snapshot()
        activity = _ACTIVITIES[state["kind"]] if state["state"] in _RUNNING else None
        connected = port is not None
        locked = bool(activity) or not connected
        why = f"Stop the {activity} first." if activity else ("" if connected else "Needs a connection.")
        if activity:
            connection_why = f"Stop the {activity} first."
        else:
            connection_why = "Disconnect to refresh or probe ports." if connected else ""
        status = f"● Connected · {port}" if connected else (
            "● Settings port released" if activity else "● Not connected"
        )
        mode = f"Capture ({activity})" if activity else "Normal"
        device = html.Table(html.Tbody([
            html.Tr([html.Th("Connection"), html.Td(port or "not connected")]),
            html.Tr([html.Th("Mode"), html.Td(mode)]),
        ]), className="data-table")
        return (
            *[locked] * len(_DEVICE_BUTTONS),
            locked or not monitoring,
            bool(activity) or connected, bool(activity) or connected,
            bool(activity) or connected, bool(activity), bool(activity) or not connected,
            locked or not suggestion,
            why, why, why, why, connection_why,
            status, f"connection-status {'ok' if connected else 'off'}",
            {} if activity else {"display": "none"},
            f"Capture mode: {activity}; the pointer is paused." if activity else "",
            device,
            {"display": "none"} if connected else {}, bool(activity),
            {} if connected else {"display": "none"}, bool(activity),
        )

    @app.callback(Output("global-stop", "title"), Input("global-stop", "n_clicks"), prevent_initial_call=True)
    def stop_activity(_clicks):
        capture.stop()
        return "Stopping."

    @app.callback(
        Output("log-entries", "style"), Output("log-toggle", "children"),
        Input("log-toggle", "n_clicks"), prevent_initial_call=True,
    )
    def toggle_log(clicks):
        is_open = clicks % 2 == 1
        return ({} if is_open else {"display": "none"}), ("Activity ▾" if is_open else "Activity ▴")

    @app.callback(
        Output("log-entries", "children"), Output("log-last", "children"),
        Input("display-tick", "n_intervals"), Input("action-result", "data"), Input("log-polling", "value"),
    )
    def show_log(_tick, _result, polling):
        activity = getattr(controller, "activity", None)
        entries = activity.entries(bool(polling)) if activity else []
        rows = [
            html.Div([
                html.Span(entry["time"], className="muted"),
                html.Span(f"→ {entry['sent']}"),
                html.Span(f"← {entry['received']}" if entry["received"] else "",
                          className="bad" if entry["received"].startswith("ERR") else "ok"),
            ], className="log-entry")
            for entry in entries
        ]
        last = f"{entries[0]['sent']} → {entries[0]['received']}" if entries else "Nothing sent yet."
        return rows, last


def _register_tabs(app, tabs, names):
    """Show one of the parts of a page at a time."""

    @app.callback(
        Output(f"{tabs}-tab", "data"),
        *[Input(f"{tabs}-tab-{name}", "n_clicks") for name in names],
        prevent_initial_call=True,
    )
    def choose(*_clicks):
        return ctx.triggered_id.rsplit("-", 1)[1]

    @app.callback(
        *[Output(f"{tabs}-{name}", "style") for name in names],
        *[Output(f"{tabs}-tab-{name}", "className") for name in names],
        Input(f"{tabs}-tab", "data"),
    )
    def show(active):
        return (*[{} if name == active else {"display": "none"} for name in names],
                *["choice active" if name == active else "choice" for name in names])


def _register_settings(app):
    """Mark unsaved changes and hide colors that have no effect."""

    @app.callback(
        Output("unsaved-bar", "style"), Output("unsaved-count", "children"),
        Output({"type": "field", "name": ALL}, "className"),
        Input({"type": "setting", "name": ALL}, "value"), Input("loaded-settings", "data"),
        State({"type": "setting", "name": ALL}, "id"), State({"type": "field", "name": ALL}, "id"),
    )
    def mark_unsaved(values, loaded, ids, fields):
        changed = set()
        for item, value in zip(ids, values):
            name = item["name"]
            if not loaded or name not in loaded:
                continue
            try:
                if setting_value_from_control(name, value) != loaded[name]:
                    changed.add(name)
            except ValueError:
                changed.add(name)
        count = f"{len(changed)} unsaved change{'' if len(changed) == 1 else 's'}"
        return (
            {} if changed else {"display": "none"}, count,
            [f"{field_class(item['name'])} unsaved" if item["name"] in changed else field_class(item["name"])
             for item in fields],
        )

    @app.callback(
        Output("led-single-option", "style"), Output("led-palette-option", "style"),
        Input({"type": "setting", "name": "LED_INPUT_GLOW_USE_AXIS_COLORS"}, "value"),
    )
    def show_color_mode(axis_colors):
        hidden = {"display": "none"}
        return (hidden, {}) if axis_colors else ({}, hidden)

    @app.callback(Output("overview-settings", "children"), Input("loaded-settings", "data"))
    def show_snapshot(loaded):
        return settings_snapshot(loaded)


def _register_connection(app, controller):
    """Port discovery and the dialogs that ask before something happens."""

    @app.callback(
        Output("header-message", "children"),
        Input("probe-status", "children"), Input("action-result", "data"),
        prevent_initial_call=True,
    )
    def header_failure(probe_status, result):
        """Say next to the header buttons why they failed; the details are on the device page."""
        if ctx.triggered_id == "action-result":
            if not result or result["section"] != "connection":
                return no_update
            return "" if result["ok"] else result["text"]
        return probe_status if str(probe_status).startswith("Error") else ""

    @app.callback(
        Output("confirm-calibration", "displayed"), Input("calibration-start", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_calibration(_clicks):
        return True

    @app.callback(
        Output("confirm-maintenance", "displayed"), Output("confirm-maintenance", "message"),
        Output("pending-maintenance", "data"),
        *[Input(f"maintenance-{action}", "n_clicks") for action in MAINTENANCE],
        prevent_initial_call=True,
    )
    def confirm_maintenance(*_clicks):
        action = ctx.triggered_id.removeprefix("maintenance-")
        return True, MAINTENANCE[action][2], action

    @app.callback(
        Output("confirm-probe", "displayed"), Input("probe-ports", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_probe(_clicks):
        return True

    @app.callback(
        Output("discovered-port", "data"),
        Output("confirm-auto-connect", "displayed"), Output("confirm-auto-connect", "message"),
        Output("probe-status", "children", allow_duplicate=True),
        Input("auto-connect", "n_clicks"), Input("header-connect", "n_clicks"),
        prevent_initial_call=True,
    )
    def discover(clicks, header_clicks):
        """Connect directly when the device is identified; otherwise ask before probing broadly."""
        try:
            found = controller.call("discover")
        except (RuntimeError, OSError) as error:
            return no_update, False, no_update, f"Error: {error}"
        if found["port"]:
            # The click count makes a repeated discovery of the same port a new value.
            return {"port": found["port"], "click": (clicks or 0) + (header_clicks or 0)}, False, no_update, f"Identified {found['port']}."
        message = (f"The device could not be identified: {found['reason']}\n\n"
                   "Probe all USB serial ports and connect to a unique match? This can affect unrelated devices.")
        return no_update, True, message, no_update

    @app.callback(
        Output("port", "options"), Output("probe-status", "children"),
        Input("refresh-ports", "n_clicks"), Input("confirm-probe", "submit_n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        Input("discovered-port", "data"),
        prevent_initial_call=True,
    )
    def refresh_ports(_refresh, _probe, _auto_connect, _discovered):
        try:
            if ctx.triggered_id == "confirm-probe":
                results = controller.call("probe")
                options = [{"label": result["port"], "value": result["port"]}
                           for result in results if result["status"] == "match"]
                listed = ", ".join(f"{result['port']}: {result['status']}" for result in results) or "no ports"
                return options, f"Probed {listed}. The scan may end early when its time budget is used up."
            ports = controller.call("ports")
            return [{"label": f"{port['device']} — {port.get('description') or 'unknown'}",
                     "value": port["device"]} for port in ports], "Ports listed without opening them."
        except (RuntimeError, OSError) as error:
            return no_update, f"Error: {error}"


def _register_monitor(app, controller, capture):
    """Live plots and the extended recording."""

    @app.callback(
        Output("telemetry-status", "children"),
        Output("latest-values", "children"), Output("sensor-graph", "figure"),
        Output("hid-graph", "figure"), Output("display-tick", "interval"),
        Input("display-tick", "n_intervals"), Input("action-result", "data"),
        Input("resolved-theme", "data"), Input("hid-source", "value"),
    )
    def display(_tick, _result, resolved_theme, hid_source):
        state = controller.snapshot()
        errors = "; ".join(f"{key}: {value}" for key, value in state["errors"].items())
        status = "Monitoring" if state["monitoring"] else "Monitoring stopped"
        if errors:
            status += f" — {errors}"
        return (
            status, live_values(state["latest"], state["latest_at"]),
            graph(state["history"]["sensor"], "sensor", resolved_theme),
            graph(state["history"]["hid"], "hid", resolved_theme, hid_source),
            round(state["interval"] * 1000) if state["monitoring"] else 1000,
        )

    @app.callback(
        Output("capture-message", "children"),
        Input("capture-start", "n_clicks"), Input("capture-stop", "n_clicks"),
        State("capture-path", "value"), State("capture-limit", "value"),
        prevent_initial_call=True,
    )
    def control_capture(_start, _stop, path, limit):
        try:
            if ctx.triggered_id == "capture-stop":
                capture.stop()
                return "Stopping."
            # A bare file name belongs with the other recordings, not wherever the dashboard was started.
            if path and Path(path).name == path:
                path = str(DEFAULT_FOLDER / path)
            capture.start(path, limit)
            return "Starting; the device reboots first."
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"

    @app.callback(
        Output("confirm-discard", "displayed"), Output("confirm-discard", "message"),
        Input("capture-discard", "n_clicks"), prevent_initial_call=True,
    )
    def confirm_discard(_clicks):
        path = capture.last_recording()
        if path is None:
            return False, no_update
        return True, f"Delete {path.name} ({path.stat().st_size / 1e6:.1f} MB)? This cannot be undone."

    @app.callback(
        Output("capture-message", "children", allow_duplicate=True),
        Input("confirm-discard", "submit_n_clicks"), prevent_initial_call=True,
    )
    def discard_recording(_clicks):
        try:
            return f"Deleted {capture.discard().name}."
        except (RuntimeError, OSError) as error:
            return f"Error: {error}"

    @app.callback(
        Output("capture-status", "children"), Output("capture-graph", "figure"),
        Output("capture-start", "disabled"), Output("capture-stop", "disabled"),
        Output("capture-discard", "disabled"),
        Input("capture-tick", "n_intervals"), Input("resolved-theme", "data"),
        Input("capture-message", "children"), Input("loaded-settings", "data"),
    )
    def display_capture(_tick, resolved_theme, _message, settings):
        state = capture.snapshot()
        running = state["state"] in _RUNNING
        # An idle or finished plot stays as it is, so it can be zoomed without being redrawn.
        redraw = running or ctx.triggered_id != "capture-tick"
        figure = capture_figure(state["recent"], resolved_theme, settings) if redraw else no_update
        return (capture_status(state), figure, running, state["state"] not in ("starting", "recording"),
                capture.last_recording() is None)


def _register_limits(app, capture):
    """The guided limit search."""

    @app.callback(
        Output("limits-message", "children"),
        Input("limits-start", "n_clicks"), Input("limits-stop", "n_clicks"),
        Input("limits-redo", "n_clicks"), Input("limits-skip", "n_clicks"), Input("limits-finish", "n_clicks"),
        State("limits-rounds", "value"),
        prevent_initial_call=True,
    )
    def control_limits(_start, _stop, _redo, _skip, _finish, rounds):
        action = ctx.triggered_id.removeprefix("limits-")
        try:
            if action == "start":
                capture.start_limits(rounds)
                return "Starting; the device reboots first."
            if action == "stop":
                capture.stop()
                return "Stopping."
            capture.command(action)
            return ""
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"

    @app.callback(
        Output("limits-move", "children"), Output("limits-detail", "children"),
        Output("limits-start", "disabled"), Output("limits-redo", "disabled"),
        Output("limits-skip", "disabled"), Output("limits-finish", "disabled"),
        Output("limits-stop", "disabled"), Output("limits-session", "value"),
        Output("limits-idle", "style"), Output("limits-running", "style"), Output("limits-saved", "style"),
        Output("limits-progress", "value"), Output("limits-progress", "max"),
        Output("limits-move-block", "style"),
        Output("limits-filled", "data"), Output("limits-recent", "options", allow_duplicate=True),
        Input("capture-tick", "n_intervals"),
        State("limits-filled", "data"),
        prevent_initial_call="initial_duplicate",
    )
    def display_limits(_tick, filled):
        state = capture.snapshot()
        running = state["state"] in _RUNNING
        session = running and state["kind"] == "limits"
        guided = state["kind"] == "limits" and state["state"] == "recording"
        reviewing = guided and state["guide"]["reviewing"]
        # A finished session fills the file field once, which then shows its suggestion.
        fill = state["kind"] == "limits" and state["state"] == "finished" and filled != state["run"]
        guide = state["guide"]
        done = guide["total"] if reviewing else guide["index"]
        hidden = {"display": "none"}
        return (
            *guide_text(state), running, not guided, not guided or reviewing, not reviewing, not session,
            str(state["path"]) if fill else no_update,
            hidden if session else {}, {} if session else hidden, hidden if session else {},
            str(done), str(guide["total"] or 1),
            {} if state["kind"] == "limits" else hidden,  # also after the end, to say how it went
            state["run"] if fill else no_update, recent_sessions() if fill else no_update,
        )

    @app.callback(
        Output("limits-session", "value", allow_duplicate=True),
        Input("limits-recent", "value"), prevent_initial_call=True,
    )
    def choose_session(path):
        return path or no_update

    @app.callback(
        Output("limits-result", "children"), Output("limits-suggestion", "data"),
        Input("limits-show", "n_clicks"), Input("limits-session", "value"),
        prevent_initial_call=True,
    )
    def show_suggestion(_clicks, path):
        if not path:
            return None, None
        # Typing a path changes the value on every key; read it once the button is pressed or it names a file.
        if ctx.triggered_id == "limits-session" and not Path(path).expanduser().is_file():
            return None, None
        path = Path(path).expanduser()
        try:
            _, rows = limits.load_session(path)
        except (ValueError, OSError) as error:
            return f"Error: {error}", None
        return suggestion_table(rows), {"path": str(path), "rows": rows}


def _register_try(app, controller, capture):
    """The live trial of the two powers."""

    @app.callback(
        Output("try-message", "children"),
        Input("try-start", "n_clicks"), Input("try-stop", "n_clicks"),
        Input("try-compare", "n_clicks"), Input("try-recentre", "n_clicks"),
        Input("try-isolation", "value"), Input("try-curve", "value"),
        Input("try-mode", "value"), Input("try-speed", "value"),
        prevent_initial_call=True,
    )
    def control_try(_start, _stop, _compare, _recentre, isolation, curve, mode, speed):
        trigger = ctx.triggered_id
        try:
            if trigger == "try-start":
                capture.start_try()
                return "Starting; the device reboots first."
            if trigger == "try-stop":
                capture.stop()
                return "Stopping."
        except (RuntimeError, ValueError, OSError) as error:
            return f"Error: {error}"
        if capture.snapshot()["kind"] != "try":
            return ""
        command = {
            "try-compare": ("compare",),
            "try-recentre": ("recentre",),
            "try-isolation": ("set", "ISOLATION_POWER", isolation),
            "try-curve": ("set", "RESPONSE_CURVE_POWER", curve),
            "try-mode": ("mode", mode == "speed"),
            "try-speed": ("speed", speed),
        }[trigger]
        capture.command(command)
        return ""

    @app.callback(
        Output("try-status", "children"),
        Output("try-start", "disabled"), Output("try-stop", "disabled"),
        Output("try-compare", "disabled"), Output("try-recentre", "disabled"), Output("try-save", "disabled"),
        Output("try-why", "children"),
        Output("try-isolation", "value"), Output("try-curve", "value"),
        Output("try-mode", "value"), Output("try-speed", "value"), Output("try-synced", "data"),
        Input("capture-tick", "n_intervals"),
        State("try-synced", "data"),
    )
    def display_try(_tick, synced):
        state = capture.snapshot()
        running = state["state"] in _RUNNING
        live = state["kind"] == "try" and state["state"] == "recording"
        trial = state["trial"]
        connected = controller.connection()[0] is not None
        if running:
            why = "Stop to save the values." if state["kind"] == "try" else (
                f"Stop the {_ACTIVITIES[state['kind']]} first."
            )
        elif not changed_powers(state):
            why = "Save becomes available after you have tried a change."
        else:
            why = "" if connected else "Saving needs a connection."
        # The controls take the device's values once per run; afterwards they belong to the user.
        if trial and synced != state["run"]:
            controls = (trial["values"]["ISOLATION_POWER"], trial["values"]["RESPONSE_CURVE_POWER"],
                        "speed" if trial["speed_mode"] else "position", trial["speed"], state["run"])
        else:
            controls = (no_update,) * 5
        return (
            try_status(state), running, not (running and state["kind"] == "try"), not live, not live,
            running or not connected or not changed_powers(state), why, *controls,
        )


def create_app(controller=None, capture=None):
    """Create the local dashboard around a single serial worker and capture session."""
    controller = controller or DeviceController()
    capture = capture or CaptureSession(controller)
    # Without update_title the tab would flicker to "Updating..." on every one of the frequent refreshes.
    app = Dash(__name__, title="CAD Mouse MK2", update_title=None)
    app.layout = _layout()

    def limits_scene():
        move = capture.prompted_move()
        if move is None:
            return jsonify({"scene": None})
        output = move_output(move, time.monotonic())
        return jsonify({"scene": {"faces": view.faces(output), "framed": False, "output": None}})

    app.server.add_url_rule("/try/scene", "try_scene", lambda: jsonify(capture.live()))
    app.server.add_url_rule("/limits/scene", "limits_scene", limits_scene)
    _register_shell(app, controller, capture)
    _register_connection(app, controller)
    actions.register(app, controller, capture)
    _register_settings(app)
    _register_monitor(app, controller, capture)
    _register_limits(app, capture)
    _register_try(app, controller, capture)
    return app


def main():
    """Run the dashboard on localhost and close its serial worker on exit."""
    controller = DeviceController()
    capture = CaptureSession(controller)
    try:
        create_app(controller, capture).run(host="127.0.0.1", port=8050, debug=False,
                                            request_handler=DashboardRequestHandler)
    finally:
        # The recording hands the port back to the controller, so it has to end first.
        capture.close()
        controller.close()


if __name__ == "__main__":
    main()
