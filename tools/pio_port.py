#!/usr/bin/env python3
"""Select the primary USB CDC port for PlatformIO uploads."""

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys

scons_import = globals().get("Import")
if scons_import:
    scons_import("env")
    scons_env = globals()["env"]
    project_root = Path(scons_env.subst("$PROJECT_DIR"))
else:
    scons_env = None
    project_root = Path(__file__).resolve().parents[1]

LIBRARY_SOURCE = str(project_root / "host" / "python" / "cadmouse" / "src")


def identify_ports(serial_number=None):
    """Run device discovery, importing it late so that a broken import cannot break a build."""
    # SCons restores sys.path after loading a hook script, so the path has to be added here.
    if LIBRARY_SOURCE not in sys.path:
        sys.path.insert(0, LIBRARY_SOURCE)
    from cadmouse.discovery import identify_device_ports

    return identify_device_ports(serial_number)


def configure_upload_port(env, port_selector=None):
    """Set PlatformIO's upload port if none is configured and the device is identified.

    Returns None and leaves the environment alone otherwise, so PlatformIO detects a port itself.
    """
    configured_port = env.subst("$UPLOAD_PORT").strip()
    if configured_port:
        print(f"Using explicitly configured upload port: {configured_port}")
        return configured_port

    try:
        primary_port, _ = (port_selector or identify_ports)()
    except (Exception, SystemExit) as error:  # a missing pyserial raises SystemExit
        print(f"SpaceMouse not identified ({error}); leaving port detection to PlatformIO.")
        return None
    env.Replace(UPLOAD_PORT=primary_port)
    print(f"Auto-selected upload port: {primary_port}")
    return primary_port


def register_upload_hook(env, port_selector=None):
    """Register port selection immediately before PlatformIO's upload action."""

    def before_upload(**kwargs):
        print("\n===== [pre-upload hook] START: select upload port =====")
        # Show how discovery decided, which would otherwise be invisible inside PlatformIO.
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        logger = logging.getLogger("cadmouse")
        previous_level = logger.level
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            configure_upload_port(kwargs["env"], port_selector)
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous_level)
            print("===== [pre-upload hook] END =====\n")

    # VerboseAction replaces SCons' echo of the raw function call.
    env.AddPreAction("upload", env.VerboseAction(before_upload, "Running pre-upload hook"))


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
        primary_port = args.port or identify_ports(args.serial_number)[0]
        if not args.run:
            print(primary_port)
            return 0
        command = [find_pio(args.pio), "run", *pio_args, "--upload-port", primary_port]
        return subprocess.run(command, check=False).returncode
    except (RuntimeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if scons_env is not None:
    register_upload_hook(scons_env)
elif __name__ == "__main__":
    raise SystemExit(main())
