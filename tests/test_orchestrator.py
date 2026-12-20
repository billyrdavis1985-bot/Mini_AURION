import json
import os
import tempfile
import unittest

from mini_aurion.contract import Criterion, TaskContract
from mini_aurion.critic import Critic
from mini_aurion.fixture import FakeModel, FakeTools
from mini_aurion.ledger import Ledger
from mini_aurion.memory import Memory
from mini_aurion.messages import AgentMessage
from mini_aurion.orchestrator import (Orchestrator, SYNTH_SYSTEM_PROMPT,
                                     SYNTH_VERSION, render_synth_note)
from mini_aurion.receipts import ReceiptStore
from mini_aurion.specialist import Specialist
from mini_aurion.tools import ToolRegistry, ToolWrapper

CAPS = {"task_cap_nano": 100_000, "daily_cap_nano": 500_000,
        "global_cap_nano": 1_000_000}
GOOD_EVIDENCE = [{"kind": "file", "ref": "a.txt:1",
 "quote": "real file content"}]


def plan(*subtasks):
    return {"text": "plan", "subtasks": list(subtasks)}


def answer(text, evidence=None):
    return {"text": text, "evidence": evidence or GOOD_EVIDENCE,
            "confidence": 0.9}


def contract(ids=("A1", "A2"), decompose=True):
    # Planner-path contract: decomposition is opt-in, and these tests
    # exercise the planner, so they opt in. decompose=False is covered
    # by its own tests below.
    return TaskContract(contract_id="t", version=1, goal="g",
                        deliverable="d",
                        acceptance=tuple(Criterion(i, "mechanical", i)
                                         for i in ids),
                        decompose=decompose)


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ma-orc-")
        self.root = os.path.join(self.tmp.name, "corpus")
        os.mkdir(self.root)
        with open(os.path.join(self.root, "a.txt"), "w") as fh:
            fh.write("real file content here")
        self.receipts = ReceiptStore(os.path.join(self.tmp.name, "r.jsonl"))
        self.ledger = Ledger(os.path.join(self.tmp.name, "l.sqlite3"), **CAPS)
        self.mem = Memory(os.path.join(self.tmp.name, "m.sqlite3"),
                          file_root=self.root,
                          mechanical_checks=frozenset({"critic"}))

    def tearDown(self):
        self.ledger.close()
        self.mem.close()
        self.tmp.cleanup()

    def build(self, plan_reply, spec_scripts, synth_text="done",
              budget=10, synth_evidence=None, contract=None,
              acceptance=(), planner_prompt=None, judge_prompt=None,
              judge_text="RELEVANT: answers it", verifier_model=None,
              routing_hash=None):
        synth = {"text": synth_text,
                 "evidence": synth_evidence
                 if synth_evidence is not None else GOOD_EVIDENCE}
        script = [plan_reply]
        if judge_prompt is not None:
            script.append({"text": judge_text})
        script.append(synth)
        orc_model = FakeModel(script)
        specialists = {}
        for name, script in spec_scripts.items():
            tools = ToolWrapper(ToolRegistry(), receipts=self.receipts,
                                ledger=self.ledger, stage="trusted",
                                task_id="t1", agent_id=name)
            specialists[name] = Specialist(name, FakeModel(script), tools,
                                                 model_estimate_nano=0)
        begun = self.receipts.begin(agent_id="spec", task_id="t1",
                                        action="tool_call", tool="read_file",
                                        detail={"args": {"path": "a.txt"}})
        self.receipts.settle(begun["seq"], 0)
        orc = Orchestrator("orc", orc_model, specialists,
                           Critic("critic", self.mem,
                                  receipts=self.receipts),
                           receipts=self.receipts,
                           ledger=self.ledger, message_budget=budget,
                           model_estimate_nano=0, contract=contract,
                           acceptance=acceptance,
                           planner_prompt=planner_prompt,
                           judge_prompt=judge_prompt,
                           verifier_model=verifier_model,
                           routing_hash=routing_hash)
        self.last_orc_model = orc_model
        return orc

    def test_happy_path_completes_with_combined_evidence(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"},
                 {"id": "s2", "brief": "b2", "specialist": "beta"}),
            {"alpha": [answer("A")], "beta": [answer("B")]},
            synth_text="A and B")
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["text"], "A and B")
        self.assertEqual(result["evidence"], GOOD_EVIDENCE)
        # verify() raises on any break and returns the receipt count.
        self.assertEqual(self.receipts.verify(), len(self.receipts.read_all()))
        actions = [r["action"] for r in self.receipts.read_all()]
        self.assertIn("task_start", actions)
        self.assertIn("task_end", actions)
        self.assertEqual(actions.count("delegate"), 2)

    def test_untagged_subtask_is_refused(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, contract=contract())
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "escalated")
        self.assertEqual(result["findings"][0]["status"], "refused")
        denied = [r for r in self.receipts.read_all()
                  if r["action"] == "delegate" and r["outcome"] == "denied"]
        self.assertEqual(len(denied), 1)

    def test_unknown_criterion_is_refused(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["AX"]}),
            {"alpha": [answer("A")]}, contract=contract())
        result = orc.run("t1", "question?")
        self.assertEqual(result["findings"][0]["status"], "refused")
        self.assertIn("AX", result["findings"][0]["reason"])

    def test_tagged_subtask_runs(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract())
        result = orc.run("t1", "question?")
        self.assertEqual(result["findings"][0]["status"], "accepted")

    def test_garbage_plan_falls_back_to_default(self):
        orc = self.build({"text": "plan"},
                         {"alpha": [answer("A")]}, contract=contract())
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["findings"][0]["subtask"], "s1")

    def test_all_refused_does_not_fall_back(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, contract=contract())
        result = orc.run("t1", "question?")
        self.assertEqual(
            [f["status"] for f in result["findings"]], ["refused"])

    def test_no_decompose_skips_planner(self):
        orc = self.build({"text": "ignored plan",
                          "evidence": GOOD_EVIDENCE},
                         {"alpha": [answer("A")]},
                         contract=contract(decompose=False))
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "complete")
        self.assertEqual([f["subtask"] for f in result["findings"]],
                         ["s1"])
        self.assertEqual(self.last_orc_model.calls, 1)
        # The single call is the synthesis, which carries the
        # shaped system prompt (synth-json milestone).
        self.assertEqual(self.last_orc_model.systems,
                         [SYNTH_SYSTEM_PROMPT])

    def test_no_decompose_still_enforces_acceptance(self):
        orc = self.build({"text": "ignored plan"},
                         {"alpha": [answer("A")]},
                         contract=contract(decompose=False),
                         acceptance=(("A1", lambda cand: False),))
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "partial")

    def test_planner_receives_prompt_and_contract(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract(),
            planner_prompt="PLAN")
        orc.run("t1", "question?")
        self.assertEqual(self.last_orc_model.systems[0], "PLAN")
        roles = [m.get("role") for m in self.last_orc_model.seen[0]]
        self.assertIn("contract", roles)
        text = " ".join(m.get("text", "")
                        for m in self.last_orc_model.seen[0])
        self.assertIn("A1", text)
        start = [r for r in self.receipts.read_all()
                 if r["action"] == "task_start"][0]
        self.assertTrue(start["detail"]["contract"].startswith("sha256:"))

    def test_failed_acceptance_downgrades_to_partial(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]},
            acceptance=(("A1", lambda cand: False),))
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "partial")
        end = [r for r in self.receipts.read_all()
               if r["action"] == "task_end"][-1]
        self.assertEqual(end["detail"]["acceptance"], {"A1": False})
        self.assertIn("A1", end["detail"]["note"])

    def test_passing_acceptance_keeps_complete(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]},
            acceptance=(("A1", lambda cand: True),))
        result = orc.run("t1", "question?")
        self.assertEqual(result["status"], "complete")

    def test_relevant_finding_is_kept(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract(),
            judge_prompt="J")
        result = orc.run("t1", "question?")
        self.assertEqual(result["findings"][0]["status"], "accepted")
        checks = [r for r in self.receipts.read_all()
                  if r["action"] == "relevance_check"]
        self.assertEqual(checks[0]["detail"]["verdict"], "relevant")

    def test_irrelevant_finding_is_flagged_and_excluded(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract(),
            judge_prompt="J", judge_text="IRRELEVANT: mere listing")
        result = orc.run("t1", "question?")
        self.assertEqual(result["findings"][0]["status"], "flagged")
        self.assertEqual(result["status"], "escalated")

    def test_unparseable_judge_reply_keeps_the_finding(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract(),
            judge_prompt="J", judge_text="maybe so")
        result = orc.run("t1", "question?")
        self.assertEqual(result["findings"][0]["status"], "accepted")
        checks = [r for r in self.receipts.read_all()
                  if r["action"] == "relevance_check"]
        self.assertEqual(checks[0]["detail"]["verdict"], "error")

    def test_judge_error_keeps_the_finding(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract(),
            judge_prompt="J")

        class Boom:
            def complete(self, *args, **kwargs):
                raise RuntimeError("boom")

        orc.model = Boom()
        msg = AgentMessage(sender="alpha", task_id="t1", claim="c",
                           evidence=[], confidence=0.5)
        self.assertFalse(orc._judge("t1", "q?", {"id": "s1"}, msg))
        checks = [r for r in self.receipts.read_all()
                  if r["action"] == "relevance_check"]
        self.assertEqual(checks[0]["detail"]["verdict"], "error")

    def test_delegate_receipts_carry_briefs(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha",
                  "criteria": ["A1"]}),
            {"alpha": [answer("A")]}, contract=contract())
        orc.run("t1", "question?")
        delegates = [r for r in self.receipts.read_all()
                     if r["action"] == "delegate"]
        self.assertEqual(delegates[0]["detail"]["brief"], "b1")

    def test_synthesis_sees_the_question(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]})
        orc.run("t1", "question?")
        synth_input = self.last_orc_model.seen[1]
        self.assertTrue(any(m.get("role") == "question"
                            and "question?" in m["text"]
                            for m in synth_input))

    def test_synthesis_gets_the_format_note(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]})
        orc.run("t1", "question?")
        synth_input = self.last_orc_model.seen[-1]
        formats = [m for m in synth_input if m.get("role") == "format"]
        self.assertEqual(len(formats), 1)
        self.assertIn("citation objects", formats[0]["text"])

    def test_critic_verdicts_are_receipted_with_claims(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]})
        orc.run("t1", "question?")
        checks = [r for r in self.receipts.read_all()
                  if r["action"] == "critic_check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["detail"]["verdict"], "pass")
        self.assertEqual(checks[0]["detail"]["claim"], "A")

    def test_failed_answer_gets_one_retry_then_accepts(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("bad",
                              [{"kind": "file", "ref": "ghost.txt"}]),
                       answer("good")]})
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["findings"][0]["status"], "accepted")
        self.assertEqual(result["findings"][0]["message"].claim, "good")

    def test_twice_failed_answer_escalates_to_partial(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"},
                 {"id": "s2", "brief": "b2", "specialist": "alpha"}),
            {"alpha": [answer("bad",
                              [{"kind": "file", "ref": "ghost.txt"}]),
                       answer("bad2",
                              [{"kind": "file", "ref": "ghost.txt"}]),
                       answer("good")]})
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        statuses = [f["status"] for f in result["findings"]]
        self.assertEqual(statuses, ["escalated", "accepted"])

    def test_specialist_escalation_yields_partial(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"},
                 {"id": "s2", "brief": "b2", "specialist": "alpha"}),
            {"alpha": [{"text": "CANNOT_VERIFY"}, answer("good")]})
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["findings"][0]["status"], "escalated")

    def test_message_budget_leaves_rest_unattempted(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"},
                 {"id": "s2", "brief": "b2", "specialist": "alpha"}),
            {"alpha": [answer("good")]},
            budget=1)
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["unattempted"], ["s2"])

    def test_nothing_accepted_escalates(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [{"text": "CANNOT_VERIFY"}]})
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "escalated")
        self.assertIn("CANNOT_VERIFY", result["text"])

    def test_unevidenced_synthesis_drops_to_partial(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("good")]},
            synth_text="good plus extra claims", synth_evidence=[])
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["text"].startswith("PARTIAL:"))
        self.assertIn("good", result["text"])
        self.assertNotIn("extra claims", result["text"])

    def test_synthesis_call_carries_the_shaped_system_prompt(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]})
        orc.run("t1", "question?")
        self.assertEqual(self.last_orc_model.systems[-1],
                         SYNTH_SYSTEM_PROMPT)
        self.assertIn('"evidence"', SYNTH_SYSTEM_PROMPT)
        self.assertIn("[mem_...]", SYNTH_SYSTEM_PROMPT)

    def test_shaped_synthesis_with_in_set_evidence_is_accepted(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]},
            synth_text="A, briefly")
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["text"], "A, briefly")
        self.assertFalse(result["text"].startswith("PARTIAL:"))

    def test_synthesis_notes_carry_their_citations(self):
        # F16: without the notes' citations the model has nothing
        # valid to cite. Each note message ends in a citations line
        # holding exactly the sources the note was verified on.
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]})
        orc.run("t1", "question?")
        notes = [m["text"] for m in self.last_orc_model.seen[-1]
                 if m.get("role") == "note"]
        self.assertEqual(len(notes), 1)
        self.assertRegex(notes[0], r"^\[mem_[0-9a-f]{16}\] A\n")
        line = notes[0].splitlines()[-1]
        self.assertTrue(line.startswith("citations: "))
        self.assertEqual(json.loads(line[len("citations: "):]),
                         GOOD_EVIDENCE)

    def test_render_synth_note_keeps_url_snapshot_and_drops_nulls(self):
        snap = "a" * 64
        text = render_synth_note({
            "id": "mem_0123456789abcdef", "text": "claim",
            "sources": [
                {"kind": "url", "ref": "https://x.test/p",
                 "quote": "quoted text here", "snapshot": snap},
                {"kind": "file", "ref": "a.txt:1",
                 "quote": "real file content", "snapshot": None},
                "not a source"]})
        cites = json.loads(text.splitlines()[-1][len("citations: "):])
        self.assertEqual(cites[0]["snapshot"], snap)
        self.assertNotIn("snapshot", cites[1])
        self.assertEqual(len(cites), 2)
        self.assertIn("snapshot", SYNTH_SYSTEM_PROMPT)
        self.assertTrue(SYNTH_VERSION.endswith(".v2"))

    def test_synthesis_reply_is_receipted(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, synth_text="x" * 5000,
            synth_evidence=[])
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        replies = [r for r in self.receipts.read_all()
                   if r["action"] == "synthesis_reply"]
        self.assertEqual(len(replies), 1)
        detail = replies[0]["detail"]
        self.assertEqual(detail["prompt_version"], SYNTH_VERSION)
        self.assertEqual(detail["text_chars"], 5000)
        self.assertEqual(len(detail["text"]), 2000)
        self.assertEqual(detail["evidence_items"], 0)

    def test_synthesis_citing_outside_notes_falls_back(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]},
            synth_text="A [mem_ffffffffffffffff]")
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["text"].startswith("PARTIAL:"))
        self.assertNotIn("ffffffffffffffff", result["text"])
        notes = [r["detail"].get("note", "")
                 for r in self.receipts.read_all()
                 if r["action"] == "task_end"]
        self.assertTrue(any("outside this task's verified set" in n
                            for n in notes))

    def test_synthesis_citing_fresh_evidence_falls_back(self):
        with open(os.path.join(self.root, "b.txt"), "w") as fh:
            fh.write("second file content here")
        fresh = [{"kind": "file", "ref": "b.txt:1",
                  "quote": "second file content"}]
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]},
            synth_text="A and B",
            synth_evidence=GOOD_EVIDENCE + fresh)
        begun = self.receipts.begin(
            agent_id="spec", task_id="t1", action="tool_call",
            tool="read_file", detail={"args": {"path": "b.txt"}})
        self.receipts.settle(begun["seq"], 0)
        result = orc.run("t1", "q?")
        self.assertEqual(result["status"], "partial")
        self.assertTrue(result["text"].startswith("PARTIAL:"))
        notes = [r["detail"].get("note", "")
                 for r in self.receipts.read_all()
                 if r["action"] == "task_end"]
        self.assertTrue(any("no finding cited" in n for n in notes))


    def test_plan_receipt_carries_a_verdict(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, synth_text="A")
        orc.run("t1", "question?")
        plans = [r for r in self.receipts.read_all()
                 if r["action"] == "plan"]
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0]["detail"]["verdict"], "accepted")
        self.assertEqual(plans[0]["detail"]["subtasks"], ["s1"])

    def test_plan_receipt_marks_refusals(self):
        bad = {"id": "s9", "brief": "off contract", "specialist": "alpha"}
        orc = self.build(plan(bad), {"alpha": [answer("A")]},
                         contract=contract(), planner_prompt="p")
        orc.run("t1", "question?")
        plans = [r for r in self.receipts.read_all()
                 if r["action"] == "plan"]
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0]["detail"]["verdict"], "refused")
        self.assertEqual(plans[0]["detail"]["refused"], ["s9"])

    def test_task_end_carries_wall_clock_duration(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, synth_text="A")
        orc.run("t1", "question?")
        ends = [r for r in self.receipts.read_all()
                if r["action"] == "task_end"]
        self.assertEqual(len(ends), 1)
        self.assertIsInstance(ends[0]["detail"]["duration_ms"], int)
        self.assertGreaterEqual(ends[0]["detail"]["duration_ms"], 0)


    def test_judge_runs_on_the_verifier_seat(self):
        from mini_aurion.fixture import FakeModel
        verifier = FakeModel([{"text": "RELEVANT: yes"}])
        verifier.provider = "prov-verifier"
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"}),
            {"alpha": [answer("A")]}, synth_text="A",
            judge_prompt="judge", verifier_model=verifier,
            routing_hash="sha256:abc")
        orc.run("t1", "question?")
        judges = [r for r in self.receipts.read_all()
                  if r["action"] == "model_call"
                  and r["detail"].get("role") == "judge"]
        self.assertEqual(len(judges), 1)
        self.assertEqual(judges[0]["detail"]["provider"],
                         "prov-verifier")
        starts = [r for r in self.receipts.read_all()
                  if r["action"] == "task_start"]
        self.assertEqual(starts[0]["detail"]["routing"], "sha256:abc")

    def test_accepted_findings_become_verified_notes(self):
        orc = self.build(
            plan({"id": "s1", "brief": "b1", "specialist": "alpha"},
                 {"id": "s2", "brief": "b2", "specialist": "beta"}),
            {"alpha": [answer("A")], "beta": [answer("B")]},
            synth_text="A and B")
        orc.run("t1", "question?")
        notes = self.mem.recall()
        self.assertEqual(len(notes), 2)
        self.assertEqual({n["author"] for n in notes}, {"alpha", "beta"})
        self.assertTrue(all(n["status"] == "verified" for n in notes))
        self.assertTrue(all(n["verified_by"] == "critic" for n in notes))
        writes = [r for r in self.receipts.read_all()
                  if r["action"] in ("memory_write", "memory_verify")]
        self.assertEqual(len(writes), 4)
        self.assertTrue(all(r["outcome"] == "ok" for r in writes))


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ma-support-")
        self.receipts = ReceiptStore(os.path.join(self.tmp.name, "r.jsonl"))
        self.ledger = Ledger(os.path.join(self.tmp.name, "l.sqlite3"), **CAPS)
        self.mem = Memory(os.path.join(self.tmp.name, "m.sqlite3"),
                          file_root=self.tmp.name)

    def tearDown(self):
        self.ledger.close()
        self.mem.close()
        self.tmp.cleanup()

    def build(self, *texts):
        verifier = FakeModel([{"text": text} for text in texts])
        verifier.provider = "prov-verifier"
        orc = Orchestrator(
            "orc", FakeModel(), {}, Critic("critic", self.mem,
                                           receipts=self.receipts),
            receipts=self.receipts, ledger=self.ledger,
            model_estimate_nano=0, verifier_model=verifier)
        return orc, verifier

    def checks(self):
        return [r for r in self.receipts.read_all()
                if r["action"] == "support_check"]

    def test_agreement_supported_passes(self):
        orc, _ = self.build("SUPPORTED: quotes match",
                            "They match.\nSUPPORTED")
        out = orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        self.assertEqual(out["verdict"], "supported")
        self.assertEqual(self.checks()[0]["detail"]["verdict"], "supported")

    def test_split_or_double_no_fails_with_no_third_call(self):
        orc, verifier = self.build("SUPPORTED: quotes match",
                                   "Room remains.\nUNSUPPORTED")
        out = orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        self.assertEqual(out["verdict"], "unsupported")
        self.assertEqual(verifier.calls, 2)
        orc, _ = self.build("UNSUPPORTED: past the evidence",
                            "Past it.\nUNSUPPORTED")
        out = orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        self.assertEqual(out["verdict"], "unsupported")

    def test_unparseable_fails_closed(self):
        orc, _ = self.build("SUPPORTED: quotes match", "maybe so")
        out = orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        self.assertEqual(out["verdict"], "unsupported")
        self.assertIsNone(out["second"])

    def test_model_error_is_distinct_and_fails(self):
        verifier = FakeModel()
        verifier.provider = "prov-verifier"

        def boom(*args, **kwargs):
            raise RuntimeError("overloaded")

        verifier.complete = boom
        orc = Orchestrator(
            "orc", FakeModel(), {}, Critic("critic", self.mem,
                                           receipts=self.receipts),
            receipts=self.receipts, ledger=self.ledger,
            model_estimate_nano=0, verifier_model=verifier)
        out = orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        self.assertEqual(out["verdict"], "error")
        self.assertIn("overloaded", out["reason"])

    def test_no_quotes_is_unsupported_without_a_call(self):
        orc, verifier = self.build("SUPPORTED: quotes match",
                                   "They match.\nSUPPORTED")
        out = orc.check_support("t1", "Rates rose.", [])
        self.assertEqual(out["verdict"], "unsupported")
        self.assertEqual(verifier.calls, 0)

    def test_support_runs_on_the_verifier_seat(self):
        orc, _ = self.build("SUPPORTED: quotes match",
                            "They match.\nSUPPORTED")
        orc.check_support("t1", "Rates rose.", ["rates rose 18%"])
        calls = [r for r in self.receipts.read_all()
                 if r["action"] == "model_call"
                 and r["detail"].get("role") == "support"]
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(c["detail"]["provider"] == "prov-verifier"
                            for c in calls))


if __name__ == "__main__":
    unittest.main()
