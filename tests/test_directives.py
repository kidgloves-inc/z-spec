"""Tests for punt_zspec.directives — the header-directive grammar.

The parser's job is to be strict where a mistake would otherwise be silent. A
misspelled key that fell through as prose would read to its author as a claim
under check while nothing checked it, so the table below spends most of its
rows on refusals rather than on the happy path.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from punt_zspec.certification import (
    CertifiedCounts,
    CertifyDirective,
    DirectiveError,
)
from punt_zspec.directives import SpecHeader

_CERTIFY = "% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 spec.fuzz"
_CERTIFIED = "% certified: 8 states, 39 transitions, 13 operations -- a good run"
_BODY = "\\documentclass[a4paper]{article}\n\\begin{document}\n"


def _source(*header: str) -> str:
    return "\n".join([*header, "", _BODY])


def _header(*extra: str) -> SpecHeader:
    return SpecHeader.parse(_source(_CERTIFY, _CERTIFIED, *extra), "spec")


# ---------------------------------------------------------------------------
# what parses
# ---------------------------------------------------------------------------


def test_the_three_keys_are_read() -> None:
    header = _header("% models: docs/design.md")

    assert header.models == ("docs/design.md",)
    assert header.certify.fuzz_target == "spec.fuzz"
    assert header.certified.states == 8
    assert header.certified.transitions == 39
    assert header.certified.operations == 13
    assert header.certified.prose == "a good run"


def test_models_accumulates_across_lines_and_commas() -> None:
    """One spec models several things, and an author may say so either way."""
    header = _header("% models: a.md, b.swift", "% models: c.go")

    assert header.models == ("a.md", "b.swift", "c.go")


def test_leading_whitespace_and_padding_are_tolerated() -> None:
    header = SpecHeader.parse(
        _source("%   certify:   probcli -nodead spec.fuzz  ", _CERTIFIED), "spec"
    )

    assert header.certify.flags == ("-nodead",)


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("-- a good run", "a good run"),
        ("-- a run -- with a dash in the prose", "a run -- with a dash in the prose"),
        ("--", ""),
        ("", ""),
    ],
    ids=["prose", "dashes", "bare-separator", "no-separator"],
)
def test_prose_is_whatever_follows_the_first_separator(
    tail: str, expected: str
) -> None:
    """An author who recorded counts and said nothing has still recorded counts.

    Refusing a bare or absent ``--`` would make the punctuation load-bearing on
    a line whose numbers are the part verify checks.
    """
    line = f"% certified: 1 states, 2 transitions, 3 operations {tail}".rstrip()

    parsed = SpecHeader.parse(_source(_CERTIFY, line), "spec").certified

    assert (parsed.states, parsed.transitions, parsed.operations) == (1, 2, 3)
    assert parsed.prose == expected


# ---------------------------------------------------------------------------
# what is prose, and stays prose
# ---------------------------------------------------------------------------


def test_a_capitalised_key_is_prose() -> None:
    """The corpus is full of `% Type-check: fuzz -t x.tex` lines.

    They are instructions to a reader, not claims to a tool, and the leading
    character class is the whole thing keeping the two vocabularies apart.
    """
    header = SpecHeader.parse(
        _source("% Type-check: fuzz -t spec.tex", _CERTIFY, _CERTIFIED), "spec"
    )

    assert header.models == ()


def test_the_shipped_corpus_parses_as_prose() -> None:
    """A real header from examples/ must not trip the grammar.

    Pinned against the file rather than a copy of it: the corpus moves, and a
    directive-shaped line appearing there should fail here rather than at the
    next person to run verify.
    """
    spec = Path(__file__).resolve().parents[1] / "examples" / "animation-hints-bad.tex"

    with pytest.raises(DirectiveError, match="declares no"):
        SpecHeader.parse(spec.read_text(encoding="utf-8"), spec.stem)


def test_directives_below_documentclass_are_not_read() -> None:
    """The header is the leading comment block, and stops where the LaTeX begins."""
    source = "\n".join([_CERTIFY, _CERTIFIED, _BODY, "% models: too-late.md"])

    assert SpecHeader.parse(source, "spec").models == ()


# ---------------------------------------------------------------------------
# what is refused
# ---------------------------------------------------------------------------


def test_an_unknown_lowercase_key_is_an_error() -> None:
    with pytest.raises(DirectiveError, match="unknown header directive 'certifed'"):
        _header("% certifed: 1 states, 2 transitions, 3 operations -- typo")


@pytest.mark.parametrize(
    "present", [_CERTIFY, _CERTIFIED], ids=["only-certify", "only-certified"]
)
def test_a_missing_directive_names_the_lines_to_add(present: str) -> None:
    with pytest.raises(DirectiveError) as raised:
        SpecHeader.parse(_source(present), "spec")

    message = str(raised.value)
    assert "% certify: probcli" in message
    assert "% certified: <N> states" in message
    assert "spec.fuzz" in message


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("fuzz -t spec.fuzz", "must read"),
        ("probcli", "must read"),
        ("probcli -nodead other.fuzz", "produces spec.fuzz"),
        ("probcli -nodead spec.tex", "produces spec.fuzz"),
        ("probcli -quiet spec.fuzz", "not an allowed flag"),
        ("probcli -mc spec.fuzz", r"takes 1 argument"),
        ("probcli -mc -nodead spec.fuzz", "takes a number"),
        ("probcli -p DEFAULT_SETSIZE spec.fuzz", r"takes 2 argument"),
    ],
    ids=[
        "not-probcli",
        "no-target",
        "foreign-stem",
        "not-a-fuzz-file",
        "unknown-flag",
        "mc-with-nothing-after-it",
        "mc-eats-the-next-flag",
        "p-missing-a-value",
    ],
)
def test_a_certify_line_is_checked_token_by_token(value: str, expected: str) -> None:
    with pytest.raises(DirectiveError, match=expected):
        CertifyDirective.parse(value, "spec")


@pytest.mark.parametrize(
    "value",
    [
        "8 states, 39 transitions",
        "eight states, 39 transitions, 13 operations",
        "8 states 39 transitions 13 operations",
        "-- prose but no counts",
    ],
    ids=["two-counts", "words", "no-commas", "prose-only"],
)
def test_an_unreadable_certified_line_is_an_error(value: str) -> None:
    with pytest.raises(DirectiveError, match="certified: cannot read"):
        CertifiedCounts.parse(value)


# ---------------------------------------------------------------------------
# the argv verify actually runs
# ---------------------------------------------------------------------------


def test_coverage_is_added_when_the_header_omits_it() -> None:
    """The census is verify's own instrument, not the author's to withhold."""
    parsed = CertifyDirective.parse("probcli -mc 100 -nodead spec.fuzz", "spec")

    assert parsed.probcli_args() == ["-mc", "100", "-nodead", "-coverage"]


def test_coverage_is_not_duplicated_when_the_header_asks_for_it() -> None:
    parsed = CertifyDirective.parse("probcli -coverage spec.fuzz", "spec")

    assert parsed.probcli_args() == ["-coverage"]


def test_the_recorded_flags_reach_probcli_in_order() -> None:
    parsed = CertifyDirective.parse(
        "probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 -p TIME_OUT 500 spec.fuzz",
        "spec",
    )

    assert parsed.probcli_args() == [
        "-mc",
        "100000",
        "-nodead",
        "-p",
        "DEFAULT_SETSIZE",
        "1",
        "-p",
        "TIME_OUT",
        "500",
        "-coverage",
    ]


# ---------------------------------------------------------------------------
# --record's line rendering
# ---------------------------------------------------------------------------


def test_render_keeps_the_author_prose_and_adds_the_stamp() -> None:
    counts = CertifiedCounts(8, 39, 13, prose="the shipped behaviour")

    assert counts.render("(probcli 1.16.0, 2026-08-25)") == (
        "% certified: 8 states, 39 transitions, 13 operations "
        "-- the shipped behaviour (probcli 1.16.0, 2026-08-25)"
    )


def test_render_replaces_a_previous_stamp_rather_than_appending() -> None:
    """Re-recording must not grow a parenthesis per run."""
    counts = CertifiedCounts(
        8, 39, 13, prose="the shipped behaviour (probcli 1.15.1, 2026-01-01)"
    )

    rendered = counts.render("(probcli 1.16.0, 2026-08-25)")

    assert rendered.count("probcli") == 1
    assert rendered.endswith("-- the shipped behaviour (probcli 1.16.0, 2026-08-25)")


def test_render_with_no_prose_carries_the_stamp_alone() -> None:
    assert (
        CertifiedCounts(1, 2, 3)
        .render("(probcli 1.16.0, 2026-08-25)")
        .endswith("3 operations -- (probcli 1.16.0, 2026-08-25)")
    )
