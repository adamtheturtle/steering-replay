"""Replay a scripted conversation against Codex."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

Text = Annotated[str, StringConstraints(min_length=1)]


class Turn(BaseModel):
    """One user message in a scripted conversation."""

    model_config = ConfigDict(extra="forbid")

    text: Text
    # Conversation YAML may omit the speaker.
    speaker: Text | None = None  # noqa: NOD001

    def message(self) -> str:
        """Render the turn with its optional speaker label."""
        if self.speaker is None:
            return self.text
        return f"{self.speaker}:\n\n{self.text}"


@dataclass(frozen=True)
class Codex:
    """A Codex executable and its replay configuration policy."""

    executable: str
    use_user_config: bool


def replay_conversation(
    *,
    codex: Codex,
    workspace: Path,
    output: Path,
    instructions: str,
    turns: Sequence[Turn],
) -> str | None:
    """Replay turns in an existing workspace and save artifacts to output.

    Use an empty output directory for each replay. Return an error message if
    Codex fails to complete a turn, or None when all turns complete.
    """
    encoded_instructions = json.dumps(instructions, ensure_ascii=False)
    command = [
        codex.executable,
        "exec",
        "--skip-git-repo-check",
        "--json",
        "-c",
        'sandbox_mode="workspace-write"',
        "-c",
        'approval_policy="never"',
        "-c",
        f"developer_instructions={encoded_instructions}",
    ]
    if not codex.use_user_config:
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
                # The caller resolves the Codex executable.
                result = subprocess.run(  # noqa: S603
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
                return (
                    f"turn {number}: Codex exited with status "
                    f"{result.returncode}"
                )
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
