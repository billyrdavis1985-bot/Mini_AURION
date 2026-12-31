"""B4 PR3: multi-page research flow (Orchestrator.run_multipage).

Read (one reader per page, fenced to its page) -> analyze (an analyst
that sees only verified notes and must name them in builds_on) ->
synthesize (verified notes only). Fixture models, canned pages, $0."""
from __future__ import annotations

import json
import re
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mini_aurion.contract import TaskContract  # noqa: E402
from mini_aurion.fixture import FakeModel  # noqa: E402
from mini_aurion.multipage import (ANALYST_PROMPT,  # noqa: E402
                                   ANALYST_VERSION, reader_brief)
from mini_aurion.orchestrator import Orchestrator  # noqa: E402
from mini_aurion.research import RESEARCH_INVESTIGATOR_PROMPT  # noqa: E402
from mini_aurion.specialist import Specialist  # noqa: E402
from tests.b4_fixture import PAGES, B4State  # noqa: E402

A, B, C = list(PAGES)
QUESTION = "Which vendor has the nearest dated milestone?"
NOTE_RE = re.compile(r"\[(mem_[0-9a-f]{16})\] page: (\S+)\n.*?\n"
                     r"citations: (.*)", re.S)


def contract():
    return TaskContract(contract_id="research.v1", version=1,
                        goal=QUESTION, deliverable="brief",
                        messages=20, decompose=False)


class Seat:
    """Fixture model whose reply is computed from what it is shown,
    for seats whose inputs carry ids minted at run time."""

    def __init__(self, fn, provider="fixture", model="fake"):
        self.fn = fn
        self.provider = provider
        self.model = model
        self.last_cost_nano = 0
        self.mu = threading.Lock()
        self.seen = []
        self.offered = []
        self.systems = []

    def complete(self, messages, tools, system_prompt=None):
        self.seen.append(list(messages))
        self.offered.append(list(tools))
        self.systems.append(system_prompt)
        out = self.fn(messages)
        return out if isinstance(out, dict) else {"text": out,
                                                  "tool_calls": []}

    def worst_case_nano(self, messages):
        return 0


def always_supported(messages):
    return "SUPPORTED: quotes match\nSUPPORTED"


def notes_in(messages):
    """(id, page, citations) for every note the seat was shown."""
    out = []
    for m in messages:
        if m.get("role") != "note":
            continue
        hit = NOTE_RE.match(m["text"])
        if hit:
            out.append((hit.group(1), hit.group(2),
                        json.loads(hit.group(3))))
    return out


def analyst_across_pages(messages):
    notes = notes_in(messages)
    two = [n for n in notes if n[1] in (A, B)]
    builds = [n[0] for n in two]
    evidence = [n[2][0] for n in two]
    return json.dumps({"findings": [
        {"type": "assessment",
         "claim": "B's dated milestone (March 2027) is nearer than A's.",
         "builds_on": builds, "evidence": evidence},
        {"type": "forecast",
         "claim": "Vendor B announces logical qubits by 2027-03-31.",
         "probability": 0.35, "resolves_at": "2027-03-31",
         "criterion": "a Vendor B release states logical qubits shipped",
         "builds_on": builds, "evidence": evidence}]})


def synth_from_notes(messages):
    notes = [m["text"] for m in messages if m.get("role") == "note"]
    ids = re.findall(r"\[(mem_[0-9a-f]{16})\]", "\n".join(notes))
    page = PAGES[A]
    return {"text": f"Vendor B is nearest [{ids[0]}].",
            "evidence": [{"kind": "url", "ref": A,
                          "quote": page[1], "snapshot": None}],
            "tool_calls": []}


def reader_script(url, finding=None):
    finding = finding or {"type": "fact",
                          "claim": f"{PAGES[url][1]}.",
                          "evidence": [None]}
    return [{"text": "", "tool_calls": [
        {"tool": "fetch_url", "args": {"url": url}}]},
        {"text": json.dumps({"findings": [finding]})}]


def echo_synth_from_citations(messages):
    """A synthesis seat that knows only what it is shown: it cites the
    first note by id and copies that note's first citation, then
    replies as JSON text through the live parser. Before synth v2 the
    call carried no citations, so this seat could cite nothing (F16)."""
    from mini_aurion.provider_http import parse_text_reply
    for m in messages:
        if m.get("role") != "note":
            continue
        note_id = re.match(r"\[(mem_[0-9a-f]{16})\]", m["text"]).group(1)
        line = [ln for ln in m["text"].splitlines()
                if ln.startswith("citations: ")][-1]
        cite = json.loads(line[len("citations: "):])[0]
        return parse_text_reply(json.dumps(
            {"claim": f"Vendor B is nearest [{note_id}].",
             "evidence": [cite], "confidence": 0.7}))
    return {"text": "CANNOT_VERIFY", "tool_calls": []}


class MultiPageTests(unittest.TestCase):
    def setUp(self):
        self.s = B4State()
        self.addCleanup(self.s.close)

    def fact(self, url, cite_url=None):
        return {"type": "fact", "claim": f"{PAGES[url][1]}.",
                "evidence": [self.s.cite(cite_url or url)]}

    def reader(self, i, url, finding=None, script=None):
        model = FakeModel(script or [
            {"text": "", "tool_calls": [
                {"tool": "fetch_url", "args": {"url": url}}]},
            {"text": json.dumps(
                {"findings": [finding or self.fact(url)]})}])
        model.provider = "deepseek"
        model.model = "reader-model"
        return Specialist(
            f"reader-{i}", model, self.s.tools("mp1", f"reader-{i}"),
            max_model_calls=4, max_tool_calls=2, model_estimate_nano=0,
            investigator_prompt=RESEARCH_INVESTIGATOR_PROMPT)

    def build(self, *, analyst=analyst_across_pages,
              synth=None, verifier=always_supported, workers=1,
              findings=None, pages=(A, B, C)):
        synth = synth or self._synth
        readers = [self.reader(i + 1, url,
                               (findings or {}).get(url))
                   for i, url in enumerate(pages)]
        self.analyst = Seat(analyst, provider="anthropic",
                            model="analyst-model")
        self.verifier = Seat(verifier, provider="google",
                             model="verifier-model")
        self.synth = Seat(synth, provider="anthropic", model="synth")
        orc = Orchestrator(
            "orc", self.synth, {}, self.s.critic,
            receipts=self.s.receipts, ledger=self.s.ledger,
            model_estimate_nano=0, contract=contract(),
            message_budget=20, verifier_model=self.verifier,
            max_workers=workers)
        return orc, readers

    def _synth(self, messages):
        out = synth_from_notes(messages)
        out["evidence"][0]["snapshot"] = self.s.snapshots[A]
        return out

    def run_mp(self, orc, readers, pages=(A, B, C)):
        return orc.run_multipage(
            "mp1", QUESTION, list(pages), readers=readers,
            analyst_model=self.analyst, contract=contract(),
            predictions_path=Path(self.s.dir) / "predictions.jsonl",
            models=["deepseek/reader-model", "google/verifier-model"])

    def receipts(self, action):
        return [r for r in self.s.receipts.read_all()
                if r["task_id"] == "mp1" and r["action"] == action]

    # ---- the whole capability ----------------------------------------

    def test_three_pages_analyst_on_two_pages_synthesized(self):
        orc, readers = self.build()
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "complete", out)
        self.assertTrue(out["synthesized"])
        self.assertEqual([p["page"] for p in out["pages"]], [A, B, C])
        self.assertTrue(all(len(p["notes"]) == 1 for p in out["pages"]))
        reads = [f for f in out["findings"] if f["stage"] == "read"]
        self.assertEqual({f["author"] for f in reads},
                         {"reader-1", "reader-2", "reader-3"})
        analysis = [f for f in out["findings"] if f["stage"] == "analyze"]
        self.assertEqual([f["type"] for f in analysis],
                         ["assessment", "forecast"])
        self.assertEqual(analysis[0]["critic"], "judgment")
        self.assertEqual(analysis[0]["pages"], [A, B])
        # The forecast is filed with its lineage and registered.
        forecast = self.s.memory.get(analysis[1]["note_id"])
        self.assertEqual(forecast["status"], "verified")
        self.assertEqual(forecast["derived_from"],
                         [out["pages"][0]["notes"][0],
                          out["pages"][1]["notes"][0]])
        self.assertEqual(out["registered"], 1)
        row = json.loads((Path(self.s.dir) / "predictions.jsonl")
                         .read_text().strip())
        self.assertEqual(row["models"][0], "anthropic/analyst-model")
        end = self.receipts("task_end")[-1]["detail"]
        self.assertEqual(end["flow"], "multipage")
        self.assertEqual(end["pages_with_notes"], 3)
        self.assertTrue(end["synthesized"])

    def test_synthesis_cites_url_evidence_copied_from_its_notes(self):
        # Synth v2: notes carry their citations, snapshot included,
        # so a seat with no other knowledge can cite them verifiably.
        orc, readers = self.build(synth=echo_synth_from_citations)
        out = self.run_mp(orc, readers)
        self.assertTrue(out["synthesized"], out)
        self.assertEqual(out["status"], "complete", out)
        self.assertEqual(out["evidence"][0]["kind"], "url")
        self.assertRegex(out["evidence"][0]["snapshot"], r"^[0-9a-f]{64}$")
        reply = self.receipts("synthesis_reply")[-1]["detail"]
        self.assertEqual(reply["evidence_items"], 1)
        self.assertEqual(reply["evidence"], out["evidence"])

    def test_seats_are_receipted_per_call(self):
        orc, readers = self.build()
        self.run_mp(orc, readers)
        calls = self.receipts("model_call")
        by_role = {}
        for r in calls:
            role = r["detail"].get("role", "reader")
            by_role.setdefault(role, set()).add(
                f"{r['detail']['provider']}/{r['detail']['model']}")
        self.assertEqual(by_role["reader"], {"deepseek/reader-model"})
        self.assertEqual(by_role["analyze"], {"anthropic/analyst-model"})
        self.assertEqual(by_role["support"], {"google/verifier-model"})
        start = self.receipts("task_start")[0]["detail"]
        self.assertEqual(start["analyst"]["provider"], "anthropic")
        self.assertEqual(start["pages"], [A, B, C])

    def test_checkpoint_at_each_stage_boundary(self):
        orc, readers = self.build()
        self.run_mp(orc, readers)
        points = [r["detail"] for r in self.receipts("checkpoint")]
        self.assertEqual([p["phase"] for p in points],
                         ["read", "analyze"])
        self.assertEqual(len(points[0]["reader_notes"]), 3)
        self.assertEqual(points[1]["analysis"][1]["type"], "forecast")
        resumed = orc.resume_task("mp1")
        self.assertEqual(resumed["status"], "refused")

    def test_parallel_readers_merge_in_page_order(self):
        orc, readers = self.build(workers=3)
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "complete", out)
        self.assertEqual([p["page"] for p in out["pages"]], [A, B, C])
        reads = [f["page"] for f in out["findings"]
                 if f["stage"] == "read"]
        self.assertEqual(reads, [A, B, C])

    # ---- what each seat sees -----------------------------------------

    def test_analyst_sees_notes_not_pages_and_no_tools(self):
        orc, readers = self.build()
        self.run_mp(orc, readers)
        self.assertEqual(self.analyst.systems, [ANALYST_PROMPT])
        self.assertEqual(self.analyst.offered, [[]])
        roles = {m["role"] for m in self.analyst.seen[0]}
        self.assertEqual(roles, {"question", "note"})
        shown = "\n".join(m["text"] for m in self.analyst.seen[0])
        self.assertNotIn("Vendor A shipped a 50-qubit system", shown)
        delegate = [r for r in self.receipts("delegate")
                    if r["detail"].get("stage") == "analyze"]
        self.assertEqual(delegate[0]["detail"]["prompt_version"],
                         ANALYST_VERSION)

    def test_each_reader_gets_one_page(self):
        orc, readers = self.build()
        self.run_mp(orc, readers)
        for reader, url in zip(readers, (A, B, C)):
            brief = reader.model.seen[0][0]["text"]
            self.assertEqual(brief, reader_brief(QUESTION, url))

    def test_reader_brief_asks_for_self_naming_quotes(self):
        # B4 run 1: the verifier sees only claim + quotes, so a bare
        # date line could not show which project it dated (v2 brief).
        brief = reader_brief(QUESTION, A)
        self.assertIn("name what they are about on their own", brief)
        self.assertIn("Do not attribute a claim to the page", brief)
        self.assertIn(f"Read exactly one page: {A}", brief)

    def test_reader_brief_v3_asks_every_claim_detail_to_be_quoted(self):
        # D3-context gate (F19): flagged facts asserted page details
        # outside their quotes, joined several details, or claimed an
        # absence.
        from mini_aurion.multipage import READER_BRIEF_VERSION
        self.assertEqual(READER_BRIEF_VERSION,
                         "m0.mini-aurion-reader-brief.v4")
        brief = reader_brief(QUESTION, A)
        self.assertIn("must appear inside one of its quotes", brief)
        self.assertIn("one fact per finding", brief)
        self.assertIn("no quote can show an absence", brief)

    def test_reader_brief_v4_expects_partial_answers(self):
        # B4 run 3: one-product pages' readers escalated on a
        # three-product question.
        brief = reader_brief(QUESTION, A)
        self.assertIn("Answer only the part this page covers", brief)
        self.assertIn("CANNOT_VERIFY only if the page says nothing", brief)

    def test_an_escalating_reader_reply_is_kept_in_the_receipts(self):
        # B4 run 3: escalations returned before receipt_reply, so a bare
        # CANNOT_VERIFY and an empty reply were indistinguishable.
        orc, readers = self.build()
        readers[1] = self.reader(2, B, script=[
            {"text": "", "tool_calls": [
                {"tool": "fetch_url", "args": {"url": B}}]},
            {"text": "CANNOT_VERIFY"}])
        out = self.run_mp(orc, readers)
        page_b = [p for p in out["pages"] if p["page"] == B][0]
        self.assertEqual(page_b["status"], "escalated")
        answers = [r["detail"] for r in self.receipts("model_call")
                   if r["agent_id"] == "reader-2"
                   and r["detail"]["finish"] == "answer"]
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers[0]["text"], "CANNOT_VERIFY")
        self.assertEqual(answers[0]["text_chars"], 13)

    def test_analyst_prompt_asks_for_a_subject_naming_quote(self):
        from mini_aurion.multipage import ANALYST_PROMPT
        self.assertEqual(ANALYST_VERSION, "m0.mini-aurion-analyst.v3")
        self.assertIn("a quote that names", ANALYST_PROMPT)
        self.assertIn("its subject", ANALYST_PROMPT)

    def test_analyst_prompt_v3_wording_rules(self):
        # D3-lineage gate run 1: the two findings the operator labelled
        # unsupported overstated their quotes ("scheduled" for
        # "Expected", a tie from month-only dates, an absence claim).
        from mini_aurion.multipage import ANALYST_PROMPT
        self.assertIn("Keep the source's certainty", ANALYST_PROMPT)
        self.assertIn('never "scheduled"', ANALYST_PROMPT)
        self.assertIn("Never claim that something is", ANALYST_PROMPT)
        self.assertIn("precision the quotes give", ANALYST_PROMPT)
        self.assertIn('not "tied"', ANALYST_PROMPT)

    # ---- gates -------------------------------------------------------

    def test_reader_citing_another_page_is_fenced(self):
        # Serial: reader 1 has fetched A before reader 2 cites it, so
        # D1 alone would pass; the page fence must not.
        orc, readers = self.build(findings={B: self.fact(B, cite_url=A)})
        out = self.run_mp(orc, readers)
        stray = [f for f in out["findings"] if f.get("page") == B][0]
        self.assertEqual(stray["critic"], "fail")
        self.assertIn("reader cites outside its page",
                      " ".join(stray["catches"]))
        self.assertIsNone(stray.get("note_id"))
        self.assertEqual(out["status"], "partial")

    def test_analyst_fact_and_unnamed_findings_are_refused(self):
        def analyst(messages):
            notes = notes_in(messages)
            return json.dumps({"findings": [
                {"type": "fact", "claim": "A restated.",
                 "builds_on": [notes[0][0]], "evidence": [notes[0][2][0]]},
                {"type": "assessment", "claim": "No lineage.",
                 "evidence": [notes[0][2][0]]}]})
        orc, readers = self.build(analyst=analyst)
        out = self.run_mp(orc, readers)
        analysis = [f for f in out["findings"] if f["stage"] == "analyze"]
        self.assertEqual([f["critic"] for f in analysis],
                         ["fail", "fail"])
        self.assertIn("assessments and forecasts only",
                      " ".join(analysis[0]["catches"]))
        self.assertIn("names no notes", " ".join(analysis[1]["catches"]))
        self.assertEqual(out["status"], "partial")

    def test_analyst_quote_outside_its_notes_is_refused(self):
        def analyst(messages):
            notes = notes_in(messages)
            other = dict(notes[0][2][0],
                         quote="Vendor A shipped a 50-qubit system")
            return json.dumps({"findings": [
                {"type": "assessment", "claim": "A delivered before.",
                 "builds_on": [notes[0][0]], "evidence": [other]}]})
        orc, readers = self.build(analyst=analyst)
        out = self.run_mp(orc, readers)
        analysis = [f for f in out["findings"] if f["stage"] == "analyze"]
        self.assertEqual(analysis[0]["critic"], "fail")
        self.assertIn("not in the notes", " ".join(analysis[0]["catches"]))

    def test_malformed_analyst_reply_gets_one_retry(self):
        replies = iter(["not json", analyst_across_pages])

        def analyst(messages):
            nxt = next(replies)
            return nxt(messages) if callable(nxt) else nxt
        orc, readers = self.build(analyst=analyst)
        out = self.run_mp(orc, readers)
        self.assertEqual(len(self.analyst.seen), 2)
        self.assertEqual(self.analyst.seen[1][-1]["role"], "error")
        self.assertEqual(out["status"], "complete", out)

    def test_a_cut_off_analyst_reply_gets_the_cut_reply_note(self):
        # B4 run 5: the analyst's reply was cut at the output cap, empty
        # and then mid-JSON; the retry said only "no findings list".
        from mini_aurion.specialist import CUT_REPLY_NOTE
        replies = iter([{"text": '{"findings": [{"type": "assess',
                         "tool_calls": [],
                         "call_info": {"finish_reason": "length"}},
                        analyst_across_pages])

        def analyst(messages):
            nxt = next(replies)
            return nxt(messages) if callable(nxt) else nxt
        orc, readers = self.build(analyst=analyst)
        out = self.run_mp(orc, readers)
        self.assertEqual(len(self.analyst.seen), 2)
        self.assertEqual(self.analyst.seen[1][-1],
                         {"role": "retry_note", "text": CUT_REPLY_NOTE})
        retries = self.receipts("cut_reply_retry")
        self.assertEqual(len(retries), 1)
        self.assertEqual(retries[0]["detail"]["stage"], "analyze")
        self.assertEqual(retries[0]["detail"]["finish_reason"], "length")
        self.assertEqual(out["status"], "complete", out)

    def test_an_empty_analyst_reply_gets_the_cut_reply_note(self):
        replies = iter(["", analyst_across_pages])

        def analyst(messages):
            nxt = next(replies)
            return nxt(messages) if callable(nxt) else nxt
        orc, readers = self.build(analyst=analyst)
        out = self.run_mp(orc, readers)
        self.assertEqual(self.analyst.seen[1][-1]["role"], "retry_note")
        self.assertEqual(out["status"], "complete", out)

    def test_synthesis_sees_each_forecast_notes_probability(self):
        # B4 run 6: synthesis cited two forecast notes and still said
        # the notes gave no probabilities; the note text is the claim.
        from mini_aurion.orchestrator import SYNTH_FORECAST_FORMAT
        orc, readers = self.build()
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "complete", out)
        shown = self.synth.seen[-1]
        self.assertIn({"role": "format", "text": SYNTH_FORECAST_FORMAT},
                      shown)
        forecast = [f for f in out["findings"]
                    if f.get("type") == "forecast" and f.get("note_id")][0]
        rendered = [m["text"] for m in shown if m.get("role") == "note"
                    and m["text"].startswith(f"[{forecast['note_id']}]")]
        self.assertEqual(len(rendered), 1)
        self.assertIn("forecast: probability 0.35, resolves 2027-03-31",
                      rendered[0])
        others = [m["text"] for m in shown if m.get("role") == "note"
                  and not m["text"].startswith(f"[{forecast['note_id']}]")]
        self.assertTrue(others)
        self.assertFalse(any("forecast:" in t for t in others))

    def test_lineage_shows_premises_to_analyst_support_checks_only(self):
        # ADR-003 D3-lineage (opt-in): an analyst finding is checked with
        # the verified notes it builds on; reader facts are not.
        orc, readers = self.build()
        orc.support_lineage = True
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "complete", out)
        with_premises = [m for m in self.verifier.seen
                         if any("premises" in x["role"] for x in m)]
        analyst = [f for f in out["findings"] if f.get("stage") == "analyze"]
        self.assertEqual(len(with_premises), 2 * len(analyst))
        details = [r["detail"] for r in self.receipts("support_check")]
        self.assertEqual(sum(1 for d in details if d.get("premises")),
                         len(analyst))
        off, readers = self.build()
        self.run_mp(off, readers)
        self.assertFalse(any(any("premises" in x["role"] for x in m)
                             for m in self.verifier.seen))

    def test_prose_synthesis_falls_back_to_verified_notes(self):
        orc, readers = self.build(synth=lambda m: "Vendor B, probably.")
        out = self.run_mp(orc, readers)
        self.assertFalse(out["synthesized"])
        self.assertTrue(out["text"].startswith("PARTIAL:"))
        self.assertEqual(out["status"], "partial")

    def test_verifier_outage_makes_the_brief_invalid(self):
        def broken(messages):
            raise RuntimeError("verifier down")
        orc, readers = self.build(verifier=broken)
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "escalated")
        self.assertEqual(out["cause"], "error")
        self.assertIn("verifier outage", out["error"])
        self.assertEqual(self.analyst.seen, [])

    def test_no_verified_notes_means_no_analyst_call(self):
        orc, _ = self.build()
        readers = [self.reader(i + 1, url, script=[
            {"text": "CANNOT_VERIFY"}]) for i, url in enumerate((A, B, C))]
        out = self.run_mp(orc, readers)
        self.assertEqual(out["status"], "escalated")
        self.assertEqual(out["error"], "no verified reader notes")
        self.assertEqual(self.analyst.seen, [])
        self.assertTrue(all(p["status"] == "escalated"
                            for p in out["pages"]))

    def test_disputed_reader_note_taints_the_analyst_note(self):
        orc, readers = self.build()
        out = self.run_mp(orc, readers)
        forecast = [f for f in out["findings"]
                    if f["stage"] == "analyze"][1]
        self.s.memory.dispute(out["pages"][0]["notes"][0], "operator",
                              "page misread")
        self.assertEqual(
            self.s.memory.get(forecast["note_id"])["status"],
            "derived-unverified")

    def test_bad_inputs_are_refused_before_any_receipt(self):
        orc, readers = self.build()
        for pages, rdrs in (([], []), ([A, A, B], readers),
                            ([A, B], readers),
                            ([A, B, C], [readers[0]] * 3)):
            with self.assertRaises(ValueError):
                orc.run_multipage(
                    "mp1", QUESTION, pages, readers=rdrs,
                    analyst_model=self.analyst, contract=contract(),
                    predictions_path=Path(self.s.dir) / "p.jsonl",
                    models=[])
        self.assertEqual(self.receipts("task_start"), [])


if __name__ == "__main__":
    unittest.main()
