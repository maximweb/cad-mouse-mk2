"""The settings page: every runtime setting, grouped, with a bar for unsaved changes."""

from dash import dcc, html

from cadmouse.settings import PARAMETER_TYPES
from cadmouse.trial import POWER_RANGE, POWER_STEP

from .common import card, heading, tip

GROUPS = ("LED", "Power", "Limits", "Filter", "Feel")
_GROUP_PREFIXES = (
    ("LED", "LED_"), ("Limits", "NORMALIZATION_"), ("Filter", "EKF_"),
    ("Feel", ("DEADZONE_", "ISOLATION_", "RESPONSE_", "AXIS_")),
)


SETTING_METADATA = {
    "LED_BRIGHTNESS": (
        "Steady LED brightness",
        "Base brightness for permanent LED effects (0–255).",
    ),
    "LED_USE_INPUT_GLOW_EFFECT": (
        "Motion glow",
        "Enable movement-based brightness feedback during normal running.",
    ),
    "LED_MASTER_ENABLED": (
        "LED output",
        "Enable permanent LED colors and motion glow. Status indications remain dim; HID reports can also change this setting.",
    ),
    "LED_STATUS_DIM_BRIGHTNESS": (
        "Dim status brightness",
        "Brightness for status indications and temporary animations when LED output is disabled (0–255).",
    ),
    "LED_RUNNING_COLOR": (
        "Calibrated running color",
        "LED color while running with calibration.",
    ),
    "LED_RUNNING_WITHOUT_CALIBRATION_COLOR": (
        "Uncalibrated running color",
        "LED color while running without calibration.",
    ),
    "LED_INPUT_GLOW_COLOR": (
        "Single Glow color",
        "Shared color used when Glow color mode is set to Single color.",
    ),
    "LED_INPUT_GLOW_USE_AXIS_COLORS": (
        "Glow color mode",
        "Choose one shared Glow color or the 12 signed-axis colors. Contributions always blend in axis-color mode.",
    ),
    **{
        f"LED_INPUT_GLOW_{axis}_{direction}_COLOR": (
            f"{axis}{'+' if direction == 'POS' else '-'} motion color",
            f"Color used for normalized {('positive' if direction == 'POS' else 'negative')} {axis} motion.",
        )
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for direction in ("POS", "NEG")
    },
    "LED_INPUT_GLOW_MIN_BRIGHTNESS": (
        "Motion glow minimum",
        "Lowest brightness during motion glow (0–255).",
    ),
    "LED_INPUT_GLOW_MAX_BRIGHTNESS": (
        "Motion glow maximum",
        "Highest brightness during motion glow (0–255).",
    ),
    "DEADZONE_TRANSLATION_THRESHOLD": (
        "Translation deadzone",
        "Ignore small normalized X/Y/Z movement below this magnitude (0–0.95).",
    ),
    "DEADZONE_ROTATION_THRESHOLD": (
        "Rotation deadzone",
        "Ignore small normalized Rx/Ry/Rz movement below this magnitude (0–0.95).",
    ),
    "ISOLATION_POWER": (
        "Motion isolation",
        "Emphasize dominant motion and suppress smaller secondary axes (0.5–5 in steps of 0.5; 1 is off).",
    ),
    "RESPONSE_CURVE_POWER": (
        "Response curve",
        "How output rises with deflection (0.5–5 in steps of 0.5; 1 is linear, higher is flatter near the center).",
    ),
    "EKF_PROCESS_NOISE_STD": (
        "EKF process noise",
        "Higher values respond faster to model changes but add noise.",
    ),
    "EKF_SENSOR_NOISE_STD": (
        "EKF sensor noise",
        "Higher values make output smoother and reduce trust in sensor readings.",
    ),
    "RUNNING_STATE_INACTIVITY_TIMEOUT_MS": (
        "Inactivity sleep timeout (s)",
        "Seconds of inactivity before sleep; 0 disables inactivity sleep. The commands take milliseconds.",
    ),
    "AXIS_LIMIT": (
        "HID axis limit",
        "Clamp each HID output axis to this magnitude (1–350).",
    ),
    **{
        f"NORMALIZATION_{axis}_{bound}": (
            f"{axis.title()}{'+' if bound == 'MAX' else '−'} "
            f"{'translation' if axis in 'XYZ' else 'rotation'} range",
            f"{'Positive' if bound == 'MAX' else 'Negative'} {axis.title()} "
            f"{'travel' if axis in 'XYZ' else 'rotation'} needed to reach normalized "
            f"{'+1' if bound == 'MAX' else '-1'} ({'mm' if axis in 'XYZ' else 'degrees'}).",
        )
        for axis in ("X", "Y", "Z", "RX", "RY", "RZ")
        for bound in ("MAX", "MIN")
    },
}
MOTION_AXIS_GROUPS = (
    ("Translation", (("X", "X"), ("Y", "Y"), ("Z", "Z"))),
    ("Rotation", (("RX", "Rx"), ("RY", "Ry"), ("RZ", "Rz"))),
)


def setting_group(name):
    """Return the group a runtime setting is shown in."""
    for group, prefixes in _GROUP_PREFIXES:
        if name.startswith(prefixes):
            return group
    return "Power"


def setting_control(name, kind):
    """Create a setting input using its device type."""
    identifier = {"type": "setting", "name": name}
    if name == "LED_INPUT_GLOW_USE_AXIS_COLORS":
        return dcc.RadioItems(
            id=identifier,
            options=[
                {"label": "Single color", "value": False},
                {"label": "12 axis colors", "value": True},
            ],
            inline=True, className="boolean-toggle color-mode-toggle",
        )
    if kind == "bool":
        return dcc.RadioItems(
            id=identifier, options=[{"label": "Off", "value": False}, {"label": "On", "value": True}],
            inline=True, className="boolean-toggle",
        )
    if kind == "rgb24":
        return dcc.Input(
            id=identifier, type="color", value="#000000", className="color-picker",
        )
    if name in ("ISOLATION_POWER", "RESPONSE_CURVE_POWER"):
        low, high = POWER_RANGE
        return dcc.Input(id=identifier, type="number", debounce=True, min=low, max=high, step=POWER_STEP)
    return dcc.Input(id=identifier, type="number", debounce=True)


def setting_tooltip(name):
    """Return a concise description and the matching wire-protocol commands."""
    _, description = SETTING_METADATA[name]
    return (
        f"{description}\n"
        f"GET_PARAMETER {name}\n"
        f"SET_PARAMETER {name}=<value>"
    )


def setting_help(name):
    """Create the description and command tooltip for a setting."""
    _, description = SETTING_METADATA[name]
    return tip(description, (f"GET_PARAMETER {name}", f"SET_PARAMETER {name}=<value>"),
               (f"cadmouse set {name}=<value>",), label="Show setting details")


def field_id(name):
    """Return the identifier of a setting's wrapper, which is marked while the setting is unsaved."""
    return {"type": "field", "name": name}


def setting_field(name, kind):
    """Create one labeled setting control with protocol details on hover."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Div([
            html.Label(label),
            setting_help(name),
        ], className="setting-heading"),
        setting_control(name, kind),
    ], id=field_id(name), className="setting-field")


def normalization_control_cell(name):
    """Create a compact, accessibly labeled normalization input with its tooltip."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Label([
            setting_control(name, PARAMETER_TYPES[name]),
            html.Span(label, className="visually-hidden"),
        ], className="normalization-input-label"),
        setting_help(name),
    ], id=field_id(name), className="normalization-setting")


def limit_fields():
    """Group directional normalization values into compact translation and rotation tables."""
    normalization_groups = []
    for title, axes in MOTION_AXIS_GROUPS:
        rows = []
        for axis, label in axes:
            positive = f"NORMALIZATION_{axis}_MAX"
            negative = f"NORMALIZATION_{axis}_MIN"
            rows.append(html.Tr([
                html.Th(label, scope="row"),
                html.Td(normalization_control_cell(positive)),
                html.Td(normalization_control_cell(negative)),
            ]))
        normalization_groups.append(html.Div([
            html.H3(title),
            html.Table([
                html.Thead(html.Tr([
                    html.Th("Axis", scope="col"),
                    html.Th("Positive (+)", scope="col"),
                    html.Th("Negative (−)", scope="col"),
                ])),
                html.Tbody(rows),
            ], className="normalization-table"),
        ], className="normalization-group"))

    return html.Div(normalization_groups, className="normalization-groups")


def led_palette_control_cell(name):
    """Create a compact, accessibly labeled palette picker with protocol details."""
    label, _ = SETTING_METADATA[name]
    return html.Div([
        html.Label([
            setting_control(name, PARAMETER_TYPES[name]),
            html.Span(label, className="visually-hidden"),
        ], className="led-palette-input-label"),
        setting_help(name),
    ], id=field_id(name), className="led-palette-control")


def led_palette_group(title, axes):
    """Create a plus/minus color table for one motion family."""
    rows = []
    for axis, label in axes:
        positive = f"LED_INPUT_GLOW_{axis}_POS_COLOR"
        negative = f"LED_INPUT_GLOW_{axis}_NEG_COLOR"
        rows.append(html.Tr([
            html.Th(label, scope="row"),
            html.Td(led_palette_control_cell(positive)),
            html.Td(led_palette_control_cell(negative)),
        ]))
    return html.Div([
        html.H4(title),
        html.Table([
            html.Thead(html.Tr([
                html.Th("Axis", scope="col"),
                html.Th("Positive (+)", scope="col"),
                html.Th("Negative (−)", scope="col"),
            ])),
            html.Tbody(rows),
        ], className="led-axis-color-table"),
    ], className="led-axis-palette-group")


def led_settings_fields():
    """Arrange LED controls by master output, running colors, and Motion Glow."""
    palette_groups = [
        led_palette_group(title, axes)
        for title, axes in MOTION_AXIS_GROUPS
    ]
    return [
        html.Div([
            html.H3("LED output"),
            html.Div([
                setting_field("LED_MASTER_ENABLED", PARAMETER_TYPES["LED_MASTER_ENABLED"]),
                setting_field("LED_BRIGHTNESS", PARAMETER_TYPES["LED_BRIGHTNESS"]),
                setting_field("LED_STATUS_DIM_BRIGHTNESS", PARAMETER_TYPES["LED_STATUS_DIM_BRIGHTNESS"]),
            ], className="led-output-controls"),
            html.Div([
                html.H4("Running colors"),
                setting_field("LED_RUNNING_COLOR", PARAMETER_TYPES["LED_RUNNING_COLOR"]),
                setting_field(
                    "LED_RUNNING_WITHOUT_CALIBRATION_COLOR",
                    PARAMETER_TYPES["LED_RUNNING_WITHOUT_CALIBRATION_COLOR"],
                ),
            ], className="led-running-colors"),
        ], className="led-hierarchy-section"),
        html.Div([
            html.H3("Motion Glow"),
            html.Div([
                setting_field("LED_USE_INPUT_GLOW_EFFECT", PARAMETER_TYPES["LED_USE_INPUT_GLOW_EFFECT"]),
            ], className="led-glow-controls"),
            html.Div([
                html.H4("Shared brightness"),
                html.Div([
                    setting_field(
                        "LED_INPUT_GLOW_MIN_BRIGHTNESS",
                        PARAMETER_TYPES["LED_INPUT_GLOW_MIN_BRIGHTNESS"],
                    ),
                    setting_field(
                        "LED_INPUT_GLOW_MAX_BRIGHTNESS",
                        PARAMETER_TYPES["LED_INPUT_GLOW_MAX_BRIGHTNESS"],
                    ),
                ], className="led-glow-brightness-controls"),
            ], className="led-glow-brightness"),
            html.Div([
                html.H4("Glow colors"),
                html.P("The selected mode is active; values in the other mode are retained."),
                setting_field(
                    "LED_INPUT_GLOW_USE_AXIS_COLORS",
                    PARAMETER_TYPES["LED_INPUT_GLOW_USE_AXIS_COLORS"],
                ),
                html.Div([
                    html.Div([
                        html.H5("Single-color mode"),
                        setting_field("LED_INPUT_GLOW_COLOR", PARAMETER_TYPES["LED_INPUT_GLOW_COLOR"]),
                    ], id="led-single-option", className="led-color-option"),
                    html.Div([
                        html.H5("Signed-axis palette"),
                        html.Div(palette_groups, className="led-axis-palette-groups"),
                    ], id="led-palette-option", className="led-color-option", style={"display": "none"}),
                ], className="led-color-options"),
            ], className="led-glow-colors"),
        ], className="led-hierarchy-section led-motion-glow"),
    ]


# The device counts these in milliseconds; the form shows seconds.
_SHOWN_IN_SECONDS = ("RUNNING_STATE_INACTIVITY_TIMEOUT_MS",)


def setting_value_from_control(name, value):
    """Convert a dashboard control value to the device's setting representation."""
    if name in _SHOWN_IN_SECONDS and value is not None:
        return round(value * 1000)
    if PARAMETER_TYPES[name] != "rgb24" or value is None:
        return value
    digits = value[1:] if isinstance(value, str) and value.startswith("#") else ""
    if len(digits) != 6 or any(character not in "0123456789abcdefABCDEF" for character in digits):
        raise ValueError(f"{name} must be a six-digit color.")
    return digits.upper()


def setting_value_to_control(name, value):
    """Convert a device setting value to the dashboard control representation."""
    if name in _SHOWN_IN_SECONDS and value is not None:
        seconds = value / 1000
        return int(seconds) if seconds.is_integer() else seconds
    if PARAMETER_TYPES[name] == "rgb24" and value is not None:
        digits = value if isinstance(value, str) else ""
        if len(digits) != 6 or any(character not in "0123456789abcdefABCDEF" for character in digits):
            raise ValueError(f"{name} must be six hexadecimal characters (RRGGBB).")
        return f"#{digits.upper()}"
    return value


def _group_fields(group):
    if group == "LED":
        return html.Div(led_settings_fields(), className="led-settings-fields")
    if group == "Limits":
        return limit_fields()
    return html.Div([
        setting_field(name, kind) for name, kind in PARAMETER_TYPES.items() if setting_group(name) == group
    ], className="settings-grid")


def settings_page():
    """Build the settings page."""
    return [
        html.Div([
            heading("Settings", tip(
                "Changes are written to the device only when you press Apply.",
                ("GET_SETTINGS", "GET_PARAMETER <name>", "SET_PARAMETER <name>=<value>"),
                ("cadmouse get [name]", "cadmouse set <name>=<value>", "cadmouse export <file>",
                 "cadmouse apply <file>"),
            )),
            html.Div([
                html.Button("Reload from device", id="read-settings"),
                html.Button("Download JSON", id="download-settings"),
                dcc.Upload(html.Button("Load JSON into form", id="upload-button"), id="upload-settings", multiple=False),
            ], className="row"),
        ], className="page-toolbar"),
        html.P(id="settings-why", className="why"),
        html.Div(id="settings-result"),
        dcc.Download(id="download"),
        html.Div([
            card(heading(group, level=html.H3), _group_fields(group), className="settings-group")
            for group in GROUPS
        ], className="settings-groups", id="settings-panel"),
        html.Div([
            html.Strong(id="unsaved-count", **{"aria-live": "polite"}),
            html.Button("Discard", id="discard-settings"),
            html.Button("Apply to device", id="apply-settings", className="primary-action"),
        ], id="unsaved-bar", className="unsaved-bar", style={"display": "none"}),
    ]
