"""Replay a scripted conversation against Codex."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1)]


class Turn(BaseModel):
    """One user message in a scripted conversation."""

    model_config = ConfigDict(extra="forbid")

    text: Text
    speaker: Text | None = None

    def message(self) -> str:
        """Render the turn with its optional speaker label."""
        if self.speaker is None:
            return self.text
        return f"{self.speaker}:\n\n{self.text}"


def replay_conversation(
    *,
    codex: str,
    workspace: Path,
    output: Path,
    instructions: str,
    turns: Sequence[Turn],
    use_user_config: bool = False,
) -> str | None:
    """Replay turns in an existing workspace and save artifacts to output.

    Use an empty output directory for each replay. Return an error message if
    Codex fails to complete a turn, or None when all turns complete.
    """
    command = [
        codex,
        "exec",
        "--skip-git-repo-check",
        "--json",
        "-c",
        'sandbox_mode="workspace-write"',
        "-c",
        'approval_policy="never"',
        "-c",
        f"developer_instructions={json.dumps(instructions, ensure_ascii=False)}",
    ]
    if not use_user_config:
        command.extend(("--ignore-user-config", "--ignore-rules"))
    thread = None
    with (
        (output / "conversation.md").open(
            "w", encoding="utf-8"
        ) as conversation,
        (output / "transcript.jsonl").open(
            "w", encoding="utf-8"
        ) as transcript,
        (output / "codex.log").open("wb") as codex_log,
    ):
        for number, turn in enumerate(turns, start=1):
            arguments = command.copy()
            if thread is not None:
                arguments += ["resume", thread]
            reply = output / f"turn-{number}.txt"
            arguments += ["--output-last-message", str(reply), "-"]
            log_path = output / f"turn-{number}.log"
            with log_path.open("wb") as log:
                result = subprocess.run(
                    arguments,
                    cwd=workspace,
                    input=turn.message(),
                    stdout=subprocess.PIPE,
                    stderr=log,
                    encoding="utf-8",
                    check=False,
                )
            with log_path.open("rb") as log:
                shutil.copyfileobj(log, codex_log)
            transcript.write(result.stdout)
            (output / f"turn-{number}.jsonl").write_text(
                result.stdout, encoding="utf-8"
            )
            conversation.write(f"## Turn {number}\n\n{turn.message()}\n\n")
            if result.returncode:
                return f"turn {number}: Codex exited with status {result.returncode}"
            if not reply.is_file():
                return f"turn {number}: Codex produced no final reply"
            conversation.write(
                f"### Codex\n\n{reply.read_text(encoding='utf-8')}\n\n"
            )
            if thread is None and number < len(turns):
                for line in result.stdout.splitlines():
                    event = json.loads(line)
                    if (
                        isinstance(event, dict)
                        and event.get("type") == "thread.started"
                    ):
                        thread = event.get("thread_id")
                        break
                if not isinstance(thread, str) or not thread:
                    return "turn 1: Codex produced no thread ID"
    return None
