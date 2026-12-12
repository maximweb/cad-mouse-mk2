#!/usr/bin/env python3
"""Select the primary SpaceMouse CDC port for PlatformIO without editing project config."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host" / "python" / "cadmouse" / "src"))

from cadmouse.discovery import identify_device_ports  # noqa: E402


def find_pio(explicit_path=None):
    if explicit_path:
        return explicit_path
    if os.environ.get("PLATFORMIO_PIO"):
        return os.environ["PLATFORMIO_PIO"]
    found = shutil.which("pio")
    if found:
        return found
    suffix = Path("Scripts/pio.exe") if os.name == "nt" else Path("bin/pio")
    candidate = Path.home() / ".platformio" / "penv" / suffix
    if candidate.is_file():
        return str(candidate)
    raise RuntimeError("PlatformIO executable not found; pass --pio or add pio to PATH")


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-number", help="Select one device when multiple SpaceMice are connected")
    parser.add_argument("--port", help="Explicit primary CDC port; bypass automatic detection")
    parser.add_argument("--run", action="store_true", help="Run PlatformIO with this port as --upload-port")
    parser.add_argument("--pio", help="PlatformIO executable path")
    args, pio_args = parser.parse_known_args(argv)

    try:
        primary_port = args.port or identify_device_ports(args.serial_number)[0]
        if not args.run:
            print(primary_port)
            return 0
        command = [find_pio(args.pio), "run", *pio_args, "--upload-port", primary_port]
        return subprocess.run(command, check=False).returncode
    except (RuntimeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
