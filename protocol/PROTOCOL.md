Authoritative description of the Settings CLI wire protocol implemented by the firmware. Every host client (see `host/`) follows this document.

# CDC Command Protocol

The secondary USB CDC interface accepts newline-terminated ASCII commands. The protocol uses
named commands and named runtime keys, with no numeric command, parameter, or status IDs.
The primary `Serial` CDC interface is reserved for firmware logs and PlatformIO monitoring; the
secondary interface advertises itself as `Settings CLI` and accepts the commands below. Both CDC
ports share the USB product name. Host discovery, also used to select the PlatformIO
upload port, finds the device by that interface name without opening a port. If no port carries the
name, it sends `HELLO` within a unique two-port USB device. An explicitly selected settings port is
verified with `IDENTIFY`.

| Request                                             | Response example                                                                                                                 |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `HELLO`                                             | `OK PROTOCOL_VERSION=1`                                                                                                          |
| `IDENTIFY`                                          | `OK DEVICE=CADMOUSE_MK2 PROTOCOL_VERSION=1`                                                                                      |
| `GET_SETTINGS`                                      | `OK LED_BRIGHTNESS=40 LED_USE_INPUT_GLOW_EFFECT=1 LED_INPUT_GLOW_USE_AXIS_COLORS=0 LED_MASTER_ENABLED=1 LED_STATUS_DIM_BRIGHTNESS=8 LED_RUNNING_COLOR=FFFFFF ...` |
| `GET_PARAMETER LED_BRIGHTNESS`                      | `OK LED_BRIGHTNESS=40`                                                                                                           |
| `SET_PARAMETER LED_BRIGHTNESS=40`                   | `OK LED_BRIGHTNESS=40`                                                                                                           |
| `GET_PARAMETER LED_INPUT_GLOW_COLOR`                | `OK LED_INPUT_GLOW_COLOR=00FFFF`                                                                                                 |
| `GET_PARAMETER LED_INPUT_GLOW_X_POS_COLOR`           | `OK LED_INPUT_GLOW_X_POS_COLOR=B25959`                                                                                           |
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
| `GET_CALIBRATION_STATUS`                            | `OK state=RUNNING load_state=FROM_FILE samples=0 target_samples=100 last_result=NONE at_limit=none`                              |
| `GET_CALIBRATION_DATA`                              | Named `moment_1..3` and `offset_x/y/z/rx/ry/rz` key-value pairs                                                                  |
| `GET_SENSOR_DATA`                                   | Latest complete sensor sample, last read status, ages, and current state                                                         |
| `GET_HID_DATA`                                      | Latest filtered axes and last queued HID axes, their ages, and current state                                                     |
| `RESET_RUNTIME_DEFAULTS`                            | Resets and synchronously saves runtime defaults without changing calibration                                                     |
| `CLEAR_CALIBRATION CONFIRM`                         | Clears the stored calibration without changing runtime settings                                                                  |
| `FORMAT_KEEP_SETTINGS CONFIRM`                      | Formats LittleFS, clears calibration, and restores the runtime snapshot                                                          |
| `FACTORY_RESET CONFIRM`                             | Formats LittleFS and synchronously saves runtime defaults and calibration defaults                                               |
| `GET_CAPTURE_STATUS`                                | `OK mode=NORMAL` or `OK mode=CAPTURE`                                                                                            |
| `ENTER_CAPTURE_MODE`                                | `OK mode=CAPTURE rebooting`, then the device reboots; `ERR REJECTED` unless running or asleep                                      |
| `EXIT_CAPTURE_MODE`                                 | `OK mode=NORMAL rebooting` when in capture mode, otherwise `OK mode=NORMAL`                                                      |
| `TRY_PARAMETER ISOLATION_POWER=4`                   | `OK ISOLATION_POWER=4.000000`; only in capture mode, otherwise `ERR REJECTED`                                                    |

`last_result` describes the latest calibration attempt since boot: `NONE`, `OK`, `SAVE_FAILED`
(applied but not stored), `NO_SAMPLES`, `UNSTABLE` (sensor readings varied too much), `WEAK_MOMENT`
or `AT_LIMIT`. All but `OK`, `SAVE_FAILED` and `NONE` leave the previous calibration in place.
`at_limit` is `none` or a comma-separated list of `x`, `y`, `z`, `rx`, `ry`, `rz` and `moment_1..3`
that sit on a fit bound. It refers to the rejected attempt when `last_result=AT_LIMIT`, and to the
active calibration otherwise.

Failures use `ERR <CODE> [key=value]`, e.g. `ERR UNKNOWN_KEY` or `ERR INVALID_VALUE
LED_BRIGHTNESS=999`. Runtime types come from the key: booleans are canonical `0`/`1`, unsigned
integers are decimal, floats use a locale-independent decimal point, and `RGB24` values use six
hexadecimal digits `RRGGBB`. Each key is validated before application. Successful setting changes
are synchronously persisted in the versioned, checksummed LittleFS record; `ERR APPLIED_NOT_SAVED`
means the value changed in RAM but could not be persisted. `GET_SETTINGS` is a named snapshot, not
a numeric legacy protocol. The CDC text format is independent of the binary LittleFS format.
Glow brightness must satisfy `LED_INPUT_GLOW_MIN_BRIGHTNESS <= LED_BRIGHTNESS <= LED_INPUT_GLOW_MAX_BRIGHTNESS`; invalid changes are rejected without applying or saving them.
`LED_INPUT_GLOW_USE_AXIS_COLORS` selects the legacy single glow color (`0`,
default) or the signed-axis palette (`1`). In axis mode, simultaneous
contributions are always blended by their per-pixel weights. The single glow
color and axis palette are stored independently. Fresh and reset defaults use
the muted palette defined in [config.h](../firmware/include/config.h).

- X: `LED_INPUT_GLOW_X_POS_COLOR`, `LED_INPUT_GLOW_X_NEG_COLOR`
- Y: `LED_INPUT_GLOW_Y_POS_COLOR`, `LED_INPUT_GLOW_Y_NEG_COLOR`
- Z: `LED_INPUT_GLOW_Z_POS_COLOR`, `LED_INPUT_GLOW_Z_NEG_COLOR`
- RX: `LED_INPUT_GLOW_RX_POS_COLOR`, `LED_INPUT_GLOW_RX_NEG_COLOR`
- RY: `LED_INPUT_GLOW_RY_POS_COLOR`, `LED_INPUT_GLOW_RY_NEG_COLOR`
- RZ: `LED_INPUT_GLOW_RZ_POS_COLOR`, `LED_INPUT_GLOW_RZ_NEG_COLOR`
Translation limits accept `0.1..100.0` mm; rotation limits accept `0.1..180.0` degrees. Deadzone
thresholds accept `0..0.95`, `ISOLATION_POWER` and `RESPONSE_CURVE_POWER` accept `0.5..5` in steps of `0.5`, and both EKF noise
standard deviations accept values in `(0, 100]`. The current LittleFS settings record is version 2
and stores 130 payload bytes in a 136-byte file. Incompatible records are not automatically
migrated; see the [Python CLI README](../host/python/cadmouse/README.md) for the manual update
procedure. `RUNNING_STATE_INACTIVITY_TIMEOUT_MS` accepts
`0..3600000` ms, where zero disables inactivity sleep. `AXIS_LIMIT` accepts `1..350` and clamps
the HID report values while the descriptor remains fixed at `[-350, +350]`.

## Capture mode

`ENTER_CAPTURE_MODE` stores a one-shot request in the watchdog scratch registers 0 and 1 and
reboots. The next boot reads and clears the request, then exposes a normal HID device plus a
vendor-defined input report `0x20` (usage page `0xFF00`). The request does not survive a power
cycle, so unplugging the device, or any later reset, returns it to normal mode.
`EXIT_CAPTURE_MODE` reboots without storing a request.

`TRY_PARAMETER` takes the same assignment as `SET_PARAMETER`, but the value only goes to the motion
filter and is not saved, so the frames' final axes show its effect. It accepts the normalization
limits, deadzones, `ISOLATION_POWER` and `RESPONSE_CURVE_POWER`; other names give `ERR UNKNOWN_KEY`.
`GET_PARAMETER` and `GET_SETTINGS` keep reporting the saved values. A reboot, or any command that
saves settings, ends the trial.

In capture mode the firmware sends only frames on report `0x20`; axis and button reports are
suppressed, and inactivity sleep is disabled. Each report carries 63 payload bytes, all
little-endian and packed in this order:

| Offset | Size | Type      | Field                                                                               |
| -----: | ---: | --------- | ----------------------------------------------------------------------------------- |
|      0 |    4 | `uint32`  | `seq`: CoreMailbox raw publication count divided by two                             |
|      4 |    4 | `uint32`  | `timestamp_us`: Core 0 `micros()` at publication; wraps after about 71.6 minutes    |
|      8 |    1 | `uint8`   | `flags`: bit 0 dt fallback, bit 1 first sample, bit 2 overflow, bits 3-7 counter   |
|      9 |   18 | `int16`×9 | Raw sensors `s1_x`…`s3_z` as 12-bit counts; mT = count / 7.7                       |
|     27 |   24 | `float32`×6 | EKF pose `x,y,z,rx,ry,rz` before normalization; rotation in radians               |
|     51 |   12 | `int16`×6 | Final normalized axes `x,y,z,rx,ry,rz`; ±32767 is full scale                        |

Frames are queued in a fixed 64-frame ring on Core 1 and sent as fast as the host collects them.
When the ring is full, the newest frame is dropped and the next queued frame carries the overflow flag, so the host can see the loss.
The frame counter (flag bits 3-7, modulo 32) advances for every produced frame, so gaps in it show
how many frames were lost. Gaps in `seq` are normal: the filter consumes only the latest sensor
sample, so samples it never saw have no frame.

## HID LED Master Control

HID Output Report 4 controls the same persisted LED master setting as
`LED_MASTER_ENABLED` on the Settings CLI. The report contains one byte: `0`
disables the master output and `1` enables it. When disabled, running colors
and input glow are suppressed; status indications and temporary animations use
`LED_STATUS_DIM_BRIGHTNESS`.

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

A sleeping device wakes before `START_CALIBRATION`, `CLEAR_CALIBRATION`, `FORMAT_KEEP_SETTINGS`
and `FACTORY_RESET` are carried out.

Destructive calibration/filesystem commands require the exact `CONFIRM` argument. Maintenance
commands are rejected with `BUSY` outside the running states. Format/reset errors include the
filesystem, calibration, and settings state so a partial operation is visible; `settings=ram_only`
means the requested runtime values are active but could not be persisted.
