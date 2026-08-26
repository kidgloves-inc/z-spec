"""The CLI package's registration side effect, asserted rather than assumed.

Splitting the verbs across modules moved one thing out of the type checker's
reach: a verb now exists only if its module is imported, and a module dropped
from ``VERB_MODULES`` takes its verbs off the CLI without breaking a single
import. ``test_parity`` catches that for any verb backed by a capability;
these cover the package itself, including the one verb — ``mcp`` — that has no
capability behind it and so is invisible to the parity guard.
"""

from __future__ import annotations

from importlib import import_module
from pathlib import Path

from punt_zspec import __main__
from punt_zspec.cli import VERB_MODULES, app

_CLI = Path(__file__).resolve().parents[2] / "src" / "punt_zspec" / "cli"


def _verbs() -> set[str]:
    """Return the verb names registered on the application."""
    return {
        command.name or command.callback.__name__.replace("_", "-")
        for command in app.registered_commands
        if command.callback is not None
    }


def test_the_entry_point_and_the_package_share_one_application() -> None:
    """The console script names ``__main__:app``; the verbs decorate ``cli.app``.

    Two Typer objects here would give a CLI with no verbs at all, and every
    in-process test would still pass by addressing the one that has them.
    """
    assert __main__.app is app


def test_every_verb_module_registers_something() -> None:
    """A module listed but registering nothing is a module that moved on."""
    for name in VERB_MODULES:
        module = import_module(f"punt_zspec.cli.{name}")
        declared = [
            attr
            for attr, value in vars(module).items()
            if callable(value) and getattr(value, "__module__", "") == module.__name__
        ]
        assert declared, f"{name} declares no verbs"


def test_no_verb_module_is_missing_from_the_declaration() -> None:
    """The tuple is the registry; a module absent from it is a verb nobody can run.

    Discovered from the directory rather than from the tuple, so adding a
    module and forgetting to list it fails here instead of shipping a CLI
    quietly missing a command.
    """
    on_disk = {path.stem for path in _CLI.glob("*_verbs.py")}

    assert on_disk == set(VERB_MODULES)


def test_the_mcp_verb_survived_the_split() -> None:
    """``mcp`` is the one verb no capability backs, so parity cannot see it."""
    assert "mcp" in _verbs()


def test_the_shared_helpers_are_not_verbs() -> None:
    """``app.py`` holds the application and the helpers, and registers nothing."""
    assert not {"unwrap", "read-report", "echo-prob-report"} & _verbs()
