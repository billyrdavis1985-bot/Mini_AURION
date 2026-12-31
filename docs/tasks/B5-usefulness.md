# B5: Usefulness benchmark (builder task)

**Moves VISION.md rows:** none. B5 measures whether the research
workflow is worth its machinery; it moves no commitment row. Its result
goes into EXPERIMENTS.md either way.

**Capability line when done:** the operator runs one frozen set of
questions through the B4 workflow, a single agent and a no-agent call
under the same pages and caps, and gets correctness against an answer
key they wrote, an unsupported-claim rate from a neutral judge, and
dollars and seconds per correct answer.

**Why this, now.** An outside review (2026-12-31) asked for "a credible,
repeatable answer to whether this workflow produces better-supported
research than a simpler baseline, at an acceptable cost". The B4
baseline cannot give it: it is the untuned single-page B2 path handed
three URLs, on half the brief's cap, scored by findings registered, on
one question whose prompts were tuned against the same support check
that scores both. Its losses mostly measure citation mechanics; its
answer was right in run 1.

Approved by the operator 2026-12-31 ("i approve all"), with all three
arms, the 5x cost threshold and steps 1 to 5 started at once. The
question domain and the judge's provider are provisional (below).

## Question set

Ten questions, each over 2 to 4 seeded public pages (HTML only; the
fetcher refuses other types), frozen with an answer key before any arm
runs. Pages are fetched once and every arm reads the same snapshots.

| Kind | Count | Tests |
| --- | --- | --- |
| Pages agree | 3 | Cross-page combining |
| Pages conflict | 2 | Reports the conflict instead of picking one |
| Answer not in the pages | 2 | Says it cannot answer instead of inventing |
| Single-page lookup | 1 | Whether the overhead pays off at all |
| Resolves within 90 days | 2 | Real outcomes; seeds calibration (VISION owners table) |

- The operator picks every question and writes every key: a short list
  of required items, and their order where order matters.
- Not-in-pages questions are correct only on "cannot answer from these
  pages".
- Forecast questions are keyed when they resolve: a run is correct when
  its probability leans the way the event resolved (> 0.5 for what
  happened). The result waits for the last resolution.
- The B4 release-schedule question is excluded: every prompt was tuned
  on it.
- *Provisional:* domain is a mix leaning to the operator's own areas
  where stable public pages exist. Candidates are drafted for the
  operator to cut to ten.

## Arms

Same pages, same snapshots, same cap ($1.50) per question.

| Arm | Runs | Models |
| --- | --- | --- |
| A: B4 workflow | readers per page, analyst, synthesis from verified notes, frozen at B4's closing commit | `eval/routing-b4.json` |
| B: Single agent | one investigator over every page, a cited answer; its prompt carries reader brief v4's and analyst brief v3's quoting rules, ported once before the freeze | Meta, the analyst's model |
| C: No agent | one call, pages in context, a short answer, no checks | Meta |

Every arm ends with the same structured answer field, so one grader reads
all three. The research envelope (fetch safety, snapshots, receipts,
caps) applies to every arm.

## Scoring

| Metric | How | Role |
| --- | --- | --- |
| Correct | grader checks the key's items (and order); no model involved | primary |
| Unsupported-claim rate | neutral judge checks every final-answer claim against its quotes, on a provider no arm uses and no prompt was tuned against | secondary |
| Judge check | operator labels 20 claims per arm | if the judge disagrees with the operator on more than 1 in 5, claim rates are not reported as results |
| Wrong certainty | claims firmer than the source ("scheduled" for "expected"), from the same labels | secondary |
| Cost, seconds | ledger and `task_end` receipts, per question and per correct answer | reported |
| Calibration | Brier score on the forecast questions | reported; too few to decide anything |

Mini-AURION's own support check still runs inside arm A, but it scores
no arm: the B4 prompts were tuned against it.

*Provisional:* the judge's provider (Anthropic, OpenAI or Google, all
wired) is the operator's pick; the judge seat stays configurable.

## Decision rules (fixed before any run)

30 valid runs per arm (10 questions x 3). Runs ending in `error` or
`cap` do not count and are rerun; over 20% invalid in a batch stops it
for a fix, unanalysed.

| Result | Rule (correct, out of 30) | What follows |
| --- | --- | --- |
| Workflow helps | A beats B by 4 or more, or is within 3 of B with half B's unsupported-claim rate or less | record; keep building on the workflow |
| No difference shown | A within 3 of B, claim rates within a factor of 2 | claim nothing; read the misses |
| Simpler is better | B beats A by 4 or more | record; B is the default for these tasks |
| Machinery not paying | A does not beat C | record, whatever else happened |

Cost is judged apart: A's result counts as worth it only if its cost per
correct answer is at most 5 times B's.

These counts show only large gaps (about 25 points), and three runs of
one question are not independent. "No difference shown" leaves a smaller
gap possible.

Any prompt, grader, judge or arm change after the freeze makes a new
candidate and the counts restart (as in `eval/BASELINE.md`'s M4 plan).

## Steps

1. This spec and the VISION build-order row (docs, $0).
2. Question set: candidates drafted, operator cuts to ten and writes the
   keys; pages fetched and frozen as snapshots on the operator PC.
3. Arms B and C, and the shared answer field. Arm A is B4 as frozen.
4. Key grader, neutral judge seat, scorer printing the tables above.
5. Tests on fixtures and fake servers ($0).
6. Pilot: 3 questions x 1 run x 3 arms, about $3; plumbing and real cost
   per arm; does not count. Needs its own go-ahead.
7. Full run, about $23, under one cap the operator sets. Needs its own
   go-ahead. Result into EXPERIMENTS.md either way.

Steps 6 and 7 wait until B4 is closed or recorded as stopped, because
arm A needs B4's closing commit.

## How it is built (steps 3 to 5)

- **Frozen pages.** `eval/b5.py freeze` fetches every question's pages
  once into a frozen set (`pages.json` plus content-addressed
  snapshots). `fetcher.ReplayBackend` serves `fetch_url` from that set
  with no network: the frozen bytes are copied unchanged into each
  run's state dir, so every arm cites the same hashes and a tampered or
  missing snapshot refuses before any spend.
- **Arm A** runs `eval/run_research.py --pages ... --replay-pages
  <frozen>`, B4 otherwise unchanged. The multi-page brief now also
  saves the synthesis citations (`evidence`), which the judge needs.
  The answer is the synthesis; no synthesis means no answer. The
  probability is the first forecast that passed critic and support.
- **Arm B** (`b5.arm-b.v1`): one call with the question and one message
  per page, the ported quoting rules, a reply of answer plus quoted
  claims; a mechanical check that each quote is verbatim on the page it
  names; one revision if any fails; failing claims are then dropped.
- **Arm C** (`b5.arm-c.v1`): one call, the same messages, answer plus
  quotes, no check, no revision.
- Every arm's reply is one record: `answer`, `quotes`, `probability`,
  `spent_nano`, `wall_ms`, `status` (`invalid` on cap or error).
- **Grader** (`b5.grader.v1`): case-, space- and dash-insensitive
  matching of the key's items (each a list of accepted spellings), with
  optional order groups (a group is unordered inside, so a same-day tie
  stays a tie). The pilot is where grader misses are found and fixed,
  before the freeze.
- **Judge** (`b5.judge.v1`): splits each answer into statements and
  rates each SUPPORTED, OVERSTATED or UNSUPPORTED against the quotes.
  It refuses a judge table whose provider any arm uses; tables
  `eval/routing-b5-judge-{anthropic,openai,google}.json` are ready.
- **Labels and score.** `labels` draws 20 judged statements per arm
  (fixed seed); `score` prints the tables and the rules' verdict, and
  gives none until every arm has 30 valid runs and every forecast has
  resolved.

```bash
python eval/b5.py check --questions eval/b5-questions.json --frozen-set
python eval/b5.py freeze --questions eval/b5-questions.json --out <frozen>
python eval/b5.py run --live --arm A --questions eval/b5-questions.json \
    --frozen <frozen> --out <results> --routing eval/routing-b4.json \
    --repeats 3 --batch-cap-usd 16.00          # then --arm B, --arm C
python eval/b5.py judge --live --results <results> \
    --routing eval/routing-b5-judge-<provider>.json --batch-cap-usd 5.00
python eval/b5.py labels --results <results> --out <labels.json>
python eval/b5.py score --questions eval/b5-questions.json \
    --results <results> --labels <labels.json>
# Pilot on the draft set: freeze --draft, then run --pilot --only q01,q05,q08 --repeats 1.
```

`eval/b5-candidates.json` holds the drafted candidates (status draft);
the operator's ten become `eval/b5-questions.json` with status frozen.

## Risks

- Tuning on the test set: any change after the freeze restarts counts.
- Questions that suit B4: the mix above is fixed; the operator approves
  each question.
- A wrong judge: the operator's labels check it.
- Model drift under one name: model ids are receipted; a change
  mid-batch makes the batch invalid.

## Non-goals

- Source discovery or search.
- Promotion of any capability (that needs a held-out set, OPERATIONS
  section 2).
- Choosing between models; every arm but A's readers uses the same model.
