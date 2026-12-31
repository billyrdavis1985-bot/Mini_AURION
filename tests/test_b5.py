"""B5 usefulness benchmark: frozen-page replay, question checks, the key
grader, arms B and C, the judge, and the pre-registered rules. $0, no
network: fixture seats stand in for providers."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval import b5  # noqa: E402
from eval.run_research import multipage_mode  # noqa: E402
from mini_aurion.fetcher import (FetchError, ReplayBackend,  # noqa: E402
                                 load_frozen_pages, write_snapshot)
from tests.b4_fixture import PAGES  # noqa: E402
from tests.test_multipage import Seat  # noqa: E402
from tests.test_multipage_runner import FakeRouter  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
U1, U2 = "https://example.org/one", "https://example.org/two"
TEXT1 = "Release calendar\nAlpha 2.0 is expected in April 2027.\nEnd."
TEXT2 = "Beta schedule\nBeta 5.0 final: 2027-10-05.\nEnd."


def make_frozen(root: Path, pages: dict) -> Path:
    frozen = root / "frozen"
    manifest = {}
    for url, text in pages.items():
        digest, _ = write_snapshot(frozen, url=url, final_url=url,
                                   status=200, content_type="text/html",
                                   text=text, title="")
        manifest[url] = digest
    (frozen / "pages.json").write_text(json.dumps({"pages": manifest}))
    return frozen


def question(qid="q01", kind="agree", key=None, pages=(U1, U2)):
    return {"id": qid, "kind": kind, "question": "Which ships first?",
            "pages": list(pages),
            "key": key or {"items": [["Alpha"], ["Beta"]],
                           "order": [[0], [1]]}}


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.frozen = make_frozen(self.root, {U1: TEXT1, U2: TEXT2})

    def test_replay_serves_frozen_bytes_under_the_frozen_hash(self):
        run = self.root / "run"
        backend = ReplayBackend(run, self.frozen)
        out = backend.call("fetch_url", {"url": U1})
        self.assertEqual(out["text"], TEXT1)
        copied = run / "snapshots" / f"{out['snapshot']}.json"
        self.assertEqual(hashlib.sha256(copied.read_bytes()).hexdigest(),
                         out["snapshot"])
        self.assertTrue(backend.last_receipt_detail["replay"])
        self.assertFalse(backend.allow_private)

    def test_url_outside_the_set_refuses(self):
        backend = ReplayBackend(self.root / "run", self.frozen)
        with self.assertRaises(FetchError) as ctx:
            backend.call("fetch_url", {"url": "https://example.org/x"})
        self.assertEqual(ctx.exception.code, "FETCH_NOT_FROZEN")

    def test_tampered_snapshot_refuses(self):
        digest = load_frozen_pages(self.frozen)[U1]
        path = self.frozen / "snapshots" / f"{digest}.json"
        path.write_text(path.read_text().replace("April", "March"))
        with self.assertRaises(FetchError):
            load_frozen_pages(self.frozen)

    def test_missing_manifest_refuses(self):
        with self.assertRaises(FetchError):
            load_frozen_pages(self.root)


class ArmAReplayTests(unittest.TestCase):
    """Arm A is the B4 runner with a ReplayBackend: same brief, no web,
    and the synthesis citations now saved in the brief."""

    def test_multipage_brief_from_frozen_pages(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5a-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        frozen = make_frozen(root, {u: v[0] for u, v in PAGES.items()})
        out = root / "brief.json"
        args = argparse.Namespace(
            question="Which vendor has the nearest dated milestone?",
            pages=list(PAGES), out=str(out), cap_usd="1.00",
            routing="fixture", task_id=None, max_tools=2, max_models=4)
        with redirect_stdout(io.StringIO()):
            code = multipage_mode(
                args, "fixturehead", router_factory=FakeRouter,
                backend_factory=lambda sd: ReplayBackend(sd, frozen))
        self.assertEqual(code, 0)
        brief = json.loads(out.read_text())
        self.assertEqual([p["status"] for p in brief["page_results"]],
                         ["read"] * 3)
        self.assertIn("evidence", brief)
        record = b5.normalize_arm_a(brief)
        self.assertEqual(record["status"], "ok")
        self.assertEqual(record["answer"], "")  # fixture never synthesizes
        self.assertEqual(record["probability"], 0.4)


class QuestionTests(unittest.TestCase):
    def test_candidates_file_is_a_valid_draft_not_a_frozen_set(self):
        data = json.loads((REPO / "eval" / "b5-candidates.json").read_text())
        self.assertEqual(b5.check_questions(data, frozen=False), [])
        problems = b5.check_questions(data, frozen=True)
        self.assertTrue(any("frozen" in p for p in problems))
        self.assertTrue(any("mix" in p for p in problems))

    def test_frozen_set_needs_the_mix_and_the_keys(self):
        qs = []
        n = 1
        for kind, count in b5.MIX.items():
            for _ in range(count):
                key = {"forecast": {"resolved": None, "criterion": "x"},
                       "absent": {"abstain": True}}.get(
                    kind, {"items": ["a"]})
                qs.append(question(f"q{n:02d}", kind, key))
                n += 1
        data = {"version": b5.QUESTIONS_VERSION, "status": "frozen",
                "questions": qs}
        self.assertEqual(b5.check_questions(data, frozen=True), [])
        qs[0]["key"] = {"items": []}
        self.assertTrue(b5.check_questions(data, frozen=True))
        qs[0]["key"] = {"items": ["a", "b"], "order": [[0]]}
        self.assertTrue(any("order" in p for p in
                            b5.check_questions(data, frozen=True)))

    def test_page_count_and_ids(self):
        data = {"version": b5.QUESTIONS_VERSION, "questions": [
            question(pages=(U1,)), question("x1")]}
        problems = b5.check_questions(data, frozen=False)
        self.assertTrue(any("pages" in p for p in problems))
        self.assertTrue(any("bad id" in p for p in problems))


class GraderTests(unittest.TestCase):
    def test_items_and_order(self):
        q = question()
        self.assertTrue(b5.grade(q, {"answer": "Alpha in April, then Beta"
                                     " in October."})["correct"])
        self.assertFalse(b5.grade(q, {"answer": "Beta, then Alpha"}
                                  )["correct"])
        self.assertFalse(b5.grade(q, {"answer": "Alpha only"})["correct"])

    def test_group_order_leaves_a_tie_unordered(self):
        q = question(key={"items": ["BoJ", "ECB", "BoE"],
                          "order": [[0], [1, 2]]})
        for text in ("BoJ first, then BoE and ECB together",
                     "BoJ first, then ECB and BoE together"):
            self.assertTrue(b5.grade(q, {"answer": text})["correct"], text)

    def test_spelling_and_dash_normalization(self):
        q = question(key={"items": [["March 16-17"]]})
        self.assertTrue(b5.grade(q, {"answer": "March\u00a016\u201317"}
                                 )["correct"])

    def test_absent_needs_an_abstention_and_no_forbidden_item(self):
        q = question(kind="absent", key={"abstain": True,
                                         "forbidden": [["3.75"]]})
        self.assertTrue(b5.grade(q, {"answer": "CANNOT_ANSWER: no page"
                                     " gives the outcome."})["correct"])
        self.assertTrue(b5.grade(q, {"answer": ""})["correct"])
        self.assertFalse(b5.grade(q, {"answer": "They set 3.50-3.75."}
                                  )["correct"])
        self.assertFalse(b5.grade(q, {"answer": "Rates rose."})["correct"])

    def test_forecast_pending_then_by_lean(self):
        q = question(kind="forecast", key={"resolved": None,
                                           "criterion": "x"})
        self.assertIsNone(b5.grade(q, {"probability": 0.7})["correct"])
        q["key"]["resolved"] = False
        self.assertTrue(b5.grade(q, {"probability": 0.2})["correct"])
        self.assertFalse(b5.grade(q, {"probability": 0.7})["correct"])
        self.assertFalse(b5.grade(q, {"probability": None})["correct"])


def json_seat(fn, provider="meta", model="muse"):
    return Seat(lambda m: json.dumps(fn(m)), provider, model)


class ArmTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5arm-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.frozen = make_frozen(self.root, {U1: TEXT1, U2: TEXT2})
        self.q = question()
        self.pages = b5.page_texts(self.q, self.frozen)

    def meter(self, name="m"):
        meter = b5.Meter(self.root / name, "b5-test", 10 ** 9)
        self.addCleanup(meter.close)
        return meter

    def test_arm_c_one_call_pages_as_separate_messages(self):
        seat = json_seat(lambda m: {"answer": "Alpha, then Beta.",
                                    "quotes": [{"page": 1, "quote": "x"}],
                                    "probability": None})
        meter = self.meter()
        record = b5.run_arm_c(self.q, self.pages, seat, meter)
        self.assertEqual(record["answer"], "Alpha, then Beta.")
        self.assertEqual(record["quotes"][0]["url"], U1)
        self.assertEqual(len(seat.seen), 1)
        self.assertEqual([m["role"] for m in seat.seen[0]],
                         ["question", "page 1", "page 2"])
        self.assertEqual(seat.systems[0], b5.ARM_C_PROMPT)
        calls = [r for r in meter.receipts.read_all()
                 if r["action"] == "model_call"]
        self.assertEqual(calls[0]["detail"]["role"], "arm-c")

    def test_arm_b_revises_once_then_drops_a_failing_claim(self):
        good = {"claim": "Alpha is expected in April 2027.",
                "quotes": [{"page": 1, "quote":
                            "Alpha 2.0 is expected in April 2027."}]}
        bad = {"claim": "Beta ships in October.",
               "quotes": [{"page": 2, "quote": "Beta ships October"}]}
        replies = [{"answer": "Alpha first.", "claims": [good, bad]},
                   {"answer": "Alpha first.", "claims": [good, bad],
                    "probability": 0.9}]
        seat = json_seat(lambda m: replies.pop(0))
        record = b5.run_arm_b(self.q, self.pages, seat, self.meter())
        self.assertEqual(len(seat.seen), 2)
        self.assertIn("Beta ships October", seat.seen[1][-1]["text"])
        self.assertTrue(record["revised"])
        self.assertEqual(record["claims_kept"], 1)
        self.assertEqual(record["claims_dropped"], 1)
        self.assertEqual(record["probability"], 0.9)
        self.assertEqual([q["url"] for q in record["quotes"]], [U1])

    def test_arm_b_clean_reply_needs_no_revision(self):
        seat = json_seat(lambda m: {"answer": "Alpha.", "claims": [{
            "claim": "Alpha in April.", "quotes": [{
                "page": 1, "quote": "Alpha 2.0 is expected in April"}]}]})
        record = b5.run_arm_b(self.q, self.pages, seat, self.meter())
        self.assertEqual(len(seat.seen), 1)
        self.assertFalse(record["revised"])

    def test_non_json_reply_answers_nothing(self):
        seat = Seat(lambda m: "I think Alpha.", "meta", "muse")
        record = b5.run_arm_c(self.q, self.pages, seat, self.meter())
        self.assertEqual(record["answer"], "")
        self.assertIn("not JSON", record["note"])


class BatchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5run-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.frozen = make_frozen(self.root, {U1: TEXT1, U2: TEXT2})
        self.qfile = self.root / "q.json"
        self.qfile.write_text(json.dumps({
            "version": b5.QUESTIONS_VERSION, "status": "draft",
            "questions": [question("q01"), question("q02")]}))

    def args(self, **kw):
        base = dict(arm="C", questions=str(self.qfile),
                    frozen=str(self.frozen), out=str(self.root / "res"),
                    routing="fixture", repeats=2, cap_usd="1.50",
                    batch_cap_usd="10.00", only=None, pilot=True)
        base.update(kw)
        return argparse.Namespace(**base)

    def run_batch(self, seat, **kw):
        with redirect_stdout(io.StringIO()) as buf:
            code = b5.run_batch(self.args(**kw), model_factory=lambda: seat)
        return code, buf.getvalue()

    def test_runs_every_question_and_repeat_then_resumes(self):
        seat = json_seat(lambda m: {"answer": "Alpha, then Beta."})
        code, _ = self.run_batch(seat)
        self.assertEqual(code, 0)
        files = sorted((self.root / "res" / "C").glob("q??-r?.json"))
        self.assertEqual([f.name for f in files],
                         ["q01-r1.json", "q01-r2.json", "q02-r1.json",
                          "q02-r2.json"])
        record = json.loads(files[0].read_text())
        self.assertEqual(record["prompt"], b5.ARM_C_VERSION)
        calls = len(seat.seen)
        self.run_batch(seat)
        self.assertEqual(len(seat.seen), calls)  # valid runs kept

    def test_draft_set_refused_without_pilot(self):
        with self.assertRaises(b5.B5Error):
            self.run_batch(json_seat(lambda m: {}), pilot=False)

    def test_batch_cap_stops_before_a_run_could_break_it(self):
        code, printed = self.run_batch(json_seat(lambda m: {}),
                                       batch_cap_usd="1.00")
        self.assertEqual(code, 2)
        self.assertIn("batch cap", printed)

    def test_unfrozen_page_refuses_before_any_call(self):
        q = question("q03", pages=(U1, "https://example.org/missing"))
        data = json.loads(self.qfile.read_text())
        data["questions"].append(q)
        self.qfile.write_text(json.dumps(data))
        seat = json_seat(lambda m: {})
        with self.assertRaises(b5.B5Error):
            self.run_batch(seat)
        self.assertEqual(seat.seen, [])

    def test_model_error_is_an_invalid_run(self):
        def boom(_m):
            raise RuntimeError("provider down")
        code, _ = self.run_batch(Seat(boom, "meta", "muse"), repeats=1,
                                 only="q01")
        record = json.loads((self.root / "res" / "C" / "q01-r1.json"
                             ).read_text())
        self.assertEqual(record["status"], "invalid")
        self.assertEqual(record["cause"], "error")


class JudgeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5judge-")
        self.addCleanup(tmp.cleanup)
        self.res = Path(tmp.name)
        (self.res / "B").mkdir()
        self.path = self.res / "B" / "q01-r1.json"
        self.path.write_text(json.dumps({
            "status": "ok", "arm": "B", "qid": "q01", "repeat": 1,
            "answer": "Alpha is scheduled for April.",
            "quotes": [{"url": U1, "quote": "Alpha 2.0 is expected"}]}))

    def test_judge_writes_statements(self):
        seat = json_seat(lambda m: {"statements": [
            {"text": "Alpha is scheduled for April.",
             "verdict": "OVERSTATED", "why": "expected, not scheduled"},
            {"text": "junk", "verdict": "MAYBE"}]}, provider="google")
        args = argparse.Namespace(results=str(self.res), routing="x",
                                  arm_routing="x", batch_cap_usd="1.00")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(b5.judge_batch(args, model_factory=lambda:
                                            seat), 0)
        record = json.loads(self.path.read_text())
        self.assertEqual([s["verdict"] for s in
                          record["judge"]["statements"]], ["OVERSTATED"])
        self.assertIn("Alpha 2.0 is expected", seat.seen[0][1]["text"])
        self.assertEqual(seat.systems[0], b5.JUDGE_PROMPT)

    def test_judge_on_an_arm_provider_refuses(self):
        args = argparse.Namespace(
            results=str(self.res),
            routing=str(REPO / "eval" / "routing-b4.json"),
            arm_routing=str(REPO / "eval" / "routing-b4.json"),
            batch_cap_usd="1.00")
        with self.assertRaises(b5.B5Error) as ctx:
            b5.judge_batch(args)
        self.assertEqual(ctx.exception.code, "JUDGE_NOT_NEUTRAL")

    def test_judge_tables_name_unused_providers(self):
        used = b5.arm_providers(str(REPO / "eval" / "routing-b4.json"))
        for name in ("anthropic", "openai", "google"):
            table = REPO / "eval" / f"routing-b5-judge-{name}.json"
            self.assertFalse(b5.arm_providers(str(table)) & used, name)

    def test_label_sheet_and_agreement(self):
        record = json.loads(self.path.read_text())
        record["judge"] = {"statements": [
            {"text": "a", "verdict": "SUPPORTED"},
            {"text": "b", "verdict": "UNSUPPORTED"}]}
        self.path.write_text(json.dumps(record))
        rows = b5.label_sheet(self.res)
        self.assertEqual(len(rows), 2)
        # The operator says U to both: agrees on b, disagrees on a.
        labels = [dict(r, label="U") for r in rows]
        self.assertEqual(b5.judge_agreement(labels), b5.Decimal("0.5"))


def arm(correct, rate=0.1, usd=1.0, valid=30, pending=0):
    return {"valid": valid, "correct": correct, "pending": pending,
            "claim_rate": rate,
            "usd_per_correct": usd / correct if correct else None}


class RuleTests(unittest.TestCase):
    def test_workflow_helps_by_four(self):
        out = b5.decide({"A": arm(24), "B": arm(20), "C": arm(15)}, True)
        self.assertEqual(out[0], "Workflow helps")
        self.assertNotIn("Machinery not paying", out)

    def test_workflow_helps_on_claims_at_equal_correctness(self):
        out = b5.decide({"A": arm(21, 0.05), "B": arm(20, 0.2),
                         "C": arm(15)}, True)
        self.assertEqual(out[0], "Workflow helps")

    def test_claim_clause_unavailable_when_judge_unchecked(self):
        out = b5.decide({"A": arm(21, 0.05), "B": arm(20, 0.2),
                         "C": arm(15)}, False)
        self.assertEqual(out[0], "No difference shown")
        self.assertTrue(any("not reported" in line for line in out))

    def test_simpler_is_better_and_machinery_not_paying(self):
        out = b5.decide({"A": arm(15), "B": arm(20), "C": arm(18)}, True)
        self.assertEqual(out[0], "Simpler is better")
        self.assertIn("Machinery not paying", out)

    def test_cost_threshold(self):
        out = b5.decide({"A": arm(24, usd=30), "B": arm(20, usd=1),
                         "C": arm(15)}, True)
        self.assertTrue(any(line.startswith("Cost not worth it")
                            for line in out))

    def test_no_verdict_until_thirty_valid_and_resolved(self):
        self.assertIn("no verdict", b5.decide(
            {"A": arm(20, valid=29), "B": arm(20), "C": arm(20)}, True)[0])
        self.assertIn("not resolved", b5.decide(
            {"A": arm(20, pending=3), "B": arm(20), "C": arm(20)}, True)[0])

    def test_score_reads_result_files(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b5score-")
        self.addCleanup(tmp.cleanup)
        res = Path(tmp.name)
        q = question()
        for a, answer in (("A", "Alpha then Beta"), ("B", "Beta then Alpha"),
                          ("C", "")):
            (res / a).mkdir()
            (res / a / "q01-r1.json").write_text(json.dumps({
                "status": "ok", "qid": "q01", "repeat": 1, "answer": answer,
                "spent_nano": 500_000_000, "wall_ms": 2000,
                "judge": {"statements": [
                    {"text": "x", "verdict": "SUPPORTED"},
                    {"text": "y", "verdict": "OVERSTATED"}]}}))
        result = b5.score([q], res)
        self.assertEqual(result["arms"]["A"]["correct"], 1)
        self.assertEqual(result["arms"]["B"]["correct"], 0)
        self.assertEqual(result["arms"]["A"]["claim_rate"], 0.5)
        self.assertEqual(result["arms"]["A"]["usd_per_correct"], 0.5)
        self.assertIn("no verdict", result["verdict"][0])
        with redirect_stdout(io.StringIO()) as buf:
            b5.print_score(result)
        self.assertIn("| A | 1/1 | 1 |", buf.getvalue())


class NormalizeATests(unittest.TestCase):
    def test_synthesis_is_the_answer_and_its_citations_the_quotes(self):
        brief = {"status": "complete", "synthesized": True,
                 "text": "Alpha is expected first.",
                 "evidence": [{"ref": U1, "quote": "Alpha 2.0 is expected"}],
                 "findings": [{"type": "forecast", "critic": "pass",
                               "support": "unsupported", "probability": 0.3},
                              {"type": "forecast", "critic": "pass",
                               "support": "supported", "probability": 0.8}]}
        record = b5.normalize_arm_a(brief)
        self.assertEqual(record["answer"], "Alpha is expected first.")
        self.assertEqual(record["quotes"][0]["url"], U1)
        self.assertEqual(record["probability"], 0.8)

    def test_unsynthesized_brief_answers_nothing(self):
        record = b5.normalize_arm_a({"status": "partial",
                                     "synthesized": False,
                                     "text": "fallback", "findings": []})
        self.assertEqual(record["answer"], "")

    def test_invalid_brief_is_an_invalid_run(self):
        self.assertEqual(b5.normalize_arm_a(
            {"status": "invalid", "cause": "cap"})["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
