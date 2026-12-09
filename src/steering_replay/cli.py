"""Compare Codex conversations across prompt variants."""

from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated
from zipfile import BadZipFile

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


def main() -> int:
    """Run the requested suite and return its exit status."""
    if sys.argv[1:2] == ["try"]:
        return _try_main(sys.argv[2:])
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Run 'steering-replay try --help' to use prepared prompt files.",
    )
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
    shutil.copyfile(suite_path, results / "suite.yml")
    return int(
        not replay_batch(
            codex=codex,
            results=results,
            prompts=loaded.prompts,
            scenarios={
                name: Scenario(name=name, turns=turns)
                for name, turns in suite.scenarios.items()
            },
            starter=starter,
        )
    )


def _try_main(argv: list[str]) -> int:
    """Run a trial from prompt files and optional scenarios."""
    parser = argparse.ArgumentParser(
        prog="steering-replay try", description=_try_main.__doc__
    )
    parser.add_argument(
        "--configured", type=Path, help="Configured prompt file"
    )
    parser.add_argument("--baseline", type=Path, help="Baseline prompt file")
    parser.add_argument("--baseline-only", action="store_true")
    starter = parser.add_mutually_exclusive_group()
    starter.add_argument("--starter", type=Path, help="Starter directory")
    starter.add_argument("--starter-zip", type=Path, help="Starter ZIP")
    parser.add_argument("--scenario", type=Path, action="append", default=[])
    parser.add_argument(
        "--speaker",
        action="append",
        default=[],
        metavar="ROLE[=LABEL]",
        help="Map a scenario role to a label, or leave it unlabelled",
    )
    args = parser.parse_args(argv)
    required = "--baseline" if args.baseline_only else "--configured"
    if (args.baseline if args.baseline_only else args.configured) is None:
        parser.error(f"{required} is required for this trial")
    try:
        speakers: dict[str, str | None] = {}
        for mapping in args.speaker:
            role, _, label = mapping.partition("=")
            if not role or role in speakers:
                message = (
                    f"Each --speaker must name a distinct role: {mapping!r}"
                )
                raise ValueError(message)
            speakers[role] = label or None
        if args.starter is not None and not args.starter.is_dir():
            message = f"starter directory does not exist: {args.starter}"
            raise ValueError(message)
        return try_prompt(
            PromptTarget(
                configured=(
                    args.configured.read_bytes().decode("utf-8") or None
                    if args.configured is not None
                    else None
                ),
                baseline=(
                    args.baseline.read_bytes().decode("utf-8") or None
                    if args.baseline is not None
                    else None
                ),
                starter_zip=(
                    args.starter_zip.read_bytes()
                    if args.starter_zip is not None
                    else None
                ),
            ),
            baseline_only=args.baseline_only,
            starter=args.starter,
            scenario_paths=args.scenario,
            speakers=speakers,
        )
    except (OSError, ValueError, BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
