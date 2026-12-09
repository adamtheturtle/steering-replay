"""Run prompt variants in separate workspaces and report their results."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from steering_replay._replay import Turn, replay_conversation

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence


@dataclass(frozen=True)
class Scenario:
    """An ordered conversation and its optional source file."""

    name: str
    turns: Sequence[Turn]
    source: Path | None = None


def _component(name: str) -> str:
    if name in {"", ".", ".."} or Path(name).name != name:
        msg = f"Expected a directory name, got {name!r}"
        raise ValueError(msg)
    return name


def replay_batch(  # noqa: PLR0913
    *,
    codex: str,
    results: Path,
    prompts: Mapping[str, str],
    scenarios: Mapping[str, Scenario],
    starter: Path | None = None,
    use_user_config: bool = False,
) -> bool:
    """Replay all variants and save their artifacts in an existing directory.

    Scenario keys name the output subdirectories. An empty key writes a
    standalone scenario directly to the results directory. Return whether
    every variant completed.
    """
    # Flush progress as each replay can take a while.
    print(f"Results: {results}", flush=True)  # noqa: T201
    completed = True
    summary = ["| Scenario | Variant | Replay |", "| --- | --- | --- |"]
    for directory, scenario in scenarios.items():
        target = results / _component(directory) if directory else results
        target.mkdir(exist_ok=True)
        if scenario.source is not None:
            shutil.copyfile(scenario.source, target / "scenario.yml")
        status_by_variant = {}
        for variant, instructions in prompts.items():
            output = target / _component(variant)
            output.mkdir()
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
                    turns=scenario.turns,
                    use_user_config=use_user_config,
                )
            except (OSError, ValueError) as exception:
                error = str(exception)
            success = error is None
            status_by_variant[variant] = success
            completed &= success
            relative = output.relative_to(results).as_posix()
            name = " ".join(scenario.name.split()).replace("|", r"\|")
            status = "Completed" if success else "Failed"
            summary.append(f"| {name} | [{variant}]({relative}/) | {status} |")
            print(f"{relative}: {error or status}", flush=True)  # noqa: T201
        (target / "results.json").write_text(
            json.dumps(status_by_variant, indent=2) + "\n", encoding="utf-8"
        )
    (results / "summary.md").write_text(
        "\n".join(summary) + "\n", encoding="utf-8"
    )
    return completed
