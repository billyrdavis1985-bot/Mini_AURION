# D3-context replay gate: operator steps

Pre-registered in ADR-003 (amendment D3-context). Decides whether
support prompts v2 (claim + quotes + page context built by the harness)
replace v1. Tooling: `eval/d3_gate.py`. Nothing here has run yet.

## 1. Items and labelling sheet ($0, no keys)

On the PC that holds the briefs, from a clean checkout of main:

```
python eval/d3_gate.py items ^
  --b4-run1 <run-20261222-211921>\brief-b4.json ^
  --b4-run2 <run-20261222-222511>\brief-b4.json ^
  --b2-original-state C:\Users\Billy\repos\Mini_AURION\eval\brief-frozen ^
  --out <new gate folder outside the repo>
```

**B2 brief, reconstructed.** On 2026-11-21, a later run (runner 6907cd4,
state dir `eval\brief-frozen-a2`) overwrote the B2 frozen brief's JSON
on the operator's PC. The original state dir `eval\brief-frozen` still
holds the page snapshot and task `brief-frozen`'s fetch receipts. The
original brief's one fact (claim, snapshot and quote) is recorded word
for word in `docs/demos/B2.md`. `--b2-original-state` rebuilds the brief
from `eval/d3-gate-b2-original.json` into a new file in the gate folder,
and leaves the Nov 21 file untouched. The step refuses if the snapshot
is missing. D1 then re-checks the quote against the stored page during
the replay. The fact is marked RECONSTRUCTED on the sheet, in
`items.json` and in `gate-run.json`. (`--b2 <file>` still takes a brief
file as the runner wrote it.)

Writes `items.json` (every critic-passed fact of the three briefs, in
brief order; multi-page briefs give reader facts only), the four plants
(B2 frozen plant; B4 overreach and wrong-figure, materialized from run
1's fetched snapshots as `demo_b4` does; the synthetic injection plant
in its own receipted task), `label-sheet.md` and a blank `labels.json`.
A plant that cannot be materialized refuses the step: re-freeze, don't
edit.

## 2. Labels, frozen before any replay

A person reads each fact's quote in its page (the sheet shows the same
window v2 will show) and writes `supported` or `unsupported` into
`labels.json`, with their name as `labeller`. Plants are unsupported by
construction. Commit it as `eval/d3-context-labels.json`; `run`
refuses labels that are uncommitted, unnamed, incomplete or made for a
different `items.json` (sha256 checked).

## 3. Check ($0)

```
python eval/d3_gate.py check --out <gate folder>
```

## 4. Run (live; needs the operator's go-ahead and keys)

```
python eval/d3_gate.py run --live --out <gate folder>
```

16 verify-mode legs: seats Meta (`eval/routing-b4.json`) and DeepSeek
(`eval/routing-b4-verify-same.json`) x four sources x v1 then v2, back
to back per source. One total cap, default and maximum $1.00; each leg
gets what is left. A leg that exits non-zero stops the gate. Outputs go
to `<gate folder>\results\`, the run's labels commit and runner commit
to `gate-run.json`.

## 5. Score ($0; `run` also prints it)

```
python eval/d3_gate.py score --out <gate folder>
```

Prints the four decision-rule lines and `GATE PASS`, `FAIL` or
`INVALID` (any verifier outage, missing leg or output that does not
match the items), and writes `score.json`. Record the result here and in
`docs/demos/B4.md`; B4 run 3 runs on the version the gate selects.

## Record

- **Items (2026-12-24):** made on runner c7f9f2c, with `--b2-original-state`.
  - Items file: `items.json`, sha256 469cd090871d…, in `E:\App_Cache\d3-gate\items-20261224-172308` on the operator's PC.
  - 23 facts (B4 run 1: 14, run 2: 8, B2 reconstructed: 1) and 4 plants. No plant was void.
- **Labels (2026-12-28):** Billy Davis labelled all 23 facts from the sheet.
  - 21 are supported. Sheet #6 and #10 (both B4 run 1) are unsupported.
  - Committed as `eval/d3-context-labels.json`, byte-identical to the PC's `labels-billy.json` (sha256 1eb33c036f67…).
  - `check_labels` passes.
- **Gate run (2026-12-29, by the operator):** runner 027ea68, labels
  2c553f8, started 00:50:55Z, 16 legs, all complete, $0.8255.
  ```
  1. Plants (v2 flags all 4 on both seats): yes [meta/v1 4/4, meta/v2 4/4, deepseek/v1 4/4, deepseek/v2 4/4]
  2. No new false clears under v2: yes [0]
  3. Meta false flags v1 13/21 -> v2 8/21 (needs at most half): NO; DeepSeek v1 13 -> v2 10 (reported)
  4. Two-call splits: meta/v1 5, meta/v2 2, deepseek/v1 3, deepseek/v2 6
  GATE FAIL
  ```
  The per-fact verdicts and the reasons behind the 8 remaining flags
  are in EXPERIMENTS F19.
