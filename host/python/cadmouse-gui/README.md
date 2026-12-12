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

## Use

1. Select **Refresh ports**, choose the settings CDC port, and connect.
   Listing does not open ports. Alternatively, **Auto-connect** asks for
   confirmation, probes USB serial ports, and connects if exactly one
   compatible port responds. If none or multiple respond, or the probe does not
   finish, select a port manually. **Probe USB ports** lists results without
   connecting. Both probes can reset or otherwise affect unrelated devices;
   disconnect first. Nonresponsive or busy ports cannot be identified, and
   ports without USB metadata can still be selected manually.
2. Read settings, edit the desired fields, and choose **Apply changes**.
   The device persists successful changes. A failed multi-setting write can be
   partially applied; the error identifies completed writes and the uncertain
   setting. Read settings again before retrying.
3. Use calibration status/data or the confirmed calibration and maintenance
   actions as needed. Settings JSON can be downloaded or loaded into the form;
   loading does not write until Apply is pressed.
4. Start monitoring and choose the polling interval (0.2–10 seconds) and rolling
   window (1–60 minutes; default 1 minute). Stop monitoring explicitly when no
   longer needed.

Raw sensor and filtered/HID plots show polled snapshots, not a sensor stream.
The sensor values are in mT, with a separate subplot for each sensor.
The readings and plots refresh at the selected polling interval while monitoring
is active; actual timing depends on serial response and browser rendering.
Filtered axes and last queued HID axes use separate vertical scales. HID traces
are hidden by default; click their legend entries to show them. Both sets remain
visible in the live values.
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
