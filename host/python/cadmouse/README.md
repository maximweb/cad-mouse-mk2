# Python CAD Mouse Client

The `cadmouse` package provides a settings CLI and reusable Python library for
the [Settings CLI protocol](../../../protocol/PROTOCOL.md).

## Installation and tests

From the repository root, install the package and its test dependency:

```sh
pip install -e "host/python/cadmouse[dev]"
pytest host/python/cadmouse
```

Installation provides the `cadmouse` command. Alternatively, with `pyserial`
installed, run `python tools/serial_settings.py` from the repository root
without installing the package. `python -m cadmouse` also works when the
package is installed or `host/python/cadmouse/src` is on `PYTHONPATH`.

## CLI

Examples below use the source-tree shim from the repository root; the
installed `cadmouse` command accepts the same arguments.

```sh
python tools/serial_settings.py ports
python tools/serial_settings.py ports --json
python tools/serial_settings.py get --json
python tools/serial_settings.py ports --probe
python tools/serial_settings.py --port /dev/ttyACM0 get
python tools/serial_settings.py get
python tools/serial_settings.py export
python tools/serial_settings.py apply
python tools/serial_settings.py set AXIS_LIMIT 200
python tools/serial_settings.py telemetry sensor
python tools/serial_settings.py telemetry hid
python tools/serial_settings.py maintenance reset-runtime-defaults
python tools/serial_settings.py maintenance factory-reset --confirm
```

`ports` lists serial-port names and available metadata without opening ports.
`ports --probe` lists USB serial ports reporting a VID and asks `[y/N]` before
sending `IDENTIFY`; `--yes` skips the prompt, and `--all` includes non-USB
ports. Probing can affect unrelated devices. Results include per-port status
such as `busy`, `error`, `timeout`, or `mismatch`. An explicitly selected port
must answer `IDENTIFY`. Automatic connection without `--port` currently relies
on fixed USB identity information and a `HELLO` handshake.

By default the CLI prints human-readable text. Commands accept `--json`
before or after the subcommand and print a JSON document on stdout:
`{"ok": true, "data": ...}` on success or
`{"ok": false, "error": {"code": ..., "message": ...}}` on failure, with a
non-zero exit code. Warnings go to stderr.

`export` writes a complete named-key JSON snapshot to the per-user settings
path unless an explicit path is supplied. `apply` accepts a partial JSON
object; omitted settings remain unchanged, unknown keys are reported and
ignored, and known values and cross-setting constraints are validated before
the first write. Default paths are:

- macOS: `~/Library/Application Support/CAD Mouse MK2/settings.json`
- Windows: `%APPDATA%\CAD Mouse MK2\settings.json`
- Linux: `${XDG_CONFIG_HOME:-~/.config}/cad-mouse-mk2/settings.json`

`maintenance clear-calibration`, `maintenance format-keep-settings`, and
`maintenance factory-reset` require `--confirm`; runtime defaults do not.
Commands report whether LittleFS, calibration, and settings were changed or
persisted.

## Python library

Import `cadmouse` from an installed package or its source directory. Library
functions return data and raise exceptions rather than printing; `DeviceSession`
supports a persistent connection for repeated requests.

For a local settings and telemetry interface, see the
[dashboard README](../cadmouse-gui/README.md).
