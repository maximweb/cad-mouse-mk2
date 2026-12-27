# CAD Mouse dashboard

A local development dashboard using the Python `cadmouse` library. It connects
to the secondary Settings CLI CDC interface; it does not launch the CLI.

## Install and run

From the repository root, in a Python environment:

```sh
python -m pip install -e host/python/cadmouse -e "host/python/cadmouse-gui[dev]"
cadmouse-gui
```

Open <http://127.0.0.1:8050>. Stop the server with Ctrl+C; closing a browser
tab does not stop monitoring or release the serial port. Run tests with:

```sh
pytest host/python/cadmouse host/python/cadmouse-gui
```

The development server binds only to localhost. It has no authentication and
is not designed for remote access or multi-user deployment. A single server
process owns one device session shared by its browser tabs; do not run multiple
workers against the same port.

## Pages

The header shows the connection and, while the device is in capture mode, what is running and a
**Stop** button. Buttons that cannot work right now are greyed out with the reason next to them.
Each section reports the outcome of its own buttons, and the **(?)** beside a title or setting names
the protocol and `cadmouse` commands behind it. **Activity** at the bottom lists the last 50 commands
and replies; monitoring requests are hidden unless **Show polling** is ticked. The theme control in
the header switches between following the system, light and dark.

### Overview

The connected device and a short picture of all its settings, with a way to the other pages.

### Device

**Auto-connect** identifies the device by its `Settings CLI` interface name (or by one handshake with
a single two-port device) and connects right away. Only if that fails does it ask for confirmation,
probe all USB serial ports, and connect if exactly one compatible port responds. Otherwise select a
port and **Connect**. **Refresh ports** lists ports without opening them; **Probe USB ports** lists
which of them respond. Both probes can reset or otherwise affect unrelated devices.

The page also reads and starts the calibration. Calibration data is shown with units, rotation offsets
in degrees; the protocol and the command line report them in radians. The maintenance actions in the **Danger zone** ask
first and name what they erase.

### Settings

Connecting reads all settings into the form; **Reload from device** reads them again. Groups are
LED, power, limits, filter and feel. Changed settings are marked, and a bar offers **Apply to
device** or **Discard**. Colors use the native picker; files and the protocol keep six-digit
`RRGGBB` values. The sleep timeout is entered in seconds; files and the protocol keep milliseconds.
Settings JSON can be downloaded or loaded into the form; loading writes nothing
until you apply. A failed multi-setting write can be partially applied: the error names the completed
writes and the uncertain setting, so reload before retrying.

### Monitor

**Live snapshots** polls sensor and HID values at 0.1–10 second intervals over a rolling window of
1–60 minutes. These are snapshots, not a stream. The last queued HID report is not proof of host
receipt, and `hid_valid=0` means none has been queued, so HID axes are not plotted. Missing samples
break the lines rather than showing zeroes. Exact readings, ages and states are under **Latest
values** and in the hover details.

**Extended recording** records every filter sample over HID into a CSV file with a JSON description
next to it. A bare file name is placed in `~/cadmouse-recordings`; a time limit is optional. The
device reboots into capture mode and back, so the pointer does not work meanwhile, and a vendor
driver that holds the device must be off. The settings port is released during the recording and
reconnected afterwards. The header has **Auto-connect** or **Disconnect** on every page.
The pose axes span the largest normalization limits of the device and grow together beyond them.
**Delete last recording** removes the file and its
description after asking. Plots show the last five seconds; reading and writing run in a separate
process, so drawing them does not affect the file. The pose panel shows translation in mm on the left
and rotation in degrees on the right, dotted; the CSV file keeps rotation in radians. A recording
grows by roughly 17 MB per minute. Stop it before stopping the server.

### Tune

**Find your limits** runs the same guided search as `cadmouse limits`: it shows one move at a time,
with a cube performing it, **Redo** and **Skip** buttons (or the `r` and `s` keys), and **Finish**
after the last one. It then lists the suggested limits next to your current ones. **Apply limits**
writes them and saves the previous settings next to the session; it needs a connected device.
Sessions are the same files the command line uses, so one recorded there can be opened from the
recent list or by its path.

**Try isolation and response curve** is the dashboard form of `cadmouse try`: a cube follows the knob
while two sliders change the powers. The device filters with the tried values in memory only, so
nothing is saved until **Save to device**, which is enabled after **Stop** and keeps a backup of the
previous settings. **Compare with device** (key `c`) switches to the saved values and **Recentre**
(space) resets the cube. It needs firmware with `TRY_PARAMETER`.

An explicit port connection uses `IDENTIFY` and needs firmware that supports
it. Automatic client discovery still depends on USB identity and is not used
by the dashboard's explicit-port connection.
