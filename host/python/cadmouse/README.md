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

## Recording the capture stream

Needs the extra dependency: `python -m pip install -e "host/python/cadmouse[capture]"`.

```sh
cadmouse capture record --out run.csv              # until Ctrl+C
cadmouse capture record --seconds 60 --out run.csv
```

Missing folders in the `--out` path are created. Next to `run.csv` it writes `run.json` with the time, the settings and calibration read before the
capture, and the summary.

The command reboots the device into capture mode, records the HID stream, and reboots it back.
The device does not move the pointer or report buttons while recording. The summary shows the
frame rate, timing, lost frames and how the recording ended (`silence` means the stream stopped).
A program that holds the HID device exclusively, such as a vendor driver, may prevent recording.

## Finding your limits

The twelve `NORMALIZATION_*` limits say how far you move the knob for full output in each
direction. A guided session measures that (needs the `capture` extra, as above):

```sh
cadmouse limits record                 # about 36 moves, then shows the suggestion
cadmouse limits suggest session.csv    # recompute from a saved session, no device needed
cadmouse limits apply session.csv      # back up the settings, then write the limits
```

`record` shows one move at a time. Start from rest, hold for about a second and let go; go only as
far as you would for full speed, and never force the twist or the lift, or the 3D-printed spring may
break. Press `r` to redo the previous move or `s` to skip one; no Enter needed. The pointer does not move
during the session. `--rounds N` repeats every move more often (default and minimum 3).

The suggestion is 90 % of the typical held deflection over the repetitions. A move whose repetitions
differ by more than 30 % is asked again. A rotation whose two directions differ by 15 % or less gets
one value for both. In a terminal, `record` and `suggest` offer to apply the result; writing always
asks first and saves your previous settings next to the session.

## Trying settings

```sh
cadmouse try
```

Shows a cube (a triangle on its front, a cross on its top, a circle on its bottom; top yellow, front cyan) that follows the knob, with a bar per axis, and changes the isolation and response
curve powers while you move (needs the `capture` extra and matching firmware). The device filters
with the tried values in memory only, so nothing is saved and the pointer does not move; leaving the
view reboots the device, which discards them. The knob moves the cube the way CAD programs read it,
as a speed; `m` switches to showing the output as a position, `5`/`6` change the speed and space
recentres the cube. A side of the frame lights up,
and `STOP` appears next to the bar, while you push against the edge of the space. `1`/`2` change the isolation,
`3`/`4` the response curve, `c` compares with the device's values, `r` resets and `q` quits, after
which it offers to write what you chose. The window needs 80 x 24 characters and a font with braille
characters.

## Ports and discovery

`ports` lists serial-port names and available metadata without opening ports,
including the USB interface name (`iInterface`). pyserial supplies it on Linux;
on macOS it is read with `ioreg`, and on Windows with PowerShell. The `ROLE`
column (`role` in JSON) marks the `settings` port named `Settings CLI` and the
`upload` port of the same device; it stays empty when no port has that name.

Log messages go to stderr with a timestamp, colored on a terminal (`NO_COLOR`
turns colors off). Only warnings are shown by default, such as a busy port or the
`HELLO` fallback. `-v`/`--verbose` lowers the level to debug, which explains how
the device was found and shows the protocol traffic.

The library only emits standard `logging` records under the `cadmouse` logger;
applications configure their own handlers.
`ports --probe` lists USB serial ports reporting a VID and asks `[y/N]` before
sending `IDENTIFY`; `--yes` skips the prompt, and `--all` includes non-USB
ports. Probing can affect unrelated devices. Results include per-port status
such as `busy`, `error`, `timeout`, or `mismatch`. An explicitly selected port
must answer `IDENTIFY`. Automatic connection without `--port` currently relies
on a USB device exposing a paired CDC interface. It uses the `Settings CLI`
interface name when available; otherwise, it sends `HELLO` within a unique USB
CDC pair (only to the higher-numbered interface where the numbers are known).
Ambiguous matches require an explicit port.

PlatformIO uploads use the same discovery when no upload port is configured. If
it cannot identify the device, PlatformIO's own port detection takes over.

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

## Updating firmware with saved settings

Firmware, the Python CLI/library, and the dashboard are updated in lockstep.
Incompatible saved-settings formats are not automatically migrated. When
changing firmware or the runtime-settings format, preserve and reapply settings
manually:

1. Before updating a device that already has persistent settings, export them:

   ```sh
   cadmouse export settings-before-update.json
   ```

2. Update the firmware, CLI, and dashboard. Then create a settings record using
   the new defaults and export a template in the current JSON format:

   ```sh
   cadmouse maintenance reset-runtime-defaults
   cadmouse export settings-template.json
   ```

3. Copy the desired values from the backup into the new template, then apply it:

   ```sh
   cadmouse apply settings-template.json
   ```

For firmware from before runtime settings were persisted, first copy any desired
values from `firmware/include/config.h` manually. After updating, follow steps
2–3 to transfer those values into a current-format settings file.

`reset-runtime-defaults` preserves calibration. Do not use `factory-reset` for
a settings-format update unless you also intend to erase calibration.

## Python library

Import `cadmouse` from an installed package or its source directory. Library
functions return data and raise exceptions rather than printing; `DeviceSession`
supports a persistent connection for repeated requests.

For a local settings and telemetry interface, see the
[dashboard README](../cadmouse-gui/README.md).
