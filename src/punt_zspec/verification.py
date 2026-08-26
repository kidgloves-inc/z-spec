"""The verdict on one certification: what the header claims against what ran.

``z-spec verify`` re-runs the probcli invocation a spec's ``certify:`` header
records and compares the result with what its ``certified:`` header says that
run measured. The comparison lives here, apart from the IO, because it is the
part worth reading: which disagreements are failures, and why each one is.

Three counts are compared and five conditions fail. The counts are the visible
half — states, transitions, and the size of probcli's operation census — and a
disagreement on any of them means the header describes a specification that is
no longer this one. The other four conditions fail a run that agrees on every
count: an incomplete exploration cannot support "no counter-example" whatever
it counted, a counter-example is a finding regardless of the totals, probcli's
own error tally means the run went wrong, and an operation in
UNCOVERED_OPERATIONS is dead specification that a matching state count does
nothing to excuse.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Self, final

from punt_zspec.types import CheckStatus

if TYPE_CHECKING:
    from punt_zspec.certification import CertifiedCounts
    from punt_zspec.prob_output import ProbOutput

__all__ = ["RunCounts", "Verdict", "VerifyReport"]

# The prefixes every run fault carries, and the marker ``recordable`` reads to
# tell a fault from a count disagreement.
_MODEL_CHECK = "model check: "
_COVERAGE = "coverage: "


class Verdict(StrEnum):
    """What verify concluded about one specification."""

    passed = "pass"
    failed = "fail"
    header_invalid = "header_invalid"


@final
@dataclass(frozen=True, slots=True)
class RunCounts:
    """The three totals a certifying run reports."""

    states: int
    transitions: int
    operations: int

    @classmethod
    def measured(cls, output: ProbOutput) -> Self:
        """Return what one probcli run reported.

        The operation total is the size of the census — every operation
        probcli accounted for, fired or not — rather than the covered ones
        alone, so a specification that grows an operation nothing can reach
        still disagrees with its header.
        """
        return cls(
            states=output.states_analysed,
            transitions=output.transitions_fired,
            operations=len(output.coverage().operations),
        )

    def to_dict(self) -> dict[str, Any]:  # PY-TS-14 OK: JSON wire boundary
        """Return the counts as the JSON object the report publishes."""
        return {
            "states": self.states,
            "transitions": self.transitions,
            "operations": self.operations,
        }

    def disagreements(self, recorded: RunCounts) -> list[str]:
        """Return one line per count on which ``recorded`` and this differ."""
        return [
            f"{name}: header says {was}, this run measured {now}"
            for name, was, now in (
                ("states", recorded.states, self.states),
                ("transitions", recorded.transitions, self.transitions),
                ("operations", recorded.operations, self.operations),
            )
            if was != now
        ]


@final
@dataclass(frozen=True, slots=True)
class VerifyReport:
    """One specification's verification outcome, as every surface renders it."""

    spec: str
    verdict: Verdict
    # RunCounts | None (PY-TS-14): a header that would not parse states no
    # counts and a run that never happened measured none. Zeros would be a
    # claim; None is the absence it actually is.
    recorded: RunCounts | None
    measured: RunCounts | None
    messages: tuple[str, ...] = ()

    @classmethod
    def unusable_header(cls, spec: str, reason: str) -> Self:
        """Return the verdict for a spec whose header cannot be read."""
        return cls(
            spec=spec,
            verdict=Verdict.header_invalid,
            recorded=None,
            measured=None,
            messages=(reason,),
        )

    @classmethod
    def refused(cls, spec: str, recorded: CertifiedCounts, reason: str) -> Self:
        """Return the verdict for a spec that never reached its probcli run."""
        return cls(
            spec=spec,
            verdict=Verdict.failed,
            recorded=cls._claimed(recorded),
            measured=None,
            messages=(reason,),
        )

    @classmethod
    def judge(cls, spec: str, recorded: CertifiedCounts, output: ProbOutput) -> Self:
        """Return the verdict on one certifying run against its header."""
        measured = RunCounts.measured(output)
        messages = [
            *cls._faults(output),
            *measured.disagreements(cls._claimed(recorded)),
        ]
        return cls(
            spec=spec,
            verdict=Verdict.failed if messages else Verdict.passed,
            recorded=cls._claimed(recorded),
            measured=measured,
            messages=tuple(messages),
        )

    @property
    def ok(self) -> bool:
        """Return whether the specification verified against its header."""
        return self.verdict is Verdict.passed

    @property
    def recordable(self) -> bool:
        """Return whether these counts are worth writing into the header.

        Only a run that was itself sound: ``--record`` exists to settle a
        header whose numbers have drifted, never to bless a run that found a
        counter-example, stopped short, or left an operation unreachable. On
        such a run the only complaints are count disagreements, which is
        exactly what recording resolves.
        """
        return self.measured is not None and not self._has_fault()

    def to_dict(self) -> dict[str, Any]:  # PY-TS-14 OK: JSON wire boundary
        """Return the report as the JSON object every surface publishes."""
        return {
            "spec": self.spec,
            "verdict": self.verdict.value,
            "recorded": self.recorded.to_dict() if self.recorded else None,
            "measured": self.measured.to_dict() if self.measured else None,
            "messages": list(self.messages),
        }

    def render_recorded(self) -> str:
        """Return the summary for a run whose counts were written to the header.

        A separate headline from ``render``: the run disagreed with the header,
        which is why there was anything to record, but the disagreement is now
        settled and saying FAIL beside an exit status of 0 would tell the reader
        two different things about the same run.
        """
        measured = self.measured
        counts = measured.to_dict() if measured is not None else {}
        summary = (
            f"verify: {self.spec} RECORDED — {counts.get('states', 0)} states, "
            f"{counts.get('transitions', 0)} transitions, "
            f"{counts.get('operations', 0)} operations"
        )
        was = self.recorded
        if was is None or was == measured:
            return summary
        return (
            f"{summary}\n  was: {was.states} states, {was.transitions} "
            f"transitions, {was.operations} operations"
        )

    def render(self) -> str:
        """Return the human-facing summary, one complaint per line.

        Three headlines for three exit codes: a spec that matches its claim, a
        spec that no longer does, and a spec that never made a readable one.
        The middle case is a regression to investigate; the last is a file to
        annotate, and telling a reader they are the same thing wastes the
        distinction the verdict went to the trouble of drawing.
        """
        if self.ok:
            counts = self.measured
            measured = counts.to_dict() if counts is not None else {}
            return (
                f"verify: {self.spec} OK — {measured['states']} states, "
                f"{measured['transitions']} transitions, "
                f"{measured['operations']} operations"
            )
        headline = (
            "HEADER UNUSABLE" if self.verdict is Verdict.header_invalid else "FAIL"
        )
        return "\n".join(
            [f"verify: {self.spec} {headline}", *(f"  {m}" for m in self.messages)]
        )

    def _has_fault(self) -> bool:
        """Return whether any message is a fault rather than a count disagreement."""
        return any(m.startswith((_MODEL_CHECK, _COVERAGE)) for m in self.messages)

    @staticmethod
    def _claimed(counts: CertifiedCounts) -> RunCounts:
        """Return a header's claim in the same shape as a measurement."""
        return RunCounts(
            states=counts.states,
            transitions=counts.transitions,
            operations=counts.operations,
        )

    @staticmethod
    def _faults(output: ProbOutput) -> list[str]:
        """Return what is wrong with the run itself, ignoring the recorded counts.

        Every fault carries one of the two prefixes ``_has_fault`` tests for, so
        a fault added here without one would silently become recordable.
        """
        faults: list[str] = []
        run = output.check("model_check")
        if run.status is not CheckStatus.passed:
            faults.append(f"{_MODEL_CHECK}{run.detail}")
        census = output.coverage().check()
        if census.status is not CheckStatus.passed:
            faults.append(f"{_COVERAGE}{census.detail}")
        return faults
