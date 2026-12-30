"""Specialist agent: bounded tool loop behind the trust wrapper.

The model investigates: it may call tools (each gated, receipted, and
costed by ToolWrapper) up to fixed limits. When it stops calling tools, its
final reply becomes a typed message. If it says CANNOT_VERIFY, or the
budget runs out, or a tool needs human approval, the result is an
escalation — never a guess. The final call is offered no tools, so the
loop converges to an answer or an explicit escalation.
"""
from __future__ import annotations

import time
from contextlib import nullcontext

from .fixture import ESCALATE_TEXT
from .ledger import LedgerError, call_estimate
from .messages import AgentMessage
from .tools import NeedsApproval, ToolDenied, ToolFailed

ANSWER_RECEIPT_CHARS = 2000

# Per-tool-result cap. 2000 hid a graded answer sitting at byte ~2500 of a
# 6173-byte file (measured live); 12000 covers whole source files while
# still bounding context. Truncation is always marked, never silent.
MAX_TOOL_CHARS = 12000
# B4 readers carry one whole fetched page: the fetcher caps extracted
# text at fetcher.MAX_TEXT_CHARS (48k), and the tool result is that text
# plus its envelope (snapshot hash, URL, status). Only the multi-page
# runner passes this; every other path keeps MAX_TOOL_CHARS.
READER_MAX_TOOL_CHARS = 50_000

# B4 run 4: readers' answers came back empty or cut mid-JSON. An answer
# that is empty, or that the provider ended at its output cap, gets one
# more call with this note; a deliberate CANNOT_VERIFY does not.
CUT_REPLY_NOTE = ("Your previous reply was empty or was cut off before it"
                  " finished. Reply again with the complete answer only,"
                  " and keep it short.")


class Specialist:
    def __init__(self, agent_id: str, model, tools, *,
                 max_model_calls: int = 6, max_tool_calls: int = 8,
                 model_estimate_nano: int,
                 investigator_prompt: str | None = None,
                 approval_timeout_seconds: float = 600.0,
                 max_tool_chars: int = MAX_TOOL_CHARS):
        """model_estimate_nano is required: 0 asserts the builder knows the
        model is free. Metering is never silently off. Budgets fit
        list-then-read exploration (measured live: 4 tools starve it)."""
        if not isinstance(model_estimate_nano, int) or model_estimate_nano < 0:
            raise ValueError("model_estimate_nano must be a non-negative int")
        self.agent_id = agent_id
        self.model = model
        self.tools = tools
        self.max_model_calls = max_model_calls
        self.max_tool_calls = max_tool_calls
        self.model_estimate_nano = model_estimate_nano
        self.investigator_prompt = investigator_prompt
        self.approval_timeout_seconds = approval_timeout_seconds
        # Per-result cap. B4 readers carry one whole page (the fetcher
        # already capped its text); every other path keeps the default.
        if not isinstance(max_tool_chars, int) or max_tool_chars < 1:
            raise ValueError("max_tool_chars must be a positive int")
        self.max_tool_chars = max_tool_chars

    def investigate(self, task_id: str, brief: str) -> AgentMessage:
        self.tools.clear_cache()
        messages = [{"role": "brief", "text": brief}]
        tool_calls_made = 0
        cost_nano = 0
        cut_retried = False
        for call_no in range(self.max_model_calls):
            reservation = None
            if self.model_estimate_nano > 0:
                try:
                    reservation = self.tools.ledger.reserve(
                        task_id, call_estimate(
                            self.model, self.model_estimate_nano,
                            messages, self.investigator_prompt),
                        provider=getattr(self.model, "provider", ""),
                        model=getattr(self.model, "model", ""))
                except LedgerError as exc:
                    return self._escalated(
                        task_id, brief, cost_nano,
                        f"spend cap refused model call: {exc}")
            # Convergence: the final model call, and any call after the
            # tools run out, is offered no tools, so exploration cannot
            # spend the budget answering was meant for. Tool calls in a
            # stripped reply are void.
            tools_out = tool_calls_made >= self.max_tool_calls
            last_call = call_no == self.max_model_calls - 1
            converging = tools_out or last_call
            offered = [] if converging \
                else self.tools.registry.definitions()
            call_started = time.perf_counter()
            # complete() + the cost read-back is one atomic unit (see
            # Orchestrator._complete): a shared model must not settle
            # one call with another call's cost.
            model_mu = getattr(self.model, "mu", None) or nullcontext()
            with model_mu:
                if self.investigator_prompt is None:
                    reply = self.model.complete(messages, tools=offered)
                else:
                    reply = self.model.complete(
                        messages, tools=offered,
                        system_prompt=self.investigator_prompt)
                call_ms = int((time.perf_counter() - call_started) * 1000)
                if reservation is not None:
                    actual = getattr(self.model, "last_cost_nano", 0) or 0
                    self.tools.ledger.settle(reservation, actual)
                    cost_nano += actual
            calls = [] if converging else reply.get("tool_calls", [])
            detail = {"finish": "tools" if calls else "answer",
                      "provider": getattr(self.model, "provider",
                                          "fixture"),
                      "model": getattr(self.model, "model", "?"),
                      "duration_ms": call_ms}
            info = reply.get("call_info")
            if not isinstance(info, dict):
                info = {}
            detail.update(info)
            if not calls:
                # The answer is receipted (capped) before it is judged,
                # so an escalation or an unparseable reply can be read
                # afterwards (B4 run 3: two readers escalated and their
                # replies were lost).
                answer = str(reply.get("text", "") or "")
                detail["text"] = answer[:ANSWER_RECEIPT_CHARS]
                detail["text_chars"] = len(answer)
            self.tools.receipts.append(
                agent_id=self.agent_id, task_id=task_id, action="model_call",
                detail=detail, outcome="ok")
            if not calls:
                text = reply.get("text", "")
                cut = not text or info.get("finish_reason") == "length"
                if cut and text != ESCALATE_TEXT and not cut_retried \
                        and not last_call:
                    cut_retried = True
                    self.tools.receipts.append(
                        agent_id=self.agent_id, task_id=task_id,
                        action="cut_reply_retry",
                        detail={"text_chars": len(str(text or "")),
                                "finish_reason": info.get("finish_reason",
                                                          "")},
                        outcome="ok")
                    messages.append({"role": "retry_note",
                                     "text": CUT_REPLY_NOTE})
                    continue
                if text == ESCALATE_TEXT or not text:
                    if tools_out:
                        return self._escalated(task_id, brief, cost_nano,
                                               "tool budget exhausted")
                    if last_call:
                        return self._escalated(task_id, brief, cost_nano,
                                               "model budget exhausted")
                    return AgentMessage(
                        sender=self.agent_id, task_id=task_id,
                        claim=f"{ESCALATE_TEXT}: {brief[:80]}",
                        cost_nano=cost_nano, escalated=True)
                return AgentMessage(
                    sender=self.agent_id, task_id=task_id, claim=text,
                    evidence=reply.get("evidence", []),
                    findings=reply.get("findings", []),
                    confidence=reply.get("confidence", 0.0),
                    cost_nano=cost_nano)
            tools_left = self.max_tool_calls - tool_calls_made
            models_left = self.max_model_calls - (call_no + 1)
            if tools_left <= 2 or models_left <= 1:
                messages.append(
                    {"role": "budget",
                     "text": f"{tools_left} tool calls and {models_left}"
                             " model calls remain. Finish reading and answer"
                             " now; do not start new exploration."})
            for call in calls:
                if tool_calls_made >= self.max_tool_calls:
                    return self._escalated(task_id, brief, cost_nano,
                                           "tool budget exhausted")
                tool_calls_made += 1
                name = call.get("tool", "")
                args = call.get("args", {})
                # Model-supplied labels are ignored: the registry declares
                # the tool's class and cost.
                approved = False
                while True:
                    try:
                        out = self.tools.call(name, args, approved=approved)
                    except NeedsApproval as exc:
                        if approved:
                            return self._escalated(
                                task_id, brief, cost_nano,
                                "approved call asked again:"
                                f" {exc.request['tool']}")
                        # Pause, don't fail: the operator decides in the
                        # monitor, and the investigation resumes unpaid —
                        # waiting consumes time, never budget.
                        decision = self.tools.await_approval(
                            exc.request["id"], self.approval_timeout_seconds)
                        if decision != "approved":
                            why = ("denied" if decision == "denied"
                                   else "timed out")
                            return self._escalated(
                                task_id, brief, cost_nano,
                                f"needs approval: {exc.request['action_class']}"
                                f" {exc.request['tool']} ({why})")
                        approved = True
                        continue
                    except ToolDenied as exc:
                        if exc.code == "SCOPE_EXCLUDED":
                            # Scope is a fence, not a cliff: the denial
                            # names the allowed paths, so the model can
                            # comply and continue. Policy denials stay
                            # fatal below.
                            messages.append(
                                {"role": "tool_error",
                                 "text": f"{name} denied: {exc}"[:500]})
                            out = None
                            break
                        return self._escalated(
                            task_id, brief, cost_nano, f"tool denied: {exc}")
                    except ToolFailed as exc:
                        messages.append({"role": "tool_error",
                                         "text": f"{name} failed"
                                                 f" (seq {exc.seq})"})
                        out = None
                        break
                    break
                if out is None:
                    continue
                cost_nano += out["cost_nano"]
                full = str(out["result"])
                cap = self.max_tool_chars
                if len(full) > cap:
                    text = (full[:cap] +
                            f"\n[truncated: showing {cap} of"
                            f" {len(full)} chars]")
                else:
                    text = full
                messages.append({"role": "tool_result", "tool": name,
                                 "args": args, "text": text})
        return self._escalated(task_id, brief, cost_nano,
                               "model budget exhausted")

    def _escalated(self, task_id: str, brief: str, cost_nano: int,
                   why: str) -> AgentMessage:
        return AgentMessage(sender=self.agent_id, task_id=task_id,
                            claim=f"{ESCALATE_TEXT}: {why} [{brief[:60]}]",
                            cost_nano=cost_nano, escalated=True)
