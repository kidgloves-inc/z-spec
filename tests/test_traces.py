"""Tests for the canonical trace export.

Two kinds of fixture, deliberately. The captured export under
``tests/fixtures/probcli/traces`` is a real probcli 1.16.0 run and pins the
shapes; everything about *canonicalization* is built here in ``tmp_path``,
because the property under test is that two exports of one state space agree,
and a captured pair of runs that happened to be numbered identically would
prove nothing. The renumbered space is derived from the original by a rule the
test states, so the two cannot drift apart.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from punt_zspec.canonical import CanonicalState, TraceError, TraceLabel
from punt_zspec.traces import TraceExport

_CAPTURED = Path(__file__).resolve().parent / "fixtures" / "probcli" / "traces"

_CONSTANTS = "/* Constants */\n   maxResults = 50\n"


def _state(**variables: str) -> str:
    """Return one ``-sstxt`` file's text: constants, then the given variables."""
    rows = "".join(f" & {name} = {value}\n" for name, value in variables.items())
    return f"{_CONSTANTS}/* Variables */\n{rows}"


def _space(root: Path, states: dict[str, str], facts: list[str]) -> tuple[Path, Path]:
    """Write one probcli state space to disk and return its two paths."""
    states_dir = root / "spec.states"
    states_dir.mkdir(parents=True, exist_ok=True)
    for name, text in states.items():
        (states_dir / f"{name}.txt").write_text(text, encoding="utf-8")
    saved = root / "spec.saved"
    saved.write_text("".join(f"{fact}\n" for fact in facts), encoding="utf-8")
    return states_dir, saved


# The same three-state space under two numberings. Nothing but the integers
# differs, and probcli's integers are an artefact of exploration order.
_ORIGINAL_STATES = {
    "root": "",
    "0": _CONSTANTS,
    "1": _state(count="0", phase="idle"),
    "2": _state(count="1", phase="busy"),
}
_ORIGINAL_FACTS = [
    "spec_trans(root,'$initialise_machine',1).",
    "spec_trans(0,'$initialise_machine',1).",
    "spec_trans(1,'Step(1)',2).",
    "spec_trans(2,'Stop',1).",
]
_RENUMBERED_STATES = {
    "root": "",
    "70": _CONSTANTS,
    "42": _state(count="1", phase="busy"),
    "91": _state(count="0", phase="idle"),
}
_RENUMBERED_FACTS = [
    "spec_trans(root,'$initialise_machine',91).",
    "spec_trans(70,'$initialise_machine',91).",
    "spec_trans(91,'Step(1)',42).",
    "spec_trans(42,'Stop',91).",
]


# ---------------------------------------------------------------------------
# the property the whole module exists for
# ---------------------------------------------------------------------------


def test_renumbering_every_state_changes_nothing(tmp_path: Path) -> None:
    """The same space under different numbers must export the same bytes.

    This is the defect the canonical form removes: probcli numbers states in
    exploration order, so a change that reorders nothing anyone cares about
    still renumbers the space, and a raw diff reports every state as new.
    """
    original = TraceExport.read(
        *_space(tmp_path / "a", _ORIGINAL_STATES, _ORIGINAL_FACTS)
    )
    renumbered = TraceExport.read(
        *_space(tmp_path / "b", _RENUMBERED_STATES, _RENUMBERED_FACTS)
    )

    assert original.states_bytes() == renumbered.states_bytes()
    assert original.transitions_bytes() == renumbered.transitions_bytes()
    assert original.digest == renumbered.digest


def test_a_changed_variable_changes_the_digest(tmp_path: Path) -> None:
    """Id-independence must not be indifference: real differences still show."""
    states = dict(_ORIGINAL_STATES) | {"2": _state(count="2", phase="busy")}

    original = TraceExport.read(
        *_space(tmp_path / "a", _ORIGINAL_STATES, _ORIGINAL_FACTS)
    )
    changed = TraceExport.read(*_space(tmp_path / "b", states, _ORIGINAL_FACTS))

    assert original.digest != changed.digest


# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------


def test_constants_are_kept_once_and_excluded_from_state_hashes(
    tmp_path: Path,
) -> None:
    """probcli repeats the constants block in every state file.

    Folding it into each hash would make every state's identity depend on values
    identical across all of them, so changing one constant would report every
    state as new.
    """
    without = {
        name: text.replace(_CONSTANTS, "") for name, text in _ORIGINAL_STATES.items()
    }

    with_constants = TraceExport.read(
        *_space(tmp_path / "a", _ORIGINAL_STATES, _ORIGINAL_FACTS)
    )
    plain = TraceExport.read(*_space(tmp_path / "b", without, _ORIGINAL_FACTS))

    assert with_constants.constants == {"maxResults": "50"}
    assert plain.constants == {}
    real = {s.hash for s in with_constants.states if s.variables}
    assert real == {s.hash for s in plain.states if s.variables}


def test_the_constants_record_leads_the_states_file(tmp_path: Path) -> None:
    export = TraceExport.read(*_space(tmp_path, _ORIGINAL_STATES, _ORIGINAL_FACTS))

    first = json.loads(export.states_bytes().decode().splitlines()[0])

    assert first == {"constants": {"maxResults": "50"}}


def test_two_constants_solutions_are_refused_not_merged(tmp_path: Path) -> None:
    """A hoisted record cannot say which state belongs to which solution."""
    states = dict(_ORIGINAL_STATES) | {
        "3": "/* Constants */\n   maxResults = 99\n/* Variables */\n & count = 0\n"
    }

    with pytest.raises(TraceError, match="distinct constants solutions"):
        TraceExport.read(*_space(tmp_path, states, _ORIGINAL_FACTS))


# ---------------------------------------------------------------------------
# ordering
# ---------------------------------------------------------------------------


def test_states_are_sorted_by_hash(tmp_path: Path) -> None:
    export = TraceExport.read(*_space(tmp_path, _ORIGINAL_STATES, _ORIGINAL_FACTS))

    hashes = [state.hash for state in export.states]

    assert hashes == sorted(hashes)


def test_transitions_are_sorted_and_the_fact_order_does_not_reach_them(
    tmp_path: Path,
) -> None:
    """probcli emits facts in exploration order; the export must not carry it."""
    forwards = TraceExport.read(
        *_space(tmp_path / "a", _ORIGINAL_STATES, _ORIGINAL_FACTS)
    )
    backwards = TraceExport.read(
        *_space(tmp_path / "b", _ORIGINAL_STATES, list(reversed(_ORIGINAL_FACTS)))
    )

    assert forwards.transitions_bytes() == backwards.transitions_bytes()
    keys = [(t["from"], t["op"], t["to"]) for t in forwards.transitions]
    assert keys == sorted(keys)


def test_a_variable_order_probcli_did_not_promise_does_not_reach_the_hash(
    tmp_path: Path,
) -> None:
    shuffled = dict(_ORIGINAL_STATES) | {"1": _state(phase="idle", count="0")}

    original = TraceExport.read(
        *_space(tmp_path / "a", _ORIGINAL_STATES, _ORIGINAL_FACTS)
    )
    reordered = TraceExport.read(*_space(tmp_path / "b", shuffled, _ORIGINAL_FACTS))

    assert original.digest == reordered.digest


# ---------------------------------------------------------------------------
# label parsing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "op", "args", "results"),
    [
        ("Stop", "Stop", (), ()),
        ("$initialise_machine", "$initialise_machine", (), ()),
        ("Step(1)", "Step", ("1",), ()),
        ("Step(1,2)", "Step", ("1", "2"), ()),
        ("Read-->value", "Read", (), ("value",)),
        ("Read(3)-->value", "Read", ("3",), ("value",)),
        ("Read(3)-->a,b", "Read", ("3",), ("a", "b")),
        (
            "GateFatal(ztrue,0,{(sigA|->obThin),(sigB|->obThin)})-->vbFatal",
            "GateFatal",
            ("ztrue", "0", "{(sigA|->obThin),(sigB|->obThin)}"),
            ("vbFatal",),
        ),
        (
            "Set({(a|->1),(b|->2)},{c,d})",
            "Set",
            ("{(a|->1),(b|->2)}", "{c,d}"),
            (),
        ),
    ],
    ids=[
        "bare",
        "probcli-bookkeeping",
        "one-arg",
        "two-args",
        "result-only",
        "arg-and-result",
        "two-results",
        "nested-maplets-and-a-result",
        "two-nested-args",
    ],
)
def test_label_parsing(
    label: str, op: str, args: tuple[str, ...], results: tuple[str, ...]
) -> None:
    """A comma inside a maplet set belongs to the value, not to the argument list.

    ``{(sigA|->obThin),(sigB|->obThin)}`` is one argument, and a split that
    counts commas without counting braces turns it into two.
    """
    parsed = TraceLabel.parse(label)

    assert (parsed.op, parsed.args, parsed.results) == (op, args, results)


def test_a_maplet_arrow_is_not_a_results_arrow() -> None:
    """``|->`` and ``-->`` share two characters and mean different things."""
    parsed = TraceLabel.parse("Set({(a|->1)})")

    assert parsed.results == ()
    assert parsed.args == ("{(a|->1)}",)


# ---------------------------------------------------------------------------
# the state kinds probcli writes
# ---------------------------------------------------------------------------


def test_the_three_state_kinds_get_distinct_identities() -> None:
    """The root node, the constants node, and a real state are all endpoints.

    All three need an identity, and two of them hold no variables at all — so
    each kind is tagged before hashing rather than left to collide on an empty
    variable set.
    """
    root, _ = CanonicalState.read("")
    setup, _ = CanonicalState.read(_CONSTANTS)
    real, _ = CanonicalState.read(_state(count="0"))

    assert len({root.hash, setup.hash, real.hash}) == 3
    assert root.variables == {}
    assert setup.variables == {}
    assert real.variables == {"count": "0"}


def test_a_transition_to_a_state_with_no_file_is_refused(tmp_path: Path) -> None:
    """Keeping probcli's number for one endpoint would undo the whole re-keying."""
    facts = [*_ORIGINAL_FACTS, "spec_trans(1,'Step(9)',99)."]

    with pytest.raises(TraceError, match="no state file"):
        TraceExport.read(*_space(tmp_path, _ORIGINAL_STATES, facts))


def test_an_absent_states_directory_is_refused(tmp_path: Path) -> None:
    """probcli writes nothing and exits 0 when its -sstxt directory is missing."""
    empty = tmp_path / "spec.states"
    empty.mkdir()
    saved = tmp_path / "spec.saved"
    saved.write_text("", encoding="utf-8")

    with pytest.raises(TraceError, match="no state files"):
        TraceExport.read(empty, saved)


# ---------------------------------------------------------------------------
# against a real probcli run
# ---------------------------------------------------------------------------


def test_the_captured_export_reads_as_probcli_wrote_it() -> None:
    """search-panel at -mc 100000 -nodead: 39 transitions fired, 9 state files."""
    export = TraceExport.read(
        _CAPTURED / "search-panel.states", _CAPTURED / "search-panel.saved"
    )

    assert export.constants == {"maxResults": "50"}
    assert len(export.states) == 9
    assert len(export.transitions) == 39
    assert {t["op"] for t in export.transitions} >= {
        "$initialise_machine",
        "EnterQuery",
        "ReceiveResults",
        "SelectResult",
    }
    receive = next(t for t in export.transitions if t["op"] == "ReceiveResults")
    assert receive["args"] == ["{RESULTID1}"]
    assert all(len(t["from"]) == 64 for t in export.transitions)
