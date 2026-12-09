"""Check workspace setup and scenario replay from prepared inputs."""

import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from click.testing import CliRunner

from steering_replay.cli import main

FAKE_CODEX = """
import json
import sys
from pathlib import Path

args = sys.argv[1:]
if args[0] == "-C":
    assert (Path(args[1]) / "message.txt").read_text() == "starter"
    assert args[2:] == ["-s", "workspace-write", "-c", 'developer_instructions="baseline"']
else:
    workspace = Path.cwd()
    output = workspace.parent
    assert (workspace / "message.txt").read_text() == "starter"
    turn = sys.stdin.read()
    if turn == "Hello again.":
        reply = output / "turn-2.txt"
        assert args[9:] == ["resume", "test-thread", "--output-last-message", str(reply), "-"]
    else:
        assert turn == "Host:\\n\\nSay hello."
        reply = output / "turn-1.txt"
        assert args[9:] == ["--output-last-message", str(reply), "-"]
    reply.write_text("Hello.")
    print(json.dumps({"type": "thread.started", "thread_id": "test-thread"}))
"""


def test_trial_is_visible_in_click_help() -> None:
    """Expose the trial as a discoverable Click subcommand."""
    result = CliRunner().invoke(main, ["--help"], terminal_width=80)
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout == (
        "Usage: steering-replay [OPTIONS] COMMAND [ARGS]...\n\n"
        "  Compare Codex conversations across prompt variants.\n\n"
        "Options:\n"
        "  -h, --help  Show this message and exit.\n\n"
        "Commands:\n"
        "  suite  Replay the prompt variants and scenarios defined in SUITE.\n"
        "  try    Run a trial from prompt files and optional scenarios.\n"
    )

    result = CliRunner().invoke(main, ["try", "-h"], terminal_width=80)
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert result.stdout == (
        "Usage: steering-replay try [OPTIONS]\n\n"
        "  Run a trial from prompt files and optional scenarios.\n\n"
        "Options:\n"
        "  --configured FILE       Configured prompt file.\n"
        "  --baseline FILE         Baseline prompt file.\n"
        "  --baseline-only\n"
        "  --starter DIRECTORY     Starter directory.\n"
        "  --starter-zip FILE      Starter ZIP.\n"
        "  --scenario FILE\n"
        "  --speaker ROLE[=LABEL]  Map a scenario role to a label, or leave it\n"
        "                          unlabelled.\n"
        "  -h, --help              Show this message and exit.\n"
    )


def test_baseline_only_requires_a_baseline_file() -> None:
    """Report missing trial options as a Click usage error."""
    result = CliRunner().invoke(main, ["try", "--baseline-only"])
    assert result.exit_code == 2, result.output
    assert result.stdout == ""
    assert result.stderr == (
        "Usage: steering-replay try [OPTIONS]\n"
        "Try 'steering-replay try --help' for help.\n\n"
        "Error: --baseline is required with --baseline-only.\n"
    )


def test_runs_batch_and_interactive_from_the_same_zip(tmp_path: Path) -> None:
    """Use the CLI with rendered prompts, a ZIP, and custom roles."""
    fake_codex = tmp_path / "codex"
    fake_codex.write_text(
        f"#!{sys.executable}\n{FAKE_CODEX}", encoding="utf-8"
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
    command = [
        sys.executable,
        "-m",
        "steering_replay.cli",
        "try",
        "--baseline",
        "baseline.txt",
        "--starter-zip",
        "starter.zip",
    ]
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "TMPDIR": str(tmp_path),
    }
    batch = subprocess.run(
        [
            *command,
            "--configured",
            "configured.txt",
            "--scenario",
            scenario.name,
            "--scenario",
            scenario.name,
            "--speaker",
            "host=Host",
            "--speaker",
            "guest",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    result = subprocess.run(
        [*command, "--baseline-only"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    (starter_file,) = tmp_path.glob("steering-replay-*/message.txt")
    assert (
        result.stdout == f"Codex workspace: {starter_file.parent.resolve()}\n"
    )
    assert result.stderr == ""
    (summary,) = tmp_path.glob("steering-replay-*/summary.md")
    assert batch.stdout == (
        f"Results: {summary.parent.resolve()}\n"
        "scenario-1/baseline: Completed\n"
        "scenario-1/configured: Completed\n"
        "scenario-2/baseline: Completed\n"
        "scenario-2/configured: Completed\n"
    )
    assert batch.stderr == ""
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
