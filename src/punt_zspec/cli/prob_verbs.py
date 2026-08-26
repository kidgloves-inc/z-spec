"""The verbs that drive fuzz and probcli."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, final

import typer

from punt_zspec.cli.app import TEX_ARG, Surface, app

__all__ = ["ProbVerbs"]


@final
class ProbVerbs:
    """The verbs that drive fuzz and probcli.

    A namespace over the verbs, not an object: each is registered on ``app`` as
    the class body is evaluated, and grouping them is what keeps a family's
    verbs together as the CLI grows.
    """

    @staticmethod
    @app.command()
    def check(
        file: Annotated[Path, TEX_ARG],
    ) -> None:
        """Type-check a Z specification with fuzz."""
        from punt_zspec.commands.check import CheckCommand

        fuzz = Surface.unwrap(CheckCommand().run(file))
        if fuzz.ok:
            typer.echo(f"fuzz: {file.name} OK")
            return
        typer.echo(f"fuzz: {file.name} FAIL", err=True)
        for e in fuzz.errors:
            typer.echo(f"  {e.line}:{e.column}: {e.message}", err=True)
        raise typer.Exit(1)

    @staticmethod
    @app.command()
    def test(
        file: Annotated[Path, TEX_ARG],
        setsize: Annotated[
            int, typer.Option("--setsize", "-s", help="Default set size")
        ] = 2,
        max_ops: Annotated[
            int, typer.Option("--max-ops", help="Max operations")
        ] = 1000,
        max_inits: Annotated[
            int, typer.Option("--max-inits", help="Max initialisations")
        ] = 50,
        timeout: Annotated[
            int, typer.Option("--timeout", "-t", help="Timeout in ms")
        ] = 30000,
    ) -> None:
        """Run full probcli test suite and save report."""
        from punt_zspec.commands.test import TestCommand
        from punt_zspec.options import ProbOptions

        options = ProbOptions(
            setsize=setsize, max_ops=max_ops, max_inits=max_inits, timeout_ms=timeout
        )
        report = Surface.unwrap(TestCommand().run(file, options))
        Surface.echo_prob_report(report)

    @staticmethod
    @app.command()
    def animate(
        file: Annotated[Path, TEX_ARG],
        steps: Annotated[
            int, typer.Option("--steps", "-n", help="Animation steps")
        ] = 20,
        setsize: Annotated[
            int, typer.Option("--setsize", "-s", help="Default set size")
        ] = 2,
    ) -> None:
        """Animate a Z specification with probcli."""
        from punt_zspec.commands.animate import AnimateCommand
        from punt_zspec.options import AnimateOptions

        options = AnimateOptions(steps=steps, setsize=setsize)
        report = Surface.unwrap(AnimateCommand().run(file, options))
        Surface.echo_prob_report(report)

    @staticmethod
    @app.command(name="model-check")
    def model_check(
        file: Annotated[Path, TEX_ARG],
        setsize: Annotated[
            int, typer.Option("--setsize", "-s", help="Default set size")
        ] = 2,
        max_ops: Annotated[
            int, typer.Option("--max-ops", help="Max operations")
        ] = 1000,
        max_inits: Annotated[
            int, typer.Option("--max-inits", help="Max initialisations")
        ] = 50,
        timeout: Annotated[
            int, typer.Option("--timeout", "-t", help="Timeout in ms")
        ] = 30000,
    ) -> None:
        """Model-check a Z specification with probcli."""
        from punt_zspec.commands.model_check import ModelCheckCommand
        from punt_zspec.options import ProbOptions

        options = ProbOptions(
            setsize=setsize, max_ops=max_ops, max_inits=max_inits, timeout_ms=timeout
        )
        report = Surface.unwrap(ModelCheckCommand().run(file, options))
        Surface.echo_prob_report(report)

    @staticmethod
    @app.command()
    def verify(
        file: Annotated[Path, TEX_ARG],
        record: Annotated[
            bool,
            typer.Option(
                "--record", help="Rewrite the certified: line with fresh counts"
            ),
        ] = False,
        as_json: Annotated[
            bool, typer.Option("--json", help="Emit the verdict as JSON")
        ] = False,
    ) -> None:
        """Re-run a spec's recorded certification and check what its header claims.

        Exit 0 when the run agrees with the header, 1 when it does not or the run
        itself failed, and 2 when the header cannot be read — three answers,
        because "this spec no longer matches its claim" and "this spec never made
        one" call for different things from whoever is reading.
        """
        from punt_zspec.commands.verify import VerifyCommand
        from punt_zspec.verification import Verdict

        report = Surface.unwrap(VerifyCommand().run(file, record=record))
        written = record and report.recordable
        if as_json:
            typer.echo(json.dumps(report.to_dict(), indent=2))
        elif written:
            typer.echo(report.render_recorded())
        else:
            typer.echo(report.render(), err=not report.ok)
        if written:
            # The caller asked for the header to be settled and it was, so
            # there is nothing left for them to act on. Exiting non-zero here
            # would abort the very script that requested the update.
            return
        if report.verdict is Verdict.header_invalid:
            raise typer.Exit(2)
        if not report.ok:
            raise typer.Exit(1)

    @staticmethod
    @app.command(name="export-traces")
    def export_traces(
        file: Annotated[Path, TEX_ARG],
        out: Annotated[
            Path | None,
            typer.Option("--out", help="Directory to write the export into"),
        ] = None,
    ) -> None:
        """Export the explored state space in a form two runs can be compared by.

        Runs the spec's own ``certify:`` invocation (or the model-check defaults),
        saves probcli's state space, and re-keys it by content: a state is
        identified by the SHA-256 of its variables, not by the number probcli
        happened to give it, so renumbering changes nothing. Writes
        ``<stem>.states.jsonl`` and ``<stem>.transitions.jsonl`` and prints the
        export's digest.
        """
        from punt_zspec.commands.export_traces import ExportTracesCommand

        report = Surface.unwrap(ExportTracesCommand().run(file, out))
        typer.echo(report.render())
