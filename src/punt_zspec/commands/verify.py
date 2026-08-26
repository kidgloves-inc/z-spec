"""Re-run a specification's recorded certification and check what it claims."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, Self, final

from punt_zspec.atomic_file import AtomicFile
from punt_zspec.certification import CertifiedCounts, DirectiveError
from punt_zspec.commands.result import CommandError, CommandFailure, CommandResult
from punt_zspec.directives import SpecHeader
from punt_zspec.fuzz import resolve_fuzz, run_fuzz
from punt_zspec.prob import probcli_version, resolve_probcli, run_certify
from punt_zspec.prob_output import ProbOutput
from punt_zspec.types import FuzzResult
from punt_zspec.verification import RunCounts, VerifyReport

# The type file probcli's Z front end reads. fuzz -t writes it beside the spec,
# and a stale one is the quiet failure this command is built to avoid: probcli
# would certify the types of whatever the spec used to say.
_FUZZ_SUFFIX = ".fuzz"

# Where the header stops. A ``certified:`` line below it is LaTeX, not a
# directive, and rewriting one would edit the document rather than its claim.
_PREAMBLE = "\\documentclass"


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
                VerifyReport.refused(
                    spec.name, header.certified, self._type_errors(typed)
                )
            )

        output = self._certify(spec, prob_binary, header.certify.probcli_args())
        report = VerifyReport.judge(spec.name, header.certified, output)
        measured = report.measured
        if record and report.recordable and measured is not None:
            written = self._record(spec, header.certified, measured, prob_binary)
            if not written:
                # The header parsed before the run and its ``certified:`` line
                # is gone by the time the write takes the lock, so the file was
                # edited underneath. Reporting a record that did not happen is
                # the one outcome worse than not recording.
                return CommandResult[VerifyReport].failed(
                    CommandError(
                        CommandFailure.spec_unreadable,
                        f"{spec.name} no longer carries a certified: line above "
                        "\\documentclass, so nothing was recorded",
                        hint="The file changed while the model check ran.",
                    )
                )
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
        measured: RunCounts,
        binary: Path,
    ) -> bool:
        """Rewrite the ``certified:`` line in place, leaving every other byte.

        Returns whether the line was found and replaced. It is not a formality:
        the header was parsed before probcli ran and the file is re-read under
        the lock afterwards, so an edit in between can take the line away.
        """
        stamp = f"(probcli {self._version(binary)}, {datetime.now(UTC):%Y-%m-%d})"
        fresh = CertifiedCounts(
            states=measured.states,
            transitions=measured.transitions,
            operations=measured.operations,
            prose=recorded.prose,
        ).render(stamp)
        return self._rewrite_certified(spec, fresh)

    @staticmethod
    def _type_errors(result: FuzzResult) -> str:
        """Return the type errors as one line, so probcli never certifies them."""
        errors = "; ".join(f"{e.line}:{e.column}: {e.message}" for e in result.errors)
        return f"fuzz: {errors or 'type-check failed'}"

    @classmethod
    def _rewrite_certified(cls, spec: Path, line: str) -> bool:
        r"""Replace the header's ``certified:`` line, and return whether it did.

        Through ``AtomicFile`` because the spec is a file a person has open in
        an editor: an interrupted write here truncates the specification, not a
        report that can be regenerated. The search stops at ``\documentclass``
        -- a ``certified:`` line below it is LaTeX, not a directive.
        """
        handle = AtomicFile(spec)
        with handle.locked():
            lines = handle.read().splitlines(keepends=True)
            for index, existing in enumerate(lines):
                if existing.lstrip().startswith(_PREAMBLE):
                    return False
                if cls._is_certified(existing):
                    ending = existing[len(existing.rstrip("\r\n")) :]
                    lines[index] = line + ending
                    handle.write("".join(lines))
                    return True
        return False

    @staticmethod
    def _is_certified(line: str) -> bool:
        """Return whether a header line is the ``certified:`` directive."""
        stripped = line.strip().removeprefix("%").lstrip()
        return line.strip().startswith("%") and stripped.startswith("certified:")
