"""Per-call reservations are sized from what the call sends.

Backlog: reservations were sized from the brief alone, so a B4 reader
carrying a whole page (or an analyst/synthesis call over many notes)
reserved far less than it could spend, and parallel readers could
overshoot the task cap before any settle. call_estimate takes the
larger of the builder's floor and the model's worst case over the
actual messages.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_aurion.ledger import call_estimate  # noqa: E402
from mini_aurion.orchestrator import Orchestrator  # noqa: E402
from mini_aurion.specialist import Specialist  # noqa: E402

PER_CHAR = 10


class SizedModel:
    """Worst case grows with the request, like the real adapters."""
    provider = "fake"
    model = "sized"

    def __init__(self):
        self.last_cost_nano = 1
        self.systems = []

    def worst_case_nano(self, messages: list) -> int:
        return PER_CHAR * len(json.dumps(messages))

    def complete(self, messages, tools, system_prompt=None):
        self.systems.append(system_prompt)
        return {"text": "CANNOT_VERIFY", "tool_calls": [], "evidence": []}


class RecordingLedger:
    def __init__(self):
        self.reserved = []

    def reserve(self, task_id, worst_case_nano, **kw):
        self.reserved.append(worst_case_nano)
        return len(self.reserved)

    def settle(self, reservation, actual):
        pass


class NullReceipts:
    def append(self, **kw):
        pass


class StubTools:
    def __init__(self, ledger):
        self.ledger = ledger
        self.receipts = NullReceipts()

    def clear_cache(self):
        pass


class CallEstimateTest(unittest.TestCase):
    def test_zero_floor_keeps_metering_off(self):
        page = [{"role": "tool", "text": "x" * 50_000}]
        self.assertEqual(call_estimate(SizedModel(), 0, page), 0)

    def test_long_messages_raise_the_reservation(self):
        page = [{"role": "tool", "text": "x" * 50_000}]
        got = call_estimate(SizedModel(), 1_000, page)
        self.assertGreater(got, 50_000 * PER_CHAR)

    def test_short_messages_keep_the_floor(self):
        got = call_estimate(SizedModel(), 10 ** 9,
                            [{"role": "brief", "text": "q"}])
        self.assertEqual(got, 10 ** 9)

    def test_system_prompt_counts(self):
        msgs = [{"role": "brief", "text": "q"}]
        bare = call_estimate(SizedModel(), 1, msgs)
        with_system = call_estimate(SizedModel(), 1, msgs, "s" * 1_000)
        self.assertGreater(with_system, bare + 1_000 * PER_CHAR - 1)

    def test_model_without_sizer_keeps_the_floor(self):
        self.assertEqual(call_estimate(object(), 7, []), 7)

    def test_sizer_with_old_signature_or_bad_value_keeps_the_floor(self):
        class Bad:
            def worst_case_nano(self, messages):
                return "lots"
        self.assertEqual(call_estimate(Bad(), 7, []), 7)


class ReservationSitesTest(unittest.TestCase):
    def test_orchestrator_call_reserves_for_its_messages(self):
        ledger = RecordingLedger()
        orc = Orchestrator("orc", SizedModel(), {}, None,
                           receipts=NullReceipts(), ledger=ledger,
                           model_estimate_nano=1_000)
        notes = [{"role": "note", "text": "n" * 20_000}] * 3
        orc._complete("t", notes, system="sys", role="synthesis")
        self.assertEqual(len(ledger.reserved), 1)
        self.assertGreater(ledger.reserved[0], 60_000 * PER_CHAR)

    def test_orchestrator_reserves_with_the_called_seat(self):
        class Pricier(SizedModel):
            def worst_case_nano(self, messages):
                return 100 * super().worst_case_nano(messages)
        ledger = RecordingLedger()
        orc = Orchestrator("orc", SizedModel(), {}, None,
                           receipts=NullReceipts(), ledger=ledger,
                           model_estimate_nano=1)
        msgs = [{"role": "claim", "text": "c" * 100}]
        orc._complete("t", msgs, role="verify")
        orc._complete("t", msgs, role="verify", model=Pricier())
        self.assertEqual(ledger.reserved[1], 100 * ledger.reserved[0])

    def test_specialist_call_reserves_for_its_brief(self):
        ledger = RecordingLedger()
        model = SizedModel()
        spec = Specialist("reader-1", model, StubTools(ledger),
                          max_model_calls=1, model_estimate_nano=1_000,
                          investigator_prompt="p" * 2_000)
        spec.investigate("t", "b" * 30_000)
        self.assertGreater(ledger.reserved[0], 32_000 * PER_CHAR)


if __name__ == "__main__":
    unittest.main()
