"""The machine-readable ``%`` directives in a specification's header comment.

A spec's leading comment block — everything above ``\\documentclass`` — is the
one place a certification claim can live where both a reader and a tool see the
same words. Three keys carry it: ``models`` names what the spec is a model of,
``certify`` records the probcli run that certified it, and ``certified`` records
what that run measured. ``z-spec verify`` re-runs the second and compares
against the third; :mod:`punt_zspec.certification` parses the two claims
themselves.

The grammar is deliberately strict about what it accepts and deliberately blind
to everything else. A line that is not a directive is prose and is ignored; a
line that *looks* like a directive and is not one is an error, because a
misspelled key that parsed as prose would read to its author as a claim being
checked while nothing checked it. That is the whole failure mode this file
exists to prevent.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Self, final

from punt_zspec.certification import (
    CertifiedCounts,
    CertifyDirective,
    DirectiveError,
)

__all__ = ["SpecHeader"]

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

_TEMPLATE = """% models: <path/to/thing/being/modelled>
% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 {stem}.fuzz
% certified: <N> states, <M> transitions, <K> operations -- <why this run>"""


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


def _split_models(value: str) -> list[str]:
    """Return the comma-separated paths one ``models:`` line names."""
    return [part.strip() for part in value.split(",") if part.strip()]
