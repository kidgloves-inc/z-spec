"""The scene builders both client surfaces hand to the display commands.

``ShowCommand`` and ``BrowseCommand`` take a builder rather than calling the
renderer themselves, which keeps the command layer clear of lux. Both the CLI
verb and the MCP tool then need the same builder, and both wrote it as a local
closure — the same six-line unpacking of ``SpecReports``, twice, where a report
added to the bundle had to be remembered in two places or silently stop
rendering on one surface.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, final

from punt_zspec.applet import build_z_spec_scene
from punt_zspec.browser import build_browser_scene

if TYPE_CHECKING:
    from pathlib import Path

    from punt_zspec.types import Collection, SpecModel, SpecReports

__all__ = ["Scenes"]


@final
class Scenes:
    """The scenes a display command can be asked to build.

    Namespace rather than object: these are the two builders the commands'
    ``SceneBuilder`` protocols accept, and both surfaces reach them by the same
    name so neither can drift from the other.
    """

    @staticmethod
    def spec(spec: Path, model: SpecModel, reports: SpecReports) -> object:
        """Return the tabbed scene for one spec and every report beside it."""
        return build_z_spec_scene(
            spec,
            model,
            report=reports.report,
            fuzz=reports.fuzz,
            partition=reports.partition,
            audit=reports.audit,
        )

    @staticmethod
    def collection(
        collection: Collection, specs: list[tuple[SpecModel, Path]]
    ) -> object:
        """Return the tabbed scene for a whole tutorial collection."""
        return build_browser_scene(collection, specs)
