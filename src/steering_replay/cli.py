"""Compare Codex conversations across prompt variants."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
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


class Suite(BaseModel):
    """The variants, scripted conversations, and starter for a replay batch."""

    model_config = ConfigDict(extra="forbid")

    starter: Text | None = None
    variants: Annotated[dict[Slug, list[Text]], Field(min_length=1)]
    scenarios: Annotated[
        dict[Slug, Annotated[list[Turn], Field(min_length=1)]],
        Field(min_length=1),
    ]


@dataclass(frozen=True)
class LoadedSuite:
    """A validated suite with its assembled prompt variants."""

    suite: Suite
    prompts: dict[str, str]


def load_suite(path: Path) -> LoadedSuite:
    """Read a suite and resolve its prompt files."""
    suite = Suite.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    prompts = {
        name: "\n\n".join(
            (path.parent / file).read_text(encoding="utf-8").rstrip()
            for file in files
        )
        for name, files in suite.variants.items()
    }
    return LoadedSuite(suite=suite, prompts=prompts)


def replay(
    codex: str,
    workspace: Path,
    output: Path,
    instructions: str,
    turns: list[Turn],
) -> str | None:
    """Save the conversation and return an error if replay fails."""
    command = [
        codex,
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--json",
        "-c",
        'sandbox_mode="workspace-write"',
        "-c",
        'approval_policy="never"',
        "-c",
        f"developer_instructions={json.dumps(instructions, ensure_ascii=False)}",
    ]
    thread = None
    with (output / "conversation.md").open(
        "w", encoding="utf-8"
    ) as conversation:
        for number, turn in enumerate(turns, start=1):
            arguments = command.copy()
            if thread is not None:
                arguments += ["resume", thread]
            reply = output / f"turn-{number}.txt"
            arguments += ["--output-last-message", str(reply), "-"]
            with (output / f"turn-{number}.log").open("wb") as log:
                result = subprocess.run(
                    arguments,
                    cwd=workspace,
                    input=turn.message(),
                    stdout=subprocess.PIPE,
                    stderr=log,
                    encoding="utf-8",
                    check=False,
                )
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


def main() -> int:
    """Run the requested suite and return its exit status."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", type=Path, help="YAML file with variants and scenarios"
    )
    args = parser.parse_args()
    suite_path = args.suite.resolve()
    try:
        loaded = load_suite(suite_path)
        suite = loaded.suite
        starter = (
            (suite_path.parent / suite.starter).resolve()
            if suite.starter
            else None
        )
        if starter is not None and not starter.is_dir():
            raise ValueError(f"starter directory does not exist: {starter}")
    except (OSError, ValueError, yaml.YAMLError) as error:
        parser.error(str(error))

    codex = shutil.which("codex")
    if codex is None:
        parser.error("Install the Codex CLI and put it on PATH.")

    results = Path(mkdtemp(prefix="steering-replay-")).resolve()
    print(f"Results: {results}", flush=True)
    shutil.copyfile(suite_path, results / "suite.yml")
    failed = False
    summary = ["| Scenario | Variant | Replay |", "| --- | --- | --- |"]
    for scenario, turns in suite.scenarios.items():
        for variant, instructions in loaded.prompts.items():
            relative = Path(scenario) / variant
            output = results / relative
            output.mkdir(parents=True)
            workspace = output / "workspace"
            try:
                if starter is None:
                    workspace.mkdir()
                else:
                    shutil.copytree(starter, workspace, symlinks=True)
                (output / "prompt.txt").write_text(
                    instructions, encoding="utf-8"
                )
                error = replay(codex, workspace, output, instructions, turns)
            except (OSError, ValueError) as exception:
                error = str(exception)
            status = "Failed" if error is not None else "Completed"
            summary.append(
                f"| {scenario} | [{variant}]({relative.as_posix()}/) | {status} |"
            )
            print(f"{scenario}/{variant}: {error or status}", flush=True)
            failed |= error is not None
    (results / "summary.md").write_text(
        "\n".join(summary) + "\n", encoding="utf-8"
    )
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
