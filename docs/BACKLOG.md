# Backlog

Non-blocking findings and known gaps. Nothing here gets its own PR unless a
milestone needs it (VISION.md rule 4).

## Open

| Item | Source | Scheduled in |
| --- | --- | --- |
| Dead-man's switch: heartbeat-on-serve + `--check` landed (M7 PR4); check-from-elsewhere for full coverage still open | M7 PR4 + OPERATIONS section 4 | operations future |
| Receipt store: code-level WRITE confinement landed (STORE_PROTECTED denials, all runners pass their state dir); OS-level separation (broker UID/service) still open | M7 PR2 + OPERATIONS section 5 | broker future |
| Planner decomposition: retested in B3 on a two-part code question (recorded legs split correctly; one 3-way split in variance, F14). Research decomposition by page not yet tried | EXPERIMENTS F2, F14 | B4 |
| Per-call spend reservation sized from the brief, not the actual messages. Matters more since F8: the verifier seat is most of the cost, and B2's fetched pages make contexts long. | PR #18 note; B1 review | B4 (per-page readers carry whole pages; multi-page contexts are the long ones) |
| A separate `verifier` seat reserves at the orchestrator's estimate in the code-QA path; a pricier verifier would be under-reserved. The research runner already sizes from the verifier model, and `routing-research-cross.json` (the first table with a verifier seat) uses a cheaper verifier, so it is harmless today. | B1 review (#54); B2 | before any table with a verifier pricier than its orchestrator |
| Model prices unverified against a real invoice, for every paid provider | muse.py; B1 | operator: compare one invoice per provider against the ledger |
| A local tool-capable model strong enough to investigate (llama3.1:8b connects but cannot answer exactly; gemma3:12b and mistral-nemo reject tools) | EXPERIMENTS F11 | operator decision, hardware-dependent |
| Debug request dump (`MINI_AURION_DEBUG_BODY`) writes prompt contents with default file permissions | B1 review (#60) | when next touched |
| EXPERIMENTS.md entries out of order (F7, F11, F10, F9, F8) | B1 review | when next touched |
| Stronger G2: reader shows only files tracked at the frozen commit | PR #20 | when eval trees are reused |
| Pid reuse phase 1 landed (M7 PR4: `kill_task` refuses when receipts show `task_end`); phase 2 (record process start time, check before signalling) still open | #72 backlog note + M7 PR4 | when next touched |
| Model cost rides on shared mutable state (`last_cost_nano` read after `complete()`, wrapper `last_*` reads after `backend.call`). Parallel sharing is correct today only via the pair-locks; return cost in the reply dict so spend attribution cannot depend on locking discipline. | B3 PR2 | when the model protocol is next touched |
| The synthesis call never sees the JSON reply shape (it lives only in the specialists' system prompt), so live syntheses arrive as prose, fail NO_EVIDENCE, and fall back; every recorded B3 leg fell back. Instruct the shape in SYNTH_FORMAT or a synth system prompt. Prompt change: needs the section 7 gate, and re-baselines code-QA. | B3 demo (F14) | §7 gate refused 2026-12-19 (EXPERIMENTS F16): 0/10 B3 legs synthesized, code-QA 15/25 on both prompts. Likely cause: synthesis sees note text but no evidence pointers or quotes. Next: pass note sources into the call, receipt the raw reply, re-gate. Prerequisite for B4 |
| code-QA fell from 17/25 (`8dadf72`) to 15/25 (`15e0b36`) on both synth prompts; qa-race-lock 0/5, its fallback brief reads only `Ledger.reserve` | synth-JSON gate (F16) | before the next code-QA comparison |

## Closed

| Item | Closed by |
| --- | --- |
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
