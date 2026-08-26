"""The machine-readable ``%`` directives in a specification's header comment.

A spec's leading comment block — everything above ``\\documentclass`` — is the
one place a certification claim can live where both a reader and a tool see the
same words. Three keys carry it: ``models`` names what the spec is a model of,
``certify`` records the probcli run that certified it, and ``certified`` records
what that run measured. ``z-spec verify`` re-runs the second and compares
against the third.

The parser is deliberately strict about what it accepts and deliberately blind
to everything else. A line that is not a directive is prose and is ignored; a
line that *looks* like a directive and is not one is an error, because a
misspelled key that parsed as prose would read to its author as a claim being
checked while nothing checked it. That is the whole failure mode this file
exists to prevent, so ``certify: probcli -quiet other.fuzz`` is rejected for the
flag AND for the stem rather than run as written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Self, final

__all__ = [
    "CertifiedCounts",
    "CertifyDirective",
    "DirectiveError",
    "SpecHeader",
]

# A directive is a comment line whose first word is a lowercase key followed by
# a colon. Capitalised keys are prose by construction — the corpus is full of
# "% Type-check: fuzz -t foo.tex" lines that must stay prose — so the leading
# character class is what separates the two vocabularies.
_DIRECTIVE = re.compile(r"^%\s*([a-z][a-z-]*):\s*(.*\S)\s*$")

_PREAMBLE = "\\documentclass"

_MODELS = "models"
_CERTIFY = "certify"
_CERTIFIED = "certified"
_KNOWN: frozenset[str] = frozenset({_MODELS, _CERTIFY, _CERTIFIED})

# The probcli flags a certify line may name. Anything else is refused rather
# than passed through: verify runs this list verbatim, so the allowlist is the
# boundary between a recorded run and arbitrary argv out of a .tex file.
_ARGLESS: frozenset[str] = frozenset({"-nodead", "-coverage"})
_ONE_ARG: frozenset[str] = frozenset({"-mc"})
_TWO_ARG: frozenset[str] = frozenset({"-p"})

_COUNTS = re.compile(
    r"^(\d+)\s+states,\s*(\d+)\s+transitions,\s*(\d+)\s+operations\s*$"
)
_PROSE_SEPARATOR = " -- "
# The counts and the prose, split on the first "--". Tolerant of a line
# whose prose is empty or absent: an author who recorded counts and said
# nothing about them has still recorded counts, and refusing that would
# make the punctuation load-bearing.
_PROSE_SPLIT = re.compile(r"\s+--\s*")

# The stamp ``--record`` maintains at the end of the prose. Matched so a second
# record replaces it rather than appending a second one; anything the author
# wrote before it is left alone.
_STAMP = re.compile(r"\s*\(probcli [^()]*, \d{4}-\d{2}-\d{2}\)\s*$")

_TEMPLATE = """% models: <path/to/thing/being/modelled>
% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 {stem}.fuzz
% certified: <N> states, <M> transitions, <K> operations -- <why this run>"""


class DirectiveError(Exception):
    """A header directive is missing, unknown, or will not parse.

    Raised rather than returned because every call site treats it the same
    way — the header is unusable and verify stops — and a header a tool
    half-understood is the state this module exists to make impossible.
    """


@final
@dataclass(frozen=True, slots=True)
class CertifiedCounts:
    """What a ``certified:`` line claims a certifying run measured."""

    states: int
    transitions: int
    operations: int
    prose: str = ""

    @classmethod
    def parse(cls, value: str) -> Self:
        """Return the counts a ``certified:`` value states, or raise."""
        counts, prose = _split_prose(value)
        found = _COUNTS.match(counts)
        if found is None:
            msg = (
                f"certified: cannot read {value!r}; expected "
                "'<N> states, <M> transitions, <K> operations -- <prose>'"
            )
            raise DirectiveError(msg)
        return cls(
            states=int(found.group(1)),
            transitions=int(found.group(2)),
            operations=int(found.group(3)),
            prose=prose.strip(),
        )

    def render(self, stamp: str) -> str:
        """Return this claim as a ``certified:`` line carrying ``stamp``.

        The author's own prose is kept and the stamp replaces only a previous
        stamp, so re-recording an unchanged spec is a no-op rather than a line
        that grows a parenthesis every time.
        """
        prose = _STAMP.sub("", self.prose).strip()
        tail = f"{prose} {stamp}".strip() if prose else stamp
        return (
            f"% certified: {self.states} states, {self.transitions} transitions, "
            f"{self.operations} operations{_PROSE_SEPARATOR}{tail}"
        )


@final
@dataclass(frozen=True, slots=True)
class CertifyDirective:
    """The probcli run a ``certify:`` line records."""

    flags: tuple[str, ...]
    fuzz_target: str

    @classmethod
    def parse(cls, value: str, stem: str) -> Self:
        """Return the run a ``certify:`` value records, or raise.

        ``stem`` is the spec's own stem. A certify line naming another spec's
        ``.fuzz`` is refused: it is either a copy-paste that would certify the
        wrong file, or a claim about a file this run does not produce.
        """
        tokens = value.split()
        if len(tokens) < 2 or tokens[0] != "probcli":
            msg = f"certify: must read 'probcli <flags> {stem}.fuzz', not {value!r}"
            raise DirectiveError(msg)
        target = tokens[-1]
        if Path(target).stem != stem or not target.endswith(".fuzz"):
            msg = (
                f"certify: names {target!r}, but this spec's certifying run "
                f"produces {stem}.fuzz"
            )
            raise DirectiveError(msg)
        return cls(flags=cls._flags(tokens[1:-1]), fuzz_target=target)

    @staticmethod
    def _flags(tokens: list[str]) -> tuple[str, ...]:
        """Return the flag tokens, checked one by one against the allowlist."""
        index = 0
        while index < len(tokens):
            flag = tokens[index]
            if flag in _ARGLESS:
                index += 1
            elif flag in _ONE_ARG:
                index = _consume(tokens, index, 1, digits=True)
            elif flag in _TWO_ARG:
                index = _consume(tokens, index, 2, digits=False)
            else:
                allowed = "-mc N | -nodead | -p NAME VALUE | -coverage"
                msg = f"certify: {flag!r} is not an allowed flag ({allowed})"
                raise DirectiveError(msg)
        return tuple(tokens)

    def probcli_args(self) -> list[str]:
        """Return the argv this run passes probcli, always asking for a census.

        ``-coverage`` is added when the header omits it rather than refused:
        the census is verify's own instrument, and a spec whose recorded run
        never asked for one is still a spec whose operations verify must count.
        """
        flags = list(self.flags)
        if "-coverage" not in flags:
            flags.append("-coverage")
        return flags


def _consume(tokens: list[str], index: int, arity: int, *, digits: bool) -> int:
    """Return the index past a flag and its arguments, or raise if they are absent."""
    flag = tokens[index]
    args = tokens[index + 1 : index + 1 + arity]
    if len(args) != arity:
        msg = f"certify: {flag} takes {arity} argument(s), and {len(args)} follow it"
        raise DirectiveError(msg)
    if digits and not args[0].isdigit():
        msg = f"certify: {flag} takes a number, not {args[0]!r}"
        raise DirectiveError(msg)
    return index + 1 + arity


@final
class SpecHeader:
    """The directives declared above a specification's ``\\documentclass``."""

    _models: tuple[str, ...]
    _certify: CertifyDirective
    _certified: CertifiedCounts
    __slots__ = ("_certified", "_certify", "_models")

    def __new__(
        cls,
        models: tuple[str, ...],
        certify: CertifyDirective,
        certified: CertifiedCounts,
    ) -> Self:
        self = super().__new__(cls)
        self._models = models
        self._certify = certify
        self._certified = certified
        return self

    @classmethod
    def read(cls, spec: Path) -> Self:
        """Return the header of ``spec``, or raise naming what is wrong with it."""
        return cls.parse(spec.read_text(encoding="utf-8"), spec.stem)

    @classmethod
    def parse(cls, source: str, stem: str) -> Self:
        """Return the header in ``source``, or raise naming what is wrong with it."""
        found = cls._directives(source)
        missing = sorted({_CERTIFY, _CERTIFIED} - set(found))
        if missing:
            msg = (
                f"{stem}.tex declares no {' or '.join(missing)} directive. "
                "Add these lines above \\documentclass:\n" + _TEMPLATE.format(stem=stem)
            )
            raise DirectiveError(msg)
        return cls(
            models=tuple(found.get(_MODELS, ())),
            certify=CertifyDirective.parse(found[_CERTIFY][-1], stem),
            certified=CertifiedCounts.parse(found[_CERTIFIED][-1]),
        )

    @staticmethod
    def _directives(source: str) -> dict[str, list[str]]:
        """Return the directive values in the leading comment block, by key."""
        found: dict[str, list[str]] = {}
        for line in source.splitlines():
            if line.lstrip().startswith(_PREAMBLE):
                break
            matched = _DIRECTIVE.match(line)
            if matched is None:
                continue
            key, value = matched.group(1), matched.group(2)
            if key not in _KNOWN:
                msg = (
                    f"unknown header directive {key!r}; "
                    f"this spec understands {', '.join(sorted(_KNOWN))}"
                )
                raise DirectiveError(msg)
            found.setdefault(key, []).extend(
                [value] if key != _MODELS else _split_models(value)
            )
        return found

    @property
    def models(self) -> tuple[str, ...]:
        """Return every path the header says this spec models, in order."""
        return self._models

    @property
    def certify(self) -> CertifyDirective:
        """Return the probcli run the header records."""
        return self._certify

    @property
    def certified(self) -> CertifiedCounts:
        """Return the counts the header claims that run measured."""
        return self._certified


def _split_prose(value: str) -> tuple[str, str]:
    """Return a ``certified:`` value's counts and prose, either side of the ``--``."""
    parts = _PROSE_SPLIT.split(value, maxsplit=1)
    return parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""


def _split_models(value: str) -> list[str]:
    """Return the comma-separated paths one ``models:`` line names."""
    return [part.strip() for part in value.split(",") if part.strip()]
