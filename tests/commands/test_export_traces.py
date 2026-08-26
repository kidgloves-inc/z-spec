"""Humble-object tests for ExportTracesCommand.

probcli is stubbed at the process boundary, and the stub *writes the state
space* the real one would: the argv it was handed is what tells it where, so a
command that built the wrong ``-save`` or ``-sstxt`` path produces no export
rather than a plausible one.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from punt_zspec.commands.export_traces import ExportTracesCommand, FuzzRunner
from punt_zspec.commands.result import CommandFailure
from punt_zspec.prob_output import ProbOutput
from punt_zspec.types import FuzzError, FuzzResult

_CERTIFY = "% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 spec.fuzz"
_CERTIFIED = "% certified: 2 states, 3 transitions, 2 operations -- as shipped"
_BINARY = Path("/usr/bin/probcli")

_CONSTANTS = "/* Constants */\n   maxResults = 50\n"
_STATES = {
    "root": "",
    "0": _CONSTANTS,
    "1": f"{_CONSTANTS}/* Variables */\n & count = 0\n",
    "2": f"{_CONSTANTS}/* Variables */\n & count = 1\n",
}
_FACTS = [
    "spec_trans(root,'$initialise_machine',1).",
    "spec_trans(1,'Step(1)',2).",
    "spec_trans(2,'Stop',1).",
]
_FIRED = len(_FACTS)


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    """Return a spec whose header records a certifying run."""
    path = tmp_path / "spec.tex"
    path.write_text(
        f"{_CERTIFY}\n{_CERTIFIED}\n\\documentclass{{article}}\n", encoding="utf-8"
    )
    return path


def _present() -> Path | None:
    return _BINARY


def _clean_fuzz(_spec: Path, _binary: Path, /) -> FuzzResult:
    return FuzzResult(ok=True)


def _transcript(fired: int) -> str:
    return (
        "% Model checking finished, all open states visited\n"
        "States analysed: 3\n"
        f"Transitions fired: {fired}\n"
        "No counter example found. ALL states visited.\n"
    )


def _command(
    seen: list[list[str]] | None = None,
    *,
    fired: int = _FIRED,
    facts: list[str] | None = None,
    write: bool = True,
    type_check: FuzzRunner = _clean_fuzz,
) -> ExportTracesCommand:
    """Return a command whose probcli stub writes the space its argv names."""

    def certify(_spec: Path, _binary: Path, flags: list[str], /) -> ProbOutput:
        if seen is not None:
            seen.append(flags)
        if write:
            saved = Path(flags[flags.index("-save") + 1])
            states = Path(flags[flags.index("-sstxt") + 1])
            for name, text in _STATES.items():
                (states / f"{name}.txt").write_text(text, encoding="utf-8")
            saved.write_text(
                "".join(f"{fact}\n" for fact in (facts or _FACTS)), encoding="utf-8"
            )
        return ProbOutput(_transcript(fired), 0)

    return ExportTracesCommand(
        fuzz_binary=_present,
        prob_binary=_present,
        type_check=type_check,
        certify=certify,
    )


# ---------------------------------------------------------------------------
# the run it reproduces
# ---------------------------------------------------------------------------


def test_the_headers_own_flags_are_used_and_the_export_flags_appended(
    spec: Path,
) -> None:
    """The export must describe the run the spec certifies, not another one.

    Two exports of one specification are only comparable if they came from the
    same exploration, and nothing on the wire would say they did not.
    """
    seen: list[list[str]] = []

    report = _command(seen).run(spec).unwrap()

    assert seen[0][:7] == [
        "-mc",
        "100000",
        "-nodead",
        "-p",
        "DEFAULT_SETSIZE",
        "1",
        "-coverage",
    ]
    assert seen[0][7] == "-save"
    assert seen[0][9] == "-sstxt"
    assert report.source == "header"


def test_a_spec_with_no_header_falls_back_to_the_model_check_defaults(
    tmp_path: Path,
) -> None:
    """Not every spec carries a certify: header, and the report says which ran."""
    bare = tmp_path / "spec.tex"
    bare.write_text("% just prose\n\\documentclass{article}\n", encoding="utf-8")
    seen: list[list[str]] = []

    report = _command(seen).run(bare).unwrap()

    assert "-model_check" in seen[0]
    assert "MAX_INITIALISATIONS" in seen[0]
    assert report.source == "default"


def test_the_states_directory_is_created_before_probcli_runs(spec: Path) -> None:
    """probcli writes nothing and still exits 0 when -sstxt names no directory.

    The export would then be empty and the run would look successful, which is
    the one failure this command cannot afford to inherit.
    """
    observed: list[bool] = []

    def certify(_spec: Path, _binary: Path, flags: list[str], /) -> ProbOutput:
        states = Path(flags[flags.index("-sstxt") + 1])
        observed.append(states.is_dir())
        for name, text in _STATES.items():
            (states / f"{name}.txt").write_text(text, encoding="utf-8")
        Path(flags[flags.index("-save") + 1]).write_text(
            "".join(f"{fact}\n" for fact in _FACTS), encoding="utf-8"
        )
        return ProbOutput(_transcript(_FIRED), 0)

    ExportTracesCommand(
        fuzz_binary=_present,
        prob_binary=_present,
        type_check=_clean_fuzz,
        certify=certify,
    ).run(spec)

    assert observed == [True]


# ---------------------------------------------------------------------------
# what it writes
# ---------------------------------------------------------------------------


def test_both_files_are_written_beside_the_spec_by_default(spec: Path) -> None:
    report = _command().run(spec).unwrap()

    assert Path(report.states_path) == spec.parent / "spec.states.jsonl"
    assert Path(report.transitions_path) == spec.parent / "spec.transitions.jsonl"
    assert Path(report.states_path).is_file()
    assert Path(report.transitions_path).is_file()


def test_out_puts_the_whole_export_somewhere_else(spec: Path, tmp_path: Path) -> None:
    elsewhere = tmp_path / "exports"

    report = _command().run(spec, elsewhere).unwrap()

    assert Path(report.states_path).parent == elsewhere
    assert Path(report.transitions_path).parent == elsewhere
    assert (elsewhere / "spec.saved").is_file()


def test_the_report_carries_the_counts_and_the_digest(spec: Path) -> None:
    report = _command().run(spec).unwrap()

    assert report.transitions == _FIRED
    assert report.states == 4  # root, the constants node, and two real states
    assert len(report.digest) == 64
    assert report.to_dict()["digest"] == report.digest
    assert report.to_dict()["flagsFrom"] == "header"


def test_the_digest_is_the_one_the_export_bytes_hash_to(spec: Path) -> None:
    """The printed number must be of the files on disk, not of something else."""
    report = _command().run(spec).unwrap()

    running = hashlib.sha256()
    running.update(Path(report.states_path).read_bytes())
    running.update(Path(report.transitions_path).read_bytes())
    assert running.hexdigest() == report.digest


# ---------------------------------------------------------------------------
# the sanity check, and the failures
# ---------------------------------------------------------------------------


def test_a_transition_count_that_disagrees_with_the_transcript_fails(
    spec: Path,
) -> None:
    """Two channels, one run: the summary line and the saved relation.

    A disagreement means the saved space is not the run that was reported, and
    a partial state space is worse than none — it compares clean against
    another partial one.
    """
    result = _command(fired=_FIRED + 1).run(spec)

    error = result.error
    assert error is not None
    assert "4 transitions fired" in error.message
    assert "holds 3" in error.message


def test_nothing_is_written_when_the_counts_disagree(spec: Path) -> None:
    _command(fired=_FIRED + 1).run(spec)

    assert not (spec.parent / "spec.states.jsonl").exists()
    assert not (spec.parent / "spec.transitions.jsonl").exists()


def test_a_run_that_saved_nothing_is_a_typed_failure(spec: Path) -> None:
    result = _command(write=False).run(spec)

    error = result.error
    assert error is not None
    assert "wrote no spec.saved" in error.message


def test_a_type_error_stops_before_probcli(spec: Path) -> None:
    seen: list[list[str]] = []

    def failing(_spec: Path, _binary: Path, /) -> FuzzResult:
        return FuzzResult(
            ok=False, errors=[FuzzError(line=7, column=2, message="undeclared y")]
        )

    result = _command(seen, type_check=failing).run(spec)

    error = result.error
    assert seen == []
    assert error is not None
    assert "7:2: undeclared y" in error.message


def test_a_stale_fuzz_file_is_deleted_before_the_type_check(spec: Path) -> None:
    stale = spec.with_suffix(".fuzz")
    stale.write_text("types from a previous revision\n", encoding="utf-8")
    observed: list[bool] = []

    def type_check(target: Path, _binary: Path, /) -> FuzzResult:
        observed.append(target.with_suffix(".fuzz").exists())
        return FuzzResult(ok=True)

    _command(type_check=type_check).run(spec)

    assert observed == [False]


def test_a_missing_spec_is_a_typed_failure(tmp_path: Path) -> None:
    error = _command().run(tmp_path / "nope.tex").error

    assert error is not None
    assert error.kind is CommandFailure.spec_not_found


@pytest.mark.parametrize("absent", ["fuzz", "probcli"], ids=["fuzz", "probcli"])
def test_an_absent_binary_is_a_typed_failure(spec: Path, absent: str) -> None:
    command = ExportTracesCommand(
        fuzz_binary=(lambda: None) if absent == "fuzz" else _present,
        prob_binary=(lambda: None) if absent == "probcli" else _present,
        type_check=_clean_fuzz,
        certify=lambda _s, _b, _f: ProbOutput("", 0),
    )

    error = command.run(spec).error

    assert error is not None
    assert error.kind is CommandFailure.binary_missing
    assert absent in error.message
