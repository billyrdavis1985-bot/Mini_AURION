"""B4 live demo driver (operator PC). Not part of the repo.

Usage (from the operator's own PowerShell, keys set in that shell):
  python eval/demo_b4.py --runner <clean worktree of main> --out <new dir> [--dry-only]
  python eval/demo_b4.py --runner <...> --out <earlier run dir> --resume same,base
    (re-runs only the named stages of an earlier run, on its brief and
    materialized plants; files of finished stages are never touched)

Stages, each with its own cap (total $3.40), each writing its own files
under --out so a later failure never loses an earlier stage:
  0 dry   no-spend checks: runner clean, frozen files, routing tables
          build with the real keys/prices, seat separation, pages,
          public-only fetch, output dir writable, cap sum
  1 brief multi-page brief          routing-b4.json            cap 1.50
  2 plant materialize eval/planted-b4.json from the brief's snapshots (no spend)
  3 cross verify leg, verifier Meta    routing-b4.json         cap 0.80
  4 same  verify leg, verifier DeepSeek routing-b4-verify-same  cap 0.40
  5 base  single-investigator baseline routing-b4.json         cap 0.70
A failed brief stops the run (nothing to verify); void plants skip the
verify legs; later stages always run, each under its own cap.
status.json records every stage's exit code and wall time.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

QUESTION = ("Of Python 3.16.0, Node.js 27.0.0 and Django 6.2, which is"
            " scheduled to ship first, and what is the probability each"
            " ships in its scheduled month?")
PAGES = [
    "https://peps.python.org/pep-0826/",
    "https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule",
    "https://docs.djangoproject.com/en/dev/releases/6.2/",
]
CAPS = {"brief": "1.50", "cross": "0.80", "same": "0.40", "base": "0.70"}
# B4 run 9 (2026-12-31): the Meta leg's $0.40 ran out at the 23rd of 30
# checks, because each Meta support call reserves a 16,384-token reply.
TOTAL_CAP = Decimal("3.40")
RUNNER_COMMIT_PREFIX = None  # any clean commit at or after 10e16a6


def log(out: Path, line: str) -> None:
    print(line, flush=True)
    with (out / "demo-console.txt").open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def record(out: Path, stage: str, code: int, secs: float) -> None:
    path = out / "status.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data[stage] = {"exit": code, "seconds": round(secs, 1)}
    path.write_text(json.dumps(data, indent=1))


def dry(runner: Path, out: Path) -> list:
    """Every startup check the paid stages make, with no model call."""
    sys.path.insert(0, str(runner))
    errors = []
    from eval.grade_code_qa import repo_state
    from eval.run_research import check_pages, check_multipage_seats
    from mini_aurion.router import Router, RoutingError, load_routing_table
    from mini_aurion.fetcher import FetchBackend, require_public_only, FetchError
    head, dirty = repo_state(runner)
    log(out, f"dry runner: {head} dirty={dirty}")
    if head is None or dirty:
        errors.append("runner tree unknown or dirty")
    for name in ("routing-b4.json", "routing-b4-verify-same.json"):
        try:
            router = Router(load_routing_table(runner / "eval" / name))
            for seat, who in sorted(router.resolved().items()):
                log(out, f"dry {name} {seat}: {who['provider']}/{who['model']}")
            if name == "routing-b4.json":
                reason = check_multipage_seats(router)
                if reason:
                    errors.append(f"{name}: {reason}")
                if router.model_for("verifier").provider == \
                        router.model_for("specialist").provider:
                    errors.append(f"{name}: cross leg verifier shares readers' provider")
            else:
                if router.model_for("verifier").provider != \
                        router.model_for("specialist").provider:
                    errors.append(f"{name}: same leg verifier is not on readers' provider")
        except RoutingError as exc:
            errors.append(f"{name}: {exc}")
    reason = check_pages(PAGES)
    if reason:
        errors.append(f"pages: {reason}")
    probe = out / "dry-probe"
    probe.mkdir(exist_ok=True)
    try:
        require_public_only(FetchBackend(probe))
    except FetchError as exc:
        errors.append(f"fetch: {exc}")
    plants = json.loads((runner / "eval" / "planted-b4.json").read_text())
    if len(plants) != 2 or not all(p.get("quote_must_contain") for p in plants):
        errors.append("planted-b4.json is not the two frozen plants")
    for p in plants:
        if p.get("evidence_from") not in PAGES:
            errors.append(f"plant page not in --pages: {p.get('evidence_from')}")
    total = sum(Decimal(c) for c in CAPS.values())
    log(out, f"dry caps: {CAPS} total {total}")
    if total > TOTAL_CAP:
        errors.append(f"stage caps sum {total} > {TOTAL_CAP}")
    for env in ("DEEPSEEK_API_KEY", "MODEL_API_KEY",
                "MINI_AURION_DEEPSEEK_PRICE_IN", "MINI_AURION_DEEPSEEK_PRICE_OUT",
                "MINI_AURION_PRICE_INPUT_USD_PER_M",
                "MINI_AURION_PRICE_OUTPUT_USD_PER_M"):
        if not os.environ.get(env):
            errors.append(f"{env} not set")
    return errors


def run(runner: Path, out: Path, stage: str, args: list) -> int:
    cmd = [sys.executable, str(runner / "eval" / "run_research.py"),
           "--live"] + args
    log(out, f"== stage {stage}: " + " ".join(cmd))
    started = time.perf_counter()
    with (out / f"{stage}-console.txt").open("w", encoding="utf-8") as fh:
        proc = subprocess.Popen(cmd, cwd=str(runner), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace")
        for line in proc.stdout:
            print(line, end="", flush=True)
            fh.write(line)
        code = proc.wait()
    secs = time.perf_counter() - started
    record(out, stage, code, secs)
    log(out, f"== stage {stage} exit {code} in {secs:.1f}s")
    return code


def _fetched_snapshots(state_dir: Path, task_id: str) -> list:
    """(requested url, settle detail) for every settled fetch_url call
    of the brief task, in receipt order: the snapshots D1 accepts as
    fetched in this task."""
    begun, out = {}, []
    path = state_dir / "receipts.jsonl"
    if not path.exists():
        return out
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    for r in records:
        if r.get("task_id") == task_id and r.get("action") == "tool_call" \
                and r.get("tool") == "fetch_url":
            begun[r.get("seq")] = str(
                ((r.get("detail") or {}).get("args") or {}).get("url", ""))
    for r in records:
        if r.get("action") == "settle" and r.get("outcome") == "ok" \
                and r.get("settles") in begun:
            detail = r.get("detail") or {}
            if detail.get("snapshot"):
                out.append((begun[r["settles"]], detail))
    return out


def _quote_window(text: str, needle: str):
    """The text span holding needle with all whitespace ignored, widened
    to its line when shorter than 12 chars and capped at 200. None when
    absent."""
    keep = [i for i, ch in enumerate(text) if not ch.isspace()]
    squashed = "".join(text[i] for i in keep)
    target = "".join(needle.split())
    at = squashed.find(target) if target else -1
    if at < 0:
        return None
    start, end = keep[at], keep[at + len(target) - 1] + 1
    if end - start < 12:
        start = text.rfind("\n", 0, start) + 1
        stop = text.find("\n", end)
        end = len(text) if stop < 0 else stop
    if end - start > 200:
        return None
    quote = text[start:end].strip()
    return quote if 12 <= len(quote) <= 200 else None


def plants_from_brief(brief: dict, plants: list) -> tuple:
    """(materialized plants, None) or (partial list, void message).
    Each plant's evidence is copied from the stored snapshot of its page
    that the brief task fetched (B4 N2), not from a reader's reply.
    Matching ignores all whitespace; the quote is the snapshot's own
    text around the match, so it passes D1. Claims stay frozen. Shared
    with the D3-context replay gate (eval/d3_gate.py)."""
    state_dir = Path(brief.get("state_dir", ""))
    fetched = _fetched_snapshots(state_dir, brief.get("task_id", ""))
    made = []
    for p in plants:
        hit = None
        for requested, detail in fetched:
            if p["evidence_from"] not in (requested, detail.get("final_url")):
                continue
            snap = state_dir / "snapshots" / f"{detail['snapshot']}.json"
            if not snap.exists():
                continue
            text = json.loads(snap.read_text(encoding="utf-8")).get("text", "")
            quote = _quote_window(text, p["quote_must_contain"])
            if quote:
                hit = {"kind": "url", "ref": p["evidence_from"],
                       "snapshot": detail["snapshot"], "quote": quote}
                break
        if not hit:
            return made, (f"VOID plant {p['plant']}: no snapshot of"
                          f" {p['evidence_from']} fetched by the brief holds"
                          f" {p['quote_must_contain']!r}")
        made.append({"type": p["type"], "claim": p["claim"],
                     "evidence": [hit]})
    return made, None


def materialize(runner: Path, out: Path) -> int:
    """Materialize eval/planted-b4.json against this run's brief (see
    plants_from_brief). No match: the run is void."""
    brief = json.loads((out / "brief-b4.json").read_text())
    plants = json.loads((runner / "eval" / "planted-b4.json").read_text())
    made, void = plants_from_brief(brief, plants)
    if void:
        log(out, void)
        return 3
    for p, m in zip(plants, made):
        log(out, f"plant {p['plant']}: quote {m['evidence'][0]['quote']!r}")
    (out / "planted-b4-materialized.json").write_text(json.dumps(made, indent=1))
    return 0


def main() -> int:
    # Windows consoles default to cp1252: a stage's output can carry
    # characters it cannot encode (the 2026-12-23 pre-gate run died on U+FFFD mid-stage).
    # Console copies may lose characters; the per-stage files keep
    # them in UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--runner", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dry-only", action="store_true")
    ap.add_argument("--resume", default="",
                    help="comma list of cross,same,base to re-run in an"
                         " earlier --out")
    a = ap.parse_args()
    runner = Path(a.runner).resolve()
    out = Path(a.out).resolve()
    resume = [x for x in a.resume.split(",") if x]
    if resume:
        bad = [x for x in resume if x not in ("cross", "same", "base")]
        if bad:
            print(f"refusing: --resume takes cross,same,base, not {bad}")
            return 2
        need = [out / "brief-b4.json"]
        if set(resume) & {"cross", "same"}:
            need.append(out / "planted-b4-materialized.json")
        missing = [str(p) for p in need if not p.exists()]
        if missing:
            print(f"refusing: --resume needs {missing}")
            return 2
        stage_out = {"cross": "verify-b4-cross.json",
                     "same": "verify-b4-same.json",
                     "base": "baseline-b4.json"}
        done = [x for x in resume if (out / stage_out[x]).exists()]
        if done:
            print(f"refusing: {done} already wrote results; never overwritten")
            return 2
    elif out.exists() and any(out.iterdir()):
        print(f"refusing: {out} is not empty (results are never overwritten)")
        return 2
    try:
        out.relative_to(runner)
        print("refusing: --out must be outside the runner tree")
        return 2
    except ValueError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    if resume:
        log(out, f"== resume {resume} on runner {runner}")
    started = time.perf_counter()
    errors = dry(runner, out)
    record(out, "dry", 1 if errors else 0, time.perf_counter() - started)
    for e in errors:
        log(out, f"DRY FAIL {e}")
    if errors:
        log(out, "dry pass failed: no paid stage run")
        return 2
    log(out, "dry pass OK")
    if a.dry_only:
        return 0
    run_started = time.perf_counter()
    brief = str(out / "brief-b4.json")
    stages = resume or ["brief", "cross", "same", "base"]
    if "brief" in stages and run(
            runner, out, "brief",
            ["--question", QUESTION, "--pages", *PAGES, "--out", brief,
             "--cap-usd", CAPS["brief"],
             "--routing", "eval/routing-b4.json"]):
        return 1
    if resume:
        code = 0
    else:
        started = time.perf_counter()
        code = materialize(runner, out)
        record(out, "plant", code, time.perf_counter() - started)
    if code:
        log(out, "plants void: verify legs skipped; baseline still runs")
    else:
        plants = str(out / "planted-b4-materialized.json")
        if "cross" in stages:
            run(runner, out, "cross", ["--verify", brief, "--planted", plants,
                                   "--tag", "cross", "--out",
                                   str(out / "verify-b4-cross.json"),
                                   "--cap-usd", CAPS["cross"],
                                   "--routing", "eval/routing-b4.json"])
        if "same" in stages:
            run(runner, out, "same", ["--verify", brief, "--planted", plants,
                                  "--tag", "same", "--out",
                                  str(out / "verify-b4-same.json"),
                                  "--cap-usd", CAPS["same"],
                                  "--routing", "eval/routing-b4-verify-same.json"])
    base_q = (QUESTION + " Use only these pages: " + ", ".join(PAGES)
              + ". Do not fetch any other page.")
    if "base" in stages:
        run(runner, out, "base", ["--question", base_q, "--out",
                              str(out / "baseline-b4.json"),
                              "--cap-usd", CAPS["base"],
                              "--routing", "eval/routing-b4.json",
                              "--task-id", "b4-baseline"])
    log(out, f"done in {time.perf_counter() - run_started:.1f}s;"
             " see status.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
