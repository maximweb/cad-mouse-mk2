import json
import threading
from datetime import datetime, timedelta
from unittest.mock import MagicMock

from plotly.utils import PlotlyJSONEncoder
import pytest
from werkzeug.serving import WSGIRequestHandler

from cadmouse.transport import ProtocolError
from cadmouse_gui.app import (
    DashboardRequestHandler, SETTING_METADATA, create_app, graph, live_values, setting_control,
    setting_field, setting_group, setting_tooltip, setting_value_from_control, setting_value_to_control,
)
from cadmouse_gui.controller import DeviceController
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

    assert heading.children[0].children == "Steady LED brightness"
    assert tooltip[0].children.startswith("Base brightness")
    assert tooltip[1].children == "GET_PARAMETER LED_BRIGHTNESS"
    assert tooltip[2].children == "SET_PARAMETER LED_BRIGHTNESS=<value>"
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
    assert figure.layout.legend.bgcolor == figure.layout.plot_bgcolor
    assert figure.layout.legend.bordercolor is not None
    assert figure.layout.legend.borderwidth == 1
    assert figure.layout.legend.x == 0
    assert figure.layout.legend.xanchor == "left"
    assert figure.layout.legend.y == 1
    assert figure.layout.legend.yanchor == "top"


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
    assert b"Runtime settings" in layout.data
    assert b"theme-mode" in layout.data
    assert controller.snapshot()["port"] is None


def test_current_dropdowns_disable_search_and_snapshot_order_is_controls_plots_values(controller):
    app = create_app(controller)

    def components(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                yield from components(child)
        elif hasattr(node, "_prop_names"):
            yield node
            if hasattr(node, "children"):
                yield from components(node.children)

    items = list(components(app.layout))
    dropdowns = [item for item in items if item.__class__.__name__ == "Dropdown"]
    assert {item.id for item in dropdowns} == {"port", "maintenance-action"}
    assert all(item.searchable is False for item in dropdowns)

    ids = [item.id for item in items if isinstance(getattr(item, "id", None), str)]
    assert ids.index("telemetry-status") < ids.index("interval") < ids.index("window")
    assert ids.index("window") < ids.index("monitor-start") < ids.index("sensor-graph")
    assert ids.index("sensor-graph") < ids.index("hid-source") < ids.index("hid-graph")
    assert ids.index("hid-graph") < ids.index("latest-values")


def test_motion_normalization_controls_are_grouped_by_translation_and_rotation(controller):
    app = create_app(controller)

    def components(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                yield from components(child)
        elif hasattr(node, "_prop_names"):
            yield node
            if hasattr(node, "children"):
                yield from components(node.children)

    items = list(components(app.layout))
    setting_names = [
        item.id["name"]
        for item in items
        if isinstance(getattr(item, "id", None), dict) and item.id.get("type") == "setting"
    ]
    assert len(setting_names) == len(set(setting_names)) == len(PARAMETER_TYPES)
    assert set(setting_names) == set(PARAMETER_TYPES)

    tables = [item for item in items if getattr(item, "className", None) == "normalization-table"]
    groups = [item for item in items if getattr(item, "className", None) == "normalization-group"]
    assert [group.children[0].children for group in groups] == ["Translation", "Rotation"]
    assert len(tables) == 2

    table_settings = [
        {
            item.id["name"]
            for item in components(table)
            if isinstance(getattr(item, "id", None), dict)
            and item.id.get("type") == "setting"
        }
        for table in tables
    ]
    assert table_settings == [
        {f"NORMALIZATION_{axis}_{bound}" for axis in "XYZ" for bound in ("MAX", "MIN")},
        {f"NORMALIZATION_R{axis}_{bound}" for axis in "XYZ" for bound in ("MAX", "MIN")},
    ]
    labels = [
        item for item in components(tables)
        if item.__class__.__name__ == "Label"
    ]
    assert len(labels) == 12
    assert all(
        any(getattr(child, "className", None) == "visually-hidden" for child in label.children)
        for label in labels
    )


def test_led_settings_follow_master_and_glow_hierarchy_with_signed_axis_tables(controller):
    app = create_app(controller)

    def components(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                yield from components(child)
        elif hasattr(node, "_prop_names"):
            yield node
            if hasattr(node, "children"):
                yield from components(node.children)

    items = list(components(app.layout))
    led_group = next(
        item for item in items
        if item.__class__.__name__ == "Details"
        and item.className == "settings-group"
        and item.children[0].children == "LED"
    )
    led_items = list(components(led_group))
    sections = [
        item for item in led_items
        if getattr(item, "className", None)
        in ("led-hierarchy-section", "led-hierarchy-section led-motion-glow")
    ]
    assert [section.children[0].children for section in sections] == ["LED output", "Motion Glow"]

    tables = [item for item in led_items if getattr(item, "className", None) == "led-axis-color-table"]
    assert len(tables) == 2
    table_settings = [
        {
            item.id["name"]
            for item in components(table)
            if isinstance(getattr(item, "id", None), dict)
            and item.id.get("type") == "setting"
        }
        for table in tables
    ]
    assert table_settings == [
        {f"LED_INPUT_GLOW_{axis}_{direction}_COLOR" for axis in "XYZ" for direction in ("POS", "NEG")},
        {f"LED_INPUT_GLOW_{axis}_{direction}_COLOR" for axis in ("RX", "RY", "RZ") for direction in ("POS", "NEG")},
    ]


def test_settings_panel_and_groups_are_independently_collapsible(controller):
    app = create_app(controller)

    def components(node):
        if isinstance(node, (list, tuple)):
            for child in node:
                yield from components(child)
        elif hasattr(node, "children"):
            yield node
            yield from components(node.children)

    details = [item for item in components(app.layout) if item.__class__.__name__ == "Details"]
    settings_panel = next(item for item in details if item.id == "settings-panel")
    group_panels = [item for item in details if item.className == "settings-group"]

    assert settings_panel.open is True
    assert len(group_panels) == 3
    assert all(item.open is False for item in group_panels)


def test_connection_panel_collapses_on_connect_and_reopens_on_disconnect(controller):
    app = create_app(controller)
    client = app.server.test_client()
    key = next(name for name in app.callback_map if "connection-panel.open" in name)

    def invoke(status, is_open, previous_status):
        return client.post("/_dash-update-component", json={
            "output": key,
            "outputs": [
                {"id": "connection-panel", "property": "open"},
                {"id": "connection-status-state", "property": "data"},
            ],
            "inputs": [{"id": "connection-status", "property": "children", "value": status}],
            "state": [
                {"id": "connection-panel", "property": "open", "value": is_open},
                {"id": "connection-status-state", "property": "data", "value": previous_status},
            ],
            "changedPropIds": ["connection-status.children"],
        })

    connected = invoke("Connected: fake", True, "Disconnected")
    assert connected.status_code == 200
    assert connected.json["response"]["connection-panel"]["open"] is False

    manually_reopened = invoke("Connected: fake", True, "Connected: fake")
    assert manually_reopened.status_code == 200
    assert "connection-panel" not in manually_reopened.json["response"]

    disconnected = invoke("Disconnected", False, "Connected: fake")
    assert disconnected.status_code == 200
    assert disconnected.json["response"]["connection-panel"]["open"] is True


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


@pytest.mark.parametrize(
    ("seconds", "milliseconds"), [(0.1, 100), (0.2, 200), (2.5, 2500), (10, 10000)]
)
def test_display_refresh_interval_matches_active_polling(controller, seconds, milliseconds):
    controller.call("connect", "fake")
    controller.call("monitor", True, seconds, 1)
    app = create_app(controller)
    client = app.server.test_client()
    key = next(name for name in app.callback_map if "telemetry-status" in name)
    response = client.post("/_dash-update-component", json={
        "output": key,
        "outputs": [
            {"id": "connection-status", "property": "children"},
            {"id": "telemetry-status", "property": "children"},
            {"id": "latest-values", "property": "children"},
            {"id": "sensor-graph", "property": "figure"},
            {"id": "hid-graph", "property": "figure"},
            {"id": "display-tick", "property": "interval"},
            {"id": "disconnect", "property": "disabled"},
            {"id": "disconnect", "property": "style"},
        ],
        "inputs": [
            {"id": "display-tick", "property": "n_intervals", "value": 1},
            {"id": "action-status", "property": "children", "value": "Monitoring started"},
            {"id": "resolved-theme", "property": "data", "value": "light"},
            {"id": "hid-source", "property": "value", "value": "filtered"},
        ],
        "state": [],
        "changedPropIds": ["action-status.children"],
    })
    assert response.status_code == 200
    assert response.json["response"]["display-tick"]["interval"] == milliseconds


def test_action_callback_reports_errors_and_reads_settings(controller):
    app = create_app(controller)
    client = app.server.test_client()
    key = next(name for name in app.callback_map if "action-status" in name)
    meta = app.callback_map[key]
    setting_id = {"type": "setting", "name": "LED_BRIGHTNESS"}
    outputs = [
        {"id": "action-status", "property": "children"},
        {"id": "loaded-settings", "property": "data"},
        [{"id": setting_id, "property": "value"}],
        {"id": "download", "property": "data"},
        {"id": "port", "property": "value"},
    ]

    def invoke(trigger, port=None, loaded=None, value=None):
        inputs = [dict(item, value=1 if item["id"] == trigger else None) for item in meta["inputs"]]
        state_values = [port, None, 1, 5, loaded, [setting_id], [value]]
        state = [dict(item, value=value) for item, value in zip(meta["state"], state_values)]
        return client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs, "inputs": inputs, "state": state,
            "changedPropIds": [f"{trigger}.n_clicks"],
        })

    response = invoke("read-settings")
    assert response.status_code == 200
    assert "Not connected" in response.json["response"]["action-status"]["children"]
    response = invoke("connect", "fake")
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    assert controller._session.commands == ["settings"]
    response = invoke("read-settings")
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    response = invoke("apply-settings", loaded={"LED_BRIGHTNESS": 40}, value=45)
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 45}
    assert controller._session.commands[-2:] == [("apply", {"LED_BRIGHTNESS": 45}), "settings"]
    for trigger in ("calibration-status", "calibration-data"):
        response = invoke(trigger)
        assert response.status_code == 200
        assert json.loads(response.json["response"]["action-status"]["children"]) == {
            "action": "status" if trigger == "calibration-status" else "data"
        }
    assert controller._session.commands[-2:] == [
        ("calibration", "status"), ("calibration", "data")
    ]


def test_color_picker_round_trips_device_rgb24_values(controller):
    controller._session_factory = ColorSession
    controller.call("connect", "fake")
    app = create_app(controller)
    client = app.server.test_client()
    key = next(name for name in app.callback_map if "action-status" in name)
    meta = app.callback_map[key]
    setting_id = {"type": "setting", "name": "LED_RUNNING_COLOR"}
    outputs = [
        {"id": "action-status", "property": "children"},
        {"id": "loaded-settings", "property": "data"},
        [{"id": setting_id, "property": "value"}],
        {"id": "download", "property": "data"},
        {"id": "port", "property": "value"},
    ]

    def invoke(trigger, loaded, value):
        inputs = [dict(item, value=1 if item["id"] == trigger else None) for item in meta["inputs"]]
        state_values = ["fake", None, 1, 5, loaded, [setting_id], [value]]
        state = [dict(item, value=value) for item, value in zip(meta["state"], state_values)]
        return client.post("/_dash-update-component", json={
            "output": key, "outputs": outputs, "inputs": inputs, "state": state,
            "changedPropIds": [f"{trigger}.n_clicks"],
        })

    response = invoke("read-settings", None, "#000000")
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_RUNNING_COLOR": "AABBCC"}
    assert "#AABBCC" in json.dumps(response.json["response"])

    response = invoke("apply-settings", {"LED_RUNNING_COLOR": "AABBCC"}, "#12abEf")
    assert response.status_code == 200
    assert controller._session.commands[-2:] == [
        ("apply", {"LED_RUNNING_COLOR": "12ABEF"}), "settings"
    ]


def test_auto_connect_callback_updates_selected_port(controller, monkeypatch):
    monkeypatch.setattr("cadmouse_gui.controller.list_candidate_ports",
                        lambda: [{"device": "settings", "vid": 123}])
    monkeypatch.setattr("cadmouse_gui.controller.probe_ports",
                        lambda candidates: [{"port": "settings", "status": "match"}])
    app = create_app(controller)
    client = app.server.test_client()
    key = next(name for name in app.callback_map if "action-status" in name)
    meta = app.callback_map[key]
    setting_id = {"type": "setting", "name": "LED_BRIGHTNESS"}
    inputs = [dict(item, value=1 if item["id"] == "confirm-auto-connect" else None)
              for item in meta["inputs"]]
    state = [dict(item, value=value) for item, value in zip(
        meta["state"], [None, None, 1, 5, None, [setting_id], [None]]
    )]
    response = client.post("/_dash-update-component", json={
        "output": key,
        "outputs": [
            {"id": "action-status", "property": "children"},
            {"id": "loaded-settings", "property": "data"},
            [{"id": setting_id, "property": "value"}],
            {"id": "download", "property": "data"},
            {"id": "port", "property": "value"},
        ],
        "inputs": inputs, "state": state, "changedPropIds": ["confirm-auto-connect.submit_n_clicks"],
    })
    assert response.status_code == 200
    assert response.json["response"]["port"]["value"] == "settings"
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    assert controller.snapshot()["port"] == "settings"
    assert controller._session.commands == ["settings"]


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


def test_response_curve_is_listed_right_after_isolation_in_motion_settings():
    motion = [name for name in PARAMETER_TYPES if setting_group(name) == "Motion and filtering"]
    assert motion[motion.index("ISOLATION_POWER") + 1] == "RESPONSE_CURVE_POWER"
