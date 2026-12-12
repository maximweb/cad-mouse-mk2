# Contributor and AI Agent Guidelines

Tool-agnostic ground rules for humans and AI coding assistants. Machine-specific notes belong in
local, untracked files, not here.

## Layout

- `firmware/`: RP2040/RP2350 firmware (PlatformIO, Arduino-Pico). Shared code is built for both targets.
- `protocol/PROTOCOL.md`: authoritative Settings CLI wire protocol. Update it in the same change as any firmware protocol change.
- `host/`: PC-side software, one folder per language and product (currently `host/python/cadmouse`: library, CLI, tests).
- `tools/`: PlatformIO build helpers only (`pio_port.py`, `pio_test_upload_delay.py`) and a CLI shim.

## Build and test

- Firmware: `pio run -e RP2350` and `pio run -e RP2040`. Validate both targets when shared firmware code changes.
- Host-testable firmware logic: `pio test -e native`.
- Python: `pip install -e "host/python/cadmouse[dev]"`, then `pytest host/python/cadmouse`.
- Embedded compile-only check: `pio test -e <env> --without-uploading --without-testing`.
- Keep firmware tests grouped by feature in `firmware/test/test_<area>_<target>/`; each directory is an independent PlatformIO test application.

## Device safety

- Never upload firmware, flash, factory-reset, or run device tests that change persisted settings without the user's explicit confirmation. State the target environment and port first.
- List serial ports before uploading and use an explicit port; do not cycle through speculative upload or reset variants after connectivity failures. Stop and ask instead.
- Do not scan or write to unrelated serial ports.

## Conventions

- Make focused changes; do not fix unrelated issues. Update directly related documentation.
- Add tests for new behavior in the existing suites; do not add tests that only restate the implementation.
- Comments should explain why, not restate code; clarify non-obvious blocks, hardware or protocol quirks, and units where useful.
- Use Google-style docstrings for public Python APIs.
- Use Doxygen comments for public C++ APIs in headers; document relevant units and core or execution-context constraints.
- Do not commit local USB identity overrides (VID/PID/manufacturer/product) in `platformio.ini`, secrets, or machine-specific paths and port names.
- The Python library returns data and raises exceptions; only the CLI prints. Every CLI command supports `--json` with `{"ok": true, "data": ...}` or `{"ok": false, "error": {...}}`.
- Firmware and host tools ship in lockstep; backwards compatibility with older firmware is not a goal.
