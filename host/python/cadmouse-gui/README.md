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

## Extended capture

The **Extended capture** section records every filter sample over HID into a CSV file with a JSON
description next to it. Start and stop it with the buttons; a time limit is optional. The device
reboots into capture mode and back, so the pointer does not work meanwhile, and a vendor driver that
holds the device must be off. The settings port is released during the recording and reconnected
afterwards. Plots show the last five seconds, about four times a second. Reading and writing run in a separate
process, so drawing them does not affect the file.
The pose panel shows translation in mm on the left and rotation in degrees on the right, dotted;
the CSV file keeps rotation in radians.
A recording grows by roughly 17 MB per minute. Stop the recording before stopping the server.

## Find your limits

The **Find your limits** section runs the same guided search as `cadmouse limits`: it shows one move
at a time, with **Redo** and **Skip** buttons (or the `r` and `s` keys), and **Finish** after the
last one. It then lists the suggested limits next to your current ones. **Apply limits** writes them
and saves the previous settings next to the session; it needs a connected device. Sessions are the
same files the command line uses, so **Show suggestion** also opens one recorded there.

## Try isolation and response curve

The **Try isolation and response curve** section is the dashboard form of `cadmouse try`: a cube
follows the knob while two sliders change the powers. The device filters with the tried values in
memory only, so nothing is saved until **Save to device**, which is enabled after **Stop** and keeps
a backup of the previous settings. **Compare with device** (key `c`) switches to the saved values and
**Recentre** (space) resets the cube. It needs firmware with `TRY_PARAMETER`.

## Use

Choose a theme with the Auto, Light, or Dark icon button in the top-right;
hover or focus an icon to see its label. Auto follows the browser's
light/dark preference. RGB LED settings use the native color picker; settings
files and the device protocol continue to use six-digit `RRGGBB` values.

1. Select **Refresh ports**, choose the settings CDC port, and connect.
   Listing does not open ports. Alternatively, **Auto-connect** identifies the device
   by its `Settings CLI` interface name (or by one handshake with a single two-port
   device) and connects right away. Only if that fails does it ask for confirmation,
   probe all USB serial ports, and connect if exactly one compatible port responds. If none or multiple respond, or the probe does not
   finish, select a port manually. **Probe USB ports** lists results without
   connecting. Both probes can reset or otherwise affect unrelated devices;
   disconnect first. Nonresponsive or busy ports cannot be identified, and
   ports without USB metadata can still be selected manually. The connection
   panel collapses after connecting; click its summary to reopen it.
   The Disconnect button is shown only while connected, and recent action
   results appear beside the connection controls.
2. Connecting manually or with **Auto-connect** reads all runtime settings
   once and fills the form. Use **Read settings** to refresh them later. Runtime
   settings and their LED, motion/filtering, and power groups can be collapsed
   independently. LED settings follow the master-output and Motion Glow
   hierarchy, with single-color and 12-axis-color modes. The signed-axis
   palette uses Translation and Rotation tables with positive/negative columns.
   Setting labels are descriptive; hover or click the `?` beside a setting to
   see its brief description and exact `GET_PARAMETER` / `SET_PARAMETER`
   commands. Edit the desired fields and choose **Apply changes**. Per-axis
   normalization bounds are arranged in Translation and Rotation tables, with
   one row per axis and positive/negative columns.
   Boolean settings use Off/On segmented controls. Current dropdowns omit the
   search field; it can be enabled again if a future list becomes large.
   The device persists successful changes. A failed multi-setting write can be
   partially applied; the error identifies completed writes and the uncertain
   setting. Read settings again before retrying.
3. Use calibration status/data or the confirmed calibration and maintenance
   actions as needed. Settings JSON can be downloaded or loaded into the form;
   loading does not write until Apply is pressed.
4. Start monitoring and choose the polling interval (0.1–10 seconds, up to
   10 polls per second) and rolling window (1–60 minutes; default 1 minute).
   Each poll requests sensor and HID snapshots sequentially. Stop monitoring
   explicitly when no longer needed.

Raw sensor and filtered/HID plots show polled snapshots, not a sensor stream.
The sensor values are in mT, with a separate subplot for each sensor.
The readings and plots refresh at the selected polling interval while monitoring
is active; actual timing depends on serial response and browser rendering.
The filtered/HID plot has a single vertical axis and an external toggle to show
either the filtered axes or the last queued HID axes. Its legend uses concise
axis names on an opaque background. It sits inside the plot area with its top
and left borders aligned to the plot frame. The time axis uses consistent
time-only labels, including before the first sample; all three sensor subplots
remain visible while waiting for monitoring data. Polling controls are above
the plots, side by side on wide screens and stacked on narrow screens. Tabular
sensor, filtered, and HID readings follow the plots.
The last queued HID report is not proof of host receipt. `hid_valid=0` means
no HID report has been queued and HID axes are not plotted. The current state,
sensor status, and ages are shown with each last poll; ages are as reported at
that time and can be stale during sleep, calibration, or sensor errors.
Plot hover details show each sample's reported age and state. Errors and
`NO_DATA` are displayed rather than replaced with zeroes; missing samples
break plot lines.

An explicit port connection uses `IDENTIFY` and needs firmware that supports
it. Automatic client discovery still depends on USB identity and is not used
by the dashboard's explicit-port connection.
