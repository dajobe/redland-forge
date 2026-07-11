"""Tests for command-line entry points."""

import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from redland_forge.app import _main_impl


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_main_preserves_successful_argparse_exit() -> None:
    """Help and version requests should be successful."""
    with patch("redland_forge.app.parse_arguments", side_effect=SystemExit(0)):
        assert _main_impl() == 0


def test_main_preserves_argparse_error_exit() -> None:
    """Invalid arguments should retain argparse's failure status."""
    with patch("redland_forge.app.parse_arguments", side_effect=SystemExit(2)):
        assert _main_impl() == 2


def test_launcher_uses_uv_project_from_another_directory(tmp_path: Path) -> None:
    """The repository launcher should use its project, not the caller's Python."""
    project_dir = tmp_path / "redland-forge"
    project_dir.mkdir()
    launcher = project_dir / "redland-forge"
    shutil.copy2(PROJECT_ROOT / "redland-forge", launcher)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_uv = bin_dir / "uv"
    fake_uv.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n", encoding="utf-8")
    fake_uv.chmod(0o755)

    caller_dir = tmp_path / "caller"
    caller_dir.mkdir()
    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"

    result = subprocess.run(
        [str(launcher), "--help"],
        cwd=caller_dir,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )

    assert result.stdout.splitlines() == [
        "run",
        "--project",
        str(project_dir),
        "--frozen",
        "redland-forge",
        "--help",
    ]
