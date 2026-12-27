"""Panel for trying the powers live; assets/try_view.js draws the cube."""

from dash import dcc, html

from cadmouse.trial import POWER_RANGE, POWER_STEP, SPEED_RANGE

from .common import card, heading, tip


def changed_powers(state):
    """Return the powers of the last trial that differ from what the device had."""
    trial = state.get("trial")
    if not trial:
        return {}
    return {name: value for name, value in trial["values"].items() if abs(value - trial["device"][name]) > 1e-4}


def try_status(state):
    """Describe the trial of a session snapshot."""
    if state["kind"] != "try":
        return "Not running."
    if state["state"] == "failed":
        return f"Error: {state['error']}"
    trial = state["trial"]
    if not trial:
        return "Waiting for the device..."
    device = trial["device"]
    saved = (f"Device: isolation {device['ISOLATION_POWER']:g}, "
             f"response curve {device['RESPONSE_CURVE_POWER']:g}.")
    if state["state"] == "finished":
        tried = trial["values"]
        return (f"Stopped. {saved} Last tried: isolation {tried['ISOLATION_POWER']:g}, "
                f"response curve {tried['RESPONSE_CURVE_POWER']:g}.")
    showing = "SHOWING THE DEVICE'S VALUES." if trial["comparing"] else "Showing your values."
    return f"{showing} {saved}"


def _slider(identifier, label):
    low, high = POWER_RANGE
    return html.Div([
        html.Label(label),
        dcc.Slider(id=identifier, min=low, max=high, step=POWER_STEP, value=3,
                   marks={value: str(value) for value in range(1, int(high) + 1)}),
    ], className="try-slider")


def try_section():
    """Build the card for trying the powers."""
    speeds = []
    speed = SPEED_RANGE[0]
    while speed <= SPEED_RANGE[1]:
        speeds.append({"label": f"x{speed:g}", "value": speed})
        speed *= 2
    return card(
        heading("Try isolation and response curve", tip(
            "The device filters with the tried values in memory only; the pointer stops working meanwhile. "
            "Keys: c compares with the device's values, space recentres the cube.",
            ("ENTER_CAPTURE_MODE", "TRY_PARAMETER ISOLATION_POWER=<value>",
             "TRY_PARAMETER RESPONSE_CURVE_POWER=<value>", "EXIT_CAPTURE_MODE",
             "SET_PARAMETER ISOLATION_POWER=<value>", "SET_PARAMETER RESPONSE_CURVE_POWER=<value>"),
            ("cadmouse try",),
        )),
        html.Div([
            html.Button("Start", id="try-start", className="primary-action"),
            html.Button("Stop", id="try-stop", disabled=True),
            html.Button("Compare with device (c)", id="try-compare", disabled=True),
            html.Button("Recentre (space)", id="try-recentre", disabled=True),
            html.Button("Save to device", id="try-save", disabled=True),
        ], className="row"),
        html.P(id="try-why", className="why"),
        html.Div(id="try-save-result"),
        html.P(id="try-message", className="muted"),
        html.P("Not running.", id="try-status", **{"aria-live": "polite"}),
        html.Div([
            html.Canvas(id="try-canvas", width=960, height=600),
            html.Div([
                _slider("try-isolation", "Motion isolation"),
                _slider("try-curve", "Response curve"),
                dcc.RadioItems(
                    id="try-mode", value="speed", inline=True, className="plot-source-toggle",
                    options=[{"label": "Speed", "value": "speed"}, {"label": "Position", "value": "position"}],
                ),
                dcc.RadioItems(id="try-speed", value=1.0, inline=True, className="plot-source-toggle",
                               options=speeds),
            ], className="try-controls"),
        ], className="try-layout"),
        dcc.Store(id="try-synced"),
        id="try-panel",
    )
