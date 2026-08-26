"""Tuning knobs for the probcli-backed runs.

They sit above both the wrapper and the command layer because both read them:
``prob.py`` turns them into an argument list, and a command accepts them from
whichever surface was called. Keeping them in one frozen object is what stops
the wrapper's signatures growing a parameter every time probcli gains a
preference worth setting.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import final


@final
@dataclass(frozen=True, slots=True)
class ProbOptions:
    """Tuning knobs shared by the model-check and full-suite commands."""

    setsize: int = 2
    max_ops: int = 1000
    timeout_ms: int = 30000
    # probcli's own default is 4, which silently caps a specification whose
    # Init is nondeterministic enough to have more: the run reports
    # model_check_incomplete and no amount of MAX_OPERATIONS repairs it,
    # because the shortfall is in the initial states rather than in the
    # transitions out of them.
    max_inits: int = 50


@final
@dataclass(frozen=True, slots=True)
class AnimateOptions:
    """Tuning knobs for the animate command."""

    steps: int = 20
    setsize: int = 2
