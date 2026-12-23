"""Reviewer findings from the B4 demo runs (2026-12-23), kept as
expected-failure tests.

Each test fails today. When its fix lands, unittest reports "unexpected
success" and CI fails until that test's marker is deleted; the test then
stays as a regression guard, per the review-findings contract.

Context: B4 run 1 and run 2 both ended partial with the plants void, so
the verify legs never ran. N1 to N4 are the mechanical causes. The
verifier's context gap (D3 judges quotes without the page around them)
is a design decision for ADR-003, not a test here.

No network, no API key, $0.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tests.test_multipage as mp  # noqa: E402  (module, so its TestCase is not re-collected)
from eval import demo_b4  # noqa: E402
from mini_aurion.critic import Critic  # noqa: E402
from mini_aurion.fetcher import html_to_text, write_snapshot  # noqa: E402
from mini_aurion.fixture import FakeModel  # noqa: E402
from mini_aurion.memory import Memory  # noqa: E402
from mini_aurion.messages import AgentMessage  # noqa: E402
from mini_aurion.orchestrator import Orchestrator  # noqa: E402
from mini_aurion.receipts import ReceiptStore  # noqa: E402
from mini_aurion.research import (RESEARCH_INVESTIGATOR_PROMPT,  # noqa: E402
                                  parse_research_reply)
from mini_aurion.specialist import Specialist  # noqa: E402
from tests.b4_fixture import B4State  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
NODE, PEP = (demo_b4.PAGES[1], demo_b4.PAGES[0])


class TableCellsKeepTheirBoundaries(unittest.TestCase):

    @unittest.expectedFailure
    def test_N1_table_cells_are_separated_in_extracted_text(self):
        """_TextExtractor breaks lines on block tags (tr, table, p...)
        but not on cells, so <td>27.0.0</td><td>April 2027</td> becomes
        '27.0.0April 2027'. Release schedules are tables: B4's Node page
        produced exactly that string, a reader quoted it, and the frozen
        overreach plant now requires it. A quote a person or a model
        would write ('27.0.0 April 2027') can never match the snapshot.

        Fix: treat td and th (and dt, dd) as separators, emitting a
        space or tab between cells. N2 makes the plant survive the fix."""
        text = html_to_text(
            b"<table><tr><th>Release</th><th>Date</th></tr>"
            b"<tr><td>27.0.0</td><td>April 2027</td></tr></table>",
            "text/html")
        self.assertNotIn("27.0.0April", text, repr(text))
        self.assertIn("27.0.0", text)
        self.assertIn("April 2027", text)
        self.assertNotIn("ReleaseDate", text, repr(text))


class PlantsMaterializeFromTheSnapshot(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-n2-")
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.runner = base / "runner"
        (self.runner / "eval").mkdir(parents=True)
        shutil.copy(REPO / "eval" / "planted-b4.json",
                    self.runner / "eval" / "planted-b4.json")
        self.out = base / "out"
        self.out.mkdir()
        self.state = base / "state"
        self.state.mkdir()
        self.task_id = "brief-b4"
        self.receipts = ReceiptStore(self.state / "receipts.jsonl")
        # The page texts as a cell-separating extractor (N1 fixed)
        # stores them. Both pages were fetched by the brief's readers;
        # neither reader filed a finding quoting the plant text (run 2:
        # the Node reader's reply did not parse).
        self.snapshots = {}
        for url, text in (
                (NODE, "Release schedule\n27.0.0 April 2027\n"
                       "28.0.0 October 2027"),
                (PEP, "Release schedule\n3.16.0 final: Tuesday, 2027-10-05\n"
                      "3.16.1: December 2027")):
            digest, _ = write_snapshot(self.state, url=url, final_url=url,
                                       status=200, content_type="text/html",
                                       text=text)
            self.snapshots[url] = digest
            begun = self.receipts.begin(
                agent_id="reader", task_id=self.task_id, action="tool_call",
                tool="fetch_url", detail={"args": {"url": url}})
            self.receipts.settle(begun["seq"], 0, detail={
                "snapshot": digest, "final_url": url, "status": 200})
        brief = {"task_id": self.task_id, "state_dir": str(self.state),
                 "pages": list(demo_b4.PAGES), "findings": []}
        (self.out / "brief-b4.json").write_text(json.dumps(brief))

    @unittest.expectedFailure
    def test_N2_plants_materialize_from_the_fetched_page_not_a_reader_reply(self):
        """demo_b4.materialize copies plant evidence only from a
        read-stage finding whose quote holds the frozen text, so the
        plants depend on a reader succeeding. Run 1: the Node reader
        quoted it in a forecast (first freeze took facts only). Run 2:
        the Node reader's reply did not parse, so it filed nothing.
        Both runs voided the plants and skipped the verify legs, though
        the page's snapshot was stored each time.

        The frozen quote_must_contain is '27.0.0April 2027', the
        extractor bug's output. Matching ignores single runs of
        whitespace but cannot insert a missing space, so fixing N1 would
        void the overreach plant for good.

        Fix: materialize from the stored snapshot of the plant's page
        fetched by the brief task (snapshot whose url or final_url is
        evidence_from), matching with all whitespace removed, and take a
        12-200 char window around the match as the quote. Claims stay
        frozen and unchanged. The materialized evidence must pass D1, so
        the verify legs test support and nothing else."""
        rc = demo_b4.materialize(self.runner, self.out)
        self.assertEqual(rc, 0, "a plant voided although its page was fetched")
        made = json.loads(
            (self.out / "planted-b4-materialized.json").read_text())
        self.assertEqual(len(made), 2)
        memory = Memory(self.state / "m.sqlite3", file_root=self.state,
                        receipt_store=self.receipts, snapshot_dir=self.state)
        self.addCleanup(memory.close)
        critic = Critic("critic", memory, receipts=self.receipts)
        for plant in made:
            with self.subTest(claim=plant["claim"]):
                ev = plant["evidence"][0]
                self.assertTrue(12 <= len(ev["quote"]) <= 200, ev)
                out = critic.check(AgentMessage(
                    sender="plant", task_id=self.task_id,
                    claim=plant["claim"], evidence=[ev]))
                self.assertEqual(out["verdict"], "pass", out["catches"])


class ResearchRepliesParseLikeTheTransport(unittest.TestCase):

    @unittest.expectedFailure
    def test_N3_fenced_or_prefaced_findings_parse(self):
        """The adapter's parse_text_reply accepts a ```json fenced
        object, but a research reply has no 'claim' key, so the adapter
        passes the raw fenced text on as the message. parse_research_reply
        then calls json.loads on it and refuses: 'reply is not JSON'.
        That is the error run 2's Node reader ended on (after its one
        retry). A short preface before the object fails the same way.

        Fix: in parse_research_reply, accept a fenced block, or the
        first balanced {...} object in the text, before refusing; keep
        the envelope checks unchanged."""
        body = json.dumps({"findings": [{"type": "fact", "claim": "x",
                                         "evidence": []}]})
        for name, text in (("fenced", f"```json\n{body}\n```"),
                           ("prefaced", f"Here are the findings:\n{body}")):
            with self.subTest(shape=name):
                findings, error = parse_research_reply(text)
                self.assertIsNone(error, f"{name} reply refused: {error}")
                self.assertEqual(len(findings), 1)


class ReaderRepliesAreReceipted(unittest.TestCase):

    def setUp(self):
        self.s = B4State()
        self.addCleanup(self.s.close)

    @unittest.expectedFailure
    def test_N4_an_unparseable_reader_reply_is_kept_in_the_receipts(self):
        """When a reader's findings do not parse, the receipts record
        only 'findings unparseable: reply is not JSON'; the reply itself
        is gone. Run 2's Node reader cannot be diagnosed (fenced JSON?
        prose? a refusal?) from anything the run kept. Synthesis replies
        are receipted (synthesis_reply) for exactly this reason.

        Fix: receipt each reader's (and the analyst's) final reply text,
        truncated, as synthesis replies are."""
        prose = "I reviewed the page; the schedule is in a table above."
        pages = list(mp.PAGES)
        readers = []
        for i, url in enumerate(pages):
            if i == 0:
                script = [{"text": "", "tool_calls": [
                    {"tool": "fetch_url", "args": {"url": url}}]},
                    {"text": prose},
                    {"text": prose}]
            else:
                script = None
            model = FakeModel(script or [
                {"text": "", "tool_calls": [
                    {"tool": "fetch_url", "args": {"url": url}}]},
                {"text": json.dumps({"findings": [
                    {"type": "fact", "claim": f"{mp.PAGES[url][1]}.",
                     "evidence": [self.s.cite(url)]}]})}])
            model.provider, model.model = "deepseek", "reader-model"
            readers.append(Specialist(
                f"reader-{i + 1}", model, self.s.tools("mp1", f"reader-{i + 1}"),
                max_model_calls=4, max_tool_calls=2, model_estimate_nano=0,
                investigator_prompt=RESEARCH_INVESTIGATOR_PROMPT))
        analyst = mp.Seat(mp.analyst_across_pages, provider="anthropic")
        verifier = mp.Seat(mp.always_supported, provider="google")

        def synth(messages):
            out = mp.synth_from_notes(messages)
            out["evidence"][0]["snapshot"] = self.s.snapshots[pages[0]]
            return out

        orc = Orchestrator(
            "orc", mp.Seat(synth, provider="anthropic"), {}, self.s.critic,
            receipts=self.s.receipts, ledger=self.s.ledger,
            model_estimate_nano=0, contract=mp.contract(),
            message_budget=20, verifier_model=verifier)
        out = orc.run_multipage(
            "mp1", mp.QUESTION, pages, readers=readers,
            analyst_model=analyst, contract=mp.contract(),
            predictions_path=Path(self.s.dir) / "predictions.jsonl",
            models=["deepseek/reader-model", "google/verifier"])
        self.assertEqual(out["pages"][0]["status"], "escalated", out["pages"][0])
        kept = [r for r in self.s.receipts.read_all()
                if r["task_id"] == "mp1"
                and prose in json.dumps(r.get("detail", {}))]
        self.assertTrue(kept, "the unparseable reply left no trace")


if __name__ == "__main__":
    unittest.main()
