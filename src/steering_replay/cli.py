"""Compare Codex conversations across prompt variants."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated

import click
import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from steering_replay.batch import Scenario, replay_batch
from steering_replay.replay import Turn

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


@click.command(
    "steering-replay", context_settings={"help_option_names": ["-h", "--help"]}
)
@click.argument(
    "suite_path",
    metavar="SUITE",
    type=click.Path(
        exists=True, dir_okay=False, resolve_path=True, path_type=Path
    ),
)
@click.pass_context
def main(context: click.Context, suite_path: Path) -> None:
    """Compare Codex conversations across prompt variants.

    SUITE is a YAML file with variants and scenarios.
    """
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
        raise click.UsageError(str(error)) from error

    codex = shutil.which("codex")
    if codex is None:
        raise click.UsageError("Install the Codex CLI and put it on PATH.")

    results = Path(mkdtemp(prefix="steering-replay-")).resolve()
    shutil.copyfile(suite_path, results / "suite.yml")
    completed = replay_batch(
        codex=codex,
        results=results,
        prompts=loaded.prompts,
        scenarios={
            name: Scenario(name=name, turns=turns)
            for name, turns in suite.scenarios.items()
        },
        starter=starter,
    )
    if not completed:
        context.exit(1)


if __name__ == "__main__":
    main()
