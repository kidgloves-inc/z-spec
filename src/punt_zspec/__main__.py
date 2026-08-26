"""Typer CLI for punt-zspec — the entry point the ``z-spec`` script resolves.

The verbs live in :mod:`punt_zspec.cli`; importing that package is what
registers them. ``app`` is re-exported here because the console script names
this module, and because both the parity guard and the tests address the CLI
through it.
"""

from __future__ import annotations

from punt_zspec.cli import app

__all__ = ["app"]


if __name__ == "__main__":
    app()
