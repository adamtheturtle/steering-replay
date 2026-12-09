"""Check manifest adapters can delegate workspace setup and scenario replay."""

import json
import os
import subprocess
import sys
from pathlib import Path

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

RUN_TRIAL = """
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from steering_replay import PromptTarget, try_prompt

archive = BytesIO()
with ZipFile(archive, "w") as zip_file:
    zip_file.writestr("message.txt", "starter")
target = PromptTarget(configured="configured", baseline="baseline", starter_zip=archive.getvalue())
scenario = Path("scenario.yml")
assert try_prompt(target, baseline_only=False, starter=None,
                  scenario_paths=[scenario, scenario], speakers={"host": "Host", "guest": None}) == 0
assert try_prompt(target, baseline_only=True, starter=None, scenario_paths=[], speakers={}) == 0
"""


def test_runs_batch_and_interactive_from_the_same_zip(tmp_path: Path) -> None:
    """Use the public API with rendered prompts, a ZIP, and custom roles."""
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
    result = subprocess.run(
        [sys.executable, "-c", RUN_TRIAL],
        cwd=tmp_path,
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "TMPDIR": str(tmp_path),
        },
        capture_output=True,
        text=True,
        check=True,
    )
    (summary,) = tmp_path.glob("steering-replay-*/summary.md")
    (starter_file,) = tmp_path.glob("steering-replay-*/message.txt")
    assert result.stdout == (
        f"Results: {summary.parent.resolve()}\n"
        "scenario-1/baseline: Completed\n"
        "scenario-1/configured: Completed\n"
        "scenario-2/baseline: Completed\n"
        "scenario-2/configured: Completed\n"
        f"Codex workspace: {starter_file.parent.resolve()}\n"
    )
    assert result.stderr == ""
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
