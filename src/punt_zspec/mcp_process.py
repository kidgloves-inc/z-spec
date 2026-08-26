"""The process a zspec MCP server runs in: which repo, which gate, which session.

Three facts are fixed for the life of the server and shared by every tool: the
repository the user has open, the enablement gate read against it, and the one
lux session that owns the menu. They are the server's *context* rather than
part of its tool surface, and keeping them here is what stops ``server.py``
being both at once.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_zspec.gate import EnablementGate
from punt_zspec.lux import ZSpecLuxSession
from punt_zspec.lux.project import ProjectRoot

if TYPE_CHECKING:
    from pathlib import Path

__all__ = ["ServerProcess"]


@final
class ServerProcess:
    """The repository one MCP server answers for, and what it answers with."""

    _root: Path
    _gate: EnablementGate
    _session: ZSpecLuxSession
    __slots__ = ("_gate", "_root", "_session")

    def __new__(cls, root: Path) -> Self:
        self = super().__new__(cls)
        self._root = root
        # The one gate (punt-kit tool-enable-disable.md §2.3). The marker under
        # the project root is re-read on every call, so no state outlives an
        # ``enable`` run.
        self._gate = EnablementGate(root)
        # One per server process: the persistent applet-identity lux client, the
        # display every render tool shares, and the menu listener. Constructed
        # lazily-connecting, so a down luxd never blocks import or the
        # check/test/animate tool surface. It is handed the same gate the tools
        # are guarded by, so the menu answers to the marker exactly as they do,
        # and re-reads it — never a startup snapshot.
        self._session = ZSpecLuxSession(self._gate.is_open, cwd=root)
        return self

    @classmethod
    def resolve(cls) -> Self:
        """Return the process for the repository Claude Code has open.

        Never ``Path.cwd()``: plugin.json runs the server as
        ``uv run --directory ${CLAUDE_PLUGIN_ROOT}``, and uv chdirs before exec,
        so for every plugin user the cwd is the z-spec checkout itself. One
        resolution serves the session, because it cannot change under it.
        """
        return cls(ProjectRoot.resolve().path)

    @property
    def root(self) -> Path:
        """Return the repository this server answers for."""
        return self._root

    @property
    def directory(self) -> str:
        """Return what the directory-taking tools default to.

        A ``"."`` default meant the cwd, which is that same checkout:
        ``/z-spec:enable`` deposited the guide, wrote the marker, and edited
        CLAUDE.md inside z-spec's own repo, reporting success while the user's
        repo went untouched.
        """
        return str(self._root)

    @property
    def gate(self) -> EnablementGate:
        """Return the enablement gate every tool is guarded by."""
        return self._gate

    @property
    def session(self) -> ZSpecLuxSession:
        """Return the lux session that owns this process's menu entries."""
        return self._session
