# Firmware architecture

## Motion model

Each magnet is represented by a dipole equation at its center. The Hall sensors
and magnets are modeled as equilateral triangles in parallel x-y planes, with
the magnets moving and rotating around the springs' center.

[External measurements of raw readings at known positions](https://github.com/sb-ocr/cad-mouse-mk2/issues/19#issuecomment-4987111997)
found a single dipole per magnet sufficient to predict the sensor readings.

## Filtering and output

The main loop reads sensor samples and sends them to Core 1. An Extended Kalman
Filter estimates position and rotation, along with their velocities.
Postprocessing applies configured normalization limits, separate translation
and rotation deadzones, 6DoF isolation and a response curve before the six pose
components are sent as HID axes. See [configuration and tuning](CONFIGURATION.md)
for the effect of those settings.

For recording and tuning, the device can reboot once into a capture mode that
streams raw sensor values, the estimated pose and the output of every filter
sample over HID instead of moving the pointer. See the
[protocol](../protocol/PROTOCOL.md).

## Calibration and storage

Calibration collects and averages sensor data, then fits each magnet's moment
and small assembly offsets using the dipole model. Results are saved in
LittleFS as a 42-byte versioned record: `CAL` magic, a 36-byte payload of nine
little-endian FLOAT32 values, and a CRC-8 checksum. The previous raw 36-byte
format is incompatible and is not converted.

Runtime settings are stored in a separate file in the same LittleFS partition.
Startup does not format the filesystem. If mounting fails, calibration cannot
be loaded or saved and runtime settings use `config.h` defaults without
persistence.
