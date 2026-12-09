"""Check workspace setup and scenario replay from prepared inputs."""

import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

import pytest
from click.testing import CliRunner

from steering_replay.cli import main

_USAGE_ERROR = 2


@pytest.mark.parametrize(
    ("options", "error"),
    [
        (
            ["--baseline-only"],
            "when --baseline-only is set, --baseline is required",
        ),
        (
            [],
            "when --baseline-only is not set, --configured is required",
        ),
    ],
)
def test_requires_the_selected_prompt(options: list[str], error: str) -> None:
    """Report missing trial options as a Click usage error."""
    result = CliRunner().invoke(main, ["try", *options])
    assert result.exit_code == _USAGE_ERROR, result.output
    expected = (
        "Usage: steering-replay try [OPTIONS]\n"
        "Try 'steering-replay try --help' for help.\n\n"
        f"Error: {error}\n"
    )
    assert result.output in (expected, expected.replace("--help", "-h"))


def test_starter_options_are_mutually_exclusive(tmp_path: Path) -> None:
    """Reject a trial with both a starter directory and a ZIP."""
    prompt = tmp_path / "prompt.txt"
    prompt.touch()
    archive = tmp_path / "starter.zip"
    archive.touch()
    result = CliRunner().invoke(
        main,
        [
            "try",
            "--configured",
            str(prompt),
            "--starter",
            str(tmp_path),
            "--starter-zip",
            str(archive),
        ],
    )
    assert result.exit_code == _USAGE_ERROR, result.output
    assert result.output.endswith(
        "Error: the following parameters are mutually exclusive:\n"
        "  --starter\n"
        "  --starter-zip\n\n"
    )


def test_runs_batch_and_interactive_from_the_same_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Use the CLI with rendered prompts, a ZIP, and custom roles."""
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        + Path(__file__)
        .with_name("fake_codex_trial.py")
        .read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    scenario = tmp_path / "scenario.yml"
    scenario.write_text(
        """
turns:
  - role: host
    text: Say hello.
  - role: guest
    text: Hello again.
""",
        encoding="utf-8",
    )
    (tmp_path / "configured.txt").write_text("configured", encoding="utf-8")
    (tmp_path / "baseline.txt").write_text("baseline", encoding="utf-8")
    with ZipFile(tmp_path / "starter.zip", "w") as archive:
        archive.writestr("message.txt", "starter")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    runner = CliRunner(env={"PATH": str(tmp_path)})
    command = [
        "try",
        "--baseline",
        str(tmp_path / "baseline.txt"),
        "--starter-zip",
        str(tmp_path / "starter.zip"),
    ]
    batch = runner.invoke(
        main,
        [
            *command,
            "--configured",
            str(tmp_path / "configured.txt"),
            "--scenario",
            str(scenario),
            "--scenario",
            str(scenario),
            "--speaker",
            "host=Host",
            "--speaker",
            "guest",
        ],
    )
    assert batch.exit_code == 0, batch.output
    result = runner.invoke(main, [*command, "--baseline-only"])
    assert result.exit_code == 0, result.output
    (starter_file,) = tmp_path.glob("steering-replay-*/message.txt")
    assert (
        result.output == f"Codex workspace: {starter_file.parent.resolve()}\n"
    )
    (summary,) = tmp_path.glob("steering-replay-*/summary.md")
    assert batch.output == (
        f"Results: {summary.parent.resolve()}\n"
        "scenario-1/baseline: Completed\n"
        "scenario-1/configured: Completed\n"
        "scenario-2/baseline: Completed\n"
        "scenario-2/configured: Completed\n"
    )
    for name in ("scenario-1", "scenario-2"):
        folder = summary.parent / name
        assert (folder / "scenario.yml").read_bytes() == scenario.read_bytes()
        assert json.loads((folder / "results.json").read_text()) == {
            "baseline": True,
            "configured": True,
        }
        assert (folder / "baseline" / "prompt.txt").read_text() == "baseline"
        assert (
            folder / "configured" / "prompt.txt"
        ).read_text() == "configured"
