"""The start page: the device, a compact picture of its settings and what each page holds."""

from dash import html

from .common import card, heading, tip

PAGE_SUMMARIES = (
    ("device", "Device", "Connection, calibration, maintenance"),
    ("settings", "Settings", "LEDs, power, limits, filter, feel"),
    ("monitor", "Monitor", "Live plots and recording to file"),
    ("tune", "Tune", "Fit limits and response to your hand"),
)
_AXES = ("X", "Y", "Z", "RX", "RY", "RZ")


def _number(settings, name):
    value = settings.get(name)
    return "–" if value is None else f"{value:g}"


def _swatches(settings, names):
    return [html.I(className="swatch", style={"background": f"#{settings[name]}"}, title=name)
            for name in names if settings.get(name)]


def settings_snapshot(settings):
    """Summarize every group of settings in a few lines, or say why that is not possible."""
    if not settings:
        return html.P("Connect to read the settings.", className="muted")

    def limits(axes):
        return " · ".join(
            f"{axis} {_number(settings, f'NORMALIZATION_{axis}_MIN')} / {_number(settings, f'NORMALIZATION_{axis}_MAX')}"
            for axis in axes
        )

    led = "off" if settings.get("LED_MASTER_ENABLED") is False else "on"
    glow = "off" if settings.get("LED_USE_INPUT_GLOW_EFFECT") is False else (
        f"{_number(settings, 'LED_INPUT_GLOW_MIN_BRIGHTNESS')}–{_number(settings, 'LED_INPUT_GLOW_MAX_BRIGHTNESS')}"
    )
    colors = ["LED_RUNNING_COLOR"]
    colors += (
        [f"LED_INPUT_GLOW_{axis}_{sign}_COLOR" for axis in _AXES for sign in ("POS", "NEG")]
        if settings.get("LED_INPUT_GLOW_USE_AXIS_COLORS") else ["LED_INPUT_GLOW_COLOR"]
    )
    sleep = settings.get("RUNNING_STATE_INACTIVITY_TIMEOUT_MS")
    rows = (
        ("LED", [f"{led} · brightness {_number(settings, 'LED_BRIGHTNESS')} · glow {glow} · colors ",
                 *_swatches(settings, colors)]),
        ("Power", "–" if sleep is None else ("never sleeps" if sleep == 0 else f"sleeps after {sleep / 1000:g} s")),
        ("Limits (− / +)", [f"{limits(_AXES[:3])} mm", html.Br(), f"{limits(_AXES[3:])} deg"]),
        ("Filter", f"process noise {_number(settings, 'EKF_PROCESS_NOISE_STD')} · "
                   f"sensor noise {_number(settings, 'EKF_SENSOR_NOISE_STD')}"),
        ("Feel", f"isolation {_number(settings, 'ISOLATION_POWER')} · "
                 f"curve {_number(settings, 'RESPONSE_CURVE_POWER')} · "
                 f"deadzone {_number(settings, 'DEADZONE_TRANSLATION_THRESHOLD')} / "
                 f"{_number(settings, 'DEADZONE_ROTATION_THRESHOLD')} · "
                 f"axis limit {_number(settings, 'AXIS_LIMIT')}"),
    )
    return html.Div(
        [part for label, value in rows for part in (html.Span(label, className="muted"), html.Span(value))],
        className="snapshot",
    )


def overview_page():
    """Build the start page."""
    return [
        html.Div([
            card(
                heading("Device", tip("Connection and identity of the device.", ("IDENTIFY", "GET_CAPTURE_STATUS"),
                                      ("cadmouse ports", "cadmouse ports --probe", "cadmouse capture status"))),
                html.Div(id="overview-device"),
            ),
            card(
                heading("Settings on the device", tip("Every group, as last read from the device.",
                                                      ("GET_SETTINGS",), ("cadmouse get", "cadmouse export <file>"))),
                html.Div(settings_snapshot(None), id="overview-settings"),
            ),
        ], className="columns"),
        html.Div([
            html.Button([html.Strong(title), html.Span(summary)], id=f"go-{name}", className="choice", type="button")
            for name, title, summary in PAGE_SUMMARIES
        ], className="page-cards"),
    ]
