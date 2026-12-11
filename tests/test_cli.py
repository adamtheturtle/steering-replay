"""Exercise the replay command with a fake Codex executable."""

import json
import sys
import tempfile
from pathlib import Path

import pytest
from click.testing import CliRunner

from steering_replay.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "suite.yml"


def test_missing_codex_is_a_usage_error(tmp_path: Path) -> None:
    """Report a missing Codex executable as a Click usage error."""
    result = CliRunner().invoke(
        main,
        ["suite", str(EXAMPLE)],
        prog_name="steering-replay",
        env={"PATH": str(tmp_path)},
    )

    usage_error = 2
    assert result.exit_code == usage_error, result.output
    expected = (
        "Usage: steering-replay suite [OPTIONS] SUITE\n"
        "Try 'steering-replay suite --help' for help.\n\n"
        "Error: Install the Codex CLI and put it on PATH.\n"
    )
    assert result.output in (expected, expected.replace("--help", "-h"))


def test_isolates_variants_resumes_threads_and_continues_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Report replay failures and continue the suite."""
    fake_codex = tmp_path / "codex"
    starter = EXAMPLE.parent / "starter" / "birds.txt"
    original_birds = starter.read_text(encoding="utf-8")
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        + Path(__file__)
        .with_name("fake_codex_suite.py")
        .read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    result = CliRunner().invoke(
        main,
        ["suite", str(EXAMPLE)],
        prog_name="steering-replay",
        env={
            "PATH": str(tmp_path),
            "STEERING_REPLAY_EXAMPLES": str(EXAMPLE.parent),
        },
    )

    assert result.exit_code == 1, result.output
    (results,) = tmp_path.glob("steering-replay-*")
    assert result.output == (
        f"Results: {results.resolve()}\n"
        "preview-and-confirm/baseline: turn 2: Codex exited with status 9\n"
        "preview-and-confirm/revised: Completed\n"
        "Error: One or more replays failed.\n"
    )
    summary = (results / "summary.md").read_text(encoding="utf-8")
    assert summary == (
        "| Scenario | Variant | Replay |\n"
        "| --- | --- | --- |\n"
        "| preview-and-confirm | [baseline](preview-and-confirm/baseline/)"
        " | Failed |\n"
        "| preview-and-confirm | [revised](preview-and-confirm/revised/)"
        " | Completed |\n"
    )
    revised = results / "preview-and-confirm" / "revised"
    conversation = (revised / "conversation.md").read_text(encoding="utf-8")
    assert conversation == (
        "## Turn 1\n\nMaintainer:\n\n"
        "Show me how you would add the Pacific wren to birds.txt.\n\n"
        "### Codex\n\nSimulated reply\n\n"
        "## Turn 2\n\nMaintainer:\n\n"
        "Now make that edit and confirm the exact name you added.\n\n"
        "### Codex\n\nSimulated reply\n\n"
    )
    transcript = (revised / "transcript.jsonl").read_text(encoding="utf-8")
    event = {"type": "thread.started", "thread_id": "revised-thread"}
    assert transcript == (json.dumps(event) + "\n") * 2
    assert (revised / "codex.log").is_file()
    assert starter.read_text(encoding="utf-8") == original_birds
