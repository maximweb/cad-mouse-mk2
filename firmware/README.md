# CAD Mouse MK2 - Alternative Firmware

This is an alternative implementation for the awesome CAD Mouse MK2
([Code](https://github.com/sb-ocr/cad-mouse-mk2), [YouTube Video](https://youtu.be/62xlzGs8LXA), [Instructables](https://www.instructables.com/CAD-Mouse-MK2-a-6DoF-Space-Mouse-Using-Magnets), [preassembled PCB](https://ocrlab.myshopify.com/products/sensor-board-cad-mouse-mk2))

*I am not affiliated with the original author in any kind.*

See the [changelog and roadmap](../CHANGELOG.md) for what has changed and what may come.

I opted for a reimplementation rather than a fork because I wanted to learn how it works. Yet, several features closely follow the original implementation.

## Hardware and builds

The firmware supports RP2040 and RP2350 PlatformIO targets. RP2350 is the
default environment.

```sh
pio run -e RP2350
pio run -e RP2040
```

### Local USB identity

The USB identity of a build can be set without editing the shared configuration. Copy
[`platformio.local.ini.template`](../platformio.local.ini.template) to `platformio.local.ini` and
adjust it; `platformio.ini` loads that file if it exists. The template only sets the product name.
The commented entries show what else can be overridden. Keep your copy out of version control.

## Overview

This alternative firmware estimates six-degree-of-freedom motion from Hall
sensors using a dipole model and an Extended Kalman Filter, then sends the pose
to the host over HID. See the [architecture guide](ARCHITECTURE.md) for the
model and processing pipeline.

## Calibration and persistence

Calibration runs on first startup and is saved separately from runtime settings
in LittleFS. The firmware does not format LittleFS automatically; formatting
erases both calibration and saved settings. If LittleFS cannot be mounted,
runtime settings fall back to `config.h` defaults without persistence.

To calibrate again, hold both buttons or use the maintenance commands described
in the [Settings CLI protocol](../protocol/PROTOCOL.md).

## Device interfaces and runtime settings

HID carries normal motion input. Some host drivers also occupy the primary
serial/logging interface, so the firmware exposes a secondary USB CDC interface
for settings, calibration, diagnostics, and maintenance.

Values in `config.h` provide initial and reset defaults, not live device
settings. Once a runtime settings record exists, its values persist across
reboots and take precedence over later `config.h` edits. Change settings
through a host client on the secondary interface. The [Settings CLI protocol](../protocol/PROTOCOL.md)
defines the interface; the [Python CLI/library](../host/python/cadmouse/README.md)
and [dashboard GUI](../host/python/cadmouse-gui/README.md) are early reference
clients, and other implementations can follow the same protocol.

For a settings-format update, preserve and reapply settings manually:

- Before updating, export the device settings to JSON. If coming from
  pre-persistence firmware where settings were changed in `config.h`, keep a
  copy of those values as your reference.
- Update the firmware and host clients together, reset runtime defaults, and
  export a template in the new format.
- Merge desired values from the backup into the template and apply it.

Use the runtime-default reset to preserve calibration; a factory reset also
erases it. The [Python client README](../host/python/cadmouse/README.md) has the
detailed procedure, including guidance for firmware from before settings
persistence.

## Configuration and tuning

For LED state colors, animation meanings, and motion/filter tuning guidance,
see the [firmware configuration guide](CONFIGURATION.md).
