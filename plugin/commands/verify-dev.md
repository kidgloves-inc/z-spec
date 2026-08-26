---
description: Re-run a Z spec's recorded certification and check what its header claims
argument-hint: "[spec.tex] [--record] [--json]"
allowed-tools: mcp__plugin_z-spec-dev_zspec__verify, Read, Edit, Glob
---

# Verify a Z Specification Against Its Recorded Certification

A specification that was model-checked once and edited afterwards still looks
certified: the `.tex` carries the claim in prose and nothing re-reads it. This
command re-runs the certifying model check the spec itself records and compares
the result with the counts the spec itself claims.

## Input

File: $ARGUMENTS

- First positional argument: the `.tex` Z specification (default: search
  `docs/*.tex` then `examples/*.tex`)
- `--record`: rewrite the `certified:` line with the counts this run measured
- `--json`: emit the verdict as JSON instead of prose

## The header directives

The claim lives in the leading comment block — the lines above
`\documentclass`. Three keys, each `% key: value`:

```text
% models: docs/design/search-panel.md, src/ui/SearchPanel.swift
% certify: probcli -mc 100000 -nodead -p DEFAULT_SETSIZE 1 search-panel.fuzz
% certified: 8 states, 39 transitions, 13 operations -- the shipped behaviour
```

- `models` names what the spec is a model of. It may repeat and may list
  several comma-separated paths. Informational — verify reads it and does
  nothing with it.
- `certify` records the probcli run. The first token is always `probcli`; the
  last names this spec's own `.fuzz` file; between them only `-mc N`,
  `-nodead`, `-p NAME VALUE` and `-coverage` are allowed. Verify runs these
  flags verbatim, which is why the allowlist exists.
- `certified` records what that run measured, followed by `--` and whatever
  the author wants to say about it.

A **capitalised** key is prose, not a directive: the corpus is full of
`% Type-check: fuzz -t foo.tex` lines and they stay prose. A **lowercase** key
that is not one of the three is an error, because a misspelled `certifed:`
that parsed as prose would read to its author as a claim under check while
nothing checked it.

## Process

### 1. Locate the Specification

If a file path is provided, use it directly. If not, look in `docs/` then
`examples/` for `.tex` files carrying Z blocks, and present the options if
several exist.

### 2. Verify

Call `mcp__plugin_z-spec-dev_zspec__verify` with `file` set to the resolved path,
and `record` set only when the user asked for it.

The tool deletes any stale `<stem>.fuzz`, re-runs `fuzz -t`, re-runs probcli
with the recorded flags, and returns:

```json
{
  "spec": "search-panel.tex",
  "verdict": "pass",
  "recorded": {"states": 8, "transitions": 39, "operations": 13},
  "measured": {"states": 8, "transitions": 39, "operations": 13},
  "messages": []
}
```

`recorded` and `measured` are `null` when there is nothing to report — a
header that would not parse states no counts, and a run that never happened
measured none. Never render a `null` as a zero.

### 3. Report

Three verdicts, and they mean different things:

- `pass` → `verify: <name> OK — <n> states, <m> transitions, <k> operations`.
- a `--record` run that wrote the counts → `verify: <name> RECORDED — …`
  and the counts it replaced. The run disagreed with the header, which is
  why there was anything to record, but the disagreement is settled by the
  time anyone reads the line — do not report it as a failure.
- `fail` → `verify: <name> FAIL`, then one indented line per message. A count
  disagreement means the specification has changed since it was certified and
  the header is stale. Any other message means the run itself failed, and the
  specification is the thing to fix.
- `header_invalid` → the spec makes no readable claim. Show the message: it
  names the exact lines to add. This is not a failure of the specification.

If the JSON carries an `error` field instead (probcli or fuzz not installed,
file missing), show that message and stop.

### 4. What a failure means

Read the messages before proposing anything:

| Message | What happened | What to do |
|---------|---------------|------------|
| `states:` / `transitions:` / `operations:` disagreement | the spec changed after it was certified | confirm the new numbers are right, then `--record` |
| `model check: … not certified complete` | the exploration stopped short | raise the bound the message names in the `certify:` line |
| `model check:` naming a counter-example | the specification has a real violation | fix the specification |
| `coverage: never fired: X` | `X` is unreachable — dead specification | fix the operation's precondition or the invariant that forbids it |

Only the first row is a `--record` situation. `--record` writes the measured
counts and today's date and probcli version into the header and reports
success: the caller asked for the header to be settled and it was. It
**refuses** a run that found a counter-example, stopped short, or left an
operation uncovered — recording those would put the word "certified" on a
specification that is not — and then reports the failure like any other.

## Reference

- Z notation: `reference/z-notation.md`
- Model-checking the spec from scratch: `/z-spec-dev:test-dev`
