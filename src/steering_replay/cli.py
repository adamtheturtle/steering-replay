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

from steering_replay.batch import Scenario, replay_batch
from steering_replay.replay import Turn
from steering_replay.trial import PromptTarget, try_prompt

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


class _ReplayGroup(click.Group):
    """Accept a suite path directly as well as named subcommands."""

    def resolve_command(
        self, ctx: click.Context, args: list[str]
    ) -> tuple[str | None, click.Command | None, list[str]]:
        """Route legacy positional suite paths to the suite command."""
        if (
            not args[0].startswith("-")
            and self.get_command(ctx, args[0]) is None
        ):
            args = ["suite", *args]
        return super().resolve_command(ctx, args)


@click.group(
    "steering-replay",
    cls=_ReplayGroup,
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
def run_suite(suite_path: Path) -> None:
    """Replay the prompt variants and scenarios defined in SUITE.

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
        raise click.ClickException("One or more replays failed.")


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
def run_trial(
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
        raise click.UsageError("--baseline is required with --baseline-only.")
    if not baseline_only and configured is None:
        raise click.UsageError("--configured is required for this trial.")
    if starter is not None and starter_zip is not None:
        raise click.UsageError(
            "--starter and --starter-zip are mutually exclusive."
        )

    speakers: dict[str, str | None] = {}
    for mapping in speaker:
        role, _, label = mapping.partition("=")
        if not role or role in speakers:
            raise click.BadParameter(
                f"Each speaker must name a distinct role: {mapping!r}",
                param_hint="--speaker",
            )
        speakers[role] = label or None

    try:
        status = try_prompt(
            PromptTarget(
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
