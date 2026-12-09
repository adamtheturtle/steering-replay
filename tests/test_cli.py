"""Exercise the replay command with a fake Codex executable."""

import sys
import tempfile
from pathlib import Path

from click.testing import CliRunner
from pytest import MonkeyPatch

from steering_replay.cli import main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "suite.yml"

FAKE_CODEX = """import json
import sys
from pathlib import Path

args = sys.argv[1:]
workspace = Path.cwd()
instructions = next(arg for arg in args if arg.startswith("developer_instructions="))
thread = workspace.parent.name + "-thread"
turn = sys.stdin.read()
birds = workspace / "birds.txt"
reply = Path(args[args.index("--output-last-message") + 1])

if "Now make" in turn:
    assert args[args.index("resume") + 1] == thread
    assert birds.read_text().endswith("Pacific wren\\n")
    if "explicit approval" not in instructions:
        sys.exit(9)
else:
    assert "resume" not in args
    assert "Pacific wren" not in birds.read_text()
    with birds.open("a") as file:
        file.write("Pacific wren\\n")

reply.write_text("Simulated reply")
print(json.dumps({"type": "thread.started", "thread_id": thread}))
"""


def test_missing_codex_is_a_usage_error(tmp_path: Path) -> None:
    """Report a missing Codex executable as a Click usage error."""
    result = CliRunner().invoke(
        main, [str(EXAMPLE)], env={"PATH": str(tmp_path)}
    )

    assert result.exit_code == 2, result.output
    assert "Install the Codex CLI and put it on PATH." in result.output


def test_isolates_variants_resumes_threads_and_continues_after_failure(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    """Run both prompt variants and report failures without stopping the suite."""
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n{FAKE_CODEX}", encoding="utf-8"
    )
    fake_codex.chmod(0o755)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))

    result = CliRunner().invoke(
        main, [str(EXAMPLE)], env={"PATH": str(tmp_path)}
    )

    assert result.exit_code == 1, result.output
    assert "One or more replays failed." in result.output
    assert "baseline: turn 2: Codex exited with status 9" in result.output
    assert "revised: Completed" in result.output
    (results,) = tmp_path.glob("steering-replay-*")
    summary = (results / "summary.md").read_text(encoding="utf-8")
    assert "| Failed |" in summary
    assert "| Completed |" in summary

    scenario = results / "preview-and-confirm"
    baseline = (EXAMPLE.parent / "base.md").read_text(encoding="utf-8")
    addition = (EXAMPLE.parent / "no-unsolicited-edits.md").read_text(
        encoding="utf-8"
    )
    assert (scenario / "baseline" / "prompt.txt").read_text(
        encoding="utf-8"
    ) == baseline.rstrip()
    revised = scenario / "revised"
    assert (revised / "prompt.txt").read_text(encoding="utf-8") == (
        f"{baseline.rstrip()}\n\n{addition.rstrip()}"
    )
    conversation = (revised / "conversation.md").read_text(encoding="utf-8")
    assert conversation.count("Simulated reply") == 2
    transcript = (revised / "transcript.jsonl").read_text(encoding="utf-8")
    assert transcript.count('"thread.started"') == 2
    assert (revised / "codex.log").is_file()
    assert "Pacific wren" not in (
        EXAMPLE.parent / "starter" / "birds.txt"
    ).read_text(encoding="utf-8")
