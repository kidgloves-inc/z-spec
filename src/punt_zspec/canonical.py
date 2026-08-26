"""What a state and a transition label are, once probcli's numbering is gone.

``-sstxt`` addresses each state by the integer probcli happened to assign it,
and that integer is an artefact of exploration order: the same specification
explored twice produces the same space under different numbers. So a state's
identity here is the SHA-256 of its own variables, canonically ordered and
rendered, and nothing else.

Constants are excluded from that hash. probcli repeats the ``/* Constants */``
block in every state file, and folding it into each state would make every
state's identity depend on values identical across all of them -- change one
constant and every state reports as new. :mod:`punt_zspec.traces` keeps them
once, in a record of their own.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Self, final

__all__ = ["CanonicalState", "TraceError", "TraceLabel"]

_CONSTANTS_MARKER = "/* Constants */"
_VARIABLES_MARKER = "/* Variables */"

# probcli's own separator between an operation's arguments and its outputs.
# Distinct from the ``|->`` inside a maplet, which shares only two characters.
_RESULTS = "-->"

_OPENING = "({["
_CLOSING = ")}]"


class TraceError(Exception):
    """An export could not be canonicalized, naming what stopped it."""


@final
@dataclass(frozen=True, slots=True)
class TraceLabel:
    """One transition's operation, its arguments, and its outputs."""

    op: str
    args: tuple[str, ...]
    results: tuple[str, ...]

    @classmethod
    def parse(cls, label: str) -> Self:
        """Return the operation a probcli transition label names.

        Four shapes occur: a bare ``Op``, ``Op(args)``, ``Op-->results``, and
        ``Op(args)-->results``. probcli's own bookkeeping operations
        (``$initialise_machine``, ``$setup_constants``) arrive as the first.
        """
        head, results = cls._split_results(label.strip())
        op, args = cls._split_args(head)
        return cls(op=op, args=args, results=results)

    @classmethod
    def _split_results(cls, label: str) -> tuple[str, tuple[str, ...]]:
        """Return the label's head and its outputs, split at the top-level arrow."""
        index = cls._find(label, _RESULTS)
        if index < 0:
            return label, ()
        return label[:index], cls._items(label[index + len(_RESULTS) :])

    @classmethod
    def _split_args(cls, head: str) -> tuple[str, tuple[str, ...]]:
        """Return an operation name and its arguments, split at the top-level paren."""
        index = cls._find(head, "(")
        if index < 0 or not head.endswith(")"):
            return head, ()
        return head[:index], cls._items(head[index + 1 : -1])

    @staticmethod
    def _find(text: str, needle: str) -> int:
        """Return where ``needle`` first appears outside every bracket, or -1."""
        depth = 0
        for index, char in enumerate(text):
            # The needle is tested before the depth is adjusted, because the
            # needle can itself be an opening bracket: counting first meant an
            # ``(`` at depth 0 raised the depth and was never recognised, so
            # every ``Op(args)`` label parsed as a bare operation name.
            if depth == 0 and text.startswith(needle, index):
                return index
            if char in _OPENING:
                depth += 1
            elif char in _CLOSING:
                depth -= 1
        return -1

    @staticmethod
    def _items(text: str) -> tuple[str, ...]:
        """Return a comma-separated list split only at the top level.

        An argument is routinely a set of maplets --
        ``{(sigA|->obThin),(sigB|->obThin)}`` -- whose commas are nested one
        brace deep and belong to the value rather than to the list.
        """
        items: list[str] = []
        depth = 0
        current: list[str] = []
        for char in text:
            if char in _OPENING:
                depth += 1
            elif char in _CLOSING:
                depth -= 1
            if char == "," and depth == 0:
                items.append("".join(current).strip())
                current = []
                continue
            current.append(char)
        tail = "".join(current).strip()
        if tail:
            items.append(tail)
        return tuple(items)


@final
@dataclass(frozen=True, slots=True)
class CanonicalState:
    """One state, identified by what it holds rather than by its number."""

    hash: str
    variables: dict[str, str]

    @classmethod
    def read(cls, text: str) -> tuple[Self, dict[str, str]]:
        """Return the state one ``-sstxt`` file holds, and the constants beside it.

        Three kinds of file appear. A real state carries both blocks; the
        constants-setup node carries only ``/* Constants */``; the artificial
        root node is empty. All three are transition endpoints, so all three
        need an identity, and each kind is tagged before hashing so a
        variable-less state can never collide with a real one.
        """
        constants = cls._block(text, _CONSTANTS_MARKER)
        variables = cls._block(text, _VARIABLES_MARKER)
        if variables:
            canonical = cls._render("variables", variables)
        elif constants:
            canonical = cls._render("setup", constants)
        else:
            canonical = "root"
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return cls(hash=digest, variables=variables), constants

    @staticmethod
    def _render(kind: str, entries: dict[str, str]) -> str:
        """Return the text a state is hashed from: its kind, then sorted entries."""
        rows = "\n".join(f"{name} = {value}" for name, value in sorted(entries.items()))
        return f"{kind}\n{rows}"

    @staticmethod
    def _block(text: str, marker: str) -> dict[str, str]:
        """Return one ``/* ... */`` block's ``name = value`` entries.

        Entries are read into a mapping, so probcli's own line order -- which
        it need not promise -- cannot reach the hash.
        """
        if marker not in text:
            return {}
        rest = text.split(marker, 1)[1]
        entries: dict[str, str] = {}
        for raw in rest.splitlines():
            line = raw.strip().removeprefix("&").strip()
            if line.startswith("/*"):
                break  # the next block begins; this one is complete
            name, separator, value = line.partition("=")
            if separator:
                entries[name.strip()] = value.strip()
        return entries

    def to_dict(self) -> dict[str, Any]:  # PY-TS-14 OK: JSON wire boundary
        """Return the state as its JSONL record."""
        return {"hash": self.hash, "vars": dict(sorted(self.variables.items()))}
