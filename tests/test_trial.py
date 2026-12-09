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
