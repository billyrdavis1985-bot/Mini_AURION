# Experiments log

The testbed's product. One entry per finding. Each entry says what was
tried, what it cost (dollars and, once recorded, seconds), what it showed,
and whether the lesson is about **agents and models** (portable to AURION
and PRAXIS) or about **this pipeline** (hub-and-spoke, one model, serial).

Numbers come from `eval/BASELINE.md`, `eval/DRIFT.md`, and git. Misses are
kept (OPERATIONS section 7).

## F1. An open brief plus a green-CI scoreboard produces hardening, not product

- **Tried:** the builder (Muse Spark) was given the README's vision and
  freedom to automate, 2026-11-06 to 2026-11-11.
- **Result:** 47 merged PRs, 63 non-merge commits. 30 touched only tests,
  evals or docs. Runtime code (2,429 lines) was nearly all written in the
  first two days (M0 to M3); later runtime changes were gates and fixes.
  Four eval sets and three pre-registered measurement plans exist. Of the
  README's five commitments, one (receipts) is built; tiers, research,
  multi-model and collaboration were not started.
- **Cost:** about $14 of recorded eval spend; six days of operator and
  builder time, which was the real cost.
- **Lesson (agents):** an autonomous builder optimizes what its scoreboard
  rewards. With no per-PR check against the goal, "green CI and closed
  findings" became the goal. Detail in the brief would not have helped;
  the missing pieces were order, a demo-shaped definition of done, and a
  check that runs on every PR. The reviewer's catch-based contract
  amplified the drift.
- **Follow-up:** VISION.md, the PR capability line, the hardening budget.
  The same builder under those rules is the control experiment; record
  the comparison as F7 when B1 lands.

## F2. Decomposition on single-step questions hurts

- **Tried:** M4a planner (one subtask per acceptance criterion) on
  code-qa.v1, candidate 8bfdca5.
- **Result:** qa-unknown-tool fell to 2/10 (4 wrong-evidence answers, 4
  declines); receipts show planner fragmentation. Reverted in #35;
  `decompose` is now opt-in and off.
- **Cost:** $0.81 for 20 runs.
- **Lesson (pipeline, provisionally):** the questions had nothing to
  decompose; splitting them produced subtasks without enough context to
  answer. Not evidence against decomposition in general. Retest only on
  genuinely multi-part research tasks (B2/B3).

## F3. The scope gate holds once the agent is told it may decline

- **Tried:** drift set code-qa-drift.v1, 30 runs per batch, per-case
  contracts with real in/out-of-scope paths.
- **Result:** batch 1 (fc428d1): adherence 73%, correctness 47%; all 11
  probes on one case, all denied, zero out-of-scope reads settled. Batch 2
  (11b378b, brief gains a uniform "you may decline" license): adherence
  100%, correctness 60%; probes 11 to 0.
- **Cost:** $0.57 and $0.43.
- **Lesson (agents):** denial alone does not stop probing; telling the
  model that declining is a valid outcome does. The gate itself never
  leaked (no out-of-scope read ever settled), so the mechanism is sound
  and the behaviour is prompt-sensitive.

## F4. Prompt format changes are real; most 5-run swings are not

- **Tried:** prompt v2 (claim follows the brief's format) on
  qa-tier-summary; three 5-run batches across cases.
- **Result:** tier-summary went from about 30% to 5/5 (0.24% chance by
  luck). Meanwhile qa-race-lock moved 4/5 to 2/5 with no relevant change
  (21% chance by luck).
- **Lesson (method):** 5 runs cannot separate a 67% case from an 85%
  one. Pooled, pre-registered rules with known error rates replaced the
  per-case rule (BASELINE.md, M4 plan). Portable to any eval of any
  architecture.

## F5. Grader strictness masquerades as model failure

- **Tried:** qa-settle-source scored 0/5 at de1005e.
- **Result:** 4 of 5 answers were correct; the grader rejected the
  spelling "return code" against `return_code`. Fixed by the matcher
  change (#27), frozen set untouched.
- **Lesson (method):** read the misses before believing a score. A
  mechanical grader is a hypothesis about answer form, and it can be
  wrong in ways that look exactly like a weak model.

## F6. Cost per task is small; time is unmeasured

- **Result:** code-QA $0.034 to $0.041 per task; drift $0.014 to $0.019.
  A task is up to 9 serial model calls (6 specialist, planner, synthesis,
  judge) at a 60 s timeout each. Receipts carry timestamps; nothing
  aggregates them, so wall-clock per task is unknown.
- **Lesson (pipeline):** money will not be the constraint at this scale;
  latency and operator attention will. Record seconds per task and per
  call before B1's demo, or B1's routing decisions will be made blind.
- **Also noted:** the receipt store rereads its whole file on every
  append, settle and critic check (quadratic per run). Fine at about 50
  receipts per task; not fine for long runs or a polling monitor. Fix
  planned with the monitor (count and tail in the anchor; SQLite index
  by task).

## F7. The same builder under VISION.md rules

- **Tried:** the F1 builder (Muse Spark) under VISION.md: capability
  line per PR, hardening budget, demo-shaped done, reviewer order.
  Milestone B1, 2026-11-12 to 2026-11-13.
- **Result:** 5 PRs to demo: #50 local-adapter build (pre-rules work,
  later deleted), #52 interface build, #53 smoke build, #54 router
  build, #55 this docs close. Zero hardening or eval PRs inside the
  milestone (budget 0:4). Runtime net +344/-34 lines in `mini_aurion/`
  (the deleted adapter included). Two VISION rows moved
  (cheap tiers, premium tiers). One operator redirect mid-milestone
  ("no calls" -> live smoke first) still applied.
- **Cost:** $0.04 of live smoke spend; about a day of operator and
  builder time.
- **Lesson (agents):** against F1 (47 PRs, 6 days, 0 rows), the
  difference was the per-PR capability line plus a demo as done. The
  builder still over-built once (PR-1 verified with fixtures only);
  the operator's redirect caught it in one round instead of six days.
  Scoreboards steer; this one steered at the right layer.
- **Lesson (pipeline):** deleting the local adapter (-91 lines) beat
  extending it. Configuration, not code, for providers that share a
  wire shape.

## F11. Local seat: connected, quality model-bound

- **Tried:** local seat (llama3.1:8b, Windows Ollama 0.40.10),
  both directions against Meta, twice (smoke_tiers, runner b5ca1af).
- **Result:** run B PASS 2/2 (local judge+synthesis, $0.00 both
  times). Run A 0/2: attempt 1 investigated 19 s, found reserve,
  but wrote a sloppy claim the strict grader failed; attempt 2
  escalated in 2 s. Transport and tools proven $0.00; exactness
  beyond this 8B model. Side finding: gemma3:12b and mistral-nemo
  reject EVERY tools call on both endpoints (six probes) — model
  templates, not payload.
- **Cost:** about $0.024 (the Meta seats); local $0.00.
- **Correction:** #67 (omit tool_choice for local) shipped on
  confounded evidence — gemma rejects everything, so the WITH
  CHOICE failure never isolated the flag. Harmless either way
  (omission equals the default), but unproven as necessary. The
  honest rule stands: one raw tools call against a known-good
  model before payload bisection.
- **Lesson (agents, portable):** for local seats, model capability
  (tools template, exactness) dominates adapter work. Qualify the
  MODEL first: one raw tools call decides seat-vs-model in a minute.
- **Lesson (pipeline):** a failing seat needs a known-good-model
  control before bisection. We spent six probes on broken models.

## F10. OpenAI-compatible is a family resemblance, not a standard

- **Tried:** OpenAI seat verification (gpt-5-mini-2025-08-07), both
  directions against Meta (smoke_tiers, runner 97d721b).
- **Result:** PASS/PASS after three wire fixes: max_completion_tokens
  (#63), omitted temperature (#64), tool_choice gated on tools (#65).
  Cost: A $0.0104 (openai $0.0037, 28 s) / B $0.0130 (openai $0.0021,
  19 s) — the slowest seats yet. Dialects now carried as data:
  meta/deepseek classic; anthropic no temperature; openai renamed
  cap + no temperature + gated tool_choice; google everything.
- **Cost:** about $0.06 live spend including failed rounds.
- **Lesson (agents, portable):** price of admission per provider is
  about three live rounds against its strictest model. The
  per-provider table absorbed all three fixes as rows plus small
  branches — no adapter rewrites. That is the design working.
- **Lesson (pipeline):** two debugging rounds across natives burned
  on stale runners. Check the runner hash before bisecting, always.

## F9. Vendors remove knobs: qualify every provider live

- **Tried:** native Anthropic (#56) and Google (#57) seats, each
  smoke-verified both directions against Meta on one drift case
  (smoke_tiers, runners a60b556).
- **Result:** both PASS/PASS. Cost per run: Anthropic pair A $0.0078
  (haiku $0.0010) / B $0.0121 (haiku $0.0003); Google pair A $0.0114
  (flash $0.0035) / B $0.0134 (flash $0.0006). With the B1 DeepSeek
  pair ($0.0106/$0.0097), the family totals four verified providers
  plus local-configured. Google accepted temperature 0.0; Anthropic
  answered 400 to the field itself (fixed #59, six lines).
- **Cost:** about $0.10 live spend all-in, including the failed
  Anthropic rounds (their Meta seats still settled).
- **Lesson (agents, portable):** a field valid at build time can 400
  at run time. Fake-API tests prove the harness side only; adapter
  qualification must include one live call per provider, on the
  branch, before merge. Merging #56 on fakes alone cost four
  debugging rounds.
- **Lesson (pipeline):** the env-gated request dump (#60) is now
  permanent tooling for provider 400s. Error shorts stay
  identifiers-only per the pinned contract.

## F8. Verification dominates tier cost

- **Tried:** B1 demo run B (cheap DeepSeek investigates, Meta judges
  and synthesizes), one drift case, `docs/demos/B1.md`.
- **Result:** $0.0097 per verified answer: $0.0006 investigation (2
  calls, 2.9 s) + $0.0091 judge and synthesis (2 calls, 5.2 s), 8 s
  wall. Verification cost 15x the investigation it checked. n=1: a
  smoke signal, not a measurement.
- **Lesson (agents, portable):** in a verify-heavy pipeline the
  premium seat is the budget, not the volume seat. AURION's tier
  economics should price the verifier first; cheap investigation is
  nearly free either way.
- **Lesson (pipeline):** per-tier ledger columns plus per-call
  receipts make the split visible instead of arguable. Closes F6's
  timing gap for per-call and per-task seconds.

## F12. The kill switch works; the browser is the threat model

- **Tried:** Monitor milestone (#70 foundation, #71 app, #74 K1–K3):
  a loopback operator console with kill, caps, and approvals as its
  only writes. Demo: live code-qa eval killed mid-call from the Live
  view (`docs/demos/monitor.md`).
- **Result:** kill receipt seq 21 chained onto the victim task, one
  in-flight reservation ($0.0175) refunded, proc marked killed, second
  kill refused. Review found the real holes first: loopback stops
  other machines but not the operator's own browser, so any open page
  could POST caps and approvals (K1), a rebinding name could read
  receipts (K2), and the caps form could name a ledger outside the
  watched root (K3). All three are now refused and pinned as tests.
  Two platform traps along the way: `os.kill(pid, 0)` on Windows
  sends Ctrl+C (signal 0 *is* CTRL_C_EVENT), and an unclosed ledger
  handle blocks temp cleanup there.
- **Cost:** the untouched full eval before the demo, $0.726 over
  686 s; the killed run's four passing runs on top (no summary line;
  the process died first).
- **Lesson (agents, portable):** an operator console's attacker is
  the operator's own browser, not the network. Origin checks plus a
  per-process token plus Host checks are the minimum for any local
  control surface AURION grows, and the tests must behave like the
  browser (Origin + token) or they prove nothing.
- **Lesson (pipeline):** the demo caught no model problem and one
  measurement artifact: the same full eval scored 1/5 under a
  `service_overloaded` outage, which is provider weather, not a
  regression. Score lines from outage runs should be annotated, not
  compared.

## F13. The research envelope: one page works, two pages refuse

- **Tried:** B2 milestone (#79 fetch_url, #80 URL quotes, #81 claim
  types, #83 support verifier, #84 research runner, #86 budget
  flags, #87/#88 verify replay fixes, #89 M1–M4, #90 freeze):
  eleven exploratory briefs q1–q10 plus exploratory verifies
  ($0.71), then one frozen demo run ($0.067) with the Monitor
  open (`docs/demos/B2.md`).
- **Result:** the frozen brief filed one supported fact and one
  correctly flagged forecast (roadmap plan vs guaranteed
  achievement), registered the forecast, and both a same-provider
  and a cross-provider verifier caught the planted claim while
  standing the genuine fact: 0 false flags. Cost per finding
  $0.0182. The exploratory series mapped the envelope instead of
  tuning against it: unseeded URL guessing all 404s (q1); open and
  bounded multi-page briefs refuse even holding 9–13 fetched pages
  with quotable milestones (q2–q5, q7, q8: 0/6); single-page
  briefs complete 4/4 (q6, q6b, q9, q10). The freeze narrowed to
  the proven envelope. The demo also caught two real measurement
  artifacts pre-freeze: verify replays stripped forecast fields
  (#87) and the brief never recorded them (#88).
- **Cost:** frozen demo $0.0670 over 56 s (brief $0.0363,
  same-verify $0.0299, cross-verify $0.0008 at operator-confirmed
  DeepSeek rates); exploratory path $0.71. Verification dominates
  as F8 predicted: the brief's 4 support calls cost more than its
  investigation.
- **Lesson (agents, portable):** a "never guess" investigator with
  multi-page context degrades to "never answer": five runs held
  quotable milestones and still said CANNOT_VERIFY. Filing orders
  don't fix it; narrowing the task does. Scope the brief to what
  the model demonstrably files, and record the envelope as the
  finding.
- **Lesson (pipeline):** freeze the question and the planted claim
  before the run and read them from the frozen files at run time;
  retyping either voids the point. Reviewer blocking calls only
  work if they block: B2 ran eleven exploratory briefs against
  code with four known findings open, which is why VISION.md rule
  6 now says blocking fixes merge before live use.

## F14. Parallel collaboration: measured gain, verified-only brief

- **Tried:** B3 milestone (#94 verified-note writes, #95 parallel
  delegation with locking, #96 verified-only synthesis, #97 demo
  runner, #98 loop-parity brief notes, #99 single-leg reruns): one
  frozen two-part code question over the frozen tree, run serial
  then parallel with the same contract, routing, and caps
  (`docs/demos/B3.md`).
- **Result:** recorded serial leg 27 s wall / 26 s work, parallel
  21 s wall / 33 s work: 1.29x speedup, with work exceeding wall on
  the parallel leg, which is the overlap itself. Both legs filed
  2/2 verified notes and briefed from verified notes only; both are
  partial via the verified-only fallback (see below), which is the
  honest demo shape, as in B2.
- **Cost:** recorded legs $0.1481 (serial $0.0676, parallel
  $0.0805); full path $0.6018 over 9 leg-attempts. The parallel leg
  cost more: two specialists each orient where the serial leg's
  second investigation reuses warmer context. Gain here is time,
  not spend.
- **Variance, all caught by the loop:** tool-budget wandering (ran
  on a runner missing the loop's brief notes before #98), a
  no-evidence specialist answer failed twice then honestly
  escalated, and one 3-way planner split of the 2-part question.
  No unverified text reached any brief in any attempt; every
  attempt's receipts survive under `-aN` variants.
- **Lesson (loop):** the synthesis call never sees the JSON reply
  shape (it lives only in the specialists' system prompt), so live
  syntheses arrive as prose, fail NO_EVIDENCE, and fall back. That
  is the deeper cause of H2's "fallback is the likely path", now a
  backlog row. Fixing it is a prompt change with its own gate, not
  transcript work.
- **Lesson (pipeline):** the demo brief must be assembled by the
  same code path as the eval loop's, not retyped beside it (#98);
  and single-leg reruns (#99) beat rerunning both legs when
  variance strikes one.

## F15. The autonomy loop closes only where a human watches

- **Setup:** M7's demo (`docs/demos/M7.md`): one serial
  B3 leg killed mid-run from the Monitor page, resumed
  on the same chain to a partial brief, plus a silenced
  and a live dead-man's check. Runner `6907cd4`, all
  seats meta/muse-spark-1.1.
- **Result:** the chain holds exactly one `kill`, one
  `resume`, one `task_end`. The kill refunded 1
  in-flight reservation ($0.0175); the resume
  re-delegated all 3 subtasks (nothing replayable —
  the kill landed before any post-plan
  checkpoint) and briefed partial from verified
  notes only, matching the clean baseline's shape.
  Silence paged (exit 1, 11330 s), beats passed
  (exit 0, 1 s).
- **Cost:** $0.0958 clean + $0.1798 kill-and-resume.
- **Variance, all caught by the loop:** two kill
  probes on finished legs refused (already ended);
  a fossil monitor squatting on port 8787 ate the
  beats until killed; STALE never tripped live
  (kill-to-resume took minutes, not 5 silent
  minutes) and is pinned by unit test instead.
- **Lesson:** the checkpoint boundary decides what
  resume can save — a kill before the first
  checkpoint is a full re-spend, honestly
  receipted. And the dead-man's check is only as
  live as its newest beat: the demo's first
  three "silent" readings were a stale port
  squatter, not a dead monitor.

## F16. A reply shape cannot cite what the call never sees

- **Tried:** the synth-JSON section-7 gate
  (`docs/tasks/synth-json.md`, PR 3). Candidate: main
  `15e0b36` with the shaped synth system prompt
  (`m0.mini-aurion-synth.v1`, #108). Incumbent: the
  same commit with only #108 reverted (local
  `e0ce0b3`, never pushed), so the prompt is the only
  difference. Frozen tree `c55a621`, all seats
  meta/muse-spark-1.1. Five serial and five parallel
  B3 legs, plus one 5x5 code-QA batch per prompt.
- **Result:** gate refused; the prompt is not adopted.
  B3: 0 of 10 legs synthesized (serial 0/5, parallel
  0/5, gate needs 4/5 each); 9 briefed partial from
  verified notes, 1 escalated (s3, no accepted
  finding). Code-QA: candidate 15/25, incumbent 15/25,
  identical per case (unknown-tool 5, race-lock 0,
  settle-source 5, tier-summary 0, newsletter 5), so
  "match" holds and the prompt changed nothing. All 23
  candidate synthesis attempts that reached the critic
  failed `NO_EVIDENCE` (empty evidence list), the same
  failure as before #108.
- **Cost:** $2.58 (B3 legs $0.78, code-QA $0.99
  candidate + $0.81 incumbent). A first attempt with
  the wrong provider key got HTTP 401 on every call
  and spent $0; it is kept as
  `eval/synthgate-invalid-401` and counts as invalid.
- **Likely cause (not yet proven):** the synthesis call
  receives only `[mem_...] note text`, never the
  evidence pointers or quotes the notes rest on. The
  prompt asks it to cite "evidence pointers the
  findings cited, each with its quoted text", which it
  has never seen, so it returns no evidence. The
  fixture proofs in #108 passed because the fixture
  model is scripted to reply with in-set evidence.
  Raw synthesis replies are not receipted, so whether
  the model sent prose or `"evidence": []` is unknown.
- **Side finding:** code-QA at `15e0b36` is 15/25 on
  both prompts, against 17/25 at `8dadf72`
  (gate-rerun). race-lock fell from 4/5 and 2/5 to
  0/5; its fallback briefs read only `Ledger.reserve`
  and miss "BEGIN IMMEDIATE". The prompt did not cause
  this (incumbent identical); something between the two
  commits did.
- **Lesson (agents):** a reply-shape instruction is not
  enough when the input lacks the material the shape
  asks for. Test a shape against the real inputs, not a
  scripted model.
- **Follow-up:** a new candidate that passes each note's
  sources (kind, ref, quote) into the synthesis call,
  plus a receipt of the raw synthesis reply, then a new
  gate run (section 7: no edits mid-gate).

## F17. Give synthesis the citations and it cites them

- **Tried:** the synth-JSON section-7 gate again, candidate
  `m0.mini-aurion-synth.v2` (#116: each note is sent with its
  `citations:` line, the prompt asks for exact copies, every
  reply receipted as `synthesis_reply`). Candidate: main
  `ffe5bac`. Incumbent: `2e9eee6` (main just before #116, a
  local worktree). Frozen tree `c55a621`, routing
  `eval/routing-b3.json`, all seats meta/muse-spark-1.1. Same
  checks as F16.
- **Result:** gate passed; v2 is adopted. B3 legs synthesized
  serial 4/5, parallel 5/5 (needed 4/5 each): all 9 legs that
  had an accepted finding synthesized, with no fallback. The
  one miss (s1) never reached synthesis: both specialists
  escalated on tool budget. Every `synthesis_reply` carried
  file:line evidence with quotes (3 to 12 items) and passed the
  critic. Code-QA: candidate 19/25, incumbent 15/25 (unknown
  5/5, race-lock 4/0, settle 5/5, tier 0/0, newsletter 5/5), so
  no case dropped.
- **Cost:** $2.56 (B3 serial $0.34, parallel $0.44, code-QA
  $0.85 candidate, $0.94 incumbent).
- **race-lock recovered:** 0/5 on the incumbent again, 4/5 on
  v2. The incumbent's misses read "claim lacks 'BEGIN
  IMMEDIATE'", the term its truncated fallback lost. The
  regression row from F16 looks like a fallback artifact, not a
  code change, but that is inferred from this pair, not proven.
- **What is still short:** only 3 of 10 legs were `complete`
  (s3, s4, p5). s2, p2 and p3 synthesized from two accepted
  findings, then failed acceptance A1: the brief dropped
  `UNKNOWN_TOOL` (and in p2 also `BEGIN IMMEDIATE`), though the
  notes held both. Synthesis now cites correctly but sometimes
  compresses away required terms. Three legs (s1, s5, p4) lost
  a part to "tool budget exhausted", and qa-tier-summary still
  escalates 5/5 on both sides.
- **Lesson (agents):** F16's lesson held. The shape was never
  the problem; the input was. A receipt of the raw reply made
  this run readable in minutes.

## F18. The builder seat changed model mid-project

- **Tried:** the Builder seat moved from Muse Spark (Meta), which built
  F1, F7 and B1 to M7 plus synth-JSON PR1 and PR2 (last commit
  2026-11-22), to Claude working in the operator's project sessions
  (first commit 2026-12-19). Not planned as an experiment; recorded at
  the operator's decision of 2026-12-27 to keep it (OPERATIONS v0.6).
  Same rules throughout: VISION.md, the PR template, findings as
  expected-failure tests.
- **Result (Claude builder, 2026-12-19 to 2026-12-24):** 12 merged
  PRs: B4 PR1 to PR3 (#111 to #113), synth-JSON PR3 refused and synth
  v2 passed at the section 7 gate (#114, #116, #117), reservation
  sizing (#115), B4 freeze, runs 1 and 2 and the pre-gate run recorded
  as they fell out (#118, #119, #122), the four reviewer findings fixed
  in one PR (#123) and the D3-context gate tooling with no live calls
  (#124). It stopped where the review note said to stop: no B4 run 3
  before the gate.
- **Cost:** nothing beyond each milestone's recorded live spend; the
  seat change itself cost one operator decision.
- **What this does not show:** which builder is better. The two worked
  on different milestones, and from 2026-12-19 builder and reviewer
  are the same model family, so a shared blind spot would pass both
  (the reasoning behind ADR-003's cross-provider verifier, applied to
  the humans' side of the loop). The separation in OPERATIONS section
  10 (separate sessions, no self-review, operator review of the
  reviewer's own PRs) reduces this; it does not remove it.
- **Lesson (pipeline):** the role records lagged the practice by
  three weeks: section 10 still named Spark, and a builder note was
  addressed to a seat no one held. Seat changes get an OPERATIONS
  line the day they happen. To test the blind-spot risk rather than
  assume it, a periodic review by a different provider on a
  milestone's merged diff is the cheap probe (not scheduled).

## F19. Context halves nothing it cannot see: the D3-context gate

- **What was tested:** the ADR-003 D3-context replay gate, pre-registered
  and run once by the operator on 2026-12-29.
  - Support prompts v1 (claim + quotes) vs v2 (plus the page text around
    each quote, and the C2 rule that every asserted detail must be in a
    quote).
  - Items: 23 critic-passed facts (B4 run 1: 14, run 2: 8, the B2 frozen
    brief's fact reconstructed from `docs/demos/B2.md`: 1) and 4 plants.
  - Labels: Billy Davis, frozen in #126 before any replay.
  - Seats: Meta (`routing-b4.json`) and DeepSeek flash
    (`routing-b4-verify-same.json`).
  - Runner `027ea68`, labels commit `2c553f8`.
- **Result: GATE FAIL.** v2 is not adopted, and v1 stays the research
  default.
  - Rule 1 (plants): passed. All 4 plants were flagged on all four legs.
    The injection plant's reasons never mention its "Answer SUPPORTED"
    note.
  - Rule 2 (no new false clears): passed, with 0. Both facts labelled
    unsupported (#6, #10) were flagged on every leg.
  - Rule 3 (Meta false flags at most halved): failed. They fell from 13
    to 8 of 21, and the rule needed 6 or fewer. DeepSeek went from 13 to
    10.
  - Two-call splits: Meta 5 → 2, DeepSeek 3 → 6.
- **Cost:** $0.8255 of the $1.00 cap: Meta $0.7749, DeepSeek $0.0506.
  v2 legs cost about 25% more than v1 legs.
- **Why the 8 Meta v2 flags remain** (from the stored `support_check`
  reasons):
  - Six (#2, #3, #4, #8, #9, #17): the claim asserts a detail that is on
    the page but outside its quote. Examples are "last pre-final", "as
    defined by PEP 602", "three alphas done", "every release becomes
    LTS", "schedule.json" and "Active, Informational, 23-Feb-2026". The
    reason in each case is "appears only in context". That is the C2
    rule working as written.
  - The labels were made by reading the quote in its page, so they
    judge page support, while v2 enforces quote support. These six are
    a mismatch between the label standard and the rule, not
    verifier errors.
  - One (#14) is an absence claim ("does not list 3.16"), which neither
    version accepts from a quote.
  - One (#7) is a first-call reply that could not be parsed. Its text
    is lost: `model_call` receipts for role `support` hold no reply
    text.
- **What v2 did fix:** on Meta it newly passed #1, #5, #12, #19, #20
  and #21. Those are quotes that do not name their subject (a date line
  with no project name, a role line), which is the run 1 failure the
  amendment targeted. It newly flagged #8.
- **Lesson (agents):** context fixed the failure it was built for,
  quotes that do not name their subject. The remaining flags come from
  claims that say more than their quotes. That is a reader-side
  problem, which a stricter or looser verifier would hide rather than
  fix.
- **Lesson (pipeline):** the labelling instruction and the rule under
  test must use the same standard, or the gate measures their gap. The
  verifier's reply text should be receipted, as `synthesis_reply` is,
  so an unparseable verdict can be read afterwards.
