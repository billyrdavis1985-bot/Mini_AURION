# Vision

Mini-AURION is a **testbed**. Its product is findings about how
multi-agent, multi-model systems behave when governed, so that two larger
systems can be built on evidence instead of hope:

- **AURION** (Agentic Unified Reasoning Intelligence Operation Network):
  an orchestrated, tiered, multi-LLM research and automation system.
- **PRAXIS** (Probabilistic Risk & Agentic eXecution Investment
  System): a financial research platform asking whether information
  genuinely available at a point in time has reproducible predictive
  value about future returns or volatility beyond statistical
  baselines. Its architecture spans probabilistic market analysis,
  ML-vs-baseline evaluation, risk intelligence, and reproducibility
  validation (leakage, false-discovery, and miscalibration checks),
  trending toward governed agentic research coordination with
  human-supervised decisions. Findings about calibration,
  probabilistic claims, verification, and governed autonomy tag for
  PRAXIS; findings keep what was learned about *agents and models*
  separate from what was learned about *this hub-and-spoke pipeline*.

The research the full systems will do: marketing and trade predictive
value, probabilistic threat mapping, economic pressure analysis (where the
weak points are now). All of it needs outside sources, time-bound claims,
and probabilities, which is why the later milestones exist.

## The sentence, and what it commits to

> A light orchestrated multi-agent research system: cheap tiers do volume,
> premium tiers decide and verify, and every action leaves a receipt.

| Commitment | Meaning (confirmed by the operator 2026-11-12) | Status | Proven by |
| --- | --- | --- | --- |
| Every action leaves a receipt | Hash-chained receipts, spend ledger, policy gate, task contracts, scope gate | **Built** | `tests/`, drift-batch-2 (gate holds) |
| Cheap tiers do volume | Different models (ideally different providers) in different roles, chosen by a router | **Built** | `docs/demos/B1.md` |
| Premium tiers decide and verify | A verifier on a different model/provider than the investigator; flags, never clears | **Built** | `docs/demos/B1.md` |
| Research system | Open questions answered from real outside sources, not only the repo's own code | **Partial**: works inside a seeded, single-page envelope. The operator names the page; one named page per brief completes 4/4. Multi-page briefs (B4, ended early 2027-01-01) run end to end over 3 seeded pages, but not reliably: the two-call support check flips on near-identical findings. There is no source discovery (F13). Built: fetch with D5 safety, quoted snapshots, typed claims, support verifier, forecast register. | `docs/demos/B2.md`, `docs/demos/B4.md` |
| Multi-agent | Agents that build on each other's **verified** findings through shared memory, not one model wearing several hats | **Partial**: parallel specialists, verified-only notes, and verified-only synthesis are built (B3). B4 (ended early 2027-01-01, not a pass) showed an analyst on Meta building on DeepSeek readers' verified notes from several pages, forecast notes filed with `derived_from`, and synthesis that synthesizes; not shown reliably, because the support check is inconsistent run to run. | `docs/demos/B3.md`, `docs/demos/B4.md` |
| Autonomous workflow | A task runs several steps without the operator between them, inside stage bounds | Partial (single task, read-only) | B3 demo + `docs/demos/M7.md` |
| Operator control | Kill switch, caps and approvals with a surface the operator can use | **Built** | `docs/demos/monitor.md` |

A row moves only by a PR that says, in its capability line, which row it
moves. The reviewer checks that line first. A row reads **Built** only
when its demo shows the row's whole meaning, as written in the Meaning
column; a demo that shows part of it moves the row to Partial and names
the missing part. (Added 2026-12-19, after Research and Multi-agent read
Built on demos that showed part of their meaning.)

## Build order (operator's decision: tiers first)

Each milestone closes when its **demo transcript** is committed, not when a
measurement passes. Measurements come after, and only to promote a
capability (OPERATIONS section 2).

| Milestone | Builds | Demo (done means) |
| --- | --- | --- |
| **B1 Tiers** | Provider interface, router (role to provider+model), per-provider pricing in the ledger. OpenAI-compatible family first (OpenAI, DeepSeek, Meta, local), then native adapters (Anthropic, Google) — all verified live (F9-F11; local connected, answer quality model-bound). | One task where a cheap model investigates and a model from a **different provider** verifies; the ledger shows each tier's cost and the receipts show which model did what. Spec: `docs/tasks/B1-tiers.md`. |
| **Monitor** | Local, read-only web app over the state directory; kill switch, caps, approvals as the only writes. | Operator watches a live task, reads its receipts, and kills it from the app. Spec: `docs/tasks/monitor.md`. |
| **B2 Research** | `fetch_url` read tool (memory already tracks fetched URLs), a research task class, ADR-003 on verifying predictive claims (provenance now, calibration over time). | A cited brief on one real question, built from pages actually fetched, with every claim's provenance receipted. The brief also carries one planted unsupported claim (a real quote that does not support it); the demo runs it past a same-provider and a cross-provider verifier and records whether each flagged it (ADR-003). Either result is recorded as a finding; it is not a pass/fail gate. |
| **B3 Collaboration** | Specialists in parallel; verified notes written to shared memory; a synthesizer that builds only on verified notes. | Several agents on one question, visibly building on each other's verified findings; wall-clock shows the parallel gain. |
| **M7 Autonomy prerequisites** | Saved state and resume, process-level kill, dead-man's switch, receipt store agents cannot write. | Required before any WRITE or EXTERNAL capability. Partly delivered by the monitor. Demo: `docs/demos/M7.md`. |
| **B4 Multi-page research by verified notes** (ended early 2027-01-01: works end to end, reliability not proven, not a pass) | One reader per seeded page inside the single-page envelope, an analyst on a different provider whose findings name the verified notes they build on (`derived_from`), synthesis from verified notes only. Prerequisites: synth-JSON gate, fetch hardening, verify-mode outages invalid. | A brief from at least 3 pages with an unflagged analyst finding built on verified notes from at least 2 pages (filed with `derived_from` when it is a fact or forecast; assessments are never filed, ADR-003 D2), readers and analyst on different providers, two frozen plants run past two verifiers, and the single-investigator baseline recorded. Spec: `docs/tasks/B4-multipage.md`. |
| **B5 Usefulness benchmark** (approved 2026-12-31; parked 2027-01-01 until after AURION's Phase 3, `docs/TRANSFER.md`) | Ten frozen questions with operator-written answer keys, three arms on the same pages and caps (B4 workflow, a single agent with the same quoting rules, one no-agent call), a key grader, a neutral judge on an unused provider. | Each arm's correct answers out of 30, unsupported-claim rate, and dollars and seconds per correct answer, judged by rules fixed before any run; recorded in EXPERIMENTS.md whatever it shows. Moves no row. Spec: `docs/tasks/B5-usefulness.md`. |

## Rules that keep the build on the vision

1. **Capability line.** Every PR states what a user can do now that they
   could not before. "Nothing new" is allowed; it marks the PR as
   hardening. (`.github/pull_request_template.md`)
2. **Hardening budget.** At most one hardening or eval PR per build PR
   inside a milestone. The reviewer computes the ratio from git at each
   review. A fix found while qualifying a just-built feature live counts
   as finishing that feature, not as hardening, when it lands in the same
   milestone and its PR names the feature.
3. **No new eval sets or gates** unless a milestone's demo needs one.
4. **Reviewer order.** Vision first (does the PR move a row), blocking
   problems second (correctness, safety, money), everything else to
   `docs/BACKLOG.md`.
5. **Findings are deliverables.** Every milestone ends with an entry in
   `EXPERIMENTS.md`: what was tried, what it cost in money and time, what
   it showed, and whether the lesson is about agents or about this
   pipeline.
6. **Blocking findings merge first.** A PR that fixes a blocking finding
   merges before any PR that uses the affected path live.

## What the testbed must measure

Recorded since B1 (PR #52): wall-clock per task (`task_end`) and
per model call (`model_call`), runners print seconds next to dollars.
Every finding from then on carries three numbers: dollars, seconds,
and the outcome.

**The open question the tiers exist to answer:** does a verifier on a
different provider catch errors the investigator makes? B1 proved the
seats connect; it did not test this. The judge today is a relevance
flag, and a passing run only shows the verifier did not spoil a correct
answer (F11 run B). B2's demo answered it once, with a planted
unsupported claim: a same-provider and a cross-provider verifier both
flagged the plant and both stood the one genuine fact (F13). That is
one plant and one fact, so it shows the support check works; it does
not show whether provider diversity matters. B4 measures it across
several pages, with different providers in the reader and verifier
seats.

## Open questions and owners

| Question | Owner | Needed by |
| --- | --- | --- |
| ADR-003: how predictive and probabilistic claims are verified (provenance now, calibration over time), and what the verifier seat checks beyond relevance | reviewer drafts, operator approves | **done**: approved by merge (#77, 2026-11-14); D3 amended to match the build (#92) |
| B2's first real research question, in the operator's own domain | operator | **done**: frozen in `docs/tasks/B2-research.md` (#90) |
| Calibration seed: 5 to 10 single-page questions whose forecasts resolve within 90 days (scheduled data releases are ideal), so PRAXIS gets resolved forecasts this quarter. The only registered forecast resolves 2029-12-31. | operator | soon; can run alongside B4, ~$0.20 |
| B4's frozen multi-page question and page list | operator | done (PR #118); B4 ended 2027-01-01 |
| PRAXIS: a one-paragraph description of its architecture, so findings can be tagged for it | operator | **done** (paragraph in intro; RIP confirmed a separate project) |
| A local model strong enough to investigate, or local stays a $0 support seat (F11) | operator | no deadline; DeepSeek is the cheap investigation seat meanwhile |
