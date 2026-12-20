"""B4 PR3: the --pages runner mode, end to end on fixtures.

Fake router seats and a canned fetch backend stand in for providers
and the network; everything else (stores, critic, orchestrator, the
brief file) is the real runner path. $0, no network."""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from eval.run_research import (check_multipage_seats,  # noqa: E402
                               check_pages, multipage_mode)
from mini_aurion.fetcher import write_snapshot  # noqa: E402
from tests.b4_fixture import PAGES  # noqa: E402
from tests.test_multipage import Seat, notes_in  # noqa: E402

A, B, C = list(PAGES)
SNAP_RE = re.compile(r"'snapshot': '([0-9a-f]{64})'")
PAGE_RE = re.compile(r"Read exactly one page: (\S+)")


class CannedBackend:
    def __init__(self, state_dir, allow_private=False):
        self.state_dir = state_dir
        self.allow_private = allow_private
        self.last_cost_nano = 0
        self.last_receipt_detail = None

    def call(self, name, args):
        url = args["url"]
        text = PAGES[url][0]
        digest, _ = write_snapshot(self.state_dir, url=url, final_url=url,
                                   status=200, content_type="text/plain",
                                   text=text)
        self.last_receipt_detail = {"snapshot": digest, "final_url": url}
        return {"text": text, "snapshot": digest, "final_url": url,
                "status": 200, "content_type": "text/plain",
                "truncated": False}


def reader_fn(messages):
    url = PAGE_RE.search(messages[0]["text"]).group(1)
    results = [m for m in messages if m.get("role") == "tool_result"]
    if not results:
        return {"text": "", "tool_calls": [
            {"tool": "fetch_url", "args": {"url": url}}]}
    snapshot = SNAP_RE.search(results[-1]["text"]).group(1)
    return json.dumps({"findings": [
        {"type": "fact", "claim": PAGES[url][1] + ".",
         "evidence": [{"kind": "url", "ref": url, "snapshot": snapshot,
                       "quote": PAGES[url][1]}]}]})


def analyst_fn(messages):
    notes = notes_in(messages)
    return json.dumps({"findings": [
        {"type": "forecast", "claim": "Vendor B ships first.",
         "probability": 0.4, "resolves_at": "2027-03-31",
         "criterion": "Vendor B release notes", "builds_on":
         [n[0] for n in notes[:2]],
         "evidence": [n[2][0] for n in notes[:2]]}]})


def synth_fn(messages):
    notes = "\n".join(m["text"] for m in messages
                      if m.get("role") == "note")
    first = re.search(r"\[(mem_[0-9a-f]{16})\]", notes).group(1)
    return f"Vendor B is nearest [{first}]."  # prose: falls back


class FakeRouter:
    def __init__(self, analyst_provider="anthropic"):
        self.seats = {
            "specialist": Seat(reader_fn, "deepseek", "reader"),
            "specialist_b": Seat(analyst_fn, analyst_provider, "analyst"),
            "orchestrator": Seat(synth_fn, "anthropic", "synth"),
            "verifier": Seat(lambda m: "SUPPORTED\nSUPPORTED",
                             "google", "verifier")}

    def model_for(self, seat):
        return self.seats[seat]

    def resolved(self):
        return {k: {"provider": v.provider, "model": v.model}
                for k, v in self.seats.items()}

    def table_hash(self):
        return "sha256:fixture"


class RunnerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="ma-b4run-")
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "brief-b4.json"
        self.routers = []

    def args(self, pages=(A, B, C)):
        return argparse.Namespace(
            question="Which vendor has the nearest dated milestone?",
            pages=list(pages), out=str(self.out), cap_usd="1.00",
            routing="fixture", task_id=None, max_tools=2, max_models=4)

    def router(self, **kw):
        router = FakeRouter(**kw)
        self.routers.append(router)
        return router

    def run_mode(self, args=None, backend=CannedBackend, **kw):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = multipage_mode(
                args or self.args(), "fixturehead",
                router_factory=lambda: self.router(**kw),
                backend_factory=backend)
        return code, buf.getvalue()

    def test_writes_a_multipage_brief(self):
        code, printed = self.run_mode()
        self.assertEqual(code, 0, printed)
        brief = json.loads(self.out.read_text())
        self.assertEqual(brief["flow"], "multipage")
        self.assertEqual(brief["pages"], [A, B, C])
        self.assertEqual([p["status"] for p in brief["page_results"]],
                         ["read"] * 3)
        analysis = [f for f in brief["findings"]
                    if f["stage"] == "analyze"]
        self.assertEqual(analysis[0]["pages"], [A, B])
        self.assertTrue(analysis[0]["note_id"])
        self.assertEqual(brief["registered"], 1)
        # Prose synthesis falls back, honestly marked.
        self.assertFalse(brief["synthesized"])
        self.assertEqual(brief["status"], "partial")
        self.assertIn("seat specialist_b: anthropic/analyst", printed)
        self.assertIn("synthesized=False", printed)

    def test_each_reader_has_its_own_model_and_backend(self):
        self.run_mode()
        # One router per reader: reader 1 uses the first router's
        # seat, readers 2 and 3 their own, so no two share a model.
        readers = [r.seats["specialist"] for r in self.routers]
        self.assertEqual(len(readers), 3)
        self.assertTrue(all(len(m.seen) == 2 for m in readers))

    def test_same_provider_readers_and_analyst_refused(self):
        code, printed = self.run_mode(analyst_provider="deepseek")
        self.assertEqual(code, 2)
        self.assertIn("share provider", printed)
        self.assertFalse(self.out.exists())

    def test_private_backend_refused(self):
        code, printed = self.run_mode(
            backend=lambda d: CannedBackend(d, allow_private=True))
        self.assertEqual(code, 2)
        self.assertIn("allow_private", printed)

    def test_page_list_checks(self):
        self.assertIn("2 to 8", check_pages([A]))
        self.assertIn("twice", check_pages([A, A]))
        self.assertIn("http(s)", check_pages([A, "file:///etc/passwd"]))
        self.assertEqual(check_pages([A, B]), "")

    def test_seat_checks(self):
        router = FakeRouter()
        del router.seats["specialist_b"]
        self.assertIn("specialist_b", check_multipage_seats(router))
        self.assertEqual(check_multipage_seats(FakeRouter()), "")


if __name__ == "__main__":
    unittest.main()
