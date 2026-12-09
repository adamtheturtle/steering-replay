"""Tests for the steering-replay help output."""

import pytest
from click.testing import CliRunner
from pytest_regressions.file_regression import FileRegressionFixture

from steering_replay.cli import main


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(("--help",), id="root"),
        pytest.param(("suite", "--help"), id="suite"),
        pytest.param(("try", "-h"), id="try"),
    ],
)
def test_command_help(
    arguments: tuple[str, ...], file_regression: FileRegressionFixture
) -> None:
    """Compare command help with snapshots updated by pytest --regen-all."""
    result = CliRunner().invoke(
        main, arguments, catch_exceptions=False, terminal_width=80
    )

    assert result.exit_code == 0, result.output
    file_regression.check(contents=result.output)
