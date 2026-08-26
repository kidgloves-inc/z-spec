"""Wrapper for the probcli model checker."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from punt_zspec.options import AnimateOptions, ProbOptions
from punt_zspec.prob_output import ProbOutput
from punt_zspec.types import CheckResult, ProbReport

# probcli reports which operations fired only when asked. Every run whose
# report carries coverage passes this flag; a run without it has no census,
# and no census is a failed coverage check rather than a silent pass.
_COVERAGE = "-coverage"

# The wall-clock cap on one probcli process. Deliberately NOT derived from
# probcli's TIME_OUT, which bounds a single internal computation: a large
# specification needs a generous TIME_OUT to get its operations solved rather
# than abandoned, and tying the two would mean every raise of the solve budget
# also lengthens how long a genuinely hung process is waited on. The slowest
# spec in this repo completes in 2m16s.
#
# Because it is fixed, it can drift out of step with the Makefile's TIMEOUT as
# the corpus grows: a spec still inside its configured solve budget would be
# stopped here. The failure is reported, not silent, but if any spec ever
# approaches this cap, re-measure the corpus and raise both together rather
# than raising TIMEOUT alone.
_PROCESS_TIMEOUT_S = 600

# The knobs a caller that states none gets; frozen, so one instance serves all.
_DEFAULT_PROB = ProbOptions()
_DEFAULT_ANIMATE = AnimateOptions()

# probcli's -version banner reads "ProB Command Line Interface" and then
# "  VERSION 1.16.0-final (<sha>)". ProbOutput.version deliberately does not
# match it: no run in this toolkit passes -version, so a report that named a
# version would be naming one nothing asked for. This is the run that asks.
_VERSION_BANNER = re.compile(r"VERSION\s+(\S+)")


def resolve_probcli() -> Path | None:
    """Find the probcli binary. Check $PROBCLI, then PATH, then ~/Applications."""
    env = os.environ.get("PROBCLI")
    if env:
        p = Path(env)
        if p.is_file():
            return p
    found = shutil.which("probcli")
    if found:
        return Path(found)
    # Conventional install location
    home_path = Path.home() / "Applications" / "ProB" / "probcli"
    if home_path.is_file():
        return home_path
    return None


def _run_probcli(
    binary: Path,
    tex_path: Path,
    args: list[str],
    timeout_s: int = _PROCESS_TIMEOUT_S,
) -> ProbOutput:
    """Run probcli with given arguments and return its output.

    A run that outlives its timeout is reported, not raised: an over-running
    model check is normal operating input for a large specification, and the
    caller needs a failed check it can print, not a traceback.
    """
    cmd = [str(binary), str(tex_path), *args]
    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return ProbOutput(f"probcli exceeded {timeout_s}s and was stopped\n", 1)
    return ProbOutput.of(completed)


def _model_check_args(options: ProbOptions) -> list[str]:
    """Return the probcli arguments for a coverage-reporting model check."""
    return [
        "-model_check",
        "-p",
        "DEFAULT_SETSIZE",
        str(options.setsize),
        "-p",
        "MAX_OPERATIONS",
        str(options.max_ops),
        "-p",
        "MAX_INITIALISATIONS",
        str(options.max_inits),
        "-p",
        "TIME_OUT",
        str(options.timeout_ms),
        _COVERAGE,
    ]


def run_init(tex_path: Path, binary: Path, setsize: int = 2) -> ProbOutput:
    """Run probcli -init and return its output."""
    return _run_probcli(
        binary, tex_path, ["-init", "-p", "DEFAULT_SETSIZE", str(setsize)]
    )


def _animate_args(options: AnimateOptions) -> list[str]:
    """Return the probcli arguments for a coverage-reporting animation."""
    steps, setsize = str(options.steps), str(options.setsize)
    return ["-animate", steps, "-p", "DEFAULT_SETSIZE", setsize, _COVERAGE]


def run_animate(
    tex_path: Path, binary: Path, options: AnimateOptions = _DEFAULT_ANIMATE
) -> ProbReport:
    """Run probcli -animate and return a partial report."""
    setsize = options.setsize
    init = run_init(tex_path, binary, setsize)
    animate = _run_probcli(binary, tex_path, _animate_args(options))
    coverage = animate.coverage()

    return ProbReport(
        timestamp=datetime.now(UTC).isoformat(),
        probcli_version=init.version,
        setsize=setsize,
        checks=[init.check("init"), animate.check("animate"), coverage.check()],
        operations=list(coverage.operations),
        counter_example=None,
        states_analysed=animate.states_analysed,
        transitions_fired=animate.transitions_fired,
    )


def run_model_check(
    tex_path: Path,
    binary: Path,
    options: ProbOptions = _DEFAULT_PROB,
) -> ProbReport:
    """Run probcli -model_check and return a partial report."""
    init = run_init(tex_path, binary, options.setsize)
    checked = _run_probcli(binary, tex_path, _model_check_args(options))
    coverage = checked.coverage()

    return ProbReport(
        timestamp=datetime.now(UTC).isoformat(),
        probcli_version=init.version,
        setsize=options.setsize,
        checks=[init.check("init"), checked.check("model_check"), coverage.check()],
        operations=list(coverage.operations),
        counter_example=checked.counter_example(),
        states_analysed=checked.states_analysed,
        transitions_fired=checked.transitions_fired,
    )


def run_full_suite(
    tex_path: Path,
    binary: Path,
    options: ProbOptions = _DEFAULT_PROB,
) -> ProbReport:
    """Run all five probcli checks and return a complete report."""
    setsize = options.setsize
    init = run_init(tex_path, binary, setsize)
    animate = _run_probcli(
        binary,
        tex_path,
        ["-animate", "20", "-p", "DEFAULT_SETSIZE", str(setsize)],
    )
    cbc_assert = _run_probcli(binary, tex_path, ["-cbc_assertions"])
    cbc_dead = _run_probcli(binary, tex_path, ["-cbc_deadlock"])
    checked = _run_probcli(binary, tex_path, _model_check_args(options))

    # The exhaustive model check is the run that decides coverage: it explores
    # the whole reachable state space, so an operation it never fired is one no
    # reachable state enables.
    coverage = checked.coverage()
    checks: list[CheckResult] = [
        init.check("init"),
        animate.check("animate"),
        cbc_assert.check("cbc_assertions"),
        cbc_dead.check("cbc_deadlock"),
        checked.check("model_check"),
        coverage.check(),
    ]

    return ProbReport(
        timestamp=datetime.now(UTC).isoformat(),
        probcli_version=init.version,
        setsize=setsize,
        checks=checks,
        operations=list(coverage.operations),
        counter_example=checked.counter_example(),
        states_analysed=checked.states_analysed,
        transitions_fired=checked.transitions_fired,
    )


def run_certify(tex_path: Path, binary: Path, flags: list[str]) -> ProbOutput:
    """Run probcli with a specification header's own recorded flags.

    The argv comes from the spec rather than from this module, which is why
    ``directives`` checks it against an allowlist before it arrives here.
    """
    return _run_probcli(binary, tex_path, flags)


def probcli_version(binary: Path) -> str:
    """Return the version probcli announces, or ``unknown`` if it announces none."""
    completed = subprocess.run(
        [str(binary), "-version"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    found = _VERSION_BANNER.search(completed.stdout + completed.stderr)
    return found.group(1) if found else "unknown"
