"""Compare Codex conversations across prompt variants."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated
from zipfile import BadZipFile

import click
import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from steering_replay import _batch, _replay, _trial

_Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$")]
_Text = Annotated[str, StringConstraints(min_length=1)]


class _Suite(BaseModel):
    """The variants, scripted conversations, and starter for a replay batch."""

    model_config = ConfigDict(extra="forbid")

    starter: _Text | None = None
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


@click.group(
    "steering-replay",
    context_settings={"help_option_names": ["-h", "--help"]},
)
def main() -> None:
    """Compare Codex conversations across prompt variants."""


@main.command("suite")
@click.argument(
    "suite_path",
    metavar="SUITE",
    type=click.Path(
        exists=True, dir_okay=False, resolve_path=True, path_type=Path
    ),
)
def _run_suite(suite_path: Path) -> None:
    """Replay the prompt variants and scenarios defined in SUITE.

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
        codex=_replay.Codex(executable=codex),
        results=results,
        prompts=loaded.prompts,
        scenarios={
            name: _batch.Scenario(name=name, turns=turns)
            for name, turns in suite.scenarios.items()
        },
        starter=starter,
    )
    if not completed:
        msg = "One or more replays failed."
        raise click.ClickException(msg)


_PROMPT_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)


@main.command("try")
@click.option(
    "--configured", type=_PROMPT_FILE, help="Configured prompt file."
)
@click.option("--baseline", type=_PROMPT_FILE, help="Baseline prompt file.")
@click.option("--baseline-only", is_flag=True)
@click.option(
    "--starter",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Starter directory.",
)
@click.option("--starter-zip", type=_PROMPT_FILE, help="Starter ZIP.")
@click.option("--scenario", type=_PROMPT_FILE, multiple=True)
@click.option(
    "--speaker",
    multiple=True,
    metavar="ROLE[=LABEL]",
    help="Map a scenario role to a label, or leave it unlabelled.",
)
def _run_trial(  # noqa: PLR0913 - One parameter per Click option.
    *,
    configured: Path | None,
    baseline: Path | None,
    baseline_only: bool,
    starter: Path | None,
    starter_zip: Path | None,
    scenario: tuple[Path, ...],
    speaker: tuple[str, ...],
) -> None:
    """Run a trial from prompt files and optional scenarios."""
    if baseline_only and baseline is None:
        message = "--baseline is required with --baseline-only."
        raise click.UsageError(message)
    if not baseline_only and configured is None:
        message = "--configured is required for this trial."
        raise click.UsageError(message)
    if starter is not None and starter_zip is not None:
        message = "--starter and --starter-zip are mutually exclusive."
        raise click.UsageError(message)

    speakers: dict[str, str | None] = {}
    for mapping in speaker:
        role, _, label = mapping.partition("=")
        if not role or role in speakers:
            message = f"Each speaker must name a distinct role: {mapping!r}"
            raise click.BadParameter(message, param_hint="--speaker")
        speakers[role] = label or None

    try:
        status = _trial.try_prompt(
            _trial.PromptTarget(
                configured=_read_prompt(configured),
                baseline=_read_prompt(baseline),
                starter_zip=starter_zip.read_bytes() if starter_zip else None,
            ),
            baseline_only=baseline_only,
            starter=starter,
            scenario_paths=scenario,
            speakers=speakers,
        )
    except (OSError, ValueError, BadZipFile) as error:
        raise click.UsageError(str(error)) from error
    if status:
        click.get_current_context().exit(status)


def _read_prompt(path: Path | None) -> str | None:
    """Read a UTF-8 prompt, preserving its line endings."""
    return (path.read_bytes().decode("utf-8") or None) if path else None


if __name__ == "__main__":
    main()
