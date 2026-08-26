"""A whole probcli state space, in a form two runs can be compared by.

``-sstxt`` writes one text file per state and ``-save`` writes the transition
relation as Prolog facts, both keyed by probcli's own state numbers. Those
numbers are an artefact of exploration order, so diffing the raw export reports
differences that are not differences -- which makes it useless for the one job
it is wanted for.

This module re-keys the space by content: :mod:`punt_zspec.canonical` gives each
state an identity derived from its variables, and every transition names its
endpoints by those. Renumber every state and the export is byte-identical, which
is the property the tests pin and the reason the digest means anything.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Self, final

from punt_zspec.canonical import CanonicalState, TraceError, TraceLabel

__all__ = ["TraceExport"]

# One ``spec_trans(From,'Label',To).`` fact. The label is greedy up to the
# closing quote-comma, because operation arguments carry commas of their own:
# ``GateFatal(ztrue,0,{(sigA|->obThin),(sigB|->obThin)})`` is one label.
_FACT = re.compile(r"^spec_trans\(([^,]+),'(.*)',([^,)]+)\)\.\s*$")


@final
@dataclass(frozen=True, slots=True)
class TraceExport:
    """A whole state space, keyed by content and ready to write or compare."""

    constants: dict[str, str]
    states: tuple[CanonicalState, ...]
    transitions: tuple[dict[str, Any], ...]

    @classmethod
    def read(cls, states_dir: Path, saved: Path) -> Self:
        """Return the canonical export of one probcli run's saved state space."""
        by_id, constants = cls._states(states_dir)
        return cls(
            constants=constants,
            states=cls._distinct(by_id),
            transitions=cls._transitions(saved, by_id),
        )

    @staticmethod
    def _distinct(by_id: dict[str, CanonicalState]) -> tuple[CanonicalState, ...]:
        """Return each distinct state once, ordered by hash.

        Two probcli ids can name the same content -- that is the whole point of
        re-keying -- so the states file carries the state once and both
        transitions point at it.
        """
        unique = {state.hash: state for state in by_id.values()}
        return tuple(unique[key] for key in sorted(unique))

    @classmethod
    def _states(
        cls, states_dir: Path
    ) -> tuple[dict[str, CanonicalState], dict[str, str]]:
        """Return every state file keyed by probcli's id, and the shared constants.

        The constants block is identical in every file probcli writes, so a
        disagreement means the run explored more than one constants solution.
        That is a state space this canonical form cannot represent -- the
        hoisted record would have to name which -- so it is refused rather
        than resolved by picking one.
        """
        files = sorted(states_dir.glob("*.txt"))
        if not files:
            msg = (
                f"no state files under {states_dir}; probcli writes nothing and "
                "reports success when its -sstxt directory does not exist"
            )
            raise TraceError(msg)
        by_id: dict[str, CanonicalState] = {}
        blocks: list[dict[str, str]] = []
        for path in files:
            state, constants = CanonicalState.read(path.read_text(encoding="utf-8"))
            by_id[path.stem] = state
            if constants and constants not in blocks:
                blocks.append(constants)
        if len(blocks) > 1:
            msg = (
                f"{len(blocks)} distinct constants solutions in {states_dir}; "
                "a canonical export hoists constants into one record and cannot "
                "say which state belongs to which solution"
            )
            raise TraceError(msg)
        return by_id, blocks[0] if blocks else {}

    @classmethod
    def _transitions(
        cls, saved: Path, by_id: dict[str, CanonicalState]
    ) -> tuple[dict[str, Any], ...]:
        """Return every ``spec_trans`` fact, re-keyed onto state hashes."""
        records: list[dict[str, Any]] = []
        for line in saved.read_text(encoding="utf-8").splitlines():
            found = _FACT.match(line.strip())
            if found is None:
                continue
            source, label, target = found.group(1), found.group(2), found.group(3)
            parsed = TraceLabel.parse(label)
            records.append(
                {
                    "from": cls._endpoint(source, by_id, saved),
                    "op": parsed.op,
                    "args": list(parsed.args),
                    "results": list(parsed.results),
                    "to": cls._endpoint(target, by_id, saved),
                }
            )
        return tuple(sorted(records, key=cls._order))

    @staticmethod
    def _endpoint(state_id: str, by_id: dict[str, CanonicalState], saved: Path) -> str:
        """Return the hash of the state probcli's id names.

        A transition to a state with no file is not a canonicalization this can
        do partially: the endpoint would have to keep probcli's number, and one
        surviving number is enough to make two runs of the same specification
        differ.
        """
        state = by_id.get(state_id)
        if state is None:
            msg = (
                f"{saved.name} names state {state_id!r}, which has no state file; "
                "the export cannot key that transition by content"
            )
            raise TraceError(msg)
        return state.hash

    @staticmethod
    def _order(record: dict[str, Any]) -> tuple[str, ...]:
        """Return the sort key: content only, so exploration order cannot reach it."""
        return (
            str(record["from"]),
            str(record["op"]),
            json.dumps(record["args"]),
            json.dumps(record["results"]),
            str(record["to"]),
        )

    def states_bytes(self) -> bytes:
        """Return the states file: the constants record, then states by hash."""
        lines = [{"constants": dict(sorted(self.constants.items()))}]
        lines.extend(state.to_dict() for state in self.states)
        return self._jsonl(lines)

    def transitions_bytes(self) -> bytes:
        """Return the transitions file, sorted."""
        return self._jsonl(list(self.transitions))

    @property
    def digest(self) -> str:
        """Return the SHA-256 over the states file then the transitions file.

        One number for a whole state space: two runs agree if and only if this
        agrees, which is the comparison the re-keying exists to make possible.
        """
        running = hashlib.sha256()
        running.update(self.states_bytes())
        running.update(self.transitions_bytes())
        return running.hexdigest()

    def write(self, out_dir: Path, stem: str) -> tuple[Path, Path]:
        """Write both files beside each other and return their paths."""
        states = out_dir / f"{stem}.states.jsonl"
        transitions = out_dir / f"{stem}.transitions.jsonl"
        states.write_bytes(self.states_bytes())
        transitions.write_bytes(self.transitions_bytes())
        return states, transitions

    @staticmethod
    def _jsonl(records: list[dict[str, Any]]) -> bytes:
        """Return records as JSON Lines, with the key order each record declares."""
        body = "".join(
            json.dumps(record, separators=(",", ":")) + "\n" for record in records
        )
        return body.encode("utf-8")
