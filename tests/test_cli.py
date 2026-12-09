"""Exercise the replay command with a fake Codex executable."""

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
            for options in ([str(EXAMPLE)], ["suite", str(EXAMPLE)]):
                with self.subTest(options=options):
                    result = CliRunner().invoke(
                        main, options, env={"PATH": empty_path}
                    )
                    self.assertEqual(result.exit_code, 2, result.output)
                    self.assertIn(
                        "Install the Codex CLI and put it on PATH.",
                        result.output,
                    )

    def test_isolates_variants_resumes_threads_and_continues_after_failure(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            fake_codex = directory / "codex"
            fake_codex.write_text(
                f"#!{sys.executable}\n{FAKE_CODEX}", encoding="utf-8"
            )
            fake_codex.chmod(0o755)
            environment = {
                **os.environ,
                "PATH": f"{directory}{os.pathsep}{os.environ['PATH']}",
                "TMPDIR": temporary,
            }
            result = subprocess.run(
                [sys.executable, "-m", "steering_replay.cli", str(EXAMPLE)],
                env=environment,
                cwd=directory,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("One or more replays failed.", result.stderr)
            self.assertIn(
                "baseline: turn 2: Codex exited with status 9", result.stdout
            )
            self.assertIn("revised: Completed", result.stdout)
            (results,) = directory.glob("steering-replay-*")
            summary = (results / "summary.md").read_text(encoding="utf-8")
            self.assertIn("| Failed |", summary)
            self.assertIn("| Completed |", summary)
            revised = results / "preview-and-confirm" / "revised"
            conversation = (revised / "conversation.md").read_text(
                encoding="utf-8"
            )
            self.assertEqual(conversation.count("Simulated reply"), 2)
            transcript = (revised / "transcript.jsonl").read_text(
                encoding="utf-8"
            )
            self.assertEqual(transcript.count('"thread.started"'), 2)
            self.assertTrue((revised / "codex.log").is_file())
            self.assertNotIn(
                "Pacific wren",
                (EXAMPLE.parent / "starter" / "birds.txt").read_text(
                    encoding="utf-8"
                ),
            )


if __name__ == "__main__":
    unittest.main()
