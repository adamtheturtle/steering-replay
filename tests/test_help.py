"""Tests for the steering-replay help output."""

from click.testing import CliRunner
from pytest_regressions.file_regression import FileRegressionFixture

from steering_replay.cli import main


def test_command_help(file_regression: FileRegressionFixture) -> None:
    """Compare command help with a snapshot updated by pytest --regen-all."""
    result = CliRunner().invoke(
        main, ["--help"], catch_exceptions=False, terminal_width=80
    )

    assert result.exit_code == 0, result.output
    file_regression.check(contents=result.output)
