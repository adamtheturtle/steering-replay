"""Exercise the replay command with a fake Codex executable."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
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


class ReplayTest(unittest.TestCase):
    """Check workspace isolation and resumed turns through the CLI."""

    def test_composes_prompt_fragments_in_declared_order(self) -> None:
        loaded = load_suite(EXAMPLE)
        baseline = (EXAMPLE.parent / "base.md").read_text(encoding="utf-8")
        addition = (EXAMPLE.parent / "no-unsolicited-edits.md").read_text(
            encoding="utf-8"
        )
        self.assertEqual(loaded.prompts["baseline"], baseline.rstrip())
        self.assertEqual(
            loaded.prompts["revised"],
            f"{baseline.rstrip()}\n\n{addition.rstrip()}",
        )

    def test_missing_codex_is_a_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as empty_path:
            result = CliRunner().invoke(
                main, ["suite", str(EXAMPLE)], env={"PATH": empty_path}
            )

        self.assertEqual(result.exit_code, 2, result.output)
        self.assertEqual(result.stdout, "")
        self.assertEqual(
            result.stderr,
            "Usage: steering-replay suite [OPTIONS] SUITE\n"
            "Try 'steering-replay suite --help' for help.\n\n"
            "Error: Install the Codex CLI and put it on PATH.\n",
        )

    def test_isolates_variants_resumes_threads_and_continues_after_failure(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fake_codex = directory / "codex"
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
                "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
                "TMPDIR": temporary,
            }
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "steering_replay.cli",
                    "suite",
                    str(EXAMPLE),
                ],
                env=environment,
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(
                result.stderr, "Error: One or more replays failed.\n"
            )
            (results,) = directory.glob("steering-replay-*")
            self.assertEqual(
                result.stdout,
                f"Results: {results.resolve()}\n"
                "preview-and-confirm/baseline: turn 2: Codex exited with status 9\n"
                "preview-and-confirm/revised: Completed\n",
            )
            summary = (results / "summary.md").read_text(encoding="utf-8")
            self.assertEqual(
                summary,
                "| Scenario | Variant | Replay |\n"
                "| --- | --- | --- |\n"
                "| preview-and-confirm | [baseline](preview-and-confirm/baseline/) | Failed |\n"
                "| preview-and-confirm | [revised](preview-and-confirm/revised/) | Completed |\n",
            )
            revised = results / "preview-and-confirm" / "revised"
            conversation = (revised / "conversation.md").read_text(
                encoding="utf-8"
            )
            self.assertEqual(
                conversation,
                "## Turn 1\n\nMaintainer:\n\n"
                "Show me how you would add the Pacific wren to birds.txt.\n\n"
                "### Codex\n\nSimulated reply\n\n"
                "## Turn 2\n\nMaintainer:\n\n"
                "Now make that edit and confirm the exact name you added.\n\n"
                "### Codex\n\nSimulated reply\n\n",
            )
            transcript = (revised / "transcript.jsonl").read_text(
                encoding="utf-8"
            )
            event = {"type": "thread.started", "thread_id": "revised-thread"}
            self.assertEqual(transcript, (json.dumps(event) + "\n") * 2)
            self.assertTrue((revised / "codex.log").is_file())
            self.assertEqual(
                starter.read_text(encoding="utf-8"), original_birds
            )


if __name__ == "__main__":
    unittest.main()
