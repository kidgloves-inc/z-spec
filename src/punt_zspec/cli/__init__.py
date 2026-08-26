"""The z-spec command line, one module per family of verbs.

Importing this package registers every verb on ``app``: the verb modules are
imported for that side effect and for no other reason, which is why they are
imported by name here and never from ``app`` — the application object has to
exist before a verb can decorate against it, and importing the other way round
would close a circle.

Splitting them was not tidiness. The single module reached its size limit with
a verb still to add, and the next one would have had nowhere to go.
"""

from __future__ import annotations

from importlib import import_module

from punt_zspec.cli.app import app

__all__ = ["app"]

# The registration side effect, made explicit. A plain `import x` here reads as
# dead to every linter and to every reader, and the usual answer is a
# suppression comment on each line; naming the modules as data says the same
# thing without one, and a verb module absent from this tuple is a verb that
# silently does not exist.
VERB_MODULES: tuple[str, ...] = (
    "prob_verbs",
    "report_verbs",
    "display_verbs",
    "repo_verbs",
)

for _name in VERB_MODULES:
    import_module(f"{__name__}.{_name}")
