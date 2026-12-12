import json
import threading

from plotly.utils import PlotlyJSONEncoder
import pytest
from werkzeug.serving import WSGIRequestHandler

from cadmouse.transport import ProtocolError
from cadmouse_gui.app import DashboardRequestHandler, create_app, graph, live_values
from cadmouse_gui.controller import DeviceController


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
    figure = graph(history, "hid")
    assert [trace.name for trace in figure.data] == ["filtered_x"]
    assert list(figure.data[0].y) == [0.5]
    assert figure.data[0].yaxis == "y"


def test_filtered_axes_are_plotted_by_default_and_hid_axes_are_available_in_legend():
    history = [(1, {"time": "one", "values": {
        "filtered_x": "0.5", "filtered_rx": "0.2",
        "hid_valid": "1", "hid_x": "100", "hid_rx": "40",
    }})]
    figure = graph(history, "hid")
    assert [(trace.name, trace.visible) for trace in figure.data] == [
        ("filtered_x", True), ("filtered_rx", True),
        ("hid_x", "legendonly"), ("hid_rx", "legendonly"),
    ]


def test_missing_samples_break_plot_lines():
    history = [
        (1, {"time": "one", "values": {"hid_valid": "1", "hid_x": "5"}}),
        (2, {"time": "two", "values": {"hid_valid": "0"}}),
        (3, {"time": "three", "values": {"hid_valid": "1", "hid_x": "7"}}),
    ]
    figure = graph(history, "hid")
    assert list(figure.data[0].y) == [5, None, 7]
    assert figure.data[0].yaxis == "y2"
    assert figure.data[0].connectgaps is False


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
    assert controller.snapshot()["port"] is None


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


@pytest.mark.parametrize(("seconds", "milliseconds"), [(0.2, 200), (2.5, 2500), (10, 10000)])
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
        ],
        "inputs": [
            {"id": "display-tick", "property": "n_intervals", "value": 1},
            {"id": "action-status", "property": "children", "value": "Monitoring started"},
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
    assert invoke("connect", "fake").status_code == 200
    response = invoke("read-settings")
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 40}
    response = invoke("apply-settings", loaded={"LED_BRIGHTNESS": 40}, value=45)
    assert response.status_code == 200
    assert response.json["response"]["loaded-settings"]["data"] == {"LED_BRIGHTNESS": 45}
    assert controller._session.commands[-2:] == [("apply", {"LED_BRIGHTNESS": 45}), "settings"]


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
    assert controller.snapshot()["port"] == "settings"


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
