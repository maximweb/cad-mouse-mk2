import json
import logging
import threading
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from plotly.utils import PlotlyJSONEncoder
import pytest
from werkzeug.serving import WSGIRequestHandler

from cadmouse.transport import ProtocolError
from cadmouse_gui.actions import calibration_value
from cadmouse_gui.activity import ActivityLog, follow_transport
from cadmouse_gui.capture_session import CaptureSession
from cadmouse_gui.capture_view import capture_figure
from cadmouse_gui.app import DashboardRequestHandler, create_app, move_output, recent_sessions
from cadmouse_gui.controller import DeviceController
from cadmouse_gui.plots import graph, live_values
from cadmouse_gui.settings_page import (
    GROUPS, SETTING_METADATA, setting_control, setting_field, setting_group, setting_tooltip,
    setting_value_from_control, setting_value_to_control,
)
from cadmouse.settings import PARAMETER_TYPES


class FakeSession:
    def __init__(self, port):
        self.port = port
        self.connection = None
        self.polled = threading.Event()
        self.commands = []
        self.brightness = 40

    def connect(self):
        self.connection = object()

    def close(self):
        self.connection = None

    def get_settings(self):
        self.commands.append("settings")
        return {"LED_BRIGHTNESS": self.brightness}

    def apply_settings(self, patch):
        self.commands.append(("apply", patch))
        self.brightness = patch.get("LED_BRIGHTNESS", self.brightness)
        return patch

    def telemetry(self, source):
        if source == "sensor":
            return {"s1_x": "1.25", "sample_age_ms": "10", "sensor_status": "0"}
        self.polled.set()
        return {"filtered_x": "0.5", "hid_valid": "0"}

    def calibration(self, action):
        self.commands.append(("calibration", action))
        return {"action": action}


class ColorSession(FakeSession):
    def get_settings(self):
        self.commands.append("settings")
        return {"LED_RUNNING_COLOR": "AABBCC"}


@pytest.fixture
def controller():
    worker = DeviceController(session_factory=FakeSession)
    yield worker
    worker.close()


def test_session_lifetime_and_monitoring(controller):
    controller.call("connect", "fake")
    session = controller._session
    assert controller.call("settings") == {"LED_BRIGHTNESS": 40}
    assert controller.call("apply", {"LED_BRIGHTNESS": 41}) == {"LED_BRIGHTNESS": 41}
    controller.call("monitor", True, 0.2, 1)
    assert session.polled.wait(2)
    controller.call("monitor", False, 0.2, 1)
    snapshot = controller.snapshot()
    assert snapshot["latest"]["sensor"]["sample_age_ms"] == "10"
    assert snapshot["latest"]["hid"]["hid_valid"] == "0"
    assert snapshot["history"]["sensor"]
    controller.call("disconnect")
    assert session.connection is None
    assert controller.snapshot()["latest"] == {}


def test_monitoring_requires_connection_and_valid_limits(controller):
    with pytest.raises(RuntimeError, match="Not connected"):
        controller.call("monitor", True, 1, 5)
    controller.call("connect", "fake")
    with pytest.raises(ValueError, match="Polling interval"):
        controller.call("monitor", True, 0.01, 5)
    assert not controller.snapshot()["monitoring"]
    assert controller.call("monitor", True, 0.1, 1) == "Monitoring started"
    assert controller.snapshot()["interval"] == 0.1
    controller.call("monitor", False, None, None)
    assert controller.call("monitor", False, None, None) == "Monitoring stopped"


def test_auto_connect_probes_only_usb_and_connects_unique_match(controller, monkeypatch):
    ports = [
        {"device": "bluetooth", "vid": None},
        {"device": "primary", "vid": 123},
        {"device": "settings", "vid": 123},
        {"device": "settings", "vid": 123},
    ]
    monkeypatch.setattr("cadmouse_gui.controller.list_candidate_ports", lambda: ports)
    calls = []

    def probe(candidates):
        calls.extend(candidate["device"] for candidate in candidates)
        return [{"port": "primary", "status": "timeout"}, {"port": "settings", "status": "match"}]

    monkeypatch.setattr("cadmouse_gui.controller.probe_ports", probe)
    result = controller.call("auto-connect")
    assert calls == ["primary", "settings"]
    assert result["port"] == "settings"
    assert controller.snapshot()["port"] == "settings"
    with pytest.raises(RuntimeError, match="Disconnect"):
        controller.call("auto-connect")


@pytest.mark.parametrize(
    ("results", "message"),
    [
        ([{"port": "one", "status": "timeout"}, {"port": "two", "status": "mismatch"}], "No compatible"),
        ([{"port": "one", "status": "match"}, {"port": "two", "status": "match"}], "Multiple compatible"),
        ([{"port": "one", "status": "match"}], "did not finish"),
    ],
)
def test_auto_connect_does_not_guess(controller, monkeypatch, results, message):
    monkeypatch.setattr("cadmouse_gui.controller.list_candidate_ports", lambda: [
        {"device": "one", "vid": 1}, {"device": "two", "vid": 2}
    ])
    monkeypatch.setattr("cadmouse_gui.controller.probe_ports", lambda candidates: results)
    with pytest.raises(RuntimeError, match=message):
        controller.call("auto-connect")
    assert controller.snapshot()["port"] is None


def test_history_discards_samples_outside_the_selected_window(controller, monkeypatch):
    controller.call("connect", "fake")
    with controller._lock:
        controller._history["sensor"].append((39, {"time": "old", "values": {"s1_x": "9"}}))
        controller._history["sensor"].append((40, {"time": "boundary", "values": {"s1_x": "8"}}))
    monkeypatch.setattr("cadmouse_gui.controller.time.time", lambda: 100)
    controller._poll()
    history = controller.snapshot()["history"]["sensor"]
    assert [sample[1]["time"] for sample in history[:-1]] == ["boundary"]


def test_missing_hid_values_are_not_plotted_as_zero():
    history = [(1, {"time": "2026-01-01T00:00:00+00:00",
                    "values": {"filtered_x": "0.5", "hid_valid": "0", "hid_x": "0"}})]
    figure = graph(history, "hid", hid_source="hid")
    assert all(value is None for trace in figure.data for value in trace.y)


def test_boolean_settings_use_segmented_radio_controls():
    toggle = setting_control("LED_MASTER_ENABLED", "bool")

    assert toggle.__class__.__name__ == "RadioItems"
    assert toggle.className == "boolean-toggle"
    assert [option["value"] for option in toggle.options] == [False, True]
    assert toggle.to_plotly_json()["props"].get("value") is None


def test_glow_color_mode_uses_descriptive_single_or_axis_choices():
    toggle = setting_control("LED_INPUT_GLOW_USE_AXIS_COLORS", "bool")

    assert toggle.__class__.__name__ == "RadioItems"
    assert [option["label"] for option in toggle.options] == ["Single color", "12 axis colors"]
    assert [option["value"] for option in toggle.options] == [False, True]


def test_rgb24_controls_use_native_color_picker_and_protocol_values():
    name = "LED_RUNNING_COLOR"
    picker = setting_control(name, "rgb24")

    assert picker.type == "color"
    assert setting_value_to_control(name, "aAbBcC") == "#AABBCC"
    assert setting_value_from_control(name, "#00fF10") == "00FF10"
    with pytest.raises(ValueError, match="six-digit color"):
        setting_value_from_control(name, "#12XX56")


def test_settings_have_descriptive_labels_and_protocol_tooltips():
    assert set(SETTING_METADATA) == set(PARAMETER_TYPES)
    field = setting_field("LED_BRIGHTNESS", PARAMETER_TYPES["LED_BRIGHTNESS"])
    heading = field.children[0]
    tooltip = heading.children[1].children[1].children
    commands = [item.children for item in tooltip if item.__class__.__name__ == "Code"]

    assert heading.children[0].children == "Steady LED brightness"
    assert tooltip[0].children.startswith("Base brightness")
    assert commands == [
        "GET_PARAMETER LED_BRIGHTNESS", "SET_PARAMETER LED_BRIGHTNESS=<value>", "cadmouse set LED_BRIGHTNESS=<value>",
    ]
    assert setting_tooltip("NORMALIZATION_X_MAX").endswith(
        "GET_PARAMETER NORMALIZATION_X_MAX\nSET_PARAMETER NORMALIZATION_X_MAX=<value>"
    )


def test_graph_uses_selected_theme():
    light = graph([], "sensor", "light")
    dark = graph([], "sensor", "dark")

    assert light.layout.template.layout.paper_bgcolor != dark.layout.template.layout.paper_bgcolor


def test_empty_sensor_plot_keeps_date_axes_and_all_subplots():
    figure = graph([], "sensor")
    start, end = [datetime.fromisoformat(value) for value in figure.layout.xaxis.range]

    assert [trace.xaxis for trace in figure.data] == ["x", "x2", "x3"]
    assert all(trace.showlegend is False for trace in figure.data)
    assert [figure.layout[f"xaxis{index}" if index > 1 else "xaxis"].type
            for index in (1, 2, 3)] == ["date", "date", "date"]
    assert figure.layout.xaxis2.title.text == "Time"
    assert figure.layout.xaxis.title.text is None
    assert figure.layout.xaxis3.title.text is None
    assert end - start == timedelta(minutes=1)


def test_hid_plot_switches_between_filtered_and_hid_on_one_axis():
    axes = ("x", "y", "z", "rx", "ry", "rz")
    values = {"hid_valid": "1"}
    values.update({f"filtered_{axis}": str(index) for index, axis in enumerate(axes)})
    values.update({f"hid_{axis}": str(index + 10) for index, axis in enumerate(axes)})
    history = [(1, {"time": "one", "values": values})]

    filtered = graph(history, "hid", hid_source="filtered")
    hid = graph(history, "hid", hid_source="hid")

    expected_names = ["X", "Y", "Z", "Rx", "Ry", "Rz"]
    assert [trace.name for trace in filtered.data] == expected_names
    assert [trace.name for trace in hid.data] == expected_names
    assert [list(trace.y) for trace in filtered.data] == [[0], [1], [2], [3], [4], [5]]
    assert [list(trace.y) for trace in hid.data] == [[10], [11], [12], [13], [14], [15]]
    assert all(trace.yaxis in (None, "y") for trace in filtered.data + hid.data)
    assert "yaxis2" not in hid.layout.to_plotly_json()


def test_missing_samples_break_plot_lines():
    history = [
        (1, {"time": "one", "values": {"hid_valid": "1", "hid_x": "5"}}),
        (2, {"time": "two", "values": {"hid_valid": "0"}}),
        (3, {"time": "three", "values": {"hid_valid": "1", "hid_x": "7"}}),
    ]
    figure = graph(history, "hid", hid_source="hid")
    assert list(figure.data[0].y) == [5, None, 7]
    assert figure.data[0].name == "X"
    assert figure.data[0].yaxis in (None, "y")
    assert figure.data[0].connectgaps is False


def test_plot_axes_have_consistent_scientific_ticks_and_framing():
    figure = graph([], "hid")

    assert figure.layout.xaxis.title.text == "Time"
    assert figure.layout.xaxis.type == "date"
    assert figure.layout.xaxis.tickformat == "%H:%M:%S"
    assert figure.layout.xaxis.tickangle == 0
    assert figure.layout.xaxis.ticks == "inside"
    assert figure.layout.xaxis.ticklen > figure.layout.xaxis.minor.ticklen
    assert figure.layout.xaxis.showline is True
    assert figure.layout.xaxis.mirror is True
    assert figure.layout.paper_bgcolor != figure.layout.plot_bgcolor
    assert figure.layout.yaxis.title.text == "Value (-)"
    # Above the data area, so that it never covers a trace.
    assert figure.layout.legend.y > 1
    assert figure.layout.legend.yanchor == "bottom"


def test_sensor_graph_uses_three_side_by_side_subplots():
    history = [(1, {"time": "one", "values": {
        "s1_x": "1", "s2_x": "2", "s3_x": "3", "s3_y": "4",
    }})]
    figure = graph(history, "sensor")
    assert [trace.xaxis for trace in figure.data] == ["x", "x2", "x3", "x3"]
    assert [list(trace.y) for trace in figure.data] == [[1], [2], [3], [4]]
    assert figure.layout.xaxis.domain[1] < figure.layout.xaxis2.domain[0]
    assert figure.layout.xaxis2.domain[1] < figure.layout.xaxis3.domain[0]
    assert [trace.legendgroup for trace in figure.data] == ["x", "x", "x", "y"]
    assert [trace.showlegend for trace in figure.data] == [True, False, False, True]


def test_live_values_show_missing_data_and_snapshot_metadata():
    latest = {
        "sensor": {"state": "RUNNING", "s1_x": "0", "sample_age_ms": "12", "sensor_status": "0"},
        "hid": {"state": "RUNNING", "filtered_x": "0.5", "hid_valid": "0", "hid_x": "99"},
    }
    rendered = json.dumps(live_values(latest, {"sensor": "sensor time", "hid": "hid time"}),
                          cls=PlotlyJSONEncoder, ensure_ascii=False)
    assert "Sensor 1" in rendered
    assert "sample age: 12 ms" in rendered
    assert "sensor time" in rendered
    assert "no report" in rendered
    assert "99" not in rendered
    assert "—" in rendered


def test_app_serves_layout_without_opening_a_port(controller):
    app = create_app(controller)
    client = app.server.test_client()
    assert client.get("/").status_code == 200
    layout = client.get("/_dash-layout")
    assert layout.status_code == 200
    assert b"Settings on the device" in layout.data
    assert b"theme-mode" in layout.data
    assert controller.snapshot()["port"] is None


def components(node):
    if isinstance(node, (list, tuple)):
        for child in node:
            yield from components(child)
    elif hasattr(node, "_prop_names"):
        yield node
        if hasattr(node, "children"):
            yield from components(node.children)


def layout_items(controller):
    return list(components(create_app(controller).layout))


def setting_names(items):
    return {
        item.id["name"] for item in items
        if isinstance(getattr(item, "id", None), dict) and item.id.get("type") == "setting"
    }


def test_dropdowns_disable_search_and_snapshot_order_is_controls_plots_values(controller):
    items = layout_items(controller)
    dropdowns = [item for item in items if item.__class__.__name__ == "Dropdown"]
    assert {item.id for item in dropdowns} == {"port", "limits-recent"}
    assert all(item.searchable is False for item in dropdowns)

    ids = [item.id for item in items if isinstance(getattr(item, "id", None), str)]
    assert ids.index("telemetry-status") < ids.index("interval") < ids.index("window")
    assert ids.index("window") < ids.index("monitor-start") < ids.index("sensor-graph")
    assert ids.index("sensor-graph") < ids.index("hid-source") < ids.index("hid-graph")
    assert ids.index("hid-graph") < ids.index("latest-values")


def test_settings_are_grouped_led_power_limits_filter_feel(controller):
    items = layout_items(controller)
    groups = [item for item in items if getattr(item, "className", None) == "card settings-group"]

    assert GROUPS == ("LED", "Power", "Limits", "Filter", "Feel")
    assert [group.children[0].children[0].children for group in groups] == list(GROUPS)
    for title, group in zip(GROUPS, groups):
        assert setting_names(components(group)) == {name for name in PARAMETER_TYPES if setting_group(name) == title}
    assert setting_names(items) == set(PARAMETER_TYPES)


def test_motion_normalization_controls_are_grouped_by_translation_and_rotation(controller):
    items = layout_items(controller)
    tables = [item for item in items if getattr(item, "className", None) == "normalization-table"]
    groups = [item for item in items if getattr(item, "className", None) == "normalization-group"]

    assert [group.children[0].children for group in groups] == ["Translation", "Rotation"]
    assert [setting_names(components(table)) for table in tables] == [
        {f"NORMALIZATION_{axis}_{bound}" for axis in "XYZ" for bound in ("MAX", "MIN")},
        {f"NORMALIZATION_R{axis}_{bound}" for axis in "XYZ" for bound in ("MAX", "MIN")},
    ]
    labels = [item for item in components(tables) if item.__class__.__name__ == "Label"]
    assert len(labels) == 12
    assert all(
        any(getattr(child, "className", None) == "visually-hidden" for child in label.children)
        for label in labels
    )


def test_led_settings_follow_master_and_glow_hierarchy_with_signed_axis_tables(controller):
    items = layout_items(controller)
    sections = [
        item for item in items
        if getattr(item, "className", None) in ("led-hierarchy-section", "led-hierarchy-section led-motion-glow")
    ]
    assert [section.children[0].children for section in sections] == ["LED output", "Motion Glow"]

    tables = [item for item in items if getattr(item, "className", None) == "led-axis-color-table"]
    assert [setting_names(components(table)) for table in tables] == [
        {f"LED_INPUT_GLOW_{axis}_{direction}_COLOR" for axis in "XYZ" for direction in ("POS", "NEG")},
        {f"LED_INPUT_GLOW_{axis}_{direction}_COLOR" for axis in ("RX", "RY", "RZ") for direction in ("POS", "NEG")},
    ]


def test_tooltips_name_every_protocol_command(controller):
    codes = " ".join(str(item.children) for item in layout_items(controller) if item.__class__.__name__ == "Code")
    for command in (
        "IDENTIFY", "GET_SETTINGS", "GET_PARAMETER", "SET_PARAMETER", "TRY_PARAMETER", "START_CALIBRATION",
        "GET_CALIBRATION_STATUS", "GET_CALIBRATION_DATA", "GET_SENSOR_DATA", "GET_HID_DATA",
        "RESET_RUNTIME_DEFAULTS", "CLEAR_CALIBRATION CONFIRM", "FORMAT_KEEP_SETTINGS CONFIRM",
        "FACTORY_RESET CONFIRM", "GET_CAPTURE_STATUS", "ENTER_CAPTURE_MODE", "EXIT_CAPTURE_MODE",
    ):
        assert command in codes


def test_access_logs_suppress_success_but_keep_failures(monkeypatch):
    logged = []
    monkeypatch.setattr(WSGIRequestHandler, "log_request", lambda self, code, size: logged.append((code, size)))
    handler = object.__new__(DashboardRequestHandler)
    for code in (200, 204, 304, 400, 404, 500, "-"):
        handler.log_request(code, 1)
    assert logged == [(400, 1), (404, 1), (500, 1), ("-", 1)]


def test_default_window_in_layout_is_one_minute(controller):
    layout = create_app(controller).server.test_client().get("/_dash-layout").json

    def find_window(node):
        if isinstance(node, dict):
            props = node.get("props", {})
            if props.get("id") == "window":
                return props["value"]
            return next((value for item in node.values() if (value := find_window(item)) is not None), None)
        if isinstance(node, list):
            return next((value for item in node if (value := find_window(item)) is not None), None)
        return None

    assert find_window(layout) == 1


def callback(app, output):
    """Return the key and description of the callback that has an output, not counting duplicates."""
    return next((key, meta) for key, meta in app.callback_map.items() if output in key and f"{output}@" not in key)


def post(app, key, meta, trigger, inputs=(), state=()):
    """Run a callback; `inputs` and `state` give values by component id, lists for pattern matching ids."""
    inputs, state = dict(inputs), dict(state)

    def fill(items, values):
        filled = []
        for item in items:
            identifier = item["id"]
            if identifier.startswith("{"):  # pattern matching: one entry per component
                pattern = json.loads(identifier)["type"]
                filled.append([
                    {"id": {"type": pattern, "name": name}, "property": item["property"],
                     "value": {"type": pattern, "name": name} if item["property"] == "id" else value}
                    for name, value in values.get(pattern, {}).items()
                ])
            else:
                filled.append({**item, "value": values.get(identifier)})
        return filled

    def outputs(text):
        identifier, prop = text.rsplit(".", 1)
        if identifier.startswith("{"):
            pattern = json.loads(identifier)["type"]
            return [{"id": {"type": pattern, "name": name}, "property": prop}
                    for name in state.get(pattern, inputs.get(pattern, {}))]
        return {"id": identifier, "property": prop}

    names = [outputs(part) for part in key.strip(".").split("...")]
    return app.server.test_client().post("/_dash-update-component", json={
        "output": key, "outputs": names if key.startswith("..") else names[0],
        "inputs": fill(meta["inputs"], inputs), "state": fill(meta["state"], state),
        "changedPropIds": [trigger],
    })


def run_action(app, trigger, value=None, **state):
    """Press a button of the action callback; returns its response."""
    key, meta = callback(app, "action-result.data")
    identifier, prop = trigger.rsplit(".", 1)
    setting = {"setting": state.pop("setting", {})}
    state = {name.replace("_", "-"): item for name, item in state.items()}
    response = post(app, key, meta, trigger, {identifier: 1 if value is None else value},
                    {**state, **setting})
    assert response.status_code == 200, response.data
    return response.json["response"]


@pytest.mark.parametrize(
    ("seconds", "milliseconds"), [(0.1, 100), (0.2, 200), (2.5, 2500), (10, 10000)]
)
def test_display_refresh_interval_matches_active_polling(controller, seconds, milliseconds):
    controller.call("connect", "fake")
    controller.call("monitor", True, seconds, 1)
    app = create_app(controller)
    key, meta = callback(app, "telemetry-status.children")
    response = post(app, key, meta, "display-tick.n_intervals",
                    {"display-tick": 1, "resolved-theme": "light", "hid-source": "filtered"})
    assert response.status_code == 200, response.data
    assert response.json["response"]["display-tick"]["interval"] == milliseconds


def test_action_callback_reports_errors_and_reads_settings(controller):
    app = create_app(controller)
    result = run_action(app, "read-settings.n_clicks")["action-result"]["data"]
    assert (result["section"], result["ok"]) == ("settings", False)
    assert "Not connected" in result["text"]

    response = run_action(app, "connect.n_clicks", port="fake")
    assert response["action-result"]["data"]["ok"]
    assert response["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    assert controller._session.commands == ["settings"]
    assert run_action(app, "read-settings.n_clicks")["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}

    response = run_action(app, "apply-settings.n_clicks", loaded_settings={"LED_BRIGHTNESS": 40},
                          setting={"LED_BRIGHTNESS": 45})
    assert response["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 45}
    assert controller._session.commands[-2:] == [("apply", {"LED_BRIGHTNESS": 45}), "settings"]

    for trigger, action in (("calibration-status", "status"), ("calibration-data", "data")):
        result = run_action(app, f"{trigger}.n_clicks")["action-result"]["data"]
        assert (result["section"], result["data"]) == ("calibration", {"action": action})
    assert controller._session.commands[-2:] == [("calibration", "status"), ("calibration", "data")]


def test_discard_restores_the_loaded_values_without_device_traffic(controller):
    app = create_app(controller)
    response = run_action(app, "discard-settings.n_clicks", loaded_settings={"LED_BRIGHTNESS": 40},
                          setting={"LED_BRIGHTNESS": 45})
    assert response[json.dumps({"name": "LED_BRIGHTNESS", "type": "setting"}, separators=(",", ":"))] == {"value": 40}
    assert controller.snapshot()["port"] is None


def test_color_picker_round_trips_device_rgb24_values(controller):
    controller._session_factory = ColorSession
    controller.call("connect", "fake")
    app = create_app(controller)
    response = run_action(app, "read-settings.n_clicks", setting={"LED_RUNNING_COLOR": "#000000"})
    assert response["loaded-settings"]["data"] == {"LED_RUNNING_COLOR": "AABBCC"}
    assert "#AABBCC" in json.dumps(response)

    run_action(app, "apply-settings.n_clicks", loaded_settings={"LED_RUNNING_COLOR": "AABBCC"},
               setting={"LED_RUNNING_COLOR": "#12abEf"})
    assert controller._session.commands[-2:] == [("apply", {"LED_RUNNING_COLOR": "12ABEF"}), "settings"]


def test_auto_connect_callback_updates_selected_port(controller, monkeypatch):
    monkeypatch.setattr("cadmouse_gui.controller.list_candidate_ports",
                        lambda: [{"device": "settings", "vid": 123}])
    monkeypatch.setattr("cadmouse_gui.controller.probe_ports",
                        lambda candidates: [{"port": "settings", "status": "match"}])
    app = create_app(controller)
    response = run_action(app, "confirm-auto-connect.submit_n_clicks", setting={"LED_BRIGHTNESS": None})
    assert response["port"]["value"] == "settings"
    assert response["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    assert controller.snapshot()["port"] == "settings"
    assert controller._session.commands == ["settings"]


def test_unsaved_changes_are_counted_and_marked(controller):
    app = create_app(controller)
    key, meta = callback(app, "unsaved-bar.style")

    def mark(value):
        response = post(app, key, meta, "loaded-settings.data",
                        {"setting": {"LED_BRIGHTNESS": value}, "loaded-settings": {"LED_BRIGHTNESS": 40}},
                        {"setting": {"LED_BRIGHTNESS": None}, "field": {"LED_BRIGHTNESS": None}})
        assert response.status_code == 200, response.data
        return json.dumps(response.json["response"])

    assert "1 unsaved change" in mark(45) and "setting-field unsaved" in mark(45)
    assert "0 unsaved changes" in mark(40) and "unsaved\\\"" not in mark(40)


@pytest.mark.parametrize(("connected", "locked"), [(False, True), (True, False)])
def test_buttons_that_need_the_device_are_disabled_without_it(controller, connected, locked):
    if connected:
        controller.call("connect", "fake")
    app = create_app(controller)
    key, meta = callback(app, "read-settings.disabled")
    response = post(app, key, meta, "capture-tick.n_intervals")
    assert response.status_code == 200, response.data
    response = response.json["response"]
    assert response["read-settings"]["disabled"] is locked
    assert response["maintenance-factory-reset"]["disabled"] is locked
    assert response["auto-connect"]["disabled"] is connected
    assert response["disconnect"]["disabled"] is not connected
    assert response["settings-why"]["children"] == ("Needs a connection." if locked else "")


def test_activity_log_pairs_replies_and_keeps_polling_apart():
    log = ActivityLog()
    for index in range(60):
        log.add(">", f"SET_PARAMETER AXIS_LIMIT={index}")
        log.add("<", f"OK AXIS_LIMIT={index}")
    log.add(">", "GET_HID_DATA")
    log.add("<", "OK hid_valid=0")

    entries = log.entries()
    assert len(entries) == 50
    assert entries[0]["sent"] == "SET_PARAMETER AXIS_LIMIT=59" and entries[0]["received"] == "OK AXIS_LIMIT=59"
    assert log.entries(polling=True)[0]["sent"] == "GET_HID_DATA"


def test_activity_log_follows_only_its_own_thread():
    seen = []
    handler = follow_transport(threading.get_ident(), lambda *line: seen.append(line))
    logger = logging.getLogger("cadmouse.transport")
    try:
        logger.debug("> %s", "IDENTIFY")
        other = threading.Thread(target=logger.debug, args=("> %s", "OTHER"))
        other.start()
        other.join()
    finally:
        logger.removeHandler(handler)
    assert seen == [(">", "IDENTIFY")]


@pytest.mark.parametrize("seconds", [0.8, 1.2, 3.2])
def test_shown_move_reaches_its_direction(seconds):
    assert move_output("press", seconds) == [0.0, 0.0, -1.0, 0.0, 0.0, 0.0]


def test_recent_sessions_are_listed_newest_first(tmp_path):
    for name in ("limits-1.csv", "limits-2.csv", "capture-3.csv"):
        (tmp_path / name).write_text("")
    assert [option["label"] for option in recent_sessions(tmp_path)] == ["limits-2.csv", "limits-1.csv"]


def test_poll_reports_no_data_without_inventing_values(controller):
    controller.call("connect", "fake")
    session = controller._session

    def no_data(source):
        session.polled.set()
        raise ProtocolError("NO_DATA state=BOOT")

    session.telemetry = no_data
    controller.call("monitor", True, 1, 1)
    assert session.polled.wait(2)
    controller.call("monitor", False, 1, 1)
    state = controller.snapshot()
    assert "NO_DATA" in state["errors"]["sensor"]
    assert state["latest"] == {}


@pytest.mark.parametrize("outcome, expected", [
    (("primary", "settings"), {"port": "settings", "reason": None}),
    (RuntimeError("two devices"), {"port": None, "reason": "two devices"}),
])
def test_discovery_identifies_the_port_or_explains_why_not(controller, monkeypatch, outcome, expected):
    def identify():
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    probe = MagicMock()
    monkeypatch.setattr("cadmouse_gui.controller.identify_device_ports", identify)
    monkeypatch.setattr("cadmouse_gui.controller.probe_ports", probe)

    assert controller.call("discover") == expected
    probe.assert_not_called()


def test_response_curve_is_listed_right_after_isolation_in_the_feel_settings():
    feel = [name for name in PARAMETER_TYPES if setting_group(name) == "Feel"]
    assert feel[feel.index("ISOLATION_POWER") + 1] == "RESPONSE_CURVE_POWER"


@pytest.mark.parametrize(("name", "value", "shown"), [
    ("moment_1", "0.18000001", "0.1800 A·m²"),
    ("offset_z", "-0.25000000", "-0.250 mm"),
    ("offset_rz", "0.03490659", "2.000°"),
    ("samples", "100", "100"),
    ("at_limit", "none", "none"),
])
def test_calibration_values_carry_units(name, value, shown):
    assert calibration_value(name, value) == shown


def test_sleep_timeout_is_edited_in_seconds_and_sent_in_milliseconds():
    name = "RUNNING_STATE_INACTIVITY_TIMEOUT_MS"
    assert setting_value_to_control(name, 60000) == 60
    assert setting_value_to_control(name, 1500) == 1.5
    assert setting_value_from_control(name, 1.5) == 1500
    assert setting_value_from_control(name, 0) == 0
    assert setting_value_to_control(name, None) is None


@pytest.mark.parametrize("name", ["ISOLATION_POWER", "RESPONSE_CURVE_POWER"])
def test_powers_step_in_halves_within_their_range(name):
    control = setting_control(name, "float")
    assert (control.min, control.max, control.step) == (0.5, 5.0, 0.5)


def test_capture_plots_share_axis_colors_and_give_each_sensor_one_hue():
    traces = capture_figure([])["data"]
    raw, pose, output = traces[:9], traces[9:15], traces[15:]

    assert [trace["line"]["color"] for trace in pose] == [trace["line"]["color"] for trace in output]
    assert len({trace["line"]["color"] for trace in pose}) == 6
    for sensor in range(3):
        lines = [trace["line"] for trace in raw[3 * sensor:3 * sensor + 3]]
        assert len({line["color"] for line in lines}) == 1
        assert [line["dash"] for line in lines] == ["solid", "dash", "dot"]


def test_only_a_finished_recording_can_be_deleted(controller, tmp_path):
    session = CaptureSession(controller)
    with pytest.raises(RuntimeError, match="no finished recording"):
        session.discard()
    path = tmp_path / "run.csv"
    path.write_text("x")
    path.with_suffix(".json").write_text("{}")
    session._state.update(kind="limits", state="finished", path=path)
    assert session.last_recording() is None
    session._state.update(kind="capture")
    assert session.discard() == path
    assert not path.exists() and not path.with_suffix(".json").exists()
    assert session.last_recording() is None


def test_finished_limit_session_fills_the_field_only_once(controller, tmp_path):
    session = CaptureSession(controller)
    session._state.update(kind="limits", state="finished", path=tmp_path / "limits-1.csv", run=3)
    app = create_app(controller, session)
    key, meta = callback(app, "limits-move.children")

    def tick(filled):
        response = post(app, key, meta, "capture-tick.n_intervals", state={"limits-filled": filled})
        assert response.status_code == 200, response.data
        return response.json["response"]

    assert tick(None)["limits-session"]["value"] == str(tmp_path / "limits-1.csv")
    assert "limits-session" not in tick(3)
