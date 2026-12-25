"""Tests for command-line entry points."""

import argparse
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from redland_forge.app import BuildTUI, _main_impl, parse_arguments
from redland_forge.config import Config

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


def _parse(argv: list) -> argparse.Namespace:
    """Run parse_arguments with the given argument vector."""
    with patch("sys.argv", ["redland-forge"] + argv):
        return parse_arguments()


def test_failure_lines_default_comes_from_config() -> None:
    """--failure-lines defaults to the Config setting."""
    args = _parse(["redland-1.0.tar.gz", "user@host"])
    assert args.failure_lines == Config.FAILURE_SUMMARY_LINES
    assert args.failure_lines == 10


def test_failure_lines_option_is_parsed() -> None:
    """--failure-lines N sets the number of lines to show."""
    args = _parse(["redland-1.0.tar.gz", "user@host", "--failure-lines", "25"])
    assert args.failure_lines == 25


def test_failure_lines_zero_is_allowed() -> None:
    """--failure-lines 0 disables the excerpt and is accepted."""
    args = _parse(["redland-1.0.tar.gz", "user@host", "--failure-lines", "0"])
    assert args.failure_lines == 0


def test_failure_lines_rejects_negative_values() -> None:
    """A negative --failure-lines is an argument error."""
    with pytest.raises(SystemExit) as excinfo:
        _parse(["redland-1.0.tar.gz", "user@host", "--failure-lines", "-1"])
    assert excinfo.value.code == 2


def test_failure_lines_rejects_non_integer() -> None:
    """A non-numeric --failure-lines is an argument error."""
    with pytest.raises(SystemExit) as excinfo:
        _parse(["redland-1.0.tar.gz", "user@host", "--failure-lines", "many"])
    assert excinfo.value.code == 2


def test_main_passes_failure_lines_to_build_tui(tmp_path: Path) -> None:
    """The parsed --failure-lines value is handed to BuildTUI."""
    argv = ["redland-forge", "redland-1.0.tar.gz", "user@host", "--failure-lines", "3"]
    with (
        patch("sys.argv", argv),
        patch("redland_forge.app.BuildTUI") as mock_tui,
        patch("redland_forge.app.logging.basicConfig"),
        patch("redland_forge.app.set_color_mode"),
    ):
        assert _main_impl() == 0

    mock_tui.assert_called_once()
    assert mock_tui.call_args.kwargs["failure_lines"] == 3
    mock_tui.return_value.run.assert_called_once()


def test_build_tui_uses_config_default_when_failure_lines_not_given() -> None:
    """BuildTUI falls back to Config.FAILURE_SUMMARY_LINES when unset."""
    mocked = {
        name: MagicMock()
        for name in [
            "Terminal",
            "ParallelSSHManager",
            "StatisticsManager",
            "LayoutManager",
            "InputHandler",
            "HostVisibilityManager",
            "AutoExitManager",
            "Renderer",
            "BuildSummaryCollector",
        ]
    }
    with (
        patch.multiple("redland_forge.app", **mocked),
        patch(
            "redland_forge.app.get_build_agent_script_path", return_value="/x/agent.py"
        ),
        patch("redland_forge.app.os.path.exists", return_value=True),
        patch("redland_forge.app.os.path.isfile", return_value=True),
        patch.object(BuildTUI, "setup_layout"),
    ):
        BuildTUI(["user@host"], "redland-1.0.tar.gz", cache_enabled=False)
        collector = mocked["BuildSummaryCollector"]
        assert collector.call_args.kwargs["failure_lines"] == (
            Config.FAILURE_SUMMARY_LINES
        )

        collector.reset_mock()
        BuildTUI(
            ["user@host"], "redland-1.0.tar.gz", cache_enabled=False, failure_lines=0
        )
        assert collector.call_args.kwargs["failure_lines"] == 0
