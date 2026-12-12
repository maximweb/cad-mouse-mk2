#!/usr/bin/env python3
"""Compatibility entry point for the cadmouse CLI; runs from source without installation."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host" / "python" / "cadmouse" / "src"))

from cadmouse.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
