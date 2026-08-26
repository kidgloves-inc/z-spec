"""Humble-object tests for VerifyCommand.

probcli is stubbed the way every other wrapper test stubs it: the transcripts
are captured from real runs (``tests/fixtures/probcli``) and the process
boundary is what the test replaces, so the argv the command builds is itself
under test. A verify that ran the wrong flags and read a right-looking
transcript would pass every assertion about its verdict.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from punt_zspec.commands.result import CommandFailure
from punt_zspec.commands.verify import FuzzRunner, VerifyCommand
from punt_zspec.prob_output import ProbOutput
from punt_zspec.types import FuzzError, FuzzResult
from punt_zspec.verification import Verdict

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "probcli"


def _transcript(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


# search-panel at -mc 100000 -nodead: 8 states, 39 transitions, 13 operations.
_COVERED = _transcript("verify-mc-covered.out")
_UNCOVERED = _transcript("model-check-uncovered.out")
_COUNTER_EXAMPLE = _transcript("model-check-counter-example.out")
_INCOMPLETE = _transcript("model-check-incomplete.out")
_INIT_FAILS = _transcript("init-fails.out")

_CERTIFY = "% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 spec.fuzz"
_TRUE_COUNTS = "% certified: 8 states, 39 transitions, 13 operations -- as shipped"
_BINARY = Path("/usr/bin/probcli")


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    """Return a spec whose header records the run the fixtures came from."""
    path = tmp_path / "spec.tex"
    path.write_text(
        f"{_CERTIFY}\n{_TRUE_COUNTS}\n%\n\\documentclass{{article}}\n",
        encoding="utf-8",
    )
    return path


def _present() -> Path | None:
    return _BINARY


def _clean_fuzz(_spec: Path, _binary: Path, /) -> FuzzResult:
    return FuzzResult(ok=True)


def _command(
    transcript: str,
    seen: list[list[str]] | None = None,
    type_check: FuzzRunner = _clean_fuzz,
) -> VerifyCommand:
    def certify(_spec: Path, _binary: Path, flags: list[str], /) -> ProbOutput:
        if seen is not None:
            seen.append(flags)
        return ProbOutput(transcript, 0)

    return VerifyCommand(
        fuzz_binary=_present,
        prob_binary=_present,
        type_check=type_check,
        certify=certify,
        version=lambda _b: "1.16.0-final",
    )


# ---------------------------------------------------------------------------
# the happy path, and the argv that produced it
# ---------------------------------------------------------------------------


def test_a_matching_run_passes(spec: Path) -> None:
    report = _command(_COVERED).run(spec).unwrap()

    assert report.verdict is Verdict.passed
    assert report.ok
    assert report.measured is not None
    assert report.measured.to_dict() == {
        "states": 8,
        "transitions": 39,
        "operations": 13,
    }
    assert report.messages == ()


def test_the_headers_own_flags_reach_probcli(spec: Path) -> None:
    """verify reproduces the recorded run; it does not invent one of its own."""
    seen: list[list[str]] = []

    _command(_COVERED, seen).run(spec)

    assert seen == [
        ["-mc", "100000", "-nodead", "-p", "DEFAULT_SETSIZE", "1", "-coverage"]
    ]


def test_the_json_document_carries_both_sides(spec: Path) -> None:
    document = _command(_COVERED).run(spec).unwrap().to_dict()

    assert document == {
        "spec": "spec.tex",
        "verdict": "pass",
        "recorded": {"states": 8, "transitions": 39, "operations": 13},
        "measured": {"states": 8, "transitions": 39, "operations": 13},
        "messages": [],
    }


# ---------------------------------------------------------------------------
# the stale type file
# ---------------------------------------------------------------------------


def test_a_stale_fuzz_file_is_deleted_before_the_type_check(spec: Path) -> None:
    """probcli reads <stem>.fuzz, not the .tex.

    Left in place, a type file from an older revision certifies types the
    specification no longer declares, and probcli has no way to know the two
    disagree — the failure is silent in both directions.
    """
    stale = spec.with_suffix(".fuzz")
    stale.write_text("types from a previous revision\n", encoding="utf-8")
    observed: list[bool] = []

    def type_check(target: Path, _binary: Path, /) -> FuzzResult:
        observed.append(target.with_suffix(".fuzz").exists())
        return FuzzResult(ok=True)

    _command(_COVERED, type_check=type_check).run(spec)

    assert observed == [False], "fuzz ran with the stale type file still on disk"


def test_a_type_error_stops_before_probcli(spec: Path) -> None:
    """An untypeable spec has nothing worth model-checking, and says so."""
    seen: list[list[str]] = []

    def failing(_spec: Path, _binary: Path, /) -> FuzzResult:
        return FuzzResult(
            ok=False, errors=[FuzzError(line=12, column=3, message="undeclared x")]
        )

    report = _command(_COVERED, seen, type_check=failing).run(spec).unwrap()

    assert seen == []
    assert report.verdict is Verdict.failed
    assert report.measured is None
    assert "12:3: undeclared x" in report.messages[0]


# ---------------------------------------------------------------------------
# the five ways a run fails
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("recorded", "expected"),
    [
        ("9 states, 39 transitions, 13 operations", "states: header says 9"),
        ("8 states, 40 transitions, 13 operations", "transitions: header says 40"),
        ("8 states, 39 transitions, 12 operations", "operations: header says 12"),
    ],
    ids=["states", "transitions", "operations"],
)
def test_each_count_is_compared(spec: Path, recorded: str, expected: str) -> None:
    spec.write_text(
        f"{_CERTIFY}\n% certified: {recorded} -- stale\n\\documentclass{{article}}\n",
        encoding="utf-8",
    )

    report = _command(_COVERED).run(spec).unwrap()

    assert report.verdict is Verdict.failed
    assert any(m.startswith(expected) for m in report.messages), report.messages


@pytest.mark.parametrize(
    ("transcript", "expected"),
    [
        (_INCOMPLETE, "not certified complete"),
        (_COUNTER_EXAMPLE, "model check: "),
        (_INIT_FAILS, "model check: "),
        (_UNCOVERED, "coverage: never fired: Freeze"),
    ],
    ids=["incomplete", "counter-example", "errors-reported", "uncovered-operation"],
)
def test_a_faulty_run_fails_whatever_it_counted(
    spec: Path, transcript: str, expected: str
) -> None:
    """Four faults that a matching state count does nothing to excuse.

    An incomplete exploration cannot support "no counter-example" however much
    it counted; a counter-example is a finding regardless of the totals;
    probcli's error tally means the run went wrong; and an operation in
    UNCOVERED_OPERATIONS is dead specification.
    """
    report = _command(transcript).run(spec).unwrap()

    assert report.verdict is Verdict.failed
    assert any(expected in m for m in report.messages), report.messages


# ---------------------------------------------------------------------------
# headers that cannot be used, and environments that cannot run
# ---------------------------------------------------------------------------


def test_a_spec_with_no_directives_names_the_lines_to_add(tmp_path: Path) -> None:
    bare = tmp_path / "bare.tex"
    bare.write_text("% just prose\n\\documentclass{article}\n", encoding="utf-8")

    report = _command(_COVERED).run(bare).unwrap()

    assert report.verdict is Verdict.header_invalid
    assert report.recorded is None
    assert report.measured is None
    assert "% certify: probcli" in report.messages[0]
    assert "bare.fuzz" in report.messages[0]


def test_a_missing_spec_is_a_typed_failure(tmp_path: Path) -> None:
    result = _command(_COVERED).run(tmp_path / "nope.tex")

    error = result.error
    assert error is not None
    assert error.kind is CommandFailure.spec_not_found


@pytest.mark.parametrize("absent", ["fuzz", "probcli"], ids=["fuzz", "probcli"])
def test_an_absent_binary_is_a_typed_failure(spec: Path, absent: str) -> None:
    command = VerifyCommand(
        fuzz_binary=(lambda: None) if absent == "fuzz" else _present,
        prob_binary=(lambda: None) if absent == "probcli" else _present,
        type_check=_clean_fuzz,
        certify=lambda _s, _b, _f: ProbOutput(_COVERED, 0),
        version=lambda _b: "1.16.0-final",
    )

    error = command.run(spec).error

    assert error is not None
    assert error.kind is CommandFailure.binary_missing
    assert absent in error.message


# ---------------------------------------------------------------------------
# --record
# ---------------------------------------------------------------------------


def test_record_rewrites_only_the_certified_line(spec: Path) -> None:
    original = (
        f"% a spec that models something\n{_CERTIFY}\n"
        "% certified: 1 states, 2 transitions, 3 operations -- as shipped\n"
        "% models: docs/design.md\n\\documentclass{article}\n\\begin{document}\n"
    )
    spec.write_text(original, encoding="utf-8")

    _command(_COVERED).run(spec, record=True)

    lines = spec.read_text(encoding="utf-8").splitlines(keepends=True)
    unchanged = original.splitlines(keepends=True)
    assert lines[0] == unchanged[0]
    assert lines[1] == unchanged[1]
    assert lines[3:] == unchanged[3:]
    assert lines[2].rstrip() == (
        "% certified: 8 states, 39 transitions, 13 operations "
        f"-- as shipped (probcli 1.16.0-final, {datetime.now(UTC):%Y-%m-%d})"
    )


def test_record_is_idempotent(spec: Path) -> None:
    command = _command(_COVERED)

    command.run(spec, record=True)
    once = spec.read_text(encoding="utf-8")
    command.run(spec, record=True)

    assert spec.read_text(encoding="utf-8") == once


def test_record_refuses_a_run_that_was_itself_faulty(spec: Path) -> None:
    """--record settles drifted numbers; it never blesses a broken run.

    Recording here would write "certified" onto a specification with an
    unreachable operation, which is the exact claim verify exists to refuse.
    """
    before = spec.read_text(encoding="utf-8")

    report = _command(_UNCOVERED).run(spec, record=True).unwrap()

    assert not report.ok
    assert spec.read_text(encoding="utf-8") == before


def test_without_record_the_spec_is_untouched(spec: Path) -> None:
    spec.write_text(
        f"{_CERTIFY}\n% certified: 1 states, 2 transitions, 3 operations -- x\n"
        "\\documentclass{article}\n",
        encoding="utf-8",
    )
    before = spec.read_text(encoding="utf-8")

    _command(_COVERED).run(spec)

    assert spec.read_text(encoding="utf-8") == before


def test_a_record_that_wrote_nothing_is_reported_not_claimed(spec: Path) -> None:
    """The header is parsed before probcli runs and rewritten after it.

    An edit in between can take the ``certified:`` line away, and the write
    then finds nothing to replace. Saying it recorded anyway is the one outcome
    worse than not recording: the next run would compare against a header
    nobody updated while the last one reported success.
    """

    def edits_the_spec_underneath(target: Path, _binary: Path, /) -> FuzzResult:
        target.write_text("\\documentclass{article}\n", encoding="utf-8")
        return FuzzResult(ok=True)

    result = _command(_COVERED, type_check=edits_the_spec_underneath).run(
        spec, record=True
    )

    error = result.error
    assert error is not None
    assert "no longer carries a certified: line" in error.message


def test_a_certified_line_below_documentclass_is_not_rewritten(spec: Path) -> None:
    """Below the preamble it is LaTeX, not a directive."""
    spec.write_text(
        f"{_CERTIFY}\n{_TRUE_COUNTS}\n\\documentclass{{article}}\n"
        "% certified: 1 states, 2 transitions, 3 operations -- prose in the body\n",
        encoding="utf-8",
    )

    _command(_COVERED).run(spec, record=True)

    body = spec.read_text(encoding="utf-8").splitlines()[3]
    assert (
        body
        == "% certified: 1 states, 2 transitions, 3 operations -- prose in the body"
    )
