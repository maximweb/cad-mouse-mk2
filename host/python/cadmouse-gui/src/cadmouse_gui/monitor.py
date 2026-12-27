"""The monitor page: polled live snapshots or a full-rate recording, one at a time."""

from dash import dcc, html

from .capture_view import capture_section
from .common import card, choice, heading, tip
from .controller import MAX_POLL_INTERVAL_SECONDS, MIN_POLL_INTERVAL_SECONDS
from .plots import graph


def _field(label, control):
    return html.Label([html.Span(label), control], className="field")


def _live():
    return card(
        heading("Live snapshots", tip(
            "Each poll asks for a sensor and a HID snapshot. Ages are those at the last poll; HID values are the "
            "last queued report and can stay unchanged while idle.",
            ("GET_SENSOR_DATA", "GET_HID_DATA"), ("cadmouse telemetry sensor", "cadmouse telemetry hid"),
        )),
        html.Div(id="telemetry-status", className="muted"),
        html.Div([
            _field("Interval (s)", dcc.Input(
                id="interval", type="number", min=MIN_POLL_INTERVAL_SECONDS,
                max=MAX_POLL_INTERVAL_SECONDS, step=0.1, value=1,
            )),
            _field("Window (min)", dcc.Input(id="window", type="number", min=1, max=60, step=1, value=1)),
            html.Button("Start / update", id="monitor-start", className="primary-action"),
            html.Button("Stop", id="monitor-stop"),
        ], className="row bottom"),
        html.P(id="monitor-why", className="why"),
        html.Div(id="monitor-result"),
        dcc.Graph(id="sensor-graph", figure=graph([], "sensor")),
        dcc.RadioItems(
            id="hid-source",
            options=[{"label": "Filtered", "value": "filtered"}, {"label": "HID", "value": "hid"}],
            value="filtered", inline=True, className="plot-source-toggle",
        ),
        dcc.Graph(id="hid-graph", figure=graph([], "hid")),
        html.Details([html.Summary("Latest values"), html.Div(id="latest-values", className="latest-values")]),
    )


def monitor_page():
    """Build the monitor page."""
    return [
        html.Div([
            choice("monitor-tab-live", "Live snapshots",
                   "Polls up to 10 times a second over the settings port. Works while a driver holds the HID device."),
            choice("monitor-tab-record", "Extended recording",
                   "Every filter sample to a file. Reboots into capture mode; drivers must be off."),
        ], className="choices"),
        html.Div(_live(), id="monitor-live"),
        html.Div(capture_section(), id="monitor-record", style={"display": "none"}),
        dcc.Store(id="monitor-tab", data="live"),
        dcc.Interval(id="display-tick", interval=1000),
    ]
