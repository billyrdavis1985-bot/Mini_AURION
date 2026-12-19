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
| `fetch_url` has a per-operation socket timeout but no total deadline: a slow-drip server can hold one fetch for minutes within the size cap. Add a wall-clock deadline per fetch. | B2 review (#79) | B4, before it runs (many fetches per brief; M7 makes unattended runs possible) |
| `fetch_url` caps the **raw** body at 256 KB; github.com alone exceeded it in #79's live check. Most modern pages will. Cap the raw read higher (e.g. 2 MB) and cap the **extracted text** at what the context can carry. | #79 live evidence | B4, before it runs (the B2 demo stayed on one page that fit; B4 fetches several) |
| `FetchBackend(allow_private=True)` disables D5 entirely; it exists for loopback tests. The research runner should assert it is off, so no future flag or config path can enable it live. | B2 review (#79) | when next touched |
| Model cost rides on shared mutable state (`last_cost_nano` read after `complete()`, wrapper `last_*` reads after `backend.call`). Parallel sharing is correct today only via the pair-locks; return cost in the reply dict so spend attribution cannot depend on locking discipline. | B3 PR2 | when the model protocol is next touched |
| The synthesis call never sees the JSON reply shape (it lives only in the specialists' system prompt), so live syntheses arrive as prose, fail NO_EVIDENCE, and fall back; every recorded B3 leg fell back. Instruct the shape in SYNTH_FORMAT or a synth system prompt. Prompt change: needs the section 7 gate, and re-baselines code-QA. | B3 demo (F14) | in progress: task doc #107, shaped prompt + fixture proofs #108; live §7 gate (PR3) pending. Prerequisite for B4 |
| Research verify mode (`eval/run_research.py --verify`) prints `support=error` but never marks the leg invalid; run mode does since M3. A verifier outage in a verify leg reads as flags, which is the blind spot M3 closed for run mode. | review 2026-12-19 | B4 (its demo uses verify legs) |
| Shared notes are filed without `derived_from` (`critic.file_note`), so no note records what it was built on and memory's taint propagation never fires. The Multi-agent row needs it. | review 2026-12-19 | B4 |

## Closed

| Item | Closed by |
| --- | --- |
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
