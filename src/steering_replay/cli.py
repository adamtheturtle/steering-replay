"""Compare Codex conversations across prompt variants."""

from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from steering_replay import Turn, replay_conversation

Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
Text = Annotated[str, StringConstraints(min_length=1)]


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
                error = replay_conversation(
                    codex=codex,
                    workspace=workspace,
                    output=output,
                    instructions=instructions,
                    turns=turns,
                )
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
