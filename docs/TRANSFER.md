# What carries over to AURION and PRAXIS

Mini-AURION is the preflight lab for AURION (an orchestrated, tiered,
multi-LLM research and automation system) and PRAXIS (a financial
research platform that later uses AURION's research loop and forecast
register). It is not AURION's blueprint. This page records which of its
ideas transfer, which to redesign, and where the open work went. The
full plan: "AURION build plan: what carries over from Mini-AURION"
(https://claude.ai/artifact/6kxk9RsSvf77jG9yJVnCJe, 2027-01-01).

## Carries over

"Port" means reuse the code; "idea" means keep the lesson and rewrite.

| Part or lesson | Proven in | Transfer |
| --- | --- | --- |
| Hash-chained receipts, written pending then settled from the real result | every milestone; `receipts.py` | port, stored in SQLite behind the broker |
| Reserve-then-settle spend caps, per-provider prices, refuse on an unknown price | B1, B4; `ledger.py` | port as is |
| Policy gate: reads free, writes gated, scope from frozen task contracts | M7, F3; `policy.py`, `contract.py` | port as is |
| Provider adapters and the fail-closed HTTPS transport | F9, F10; `muse.py`, `anthropic.py`, `google.py`, `provider_http.py` | port, plus a model profile per model |
| Routing table per seat, verifier on another provider, table hash receipted | B1; `router.py` | port as is |
| A URL citation is a quote inside a stored snapshot (ADR-003 D1) | B2 to B4 | port as the base rule for every claim |
| Typed claims (fact, forecast, assessment) and the forecast register (D2, D4) | B2, B4 | port; PRAXIS needs the register for calibration |
| Fetched content is hostile input: public-only fetch, deadlines, size caps (D5) | B2, B4; `fetcher.py` | port as is |
| Verified-only shared notes with `derived_from` links and taint | B3, B4; `memory.py` | idea; rebuild on structured claims |
| Save every raw model reply with finish reason and token counts | F16, B4 runs 3 to 5 | port |
| Local Monitor: kill switch, caps, approvals, Origin plus token checks | Monitor demo, F12 | port and extend to the broker |
| Price the verifier first: it, not the cheap reader seat, is the budget | F8; B4 runs 5 to 10 | idea: budget per stage, verify stage largest |
| Qualify each provider and model with one live call before relying on it | F9, F10 | idea: one paid smoke per new model |
| Milestones close on a demo; each change says what the user can now do | ADR-002, F1, F7 | idea, with lighter testing rules |

Does not carry over: the hub-and-spoke orchestrator, wording rules that
live only in prompts, the two-call LLM support check as the deciding
verdict, and a pre-registered gate for every prompt change.

## Redesign from the start

| Weak spot in Mini-AURION | Evidence | AURION design |
| --- | --- | --- |
| The LLM support check gives opposite verdicts on near-identical findings | B4 runs 6 to 10; D3-context and D3-lineage gates failed | claims become structured records (subject, attribute, value, precision, certainty, quote); code checks what code can; the LLM judge rules only on the rest, and a split verdict goes to a review queue |
| Cross-page comparisons asserted in prose by the analyst | runs 6 to 8, "tied for first" | comparisons computed by code from verified structured facts at the inputs' precision |
| Wording rules live only in prompts (reader v1 to v4, analyst v1 to v3) | seven brief versions in B4 | rules that matter become schema fields and validators |
| Resume bolted on; multi-page tasks cannot resume | BACKLOG | a workflow runner where each step is a durable record and can resume from its last good output |
| Receipt store protected only in code; dead-man check on the same machine | BACKLOG, OPERATIONS sections 4 and 5 | a broker process owns receipts, ledger, caps and keys; agents run as workers; the dead-man check runs as a separate scheduled job |
| Output caps and reasoning tokens found by failure | B4 runs 4 and 5 | a model profile per model (prices, max output, thinks by default, verified-live date); the ledger reserves from it |
| Sources only from pages the operator names | F13, B4 | source discovery as its own capability, separate from seeded reading |

## Where Mini-AURION's open work went

- **Usefulness benchmark (B5):** parked. Its spec, tooling and
  candidate questions stay in this repo; it runs once, after AURION's
  Phase 3, when there is a real system to compare.
- **Resumable tasks, store isolation, independent dead-man check:**
  moved to AURION Phase 1 (broker and workflow runner). Known limit
  there: workers still run as the same Windows user as the broker, so
  store isolation is by process and interface, not by OS account.
- **The support check's inconsistency:** carried into AURION Phase 2
  (research loop v2), whose demo is B4's own question on its saved
  pages.
