"""Partition analysis report and its constituent partition types."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class PartitionStatus(StrEnum):
    """Status of a single test partition."""

    accepted = "accepted"
    rejected = "rejected"
    pruned = "pruned"


@dataclass(frozen=True)
class Partition:
    """A single test partition derived from TTF analysis."""

    id: int
    class_name: str  # "happy-path", "boundary: min input", "rejected", etc.
    branch: int | None  # which behavioral branch, None for rejected/pruned
    status: PartitionStatus
    inputs: dict[str, Any]
    pre_state: dict[str, Any]
    post_state: dict[str, Any] | None
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id,
            "class": self.class_name,
            "status": self.status.value,
            "inputs": self.inputs,
            "preState": self.pre_state,
            "notes": self.notes,
        }
        if self.branch is not None:
            result["branch"] = self.branch
        if self.post_state is not None:
            result["postState"] = self.post_state
        return result


@dataclass(frozen=True)
class OperationPartitions:
    """Partition analysis for a single Z operation."""

    name: str
    kind: str  # "delta" or "xi"
    inputs: list[dict[str, Any]]  # [{"name": ..., "type": ..., "constraints": [...]}]
    state_vars: list[str]
    branches: list[dict[str, Any]]
    partitions: list[Partition]

    @property
    def summary(self) -> dict[str, int]:
        """Return the partition counts, one entry per status plus the total.

        Folded from the enum rather than written out, so a status added to
        ``PartitionStatus`` is counted here without a fourth near-identical
        comprehension being remembered.
        """
        counted = Counter(p.status for p in self.partitions)
        return {"total": len(self.partitions)} | {
            status.value: counted[status] for status in PartitionStatus
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "inputs": self.inputs,
            "stateVars": self.state_vars,
            "branches": self.branches,
            "partitions": [p.to_dict() for p in self.partitions],
            "summary": self.summary,
        }


@dataclass(frozen=True)
class PartitionReport:
    """Complete partition analysis report."""

    specification: str
    timestamp: str  # ISO 8601
    operations: list[OperationPartitions]
    # How the author cited the specification's constraints -- schema names,
    # line numbers, section numbers. It is the author's, not this tool's: the
    # report is validated and persisted here, never generated, so a convention
    # the round trip drops is a convention the next reader cannot follow back
    # to the source. str | None (PY-TS-14): absent is a real state, and an
    # absent convention must not be persisted as an empty one.
    citation_convention: str | None = None

    @property
    def _totals(self) -> Counter[PartitionStatus]:
        """Return every partition in the report, counted by status."""
        return Counter(p.status for op in self.operations for p in op.partitions)

    @property
    def total_partitions(self) -> int:
        return self._totals.total()

    @property
    def total_accepted(self) -> int:
        return self._totals[PartitionStatus.accepted]

    @property
    def total_rejected(self) -> int:
        return self._totals[PartitionStatus.rejected]

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "specification": self.specification,
            "timestamp": self.timestamp,
            "operations": [op.to_dict() for op in self.operations],
        }
        if self.citation_convention is not None:
            result["citationConvention"] = self.citation_convention
        return result
