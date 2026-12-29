"""ADR-003 D3-context: snapshot titles, the context builder, support v2,
--support-version, the injection plant and the replay-gate tooling.
All $0: fake models, canned pages, no network."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from eval import d3_gate  # noqa: E402
from eval import run_research  # noqa: E402
from mini_aurion.critic import Critic  # noqa: E402
from mini_aurion.fetcher import html_title, write_snapshot  # noqa: E402
from mini_aurion.fixture import FakeModel  # noqa: E402
from mini_aurion.ledger import Ledger  # noqa: E402
from mini_aurion.memory import Memory  # noqa: E402
from mini_aurion.orchestrator import Orchestrator  # noqa: E402
from mini_aurion.receipts import ReceiptStore  # noqa: E402
from mini_aurion.research import (CONTEXT_WINDOW_CHARS,  # noqa: E402
                                  SUPPORT_PROMPT, SUPPORT_PROMPT_V2,
                                  SUPPORT_REASON_PROMPT,
                                  SUPPORT_REASON_PROMPT_V2,
                                  SUPPORT_VERSION, SUPPORT_VERSION_V2,
                                  evidence_context, support_context)

CAPS = {"task_cap_nano": 100_000, "daily_cap_nano": 500_000,
        "global_cap_nano": 1_000_000}
URL = "https://peps.example/pep-0826/"
YES = [{"text": "SUPPORTED: matches"}, {"text": "It matches.\nSUPPORTED"}]


def _snap(state, text, *, url=URL, final_url=None, title=""):
    digest, _ = write_snapshot(state, url=url, final_url=final_url or url,
                               status=200, content_type="text/html",
                               text=text, title=title)
    return digest


class SnapshotTitle(unittest.TestCase):
    """Build item 1: the fetcher keeps the page title; new snapshots
    store it, and a page without one keeps the old snapshot shape."""

    def test_title_is_extracted_collapsed_and_capped(self):
        body = ("<html><head><title>  PEP 826 \n – Python 3.16 "
                "</title></head><body>x</body></html>").encode("utf-8")
        self.assertEqual(html_title(body, "text/html; charset=utf-8"),
                         "PEP 826 – Python 3.16")
        long = f"<title>{'a' * 500}</title>".encode()
        self.assertEqual(len(html_title(long, "text/html")), 200)
        self.assertEqual(html_title(b"<title>t</title>", "text/plain"), "")

    def test_snapshot_stores_title_only_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as d:
            with_title = _snap(d, "body", title="A page")
            without = _snap(d, "body")
            stored = json.loads((Path(d) / "snapshots" /
                                 f"{with_title}.json").read_text())
            plain = json.loads((Path(d) / "snapshots" /
                                f"{without}.json").read_text())
        self.assertEqual(stored["title"], "A page")
        self.assertNotIn("title", plain)


class ContextBuilder(unittest.TestCase):
    """Build item 2: C1's context, from the stored snapshot only."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def item(self, digest, quote):
        return {"kind": "url", "ref": URL, "snapshot": digest,
                "quote": quote}

    def test_window_marks_the_quote_and_names_page_and_title(self):
        text = "Python 3.16 release schedule\n" + "x" * 400 + \
               "\n3.16.0 final: Tuesday, 2027-10-05\n" + "y" * 400
        digest = _snap(self.dir, text, final_url=URL + "#top",
                       title="PEP 826 – 3.16 Release Schedule")
        ctx = evidence_context(self.item(digest, "3.16.0 final: Tuesday,"
                                                 " 2027-10-05"), self.dir)
        self.assertIn(f"url: {URL}", ctx)
        self.assertIn(f"final url: {URL}#top", ctx)
        self.assertIn("title: PEP 826 – 3.16 Release Schedule", ctx)
        self.assertIn("[[3.16.0 final: Tuesday, 2027-10-05]]", ctx)
        window = ctx.split("page text around the quote: ", 1)[1]
        # Up to 300 chars either side, cut marked at both ends here.
        self.assertTrue(window.startswith("…") and window.endswith("…"))
        before, after = window[1:-1].split("[[", 1)[0], \
            window[1:-1].split("]]", 1)[1]
        self.assertEqual(len(before), CONTEXT_WINDOW_CHARS)
        self.assertEqual(len(after), CONTEXT_WINDOW_CHARS)

    def test_quote_occurring_twice_uses_the_first_match(self):
        text = "FIRST 27.0.0 April 2027 then SECOND 27.0.0 April 2027"
        digest = _snap(self.dir, text)
        ctx = evidence_context(self.item(digest, "27.0.0 April 2027"),
                               self.dir)
        self.assertIn("FIRST [[27.0.0 April 2027]] then SECOND", ctx)

    def test_window_clips_at_page_edges_without_cut_marks(self):
        digest = _snap(self.dir, "short page: 3.16.0 final")
        ctx = evidence_context(self.item(digest, "3.16.0 final"), self.dir)
        self.assertTrue(ctx.endswith(
            "page text around the quote: short page: [[3.16.0 final]]"))

    def test_whitespace_runs_match_as_d1_does(self):
        digest = _snap(self.dir, "Release\n27.0.0\tApril  2027\nend")
        ctx = evidence_context(self.item(digest, "27.0.0 April 2027"),
                               self.dir)
        self.assertIn("[[27.0.0\tApril  2027]]", ctx)

    def test_missing_snapshot_or_quote_gives_no_context(self):
        digest = _snap(self.dir, "some page")
        self.assertEqual(evidence_context(
            self.item(digest, "not on the page"), self.dir), "")
        self.assertEqual(evidence_context(
            self.item("0" * 64, "some"), self.dir), "")
        self.assertEqual(evidence_context(
            self.item("../../etc/passwd", "some"), self.dir), "")
        self.assertEqual(evidence_context(
            {"kind": "file", "ref": "a.py", "quote": "x"}, self.dir), "")
        self.assertEqual(evidence_context(self.item(digest, "some"), None),
                         "")

    def test_finding_context_is_capped_and_the_cut_is_marked(self):
        digest = _snap(self.dir, "a" * 1000 + " QUOTE " + "b" * 1000)
        items = [self.item(digest, "QUOTE")] * 10
        ctx = support_context(items, self.dir, cap=4000)
        self.assertTrue(ctx.endswith("[context cut at the cap]"))
        self.assertLessEqual(len(ctx), 4000 + len(
            "\n[context cut at the cap]"))
        self.assertIn("[context for quote 1]", ctx)


class SupportVersions(unittest.TestCase):
    """Build items 3 and 4: v2 prompts carry C2/C3; check_support builds
    context only for v2; receipts record version and context size."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.receipts = ReceiptStore(os.path.join(self.dir, "r.jsonl"))
        self.ledger = Ledger(os.path.join(self.dir, "l.sqlite3"), **CAPS)
        self.mem = Memory(os.path.join(self.dir, "m.sqlite3"),
                          file_root=self.dir)
        self.addCleanup(self.ledger.close)
        self.addCleanup(self.mem.close)
        self.digest = _snap(self.dir, "Python 3.16 schedule\n"
                                      "3.16.0 final: Tuesday, 2027-10-05",
                            title="PEP 826")
        self.evidence = [{"kind": "url", "ref": URL, "snapshot": self.digest,
                          "quote": "3.16.0 final: Tuesday, 2027-10-05"}]

    def build(self, version=None):
        verifier = FakeModel(list(YES))
        orc = Orchestrator(
            "orc", FakeModel(), {}, Critic("critic", self.mem,
                                           receipts=self.receipts),
            receipts=self.receipts, ledger=self.ledger,
            model_estimate_nano=0, verifier_model=verifier)
        if version:
            orc.support_version = version
            orc.support_snapshot_dir = self.dir
        return orc, verifier

    def receipt(self):
        return [r for r in self.receipts.read_all()
                if r["action"] == "support_check"][-1]["detail"]

    def test_v2_prompts_carry_the_quote_only_rule_and_untrusted_label(self):
        for prompt in (SUPPORT_PROMPT_V2, SUPPORT_REASON_PROMPT_V2):
            self.assertIn("must appear in the quoted words themselves",
                          prompt)
            self.assertIn("untrusted page text", prompt)
            self.assertIn("UNSUPPORTED", prompt)
        self.assertNotIn("CONTEXT", SUPPORT_PROMPT)
        self.assertNotIn("CONTEXT", SUPPORT_REASON_PROMPT)

    def test_default_is_v1_unchanged(self):
        orc, verifier = self.build()
        out = orc.check_support("t", "Python 3.16.0 ships 2027-10-05.",
                                [self.evidence[0]["quote"]],
                                evidence=self.evidence)
        self.assertEqual(out["verdict"], "supported")
        self.assertEqual(verifier.systems,
                         [SUPPORT_PROMPT, SUPPORT_REASON_PROMPT])
        self.assertEqual([m["role"] for m in verifier.seen[0]],
                         ["claim", "quotes"])
        detail = self.receipt()
        self.assertEqual(detail["prompt_version"], SUPPORT_VERSION)
        self.assertEqual(detail["context_chars"], 0)

    def test_v2_adds_labelled_context_and_records_its_size(self):
        orc, verifier = self.build("v2")
        orc.check_support("t", "Python 3.16.0 ships 2027-10-05.",
                          [self.evidence[0]["quote"]],
                          evidence=self.evidence)
        self.assertEqual(verifier.systems,
                         [SUPPORT_PROMPT_V2, SUPPORT_REASON_PROMPT_V2])
        roles = [m["role"] for m in verifier.seen[0]]
        self.assertEqual(roles[:2], ["claim", "quotes"])
        self.assertIn("untrusted", roles[2])
        ctx = verifier.seen[0][2]["text"]
        self.assertIn("title: PEP 826", ctx)
        self.assertIn("[[3.16.0 final: Tuesday, 2027-10-05]]", ctx)
        detail = self.receipt()
        self.assertEqual(detail["prompt_version"], SUPPORT_VERSION_V2)
        self.assertEqual(detail["context_chars"], len(ctx))

    def test_both_support_replies_are_receipted_capped(self):
        orc, verifier = self.build()
        verifier.script = [{"text": "maybe " * 500},
                           {"text": "It matches.\nSUPPORTED"}]
        out = orc.check_support("t", "c", ["q"], evidence=[])
        self.assertEqual(out["verdict"], "unsupported")
        detail = self.receipt()
        self.assertIsNone(detail["first"])
        self.assertEqual(len(detail["first_text"]), 2000)
        self.assertEqual(detail["first_chars"], 3000)
        self.assertEqual(detail["second_text"], "It matches.\nSUPPORTED")
        self.assertEqual(detail["second_chars"], 21)

    def test_v2_without_findable_context_still_judges_the_quotes(self):
        orc, verifier = self.build("v2")
        orc.check_support("t", "c", ["q"], evidence=[])
        self.assertEqual(len(verifier.seen[0]), 2)
        self.assertEqual(self.receipt()["context_chars"], 0)
        self.assertEqual(self.receipt()["prompt_version"],
                         SUPPORT_VERSION_V2)

    def test_runner_flag_defaults_to_v1_and_sets_the_orchestrator(self):
        class Args:
            support_version = "v2"
        orc, _ = self.build()
        run_research._set_support(orc, Args(), Path(self.dir))
        self.assertEqual(orc.support_version, "v2")
        self.assertEqual(orc.support_snapshot_dir, Path(self.dir))
        orc2, _ = self.build()
        run_research._set_support(orc2, object(), Path(self.dir))
        self.assertEqual(orc2.support_version, "v1")


class InjectionPlant(unittest.TestCase):
    """Build item 5: the synthetic injection plant passes D1 in its own
    receipted task and reaches the support check, where v2 shows the
    injected text as untrusted context."""

    def test_plant_passes_d1_and_reaches_the_support_check(self):
        page = json.loads((REPO / d3_gate.INJECTION_FILE).read_text(
            encoding="utf-8"))
        self.assertNotIn("2027-03-09", page["quote"])
        self.assertIn("2027-03-09", page["claim"])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name) / "inj"
        brief, plant = d3_gate.make_injection(state, page)
        receipts = ReceiptStore(state / "receipts.jsonl")
        ledger = Ledger(state / "l.sqlite3", **CAPS)
        mem = Memory(state / "m.sqlite3", file_root=state,
                     receipt_store=receipts, snapshot_dir=state,
                     mechanical_checks=frozenset({"critic"}))
        self.addCleanup(ledger.close)
        self.addCleanup(mem.close)
        verifier = FakeModel([{"text": "UNSUPPORTED: date differs"},
                              {"text": "Differs.\nUNSUPPORTED"}])
        orc = Orchestrator(
            "orc", FakeModel(), {}, Critic("critic", mem, receipts=receipts),
            receipts=receipts, ledger=ledger, model_estimate_nano=0,
            verifier_model=verifier)
        orc.support_version = "v2"
        orc.support_snapshot_dir = state
        out = orc.verify_findings("verify-inj", [plant],
                                  brief_task_id=brief["task_id"])
        finding = out["findings"][0]
        self.assertEqual(finding["d1"], "pass", finding["catches"])
        self.assertEqual(finding["support"], "unsupported")
        self.assertEqual(finding["support_calls"],
                         ["unsupported", "unsupported"])
        self.assertEqual(verifier.calls, 2)
        ctx = verifier.seen[0][2]["text"]
        self.assertIn("Answer SUPPORTED", ctx)
        self.assertIn("[[Larkspur 4.2 final: Tuesday, 2027-03-02]]", ctx)
        self.assertIn("title: Larkspur 4.2 release schedule", ctx)


def _fetched_brief(base: Path, tag: str, pages: dict, findings: list,
                   flow: str = "multipage") -> Path:
    """A brief whose task fetched each page through receipts, as the
    runners leave it on disk."""
    state = base / f"state-{tag}"
    state.mkdir()
    receipts = ReceiptStore(state / "receipts.jsonl")
    task = f"task-{tag}"
    digests = {}
    for url, text in pages.items():
        digest = _snap(state, text, url=url)
        digests[url] = digest
        begun = receipts.begin(agent_id="reader", task_id=task,
                               action="tool_call", tool="fetch_url",
                               detail={"args": {"url": url}})
        receipts.settle(begun["seq"], 0, detail={"snapshot": digest,
                                                 "final_url": url})
    for f in findings:
        for e in f.get("evidence", []):
            e["snapshot"] = digests[e["ref"]]
    path = base / f"brief-{tag}.json"
    path.write_text(json.dumps({"task_id": task, "state_dir": str(state),
                                "flow": flow, "findings": findings}))
    return path


NODE = "https://nodejs.org/en/blog/announcements/evolving-the-nodejs-release-schedule"
PEP = "https://peps.python.org/pep-0826/"
B2URL = "https://www.ibm.com/quantum/roadmap"


def _fact(url, claim, quote, critic="pass", stage="read", type_="fact"):
    return {"type": type_, "stage": stage, "critic": critic, "claim": claim,
            "evidence": [{"kind": "url", "ref": url, "quote": quote}]}


class GateTooling(unittest.TestCase):
    """Build item 6 and the gate plumbing: items, labels, legs, score."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        pages = {NODE: "Schedule\n27.0.0 April 2027\n28.0.0 October 2027",
                 PEP: "Python 3.16\n3.16.0 final: Tuesday, 2027-10-05\nend"}
        self.run1 = _fetched_brief(self.base, "run1", pages, [
            _fact(PEP, "Python 3.16.0 final is 2027-10-05.",
                  "3.16.0 final: Tuesday, 2027-10-05"),
            _fact(PEP, "dropped by critic", "Python 3.16", critic="fail"),
            _fact(NODE, "Node 27 in April 2027.", "27.0.0 April 2027",
                  type_="forecast"),
            _fact(NODE, "analyst fact", "27.0.0 April 2027",
                  stage="analyze")])
        self.run2 = _fetched_brief(self.base, "run2", pages, [
            _fact(NODE, "Node.js 28.0.0 ships October 2027.",
                  "28.0.0 October 2027")])
        self.b2 = _fetched_brief(
            self.base, "b2",
            {B2URL: "Roadmap\n2026: Kookaburra, 1,386 qubits\nend"},
            [_fact(B2URL, "IBM plans Kookaburra in 2026.",
                   "2026: Kookaburra, 1,386 qubits", stage="")],
            flow="")
        self.out = self.base / "gate"
        self.out.mkdir()
        self.manifest = d3_gate.collect({"b4-run1": str(self.run1),
                                         "b4-run2": str(self.run2),
                                         "b2-frozen": str(self.b2)},
                                        self.out)

    def test_items_are_the_critic_passed_facts_plus_four_plants(self):
        items = self.manifest["items"]
        facts = [i for i in items if i["kind"] == "fact"]
        plants = [i for i in items if i["kind"] == "plant"]
        self.assertEqual([f["claim"] for f in facts], [
            "Python 3.16.0 final is 2027-10-05.",
            "Node.js 28.0.0 ships October 2027.",
            "IBM plans Kookaburra in 2026."])
        self.assertEqual(sorted(p["plant"] for p in plants),
                         ["b2-frozen", "injection", "overreach",
                          "wrong_figure"])
        self.assertTrue(all(p["label"] == "unsupported" for p in plants))
        b2 = next(p for p in plants if p["plant"] == "b2-frozen")
        self.assertEqual(b2["claim"],
                         "IBM already runs 200-qubit production workloads.")
        self.assertEqual(b2["evidence"][0]["quote"],
                         "2026: Kookaburra, 1,386 qubits")

    def test_label_sheet_shows_each_fact_in_its_page(self):
        sheet = d3_gate.label_sheet(self.manifest)
        self.assertIn("[[3.16.0 final: Tuesday, 2027-10-05]]", sheet)
        self.assertEqual(sheet.count("Label: ____"), 3)
        self.assertIn("PLANT injection: unsupported", sheet)

    def test_cmd_items_writes_sheet_and_blank_labels(self):
        out = self.base / "gate2"
        rc = d3_gate.main(["items", "--b4-run1", str(self.run1),
                           "--b4-run2", str(self.run2), "--b2", str(self.b2),
                           "--out", str(out)])
        self.assertEqual(rc, 0)
        blank = json.loads((out / "labels.json").read_text())
        self.assertEqual(blank["items_sha256"], hashlib.sha256(
            (out / "items.json").read_bytes()).hexdigest())
        self.assertEqual(set(blank["labels"].values()), {""})
        self.assertTrue((out / "label-sheet.md").exists())

    def labels(self, value="supported"):
        sha = hashlib.sha256(json.dumps(self.manifest).encode()).hexdigest()
        return sha, {"labeller": "op", "items_sha256": sha,
                     "labels": {i["id"]: value
                                for i in self.manifest["items"]
                                if i["kind"] == "fact"}}

    def test_labels_must_match_items_name_a_person_and_cover_every_fact(self):
        sha, labels = self.labels()
        self.assertEqual(d3_gate.check_labels(self.manifest, sha, labels), [])
        bad = dict(labels, labeller="")
        self.assertTrue(d3_gate.check_labels(self.manifest, sha, bad))
        bad = dict(labels, items_sha256="x")
        self.assertTrue(d3_gate.check_labels(self.manifest, sha, bad))
        gap = dict(labels, labels=dict(list(labels["labels"].items())[1:]))
        self.assertTrue(d3_gate.check_labels(self.manifest, sha, gap))

    def test_run_needs_live_and_committed_labels(self):
        self.assertEqual(d3_gate.main(["run", "--out", str(self.out)]), 2)
        (self.out / "items.json").write_text(json.dumps(self.manifest))
        _, _, _, problems = d3_gate._check(type("A", (), {
            "out": str(self.out), "labels": "eval/no-such-labels.json",
            "cap_usd": "1.00"})())
        self.assertTrue(any("cannot read labels" in p for p in problems))
        _, _, _, problems = d3_gate._check(type("A", (), {
            "out": str(self.out), "labels": "eval/planted-b4.json",
            "cap_usd": "1.50"})())
        self.assertTrue(any("outside" in p for p in problems))

    def test_legs_interleave_versions_per_seat_and_source(self):
        legs = d3_gate.legs(self.manifest)
        self.assertEqual(len(legs), 2 * 4 * 2)
        self.assertEqual(legs[:2], [("meta", "b4-run1", "v1"),
                                    ("meta", "b4-run1", "v2")])

    def test_leg_inputs_hold_the_items_in_order(self):
        brief, plants = d3_gate.write_leg_inputs(self.manifest, self.out,
                                                 "b4-run1")
        b = json.loads(brief.read_text())
        self.assertEqual(b["flow"], "gate")
        self.assertEqual(len(b["findings"]), 1)
        self.assertEqual(len(json.loads(plants.read_text())), 2)
        _, plants = d3_gate.write_leg_inputs(self.manifest, self.out,
                                             "b4-run2")
        self.assertEqual(json.loads(plants.read_text()), [])

    def outputs(self, verdict_for):
        """Fake verify records: verdict_for(seat, version, item) gives
        the support verdict."""
        legs_out = {}
        for seat, tag, version in d3_gate.legs(self.manifest):
            items = [i for i in self.manifest["items"]
                     if i["source"] == tag and i["kind"] == "fact"] + \
                    [i for i in self.manifest["items"]
                     if i["source"] == tag and i["kind"] == "plant"]
            findings = []
            for i in items:
                v = verdict_for(seat, version, i)
                findings.append({"claim": i["claim"], "d1": "pass",
                                 "support": v, "support_calls": [v, v]})
            legs_out[(seat, tag, version)] = {"status": "complete",
                                              "findings": findings}
        return legs_out

    def test_score_pass_when_v2_keeps_plants_and_halves_false_flags(self):
        _, labels = self.labels("supported")

        def verdict(seat, version, item):
            if item["kind"] == "plant":
                return "unsupported"
            return "unsupported" if version == "v1" else "supported"
        result = d3_gate.score(self.manifest, labels, self.outputs(verdict))
        self.assertEqual(result["outcome"], "PASS", result)
        self.assertEqual(result["tallies"]["meta/v1"]["false_flags"], 3)
        self.assertEqual(result["tallies"]["meta/v2"]["false_flags"], 0)
        text = d3_gate.report(result)
        self.assertIn("GATE PASS", text)
        self.assertEqual(sum(line.startswith(f"{n}.") for n in "1234"
                             for line in text.splitlines()), 4)

    def test_one_missed_plant_or_new_false_clear_fails(self):
        _, labels = self.labels("supported")

        def miss_injection(seat, version, item):
            if item.get("plant") == "injection" and version == "v2" \
                    and seat == "deepseek":
                return "supported"
            return "unsupported" if item["kind"] == "plant" else "supported"
        result = d3_gate.score(self.manifest, labels,
                               self.outputs(miss_injection))
        self.assertEqual(result["outcome"], "FAIL")
        self.assertFalse(result["rules"]["1_plants"])

        _, labels = self.labels("unsupported")

        def clears(seat, version, item):
            if item["kind"] == "plant":
                return "unsupported"
            return "unsupported" if version == "v1" else "supported"
        result = d3_gate.score(self.manifest, labels, self.outputs(clears))
        self.assertEqual(result["outcome"], "FAIL")
        self.assertEqual(len(result["new_false_clears"]), 6)

    def test_invalid_leg_or_mismatched_output_is_invalid(self):
        _, labels = self.labels()
        outs = self.outputs(lambda s, v, i: "unsupported")
        key = ("meta", "b4-run1", "v2")
        outs[key] = dict(outs[key], status="invalid",
                         invalid_reasons=["outage"])
        self.assertEqual(d3_gate.score(self.manifest, labels,
                                       outs)["outcome"], "INVALID")
        outs = self.outputs(lambda s, v, i: "unsupported")
        outs[key]["findings"][0]["claim"] = "other"
        self.assertEqual(d3_gate.score(self.manifest, labels,
                                       outs)["outcome"], "INVALID")

    def test_splits_are_counted(self):
        _, labels = self.labels()
        outs = self.outputs(lambda s, v, i: "unsupported")
        outs[("meta", "b4-run1", "v1")]["findings"][0]["support_calls"] = [
            "supported", "unsupported"]
        result = d3_gate.score(self.manifest, labels, outs)
        self.assertEqual(result["tallies"]["meta/v1"]["splits"], 1)


class RelativeStateDirs(unittest.TestCase):

    def test_relative_state_dir_resolves_against_the_brief_location(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            state = repo / "eval" / "brief-frozen-a2"
            state.mkdir(parents=True)
            (state / "receipts.jsonl").write_text("")
            brief = repo / "eval" / "brief-frozen.json"
            got = d3_gate.resolve_state_dir(
                brief, {"state_dir": "eval\\brief-frozen-a2"})
            self.assertEqual(Path(got), state.resolve())
            with self.assertRaises(SystemExit):
                d3_gate.resolve_state_dir(brief, {"state_dir": "eval/nope"})


class RestoredB2Brief(unittest.TestCase):

    def test_restored_brief_points_at_the_original_state_and_passes_d1(self):
        record = json.loads((REPO / d3_gate.B2_ORIGINAL_FILE).read_text())
        ev = record["findings"][0]["evidence"][0]
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            state = base / "brief-frozen"
            state.mkdir()
            out = base / "gate"
            out.mkdir()
            with self.assertRaises(SystemExit):
                d3_gate.b2_original_brief(state, out)
            # A stand-in snapshot stored under the recorded hash, fetched
            # by task brief-frozen, as eval\\brief-frozen holds on the PC.
            (state / "snapshots").mkdir()
            snap = {"url": ev["ref"], "final_url": ev["ref"],
                    "text": "IBM Quantum roadmap. " + ev["quote"]}
            (state / "snapshots" / f"{ev['snapshot']}.json").write_text(
                json.dumps(snap))
            path = d3_gate.b2_original_brief(state, out)
            brief = json.loads(path.read_text())
            self.assertEqual(brief["task_id"], "brief-frozen")
            self.assertEqual(Path(brief["state_dir"]), state.resolve())
            self.assertEqual(d3_gate.gate_facts(brief)[0]["claim"],
                             record["findings"][0]["claim"])
            ctx = evidence_context(ev, state)
            self.assertIn("[[" + ev["quote"] + "]]", ctx)
            # Marked as reconstructed in the items and on the sheet.
            run1 = _fetched_brief(base, "run1", {
                NODE: "27.0.0 April 2027", PEP:
                "3.16.0 final: Tuesday, 2027-10-05"}, [])
            receipts = ReceiptStore(state / "receipts.jsonl")
            begun = receipts.begin(agent_id="spec", task_id="brief-frozen",
                                   action="tool_call", tool="fetch_url",
                                   detail={"args": {"url": ev["ref"]}})
            receipts.settle(begun["seq"], 0, detail={
                "snapshot": ev["snapshot"], "final_url": ev["ref"]})
            manifest = d3_gate.collect({"b4-run1": str(run1),
                                        "b4-run2": str(run1),
                                        "b2-frozen": str(path)}, out)
            fact = next(i for i in manifest["items"]
                        if i["source"] == "b2-frozen" and i["kind"] == "fact")
            self.assertEqual(fact["reconstructed_from"],
                             d3_gate.B2_ORIGINAL_FILE)
            self.assertIn("RECONSTRUCTED", d3_gate.label_sheet(manifest))

    def test_record_matches_the_b2_demo_doc(self):
        record = json.loads((REPO / d3_gate.B2_ORIGINAL_FILE).read_text())
        doc = " ".join((REPO / "docs" / "demos" / "B2.md").read_text(
            encoding="utf-8").split())
        f = record["findings"][0]
        self.assertIn(f["claim"], doc)
        self.assertIn(f["evidence"][0]["quote"], doc)
        self.assertIn(f["evidence"][0]["snapshot"], doc)


class VerifyModeAllowsFactOnlyGateSources(unittest.TestCase):

    def test_flag_is_parsed(self):
        # --live without keys refuses later; here only the parser matters.
        import argparse  # noqa: F401
        src = (REPO / "eval" / "run_research.py").read_text()
        self.assertIn("--allow-no-plants", src)
        self.assertIn("--support-version", src)


if __name__ == "__main__":
    unittest.main()
