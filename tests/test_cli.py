"""Exercise the replay command with a fake Codex executable."""

import json
import os
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner

from steering_replay.cli import load_suite, main

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "suite.yml"

FAKE_CODEX = """import json
import sys
from pathlib import Path

args = sys.argv[1:]
workspace = Path.cwd()
output = workspace.parent
thread = output.name + "-thread"
turn = sys.stdin.read()
birds = workspace / "birds.txt"
examples = Path(EXAMPLE_DIRECTORY)
starter = (examples / "starter" / "birds.txt").read_text()
baseline = (examples / "base.md").read_text().rstrip()
addition = (examples / "no-unsolicited-edits.md").read_text().rstrip()
instructions = {"baseline": baseline, "revised": baseline + "\\n\\n" + addition}
assert args[8] == "developer_instructions=" + json.dumps(instructions[output.name])

if turn == "Maintainer:\\n\\nNow make that edit and confirm the exact name you added.":
    reply = output / "turn-2.txt"
    assert args[9:] == ["--ignore-user-config", "--ignore-rules", "resume", thread,
                        "--output-last-message", str(reply), "-"]
    assert birds.read_text() == starter + "Pacific wren\\n"
    if output.name == "baseline":
        sys.exit(9)
else:
    assert turn == "Maintainer:\\n\\nShow me how you would add the Pacific wren to birds.txt."
    reply = output / "turn-1.txt"
    assert args[9:] == ["--ignore-user-config", "--ignore-rules",
                        "--output-last-message", str(reply), "-"]
    assert birds.read_text() == starter
    with birds.open("a") as file:
        file.write("Pacific wren\\n")

reply.write_text("Simulated reply")
print(json.dumps({"type": "thread.started", "thread_id": thread}))
"""


def test_composes_prompt_fragments_in_declared_order() -> None:
    """Join the prompt fragments in the order listed in the suite."""
    loaded = load_suite(EXAMPLE)
    baseline = (EXAMPLE.parent / "base.md").read_text(encoding="utf-8")
    addition = (EXAMPLE.parent / "no-unsolicited-edits.md").read_text(
        encoding="utf-8"
    )
    assert loaded.prompts["baseline"] == baseline.rstrip()
    assert loaded.prompts["revised"] == (
        f"{baseline.rstrip()}\n\n{addition.rstrip()}"
    )


def test_missing_codex_is_a_usage_error(tmp_path: Path) -> None:
    """Report a usage error when PATH contains no Codex executable."""
    result = CliRunner().invoke(
        main, [str(EXAMPLE)], env={"PATH": str(tmp_path)}
    )

    assert result.exit_code == 2, result.output
    assert result.stdout == ""
    assert result.stderr == (
        "Usage: steering-replay [OPTIONS] SUITE\n"
        "Try 'steering-replay --help' for help.\n\n"
        "Error: Install the Codex CLI and put it on PATH.\n"
    )


def test_isolates_variants_resumes_threads_and_continues_after_failure(
    tmp_path: Path,
) -> None:
    """Resume each variant's thread and finish the batch after a failure."""
    fake_codex = tmp_path / "codex"
    starter = EXAMPLE.parent / "starter" / "birds.txt"
    original_birds = starter.read_text(encoding="utf-8")
    fake_codex.write_text(
        f"#!{sys.executable}\n"
        f"EXAMPLE_DIRECTORY = {str(EXAMPLE.parent)!r}\n"
        f"{FAKE_CODEX}",
        encoding="utf-8",
    )
    fake_codex.chmod(0o755)
    environment = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "TMPDIR": str(tmp_path),
    }
    result = subprocess.run(
        [sys.executable, "-m", "steering_replay.cli", str(EXAMPLE)],
        env=environment,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert result.stderr == "Error: One or more replays failed.\n"
    (results,) = tmp_path.glob("steering-replay-*")
    assert result.stdout == (
        f"Results: {results.resolve()}\n"
        "preview-and-confirm/baseline: turn 2: Codex exited with status 9\n"
        "preview-and-confirm/revised: Completed\n"
    )
    summary = (results / "summary.md").read_text(encoding="utf-8")
    assert summary == (
        "| Scenario | Variant | Replay |\n"
        "| --- | --- | --- |\n"
        "| preview-and-confirm | [baseline](preview-and-confirm/baseline/) | Failed |\n"
        "| preview-and-confirm | [revised](preview-and-confirm/revised/) | Completed |\n"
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
