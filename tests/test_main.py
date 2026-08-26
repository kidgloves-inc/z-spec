"""End-to-end CLI tests for the partition, audit, show, and browse verbs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from punt_zspec.__main__ import app
from punt_zspec.commands.result import CommandResult
from punt_zspec.commands.show import DisplayError
from punt_zspec.types import ProbReport

if TYPE_CHECKING:
    from collections.abc import Iterator

_RUNNER = CliRunner()

_EMPTY_REPORT = ProbReport(
    timestamp="2020-01-01T00:00:00+00:00",
    probcli_version="1.0.0",
    setsize=2,
    checks=[],
    operations=[],
    counter_example=None,
    states_analysed=0,
    transitions_fired=0,
)

_VALID_PARTITION = '{"operations": []}'
_VALID_AUDIT = '{"constraints": [], "uncovered": []}'


@pytest.fixture
def spec(tmp_path: Path) -> Path:
    """Return an existing ``.tex`` spec the CLI can read."""
    path = tmp_path / "s.tex"
    path.write_text("\\begin{zed} S == \\emptyset \\end{zed}\n", encoding="utf-8")
    return path


class _FailingDisplay:
    """A display whose render always fails — drives the display_failed path."""

    def show(self, scene: object, *, frame_id: str, frame_title: str) -> None:
        raise DisplayError("lux down")


def _make_failing_display(*_args: object, **_kwargs: object) -> _FailingDisplay:
    return _FailingDisplay()


@pytest.fixture
def failing_lux(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Replace LuxDisplay so show/browse hit the display_failed branch."""
    monkeypatch.setattr("punt_zspec.display.LuxDisplay", _make_failing_display)
    yield


# ---------------------------------------------------------------------------
# partition / audit — happy paths
# ---------------------------------------------------------------------------


def test_partition_reads_stdin_and_prints_saved_path(spec: Path) -> None:
    result = _RUNNER.invoke(app, ["partition", str(spec)], input=_VALID_PARTITION)

    assert result.exit_code == 0
    assert result.stdout.strip() == str(spec.parent / "s.partition.json")


def test_audit_reads_stdin_and_prints_saved_path(spec: Path) -> None:
    result = _RUNNER.invoke(app, ["audit", str(spec)], input=_VALID_AUDIT)

    assert result.exit_code == 0
    assert result.stdout.strip() == str(spec.parent / "s.audit.json")


def test_partition_reads_report_file(spec: Path, tmp_path: Path) -> None:
    report = tmp_path / "in.json"
    report.write_text(_VALID_PARTITION, encoding="utf-8")

    result = _RUNNER.invoke(app, ["partition", str(spec), "--report", str(report)])

    assert result.exit_code == 0
    assert result.stdout.strip() == str(spec.parent / "s.partition.json")


# ---------------------------------------------------------------------------
# _read_report — unreadable file paths
# ---------------------------------------------------------------------------


def test_partition_missing_report_file_is_clean_error(
    spec: Path, tmp_path: Path
) -> None:
    missing = tmp_path / "nope.json"

    result = _RUNNER.invoke(app, ["partition", str(spec), "--report", str(missing)])

    assert result.exit_code == 1
    assert "error: cannot read report:" in result.stderr
    assert "Traceback" not in result.stderr


def test_partition_non_utf8_report_file_is_clean_error(
    spec: Path, tmp_path: Path
) -> None:
    raw = tmp_path / "raw.json"
    raw.write_bytes(b"\xff\xfe")

    result = _RUNNER.invoke(app, ["partition", str(spec), "--report", str(raw)])

    assert result.exit_code == 1
    assert "error: cannot read report:" in result.stderr
    assert "Traceback" not in result.stderr


# ---------------------------------------------------------------------------
# partition / audit — invalid report bodies
# ---------------------------------------------------------------------------


def test_partition_invalid_json_is_clean_error(spec: Path) -> None:
    result = _RUNNER.invoke(app, ["partition", str(spec)], input="not json")

    assert result.exit_code == 1
    assert "error: Invalid partition report:" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("payload", ["[]", "null"])
def test_partition_non_dict_json_is_clean_error(spec: Path, payload: str) -> None:
    result = _RUNNER.invoke(app, ["partition", str(spec)], input=payload)

    assert result.exit_code == 1
    assert "error: Invalid partition report:" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("payload", ["[]", "null"])
def test_audit_non_dict_json_is_clean_error(spec: Path, payload: str) -> None:
    result = _RUNNER.invoke(app, ["audit", str(spec)], input=payload)

    assert result.exit_code == 1
    assert "error: Invalid audit report:" in result.stderr
    assert "Traceback" not in result.stderr


# ---------------------------------------------------------------------------
# show / browse — display error paths
# ---------------------------------------------------------------------------


def test_show_display_failure_is_clean_error(spec: Path, failing_lux: None) -> None:
    result = _RUNNER.invoke(app, ["show", str(spec)])

    assert result.exit_code == 1
    assert "error:" in result.stderr
    assert "Traceback" not in result.stderr


def test_browse_invalid_manifest_is_clean_error(
    tmp_path: Path, failing_lux: None
) -> None:
    manifest = tmp_path / "manifest.toml"
    manifest.write_text("this is not valid toml {", encoding="utf-8")

    result = _RUNNER.invoke(app, ["browse", str(manifest)])

    assert result.exit_code == 1
    assert "error:" in result.stderr
    assert "Traceback" not in result.stderr


# ---------------------------------------------------------------------------
# enable / disable
# ---------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Return a bare repository root with a user-owned CLAUDE.md."""
    (tmp_path / ".git").mkdir()
    (tmp_path / "CLAUDE.md").write_text("# Project\n", encoding="utf-8")
    return tmp_path


def test_enable_prints_the_three_paths_and_the_commit_reminder(repo: Path) -> None:
    result = _RUNNER.invoke(app, ["enable", str(repo)])

    assert result.exit_code == 0
    assert "z-spec enabled in" in result.stdout
    assert "@.punt-labs/z-spec/CLAUDE.md" in result.stdout
    assert "Commit the marker" in result.stdout
    assert (repo / ".punt-labs" / "z-spec" / "enabled").is_file()


def test_enable_is_idempotent_from_the_cli(repo: Path) -> None:
    _RUNNER.invoke(app, ["enable", str(repo)])
    result = _RUNNER.invoke(app, ["enable", str(repo)])

    assert result.exit_code == 0
    assert (repo / "CLAUDE.md").read_text().count("@.punt-labs/z-spec/CLAUDE.md") == 1


def test_disable_reports_the_off_state(repo: Path) -> None:
    _RUNNER.invoke(app, ["enable", str(repo)])

    result = _RUNNER.invoke(app, ["disable", str(repo)])

    assert result.exit_code == 0
    assert "z-spec disabled in" in result.stdout
    assert not (repo / ".punt-labs" / "z-spec" / "enabled").exists()
    assert (repo / ".punt-labs" / "z-spec" / "CLAUDE.md").is_file()


def test_enable_on_a_repo_that_refuses_the_write_is_a_clean_error(repo: Path) -> None:
    # `.punt-labs` as a regular file is the cheapest way to make every write
    # enable performs fail. The CLI must print the failure, not a traceback.
    (repo / ".punt-labs").write_text("not a directory\n", encoding="utf-8")

    result = _RUNNER.invoke(app, ["enable", str(repo)])

    assert result.exit_code == 1
    assert "error: Failed to enable z-spec" in result.stderr
    assert "Traceback" not in result.stderr


def test_enable_outside_a_repository_is_a_clean_error(tmp_path: Path) -> None:
    result = _RUNNER.invoke(app, ["enable", tmp_path.anchor])

    assert result.exit_code == 1
    assert "error: not inside a git repository" in result.stderr
    assert "Traceback" not in result.stderr


# ---------------------------------------------------------------------------
# the probcli tuning knobs reach the engine from the CLI surface
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("verb", ["test", "model-check"])
def test_probcli_bounds_reach_the_command(verb: str, spec: Path) -> None:
    """Both probcli verbs offer the same four bounds and drop none of them."""
    from punt_zspec.options import ProbOptions

    seen: list[ProbOptions] = []

    class _Recorder:
        def run(self, _spec: Path, options: ProbOptions) -> object:
            seen.append(options)
            return CommandResult.ok(_EMPTY_REPORT)

    target = "test.TestCommand" if verb == "test" else "model_check.ModelCheckCommand"
    with patch(f"punt_zspec.commands.{target}", _Recorder):
        _RUNNER.invoke(
            app,
            [
                verb,
                str(spec),
                "--setsize",
                "3",
                "--max-ops",
                "77",
                "--max-inits",
                "11",
                "--timeout",
                "4200",
            ],
        )

    assert seen == [ProbOptions(setsize=3, max_ops=77, max_inits=11, timeout_ms=4200)]


# ---------------------------------------------------------------------------
# verify — three verdicts, three exit codes
# ---------------------------------------------------------------------------


def _verify_result(verdict: object, spec_name: str = "s.tex") -> object:
    from punt_zspec.verification import RunCounts, VerifyReport

    counts = RunCounts(states=8, transitions=39, operations=13)
    return CommandResult.ok(
        VerifyReport(
            spec=spec_name,
            verdict=verdict,  # type: ignore[arg-type]
            recorded=counts,
            measured=counts,
            messages=("a complaint",) if verdict != "pass" else (),
        )
    )


@pytest.mark.parametrize(
    ("verdict", "code"),
    [("pass", 0), ("fail", 1), ("header_invalid", 2)],
    ids=["pass", "fail", "header-invalid"],
)
def test_verify_exit_code_follows_the_verdict(
    verdict: str, code: int, spec: Path
) -> None:
    """Three answers, because "no longer matches its claim" and "never made
    one" call for different things from whoever is reading the exit status."""
    from punt_zspec.verification import Verdict

    class _Stub:
        def run(self, _spec: Path, *, record: bool = False) -> object:
            return _verify_result(Verdict(verdict))

    with patch("punt_zspec.commands.verify.VerifyCommand", _Stub):
        result = _RUNNER.invoke(app, ["verify", str(spec)])

    assert result.exit_code == code


# A drifted header, a run that recorded nothing, and a spec that already
# agreed. Only the middle one leaves anything for the caller to act on.
_DRIFTED = ("fail", ("states: header says 1, this run measured 8",), 0)
_FAULTY = ("fail", ("coverage: never fired: Freeze",), 1)
_AGREED = ("pass", (), 0)


@pytest.mark.parametrize(
    ("verdict", "messages", "code"),
    [_DRIFTED, _FAULTY, _AGREED],
    ids=["recorded-a-drifted-header", "recorded-nothing", "already-agreed"],
)
def test_verify_record_exits_zero_when_it_recorded(
    verdict: str, messages: tuple[str, ...], code: int, spec: Path
) -> None:
    """The caller asked for the header to be settled; exiting non-zero after
    settling it would abort the very script that requested the update.

    A run that recorded nothing -- a counter-example, a truncated exploration,
    an unreachable operation -- still fails, because nothing was settled and
    the specification is what needs the attention.
    """
    from punt_zspec.verification import RunCounts, Verdict, VerifyReport

    counts = RunCounts(states=8, transitions=39, operations=13)
    report = VerifyReport(
        spec="s.tex",
        verdict=Verdict(verdict),
        recorded=counts,
        measured=counts,
        messages=messages,
    )

    class _Stub:
        def run(self, _spec: Path, *, record: bool = False) -> object:
            return CommandResult.ok(report)

    with patch("punt_zspec.commands.verify.VerifyCommand", _Stub):
        result = _RUNNER.invoke(app, ["verify", str(spec), "--record"])

    assert result.exit_code == code


def test_verify_record_flag_reaches_the_command(spec: Path) -> None:
    from punt_zspec.verification import Verdict

    seen: list[bool] = []

    class _Stub:
        def run(self, _spec: Path, *, record: bool = False) -> object:
            seen.append(record)
            return _verify_result(Verdict.passed)

    with patch("punt_zspec.commands.verify.VerifyCommand", _Stub):
        _RUNNER.invoke(app, ["verify", str(spec), "--record"])
        _RUNNER.invoke(app, ["verify", str(spec)])

    assert seen == [True, False]


def test_verify_json_emits_the_report_document(spec: Path) -> None:
    from punt_zspec.verification import Verdict

    class _Stub:
        def run(self, _spec: Path, *, record: bool = False) -> object:
            return _verify_result(Verdict.passed)

    with patch("punt_zspec.commands.verify.VerifyCommand", _Stub):
        result = _RUNNER.invoke(app, ["verify", str(spec), "--json"])

    assert json.loads(result.stdout) == {
        "spec": "s.tex",
        "verdict": "pass",
        "recorded": {"states": 8, "transitions": 39, "operations": 13},
        "measured": {"states": 8, "transitions": 39, "operations": 13},
        "messages": [],
    }


# ---------------------------------------------------------------------------
# export-traces
# ---------------------------------------------------------------------------


def _export_report() -> object:
    from punt_zspec.commands.export_traces import TraceExportReport

    return CommandResult.ok(
        TraceExportReport(
            spec="s.tex",
            states_path="/out/s.states.jsonl",
            transitions_path="/out/s.transitions.jsonl",
            states=9,
            transitions=39,
            digest="0" * 64,
            flags=("-nodead",),
            source="header",
        )
    )


def test_export_traces_prints_both_paths_and_the_digest(spec: Path) -> None:
    """The digest is the point of the command; printing the paths without it
    would leave the caller to hash two files by hand."""

    class _Stub:
        def run(self, _spec: Path, _out: Path | None = None) -> object:
            return _export_report()

    with patch("punt_zspec.commands.export_traces.ExportTracesCommand", _Stub):
        result = _RUNNER.invoke(app, ["export-traces", str(spec)])

    assert result.exit_code == 0
    assert "/out/s.states.jsonl" in result.stdout
    assert "/out/s.transitions.jsonl" in result.stdout
    assert "0" * 64 in result.stdout


def test_export_traces_out_reaches_the_command(spec: Path, tmp_path: Path) -> None:
    seen: list[Path | None] = []

    class _Stub:
        def run(self, _spec: Path, out: Path | None = None) -> object:
            seen.append(out)
            return _export_report()

    with patch("punt_zspec.commands.export_traces.ExportTracesCommand", _Stub):
        _RUNNER.invoke(app, ["export-traces", str(spec), "--out", str(tmp_path)])
        _RUNNER.invoke(app, ["export-traces", str(spec)])

    assert seen == [tmp_path, None]


def test_verify_record_says_it_recorded_rather_than_that_it_failed(
    spec: Path,
) -> None:
    """FAIL beside an exit status of 0 tells the reader two different things.

    The run disagreed with the header -- that is why there was anything to
    record -- but the disagreement is settled by the time anyone reads the
    line.
    """
    from punt_zspec.verification import RunCounts, Verdict, VerifyReport

    report = VerifyReport(
        spec="s.tex",
        verdict=Verdict.failed,
        recorded=RunCounts(states=1, transitions=2, operations=3),
        measured=RunCounts(states=8, transitions=39, operations=13),
        messages=("states: header says 1, this run measured 8",),
    )

    class _Stub:
        def run(self, _spec: Path, *, record: bool = False) -> object:
            return CommandResult.ok(report)

    with patch("punt_zspec.commands.verify.VerifyCommand", _Stub):
        result = _RUNNER.invoke(app, ["verify", str(spec), "--record"])

    assert result.exit_code == 0
    assert "RECORDED" in result.stdout
    assert "FAIL" not in result.stdout
    assert "was: 1 states, 2 transitions, 3 operations" in result.stdout
