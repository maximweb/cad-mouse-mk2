# CAD Mouse MK2 - Alternative Firmware

This is an alternative implementation for the awesome CAD Mouse MK2
([Code](https://github.com/sb-ocr/cad-mouse-mk2), [YouTube Video](https://youtu.be/62xlzGs8LXA), [Instructables](https://www.instructables.com/CAD-Mouse-MK2-a-6DoF-Space-Mouse-Using-Magnets), [preassembled PCB](https://ocrlab.myshopify.com/products/sensor-board-cad-mouse-mk2))

*I am not affiliated with the original author in any kind.*

I opted for a reimplementation rather than a fork because I wanted to learn how it works. Yet, several features closely follow the original implementation.

## Hardware

I chose a (pin compatible) SeeedStudio XIAO RP2350 instead of the original RP2040 because the former has

- generally more processing power
- hardware accelerated floating point capabilities

The PCB is a preassembled one I bought. Only hickup was a broken LED.
Hence my config.h contains setting for 7 instead of original 8 LEDs.

## PlatformIO Environments

The project now provides two PlatformIO environments:

- `RP2040`
- `RP2350`

`RP2350` is currently the default environment in `platformio.ini`.

## Performance Status

- **RP2040 (after recent performance improvements):**
  - Filter runtime is roughly **6.6 ms** on average.
  - HID report interval is set to **7 ms**, which corresponds to about **142.9 Hz**.
- **RP2350 (before recent performance improvements):**
  - HID report interval was set to **4 ms** (**250 Hz**), with a noted Core1 roundtrip time of about **2 ms** (from `config.h` comment).
  - Post-improvement numbers on RP2350 are not measured yet.

## Features

### Concept

The core idea was to improve the sensor processing / motion engine with

- a physics based dipole model
- in combination with an extended Kalman filter
- using dual-core capabilities of the MCU for the filtering

#### Dipole Physics Model

- The physics model represents each magnet by a dipole equation at the center of each magnet.
- The Hall-sensors are assumed to be in an equilateral triangle in a x-y-plane.
- The magnets are assumed to be in an equilateral triangle
  - in a x-y-plane above the sensors in neutral position
  - fixed to each other but transalted or rotated around the springs center
- [An external test recording raw readings at various known fixed positions revealed that a single dipole per magnet is sufficient to predict raw readings](https://github.com/sb-ocr/cad-mouse-mk2/issues/19#issuecomment-4987111997)

#### Kalman Filter and Postprocessing

- The sensor data are read in main loop and sent to Core1 for filtering
- an Extended Kalman filter based on the physics model then filter and predicts smooth x,y,z,rx,ry,rz state, as well as their (angular) velocities vx,vy,vz,vrx,vry,vrz
- Postprocessing does
  - normalize the translation (mm) and rotation (deg / rad) to [-1,1]; translation limits are runtime-adjustable over the settings CDC interface
  - translation and rotation vectors are independently deadzones by calculating their vector magnitude, so we don't have any jitter in neutral position
  - to isolate movements, the combined state vector is cubed and renomarlized to pronounce movements of a dominant axis

### Calibration

Calibration is done in firmware by

- collecting and averaging sensor data
- fitting each magnets dipole magnetic moment via the dipole physics engine to best represent the Hall sensor magnetic field data
- fitting tiny x,y,z,rx,ry,rz offsets due to slight assembly inacuracies also using the dipole physics engine
- persisting the calibration results to file with LittleFS

Calibration is stored as a 42-byte versioned record: `CAL` magic, version, 36-byte payload of
nine little-endian FLOAT32 values, and CRC-8 checksum. The previous raw 36-byte struct format is
incompatible and causes fresh calibration; it is not converted. `CLEAR_CALIBRATION CONFIRM`
removes the file and resets calibration samples, active dipole values, and calibration status.

Runtime settings are stored separately from calibration data in the same LittleFS partition.
The firmware mounts LittleFS without automatic formatting. If mounting fails, calibration
cannot be loaded or saved, and runtime settings use `config.h` defaults without persistence.
For a new or intentionally erased partition, initialize it explicitly with
`FilesystemManager::format()`; this erases all files in the LittleFS partition. Normal startup
never formats the filesystem. The partition size is configured in `platformio.ini`.

Initial start triggers calibration and attempts to store it to LittleFS. Consecutive calibrations can be manually triggered by long press of both buttons simultaneously.

### CDC Command Protocol

The secondary USB CDC interface accepts newline-terminated ASCII commands. The protocol uses
named commands and named runtime keys, with no numeric command, parameter, or status IDs.
The primary `Serial` CDC interface is reserved for firmware logs and PlatformIO monitoring; the
secondary interface advertises itself as `Settings CLI` and accepts the commands below. Both CDC
ports share the USB product name, so the host helper identifies `Settings CLI` with a read-only
`HELLO` handshake and selects the other port for PlatformIO upload.

| Request                                             | Response example                                                                                                                 |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `HELLO`                                             | `OK PROTOCOL_VERSION=1`                                                                                                          |
| `GET_SETTINGS`                                      | `OK LED_BRIGHTNESS=40 LED_USE_INPUT_GLOW_EFFECT=1 LED_MASTER_ENABLED=1 LED_STATUS_DIM_BRIGHTNESS=8 LED_RUNNING_COLOR=FFFFFF ...` |
| `GET_PARAMETER LED_BRIGHTNESS`                      | `OK LED_BRIGHTNESS=40`                                                                                                           |
| `SET_PARAMETER LED_BRIGHTNESS=40`                   | `OK LED_BRIGHTNESS=40`                                                                                                           |
| `GET_PARAMETER LED_INPUT_GLOW_COLOR`                | `OK LED_INPUT_GLOW_COLOR=00FFFF`                                                                                                 |
| `SET_PARAMETER LED_RUNNING_COLOR=FFFFFF`            | `OK LED_RUNNING_COLOR=FFFFFF`                                                                                                    |
| `GET_PARAMETER NORMALIZATION_X_MAX`                 | `OK NORMALIZATION_X_MAX=1.700000`                                                                                                |
| `SET_PARAMETER NORMALIZATION_X_MAX=2.75`            | `OK NORMALIZATION_X_MAX=2.750000`                                                                                                |
| `GET_PARAMETER NORMALIZATION_RX_MAX`                | `OK NORMALIZATION_RX_MAX=6.500000`                                                                                               |
| `SET_PARAMETER DEADZONE_TRANSLATION_THRESHOLD=0.1`  | `OK DEADZONE_TRANSLATION_THRESHOLD=0.100000`                                                                                     |
| `GET_PARAMETER ISOLATION_POWER`                     | `OK ISOLATION_POWER=3.000000`                                                                                                    |
| `GET_PARAMETER EKF_PROCESS_NOISE_STD`               | `OK EKF_PROCESS_NOISE_STD=1.000000`                                                                                              |
| `GET_PARAMETER RUNNING_STATE_INACTIVITY_TIMEOUT_MS` | `OK RUNNING_STATE_INACTIVITY_TIMEOUT_MS=60000`                                                                                   |
| `SET_PARAMETER AXIS_LIMIT=200`                      | `OK AXIS_LIMIT=200`                                                                                                              |
| `START_CALIBRATION`                                 | `OK state=CALIBRATE_COLLECT` or `ERR REJECTED`                                                                                   |
| `GET_CALIBRATION_STATUS`                            | `OK state=RUNNING load_state=FROM_FILE samples=0 target_samples=100`                                                             |
| `GET_CALIBRATION_DATA`                              | Named `moment_1..3` and `offset_x/y/z/rx/ry/rz` key-value pairs                                                                  |
| `GET_SENSOR_DATA`                                   | Latest complete sensor sample, last read status, ages, and current state                                                         |
| `GET_HID_DATA`                                      | Latest filtered axes and last queued HID axes, their ages, and current state                                                     |
| `RESET_RUNTIME_DEFAULTS`                            | Resets and synchronously saves runtime defaults without changing calibration                                                     |
| `FORMAT_KEEP_SETTINGS CONFIRM`                      | Formats LittleFS, clears calibration, and restores the runtime snapshot                                                          |
| `FACTORY_RESET CONFIRM`                             | Formats LittleFS and synchronously saves runtime defaults and calibration defaults                                               |

Failures use `ERR <CODE> [key=value]`, e.g. `ERR UNKNOWN_KEY` or `ERR INVALID_VALUE
LED_BRIGHTNESS=999`. Runtime types come from the key: booleans are canonical `0`/`1`, unsigned
integers are decimal, floats use a locale-independent decimal point, and `RGB24` values use six
hexadecimal digits `RRGGBB`. Each key is validated before application. Successful setting changes
are synchronously persisted in the versioned, checksummed LittleFS record; `ERR APPLIED_NOT_SAVED`
means the value changed in RAM but could not be persisted. `GET_SETTINGS` is a named snapshot, not
a numeric legacy protocol. The CDC text format is independent of the binary LittleFS format.
Glow brightness must satisfy `LED_INPUT_GLOW_MIN_BRIGHTNESS <= LED_BRIGHTNESS <= LED_INPUT_GLOW_MAX_BRIGHTNESS`; invalid changes are rejected without applying or saving them.
Translation limits accept `0.1..100.0` mm; rotation limits accept `0.1..180.0` degrees. Deadzone
thresholds accept `0..0.95`, isolation power accepts `0.5`, `1`, `2`, or `3`, and both EKF noise
standard deviations accept values in `(0, 100]`. The v8 LittleFS record stores the full motion
configuration in 95 bytes (89-byte payload); older versions remain incompatible and are
preserved without conversion or overwrite. `RUNNING_STATE_INACTIVITY_TIMEOUT_MS` accepts
`0..3600000` ms, where zero disables inactivity sleep. `AXIS_LIMIT` accepts `1..350` and clamps
the HID report values while the descriptor remains fixed at `[-350, +350]`.

The diagnostic snapshots are read-only and do not initiate sensor reads or wake the device.
`GET_SENSOR_DATA` returns the last complete nine-value sample submitted for filtering, in mT,
as `s1_x`, `s1_y`, `s1_z` through `s3_z`. `sample_age_ms` is the age of that sample;
`sensor_status` is the latest running-state read's failure bitmask (bits 0, 1, and 2 correspond
to sensors 1, 2, and 3), and `read_age_ms` is its age. A failed read does not replace the
last complete sample.

`GET_HID_DATA` returns the latest normalized, deadzoned and isolated axes as `filtered_x`
through `filtered_rz`, before HID scaling and axis inversion. `filtered_age_ms` is their age.
When `hid_valid=1`, `hid_x` through `hid_rz` are the last axes successfully queued to USB,
with `hid_age_ms` indicating their age; this does not guarantee receipt by the host. The
filtered and HID snapshots can represent different updates. `hid_valid=0` means no axis
report has been queued yet, and HID axes and age are omitted.

Both responses include the current `state`. Snapshots are updated during normal running and
may be stale during calibration, sleep, or sensor errors; use their ages and state accordingly.
If the requested sample has never been recorded, the command returns `ERR NO_DATA state=...`;
for sensor data, a recorded failed read also includes `sensor_status` and `read_age_ms`.

Destructive calibration/filesystem commands require the exact `CONFIRM` argument. Maintenance
commands are rejected with `BUSY` outside the running states. Format/reset errors include the
filesystem, calibration, and settings state so a partial operation is visible; `settings=ram_only`
means the requested runtime values are active but could not be persisted.

#### Host Tools (macOS, Windows, Linux)

Install `pyserial` in the Python environment used for the tools:

```sh
python -m pip install pyserial
```

From the repository root, discover the primary CDC port or upload without writing a machine-specific
port into `platformio.ini`:

```sh
python tools/pio_port.py
python tools/pio_port.py --run -e RP2350 -t upload
```

The selector matches the device USB VID/PID and serial number, then probes the two interfaces to
identify the Settings CLI. It prints a clear error if there is not exactly one device or the
interfaces cannot be identified; pass `--serial-number` when multiple devices are connected, or
`--port` to provide the primary port explicitly. macOS commonly names ports `/dev/cu.usbmodem*`,
Windows uses `COM*`, and Linux commonly uses `/dev/ttyACM*`; the helper avoids depending on those
OS-specific patterns. Firmware logs are available on the printed primary port, and settings
commands discover the secondary port independently.

Host settings examples:

```sh
python tools/serial_settings.py get
python tools/serial_settings.py export
python tools/serial_settings.py apply
python tools/serial_settings.py set AXIS_LIMIT 200
python tools/serial_settings.py telemetry sensor
python tools/serial_settings.py telemetry hid
python tools/serial_settings.py maintenance reset-runtime-defaults
python tools/serial_settings.py maintenance factory-reset --confirm
```

`export` writes a complete named-key JSON snapshot to the per-user settings path unless an explicit
path is supplied. `apply` accepts a partial JSON object at that path or an explicit path; omitted
settings remain unchanged, unknown keys are reported and ignored, and all known values plus
cross-setting constraints are validated before the first write. The default paths are
`~/Library/Application Support/CAD Mouse MK2/settings.json` on macOS,
`%APPDATA%\CAD Mouse MK2\settings.json` on Windows, and
`${XDG_CONFIG_HOME:-~/.config}/cad-mouse-mk2/settings.json` on Linux. An explicit path is useful
for backups and sharing a partial configuration.
`maintenance clear-calibration`, `maintenance format-keep-settings`, and `maintenance factory-reset`
require `--confirm`; runtime defaults do not. Commands report whether LittleFS, calibration, and
settings were changed or persisted.

`LED_MASTER_ENABLED` is also controlled by HID Output Report 4, using one byte with value `0` or
`1`. CDC and HID update the same persisted runtime setting. When disabled, permanent running colors
and input glow are suppressed; status indications and temporary animations use
`LED_STATUS_DIM_BRIGHTNESS`.

### LED Color Codes

All firmware LED colors use `0xRRGGBB` values from `firmware/include/config.h`.
Permanent effects describe the current state and remain active until another
state changes them. Queued animations are one-time event notifications and
restore the relevant permanent effect afterwards.

#### Permanent Colors and Effects

| Constant                                | Hex code   | Color  | Effect                     | Meaning                              |
| --------------------------------------- | ---------- | ------ | -------------------------- | ------------------------------------ |
| `LED_BOOT_COLOR`                        | `0xFFFF00` | Yellow | Solid                      | Boot state                           |
| `LED_ERROR_COLOR`                       | `0xFF0000` | Red    | Full spinner               | Sensor error                         |
| `LED_CALIBRATION_COLOR`                 | `0x0000FF` | Blue   | Full spinner               | Calibration in progress              |
| `LED_RUNNING_COLOR`                     | `0xFFFFFF` | White  | Solid; optional input glow | Normal running with calibration      |
| `LED_RUNNING_WITHOUT_CALIBRATION_COLOR` | `0xFF6600` | Orange | Solid                      | Running without calibration          |
| `LED_INPUT_GLOW_COLOR`                  | `0x00FFFF` | Cyan   | Dynamic input glow         | Input feedback during normal running |
| internal `0x000000`                     | `0x000000` | Black  | Off                        | LEDs switched off, including sleep   |

#### One-Time Queued Animations

All entries below use `queue_blinking_animation` with 200 ms on and 200 ms
off durations. The blink count is part of the event code and should remain
unique for different events that use the same color.

| Constant                        | Hex code   | Color   | Blinks | Event                                                          |
| ------------------------------- | ---------- | ------- | -----: | -------------------------------------------------------------- |
| `LED_SUCCESS_COLOR`             | `0x00FF00` | Green   |      1 | Sensor check succeeded                                         |
| `LED_CALIBRATION_SUCCESS_COLOR` | `0x00FFFF` | Cyan    |      1 | Calibration file loaded successfully                           |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      1 | Filesystem initialization failed at startup                    |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      2 | Calibration file could not be loaded; fresh calibration starts |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      3 | Calibration sample collection timed out                        |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      4 | Fresh calibration succeeded, but saving failed                 |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      5 | Fresh calibration failed; existing calibration remains active  |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta |      6 | Fresh calibration failed; no calibration is available          |
| `LED_SUCCESS_COLOR`             | `0x00FF00` | Green   |      2 | Fresh calibration succeeded and was saved                      |

The blink code is unique for every event within a color. Filesystem and
calibration-file failures intentionally use the same Magenta family.
`LED_CALIBRATION_SUCCESS_COLOR` and `LED_INPUT_GLOW_COLOR` also share
`0x00FFFF`, but one is a queued event and the other is a permanent dynamic
effect.

### Quick Tuning Guide

The filtering pipeline is applied in this order:

1. The dipole model and EKF estimate the physical pose: translation in mm and
   rotation in radians.
   - `EKF_PROCESS_NOISE_STD`: controls how much the estimate can respond to
     model changes. Higher values are more responsive but noisier; lower values
     are smoother but slower.
   - `EKF_SENSOR_NOISE_STD`: controls how much the EKF trusts sensor readings.
     Higher values produce smoother output; lower values follow the sensors more
     directly.
   - For EKF tuning, temporarily use very low thresholds in step 3 (around
     `0.005` to `0.02`); otherwise, the deadzone may hide the residual jitter
     being assessed.
2. Normalization scales pose values relative to their configured limits. Values
   may temporarily exceed `[-1, 1]`; the later isolation step 4 bounds the
   final pose output to that range.
   - `NORMALIZATION_*_MAX` / `NORMALIZATION_*_MIN`: define the physical movement
     required to reach normalized `+1` or `-1`. Translation limits are in mm;
     rotation limits are configured in degrees and converted to radians
     internally. Separate positive and negative limits allow asymmetric
    behavior to be tuned, for example when pulling the knob up requires a
    different effort than pushing it down. Translation keys `NORMALIZATION_X/Y/Z_MAX/MIN`
    are live settings in the range `0.1..100.0` mm and are persisted in LittleFS.
3. Separate translation and rotation deadzones remove small residual drift.
   - `DEADZONE_TRANSLATION_THRESHOLD`: removes small translation movement around
     zero.
   - `DEADZONE_ROTATION_THRESHOLD`: removes small rotation movement around zero.
   - Both thresholds use the magnitude of their respective 3-dimensional
     vector, so a combined translation or rotation movement is evaluated as a
     whole rather than axis by axis.
   - With the current value of `0.05`, magnitudes below 5% of the normalized
     range are treated as zero, filtering residual drift and noise after EKF
     processing.
   - Values outside the deadzone are rescaled to preserve the full usable
     range.
4. 6DoF isolation emphasizes the dominant movement and suppresses unintended
   secondary axes.
   - `ISOLATION_POWER`: controls how strongly the dominant movement is emphasized
     across all six degrees of freedom. Higher values make an isolated shift or
     tilt cleaner by suppressing smaller unintended components; lower values
     preserve more blended movement.
5. The normalized values are converted into HID reports.
   - `AXIS_LIMIT`: sets the maximum HID output value. Higher values produce
     faster maximum on-screen motion; lower values reduce maximum speed without
     changing the physical normalization.

The EKF also estimates velocity components. They retain their physical units;
for example, moving 1 mm in 1 second corresponds to 1 mm/s. During
postprocessing, pose and velocity values use the same configured limits and
then receive the same deadzone and isolation gains. This removes physical units
from the pose representation while keeping velocity changes consistent with
the corresponding pose changes.

For example, with a 2 mm translation limit, 1 mm becomes `0.5` and `0.5 mm/s`
becomes `0.25` normalized units per second.

Only the six pose components are sent in the HID report. We still process
velocities consistently because the additional cost is negligible and keeps
future or alternative uses of the velocity data correct.

### ToDo

The filter settings and normalization limits may need further tuning.
