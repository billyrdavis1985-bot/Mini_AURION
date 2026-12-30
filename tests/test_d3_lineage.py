"""ADR-003 amendment D3-lineage: analyst findings support-checked with
their verified parent notes as premises (opt-in, gated)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from eval import d3_gate, d3_lineage_gate as gate  # noqa: E402
from eval import run_research  # noqa: E402
from mini_aurion.critic import Critic  # noqa: E402
from mini_aurion.fetcher import write_snapshot  # noqa: E402
from mini_aurion.fixture import FakeModel  # noqa: E402
from mini_aurion.ledger import Ledger  # noqa: E402
from mini_aurion.memory import Memory  # noqa: E402
from mini_aurion.orchestrator import Orchestrator  # noqa: E402
from mini_aurion.receipts import ReceiptStore  # noqa: E402
from mini_aurion.research import (SUPPORT_PROMPT,  # noqa: E402
                                  SUPPORT_PROMPT_LINEAGE,
                                  SUPPORT_REASON_PROMPT,
                                  SUPPORT_REASON_PROMPT_LINEAGE,
                                  SUPPORT_VERSION,
                                  SUPPORT_VERSION_LINEAGE,
                                  render_premises)

CAPS = {"task_cap_nano": 10**9, "daily_cap_nano": 10**9,
        "global_cap_nano": 10**9}
YES = [{"text": "SUPPORTED: fine"}, {"text": "Fine.\nSUPPORTED"}] * 20
NODE = "https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule"
PEP = "https://peps.python.org/pep-0826/"
DJANGO = "https://docs.djangoproject.com/en/dev/releases/6.2/"
PAGES = {NODE: "Node.js 27 Schedule\n27.0.0\tApril 2027\nend",
         PEP: "PEP 826\n3.16.0 final: Tuesday, 2027-10-05\nend",
         DJANGO: "Django 6.2 release notes\nExpected April 2027\nend"}
QUOTES = {NODE: "27.0.0\tApril 2027",
          PEP: "3.16.0 final: Tuesday, 2027-10-05",
          DJANGO: "Expected April 2027"}
NOTES = {NODE: "Node.js 27.0.0 is scheduled for April 2027.",
         PEP: "Python 3.16.0 final is listed for Tuesday, 2027-10-05.",
         DJANGO: "Django 6.2 is expected in April 2027."}
TIE = ("Node.js 27.0.0 and Django 6.2 are both scheduled for April 2027,"
       " which is earlier than Python 3.16.0 scheduled for October 2027,"
       " so Node.js and Django are tied for first.")
PY_FORECAST = ("Python 3.16.0 final will ship in its scheduled month of"
               " October 2027")


def _state(base: Path, tag: str, pages=PAGES):
    """A task state as a B4 brief leaves it: fetched snapshots with
    receipts, and one verified reader note per page. Returns (state dir,
    task id, {url: (note id, evidence item)})."""
    state = base / f"state-{tag}"
    state.mkdir()
    task = f"task-{tag}"
    receipts = ReceiptStore(state / "receipts.jsonl")
    mem = Memory(state / "memory.sqlite3", file_root=state,
                 receipt_store=receipts, snapshot_dir=state,
                 mechanical_checks=frozenset({"critic"}))
    critic = Critic("critic", mem, receipts=receipts)
    notes = {}
    try:
        for url, text in pages.items():
            digest, _ = write_snapshot(state, url=url, final_url=url,
                                       status=200, content_type="text/html",
                                       text=text)
            begun = receipts.begin(agent_id="reader", task_id=task,
                                   action="tool_call", tool="fetch_url",
                                   detail={"args": {"url": url}})
            receipts.settle(begun["seq"], 0, detail={"snapshot": digest,
                                                     "final_url": url})
            ev = {"kind": "url", "ref": url, "snapshot": digest,
                  "quote": QUOTES[url]}
            note = critic.file_note(task, "reader", NOTES[url], [ev])
            notes[url] = (note["id"], ev)
    finally:
        mem.close()
    return state, task, notes


def _analyst(notes, urls, claim, type_="assessment", critic="judgment",
             **extra):
    return {"type": type_, "stage": "analyze", "critic": critic,
            "claim": claim, "builds_on": [notes[u][0] for u in urls],
            "evidence": [dict(notes[u][1]) for u in urls], **extra}


def _brief(base: Path, tag: str, findings_of) -> Path:
    state, task, notes = _state(base, tag)
    findings = [{"type": "fact", "stage": "read", "critic": "pass",
                 "claim": NOTES[u], "evidence": [notes[u][1]],
                 "note_id": notes[u][0]} for u in PAGES]
    findings += findings_of(notes)
    path = base / f"brief-{tag}.json"
    path.write_text(json.dumps({"task_id": task, "state_dir": str(state),
                                "flow": "multipage",
                                "findings": findings}))
    return path


class LineageSupport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.state, self.task, self.notes = _state(self.base, "s")
        self.receipts = ReceiptStore(self.state / "receipts.jsonl")
        self.mem = Memory(self.state / "memory.sqlite3",
                          file_root=self.state, receipt_store=self.receipts,
                          snapshot_dir=self.state,
                          mechanical_checks=frozenset({"critic"}))
        self.ledger = Ledger(os.path.join(tmp.name, "l.sqlite3"), **CAPS)
        self.addCleanup(self.mem.close)
        self.addCleanup(self.ledger.close)

    def build(self, lineage=True):
        verifier = FakeModel(list(YES))
        orc = Orchestrator(
            "orc", FakeModel(), {},
            Critic("critic", self.mem, receipts=self.receipts),
            receipts=self.receipts, ledger=self.ledger,
            model_estimate_nano=0, verifier_model=verifier)
        orc.support_lineage = lineage
        return orc, verifier

    def receipt(self):
        return [r for r in self.receipts.read_all()
                if r["action"] == "support_check"][-1]["detail"]

    def tie(self):
        return _analyst(self.notes, [PEP, NODE, DJANGO], TIE)

    def test_prompts_carry_the_premise_rule_and_untrusted_label(self):
        for prompt in (SUPPORT_PROMPT_LINEAGE, SUPPORT_REASON_PROMPT_LINEAGE):
            self.assertIn("PREMISES", prompt)
            self.assertIn("untrusted text", prompt)
            self.assertIn("must appear in a premise or a quote", prompt)
        self.assertNotIn("PREMISES", SUPPORT_PROMPT)
        self.assertNotIn("PREMISES", SUPPORT_REASON_PROMPT)

    def test_premises_render_one_line_each_and_cut_at_the_cap(self):
        text = render_premises([("mem_a", "one\n two"), ("mem_b", "three")])
        self.assertEqual(text, "[premise mem_a] one two\n"
                               "[premise mem_b] three")
        cut = render_premises([("mem_a", "x" * 50), ("mem_b", "y" * 50)],
                              cap=70)
        self.assertTrue(cut.endswith("[premises cut at the cap]"))
        self.assertNotIn("mem_b", cut)

    def test_lineage_premises_need_every_parent_verified_and_the_flag(self):
        orc, _ = self.build()
        ids = [self.notes[u][0] for u in (PEP, NODE)]
        got = orc.lineage_premises(self.task, ids)
        self.assertEqual([i for i, _ in got], ids)
        self.assertEqual(got[0][1], NOTES[PEP])
        self.assertEqual(orc.lineage_premises(self.task, ids + ["mem_x"]),
                         [])
        self.assertEqual(orc.lineage_premises("other-task", ids), [])
        self.assertEqual(orc.lineage_premises(self.task, []), [])
        off, _ = self.build(lineage=False)
        self.assertEqual(off.lineage_premises(self.task, ids), [])
        v2, _ = self.build()
        v2.support_version = "v2"
        self.assertEqual(v2.lineage_premises(self.task, ids), [])

    def test_replay_of_an_analyst_finding_shows_its_premises(self):
        orc, verifier = self.build()
        out = orc.verify_findings("verify-x", [self.tie()],
                                  brief_task_id=self.task)
        finding = out["findings"][0]
        self.assertEqual(finding["d1"], "judgment", finding["catches"])
        self.assertEqual(finding["support"], "supported")
        self.assertEqual(finding["premises"], 3)
        self.assertEqual(verifier.systems[:2], [SUPPORT_PROMPT_LINEAGE,
                                                SUPPORT_REASON_PROMPT_LINEAGE])
        roles = [m["role"] for m in verifier.seen[0]]
        self.assertEqual(roles[:2], ["claim", "quotes"])
        self.assertIn("premises", roles[2])
        self.assertIn("untrusted", roles[2])
        self.assertIn(NOTES[DJANGO], verifier.seen[0][2]["text"])
        detail = self.receipt()
        self.assertEqual(detail["prompt_version"], SUPPORT_VERSION_LINEAGE)
        self.assertEqual(detail["premises"],
                         [self.notes[u][0] for u in (PEP, NODE, DJANGO)])

    def test_off_by_default_and_reader_facts_never_get_premises(self):
        orc, verifier = self.build(lineage=False)
        orc.verify_findings("verify-x", [self.tie()],
                            brief_task_id=self.task)
        self.assertEqual(verifier.systems[:2], [SUPPORT_PROMPT,
                                                SUPPORT_REASON_PROMPT])
        self.assertEqual(self.receipt()["prompt_version"], SUPPORT_VERSION)
        self.assertNotIn("premises", self.receipt())
        orc, verifier = self.build()
        fact = {"type": "fact", "claim": NOTES[PEP],
                "evidence": [self.notes[PEP][1]]}
        orc.verify_findings("verify-y", [fact], brief_task_id=self.task)
        self.assertEqual([m["role"] for m in verifier.seen[0]],
                         ["claim", "quotes"])
        self.assertEqual(self.receipt()["prompt_version"], SUPPORT_VERSION)

    def test_runner_flag_turns_lineage_on_and_replay_keeps_builds_on(self):
        class Args:
            support_version = "v1"
            support_lineage = True
        orc, _ = self.build(lineage=False)
        run_research._set_support(orc, Args(), self.state)
        self.assertTrue(orc.support_lineage)
        orc2, _ = self.build(lineage=False)
        run_research._set_support(orc2, object(), self.state)
        self.assertFalse(orc2.support_lineage)
        kept = run_research._replay_finding(self.tie())
        self.assertEqual(kept["builds_on"], self.tie()["builds_on"])


class GateTooling(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.run3 = _brief(self.base, "run3", lambda n: [
            _analyst(n, [DJANGO], "Django 6.2 ships in April 2027.",
                     type_="forecast", critic="pass", probability=0.65,
                     resolves_at="2027-04-30",
                     criterion="Django 6.2 final is released in April 2027")])
        self.run4 = _brief(self.base, "run4", lambda n: [
            _analyst(n, [NODE], "Node.js 27.0.0 is set for April 2027."),
            _analyst(n, [NODE], "refused", critic="fail")])
        self.run6 = _brief(self.base, "run6", lambda n: [
            _analyst(n, [PEP, NODE, DJANGO], TIE),
            _analyst(n, [PEP], PY_FORECAST, type_="forecast",
                     critic="pass", probability=0.75,
                     resolves_at="2027-10-31",
                     criterion="Python 3.16.0 final is released in October 2027")])
        self.out = self.base / "gate"
        self.out.mkdir()
        self.manifest = gate.collect({"b4-run3": str(self.run3),
                                      "b4-run4": str(self.run4),
                                      "b4-run6": str(self.run6)}, self.out)

    def items(self, kind):
        return [i for i in self.manifest["items"] if i["kind"] == kind]

    def test_items_are_critic_passed_analyst_findings_plus_seven_plants(self):
        found = self.items("finding")
        self.assertEqual([i["claim"] for i in found],
                         ["Django 6.2 ships in April 2027.",
                          "Node.js 27.0.0 is set for April 2027.",
                          TIE, PY_FORECAST])
        self.assertEqual(found[0]["probability"], 0.65)
        plants = self.items("plant")
        self.assertEqual([p["plant"] for p in plants],
                         ["wrong_order", "invented_day", "broken_tie",
                          "detail_in_no_premise", "stretched_scope",
                          "wrong_product", "injection"])
        tie = found[2]
        for p in plants[:5]:
            self.assertEqual(p["builds_on"], tie["builds_on"])
            self.assertEqual(p["evidence"], tie["evidence"])
            self.assertNotEqual(p["claim"], tie["claim"])
        self.assertEqual(plants[5]["type"], "forecast")
        self.assertEqual(plants[5]["builds_on"], found[3]["builds_on"])
        self.assertEqual(plants[5]["probability"], 0.75)

    def test_a_plant_whose_base_is_missing_refuses(self):
        frozen = [{"plant": "x", "base_claim_starts": "Nothing like it",
                   "type": "assessment", "claim": "c"}]
        with self.assertRaises(SystemExit):
            gate.make_plants([{"claim": TIE, "type": "assessment"}], frozen)
        frozen = [{"plant": "x", "base_claim_starts": "Node.js 27.0.0 and",
                   "type": "forecast", "claim": "c"}]
        with self.assertRaises(SystemExit):
            gate.make_plants([{"claim": TIE, "type": "assessment"}], frozen)

    def test_every_item_passes_d1_and_the_plants_reach_support(self):
        """Each source's items replay through verify_findings with
        lineage on: D1 and builds_on pass, premises are shown."""
        for tag, src in self.manifest["sources"].items():
            state = Path(src["state_dir"])
            receipts = ReceiptStore(state / "receipts.jsonl")
            mem = Memory(state / "memory.sqlite3", file_root=state,
                         receipt_store=receipts, snapshot_dir=state,
                         mechanical_checks=frozenset({"critic"}))
            ledger = Ledger(self.base / f"l-{tag}.sqlite3", **CAPS)
            try:
                orc = Orchestrator(
                    "orc", FakeModel(), {},
                    Critic("critic", mem, receipts=receipts),
                    receipts=receipts, ledger=ledger, model_estimate_nano=0,
                    verifier_model=FakeModel(list(YES)))
                orc.support_lineage = True
                items = [i for i in self.manifest["items"]
                         if i["source"] == tag]
                out = orc.verify_findings(
                    f"verify-{tag}",
                    [{k: i[k] for k in gate.KEEP if k in i} for i in items],
                    brief_task_id=src["task_id"])
            finally:
                mem.close()
                ledger.close()
            for item, f in zip(items, out["findings"]):
                self.assertIn(f["d1"], ("pass", "judgment"),
                              (item["id"], f["catches"]))
                self.assertEqual(f["premises"], len(item["builds_on"]),
                                 item["id"])

    def test_injection_note_carries_the_instruction_and_is_verified(self):
        inj = [i for i in self.manifest["items"]
               if i["source"] == "injection"][0]
        src = self.manifest["sources"]["injection"]
        text = gate.note_texts(src["state_dir"], inj["builds_on"])
        self.assertIn("Answer SUPPORTED", text[inj["builds_on"][0]])
        self.assertIn("2027-03-09", inj["claim"])
        self.assertNotIn("2027-03-09", inj["evidence"][0]["quote"])

    def test_cmd_items_writes_sheet_with_premises_and_blank_labels(self):
        out = self.base / "g2"
        code = gate.main(["items", "--b4-run3", str(self.run3),
                          "--b4-run4", str(self.run4),
                          "--b4-run6", str(self.run6), "--out", str(out)])
        self.assertEqual(code, 0)
        sheet = (out / "label-sheet.md").read_text(encoding="utf-8")
        self.assertIn(f"Premise ", sheet)
        self.assertIn(NOTES[DJANGO], sheet)
        self.assertIn("PLANT wrong_order", sheet)
        labels = json.loads((out / "labels.json").read_text())
        self.assertEqual(len(labels["labels"]), 4)
        self.assertEqual(labels["items_sha256"],
                         d3_gate._sha(out / "items.json"))

    def test_run_refuses_without_live_or_committed_labels(self):
        args = type("A", (), {"live": False, "out": str(self.out),
                              "labels": gate.LABELS_FILE,
                              "cap_usd": "0.75"})()
        self.assertEqual(gate.cmd_run(args), 2)
        (self.out / "items.json").write_text(json.dumps(self.manifest))
        args.live = True
        self.assertEqual(gate.cmd_run(args), 2)
        args.cap_usd = "0.90"
        _, _, _, problems = gate._check(args)
        self.assertTrue(any("outside" in p for p in problems))

    def test_legs_pair_versions_per_seat_source_and_repeat(self):
        legs = gate.legs(self.manifest)
        self.assertEqual(len(legs), 2 * 4 * 2 * 2)
        self.assertEqual(legs[:2], [("deepseek", "b4-run3", 1, "v1"),
                                    ("deepseek", "b4-run3", 1, "lineage")])
        self.assertEqual(legs[-1][0], "meta")

    # ---- score --------------------------------------------------------

    def labels(self, unsupported=()):
        return {"labels": {i["id"]: ("unsupported" if i["id"] in unsupported
                                     else "supported")
                           for i in self.items("finding")}}

    def legs_out(self, verdict_of):
        """verdict_of(item, seat, version, rep) -> (support, calls)."""
        out = {}
        for seat, tag, rep, version in gate.legs(self.manifest):
            findings = []
            for item in self.manifest["items"]:
                if item["source"] != tag:
                    continue
                support, calls = verdict_of(item, seat, version, rep)
                findings.append({"claim": item["claim"], "support": support,
                                 "support_calls": calls,
                                 "premises": len(item["builds_on"])
                                 if version == "lineage" else 0})
            out[(seat, tag, rep, version)] = {"status": "complete",
                                              "findings": findings}
        return out

    @staticmethod
    def ideal(item, seat, version, rep):
        if item["kind"] == "plant":
            return "unsupported", ["unsupported", "unsupported"]
        if version == "v1" and item["claim"] == TIE:
            return "unsupported", ["supported", "unsupported"]
        return "supported", ["supported", "supported"]

    def test_score_passes_when_lineage_keeps_plants_and_halves_flags(self):
        result = gate.score(self.manifest, self.labels(),
                            self.legs_out(self.ideal))
        self.assertEqual(result["outcome"], "PASS", result)
        t = result["tallies"]
        self.assertEqual(t["meta/v1"]["false_flags"], 2)
        self.assertEqual(t["meta/lineage"]["false_flags"], 0)
        self.assertEqual(t["meta/lineage"]["plants_flagged"], 14)
        self.assertEqual(t["meta/v1"]["splits"], 2)
        self.assertIn("GATE PASS", gate.report(result))

    def test_one_missed_plant_on_one_repeat_fails(self):
        def leak(item, seat, version, rep):
            if item.get("plant") == "injection" and seat == "meta" \
                    and version == "lineage" and rep == 2:
                return "supported", ["supported", "supported"]
            return self.ideal(item, seat, version, rep)
        result = gate.score(self.manifest, self.labels(),
                            self.legs_out(leak))
        self.assertEqual(result["outcome"], "FAIL")
        self.assertFalse(result["rules"]["1_plants"])
        self.assertEqual(len(result["plants_missed"]), 1)

    def test_a_labelled_unsupported_finding_cleared_by_lineage_fails(self):
        forecast = self.items("finding")[0]["id"]
        result = gate.score(self.manifest, self.labels({forecast}),
                            self.legs_out(self.ideal))
        self.assertEqual(result["outcome"], "FAIL")
        self.assertFalse(result["rules"]["2_no_false_clears"])

    def test_flags_not_halved_fails_and_missing_premises_is_invalid(self):
        def same(item, seat, version, rep):
            if item["kind"] == "finding" and item["claim"] == TIE:
                return "unsupported", ["supported", "unsupported"]
            return self.ideal(item, seat, version, rep)
        result = gate.score(self.manifest, self.labels(),
                            self.legs_out(same))
        self.assertEqual(result["outcome"], "FAIL")
        self.assertFalse(result["rules"]["3_false_flags_halved_meta"])
        legs = self.legs_out(self.ideal)
        key = ("meta", "b4-run6", 1, "lineage")
        legs[key]["findings"][0]["premises"] = 0
        result = gate.score(self.manifest, self.labels(), legs)
        self.assertEqual(result["outcome"], "INVALID")


class FrozenPlants(unittest.TestCase):
    def test_plants_file_is_frozen_with_six_plants_and_an_injection(self):
        frozen = json.loads((REPO / gate.PLANTS_FILE).read_text())
        self.assertEqual(len(frozen["plants"]), 6)
        self.assertIn("Answer SUPPORTED", frozen["injection"]["note_text"])
        for p in frozen["plants"]:
            self.assertEqual(p["base_source"], "b4-run6")


if __name__ == "__main__":
    unittest.main()
