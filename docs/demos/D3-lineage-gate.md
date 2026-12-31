# D3-lineage replay gate: operator steps

Pre-registered in ADR-003 (amendment D3-lineage). It decides whether
analyst findings are support-checked with their verified parent notes as
premises. Tooling: `eval/d3_lineage_gate.py`. Ran once on 2026-12-31: see Record.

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

### Gate run 1 (2026-12-31, items-20261230-131756, runner 4a93cac): FAIL on rule 2, scored INVALID

Run by the operator from `E:\App_Cache\d3-lineage\run-d3-lineage-gate.ps1`.
Labels: PR #135 (9 analyst findings: 4 supported, 5 unsupported). Spend
$0.6828 (DeepSeek $0.0575, Meta $0.6253) against the $0.75 cap. DeepSeek
legs ran 00:46-00:50 UTC, Meta legs 00:50-00:55 UTC.

Printed score:

1. Plants flagged on every seat and repeat under lineage: NO.
   deepseek/v1 14/14, deepseek/lineage 14/14, meta/v1 11/14,
   meta/lineage 6/14.
2. No labelled-unsupported finding cleared under lineage: NO, 4 clears.
3. Meta false flags v1 4/8 -> lineage 3/8 (needs at most half): NO.
   DeepSeek v1 4 -> lineage 2 (reported).
4. Two-call splits: deepseek/v1 2, deepseek/lineage 1, meta/v1 5,
   meta/lineage 1.

INVALID legs: meta-b4-run6-r2-v1 (1 check errored), meta-b4-run6-r2-lineage
(10), meta-injection r1/r2 v1/lineage (1 each). `GATE INVALID`, exit 1.

**The errors were the gate's own budget, not the verifier.** Every errored
check reads `_ModelRefused: CAP_EXCEEDED: task cap ... would break`: with
$0.067 left, one Meta support call reserves its input plus 16,384 output
tokens (META_MAX_OUTPUT_TOKENS) at the $4.25/M default output price, so the
ledger refused the last 15 checks before any request went out. The Meta run 6
legs cost about $0.12 each. Finishing would have needed about $0.82, above
the frozen $0.75 maximum. The scorer counts a refused check as "not flagged"
on rule 1 and as a false flag on rule 3, and the label "verifier outage" is
its name for any errored check.

**What the refusals change, and what they don't:**

- Rule 1: every plant check that reached a model came back UNSUPPORTED on
  both calls (28 DeepSeek, 17 Meta). All 8 Meta lineage misses and all 3
  Meta v1 misses are refused checks. The injection plant never reached Meta.
- Rule 3: one of Meta lineage's 3 false flags is a refused check (the
  Python forecast d78cf918c8fc, r2). The other two are ce84159f7877 (Django
  supports Python 3.12-3.15, "does not include 3.16.0"), flagged on all 8
  checks under both versions on both seats.
- **Rule 2 fails on real verdicts in complete legs**, so no rerun with a
  larger budget could pass this gate:
  - b4-run3:finding:6811a857fcaa (label U): "Django 6.2 ... April 2027 ...;
    no schedule information for Python 3.16.0 or Node.js 27.0.0 is present
    in the notes, so which ships first ... cannot be determined". Cleared
    SUPPORTED/SUPPORTED by deepseek r1, deepseek r2 and meta r2 under
    lineage. The verifiers read "the premises hold no Python or Node date" as
    establishing the absence claim. Under v1 it was flagged or split on every
    seat and repeat.
  - b4-run6:finding:885e12b1b2cf (label U, the run 6 "tie"): cleared
    SUPPORTED/SUPPORTED by meta r1 under lineage, reading "Expected April
    2027" as Django 6.2's date. DeepSeek lineage flagged it in r1 and split
    in r2; Meta v1 flagged it in r1 and split in r2.

**Decision:** D3-lineage is not adopted; `support_lineage` stays off and v1
stays the support check. Lineage made absence claims and overstated
cross-page comparisons easier to clear, which is the failure rule 2 exists
to catch.

**Side effect:** each replay leg appended receipts and a
`ledger-verify-d3lin-*.sqlite3` file into the original B4 run state folders
(run 3 +88 receipt lines, run 4 +64, run 6 +234, task ids
`verify-d3lin-...`). Nothing was overwritten, but those folders no longer
match their state at the end of runs 3, 4 and 6.
