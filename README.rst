|CI| |Lint|

Steering Replay
===============

Replay the same scripted conversation against different Codex developer instructions.
Review the replies and resulting files side by side before adopting a prompt change.

Run the example
---------------

Install Python 3.11 or later, `uv <https://docs.astral.sh/uv/>`_, and a recent
`Codex CLI <https://learn.chatgpt.com/docs/non-interactive-mode>`_.
Sign in to Codex before running the suite.

.. code-block:: sh

   git clone https://github.com/adamtheturtle/steering-replay.git
   cd steering-replay
   uv run steering-replay examples/suite.yml

Open the printed results directory and start with ``summary.md``.
The example asks for a proposed edit and then approves it.
Compare the first reply for each variant and confirm that the final workspaces contain the requested change.

Write a suite
-------------

``variants`` maps variant names to ordered lists of UTF-8 prompt files.
The runner joins the files with blank lines and supplies the result as Codex developer instructions.
An empty list supplies empty developer instructions.

``scenarios`` maps scenario names to ordered turns.
Each turn has ``text`` and an optional ``speaker`` label rendered as part of the user message.
See the `example suite <examples/suite.yml>`_ for a complete configuration.

The optional ``starter`` directory and prompt files are resolved relative to the suite.
Each scenario and variant gets a fresh Codex session and its own copy of the starter files.
Use starter directories with self-contained files or relative symlinks that stay inside the starter.
Codex runs with workspace write access, with user configuration and approval prompts disabled.

Each replay saves the assembled prompt, a Markdown conversation, raw JSONL events, stderr logs, and the final workspace.
The summary reports whether each replay completed.
Review the outputs to judge prompt adherence.
A replay failure yields a nonzero exit code after the batch finishes.

Development
-----------

.. code-block:: sh

   uv run --locked prek install
   uv run --locked prek run --all-files --group lint
   uv run --locked prek run --all-files --group types
   uv run --locked pytest --cov

The test suite uses a fake Codex executable and runs without Codex credentials.

.. |CI| image:: https://github.com/adamtheturtle/steering-replay/actions/workflows/ci.yml/badge.svg
   :target: https://github.com/adamtheturtle/steering-replay/actions/workflows/ci.yml
   :alt: CI status
.. |Lint| image:: https://github.com/adamtheturtle/steering-replay/actions/workflows/lint.yml/badge.svg
   :target: https://github.com/adamtheturtle/steering-replay/actions/workflows/lint.yml
   :alt: Lint status

Python API
----------

Adapters can use ``steering_replay.replay_conversation`` with a Codex executable,
a prepared workspace, an output directory, developer instructions, and a sequence
of ``steering_replay.Turn`` objects.
The function returns ``None`` on completion or an error message when Codex cannot
complete a turn.
Each output directory contains ``conversation.md``, ``transcript.jsonl``, and
``codex.log``, along with the per-turn artifacts.
