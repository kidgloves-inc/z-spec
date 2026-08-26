"""The verbs that report on the toolchain and switch z-spec on and off."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, final

import typer

from punt_zspec.cli.app import DIR_ARG, Surface, app

__all__ = ["RepoVerbs"]


@final
class RepoVerbs:
    """The verbs that report on the toolchain and switch z-spec on and off.

    A namespace over the verbs, not an object: each is registered on ``app`` as
    the class body is evaluated, and grouping them is what keeps a family's
    verbs together as the CLI grows.
    """

    @staticmethod
    @app.command()
    def doctor() -> None:
        """Check Z specification environment health."""
        from punt_zspec.commands.doctor import DoctorCommand

        health = DoctorCommand().run().unwrap()
        typer.echo(f"z-spec {health.version}")
        fuzz_status = f"OK ({health.fuzz})" if health.fuzz else "NOT FOUND"
        prob_status = f"OK ({health.probcli})" if health.probcli else "NOT FOUND"
        typer.echo(f"  fuzz:    {fuzz_status}")
        typer.echo(f"  probcli: {prob_status}")

        if not health.healthy:
            raise typer.Exit(1)

    @staticmethod
    @app.command()
    def enable(
        directory: Annotated[Path, DIR_ARG] = Path(),
    ) -> None:
        """Turn z-spec on in this repository."""
        from punt_zspec.commands.enable import EnableCommand

        Surface.echo_enablement(EnableCommand().run(directory))

    @staticmethod
    @app.command()
    def disable(
        directory: Annotated[Path, DIR_ARG] = Path(),
    ) -> None:
        """Turn z-spec off in this repository, leaving its files dormant."""
        from punt_zspec.commands.disable import DisableCommand

        Surface.echo_enablement(DisableCommand().run(directory))

    @staticmethod
    @app.command()
    def mcp() -> None:
        """Start the MCP server (stdio transport)."""
        from punt_zspec.server import mcp as mcp_server

        mcp_server.run(transport="stdio")
