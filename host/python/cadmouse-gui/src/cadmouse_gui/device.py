"""The device page: connection, calibration and the destructive maintenance actions."""

from dash import dcc, html

from .common import card, heading, tip

# action: (button, what it does, question before running it, protocol command)
MAINTENANCE = {
    "reset-runtime-defaults": (
        "Reset settings", "Settings return to their defaults. Calibration is kept.",
        "Reset all runtime settings to their defaults? Calibration is kept.", "RESET_RUNTIME_DEFAULTS",
    ),
    "clear-calibration": (
        "Clear calibration", "Erases the calibration. Settings are kept.",
        "Erase the stored calibration? Runtime settings are kept.", "CLEAR_CALIBRATION CONFIRM",
    ),
    "format-keep-settings": (
        "Format, keep settings", "Formats the storage and clears the calibration. Settings are restored.",
        "Format the device's storage? The calibration is erased; runtime settings are restored.",
        "FORMAT_KEEP_SETTINGS CONFIRM",
    ),
    "factory-reset": (
        "Factory reset", "Erases settings and calibration.",
        "Factory reset? Runtime settings and calibration are both erased.", "FACTORY_RESET CONFIRM",
    ),
}


def _connection():
    return card(
        heading("Connection", tip(
            "Auto-connect finds the Settings CLI port. Probing opens every USB serial port.", ("IDENTIFY",),
            ("cadmouse ports", "cadmouse ports --probe", "cadmouse --port <port> get"),
        )),
        dcc.Dropdown(id="port", placeholder="Select a serial port", searchable=False),
        html.Div([
            html.Button("Auto-connect", id="auto-connect", className="primary-action"),
            html.Button("Connect", id="connect"),
            html.Button("Disconnect", id="disconnect"),
        ], className="row"),
        html.Div([
            html.Button("Refresh ports", id="refresh-ports"),
            html.Button("Probe USB ports", id="probe-ports"),
        ], className="row"),
        html.P(id="connection-why", className="why"),
        html.Div(id="connection-result"),
        html.Div(id="probe-status", className="muted"),
        dcc.ConfirmDialog(
            id="confirm-probe",
            message="Open and send IDENTIFY to USB serial ports? This can affect unrelated devices.",
        ),
        dcc.ConfirmDialog(id="confirm-auto-connect"),
        dcc.Store(id="discovered-port"),
    )


def _calibration():
    return card(
        heading("Calibration", tip(
            "Status and data only read. Starting a calibration saves its result.",
            ("GET_CALIBRATION_STATUS", "GET_CALIBRATION_DATA", "START_CALIBRATION"),
            ("cadmouse calibration status", "cadmouse calibration data", "cadmouse calibration start"),
        )),
        html.Div([
            html.Button("Status", id="calibration-status"),
            html.Button("Data", id="calibration-data"),
            html.Button("Start calibration", id="calibration-start"),
        ], className="row"),
        html.P(id="calibration-why", className="why"),
        html.Div(id="calibration-result"),
        dcc.ConfirmDialog(id="confirm-calibration", message="Start calibration and overwrite the saved one?"),
    )


def _danger_zone():
    rows = [
        html.Div([
            html.Button(label, id=f"maintenance-{action}", className="danger"),
            html.Span(effect, className="muted"),
        ], className="danger-row")
        for action, (label, effect, _, _) in MAINTENANCE.items()
    ]
    return card(
        heading("Danger zone", tip(
            "Each action asks first and says what it erases.",
            [command for *_, command in MAINTENANCE.values()],
            [f"cadmouse maintenance {action}{'' if action == 'reset-runtime-defaults' else ' --confirm'}"
             for action in MAINTENANCE],
        )),
        *rows,
        html.P(id="maintenance-why", className="why"),
        html.Div(id="maintenance-result"),
        dcc.ConfirmDialog(id="confirm-maintenance"),
        dcc.Store(id="pending-maintenance"),
        className="danger-zone",
    )


def device_page():
    """Build the device page."""
    return [html.Div([_connection(), _calibration(), _danger_zone()], className="columns")]
