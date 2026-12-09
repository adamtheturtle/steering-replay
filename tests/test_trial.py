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
    assert 'developer_instructions="baseline"' in args
else:
    assert Path("message.txt").read_text() == "starter"
    turn = sys.stdin.read()
    if "resume" in args:
        assert args[args.index("resume") + 1] == "test-thread"
        assert turn == "Hello again."
    else:
        assert turn == "Host:\\n\\nSay hello."
    Path(args[args.index("--output-last-message") + 1]).write_text("Hello.")
    print(json.dumps({"type": "thread.started", "thread_id": "test-thread"}))
"""


def test_trial_is_visible_in_click_help() -> None:
    """Expose the trial as a discoverable Click subcommand."""
    result = CliRunner().invoke(main, ["--help"])
    assert result.exit_code == 0, result.output
    assert "Run a trial from prompt files" in result.output

    result = CliRunner().invoke(main, ["try", "-h"])
    assert result.exit_code == 0, result.output
    assert "--starter-zip" in result.output


def test_baseline_only_requires_a_baseline_file() -> None:
    """Report missing trial options as a Click usage error."""
    result = CliRunner().invoke(main, ["try", "--baseline-only"])
    assert result.exit_code == 2, result.output
    assert "--baseline is required" in result.stderr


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
    subprocess.run(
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
    assert "Codex workspace:" in result.stdout
    (summary,) = tmp_path.glob("steering-replay-*/summary.md")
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
