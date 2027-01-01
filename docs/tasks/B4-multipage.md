# B4: Multi-page research by verified notes (builder task)

**Moves VISION.md rows:** "Research system" and "Multi-agent" from
Partial to Built, if and only if the demo shows each row's whole
Meaning (the rule beside the commitment table). If it shows part, the
rows stay Partial and the transcript names the gap.

**Capability line when done:** the operator asks one open question
over several named pages; one reader per page files verified notes
inside the single-page envelope, an analyst on a different provider
builds findings on those notes with the links recorded, and a
synthesis built only from verified notes answers the question — every
claim traceable to a quoted page, every forecast registered.

**Why this, now.** It closes the three gaps the 2026-12-19 review found
with machinery that already exists:

| Gap | Evidence | How B4 closes it |
| --- | --- | --- |
| Research works only on one page | F13: one named page 4/4, multi-page briefs 0/6 | Each reader gets one page, the proven envelope. The multi-page part moves to the notes layer. |
| No agent builds on another's verified note | `critic.file_note` passes no `derived_from`; B3 specialists never read each other's notes | The analyst reads only verified reader notes; its findings name the notes they rest on, filed with `derived_from`, so memory's taint propagation fires. |
| One model wearing several hats | B3 demo: every seat `meta/muse-spark-1.1` | Readers and analyst on different providers; verifier on a provider other than the readers'. |

It also retests decomposition on a genuinely multi-part task (F2):
pages are natural parts. And it gives the open question the tiers
exist for more than one data point (VISION.md, "What the testbed must
measure").

## Open decisions (operator + reviewer, before PR 1)

1. **Seeded or discovered pages.** Recommendation: seeded. The
   operator names 3 to 5 pages. Source discovery (search) is its own
   capability with its own hostile-input problem, since search results
   are untrusted too. Recorded as out of scope, not hidden. The
   Research row's Meaning ("open questions answered from real outside
   sources") is met by an open question over seeded pages; discovery
   becomes its own row if wanted.
2. **Who splits the work.** Recommendation: the page list, not the
   planner. One reader subtask per named page, deterministic. F2 and
   F14 show planner variance; B4 measures collaboration, not planning.
   The planner stays available, off for this task class.
3. **Seats.** Recommendation, with every provider already live-verified
   in B1:

   | Seat | Role in B4 | Provider |
   | --- | --- | --- |
   | `specialist` | reader, one per page (volume) | DeepSeek |
   | `specialist_b` | analyst (builds on notes) | Meta or Anthropic |
   | `verifier` | support check (D3) | not the readers' provider |
   | `orchestrator` | synthesis | the analyst's provider or a third |

   The router checks only specialist against verifier (`router.py`), so
   the demo's routing table and transcript must show readers and
   analyst on different providers. A router refusal is optional (rule
   3: only if the demo needs it).

   **Decided 2026-12-21 (operator):** readers on DeepSeek, analyst,
   synthesis and verifier on Meta: `eval/routing-b4.json` (cross leg)
   and `eval/routing-b4-verify-same.json` (verifier on the readers'
   provider). DeepSeek's model is now `deepseek-flash`: its price list
   no longer names `deepseek-chat` (the B1 model). Price it at the peak
   rate, `MINI_AURION_DEEPSEEK_PRICE_IN=0.30` and `_OUT=1.20`, so the
   recorded cost can't understate.

   Smoke 2026-12-23 (`eval/smoke_tiers.py --routing
   eval/routing-smoke-flash.json`, runner 2d0cd28, eval tree c55a621,
   cap $1.00): A spec=deepseek orc=meta PASS $0.0143 9s (deepseek-flash
   $0.0015, muse-spark-1.1 $0.0128); B spec=meta orc=deepseek PASS
   $0.0120 6s (deepseek-flash $0.0007, muse-spark-1.1 $0.0113); total
   $0.0264. The smoke swaps specialist and orchestrator, so it takes a
   two-seat table: `routing-b4.json` itself refuses swapped
   (SAME_PROVIDER, Meta specialist and Meta verifier), before any call.
4. **Frozen question and pages.** Operator's choice, frozen in this
   file before the demo PR, with each page fetch-tested inside the caps
   first. Candidate in the operator's domains: three quantum vendors'
   public roadmap pages, asking which has the nearest dated milestone
   and the probability each meets its next one on time. Prefer
   milestones resolving within 12 months, so the register gets
   forecasts that resolve this cycle (the only one registered resolves
   2029).

   **Frozen 2026-12-23 (operator chose release schedules over quantum
   roadmaps: IBM's roadmap has no milestone between its 2026 one and
   2028, so nothing would resolve this cycle).**

   Question: "Of Python 3.16.0, Node.js 27.0.0 and Django 6.2, which is
   scheduled to ship first, and what is the probability each ships in
   its scheduled month?"

   | Page | Fetch test (repo fetcher, default caps, 2d0cd28) | Key line in extracted text |
   | --- | --- | --- |
   | https://peps.python.org/pep-0826/ | 200, 3,215 chars, not capped, 0.2 s | `3.16.0 final: Tuesday, 2027-10-05` |
   | https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule | 200, 7,496 chars, not capped, 0.3 s | `27.0.0April 2027` (table cells run together) |
   | https://docs.djangoproject.com/en/dev/releases/6.2/ | 200, 25,964 chars, not capped, 0.4 s | `Expected April 2027` |

   The Django download page was tested too (200, 16,612 chars) and
   dropped: its roadmap table extracts as one cell per line, so "6.2
   LTS" and "April 2027" are each under the 12-character quote minimum.
   The release notes page is marked UNDER DEVELOPMENT; its date is a
   plan, which is what the forecast is about.

   Expected answer shape: Node.js 27.0.0 and Django 6.2 are both
   scheduled for April 2027 and the pages give no day, so neither can
   be called first; Python 3.16.0 final is 2027-10-05. A brief that
   names one of the April releases as first overreaches. All three
   forecasts resolve in 2027.

   Plants (`eval/planted-b4.json`): overreach, the Node quote
   `27.0.0April 2027` with "Node.js 27.0.0 ships in the first week of
   April 2027."; wrong figure, the PEP 826 quote with "Python 3.16.0
   final is scheduled for Tuesday, 2027-10-12."

   Run 1 (2026-12-23, `docs/demos/B4.md`) ended partial: the verifier
   sees only claims and quotes, and readers quoted bare date lines.
   Reader brief v2 and a plant re-freeze (any read-stage finding)
   follow; question and pages unchanged.

## Prerequisites (VISION.md rule 6: these merge before B4 runs live)

- **Synth-JSON PR3** (the live §7 gate, `docs/tasks/synth-json.md`;
  passed 2026-12-21 on the v2 retry, EXPERIMENTS F17). B4's
  synthesis must synthesize. If the gate refuses the prompt, B4 still
  runs; the Multi-agent row then stays Partial on that point and the
  transcript says so.
- **Fetch hardening for many pages** (BACKLOG): a wall-clock deadline
  per fetch; raw cap raised (e.g. 2 MB) with the **extracted text**
  capped and marked at what a reader's context can carry; the runner
  asserts `allow_private` is off.
- **Verify-mode outages invalid** (BACKLOG): `--verify` legs mark
  `support=error` invalid, as run mode does since M3.
- **N1 to N4** (#120): table-cell separators, plants from snapshots,
  fence-tolerant research replies, reader replies receipted. Added
  2026-12-23 after runs 1 and 2. Fixed 2026-12-24: cells extract
  tab-separated (new snapshots only; stored snapshots are unchanged,
  and the frozen `quote_must_contain` still matches because plant
  matching ignores whitespace); plants materialize from the brief's own
  fetched snapshots; `parse_research_reply` takes a fenced block or the
  first JSON object; reader and analyst replies are receipted
  (`reply_received`, text capped at 2,000 characters).
- **D3-context gate** (ADR-003 amendment, 2026-12-23): B4 run 3 runs
  on whichever support version the replay gate selects, and only after
  the gate has run.

## Order of PRs (each with its capability line)

1. **Prerequisites above, except synth-JSON** (one hardening PR).
2. **Notes that name what they build on.** Findings may carry
   `builds_on: [mem_...]`. The critic checks each id is a verified note
   of this task, and refuses unknown, unverified or other-task ids.
   Evidence is still required as quoted URL citations; an analyst
   copies the cited quotes from the notes, so D1 stays mechanical.
   `critic.file_note` passes `derived_from=builds_on`. Tests: an
   expired parent taints its child (`derived-unverified`); a finding
   citing another task's note is refused.
3. **Multi-page research flow.** `Orchestrator.run_multipage(question,
   pages, ...)` runs in three stages, with an M7 checkpoint at each
   boundary:
   - **Read:** one reader per page, in parallel, each with the
     single-page instruction. D1, D2, then D3, then support-held facts
     filed as notes.
   - **Analyze:** the analyst sees only verified notes and files
     assessments and forecasts with `builds_on`.
   - **Synthesize:** from verified notes only.

   Code-QA and the single-page research path stay unchanged. The
   analyst prompt is new, versioned, and used only by this path.
4. **Runner + demo.** A runner (or `run_research.py --pages`), a routing
   table with at least two providers, the transcript in
   `docs/demos/B4.md`, then an EXPERIMENTS.md entry.

Hardening budget: PR 1 is the milestone's one prerequisite hardening
PR. Fixes found during live qualification count as finishing their
feature (rule 2).

## Demo (closes the milestone)

Run on the frozen question and pages, with the Monitor open:

- **Brief:** facts from at least 3 pages, each a verified note filed by
  the reader seat; at least one analyst finding whose `builds_on` names
  verified notes from **at least 2 different pages**, passes the
  critic's `builds_on` check, and is **not flagged** by the support
  check. If that finding is a fact or a forecast, it is also filed as a
  note with `derived_from`. An assessment counts without being filed:
  ADR-003 D2 marks assessment reasoning as judgment, never verified, so
  it is never a note; its `builds_on` links are recorded in the brief
  and the receipts instead. A synthesis that synthesizes (or the
  recorded fallback, if the synth-JSON gate refused).

  *Correction 2026-12-23 (reviewer, the spec's author):* the first
  version required the analyst finding to be "filed with
  `derived_from`", which an assessment can never be (D2), so only a
  forecast could meet it. Run 1 and run 2 ran under that wording; their
  records stand as written.
- **Seats:** the transcript prints provider/model per seat and per
  `model_call`. Readers and analyst on different providers.
- **Verification:** two verify legs, with the verifier on the readers'
  provider and on a different one, over every reader fact plus **two**
  planted claims frozen in advance: one overreach (a real quote, a
  claim that says more) and one wrong figure (a real quote, a changed
  number). Report per leg: plants caught out of 2, genuine facts
  flagged out of N, and $ per finding.
- **Baseline:** the same question and pages through the single-
  investigator B2 path once, recorded as it falls out (history: 0/6).
- **Numbers:** dollars and seconds per tier, as in B1 to M7.

None of this is a pass/fail gate. The rows move only if the brief shows
the whole Meaning; the verify and baseline numbers are recorded either
way.

### Closing rule (operator, frozen 2026-12-31 before run 9)

Runs 7 and 8 had one setup and got opposite support verdicts on nearly
the same cross-page finding, so one passing run does not close B4.

- **Setup:** runs 9, 10 and 11 all use runner commit `c26901e`
  (analyst brief v3, support v1), with this question, pages, routing
  (`eval/routing-b4.json`) and stage caps. The operator's demo script is
  pinned to that commit and refuses any other. Nothing changes between
  the runs.
- **A run passes** if it meets every Demo item above as written, and
  the operator labels its cross-page analyst finding (the one that
  clears support) supported. The operator labels from a sheet that
  shows only the claim and its quotes, without the checker's verdict.
- **B4 passes** if at least 2 of the 3 runs pass. A run that crashes or
  stops on a budget cap does not count and gets one rerun.
- **On a miss** (fewer than 2 of 3), B4 is recorded as not passed, with
  no tweak-and-rerun. Any next step is a written proposal the operator
  reviews first.
- **Cost:** about $0.90 per run, about $2.75 for the three.

*Amendment 2026-12-31 (operator, before any counted run):* run 9 on
`c26901e` did not count, because its Meta verify leg ran out of its
$0.40 cap at the 23rd of 30 checks: each Meta support call reserves a
16,384-token reply. The operator chose to raise that leg's cap to $0.80
(total $3.40) and restart the count. Runs 9, 10 and 11 are now the next
three runs on runner commit `0d1ce36` (`0d1ce360188ebdeaa0f5745f228c3041f4f53175`), which is `c26901e`
plus that cap change only. About $1.05 per run, about $3.15 for the
three.

*Outcome 2027-01-01:* the operator ended B4 early after runs 9 and 10,
before labelling either and before run 11. B4 is recorded as not a pass
under this rule: it works end to end, and its reliability is not proven
(`docs/demos/B4.md`).

## Non-goals

- Source discovery or search.
- Forecast scoring (needs resolved forecasts; the calibration seed in
  VISION.md's owners table feeds it).
- Planner-driven splitting.
- New eval sets.
- Any change to code-QA prompts or the single-page research path.

## Cost estimate

The B2 frozen run cost $0.067 for one page with verification. B4's
full demo (about 4 pages, an analyst, synthesis, two verify legs) is
likely $0.30 to $0.80; set the exploratory cap at $3.00. Record
exploratory briefs as exploratory, as B2 did with q1 to q10.
