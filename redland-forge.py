#!/usr/bin/python3
"""
Redland Forge Text UI - Entry Point

Thin wrapper script for the parallel build monitoring TUI.
"""

import os
import sys

# Add the src directory to Python path so we can import redland_forge
script_dir = os.path.dirname(os.path.abspath(__file__))
src_dir = os.path.join(script_dir, "src")
if src_dir not in sys.path:
    sys.path.insert(0, src_dir)

from redland_forge.app import _main_impl  # noqa: E402


def main() -> int:
    """Entry point for the redland-forge application."""
    return _main_impl()


if __name__ == "__main__":
    sys.exit(main())
