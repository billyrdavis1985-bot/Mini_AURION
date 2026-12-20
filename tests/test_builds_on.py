"""B4 PR2: notes that name what they build on.

A finding may carry builds_on: [mem_...]. The critic accepts only
verified notes of the same task, and only quotes those notes cite;
file_note passes derived_from, so a parent's expiry or dispute taints
the child, and a tainted child never verifies. Fixture only, $0."""
from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_aurion.memory import MemoryError  # noqa: E402
from mini_aurion.messages import AgentMessage  # noqa: E402
from mini_aurion.research import validate_finding  # noqa: E402
from tests.b4_fixture import PAGES, B4State  # noqa: E402

A, B, C = list(PAGES)


class BuildsOnTests(unittest.TestCase):
    def setUp(self):
        self.s = B4State()
        self.addCleanup(self.s.close)
        self.na = self.s.note("t1", A)
        self.nb = self.s.note("t1", B)
        self.assertEqual(self.na["status"], "verified")
        self.assertEqual(self.nb["status"], "verified")

    def check(self, finding, task_id="t1"):
        return self.s.critic.check_findings(AgentMessage(
            sender="analyst", task_id=task_id, claim="(analysis)",
            findings=[finding]))

    def assessment(self, builds_on, evidence=None):
        return {"type": "assessment",
                "claim": "A's dated milestone is later than B's.",
                "builds_on": builds_on,
                "evidence": evidence or [self.s.cite(A), self.s.cite(B)]}

    def test_finding_on_two_pages_notes_passes_as_judgment(self):
        out = self.check(self.assessment([self.na["id"], self.nb["id"]]))
        self.assertEqual(out["findings"][0]["verdict"], "judgment")

    def test_part_of_a_note_quote_is_still_the_note_quote(self):
        out = self.check(self.assessment(
            [self.na["id"]],
            [self.s.cite(A, "100-qubit system in June 2027")]))
        self.assertEqual(out["findings"][0]["verdict"], "judgment")

    def test_unknown_note_is_refused(self):
        out = self.check(self.assessment(["mem_" + "0" * 16]))
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("unknown note", out["catches"][0])

    def test_other_tasks_note_is_refused(self):
        foreign = self.s.note("t2", C)
        self.s.fetch("t1", C)
        out = self.check(self.assessment([foreign["id"]],
                                         [self.s.cite(C)]))
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("note of another task", out["catches"][0])

    def test_unverified_note_is_refused(self):
        self.s.fetch("t1", C)
        pending = self.s.memory.write("reader", "unchecked",
                                      [self.s.cite(C)], task_id="t1")
        out = self.check(self.assessment([pending["id"]],
                                         [self.s.cite(C)]))
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("not verified", out["catches"][0])

    def test_quote_outside_the_named_notes_is_refused(self):
        # Page C was fetched in this task, so D1 alone would pass it;
        # the finding names only A's note, so citing C is invented
        # provenance.
        self.s.fetch("t1", C)
        out = self.check(self.assessment(
            [self.na["id"]], [self.s.cite(A), self.s.cite(C)]))
        self.assertEqual(out["verdict"], "fail")
        self.assertIn("not in the notes this finding builds on",
                      out["catches"][0])

    def test_quote_from_the_page_but_not_the_note_is_refused(self):
        out = self.check(self.assessment(
            [self.na["id"]],
            [self.s.cite(A, "Vendor A shipped a 50-qubit system")]))
        self.assertEqual(out["verdict"], "fail")

    def test_builds_on_shape_is_checked_before_the_store(self):
        for bad in ([], "mem_x", ["mem_nothex"], [self.na["id"]] * 2):
            reasons = validate_finding(self.assessment(bad))
            self.assertTrue(reasons, bad)

    def test_findings_without_builds_on_are_unchanged(self):
        fact = {"type": "fact", "claim": "A plans 100 qubits.",
                "evidence": [self.s.cite(A)]}
        self.assertEqual(self.check(fact)["findings"][0]["verdict"],
                         "pass")


class DerivedFromTests(unittest.TestCase):
    def setUp(self):
        self.s = B4State()
        self.addCleanup(self.s.close)
        self.na = self.s.note("t1", A)
        self.nb = self.s.note("t1", B)

    def child(self):
        return self.s.critic.file_note(
            "t1", "analyst", "A's milestone is later than B's.",
            [self.s.cite(A), self.s.cite(B)],
            derived_from=[self.na["id"], self.nb["id"]])

    def test_file_note_records_derived_from(self):
        child = self.child()
        self.assertEqual(child["status"], "verified")
        self.assertEqual(child["derived_from"],
                         [self.na["id"], self.nb["id"]])
        writes = [r for r in self.s.receipts.read_all()
                  if r["action"] == "memory_write"
                  and r["detail"].get("entry_id") == child["id"]]
        self.assertEqual(writes[0]["detail"]["derived_from"],
                         [self.na["id"], self.nb["id"]])

    def test_expired_parent_taints_its_child(self):
        # A parent written but never verified expires on its TTL; a
        # child filed on it is flagged by the sweep, never kept.
        self.s.fetch("t1", C)
        parent = self.s.memory.write("reader", "pending",
                                     [self.s.cite(C)], task_id="t1",
                                     ttl_seconds=1)
        child = self.s.memory.write("analyst", "built on it",
                                    [self.s.cite(C)], task_id="t1",
                                    derived_from=[parent["id"]])
        self.s.memory.expire_sweep(now=time.time() + 100)
        self.assertEqual(self.s.memory.get(child["id"])["status"],
                         "derived-unverified")
        with self.assertRaises(MemoryError) as ctx:
            self.s.memory.verify(child["id"], "critic", mechanical=True)
        self.assertEqual(ctx.exception.code, "TAINTED")

    def test_disputed_parent_taints_a_verified_child(self):
        child = self.child()
        self.s.memory.dispute(self.na["id"], "operator", "page misread")
        self.assertEqual(self.s.memory.get(child["id"])["status"],
                         "derived-unverified")
        self.assertNotIn(child["id"],
                         [e["id"] for e in self.s.memory.recall()])

    def test_child_of_an_unverified_parent_cannot_verify(self):
        self.s.fetch("t1", C)
        parent = self.s.memory.write("reader", "pending",
                                     [self.s.cite(C)], task_id="t1")
        child = self.s.memory.write("analyst", "built on it",
                                    [self.s.cite(C)], task_id="t1",
                                    derived_from=[parent["id"]])
        with self.assertRaises(MemoryError) as ctx:
            self.s.memory.verify(child["id"], "critic", mechanical=True)
        self.assertEqual(ctx.exception.code, "UNVERIFIED_PARENT")

    def test_tainted_parent_child_is_filed_derived_unverified(self):
        self.s.memory.dispute(self.nb["id"], "operator", "page misread")
        child = self.child()
        # Filing still records the copy; it lands tainted and the
        # verify step refuses it, so file_note reports no note.
        self.assertIsNone(child)
        fails = [r for r in self.s.receipts.read_all()
                 if r["action"] == "memory_verify"
                 and r["outcome"] == "failed"]
        self.assertIn("TAINTED", fails[-1]["detail"]["error"])


if __name__ == "__main__":
    unittest.main()
