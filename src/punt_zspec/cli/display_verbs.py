"""The verbs that render a spec, a collection, or a directory in lux."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from punt_zspec.cli.app import TEX_ARG, TOML_ARG, app, unwrap


@app.command()
def show(
    file: Annotated[Path, TEX_ARG],
) -> None:
    """Display a Z specification and its reports in lux."""
    from punt_zspec.commands.show import ShowCommand
    from punt_zspec.display import LuxDisplay
    from punt_zspec.scenes import Scenes

    result = ShowCommand(build=Scenes.spec, display=LuxDisplay()).run(file)
    unwrap(result)
    typer.echo(result.to_json())


@app.command()
def browse(
    manifest: Annotated[Path, TOML_ARG],
) -> None:
    """Open a Z spec collection in the tutorial browser."""
    from punt_zspec.commands.browse import BrowseCommand
    from punt_zspec.display import LuxDisplay
    from punt_zspec.scenes import Scenes

    result = BrowseCommand(build=Scenes.collection, display=LuxDisplay()).run(manifest)
    unwrap(result)
    typer.echo(result.to_json())


@app.command()
def pick(
    directory: Annotated[
        Path,
        typer.Argument(
            help="Directory to search for .tex Z specs",
            exists=True,
            file_okay=False,
            dir_okay=True,
        ),
    ] = Path(),
) -> None:
    """Discover a directory's Z specs and display them in a picker."""
    from punt_zspec.browser import build_spec_picker
    from punt_zspec.commands.picker import PickerCommand
    from punt_zspec.display import LuxDisplay

    # build_spec_picker matches PickerSceneBuilder(specs, root) — pass it directly.
    result = PickerCommand(build=build_spec_picker, display=LuxDisplay()).run(directory)
    unwrap(result)
    typer.echo(result.to_json())
