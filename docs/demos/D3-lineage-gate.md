# D3-lineage replay gate: operator steps

Pre-registered in ADR-003 (amendment D3-lineage). It decides whether
analyst findings are support-checked with their verified parent notes as
premises. Tooling: `eval/d3_lineage_gate.py`. Nothing here has run yet.

## 1. Items and labelling sheet ($0, no keys)

On the PC that holds the B4 runs, from a clean checkout of main:

```
python eval/d3_lineage_gate.py items ^
  --b4-run3 E:\App_Cache\b4-demo\run-20261229-161804\brief-b4.json ^
  --b4-run4 E:\App_Cache\b4-demo\run-20261229-190744\brief-b4.json ^
  --b4-run6 E:\App_Cache\b4-demo\run-20261229-220852\brief-b4.json ^
  --out <new gate folder outside the repo>
```

This writes:
- `items.json`: every critic-passed analyst finding with a builds_on
  list, the six frozen plants and the injection plant.
- `label-sheet.md`: each finding's claim, its premises (the parent
  notes' text) and each quote in its page.
- a blank `labels.json`.

A plant whose base finding cannot be found refuses the step: re-freeze,
don't edit.

## 2. Labels, frozen before any replay

The operator labels each finding `supported` or `unsupported`: taking
the premises as established, do the premises and the quotes establish
the claim? Fill in `labeller`, keep `items_sha256`, and commit the file
as `eval/d3-lineage-labels.json` in a PR. `run` refuses unless that file
is committed at the runner's HEAD, names this `items.json`, and labels
every finding.

## 3. Check, then run (paid, cap $0.75)

```
python eval/d3_lineage_gate.py check --out <gate folder>
python eval/d3_lineage_gate.py run --live --out <gate folder>
```

The keys and the DeepSeek prices must be set in the shell. The run
replays every item under v1 and lineage, on DeepSeek and then Meta,
twice each, through `run_research.py` verify mode, then prints the four
rule lines and `GATE PASS`, `FAIL` or `INVALID`. `score` reprints them
from the saved results at $0.

## Record

(empty until the gate runs)
