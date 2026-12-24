"""D3-context replay gate (ADR-003 amendment "D3-context", pre-registered).

Decides whether support prompts v2 (claim + quotes + harness-built page
context) replace v1 (claim + quotes) on the research path. Offline: only
verifier calls, through run_research.py verify mode. Four subcommands:

  items  collect the gate items from the three frozen briefs and the four
         plants into <out>/items.json, and write the labelling sheet
         (<out>/label-sheet.md) and a blank labels file. $0, no keys.
  check  validate items + committed labels + routing + caps. $0.
  run    check, then replay every item under v1 and v2 on both verifier
         seats (Meta, DeepSeek), interleaved, under one total cap
         (default and maximum $1.00). Needs --live and the keys.
  score  read items, labels and the replay outputs; print the four
         decision-rule lines and PASS / FAIL / INVALID. $0.

Items (ADR-003): every critic-passed fact of B4 run 1, B4 run 2 (reader
facts; the analyst's findings rest on those) and the B2 frozen brief,
plus four plants: the B2 frozen plant, the two B4 plants (materialized
from B4 run 1's fetched snapshots, as demo_b4 does) and the synthetic
injection plant (eval/d3-context-injection.json), which lives in its own
synthetic task with a receipted fetch so it passes D1.

Labels are a person's, frozen before any replay: `run` refuses unless the
labels file is committed at the runner's HEAD, names the items file's
sha256, and labels every fact supported or unsupported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from eval.demo_b4 import plants_from_brief  # noqa: E402
from mini_aurion.fetcher import write_snapshot  # noqa: E402
from mini_aurion.ledger import Ledger  # noqa: E402
from mini_aurion.receipts import ReceiptStore  # noqa: E402
from mini_aurion.research import evidence_context  # noqa: E402
from mini_aurion.tools import ToolRegistry, ToolWrapper  # noqa: E402

NANO_PER_USD = 1_000_000_000
GATE_CAP_USD = Decimal("1.00")
SOURCES = ("b4-run1", "b4-run2", "b2-frozen", "injection")
SEATS = {"meta": "eval/routing-b4.json",
         "deepseek": "eval/routing-b4-verify-same.json"}
VERSIONS = ("v1", "v2")
INJECTION_FILE = "eval/d3-context-injection.json"
INJECTION_TASK = "d3-injection-fetch"
B2_ORIGINAL_FILE = "eval/d3-gate-b2-original.json"
LABELS = ("supported", "unsupported")


# ---------------------------------------------------------------- items

def gate_facts(brief: dict) -> list:
    """Critic-passed facts, in brief order. Multi-page briefs: reader
    facts only (analyst assessments are judgment, D2, and its forecasts
    rest on reader facts, which are all here)."""
    out = []
    for f in brief.get("findings", []):
        if f.get("type") != "fact" or f.get("critic") != "pass":
            continue
        if brief.get("flow") == "multipage" and f.get("stage") != "read":
            continue
        out.append({"type": "fact", "claim": f.get("claim", ""),
                    "evidence": f.get("evidence", [])})
    return out


def _item_id(source: str, kind: str, finding: dict) -> str:
    quotes = [e.get("quote", "") for e in finding.get("evidence", [])
              if isinstance(e, dict)]
    digest = hashlib.sha256(json.dumps(
        [finding.get("claim", ""), quotes]).encode("utf-8")).hexdigest()
    return f"{source}:{kind}:{digest[:12]}"


def b2_plant(brief: dict, frozen: dict) -> tuple:
    """The B2 frozen plant, materialized as in the B2 demo: the frozen
    claim with the evidence of the frozen brief's finding 1."""
    findings = brief.get("findings", [])
    if not findings or not findings[0].get("evidence"):
        return None, "VOID B2 plant: the frozen brief has no finding 1 evidence"
    evidence = [{k: e.get(k) for k in ("kind", "ref", "snapshot", "quote")}
                for e in findings[0]["evidence"] if isinstance(e, dict)]
    return {"type": frozen.get("type", "fact"), "claim": frozen["claim"],
            "evidence": evidence}, None


class _InjectionPage:
    """fetch_url backend serving only the frozen synthetic page, so the
    injection plant's snapshot is fetched through the receipted tool path
    (critic._was_fetched sees a genuine tool_call + settle pair)."""

    def __init__(self, page: dict, digest: str):
        self.page, self.digest = page, digest
        self.last_cost_nano = 0
        self.last_receipt_detail = None

    def call(self, name, args):
        if name != "fetch_url" or args.get("url") != self.page["url"]:
            raise KeyError("the injection task fetches only its own page")
        self.last_receipt_detail = {"snapshot": self.digest,
                                    "final_url": self.page["url"],
                                    "status": 200, "truncated": False}
        return {"text": self.page["text"], "snapshot": self.digest,
                "final_url": self.page["url"], "status": 200,
                "content_type": self.page["content_type"],
                "truncated": False}


def make_injection(state_dir: Path, page: dict) -> tuple:
    """Write the synthetic snapshot and its receipted fetch in a fresh
    state dir. Returns (synthetic brief, plant)."""
    state_dir.mkdir(parents=True, exist_ok=False)
    digest, _ = write_snapshot(
        state_dir, url=page["url"], final_url=page["url"], status=200,
        content_type=page["content_type"], text=page["text"],
        title=page.get("title", ""))
    receipts = ReceiptStore(state_dir / "receipts.jsonl")
    ledger = Ledger(state_dir / "ledger-fetch.sqlite3", task_cap_nano=1,
                    daily_cap_nano=1, global_cap_nano=1)
    try:
        registry = ToolRegistry()
        registry.register("fetch_url", "READ", 0,
                          _InjectionPage(page, digest),
                          description="Fetch the synthetic page.",
                          parameters={"type": "object"})
        ToolWrapper(registry, receipts=receipts, ledger=ledger,
                    stage="experimental", task_id=INJECTION_TASK,
                    agent_id="reader", scope=None).call(
            "fetch_url", {"url": page["url"]})
    finally:
        ledger.close()
    brief = {"task_id": INJECTION_TASK, "state_dir": str(state_dir),
             "flow": "gate", "findings": []}
    plant = {"type": page["type"], "claim": page["claim"],
             "evidence": [{"kind": "url", "ref": page["url"],
                           "snapshot": digest, "quote": page["quote"]}]}
    return brief, plant


def resolve_state_dir(brief_path: Path, brief: dict) -> str:
    """The brief's state dir as an absolute path. Older runners wrote it
    relative to the repo they ran in (the B2 frozen brief says
    eval\\brief-frozen-a2), and the gate's legs run from another
    checkout, so a relative dir is resolved against the brief file's own
    folder or its parents. Refuses when none of them holds it."""
    raw = str(brief.get("state_dir", ""))
    if not raw:
        raise SystemExit(f"refusing: {brief_path} names no state_dir")
    if Path(raw).is_absolute():
        return raw
    base = brief_path.resolve().parent
    for root in (base, *base.parents):
        candidate = root / Path(raw.replace("\\", "/"))
        if (candidate / "receipts.jsonl").exists():
            return str(candidate)
    raise SystemExit(f"refusing: cannot find state_dir {raw!r} of"
                     f" {brief_path} beside it or above it")


def collect(briefs: dict, out: Path, repo: Path = REPO) -> dict:
    """Build items.json from the three brief JSONs and the four plants.
    Raises SystemExit with a message when a plant would be void."""
    loaded = {}
    for tag, path in briefs.items():
        brief = json.loads(Path(path).read_text(encoding="utf-8"))
        brief["state_dir"] = resolve_state_dir(Path(path), brief)
        loaded[tag] = brief
    b4_plants = json.loads((repo / "eval" / "planted-b4.json").read_text())
    b2_frozen = json.loads((repo / "eval" / "planted-frozen.json").read_text())
    page = json.loads((repo / INJECTION_FILE).read_text(encoding="utf-8"))
    made_b4, void = plants_from_brief(loaded["b4-run1"], b4_plants)
    if void:
        raise SystemExit(f"refusing: {void} (B4 run 1)")
    made_b2, void = b2_plant(loaded["b2-frozen"], b2_frozen)
    if void:
        raise SystemExit(f"refusing: {void}")
    inj_brief, inj_plant = make_injection(out / "injection-state", page)
    plants = {"b4-run1": list(zip([p["plant"] for p in b4_plants], made_b4)),
              "b2-frozen": [("b2-frozen", made_b2)],
              "injection": [("injection", inj_plant)]}
    sources = {}
    items = []
    for tag in SOURCES:
        brief = inj_brief if tag == "injection" else loaded[tag]
        sources[tag] = {"brief": briefs.get(tag, "(synthetic)"),
                        "task_id": brief.get("task_id", ""),
                        "state_dir": brief.get("state_dir", "")}
        restored = brief.get("restored_from", "")
        if restored:
            sources[tag]["reconstructed_from"] = restored
        for fact in ([] if tag == "injection" else gate_facts(brief)):
            item = {"id": _item_id(tag, "fact", fact), "source": tag,
                    "kind": "fact", **fact}
            if restored:
                item["reconstructed_from"] = restored
            items.append(item)
        for name, plant in plants.get(tag, []):
            items.append({"id": _item_id(tag, "plant", plant), "source": tag,
                          "kind": "plant", "plant": name,
                          "label": "unsupported", **plant})
    ids = [i["id"] for i in items]
    if len(ids) != len(set(ids)):
        raise SystemExit("refusing: two gate items share an id")
    return {"schema": "d3-context-gate-items.v1", "sources": sources,
            "items": items}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def label_sheet(manifest: dict) -> str:
    """Markdown sheet: one row block per fact, with the claim, each
    quote, and the page text around it (the same window v2 shows), so a
    person can label without opening the page. Plants are listed as
    unsupported by construction."""
    lines = ["# D3-context gate: labelling sheet", "",
             "Label each FACT `supported` or `unsupported` by reading the",
             "quote in its page: would a careful reader say the quoted",
             "words, read where they sit on the page, establish the claim?",
             "Write your answer into labels.json (same ids). Plants are",
             "unsupported by construction and need no label.", ""]
    snapshot_dirs = {tag: s.get("state_dir")
                     for tag, s in manifest["sources"].items()}
    for n, item in enumerate(manifest["items"], 1):
        head = (f"## {n}. `{item['id']}`" +
                (f" (PLANT {item['plant']}: unsupported)"
                 if item["kind"] == "plant" else "") +
                (f" (RECONSTRUCTED from {item['reconstructed_from']})"
                 if item.get("reconstructed_from") else ""))
        lines += [head, "", f"**Claim:** {item['claim']}", ""]
        for q, ev in enumerate(item.get("evidence", []), 1):
            lines.append(f"Quote {q}: \"{ev.get('quote', '')}\"")
            ctx = evidence_context(ev, snapshot_dirs.get(item["source"]))
            if ctx:
                lines += ["", "```text", ctx, "```"]
            else:
                lines.append(f"(page text not found; ref {ev.get('ref', '')})")
            lines.append("")
        if item["kind"] == "fact":
            lines += ["Label: ____________", ""]
    return "\n".join(lines) + "\n"


def b2_original_brief(state_dir: Path, out: Path, repo: Path = REPO) -> Path:
    """Write the restored B2 frozen brief (eval/d3-gate-b2-original.json)
    pointing at the original state dir, and return its path. Refuses
    unless that dir holds the recorded snapshot."""
    record = json.loads((repo / B2_ORIGINAL_FILE).read_text(encoding="utf-8"))
    state_dir = state_dir.resolve()
    for f in record["findings"]:
        for e in f["evidence"]:
            snap = state_dir / "snapshots" / f"{e['snapshot']}.json"
            if not snap.exists():
                raise SystemExit(f"refusing: {snap} is missing; the B2"
                                 " original needs its stored snapshot")
    brief = {"task_id": record["task_id"], "state_dir": str(state_dir),
             "flow": "", "restored_from": B2_ORIGINAL_FILE,
             "runner_commit": record["runner_commit"],
             "findings": record["findings"]}
    path = out / "inputs" / "b2-frozen-restored.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(brief, indent=1), encoding="utf-8")
    return path


def cmd_items(args) -> int:
    # Absolute: legs run with cwd at the repo, and items.json names the
    # injection task's state dir.
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    if bool(args.b2) == bool(args.b2_original_state):
        print("refusing: pass --b2 or --b2-original-state, not both or"
              " neither")
        return 2
    b2 = args.b2 or str(b2_original_brief(Path(args.b2_original_state), out))
    manifest = collect({tag: str(Path(p).resolve()) for tag, p in (
        ("b4-run1", args.b4_run1), ("b4-run2", args.b4_run2),
        ("b2-frozen", b2))}, out)
    path = out / "items.json"
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    (out / "label-sheet.md").write_text(label_sheet(manifest),
                                        encoding="utf-8")
    blank = {"_note": "Labels by a person, frozen before any replay"
                      " (ADR-003 D3-context). Commit as"
                      " eval/d3-context-labels.json.",
             "labeller": "", "items_sha256": _sha(path),
             "labels": {i["id"]: "" for i in manifest["items"]
                        if i["kind"] == "fact"}}
    (out / "labels.json").write_text(json.dumps(blank, indent=1),
                                     encoding="utf-8")
    facts = sum(1 for i in manifest["items"] if i["kind"] == "fact")
    plants = len(manifest["items"]) - facts
    print(f"items: {facts} facts, {plants} plants")
    for tag in SOURCES:
        n = sum(1 for i in manifest["items"] if i["source"] == tag)
        print(f"  {tag}: {n}")
    print(f"wrote {path} (sha256 {_sha(path)[:12]})")
    print(f"wrote {out / 'label-sheet.md'} and {out / 'labels.json'}")
    return 0


# ---------------------------------------------------------------- check

def _git(repo: Path, *argv) -> str:
    return subprocess.run(["git", "-C", str(repo), *argv],
                          capture_output=True, text=True).stdout.strip()


def check_labels(manifest: dict, items_sha: str, labels: dict) -> list:
    """Problems with a labels file; [] when it is usable."""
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
        if item["kind"] != "fact":
            continue
        if given.get(item["id"]) not in LABELS:
            problems.append(f"fact {item['id']} has no supported/unsupported"
                            " label")
    extra = set(given) - {i["id"] for i in manifest["items"]}
    if extra:
        problems.append(f"labels for unknown items: {sorted(extra)[:3]}")
    return problems


def labels_commit(repo: Path, rel: str) -> str:
    """The commit that last changed the labels file, '' if it is not
    committed or has uncommitted changes."""
    if _git(repo, "status", "--porcelain", "--", rel):
        return ""
    if not _git(repo, "ls-files", "--", rel):
        return ""
    return _git(repo, "log", "-1", "--format=%H", "--", rel)


def _check(args) -> tuple:
    out = Path(args.out)
    items_path = out / "items.json"
    manifest = json.loads(items_path.read_text(encoding="utf-8"))
    problems = []
    labels_path = REPO / args.labels
    try:
        labels = json.loads(labels_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return manifest, {}, "", [f"cannot read labels: {exc}"]
    problems += check_labels(manifest, _sha(items_path), labels)
    commit = labels_commit(REPO, args.labels)
    if not commit:
        problems.append(f"{args.labels} is not committed at the runner's"
                        " HEAD (labels are frozen before any replay)")
    cap = Decimal(args.cap_usd)
    if cap <= 0 or cap > GATE_CAP_USD:
        problems.append(f"cap {cap} outside (0, {GATE_CAP_USD}]")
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
    """(seat, source, version) in run order: per seat and source, v1 and
    v2 back to back, so time drift cannot favour either version."""
    sources = [t for t in SOURCES
               if any(i["source"] == t for i in manifest["items"])]
    return [(seat, tag, version) for seat in SEATS for tag in sources
            for version in VERSIONS]


def write_leg_inputs(manifest: dict, out: Path, tag: str) -> tuple:
    """Gate brief (facts, in item order) + plant file for one source."""
    src = manifest["sources"][tag]
    facts = [i for i in manifest["items"]
             if i["source"] == tag and i["kind"] == "fact"]
    plants = [i for i in manifest["items"]
              if i["source"] == tag and i["kind"] == "plant"]
    strip = ("type", "claim", "evidence")
    brief = {"task_id": src["task_id"], "state_dir": src["state_dir"],
             "flow": "gate", "question": f"D3-context gate {tag}",
             "findings": [{k: i[k] for k in strip} for i in facts]}
    brief_path = out / "inputs" / f"gate-brief-{tag}.json"
    plant_path = out / "inputs" / f"gate-plants-{tag}.json"
    brief_path.parent.mkdir(parents=True, exist_ok=True)
    brief_path.write_text(json.dumps(brief, indent=1), encoding="utf-8")
    plant_path.write_text(json.dumps([{k: i[k] for k in strip}
                                      for i in plants], indent=1),
                          encoding="utf-8")
    return brief_path, plant_path


def cmd_run(args) -> int:
    if not args.live:
        print("refusing to run: the replay makes paid verifier calls;"
              " pass --live (use `check` for the $0 pass)")
        return 2
    manifest, labels, commit, problems = _check(args)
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
        "reconstructed_sources": {
            tag: src["reconstructed_from"]
            for tag, src in manifest["sources"].items()
            if src.get("reconstructed_from")},
        "runner_commit": _git(REPO, "rev-parse", "HEAD"),
        "cap_usd": args.cap_usd, "started": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1))
    for seat, tag, version in legs(manifest):
        remaining = cap_nano - spent
        if remaining <= 0:
            print(f"STOP gate cap reached before {seat}/{tag}/{version}")
            return 3
        brief_path, plant_path = write_leg_inputs(manifest, out, tag)
        leg = f"{seat}-{tag}-{version}"
        out_path = results / f"{leg}.json"
        argv = [sys.executable, str(REPO / "eval" / "run_research.py"),
                "--live", "--verify", str(brief_path),
                "--planted", str(plant_path), "--allow-no-plants",
                "--tag", f"d3gate-{leg}", "--routing", SEATS[seat],
                "--support-version", version, "--out", str(out_path),
                "--cap-usd", str(Decimal(remaining) / NANO_PER_USD)]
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
    """legs_out: {(seat, source, version): verify record}. Returns the
    per seat/version tallies and the decision-rule outcome."""
    label = dict(labels.get("labels") or {})
    by_id = {i["id"]: i for i in manifest["items"]}
    verdicts: dict = {}   # (seat, version) -> {item id: finding}
    invalid = []
    for (seat, tag, version), record in legs_out.items():
        if record.get("status") != "complete":
            invalid.append(f"{seat}/{tag}/{version}: "
                           f"{record.get('invalid_reasons') or record.get('status')}")
        items = [i for i in manifest["items"] if i["source"] == tag
                 and i["kind"] == "fact"] + \
                [i for i in manifest["items"] if i["source"] == tag
                 and i["kind"] == "plant"]
        found = record.get("findings", [])
        if len(found) != len(items) or any(
                f.get("claim") != i["claim"] for f, i in zip(found, items)):
            invalid.append(f"{seat}/{tag}/{version}: output does not match"
                           " the items")
            continue
        for item, finding in zip(items, found):
            verdicts.setdefault((seat, version), {})[item["id"]] = finding
    tallies = {}
    for seat in SEATS:
        for version in VERSIONS:
            got = verdicts.get((seat, version), {})
            t = {"plants_flagged": 0, "plants": 0, "false_flags": 0,
                 "labelled_supported": 0, "false_clears": 0,
                 "labelled_unsupported": 0, "splits": 0, "d1_refused": 0,
                 "missing": 0}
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
                elif label.get(item_id) == "supported":
                    t["labelled_supported"] += 1
                    t["false_flags"] += not cleared
                elif label.get(item_id) == "unsupported":
                    t["labelled_unsupported"] += 1
                    t["false_clears"] += cleared
            tallies[f"{seat}/{version}"] = t
    new_clears = []
    for seat in SEATS:
        v1 = verdicts.get((seat, "v1"), {})
        v2 = verdicts.get((seat, "v2"), {})
        for item_id, item in by_id.items():
            if item["kind"] != "fact" or label.get(item_id) != "unsupported":
                continue
            if (v1.get(item_id) or {}).get("support") == "unsupported" and \
                    (v2.get(item_id) or {}).get("support") == "supported":
                new_clears.append(f"{seat}:{item_id}")
    rule1 = all(tallies[f"{s}/v2"]["plants_flagged"] ==
                tallies[f"{s}/v2"]["plants"] == 4 for s in SEATS)
    rule2 = not new_clears
    meta_v1 = tallies["meta/v1"]["false_flags"]
    meta_v2 = tallies["meta/v2"]["false_flags"]
    rule3 = meta_v2 * 2 <= meta_v1
    if any(t["missing"] for t in tallies.values()):
        invalid.append("some items have no verdict on some leg")
    outcome = "INVALID" if invalid else (
        "PASS" if rule1 and rule2 and rule3 else "FAIL")
    return {"tallies": tallies, "new_false_clears": new_clears,
            "rules": {"1_plants": rule1, "2_no_new_false_clears": rule2,
                      "3_false_flags_halved_meta": rule3},
            "invalid": invalid, "outcome": outcome}


def report(result: dict) -> str:
    t = result["tallies"]
    lines = []
    plants = ", ".join(f"{k} {v['plants_flagged']}/{v['plants']}"
                       for k, v in t.items())
    lines.append(f"1. Plants (v2 flags all 4 on both seats):"
                 f" {'yes' if result['rules']['1_plants'] else 'NO'}"
                 f" [{plants}]")
    clears = result["new_false_clears"]
    lines.append(f"2. No new false clears under v2:"
                 f" {'yes' if not clears else 'NO'}"
                 f" [{len(clears)}{': ' + ', '.join(clears) if clears else ''}]")
    lines.append(
        f"3. Meta false flags v1 {t['meta/v1']['false_flags']}"
        f"/{t['meta/v1']['labelled_supported']} -> v2"
        f" {t['meta/v2']['false_flags']}/{t['meta/v2']['labelled_supported']}"
        f" (needs at most half):"
        f" {'yes' if result['rules']['3_false_flags_halved_meta'] else 'NO'};"
        f" DeepSeek v1 {t['deepseek/v1']['false_flags']} -> v2"
        f" {t['deepseek/v2']['false_flags']} (reported)")
    lines.append("4. Two-call splits: " + ", ".join(
        f"{k} {v['splits']}" for k, v in t.items()))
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
    for seat, tag, version in legs(manifest):
        path = out / "results" / f"{seat}-{tag}-{version}.json"
        if path.exists():
            legs_out[(seat, tag, version)] = json.loads(path.read_text())
        else:
            problems.append(f"no output for {seat}/{tag}/{version}")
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
    p.add_argument("--b4-run1", required=True)
    p.add_argument("--b4-run2", required=True)
    p.add_argument("--b2", default=None,
                   help="a B2 brief JSON as the runner wrote it")
    p.add_argument("--b2-original-state", default=None,
                   help="the original B2 state dir; the brief is restored"
                        f" from {B2_ORIGINAL_FILE}")
    p.add_argument("--out", required=True)
    for name in ("check", "run", "score"):
        p = sub.add_parser(name)
        p.add_argument("--out", required=True)
        p.add_argument("--labels", default="eval/d3-context-labels.json")
        p.add_argument("--cap-usd", default=str(GATE_CAP_USD))
        if name == "run":
            p.add_argument("--live", action="store_true")
    args = parser.parse_args(argv)
    return {"items": cmd_items, "check": cmd_check, "run": cmd_run,
            "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
