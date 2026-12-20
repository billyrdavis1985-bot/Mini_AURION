"""Shared $0 fixture for the B4 tests: several canned pages, each
snapshotted on disk and fetched through the real ToolWrapper so the
critic's read-to-cite check sees genuine fetch receipts."""
from __future__ import annotations

import os
import tempfile

from mini_aurion.critic import Critic
from mini_aurion.fetcher import write_snapshot
from mini_aurion.ledger import Ledger
from mini_aurion.memory import Memory
from mini_aurion.receipts import ReceiptStore
from mini_aurion.tools import ToolRegistry, ToolWrapper

CAPS = {"task_cap_nano": 100_000, "daily_cap_nano": 500_000,
        "global_cap_nano": 1_000_000}

PAGES = {
    "https://a.example/roadmap": (
        "Vendor A plans a 100-qubit system in June 2027. "
        "Vendor A shipped a 50-qubit system in 2026.",
        "Vendor A plans a 100-qubit system in June 2027"),
    "https://b.example/roadmap": (
        "Vendor B targets error-corrected logical qubits by March 2027. "
        "Vendor B missed its 2025 milestone by two quarters.",
        "Vendor B targets error-corrected logical qubits by March 2027"),
    "https://c.example/roadmap": (
        "Vendor C will publish a 1,000-qubit roadmap update in 2028.",
        "Vendor C will publish a 1,000-qubit roadmap update in 2028"),
}


class PagesFetch:
    """Canned fetch_url backend over PAGES, naming the snapshot hash on
    the settle receipt as FetchBackend does."""

    def __init__(self, snapshots: dict):
        self.snapshots = snapshots
        self.last_cost_nano = 0
        self.last_receipt_detail = None

    def call(self, name, args):
        url = args.get("url", "")
        if url not in PAGES:
            raise KeyError(f"no canned page {url!r}")
        self.last_receipt_detail = {"snapshot": self.snapshots[url],
                                    "final_url": url}
        return {"text": PAGES[url][0], "snapshot": self.snapshots[url],
                "final_url": url, "status": 200,
                "content_type": "text/plain", "truncated": False}


class B4State:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ma-b4-")
        self.dir = self.tmp.name
        self.receipts = ReceiptStore(os.path.join(self.dir,
                                                  "receipts.jsonl"))
        self.ledger = Ledger(os.path.join(self.dir, "l.sqlite3"), **CAPS)
        self.memory = Memory(os.path.join(self.dir, "m.sqlite3"),
                             file_root=self.dir,
                             receipt_store=self.receipts,
                             snapshot_dir=self.dir,
                             mechanical_checks=frozenset({"critic"}))
        self.snapshots = {}
        for url, (text, _) in PAGES.items():
            digest, _ = write_snapshot(self.dir, url=url, final_url=url,
                                       status=200,
                                       content_type="text/plain",
                                       text=text)
            self.snapshots[url] = digest
        self.critic = Critic("critic", self.memory,
                             receipts=self.receipts)

    def registry(self) -> ToolRegistry:
        registry = ToolRegistry()
        registry.register("fetch_url", "READ", 0,
                          PagesFetch(self.snapshots),
                          description="Fetch a page.",
                          parameters={"type": "object"})
        return registry

    def tools(self, task_id: str, agent_id: str) -> ToolWrapper:
        return ToolWrapper(self.registry(), receipts=self.receipts,
                           ledger=self.ledger, stage="experimental",
                           task_id=task_id, agent_id=agent_id, scope=None)

    def fetch(self, task_id: str, url: str, agent_id: str = "reader"):
        self.tools(task_id, agent_id).call("fetch_url", {"url": url})

    def cite(self, url: str, quote: str | None = None) -> dict:
        return {"kind": "url", "ref": url,
                "snapshot": self.snapshots[url],
                "quote": quote or PAGES[url][1]}

    def note(self, task_id: str, url: str, author: str = "reader") -> dict:
        """Fetch the page in task_id, then file and verify a fact note
        citing it, as a reader's support-held fact is filed."""
        self.fetch(task_id, url, author)
        return self.critic.file_note(task_id, author,
                                     f"fact from {url}", [self.cite(url)])

    def close(self):
        self.ledger.close()
        self.memory.close()
        self.tmp.cleanup()
