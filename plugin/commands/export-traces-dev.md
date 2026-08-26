---
description: Export a Z spec's explored state space in a form two runs can be compared by
argument-hint: "[spec.tex] [--out DIR]"
allowed-tools: mcp__plugin_z-spec-dev_zspec__export_traces, Read, Glob
---

# Export a Z Specification's State Space

probcli can save the space it explored, but it addresses every state by the
integer it happened to assign during exploration. Those integers are an
artefact of the order states were reached, so the *same* specification explored
twice can produce the same space under different numbers — and a diff of the
raw export then reports differences that are not differences, which is useless
for the one job the export is wanted for.

This command re-keys the space by content. A state is identified by the
SHA-256 of its own variables; a transition names its endpoints by those hashes.
Renumber every state and the export is byte-identical.

## Input

File: $ARGUMENTS

- First positional argument: the `.tex` Z specification
- `--out DIR`: where to write the export (default: beside the spec)

## Process

### 1. Locate the Specification

If a file path is provided, use it directly. If not, look in `docs/` then
`examples/`.

### 2. Export

Call `mcp__plugin_z-spec-dev_zspec__export_traces` with `file`, and `out` only if
the user named a directory.

The tool runs the spec's own `certify:` invocation when its header has one and
the model-check defaults when it does not, adds `-save` and `-sstxt`,
canonicalizes what probcli saved, and returns:

```json
{
  "spec": "search-panel.tex",
  "states": 9,
  "transitions": 39,
  "digest": "50254626fd6650fa3c20682871665989578e1083adb10f64fb2e396bb0990677",
  "flagsFrom": "header",
  "flags": ["-mc", "100000", "-nodead", "-coverage"],
  "statesPath": "examples/search-panel.states.jsonl",
  "transitionsPath": "examples/search-panel.transitions.jsonl"
}
```

### 3. Report

State the counts, both paths, and the digest. `flagsFrom` matters and is worth
repeating: `"header"` means the export describes the run the spec certifies,
`"default"` means it does not, and **two exports are only comparable when they
came from the same run.** If the user is comparing a spec against an earlier
export of itself and `flagsFrom` differs between them, say so before comparing.

If the JSON carries an `error` field, show that message and stop. Two are worth
recognising:

| Message | What happened |
|---------|---------------|
| `probcli reported N transitions fired but <stem>.saved holds M` | the saved space is not the run that was reported — the export is refused rather than written, because a partial space compares clean against another partial one |
| `<n> distinct constants solutions` | the run explored several constant assignments; a canonical export hoists constants into one record and cannot say which state belongs to which |

## The two files

`<stem>.states.jsonl` opens with one `{"constants": {...}}` record — probcli
repeats the constants block in every state file, and folding it into each hash
would make every state's identity depend on values identical across all of
them — then one `{"hash", "vars"}` record per state, sorted by hash.

`<stem>.transitions.jsonl` holds one `{"from", "op", "args", "results", "to"}`
record per transition, sorted, with `from` and `to` naming state hashes.

The digest is the SHA-256 over the states file followed by the transitions
file: one number for a whole state space, and the thing to compare when asking
whether two runs explored the same one.

## Reference

- Checking a spec still matches its recorded counts: `/z-spec-dev:verify-dev`
- Model-checking from scratch: `/z-spec-dev:test-dev`
