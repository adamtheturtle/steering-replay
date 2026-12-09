"""Stand-in Codex CLI for the prepared prompt test."""

import json
import sys
from pathlib import Path

args = sys.argv[1:]
if args[0] == "-C":
    assert (Path(args[1]) / "message.txt").read_text() == "starter"
    assert args[2:] == [
        "-s",
        "workspace-write",
        "-c",
        'developer_instructions="baseline"',
    ]
else:
    workspace = Path.cwd()
    output = workspace.parent
    assert (workspace / "message.txt").read_text() == "starter"
    turn = sys.stdin.read()
    if turn == "Hello again.":
        reply = output / "turn-2.txt"
        assert args[9:] == [
            "resume",
            "test-thread",
            "--output-last-message",
            str(reply),
            "-",
        ]
    else:
        assert turn == "Host:\n\nSay hello."
        reply = output / "turn-1.txt"
        assert args[9:] == ["--output-last-message", str(reply), "-"]
    reply.write_text("Hello.")
    sys.stdout.write(
        json.dumps({"type": "thread.started", "thread_id": "test-thread"})
        + "\n"
    )
