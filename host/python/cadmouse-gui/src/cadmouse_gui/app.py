"""Local Dash dashboard for settings, calibration, and diagnostic snapshots."""

import base64
import binascii
import json
import math

from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from werkzeug.serving import WSGIRequestHandler

from cadmouse.settings import PARAMETER_TYPES
from .controller import DeviceController


class DashboardRequestHandler(WSGIRequestHandler):
    """Keep HTTP failures visible without logging successful dashboard requests."""

    def log_request(self, code="-", size="-"):
        if not str(code).startswith(("2", "3")):
            super().log_request(code, size)


def setting_group(name):
    """Return a display group for a runtime setting."""
    if name.startswith("LED_"):
        return "LED"
    if name.startswith(("NORMALIZATION_", "DEADZONE_", "ISOLATION_", "EKF_", "AXIS_")):
        return "Motion and filtering"
    return "Power"


def setting_control(name, kind):
    """Create a setting input using its device type."""
    identifier = {"type": "setting", "name": name}
    if kind == "bool":
        return dcc.Dropdown(
            id=identifier, options=[{"label": "Off", "value": False}, {"label": "On", "value": True}],
            clearable=False,
        )
    if kind == "rgb24":
        return dcc.Input(id=identifier, type="text", placeholder="RRGGBB", debounce=True)
    return dcc.Input(id=identifier, type="number", debounce=True)


def graph(history, source):
    """Create a plot of sampled snapshots without treating missing axes as zero."""
    if source == "sensor":
        keys = [f"s{index}_{axis}" for index in (1, 2, 3) for axis in "xyz"]
        title, units = "Raw sensors", "mT"
        figure = make_subplots(rows=1, cols=3, shared_yaxes=True,
                               subplot_titles=("Sensor 1", "Sensor 2", "Sensor 3"))
    else:
        keys = [f"{prefix}_{axis}" for prefix in ("filtered", "hid") for axis in ("x", "y", "z", "rx", "ry", "rz")]
        title, units = "Filtered and last queued HID axes", "axis value"
        figure = go.Figure()
    shown_axes = set()
    for key in keys:
        points = []
        for _, sample in history:
            values = sample["values"]
            age_key = "sample_age_ms" if source == "sensor" else (
                "hid_age_ms" if key.startswith("hid_") else "filtered_age_ms"
            )
            try:
                value = float(values[key]) if not key.startswith("hid_") or values.get("hid_valid") == "1" else None
                if value is not None and not math.isfinite(value):
                    value = None
            except (KeyError, TypeError, ValueError):
                value = None
            points.append((sample["time"], value, [
                values.get(age_key, "unknown"), values.get("state", "unknown"),
                values.get("sensor_status", "n/a"),
            ]))
        if any(point[1] is not None for point in points):
            trace = go.Scattergl(
                x=[point[0] for point in points], y=[point[1] for point in points],
                customdata=[point[2] for point in points],
                hovertemplate="%{x}<br>%{y}<br>age: %{customdata[0]} ms"
                              "<br>state: %{customdata[1]}<br>sensor status: %{customdata[2]}<extra>%{fullData.name}</extra>",
                name=key, uid=key, mode="lines", connectgaps=False,
                visible="legendonly" if key.startswith("hid_") else True,
                yaxis="y2" if key.startswith("hid_") else "y",
            )
            if source == "sensor":
                axis = key[-1]
                trace.update(name=axis.upper(), legendgroup=axis, showlegend=axis not in shown_axes,
                             line={"color": {"x": "#1f77b4", "y": "#d62728", "z": "#2ca02c"}[axis]})
                shown_axes.add(axis)
                figure.add_trace(trace, row=1, col=int(key[1]))
            else:
                figure.add_trace(trace)
    figure.update_layout(title=title, yaxis_title=units, uirevision=source)
    figure.update_xaxes(title_text="Poll time (UTC)")
    if source == "hid":
        figure.update_layout(
            yaxis_title="Filtered (normalized)",
            yaxis2={"title": "HID report", "overlaying": "y", "side": "right"},
        )
    return figure


def live_values(latest, latest_at):
    """Render compact readings while distinguishing missing data from zero."""
    sensor = latest.get("sensor", {})
    hid = latest.get("hid", {})
    missing = "—"
    cell_style = {"padding": "0.15rem 0.6rem", "textAlign": "right", "whiteSpace": "nowrap"}

    def row(label, values):
        return html.Tr([html.Th(label, style={"textAlign": "left", "paddingRight": "0.6rem"})] +
                       [html.Td(value, style=cell_style) for value in values])

    def table(headers, rows):
        return html.Table([
            html.Thead(row("", headers)),
            html.Tbody([row(label, values) for label, values in rows]),
        ], style={"borderCollapse": "collapse", "fontVariantNumeric": "tabular-nums"})

    raw_table = table(("X", "Y", "Z"), [
        (f"Sensor {index}", [sensor.get(f"s{index}_{axis}", missing) for axis in "xyz"])
        for index in (1, 2, 3)
    ])
    axes = ("x", "y", "z", "rx", "ry", "rz")
    hid_valid = hid.get("hid_valid") == "1"
    axes_table = table(tuple(axis.upper() for axis in axes), [
        ("Filtered", [hid.get(f"filtered_{axis}", missing) for axis in axes]),
        ("HID", [hid.get(f"hid_{axis}", missing) if hid_valid else missing for axis in axes]),
    ])
    raw_meta = (
        f"State: {sensor.get('state', missing)} · "
        f"sample age: {sensor.get('sample_age_ms', missing)} ms · "
        f"read age: {sensor.get('read_age_ms', missing)} ms · "
        f"sensor status: {sensor.get('sensor_status', missing)} · "
        f"polled: {latest_at.get('sensor', missing)}"
    )
    hid_meta = (
        f"State: {hid.get('state', missing)} · "
        f"filtered age: {hid.get('filtered_age_ms', missing)} ms · "
        f"HID age: {hid.get('hid_age_ms', missing) if hid_valid else missing} ms · "
        f"HID: {'queued' if hid_valid else 'no report' if hid.get('hid_valid') == '0' else 'unknown'} · "
        f"polled: {latest_at.get('hid', missing)}"
    )
    return [
        html.Div([html.Strong("Raw sensors (mT)"), raw_table, html.Small(raw_meta)]),
        html.Div([html.Strong("Filtered and last queued HID"), axes_table, html.Small(hid_meta)]),
    ]


def create_app(controller=None):
    """Create the local dashboard around a single serial worker."""
    controller = controller or DeviceController()
    app = Dash(__name__, title="CAD Mouse MK2")
    groups = ("LED", "Motion and filtering", "Power")
    fields = [
        html.Details([
            html.Summary(group),
            html.Div([
                html.Div([html.Label(name, style={"display": "block"}), setting_control(name, kind)])
                for name, kind in PARAMETER_TYPES.items() if setting_group(name) == group
            ], style={"display": "grid", "gridTemplateColumns": "repeat(auto-fit, minmax(270px, 1fr))",
                      "gap": "0.75rem", "padding": "1rem 0"}),
        ], open=True)
        for group in groups
    ]
    app.layout = html.Main([
        html.H1("CAD Mouse MK2"),
        html.P("Local development dashboard. Select the settings CDC port or use auto-connect."),
        html.Section([
            html.H2("Connection"),
            html.Button("Refresh ports", id="refresh-ports"),
            html.Button("Probe USB ports", id="probe-ports"),
            html.Button("Auto-connect", id="auto-connect"),
            dcc.ConfirmDialog(
                id="confirm-probe",
                message="Open and send IDENTIFY to USB serial ports? This can affect unrelated devices.",
            ),
            dcc.ConfirmDialog(
                id="confirm-auto-connect",
                message="Probe USB serial ports and connect to a unique match? "
                        "This can affect unrelated devices.",
            ),
            html.Div(id="probe-status"),
            dcc.Dropdown(id="port", placeholder="Select a serial port"),
            html.Button("Connect", id="connect"),
            html.Button("Disconnect", id="disconnect"),
            html.Div(id="connection-status"),
        ]),
        html.Section([
            html.H2("Runtime settings"),
            html.P("Changes are saved to the device only when Apply is pressed. Colors use RRGGBB."),
            html.Button("Read settings", id="read-settings"),
            html.Button("Apply changes", id="apply-settings"),
            html.Button("Download settings JSON", id="download-settings"),
            dcc.Download(id="download"),
            dcc.Upload(html.Button("Load JSON into form"), id="upload-settings", multiple=False),
            dcc.Store(id="loaded-settings"),
            *fields,
        ]),
        html.Section([
            html.H2("Calibration and maintenance"),
            html.Button("Calibration status", id="calibration-status"),
            html.Button("Calibration data", id="calibration-data"),
            html.Button("Start calibration", id="calibration-start"),
            dcc.ConfirmDialog(id="confirm-calibration", message="Start calibration and save the result?"),
            dcc.Dropdown(
                id="maintenance-action", placeholder="Select a maintenance action",
                options=[
                    {"label": "Reset runtime defaults", "value": "reset-runtime-defaults"},
                    {"label": "Clear calibration", "value": "clear-calibration"},
                    {"label": "Format, keep settings", "value": "format-keep-settings"},
                    {"label": "Factory reset", "value": "factory-reset"},
                ],
            ),
            html.Button("Run maintenance", id="maintenance"),
            dcc.ConfirmDialog(
                id="confirm-maintenance",
                message="Run the selected maintenance action? This may erase settings or calibration.",
            ),
        ]),
        html.Section([
            html.H2("Live snapshots"),
            html.Label("Poll interval (seconds, 0.2–10)"),
            dcc.Input(id="interval", type="number", min=0.2, max=10, step=0.1, value=1),
            html.Label("Rolling window (minutes, 1–60)"),
            dcc.Input(id="window", type="number", min=1, max=60, step=1, value=1),
            html.Button("Start / update monitoring", id="monitor-start"),
            html.Button("Stop monitoring", id="monitor-stop"),
            html.P("These are polled snapshots, not a stream. Ages are reported at the last poll. "
                   "HID values are the last queued report and can remain unchanged when idle."),
            html.Div(id="telemetry-status"),
            html.Div(id="latest-values", style={
                "display": "flex", "flexWrap": "wrap", "gap": "1rem 2rem",
                "overflowX": "auto",
            }),
            dcc.Graph(id="sensor-graph", figure=graph([], "sensor")),
            dcc.Graph(id="hid-graph", figure=graph([], "hid")),
            dcc.Interval(id="display-tick", interval=1000),
        ]),
        html.H2("Last action"),
        html.Pre(id="action-status"),
    ], style={"maxWidth": "1200px", "margin": "auto", "fontFamily": "sans-serif"})

    @app.callback(
        Output("confirm-calibration", "displayed"), Input("calibration-start", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_calibration(_clicks):
        return True

    @app.callback(
        Output("confirm-maintenance", "displayed"), Output("confirm-maintenance", "message"),
        Input("maintenance", "n_clicks"),
        State("maintenance-action", "value"), prevent_initial_call=True,
    )
    def confirm_maintenance(_clicks, action):
        if not action:
            return False, no_update
        return True, f"Run {action}? This may erase settings or calibration."

    @app.callback(
        Output("confirm-probe", "displayed"), Input("probe-ports", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_probe(_clicks):
        return True

    @app.callback(
        Output("confirm-auto-connect", "displayed"), Input("auto-connect", "n_clicks"),
        prevent_initial_call=True,
    )
    def confirm_auto_connect(_clicks):
        return True

    @app.callback(
        Output("port", "options"), Output("probe-status", "children"),
        Input("refresh-ports", "n_clicks"), Input("confirm-probe", "submit_n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        prevent_initial_call=True,
    )
    def refresh_ports(_refresh, _probe, _auto_connect):
        try:
            if ctx.triggered_id == "confirm-probe":
                results = controller.call("probe")
                options = [{"label": result["port"], "value": result["port"]}
                           for result in results if result["status"] == "match"]
                return options, "Results (the scan may end early when its time budget is exhausted): " + json.dumps(results)
            ports = controller.call("ports")
            return [{"label": f"{port['device']} — {port.get('description') or 'unknown'}",
                     "value": port["device"]} for port in ports], "Ports listed without opening them."
        except (RuntimeError, OSError) as error:
            return no_update, f"Error: {error}"

    @app.callback(
        Output("action-status", "children"),
        Output("loaded-settings", "data"),
        Output({"type": "setting", "name": ALL}, "value"),
        Output("download", "data"),
        Output("port", "value"),
        Input("connect", "n_clicks"), Input("disconnect", "n_clicks"),
        Input("confirm-auto-connect", "submit_n_clicks"),
        Input("read-settings", "n_clicks"), Input("apply-settings", "n_clicks"),
        Input("calibration-status", "n_clicks"), Input("calibration-data", "n_clicks"),
        Input("confirm-calibration", "submit_n_clicks"), Input("confirm-maintenance", "submit_n_clicks"),
        Input("monitor-start", "n_clicks"), Input("monitor-stop", "n_clicks"),
        Input("upload-settings", "contents"), Input("download-settings", "n_clicks"),
        State("port", "value"), State("maintenance-action", "value"),
        State("interval", "value"), State("window", "value"),
        State("loaded-settings", "data"),
        State({"type": "setting", "name": ALL}, "id"),
        State({"type": "setting", "name": ALL}, "value"),
        prevent_initial_call=True,
    )
    def action(_connect, _disconnect, _auto_connect, _read, _apply, _status, _data, _calibrate,
               _maintenance, _start, _stop, upload, _download, port, maintenance,
               interval, window, loaded, ids, values):
        trigger = ctx.triggered_id
        try:
            inputs = {identifier["name"]: value for identifier, value in zip(ids, values)}
            if trigger == "connect":
                result = controller.call("connect", port)
                return result, None, [None] * len(ids), no_update, no_update
            if trigger == "confirm-auto-connect":
                result = controller.call("auto-connect")
                return (f"Connected: {result['port']}\nProbe results: {json.dumps(result['results'])}",
                        None, [None] * len(ids), no_update, result["port"])
            if trigger == "disconnect":
                return controller.call("disconnect"), None, [None] * len(ids), no_update, no_update
            if trigger == "read-settings":
                settings = controller.call("settings")
                return ("Settings read from device.", settings,
                        [settings.get(item["name"]) for item in ids], no_update, no_update)
            if trigger == "apply-settings":
                if loaded is None:
                    raise ValueError("Read settings before applying changes.")
                patch = {key: value for key, value in inputs.items() if key in loaded and value != loaded[key]}
                if not patch:
                    raise ValueError("No settings have changed.")
                applied = controller.call("apply", patch)
                try:
                    settings = controller.call("settings")
                except (RuntimeError, ValueError, OSError) as error:
                    raise RuntimeError(f"Settings applied: {json.dumps(applied)}; readback failed: {error}") from error
                return f"Applied and read back: {json.dumps(applied)}", settings, [
                    settings.get(item["name"]) for item in ids
                ], no_update, no_update
            if trigger in ("calibration-status", "calibration-data", "confirm-calibration"):
                name = {"calibration-status": "status", "calibration-data": "data",
                        "confirm-calibration": "start"}[trigger]
                result = controller.call("calibration", name)
            elif trigger == "confirm-maintenance":
                if not maintenance:
                    raise ValueError("Select a maintenance action.")
                result = controller.call("maintenance", maintenance, True)
                return json.dumps(result, indent=2), None, [None] * len(ids), no_update, no_update
            elif trigger in ("monitor-start", "monitor-stop"):
                result = controller.call("monitor", trigger == "monitor-start", interval, window)
            elif trigger == "upload-settings":
                if not upload or loaded is None:
                    raise ValueError("Read device settings before loading a JSON patch.")
                _, encoded = upload.split(",", 1)
                patch = json.loads(base64.b64decode(encoded, validate=True))
                if not isinstance(patch, dict):
                    raise ValueError("Settings JSON must be an object.")
                unknown = set(patch) - set(PARAMETER_TYPES)
                if unknown:
                    raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
                inputs.update(patch)
                return "Loaded into form; press Apply to write.", no_update, [
                    inputs.get(item["name"]) for item in ids
                ], no_update, no_update
            elif trigger == "download-settings":
                settings = controller.call("settings")
                return ("Downloaded current device settings.", no_update, [no_update] * len(ids),
                        dcc.send_string(json.dumps(settings, indent=2, sort_keys=True) + "\n",
                                        "cadmouse-settings.json"), no_update)
            else:
                raise ValueError("Unknown action.")
            return (json.dumps(result, indent=2) if isinstance(result, dict) else result,
                    no_update, [no_update] * len(ids), no_update, no_update)
        except (RuntimeError, ValueError, OSError, TypeError, binascii.Error) as error:
            return (f"Error: {error}", None if trigger == "apply-settings" else no_update,
                    [no_update] * len(ids), no_update, no_update)

    @app.callback(
        Output("connection-status", "children"), Output("telemetry-status", "children"),
        Output("latest-values", "children"), Output("sensor-graph", "figure"),
        Output("hid-graph", "figure"), Output("display-tick", "interval"),
        Input("display-tick", "n_intervals"), Input("action-status", "children"),
    )
    def display(_tick, _action):
        state = controller.snapshot()
        errors = "; ".join(f"{key}: {value}" for key, value in state["errors"].items())
        status = "Monitoring" if state["monitoring"] else "Monitoring stopped"
        if errors:
            status += f" — {errors}"
        return (
            state["status"], status, live_values(state["latest"], state["latest_at"]),
            graph(state["history"]["sensor"], "sensor"), graph(state["history"]["hid"], "hid"),
            round(state["interval"] * 1000) if state["monitoring"] else 1000,
        )

    return app


def main():
    """Run the dashboard on localhost and close its serial worker on exit."""
    controller = DeviceController()
    try:
        create_app(controller).run(host="127.0.0.1", port=8050, debug=False,
                                   request_handler=DashboardRequestHandler)
    finally:
        controller.close()


if __name__ == "__main__":
    main()
