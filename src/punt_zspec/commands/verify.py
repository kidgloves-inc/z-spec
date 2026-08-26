"""Re-run a specification's recorded certification and check what it claims."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, Self, final

from punt_zspec.atomic_file import AtomicFile
from punt_zspec.commands.result import CommandError, CommandFailure, CommandResult
from punt_zspec.directives import CertifiedCounts, DirectiveError, SpecHeader
from punt_zspec.fuzz import resolve_fuzz, run_fuzz
from punt_zspec.prob import probcli_version, resolve_probcli, run_certify
from punt_zspec.prob_output import ProbOutput
from punt_zspec.types import FuzzResult
from punt_zspec.verification import VerifyReport

# The type file probcli's Z front end reads. fuzz -t writes it beside the spec,
# and a stale one is the quiet failure this command is built to avoid: probcli
# would certify the types of whatever the spec used to say.
_FUZZ_SUFFIX = ".fuzz"


class BinaryResolver(Protocol):
    """Locate a toolchain binary, or return None when it is absent."""

    # Path | None (PY-TS-14): None is a real state — the binary is not installed.
    def __call__(self) -> Path | None: ...


class FuzzRunner(Protocol):
    """Type-check a spec and return the result."""

    def __call__(self, spec: Path, binary: Path, /) -> FuzzResult: ...


class CertifyRunner(Protocol):
    """Run probcli with a header's recorded flags and return its output."""

    def __call__(self, spec: Path, binary: Path, flags: list[str], /) -> ProbOutput: ...


class VersionReader(Protocol):
    """Ask probcli which version it is."""

    def __call__(self, binary: Path, /) -> str: ...


@final
class VerifyCommand:
    """Type-check a spec, re-run its certifying model check, and judge it."""

    _fuzz_binary: BinaryResolver
    _prob_binary: BinaryResolver
    _type_check: FuzzRunner
    _certify: CertifyRunner
    _version: VersionReader
    __slots__ = (
        "_certify",
        "_fuzz_binary",
        "_prob_binary",
        "_type_check",
        "_version",
    )

    def __new__(
        cls,
        fuzz_binary: BinaryResolver = resolve_fuzz,
        prob_binary: BinaryResolver = resolve_probcli,
        type_check: FuzzRunner = run_fuzz,
        certify: CertifyRunner = run_certify,
        version: VersionReader = probcli_version,
    ) -> Self:
        self = super().__new__(cls)
        self._fuzz_binary = fuzz_binary
        self._prob_binary = prob_binary
        self._type_check = type_check
        self._certify = certify
        self._version = version
        return self

    def run(self, spec: Path, *, record: bool = False) -> CommandResult[VerifyReport]:
        """Return the verdict on ``spec``, optionally rewriting its counts."""
        if not spec.is_file():
            return CommandResult[VerifyReport].failed(
                CommandError(
                    CommandFailure.spec_not_found, f"Spec file not found: {spec}"
                )
            )
        try:
            header = SpecHeader.read(spec)
        except (DirectiveError, OSError, UnicodeDecodeError) as exc:
            return CommandResult.ok(VerifyReport.unusable_header(spec.name, str(exc)))
        binaries = self._binaries()
        if isinstance(binaries, CommandError):
            return CommandResult[VerifyReport].failed(binaries)
        fuzz_binary, prob_binary = binaries

        typed = self._retype(spec, fuzz_binary)
        if not typed.ok:
            return CommandResult.ok(
                VerifyReport.refused(spec.name, header.certified, _fuzz_failure(typed))
            )

        output = self._certify(spec, prob_binary, header.certify.probcli_args())
        report = VerifyReport.judge(spec.name, header.certified, output)
        if record and report.recordable:
            self._record(spec, header.certified, report, prob_binary)
        return CommandResult.ok(report)

    # tuple | CommandError (PY-TS-14): both binaries are needed, and either
    # being absent is the same answer with a different name in it.
    def _binaries(self) -> tuple[Path, Path] | CommandError:
        """Return both binaries, or the failure naming the one that is missing."""
        fuzz_binary = self._fuzz_binary()
        if fuzz_binary is None:
            return CommandError(
                CommandFailure.binary_missing,
                "fuzz not found",
                hint="Set $FUZZ or add fuzz to PATH.",
            )
        prob_binary = self._prob_binary()
        if prob_binary is None:
            return CommandError(
                CommandFailure.binary_missing,
                "probcli not found",
                hint="Set $PROBCLI or add probcli to PATH.",
            )
        return fuzz_binary, prob_binary

    def _retype(self, spec: Path, binary: Path) -> FuzzResult:
        """Delete any stale type file and re-derive it from the spec on disk.

        probcli reads ``<stem>.fuzz``, not the ``.tex``. Left in place, a file
        from an older revision certifies types the specification no longer
        declares — and it does so silently, since probcli has no way to know
        the two disagree.
        """
        spec.with_suffix(_FUZZ_SUFFIX).unlink(missing_ok=True)
        return self._type_check(spec, binary)

    def _record(
        self,
        spec: Path,
        recorded: CertifiedCounts,
        report: VerifyReport,
        binary: Path,
    ) -> None:
        """Rewrite the ``certified:`` line in place, leaving every other byte."""
        measured = report.measured
        if measured is None:  # unreachable: recordable implies a measurement
            return
        stamp = f"(probcli {self._version(binary)}, {datetime.now(UTC):%Y-%m-%d})"
        fresh = CertifiedCounts(
            states=measured.states,
            transitions=measured.transitions,
            operations=measured.operations,
            prose=recorded.prose,
        ).render(stamp)
        _rewrite_certified(spec, fresh)


def _fuzz_failure(result: FuzzResult) -> str:
    """Return the type errors as one line, so probcli is never asked to certify them."""
    errors = "; ".join(f"{e.line}:{e.column}: {e.message}" for e in result.errors)
    return f"fuzz: {errors or 'type-check failed'}"


def _rewrite_certified(spec: Path, line: str) -> None:
    """Replace the header's ``certified:`` line and nothing else."""
    handle = AtomicFile(spec)
    with handle.locked():
        source = handle.read()
        lines = source.splitlines(keepends=True)
        for index, existing in enumerate(lines):
            if existing.lstrip().startswith("\\documentclass"):
                break
            if _is_certified(existing):
                ending = existing[len(existing.rstrip("\r\n")) :]
                lines[index] = line + ending
                handle.write("".join(lines))
                return


def _is_certified(line: str) -> bool:
    """Return whether a header line is the ``certified:`` directive."""
    stripped = line.strip()
    return stripped.startswith("%") and stripped.removeprefix("%").lstrip().startswith(
        "certified:"
    )
