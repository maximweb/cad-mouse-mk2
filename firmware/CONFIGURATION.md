# Firmware configuration

`firmware/include/config.h` contains the initial and reset defaults. Once
runtime settings are saved on a device, those values take precedence over
defaults after reboot. Use the Settings CLI or dashboard to change saved
settings; the [protocol specification](../protocol/PROTOCOL.md) defines the
setting keys and behavior.

## LED colors and behavior

LED color defaults use `0xRRGGBB` values defined in `include/config.h`.
Permanent effects describe the current state; queued animations report
one-time events and restore the permanent effect afterwards.

### Permanent colors and effects

| Constant | Hex code | Color | Effect | Meaning |
| --- | --- | --- | --- | --- |
| `LED_BOOT_COLOR` | `0xFFFF00` | Yellow | Solid | Boot state |
| `LED_ERROR_COLOR` | `0xFF0000` | Red | Full spinner | Sensor error |
| `LED_CALIBRATION_COLOR` | `0x0000FF` | Blue | Full spinner | Calibration in progress |
| `LED_RUNNING_COLOR` | `0xFFFFFF` | White | Solid; optional input glow | Normal running with calibration |
| `LED_RUNNING_WITHOUT_CALIBRATION_COLOR` | `0xFF6600` | Orange | Solid | Running without calibration |
| `LED_INPUT_GLOW_COLOR` | `0x00FFFF` | Cyan | Dynamic input glow | Input feedback during normal running |
| Internal `0x000000` | `0x000000` | Black | Off | LEDs switched off, including sleep |

Motion Glow uses one color by default. Users can select a muted signed-axis
palette, in which contributions to each LED are blended. The palette defaults
and their rough color descriptions are in `include/config.h`.

### Queued animations

All entries use 200 ms on and 200 ms off durations. Blink counts distinguish
events that share a color.

| Constant | Hex code | Color | Blinks | Event |
| --- | --- | --- | ---: | --- |
| `LED_SUCCESS_COLOR` | `0x00FF00` | Green | 1 | Sensor check succeeded |
| `LED_CALIBRATION_SUCCESS_COLOR` | `0x00FFFF` | Cyan | 1 | Calibration file loaded successfully |
| `LED_ERROR_COLOR` | `0xFF0000` | Red | 2 | Filesystem initialization failed at startup |
| `LED_ERROR_COLOR` | `0xFF0000` | Red | 3 | Stored calibration file cannot be read; fresh calibration starts |
| `LED_ERROR_COLOR` | `0xFF0000` | Red | 4 | Fresh calibration succeeded, but saving failed |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta | 1 | Calibration sample collection failed or timed out |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta | 2 | Calibration rejected: readings unstable; keep the knob still and retry |
| `LED_CALIBRATION_FAILURE_COLOR` | `0xFF00FF` | Magenta | 3 | Calibration rejected: value at a fit limit or weak magnet; check the assembly and limits |
| `LED_SUCCESS_COLOR` | `0x00FF00` | Green | 2 | Fresh calibration succeeded and was saved |

Red blinks report storage failures and start at 2, so a brief red sensor-error
spinner is not mistaken for a code. Magenta blinks report calibration failures;
the running color afterwards shows whether an older calibration is still active.
`GET_CALIBRATION_STATUS` gives the details.
`LED_CALIBRATION_SUCCESS_COLOR` and `LED_INPUT_GLOW_COLOR` also share `0x00FFFF`,
but one is a queued event and the other is a permanent dynamic effect.

## Motion and filtering tuning

The filtering pipeline is applied in this order:

1. The dipole model and EKF estimate physical pose: translation in mm and
   rotation in radians.
   - `EKF_PROCESS_NOISE_STD` controls responsiveness to model changes. Higher
     values are more responsive but noisier; lower values are smoother but
     slower.
   - `EKF_SENSOR_NOISE_STD` controls trust in sensor readings. Higher values
     produce smoother output; lower values follow the sensors more directly.
   - For EKF tuning, temporarily use low deadzone thresholds (around `0.005`
     to `0.02`) so the deadzone does not hide residual jitter.
2. Normalization scales pose values relative to configured limits. Values may
   temporarily exceed `[-1, 1]`; the isolation step bounds final pose output.
   - `NORMALIZATION_*_MAX` and `NORMALIZATION_*_MIN` define physical movement
     required to reach normalized `+1` or `-1`. Translation limits are in mm;
     rotation limits are configured in degrees and converted to radians
     internally. Separate positive and negative limits allow asymmetric
     sensitivity.
3. Separate translation and rotation deadzones remove small residual drift.
   - `DEADZONE_TRANSLATION_THRESHOLD` and `DEADZONE_ROTATION_THRESHOLD` use the
     magnitude of their respective 3D vectors, so combined movement is
     evaluated as a whole rather than axis by axis.
   - At the default `0.05`, magnitudes below 5% of the normalized range are
     treated as zero. Values outside the deadzone are rescaled to preserve the
     usable range.
4. 6DoF isolation emphasizes the dominant movement and suppresses unintended
   secondary axes.
   - `ISOLATION_POWER` sets how strongly smaller components are suppressed
     relative to the largest. Lower values preserve more blended movement; `1`
     turns isolation off.
   - `RESPONSE_CURVE_POWER` sets how the output rises with deflection, without
     changing the ratio between axes. `1` is linear; higher values give finer
     control near the center and less output there.
   - Both accept `0.5..5` in steps of `0.5` and default to `3`.
5. The normalized values are converted into HID reports.
   - `AXIS_LIMIT` sets the maximum HID output value. Higher values produce
     faster maximum on-screen motion; lower values reduce maximum speed without
     changing physical normalization.

The EKF also estimates velocity components. They retain their physical units;
for example, moving 1 mm in 1 second corresponds to 1 mm/s. During
postprocessing, pose and velocity use the same configured limits, deadzone, and
isolation gains. Only the six pose components are sent in the HID report.

For example, with a 2 mm translation limit, 1 mm becomes `0.5` and
`0.5 mm/s` becomes `0.25` normalized units per second.
