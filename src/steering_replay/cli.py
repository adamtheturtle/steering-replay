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

from steering_replay import _batch, _replay

_Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
_Text = Annotated[str, StringConstraints(min_length=1)]


class _Suite(BaseModel):
    """The variants, scripted conversations, and starter for a replay batch."""

    model_config = ConfigDict(extra="forbid")

    # A suite without a starter begins in an empty workspace.
    starter: _Text | None = None  # noqa: NOD001
    variants: Annotated[dict[_Slug, list[_Text]], Field(min_length=1)]
    scenarios: Annotated[
        dict[_Slug, Annotated[list[_replay.Turn], Field(min_length=1)]],
        Field(min_length=1),
    ]


@dataclass(frozen=True)
class _LoadedSuite:
    """A validated suite with its assembled prompt variants."""

    suite: _Suite
    prompts: dict[str, str]


def _load_suite(path: Path) -> _LoadedSuite:
    """Read a suite and resolve its prompt files."""
    suite = _Suite.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
    prompts = {
        name: "\n\n".join(
            (path.parent / file).read_text(encoding="utf-8").rstrip()
            for file in files
        )
        for name, files in suite.variants.items()
    }
    return _LoadedSuite(suite=suite, prompts=prompts)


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
def main(suite_path: Path) -> None:
    """Compare Codex conversations across prompt variants.

    SUITE is a YAML file with variants and scenarios.
    """
    try:
        loaded = _load_suite(suite_path)
        suite = loaded.suite
        starter = (
            (suite_path.parent / suite.starter).resolve()
            if suite.starter is not None
            else None
        )
        if starter is not None and not starter.is_dir():
            msg = f"starter directory does not exist: {starter}"
            raise click.UsageError(msg)
    except (OSError, ValueError, yaml.YAMLError) as error:
        raise click.UsageError(str(error)) from error

    codex = shutil.which("codex")
    if codex is None:
        msg = "Install the Codex CLI and put it on PATH."
        raise click.UsageError(msg)

    results = Path(mkdtemp(prefix="steering-replay-")).resolve()
    shutil.copyfile(suite_path, results / "suite.yml")
    completed = _batch.replay_batch(
        codex=_replay.Codex(executable=codex, use_user_config=False),
        results=results,
        prompts=loaded.prompts,
        scenarios={
            name: _batch.Scenario(name=name, turns=turns, source=None)
            for name, turns in suite.scenarios.items()
        },
        starter=starter,
    )
    if not completed:
        msg = "One or more replays failed."
        raise click.ClickException(msg)


if __name__ == "__main__":
    main()
