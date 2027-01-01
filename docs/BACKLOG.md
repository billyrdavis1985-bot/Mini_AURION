# Backlog

Non-blocking findings and known gaps. Nothing here gets its own PR unless a
milestone needs it (VISION.md rule 4).

As of 2027-01-01 Mini-AURION is a frozen lab: B4 ended early, the B5
usefulness benchmark is parked until after AURION's Phase 3, and the
operations gaps below moved to AURION's Phase 1. `docs/TRANSFER.md` says
what carries over.

## Open

| Item | Source | Scheduled in |
| --- | --- | --- |
| Dead-man's switch: heartbeat-on-serve + `--check` landed (M7 PR4); check-from-elsewhere for full coverage still open | M7 PR4 + OPERATIONS section 4 | moved to AURION Phase 1 (separate scheduled job), `docs/TRANSFER.md` |
| Receipt store: code-level WRITE confinement landed (STORE_PROTECTED denials, all runners pass their state dir); OS-level separation (broker UID/service) still open | M7 PR2 + OPERATIONS section 5 | moved to AURION Phase 1 (broker owns the store; known limit: workers still run as the same Windows user as the broker), `docs/TRANSFER.md` |
| Planner decomposition: retested in B3 on a two-part code question (recorded legs split correctly; one 3-way split in variance, F14). Research decomposition by page done by hand in B4 (one reader per seeded page), not by the planner | EXPERIMENTS F2, F14 | not scheduled (Mini-AURION frozen as a lab) |
| Multi-page tasks do not resume: `resume_task` refuses them ("multi-page tasks do not resume yet"), so a killed or crashed B4 run restarts from scratch and re-spends its reads. Checkpoints exist at each stage boundary; replaying them is the missing piece. | B4 PR3 (`orchestrator.resume_task`) | moved to AURION Phase 1 (durable workflow runner), `docs/TRANSFER.md` |
| Model prices unverified against a real invoice, for every paid provider | muse.py; B1 | operator: compare one invoice per provider against the ledger |
| A local tool-capable model strong enough to investigate (llama3.1:8b connects but cannot answer exactly; gemma3:12b and mistral-nemo reject tools) | EXPERIMENTS F11 | operator decision, hardware-dependent |
| Debug request dump (`MINI_AURION_DEBUG_BODY`) writes prompt contents with default file permissions | B1 review (#60) | when next touched |
| EXPERIMENTS.md entries out of order (F7, F11, F10, F9, F8) | B1 review | when next touched |
| Stronger G2: reader shows only files tracked at the frozen commit | PR #20 | when eval trees are reused |
| Pid reuse phase 1 landed (M7 PR4: `kill_task` refuses when receipts show `task_end`); phase 2 (record process start time, check before signalling) still open | #72 backlog note + M7 PR4 | when next touched |
| Model cost rides on shared mutable state (`last_cost_nano` read after `complete()`, wrapper `last_*` reads after `backend.call`). Parallel sharing is correct today only via the pair-locks; return cost in the reply dict so spend attribution cannot depend on locking discipline. | B3 PR2 | when the model protocol is next touched |
| Synthesis drops required terms: s2, p2, p3 synthesized from two accepted findings but failed A1 (brief lacked `UNKNOWN_TOOL`, p2 also `BEGIN IMMEDIATE`, both in the notes). Candidate: tell synthesis to keep identifiers and quoted terms from each note word for word. Prompt change: §7 gate. | synth v2 gate (F17) | before the B4 demo |
| "tool budget exhausted" escalations lose a part (B3 s1 both parts, s5 and p4 one part); qa-tier-summary escalates 5/5 | synth v2 gate (F17) | when next touched |

## Closed

| Item | Closed by |
| --- | --- |
| Synthesis never saw the reply shape or the notes' citations, so every live synthesis fell back NO_EVIDENCE (F14, F16) | Synth v2 (#116), §7 gate passed 2026-12-21: B3 synthesized serial 4/5, parallel 5/5; code-QA 19/25 vs 15/25 (EXPERIMENTS F17) |
| code-QA fell 17/25 to 15/25, qa-race-lock 0/5 (F16) | Synth v2 gate: race-lock 4/5, code-QA 19/25 on v2; incumbent still 0/5, so likely a fallback artifact (F17) |
| Per-call spend reservation sized from the brief, not the actual messages (B4 readers carry whole pages, and parallel readers could overshoot the task cap) | `ledger.call_estimate`: every specialist and orchestrator call reserves the larger of the builder's estimate and the called model's worst case over the messages it actually sends (`tests/test_call_estimate.py`) |
| A separate `verifier` seat reserved at the orchestrator's estimate in the code-QA path | Same fix: the sized worst case uses the called seat's own prices, so a pricier verifier reserves its own cost |
| Shared notes filed without `derived_from`, so taint propagation never fired | B4 PR2 (`builds_on` checked by the critic; `file_note(derived_from=)`; dispute and stale-at-verify taint descendants; a tainted or unverified-parent entry never verifies) |
| `fetch_url` had no total deadline (slow drip held a fetch for minutes) | B4 PR1 (`DEFAULT_DEADLINE_SECONDS`, whole fetch incl. hops; `FETCH_DEADLINE`) |
| `fetch_url` raw cap 256 KB refused most modern pages | B4 PR1 (raw cap 2 MB; extracted text capped at `MAX_TEXT_CHARS` with a marker stored in the snapshot) |
| `allow_private` could reach a live run | B4 PR1 (`require_public_only`, called by the research runner) |
| Verify-mode outages read as flags | B4 PR1 (`verify_leg_status`: any `support=error` marks the leg invalid) |
| Memory module is never written by any agent in the loop | #94 (critic files and mechanically verifies notes; research path files support-held facts) |
| Verifier identity should come from the orchestrator, not a string | #54 (router builds every seat's model) |
| README still says Milestone 3 | #51 |
| Local tier not recorded as verified | #68 (F11) |
| Planner, judge and synthesis calls wrote no `model_call` receipt or timing | #54 |
| Receipt store rereads the whole file on append (quadratic per run) | #70 (anchor + tail fast path, per-task index) |
| Approvals for `gated` actions are not plumbed to any operator surface | #71 (approvals queue + specialist pause) |
| Process-level kill switch does not exist | #71 (SIGTERM/SIGKILL + kill receipt + refund; demo `docs/demos/monitor.md`) |
| Routing hash computed before `"model": ""` resolves | #70 (hash commits the resolved provider/model) |
| The support prompt asks whether "even a weak reading" lets the claim be false; this biases toward UNSUPPORTED. The demo must report the false-flag rate on genuine facts next to the planted-claim catch, or the catch is uninterpretable. | #91 (B2.md reports 0 genuine facts flagged) |
| D3 as built differs from ADR-003: two verifier calls per finding (two phrasings, both must agree), no OVERREACH verdict, fail-closed on error. Doubles the dominant cost (F8). Record as a decision (amend ADR-003 D3) once the demo shows whether the second call changes verdicts. | #92 (as-built recorded with 8/8 agreement data) |
| Brief state dirs (`eval/<brief>/` with snapshots of fetched pages, ledgers, receipts) are not gitignored; `repo_state` ignores untracked files, so a `git add -A` would commit fetched web content. Ignore `eval/brief-*/`, `eval/verify-*`, or move state out of the tree. | #89 (gitignore brief/verify/planted/livefetch outputs) |
