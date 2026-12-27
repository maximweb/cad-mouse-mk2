import importlib.util
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest


_SCRIPT = Path(__file__).resolve().parents[4] / "tools" / "pio_port.py"
_SPEC = importlib.util.spec_from_file_location("pio_port", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
pio_port = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(pio_port)


class FakeEnvironment:
    def __init__(self, upload_port=""):
        self.upload_port = upload_port
        self.replacements = {}
        self.pre_actions = {}

    def subst(self, value):
        assert value == "$UPLOAD_PORT"
        return self.upload_port

    def Replace(self, **values):
        self.replacements.update(values)

    def VerboseAction(self, action, message):
        return action

    def AddPreAction(self, target, action):
        self.pre_actions[target] = action


def test_explicit_upload_port_skips_detection():
    env = FakeEnvironment("/dev/cu.explicit")
    detect = MagicMock()

    result = pio_port.configure_upload_port(env, detect)

    assert result == "/dev/cu.explicit"
    detect.assert_not_called()
    assert env.replacements == {}


def test_automatic_upload_port_uses_detected_primary_port():
    env = FakeEnvironment()
    detect = MagicMock(return_value=("/dev/cu.primary", "/dev/cu.settings"))

    result = pio_port.configure_upload_port(env, detect)

    assert result == "/dev/cu.primary"
    assert env.replacements == {"UPLOAD_PORT": "/dev/cu.primary"}


def test_hook_selects_port_when_upload_action_runs():
    env = FakeEnvironment()
    detect = MagicMock(return_value=("/dev/cu.primary", "/dev/cu.settings"))
    pio_port.register_upload_hook(env, detect)

    assert set(env.pre_actions) == {"upload"}
    env.pre_actions["upload"](source=None, target=None, env=env)

    assert env.replacements == {"UPLOAD_PORT": "/dev/cu.primary"}


@pytest.mark.parametrize("error", [RuntimeError("no device"), OSError("gone"), SystemExit("no pyserial")])
def test_failed_detection_leaves_port_choice_to_platformio(error):
    env = FakeEnvironment()

    assert pio_port.configure_upload_port(env, MagicMock(side_effect=error)) is None
    assert env.replacements == {}


def test_discovery_imports_after_scons_restored_the_path(monkeypatch):
    # Forget the already imported library and every path leading to it.
    for name in [name for name in sys.modules if name.split(".")[0] == "cadmouse"]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "path", [entry for entry in sys.path if not (Path(entry) / "cadmouse").is_dir()])
    monkeypatch.setattr(sys, "meta_path", [finder for finder in sys.meta_path if "editable" not in repr(finder).lower()])
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: [])

    with pytest.raises(RuntimeError, match="found 0 candidate pairs"):
        pio_port.identify_ports()
