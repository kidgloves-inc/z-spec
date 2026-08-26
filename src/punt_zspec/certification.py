"""The two claims a specification's header makes, and the error either raises.

``certify:`` records the probcli run that certified a spec; ``certified:``
records what that run measured. They are values, parsed and rendered here;
:mod:`punt_zspec.directives` owns the grammar of the comment block they live in.

The parsers are deliberately strict. A ``certify:`` line is argv that ``verify``
runs verbatim, so the flag allowlist is the boundary between a recorded run and
arbitrary probcli options arriving out of a ``.tex`` file, and a line naming
another spec's ``.fuzz`` is refused rather than run — it is either a paste that
would certify the wrong file or a claim about a file this run does not produce.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Self, final

__all__ = ["CertifiedCounts", "CertifyDirective", "DirectiveError"]

# The probcli flags a certify line may name.
_ARGLESS: frozenset[str] = frozenset({"-nodead", "-coverage"})
_ONE_ARG: frozenset[str] = frozenset({"-mc"})
_TWO_ARG: frozenset[str] = frozenset({"-p"})

_COUNTS = re.compile(
    r"^(\d+)\s+states,\s*(\d+)\s+transitions,\s*(\d+)\s+operations\s*$"
)
_PROSE_SEPARATOR = " -- "
# The counts and the prose, split on the first "--". Tolerant of a line whose
# prose is empty or absent: an author who recorded counts and said nothing about
# them has still recorded counts, and refusing that would make the punctuation
# load-bearing on a line whose numbers are the part verify checks.
_PROSE_SPLIT = re.compile(r"\s+--\s*")

# The stamp ``--record`` maintains at the end of the prose. Matched so a second
# record replaces it rather than appending a second one; anything the author
# wrote before it is left alone.
_STAMP = re.compile(r"\s*\(probcli [^()]*, \d{4}-\d{2}-\d{2}\)\s*$")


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
        counts, prose = cls._split_prose(value)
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

    @staticmethod
    def _split_prose(value: str) -> tuple[str, str]:
        """Return a value's counts and prose, either side of the ``--``."""
        parts = _PROSE_SPLIT.split(value, maxsplit=1)
        return parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""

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
