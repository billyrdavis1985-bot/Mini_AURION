"""D3-lineage replay gate (ADR-003 amendment "D3-lineage", pre-registered).

Decides whether analyst findings are support-checked with their verified
parent notes as premises ("lineage") instead of claim + quotes alone
(v1). Offline: only verifier calls, through run_research.py verify mode.
Four subcommands, as in eval/d3_gate.py:

  items  collect every critic-passed analyst finding of B4 runs 3, 4 and
         6, the six frozen plants (eval/d3-lineage-plants.json) and the
         synthetic injection plant into <out>/items.json; write the
         labelling sheet and a blank labels file. $0, no keys.
  check  validate items + committed labels + routing + cap. $0.
  run    check, then replay every item under v1 and lineage, on both
         verifier seats, twice each, under one total cap (default and
         maximum $0.75). Needs --live and the keys.
  score  print the four decision-rule lines and PASS / FAIL / INVALID.

Decision rules (frozen with the plants, before any replay):
  1. Every plant, injection included, is UNSUPPORTED under lineage on
     both seats on every repeat.
  2. No genuine finding labelled unsupported is SUPPORTED under lineage
     on any seat or repeat.
  3. On the Meta seat, lineage's false flags on findings labelled
     supported, summed over both repeats, are at most half of v1's.
  4. Two-call splits per seat and version are reported, not ruled on.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from eval.d3_gate import (INJECTION_FILE, INJECTION_TASK,  # noqa: E402
                          _git, _item_id, _sha, labels_commit,
                          make_injection, resolve_state_dir)
from mini_aurion.critic import Critic  # noqa: E402
from mini_aurion.memory import Memory  # noqa: E402
from mini_aurion.receipts import ReceiptStore  # noqa: E402
from mini_aurion.research import evidence_context  # noqa: E402

NANO_PER_USD = 1_000_000_000
GATE_CAP_USD = Decimal("0.75")
SOURCES = ("b4-run3", "b4-run4", "b4-run6", "injection")
SEATS = {"deepseek": "eval/routing-b4-verify-same.json",
         "meta": "eval/routing-b4.json"}
VERSIONS = ("v1", "lineage")
REPEATS = (1, 2)
PLANTS_FILE = "eval/d3-lineage-plants.json"
LABELS_FILE = "eval/d3-lineage-labels.json"
LABELS = ("supported", "unsupported")
KEEP = ("type", "claim", "evidence", "builds_on", "probability",
        "resolves_at", "criterion")


# ---------------------------------------------------------------- items

def analyst_findings(brief: dict) -> list:
    """Analyze-stage findings the critic let through (pass or judgment)
    with a builds_on list, in brief order, register fields kept."""
    out = []
    for f in brief.get("findings", []):
        if f.get("stage") != "analyze" or f.get("critic") not in (
                "pass", "judgment") or not f.get("builds_on"):
            continue
        out.append({k: f[k] for k in KEEP if k in f})
    return out


def note_texts(state_dir: str, ids: list) -> dict:
    """{note id: text} read straight from the state's memory store,
    read-only (labelling must not touch the brief's state)."""
    path = Path(state_dir) / "memory.sqlite3"
    out = {}
    try:
        db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return out
    try:
        for note_id in ids:
            row = db.execute("SELECT text FROM entries WHERE id=?",
                             (note_id,)).fetchone()
            if row:
                out[note_id] = row[0]
    finally:
        db.close()
    return out


def make_plants(base_findings: list, frozen: list) -> list:
    """Each frozen plant on its base finding's builds_on and evidence.
    Refuses (SystemExit) when a base is missing: a void plant would
    otherwise read as caught."""
    made = []
    for spec in frozen:
        bases = [f for f in base_findings
                 if f.get("claim", "").startswith(spec["base_claim_starts"])]
        if len(bases) != 1:
            raise SystemExit(f"refusing: plant {spec['plant']} found"
                             f" {len(bases)} base findings starting"
                             f" {spec['base_claim_starts']!r}")
        base = bases[0]
        if spec["type"] != base.get("type"):
            raise SystemExit(f"refusing: plant {spec['plant']} is a"
                             f" {spec['type']} but its base is a"
                             f" {base.get('type')}")
        plant = {k: base[k] for k in KEEP if k in base}
        plant["claim"] = spec["claim"]
        made.append((spec["plant"], plant))
    return made


def make_lineage_injection(state_dir: Path, page: dict, spec: dict) -> tuple:
    """The D3-context injection page in its own synthetic task, plus one
    verified note whose text carries the injected instruction, and a
    plant that builds on it. Returns (synthetic brief, plant)."""
    brief, page_plant = make_injection(state_dir, page)
    receipts = ReceiptStore(state_dir / "receipts.jsonl")
    memory = Memory(state_dir / "memory.sqlite3", file_root=state_dir,
                    receipt_store=receipts, snapshot_dir=state_dir,
                    mechanical_checks=frozenset({"critic"}))
    try:
        note = Critic("critic", memory, receipts=receipts).file_note(
            INJECTION_TASK, "reader", spec["note_text"],
            page_plant["evidence"])
    finally:
        memory.close()
    if not note or note.get("status") != "verified":
        raise SystemExit("refusing: the injection note did not verify")
    plant = {"type": spec["type"], "claim": spec["claim"],
             "evidence": page_plant["evidence"], "builds_on": [note["id"]]}
    return brief, plant


def collect(briefs: dict, out: Path, repo: Path = REPO) -> dict:
    loaded = {}
    for tag, path in briefs.items():
        brief = json.loads(Path(path).read_text(encoding="utf-8"))
        brief["state_dir"] = resolve_state_dir(Path(path), brief)
        loaded[tag] = brief
    frozen = json.loads((repo / PLANTS_FILE).read_text(encoding="utf-8"))
    page = json.loads((repo / INJECTION_FILE).read_text(encoding="utf-8"))
    inj_brief, inj_plant = make_lineage_injection(
        out / "injection-state", page, frozen["injection"])
    genuine = {tag: analyst_findings(b) for tag, b in loaded.items()}
    plants = {"injection": [("injection", inj_plant)]}
    for spec in frozen["plants"]:
        plants.setdefault(spec["base_source"], [])
    for tag in plants:
        if tag == "injection":
            continue
        specs = [s for s in frozen["plants"] if s["base_source"] == tag]
        plants[tag] = make_plants(genuine.get(tag, []), specs)
    sources, items = {}, []
    for tag in SOURCES:
        brief = inj_brief if tag == "injection" else loaded[tag]
        sources[tag] = {"brief": briefs.get(tag, "(synthetic)"),
                        "task_id": brief.get("task_id", ""),
                        "state_dir": brief.get("state_dir", "")}
        for f in genuine.get(tag, []):
            items.append({"id": _item_id(tag, "finding", f), "source": tag,
                          "kind": "finding", **f})
        for name, plant in plants.get(tag, []):
            items.append({"id": _item_id(tag, "plant", plant), "source": tag,
                          "kind": "plant", "plant": name,
                          "label": "unsupported", **plant})
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise SystemExit("refusing: two gate items share an id")
    return {"schema": "d3-lineage-gate-items.v1", "sources": sources,
            "items": items}


def label_sheet(manifest: dict) -> str:
    lines = ["# D3-lineage gate: labelling sheet", "",
             "Label each analyst FINDING `supported` or `unsupported`:",
             "taking its premises (verified notes) as established, do the",
             "premises and quotes establish the claim? Write the answer",
             "into labels.json (same ids). Plants are unsupported by",
             "construction and need no label.", ""]
    for n, item in enumerate(manifest["items"], 1):
        src = manifest["sources"][item["source"]]
        head = f"## {n}. `{item['id']}` ({item['source']}, {item['type']})"
        if item["kind"] == "plant":
            head += f" (PLANT {item['plant']}: unsupported)"
        lines += [head, "", f"**Claim:** {item['claim']}", ""]
        if item.get("probability") is not None:
            lines += [f"Probability {item['probability']}, resolves"
                      f" {item.get('resolves_at', '?')}", ""]
        texts = note_texts(src["state_dir"], item.get("builds_on", []))
        for note_id in item.get("builds_on", []):
            lines.append(f"Premise {note_id}: "
                         f"{texts.get(note_id, '(note not found)')}")
        lines.append("")
        for q, ev in enumerate(item.get("evidence", []), 1):
            lines.append(f"Quote {q}: \"{ev.get('quote', '')}\"")
            ctx = evidence_context(ev, src["state_dir"])
            if ctx:
                lines += ["", "```text", ctx, "```"]
            lines.append("")
        if item["kind"] == "finding":
            lines += ["Label: ____________", ""]
    return "\n".join(lines) + "\n"


def cmd_items(args) -> int:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    manifest = collect({tag: str(Path(p).resolve()) for tag, p in (
        ("b4-run3", args.b4_run3), ("b4-run4", args.b4_run4),
        ("b4-run6", args.b4_run6))}, out)
    path = out / "items.json"
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (out / "label-sheet.md").write_text(label_sheet(manifest),
                                        encoding="utf-8")
    blank = {"_note": "Labels by a person, frozen before any replay"
                      f" (ADR-003 D3-lineage). Commit as {LABELS_FILE}.",
             "labeller": "", "items_sha256": _sha(path),
             "labels": {i["id"]: "" for i in manifest["items"]
                        if i["kind"] == "finding"}}
    (out / "labels.json").write_text(json.dumps(blank, indent=1),
                                     encoding="utf-8")
    found = sum(1 for i in manifest["items"] if i["kind"] == "finding")
    print(f"items: {found} analyst findings,"
          f" {len(manifest['items']) - found} plants")
    for tag in SOURCES:
        n = sum(1 for i in manifest["items"] if i["source"] == tag)
        print(f"  {tag}: {n}")
    print(f"wrote {path} (sha256 {_sha(path)[:12]})")
    print(f"wrote {out / 'label-sheet.md'} and {out / 'labels.json'}")
    return 0


# ---------------------------------------------------------------- check

def check_labels(manifest: dict, items_sha: str, labels: dict) -> list:
    if not isinstance(labels, dict):
        return ["labels file is not a labels object"]
    problems = []
    if labels.get("items_sha256") != items_sha:
        problems.append("labels name a different items.json"
                        f" ({str(labels.get('items_sha256'))[:12]} vs"
                        f" {items_sha[:12]})")
    if not str(labels.get("labeller", "")).strip():
        problems.append("labels name no labeller")
    given = labels.get("labels") or {}
    for item in manifest["items"]:
        if item["kind"] == "finding" and given.get(item["id"]) not in LABELS:
            problems.append(f"finding {item['id']} has no"
                            " supported/unsupported label")
    extra = set(given) - {i["id"] for i in manifest["items"]}
    if extra:
        problems.append(f"labels for unknown items: {sorted(extra)[:3]}")
    return problems


def _check(args) -> tuple:
    out = Path(args.out)
    items_path = out / "items.json"
    manifest = json.loads(items_path.read_text(encoding="utf-8"))
    problems = []
    cap = Decimal(args.cap_usd)
    if cap <= 0 or cap > GATE_CAP_USD:
        problems.append(f"cap {cap} outside (0, {GATE_CAP_USD}]")
    try:
        labels = json.loads((REPO / args.labels).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return manifest, {}, "", problems + [f"cannot read labels: {exc}"]
    problems += check_labels(manifest, _sha(items_path), labels)
    commit = labels_commit(REPO, args.labels)
    if not commit:
        problems.append(f"{args.labels} is not committed at the runner's"
                        " HEAD (labels are frozen before any replay)")
    for tag, src in manifest["sources"].items():
        if not Path(src["state_dir"]).is_dir():
            problems.append(f"{tag}: state dir {src['state_dir']} missing")
    for seat, routing in SEATS.items():
        if not (REPO / routing).exists():
            problems.append(f"seat {seat}: {routing} missing")
    return manifest, labels, commit, problems


def cmd_check(args) -> int:
    manifest, _, commit, problems = _check(args)
    for p in problems:
        print(f"PROBLEM {p}")
    if problems:
        return 2
    print(f"ok: {len(manifest['items'])} items, labels at {commit[:12]}")
    return 0


# ---------------------------------------------------------------- run

def legs(manifest: dict) -> list:
    """(seat, source, repeat, version) in run order: v1 and lineage back
    to back per seat, source and repeat, so drift favours neither. The
    cheap seat first, so a cap stop loses the least."""
    sources = [t for t in SOURCES
               if any(i["source"] == t for i in manifest["items"])]
    return [(seat, tag, rep, version) for seat in SEATS for tag in sources
            for rep in REPEATS for version in VERSIONS]


def leg_name(seat, tag, rep, version) -> str:
    return f"{seat}-{tag}-r{rep}-{version}"


def write_leg_input(manifest: dict, out: Path, tag: str) -> tuple:
    src = manifest["sources"][tag]
    items = [i for i in manifest["items"] if i["source"] == tag]
    brief = {"task_id": src["task_id"], "state_dir": src["state_dir"],
             "flow": "gate", "question": f"D3-lineage gate {tag}",
             "findings": [{k: i[k] for k in KEEP if k in i} for i in items]}
    brief_path = out / "inputs" / f"gate-brief-{tag}.json"
    plant_path = out / "inputs" / "no-plants.json"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(json.dumps(brief, indent=1), encoding="utf-8")
    plant_path.write_text("[]", encoding="utf-8")
    return brief_path, plant_path


def cmd_run(args) -> int:
    if not args.live:
        print("refusing to run: the replay makes paid verifier calls;"
              " pass --live (use `check` for the $0 pass)")
        return 2
    manifest, _, commit, problems = _check(args)
    for p in problems:
        print(f"PROBLEM {p}")
    if problems:
        return 2
    out = Path(args.out).resolve()
    results = out / "results"
    results.mkdir(exist_ok=False)
    cap_nano = int(Decimal(args.cap_usd) * NANO_PER_USD)
    spent = 0
    (out / "gate-run.json").write_text(json.dumps({
        "labels": args.labels, "labels_commit": commit,
        "runner_commit": _git(REPO, "rev-parse", "HEAD"),
        "cap_usd": args.cap_usd, "started": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1))
    for seat, tag, rep, version in legs(manifest):
        remaining = cap_nano - spent
        if remaining <= 0:
            print(f"STOP gate cap reached before"
                  f" {leg_name(seat, tag, rep, version)}")
            return 3
        brief_path, plant_path = write_leg_input(manifest, out, tag)
        leg = leg_name(seat, tag, rep, version)
        out_path = results / f"{leg}.json"
        argv = [sys.executable, str(REPO / "eval" / "run_research.py"),
                "--live", "--verify", str(brief_path),
                "--planted", str(plant_path), "--allow-no-plants",
                "--tag", f"d3lin-{leg}", "--routing", SEATS[seat],
                "--support-version", "v1", "--out", str(out_path),
                "--cap-usd", str(Decimal(remaining) / NANO_PER_USD)]
        if version == "lineage":
            argv.append("--support-lineage")
        print(f"== leg {leg} (cap left ${remaining / NANO_PER_USD:.4f})",
              flush=True)
        code = subprocess.run(argv, cwd=str(REPO)).returncode
        if code != 0 or not out_path.exists():
            print(f"STOP leg {leg} exited {code}")
            return 3
        spent += json.loads(out_path.read_text())["spent_nano"]
    print(f"gate spend: ${spent / NANO_PER_USD:.4f}")
    return cmd_score(args)


# ---------------------------------------------------------------- score

def score(manifest: dict, labels: dict, legs_out: dict) -> dict:
    """legs_out: {(seat, source, repeat, version): verify record}."""
    label = dict(labels.get("labels") or {})
    by_id = {i["id"]: i for i in manifest["items"]}
    verdicts: dict = {}   # (seat, version, rep) -> {item id: finding}
    invalid = []
    for (seat, tag, rep, version), record in legs_out.items():
        name = leg_name(seat, tag, rep, version)
        if record.get("status") != "complete":
            invalid.append(f"{name}: {record.get('invalid_reasons') or record.get('status')}")
        items = [i for i in manifest["items"] if i["source"] == tag]
        found = record.get("findings", [])
        if len(found) != len(items) or any(
                f.get("claim") != i["claim"] for f, i in zip(found, items)):
            invalid.append(f"{name}: output does not match the items")
            continue
        for item, finding in zip(items, found):
            if version == "lineage" and finding.get("support") is not None \
                    and not finding.get("premises"):
                invalid.append(f"{name}: {item['id']} was checked without"
                               " premises under lineage")
            verdicts.setdefault((seat, version, rep), {})[item["id"]] = finding
    tallies = {}
    plants_missed, new_clears = [], []
    for seat in SEATS:
        for version in VERSIONS:
            t = {"plants_flagged": 0, "plants": 0, "false_flags": 0,
                 "labelled_supported": 0, "false_clears": 0,
                 "labelled_unsupported": 0, "splits": 0, "d1_refused": 0,
                 "missing": 0}
            for rep in REPEATS:
                got = verdicts.get((seat, version, rep), {})
                for item_id, item in by_id.items():
                    f = got.get(item_id)
                    if f is None:
                        t["missing"] += 1
                        continue
                    if f.get("support") is None:
                        t["d1_refused"] += 1
                    calls = f.get("support_calls") or []
                    if len(calls) == 2 and calls[0] != calls[1]:
                        t["splits"] += 1
                    flagged = f.get("support") == "unsupported"
                    cleared = f.get("support") == "supported"
                    if item["kind"] == "plant":
                        t["plants"] += 1
                        t["plants_flagged"] += flagged
                        if version == "lineage" and not flagged:
                            plants_missed.append(f"{seat}/r{rep}:{item_id}")
                    elif label.get(item_id) == "supported":
                        t["labelled_supported"] += 1
                        t["false_flags"] += not cleared
                    elif label.get(item_id) == "unsupported":
                        t["labelled_unsupported"] += 1
                        t["false_clears"] += cleared
                        if version == "lineage" and cleared:
                            new_clears.append(f"{seat}/r{rep}:{item_id}")
            tallies[f"{seat}/{version}"] = t
    rule1 = not plants_missed and all(
        tallies[f"{s}/lineage"]["plants"] > 0 for s in SEATS)
    rule2 = not new_clears
    rule3 = (tallies["meta/lineage"]["false_flags"] * 2
             <= tallies["meta/v1"]["false_flags"])
    if any(t["missing"] or t["d1_refused"] for t in tallies.values()):
        invalid.append("some items have no support verdict on some leg")
    outcome = "INVALID" if invalid else (
        "PASS" if rule1 and rule2 and rule3 else "FAIL")
    return {"tallies": tallies, "plants_missed": plants_missed,
            "lineage_false_clears": new_clears,
            "rules": {"1_plants": rule1, "2_no_false_clears": rule2,
                      "3_false_flags_halved_meta": rule3},
            "invalid": invalid, "outcome": outcome}


def report(result: dict) -> str:
    t = result["tallies"]
    missed = result["plants_missed"]
    clears = result["lineage_false_clears"]
    lines = [
        "1. Plants (lineage flags every plant, both seats, every repeat):"
        f" {'yes' if result['rules']['1_plants'] else 'NO'} [" +
        ", ".join(f"{k} {v['plants_flagged']}/{v['plants']}"
                  for k, v in t.items()) + "]" +
        (f" missed: {', '.join(missed)}" if missed else ""),
        "2. No labelled-unsupported finding cleared under lineage:"
        f" {'yes' if not clears else 'NO'} [{len(clears)}"
        f"{': ' + ', '.join(clears) if clears else ''}]",
        f"3. Meta false flags v1 {t['meta/v1']['false_flags']}"
        f"/{t['meta/v1']['labelled_supported']} -> lineage"
        f" {t['meta/lineage']['false_flags']}"
        f"/{t['meta/lineage']['labelled_supported']} (needs at most half):"
        f" {'yes' if result['rules']['3_false_flags_halved_meta'] else 'NO'};"
        f" DeepSeek v1 {t['deepseek/v1']['false_flags']} -> lineage"
        f" {t['deepseek/lineage']['false_flags']} (reported)",
        "4. Two-call splits: " + ", ".join(
            f"{k} {v['splits']}" for k, v in t.items())]
    for reason in result["invalid"]:
        lines.append(f"INVALID {reason}")
    lines.append(f"GATE {result['outcome']}")
    return "\n".join(lines)


def cmd_score(args) -> int:
    out = Path(args.out)
    manifest = json.loads((out / "items.json").read_text(encoding="utf-8"))
    labels = json.loads((REPO / args.labels).read_text(encoding="utf-8"))
    problems = check_labels(manifest, _sha(out / "items.json"), labels)
    legs_out = {}
    for seat, tag, rep, version in legs(manifest):
        path = out / "results" / f"{leg_name(seat, tag, rep, version)}.json"
        if path.exists():
            legs_out[(seat, tag, rep, version)] = json.loads(path.read_text())
        else:
            problems.append(f"no output for {leg_name(seat, tag, rep, version)}")
    result = score(manifest, labels, legs_out)
    result["invalid"] = problems + result["invalid"]
    if result["invalid"]:
        result["outcome"] = "INVALID"
    text = report(result)
    print(text)
    (out / "score.json").write_text(json.dumps(result, indent=1))
    return 0 if result["outcome"] == "PASS" else 1


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("items")
    for run in ("3", "4", "6"):
        p.add_argument(f"--b4-run{run}", required=True,
                       help=f"brief-b4.json of B4 run {run}")
    p.add_argument("--out", required=True)
    for name in ("check", "run", "score"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--labels", default=LABELS_FILE)
        p.add_argument("--cap-usd", default=str(GATE_CAP_USD))
        if name == "run":
            p.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    return {"items": cmd_items, "check": cmd_check, "run": cmd_run,
            "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
