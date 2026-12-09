|CI| |Lint|

Steering Replay
===============

Replay the same YAML conversation against different Codex prompts and compare the replies and resulting files.

Install Python 3.11 or later and sign in to the `Codex CLI <https://learn.chatgpt.com/docs/non-interactive-mode>`_.

.. code-block:: sh

   uv tool install steering-replay
   steering-replay suite suite.yml

Use the `example suite <https://github.com/adamtheturtle/steering-replay/tree/main/examples>`_ to define prompt variants, conversations, and optional starter files.
Open ``summary.md`` in the printed results directory to find each conversation and final workspace.

Use ``steering-replay try`` when you already have rendered prompt files.

.. code-block:: sh

   steering-replay try --configured configured.txt --baseline baseline.txt \
     --starter-zip starter.zip --scenario conversation.yml \
     --speaker host='The host says' --speaker guest

Use ``--starter`` for a directory instead of a ZIP.
Each scenario declares ``turns`` with ``role`` and ``text``.
Repeat ``--scenario`` to run several files.
A speaker without a label is unlabelled.
Omit scenarios to start an interactive session, or pass ``--baseline-only`` to select only the baseline.

Python callers can use ``steering_replay.replay_conversation`` with ``steering_replay.Turn`` objects.

.. |CI| image:: https://github.com/adamtheturtle/steering-replay/actions/workflows/ci.yml/badge.svg
   :target: https://github.com/adamtheturtle/steering-replay/actions/workflows/ci.yml
   :alt: CI status
.. |Lint| image:: https://github.com/adamtheturtle/steering-replay/actions/workflows/lint.yml/badge.svg
   :target: https://github.com/adamtheturtle/steering-replay/actions/workflows/lint.yml
   :alt: Lint status
