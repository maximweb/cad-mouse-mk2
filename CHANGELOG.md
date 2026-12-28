# Changelog and Roadmap

This is an alternative firmware and host tooling for the [CAD Mouse MK2](https://github.com/sb-ocr/cad-mouse-mk2).
It is a side project that moves whenever free time permits, so there are no versions or release
cycles. Entries point to commits instead. The `settings-v*` tags only mark changes of the saved
settings format.

## Compared with the Original

- A dipole model of the magnets with an Extended Kalman Filter, running on the second core
- On-device calibration, stored across restarts
- Normalization per direction, axis isolation and a response curve
- Settings stored on the device, changed without reflashing through a CLI or a local dashboard
- Guided tuning, live monitoring and recording for analysis
- A low power sleep mode and more LED effects
- Builds for RP2040 and RP2350

Details: [firmware](firmware/README.md), [CLI](host/python/cadmouse/README.md),
[dashboard](host/python/cadmouse-gui/README.md) and [protocol](protocol/PROTOCOL.md).

## Changelog (Newest First)

The idea started in [issue #19](https://github.com/sb-ocr/cad-mouse-mk2/issues/19), and most of the
history since is in [pull request #56](https://github.com/sb-ocr/cad-mouse-mk2/pull/56).

### Late December 2026: Tuning and Analysis

[Announcement](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-8133244248)

- Dashboard reorganized into pages
- Guided search for your normalization limits, in the CLI and dashboard
- Isolation and response curve became separate settings ([`cc9df2a`](https://github.com/maximweb/cad-mouse-mk2/commit/cc9df2a), `settings-v2`),
  with a live view to try them
- Capture mode that records every filter sample to a file
- Calibrations that hit a fit limit are rejected
- Calibration and maintenance commands wake a sleeping device
- The settings port is found by its USB interface name

### November to mid December 2026: Settings without Reflashing

[Announcement](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-7660469585)

- Settings are stored on the device and persist across restarts; `config.h` only provides their initial
  and reset values
- They are read and written over a second serial interface, which leaves the primary one for debug
  logging and uploads. Extra HID reports were not an option, since host drivers hold the HID device
- Python CLI and library, and a first dashboard
- Signed-axis LED color mixing ([`5584b2a`](https://github.com/maximweb/cad-mouse-mk2/commit/5584b2a), `settings-v1`)
- The [driver's LED switch](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5846564609) also turns the LEDs off and on, following [that discussion](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5736982083) on saving power
- Fixes for invalid sensor readings ([`ceaa527`](https://github.com/maximweb/cad-mouse-mk2/commit/ceaa527)) and errors right after waking ([`0ebdc3d`](https://github.com/maximweb/cad-mouse-mk2/commit/0ebdc3d))

### August to November 2026: Community Contributions

All merged pull requests are by [@pfrazer](https://github.com/pfrazer). Thank you!

- LED fades and a glow following the knob ([#1](https://github.com/maximweb/cad-mouse-mk2/pull/1))
- [Glow for pushing, pulling and twisting](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5736982083) ([#3](https://github.com/maximweb/cad-mouse-mk2/pull/3))
- [Power saving sleep mode](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5833469675) ([#2](https://github.com/maximweb/cad-mouse-mk2/pull/2)), with power figures below
- Hint for setting the USB identity ([#4](https://github.com/maximweb/cad-mouse-mk2/pull/4))
- Configurable HID value range ([#5](https://github.com/maximweb/cad-mouse-mk2/pull/5))
- HID reports as fast as the filter delivers ([#6](https://github.com/maximweb/cad-mouse-mk2/pull/6))
- A faster filter: the covariance update no longer needs a backward solve, saving about 1 ms per
  update on the RP2040, more than 10 % ([#7](https://github.com/maximweb/cad-mouse-mk2/pull/7))

Preliminary power measurements. The LEDs account for more than half of the running draw, which sparked
the idea of switching them off.

| current draw                   | RP2040 | RP2350 |
| ------------------------------ | -----: | -----: |
| running, LEDs at brightness 40 |  92 mA |  77 mA |
| running, LEDs off              |  44 mA |  27 mA |
| sleeping                       | 9.4 mA |   8 mA |

### August 2026: First Feedback

- [Separate limits for both directions of each axis](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5470619257), after several reports that
  movements felt asymmetric ([`2c71572`](https://github.com/maximweb/cad-mouse-mk2/commit/2c71572))
- [Failed sensor reads](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5225469701) no longer leak old or uninitialized values, found and discussed
  with [@Tobikoehler89](https://github.com/Tobikoehler89) ([`f4480e2`](https://github.com/maximweb/cad-mouse-mk2/commit/f4480e2))
- [Motions are no longer interrupted](https://github.com/sb-ocr/cad-mouse-mk2/pull/56#issuecomment-5384958290) when a value stops changing, reported by
  [@relikd](https://github.com/relikd) with a fix suggested by [@pfrazer](https://github.com/pfrazer) ([`fb6e483`](https://github.com/maximweb/cad-mouse-mk2/commit/fb6e483))

### July to early August 2026: First Version

- [Tested the dipole model concept on the host](https://github.com/sb-ocr/cad-mouse-mk2/issues/19#issuecomment-4987111997) by recording raw sensor data with
  3D printed jigs and comparing it with a Python model ([recordings](https://github.com/maximweb/cad-mouse-mk2/tree/3e9fe5d/firmware/calibration_data) and
  [scripts](https://github.com/maximweb/cad-mouse-mk2/tree/3e9fe5d/firmware/tools/calibration_processing))
- [First working firmware](https://github.com/sb-ocr/cad-mouse-mk2/issues/19#issuecomment-5050314965), written from scratch with the dipole model and filter
  ([`fb67b86`](https://github.com/maximweb/cad-mouse-mk2/commit/fb67b86))
- Runs on [both RP2350 and RP2040](https://github.com/sb-ocr/cad-mouse-mk2/issues/19#issuecomment-5136851693) ([`85c93bf`](https://github.com/maximweb/cad-mouse-mk2/commit/85c93bf))
- Sped up the filter, mainly for the RP2040 (about 6.6 ms per update): skips the math for unmeasured
  velocities, uses the symmetry of the covariance matrix and computes the translation part of the
  Jacobian analytically ([`7d67268`](https://github.com/maximweb/cad-mouse-mk2/commit/7d67268))

## Roadmap

Ideas rather than promises:

- A 3D printable travel case, after two springs broke while the unprotected device travelled in a bag
- Host tools that are easier to install: leaning towards a CLI in Rust, the GUI is still undecided
- Revisit live monitoring once the [upstream USB deadlock](https://github.com/adafruit/Adafruit_TinyUSB_Arduino/pull/666) is fixed. Recording over HID
  is annoying because drivers have to be disabled; if polling over serial gets fast enough without
  crashing, it would likely replace the extra HID report
- Keep gathering feedback on the default settings and on tuning
- Wider testing, in particular on RP2040 and on different operating systems

Feedback, issues and pull requests are welcome.

## Thanks

- [@sb-ocr](https://github.com/sb-ocr) for the CAD Mouse MK2 itself
- [@pfrazer](https://github.com/pfrazer) for the pull requests above
- [@garethbradley](https://github.com/garethbradley) and [@bartMarinissen](https://github.com/bartMarinissen)
  for early discussion and testing in issue #19
- [@relikd](https://github.com/relikd), [@Tobikoehler89](https://github.com/Tobikoehler89),
  [@lshachar](https://github.com/lshachar), [@maciel310](https://github.com/maciel310),
  [@davidwyl](https://github.com/davidwyl) and everyone else who tested and reported back
