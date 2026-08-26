"""Export a specification's explored state space in a comparable form."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, Self, final

from punt_zspec.canonical import TraceError
from punt_zspec.certification import DirectiveError
from punt_zspec.commands.result import CommandError, CommandFailure, CommandResult
from punt_zspec.directives import SpecHeader
from punt_zspec.fuzz import resolve_fuzz, run_fuzz
from punt_zspec.options import ProbOptions
from punt_zspec.prob import model_check_args, resolve_probcli, run_certify
from punt_zspec.prob_output import ProbOutput
from punt_zspec.traces import TraceExport
from punt_zspec.types import FuzzResult

_FUZZ_SUFFIX = ".fuzz"


class BinaryResolver(Protocol):
    """Locate a toolchain binary, or return None when it is absent."""

    # Path | None (PY-TS-14): None is a real state — the binary is not installed.
    def __call__(self) -> Path | None: ...


class FuzzRunner(Protocol):
    """Type-check a spec and return the result."""

    def __call__(self, spec: Path, binary: Path, /) -> FuzzResult: ...


class CertifyRunner(Protocol):
    """Run probcli with a given argv and return its output."""

    def __call__(self, spec: Path, binary: Path, flags: list[str], /) -> ProbOutput: ...


@final
@dataclass(frozen=True, slots=True)
class TraceExportReport:
    """Where a state space was written, how big it was, and what it hashes to."""

    spec: str
    states_path: str
    transitions_path: str
    states: int
    transitions: int
    digest: str
    flags: tuple[str, ...]
    # Which run the export reproduces: the spec's own `certify:` header, or the
    # model-check defaults when it has none. Reported rather than assumed,
    # because two exports of one spec are only comparable if they came from the
    # same run, and nothing else on the wire would say they did not.
    source: str

    def to_dict(self) -> dict[str, Any]:  # PY-TS-14 OK: JSON wire boundary
        """Return the export as the JSON object every surface publishes."""
        return {
            "spec": self.spec,
            "states": self.states,
            "transitions": self.transitions,
            "digest": self.digest,
            "flagsFrom": self.source,
            "flags": list(self.flags),
            "statesPath": self.states_path,
            "transitionsPath": self.transitions_path,
        }

    def render(self) -> str:
        """Return the human-facing summary."""
        return (
            f"export-traces: {self.spec} — {self.states} states, "
            f"{self.transitions} transitions ({self.source} flags)\n"
            f"  {self.states_path}\n  {self.transitions_path}\n"
            f"  sha256 {self.digest}"
        )


@final
class ExportTracesCommand:
    """Run a spec's certifying model check and canonicalize the space it explored."""

    _fuzz_binary: BinaryResolver
    _prob_binary: BinaryResolver
    _type_check: FuzzRunner
    _certify: CertifyRunner
    __slots__ = ("_certify", "_fuzz_binary", "_prob_binary", "_type_check")

    def __new__(
        cls,
        fuzz_binary: BinaryResolver = resolve_fuzz,
        prob_binary: BinaryResolver = resolve_probcli,
        type_check: FuzzRunner = run_fuzz,
        certify: CertifyRunner = run_certify,
    ) -> Self:
        self = super().__new__(cls)
        self._fuzz_binary = fuzz_binary
        self._prob_binary = prob_binary
        self._type_check = type_check
        self._certify = certify
        return self

    # Path | None (PY-TS-14): None means "beside the spec", the convention every
    # other artifact this toolkit writes already follows.
    def run(
        self, spec: Path, out: Path | None = None
    ) -> CommandResult[TraceExportReport]:
        """Return where the canonical export was written, or a typed failure."""
        if not spec.is_file():
            return CommandResult[TraceExportReport].failed(
                CommandError(
                    CommandFailure.spec_not_found, f"Spec file not found: {spec}"
                )
            )
        binaries = self._binaries()
        if isinstance(binaries, CommandError):
            return CommandResult[TraceExportReport].failed(binaries)
        fuzz_binary, prob_binary = binaries

        spec.with_suffix(_FUZZ_SUFFIX).unlink(missing_ok=True)
        typed = self._type_check(spec, fuzz_binary)
        if not typed.ok:
            return self._failed(
                CommandFailure.spec_unreadable, self._type_errors(typed)
            )

        flags, source = self._flags(spec)
        directory = out or spec.parent
        states_dir = directory / f"{spec.stem}.states"
        saved = directory / f"{spec.stem}.saved"
        # probcli writes nothing and still exits 0 when its -sstxt directory is
        # absent, so creating it is not a convenience.
        states_dir.mkdir(parents=True, exist_ok=True)
        output = self._certify(
            spec,
            prob_binary,
            [*flags, "-save", str(saved), "-sstxt", f"{states_dir}/"],
        )
        return self._convert(spec, states_dir, saved, directory, output, flags, source)

    def _convert(
        self,
        spec: Path,
        states_dir: Path,
        saved: Path,
        out: Path,
        output: ProbOutput,
        flags: tuple[str, ...],
        source: str,
    ) -> CommandResult[TraceExportReport]:
        """Canonicalize the run's saved space, checking it against the transcript."""
        if not saved.is_file():
            return self._failed(
                CommandFailure.binary_missing,
                f"probcli wrote no {saved.name}; the run did not save a state space",
            )
        try:
            export = TraceExport.read(states_dir, saved)
        except (TraceError, OSError, UnicodeDecodeError) as exc:
            return self._failed(CommandFailure.spec_unreadable, str(exc))
        fired = output.transitions_fired
        if len(export.transitions) != fired:
            # The two counts come from different channels -- the summary line and
            # the saved relation -- so a disagreement means the export is not the
            # run, and a partial state space is worse than none.
            return self._failed(
                CommandFailure.spec_unreadable,
                f"probcli reported {fired} transitions fired but "
                f"{saved.name} holds {len(export.transitions)}",
            )
        states_path, transitions_path = export.write(out, spec.stem)
        return CommandResult.ok(
            TraceExportReport(
                spec=spec.name,
                states_path=str(states_path),
                transitions_path=str(transitions_path),
                states=len(export.states),
                transitions=len(export.transitions),
                digest=export.digest,
                flags=flags,
                source=source,
            )
        )

    @staticmethod
    def _flags(spec: Path) -> tuple[tuple[str, ...], str]:
        """Return the run to reproduce: the spec's own, or the model-check defaults.

        A spec that records a `certify:` header is exported through exactly that
        run, so its trace export and its certification describe one exploration.
        A spec with no usable header gets the defaults, and the report says so.
        """
        try:
            return tuple(SpecHeader.read(spec).certify.probcli_args()), "header"
        except (DirectiveError, OSError, UnicodeDecodeError):
            return tuple(model_check_args(ProbOptions())), "default"

    @staticmethod
    def _type_errors(result: FuzzResult) -> str:
        """Return the type errors as one line, so probcli never explores them."""
        errors = "; ".join(f"{e.line}:{e.column}: {e.message}" for e in result.errors)
        return f"fuzz: {errors or 'type-check failed'}"

    @staticmethod
    def _failed(kind: CommandFailure, message: str) -> CommandResult[TraceExportReport]:
        """Return a typed failure carrying ``message``."""
        return CommandResult[TraceExportReport].failed(CommandError(kind, message))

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
