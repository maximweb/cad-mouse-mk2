# Contributor and AI Agent Guidelines

Tool-agnostic ground rules for humans and AI coding assistants. Machine-specific notes belong in
local, untracked files, not here.

## Layout

- `firmware/`: RP2040/RP2350 firmware (PlatformIO, Arduino-Pico). Shared code is built for both targets.
- `protocol/PROTOCOL.md`: authoritative Settings CLI wire protocol. Update it in the same change as any firmware protocol change.
- `host/`: PC-side software, one folder per language and product (currently `host/python/cadmouse`: library, CLI, tests; `host/python/cadmouse-gui`: dashboard, tests).
- `tools/`: PlatformIO build helpers only (`pio_port.py`, `pio_test_upload_delay.py`) and a CLI shim.

## Build and test

- Firmware: `pio run -e RP2350` and `pio run -e RP2040`. Validate both targets when shared firmware code changes.
- Host-testable firmware logic: `pio test -e native`.
- Python: `pip install -e "host/python/cadmouse[dev]" -e "host/python/cadmouse-gui[dev]"`, then `pytest host/python/cadmouse host/python/cadmouse-gui`.
- Embedded compile-only check: `pio test -e <env> --without-uploading --without-testing`.
- Keep firmware tests grouped by feature in `firmware/test/test_<area>_<target>/`; each directory is an independent PlatformIO test application. When a suite grows, split its cases into focused `.cpp` files and keep `test_main.cpp` limited to the runner.
- Run local tests first. Run selected embedded tests only when hardware or LittleFS behavior needs validation and local tests pass. Do not upload as part of unrelated test or build checks.
- `--without-uploading` alone still starts the test monitor and waits for serial output, so a compile-only check needs both flags above.
- Device tests may change LittleFS files and Runtime Settings during development; do not restore values or factory-reset after each test. If a suite must leave settings in a known state, its final test persists Runtime Settings defaults without formatting LittleFS or changing calibration data.

## Device safety

- Never upload firmware, flash, factory-reset, or run device tests that change persisted settings without the user's explicit confirmation. State the target environment and port first.
- List serial ports before uploading and use an explicit port; do not cycle through speculative upload or reset variants after connectivity failures. Stop and ask instead.
- Do not scan or write to unrelated serial ports.
- USB port names can change. Before uploading, confirm the selected port exists and matches the intended device, and announce target and port.
- `test_port` selects only the test monitor, not the upload port; pass `--upload-port` and `--test-port` explicitly when needed. Verbosity flags (`-v` to `-vvv`) are only for diagnosing failures.
- Do not parallelize uploads or immediately chain another device command after one; let USB re-enumerate and give the user time to handle any OS connection prompt.
- Distinguish build failures from USB, port, BOOTSEL, permission and connection failures. For connectivity failures use the known working path first, stop after three failures in total and ask. Pause immediately if an OS permission prompt may be waiting.
- A reset needs explicit approval. Do not factory-reset or restore LittleFS settings as part of recovery.
- PlatformIO device tests leave the test image in flash. Before an RP2350 device test or reset, build the normal firmware (`pio run -e RP2350`), explain that recovery may be time-sensitive, and get conditional approval to flash it if the test or monitor port is unavailable and the board appears as the `RP2350` BOOTSEL volume.
- If that condition occurs, confirm the volume belongs to the intended device, copy only the prepared `.pio/build/RP2350/firmware.uf2` to it, and verify that the board returns with its normal USB identity. Without approval, or if the device or volume is absent or ambiguous, stop and ask.

## Runtime settings

- Do not add automatic migration or backward compatibility for persisted runtime settings. This is an intentional hobby-project tradeoff.
- The settings-record version may be incremented for testing. Before each push, keep it at most one above the version in the last push. Before the first public push with persistent settings, remove development-only migration code and use version 1.
- Keep firmware, Python CLI/library and GUI changes in lockstep; do not promise independent version compatibility.
- For a settings-format update, tell users to export their settings, update firmware and CLI, run `reset-runtime-defaults`, export a fresh JSON template, merge their values and apply it. For pre-persistence firmware, they must first save their `config.h` values manually.
- Prefer `reset-runtime-defaults` for a new settings record because it preserves calibration. Recommend `factory-reset` only when the user intends to erase calibration too.

## Conventions

- Make focused changes; do not fix unrelated issues. Update directly related documentation.
- Add tests for new behavior in the existing suites; do not add tests that only restate the implementation.
- Comments should explain why, not restate code; clarify non-obvious blocks, hardware or protocol quirks, and units where useful.
- Use Google-style docstrings for public Python APIs.
- Use Doxygen comments for public C++ APIs in headers; document relevant units and core or execution-context constraints.
- Do not commit local USB identity overrides (VID/PID/manufacturer/product) in `platformio.ini`, secrets, or machine-specific paths and port names.
- The Python library returns data and raises exceptions; only the CLI prints. Every CLI command supports `--json` with `{"ok": true, "data": ...}` or `{"ok": false, "error": {...}}`.
- Firmware and host tools ship in lockstep; backwards compatibility with older firmware is not a goal.
