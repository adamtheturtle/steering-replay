"""Stand-in Codex CLI for the suite test."""

import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]
workspace = Path.cwd()
output = workspace.parent
thread = output.name + "-thread"
turn = sys.stdin.read()
birds = workspace / "birds.txt"
examples = Path(os.environ["STEERING_REPLAY_EXAMPLES"])
starter = (examples / "starter" / "birds.txt").read_text()
baseline = (examples / "base.md").read_text().rstrip()
addition = (examples / "no-unsolicited-edits.md").read_text().rstrip()
instructions = {
    "baseline": baseline,
    "revised": baseline + "\n\n" + addition,
}
encoded_instructions = json.dumps(instructions[output.name])
assert args[8] == "developer_instructions=" + encoded_instructions

confirmation = (
    "Maintainer:\n\nNow make that edit and confirm the exact name you added."
)
if turn == confirmation:
    reply = output / "turn-2.txt"
    assert args[9:] == [
        "--ignore-user-config",
        "--ignore-rules",
        "resume",
        thread,
        "--output-last-message",
        str(reply),
        "-",
    ]
    assert birds.read_text() == starter + "Pacific wren\n"
    if output.name == "baseline":
        sys.exit(9)
else:
    assert turn == (
        "Maintainer:\n\n"
        "Show me how you would add the Pacific wren to birds.txt."
    )
    reply = output / "turn-1.txt"
    assert args[9:] == [
        "--ignore-user-config",
        "--ignore-rules",
        "--output-last-message",
        str(reply),
        "-",
    ]
    assert birds.read_text() == starter
    with birds.open("a") as file:
        file.write("Pacific wren\n")

reply.write_text("Simulated reply")
sys.stdout.write(
    json.dumps({"type": "thread.started", "thread_id": thread}) + "\n"
)
