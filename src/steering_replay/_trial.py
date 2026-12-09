"""Try already assembled prompts interactively or with scripted scenarios."""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import mkdtemp
from typing import TYPE_CHECKING, Annotated
from zipfile import ZipFile

import click
import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from steering_replay._batch import Scenario, replay_batch
from steering_replay._replay import Codex, Turn

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

Text = Annotated[str, StringConstraints(min_length=1)]


@dataclass(frozen=True)
class PromptTarget:
    """Rendered prompt variants and an optional ZIP of starter files."""

    configured: str | None
    baseline: str | None
    starter_zip: bytes | None = None


class _ScenarioTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Text
    text: Text


class _ScenarioFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turns: Annotated[list[_ScenarioTurn], Field(min_length=1)]


def _load_scenario(path: Path, speakers: Mapping[str, str | None]) -> Scenario:
    try:
        scenario = _ScenarioFile.model_validate(
            yaml.safe_load(path.read_text(encoding="utf-8"))
        )
        turns = [
            Turn(text=turn.text, speaker=speakers[turn.role])
            for turn in scenario.turns
        ]
    except (ValueError, yaml.YAMLError) as error:
        msg = f"{path}: {error}"
        raise ValueError(msg) from error
    except KeyError as error:
        msg = f"{path}: unknown role {error.args[0]!r}"
        raise ValueError(msg) from error
    return Scenario(name=path.name, turns=turns, source=path)


def try_prompt(
    target: PromptTarget,
    *,
    baseline_only: bool,
    starter: Path | None,
    scenario_paths: Sequence[Path],
    speakers: Mapping[str, str | None],
) -> int:
    """Run Codex interactively or compare role-based YAML scenarios.

    For role-based scenarios, map each allowed role to a speaker label or
    None for an unlabelled message. A starter directory overrides a ZIP.
    """
    codex = shutil.which("codex")
    if codex is None:
        msg = "Install the Codex CLI and make sure codex is on PATH."
        raise ValueError(msg)
    selected = target.baseline if baseline_only else target.configured
    if selected is None:
        msg = "No developer instructions are configured."
        raise ValueError(msg)
    scenarios = {
        f"scenario-{number}"
        if len(scenario_paths) > 1
        else "": _load_scenario(path, speakers)
        for number, path in enumerate(scenario_paths, start=1)
    }
    results = Path(mkdtemp(prefix="steering-replay-")).resolve()
    workspace = results / "starter" if scenarios else results
    workspace.mkdir(exist_ok=True)
    if starter is not None:
        shutil.copytree(starter, workspace, dirs_exist_ok=True)
    elif target.starter_zip is not None:
        with ZipFile(BytesIO(target.starter_zip)) as archive:
            archive.extractall(workspace)

    if scenarios:
        prompts = {}
        if target.baseline is not None:
            prompts["baseline"] = target.baseline
        if not baseline_only:
            prompts["configured"] = selected
        return int(
            not replay_batch(
                codex=Codex(executable=codex, use_user_config=True),
                results=results,
                prompts=prompts,
                scenarios=scenarios,
                starter=workspace,
            )
        )

    # Show the workspace before launching the interactive session.
    click.echo(f"Codex workspace: {workspace}", color=True)
    instructions = json.dumps(selected, ensure_ascii=False)
    # Invoke the Codex executable discovered on PATH.
    return subprocess.run(  # noqa: S603
        [
            codex,
            "-C",
            str(workspace),
            "-s",
            "workspace-write",
            "-c",
            f"developer_instructions={instructions}",
        ],
        check=False,
    ).returncode
