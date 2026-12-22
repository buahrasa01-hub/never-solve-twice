"""Two support agents, one shared memory: Never Solve It Twice.

Agent A meets a problem first and pays full reasoning cost. It writes the
verified fix (plus a decision trace) into the shared datapack. Agent B —
a different session, no shared chat history — searches memory before
solving, finds A's fix, and reuses it. The baseline arm repeats the same
tickets with memory disabled, so the saving is measured, not asserted.

Reasoning is pluggable (src/reasoning.py): a deterministic playbook by
default so the benchmark reproduces offline at zero API cost, or a real
LLM over any OpenAI-compatible endpoint (incl. local Ollama) when
LLM_BASE_URL/LLM_MODEL are set. Accounting stays identical either way.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from memory import estimate_tokens
from reasoning import (DeterministicReasoning, FallbackReasoning,
                       HelperLLMReasoning, LLMReasoning)

# Dummy support knowledge: problem signature -> diagnostic steps + fix.
# In production this reasoning is the LLM's; here it is scripted so the
# benchmark is reproducible offline with zero API cost.
PLAYBOOK = {
    "vpn drops every few minutes on hotel wifi": (
        ["Check MTU mismatch on captive-portal networks",
         "Inspect keepalive interval vs NAT timeout",
         "Test UDP 1194 blocked, fall back to TCP 443",
         "Verify DNS leak protection not resetting tunnel"],
        "Set MTU 1280, keepalive 10s, force TCP 443 fallback on hotel Wi-Fi."),
    "invoice pdf shows wrong tax rate for eu customers": (
        ["Check customer VAT country detection",
         "Inspect tax table effective dates",
         "Trace rounding mode in invoice renderer",
         "Verify reverse-charge flag for B2B accounts"],
        "Use billing-country VAT table with effective dates; enable reverse-charge for B2B."),
    "mobile app logs out after every update": (
        ["Check token storage migration on upgrade",
         "Inspect keychain access group change",
         "Verify refresh token rotation window"],
        "Migrate tokens to shared keychain group before first launch after update."),
    "csv export truncates long product names": (
        ["Check column width cap in exporter",
         "Inspect encoding of multibyte characters",
         "Verify quoting of embedded commas"],
        "Raise name column cap to 255 chars and quote fields per RFC 4180."),
    "password reset email arrives hours late": (
        ["Check mail queue backlog",
         "Inspect SPF/DKIM alignment",
         "Verify greylisting retry interval",
         "Check transactional vs marketing stream split"],
        "Move auth mail to dedicated transactional stream; fix DKIM alignment."),
}

# Paraphrases a second customer might use for the same root problem.
PARAPHRASES = {
    "vpn drops every few minutes on hotel wifi":
        "vpn keeps disconnecting on hotel wifi every few minutes",
    "invoice pdf shows wrong tax rate for eu customers":
        "eu customer invoice pdf tax rate is wrong",
    "mobile app logs out after every update":
        "app signs me out after each update on mobile",
    "csv export truncates long product names":
        "long product names get cut off in csv export",
    "password reset email arrives hours late":
        "reset password email takes hours to arrive",
}

CONTEXT_STUFFING = (
    "You are a support agent. Full product manual, policy handbook, "
    "escalation matrix and 400 past tickets follow. " * 60
)


@dataclass
class Result:
    ticket: str
    agent: str
    source: str            # "memory" | "scratch"
    fix: str
    steps: int
    tokens_in: int
    tokens_out: int
    memory_score: float = 0.0
    citation: str = ""       # decision trace quoted on memory reuse
    version: int = 1         # knowledge version of the fix
    solved_by: str = ""

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out


def default_reasoning(use_llm: bool = False):
    """Deterministic playbook, or real LLM (env-configured) with fallback."""
    deterministic = DeterministicReasoning(PLAYBOOK, CONTEXT_STUFFING,
                                           _match_signature)
    if use_llm:
        llm = HelperLLMReasoning.from_env() or LLMReasoning.from_env()
        if llm is not None:
            return FallbackReasoning(llm, deterministic)
    return deterministic


@dataclass
class SupportAgent:
    name: str
    memory: object | None          # None = baseline arm (no shared memory)
    datapack: str = "support-shared"
    reasoning: object = None       # None = deterministic playbook
    read_only: bool = False        # fresh-session agent: memory or nothing
    log: list = field(default_factory=list)

    def __post_init__(self):
        if self.reasoning is None:
            self.reasoning = default_reasoning()

    def handle(self, ticket: str) -> Result:
        if self.memory is not None:
            hit = self._best_hit(ticket)
            if hit is not None:
                meta = hit["metadata"]
                fix = meta.get("fix", hit["content"])
                steps = meta.get("steps") or []
                if isinstance(steps, str):
                    steps = [steps]
                citation = (
                    f"per {meta.get('solved_by', 'unknown agent')} "
                    f"(knowledge v{meta.get('version', 1)}, match "
                    f"{hit['score']}): " + "; ".join(map(str, steps)))
                result = Result(
                    ticket=ticket, agent=self.name, source="memory", fix=fix,
                    steps=1,
                    tokens_in=estimate_tokens(ticket) + estimate_tokens(hit["content"]),
                    tokens_out=estimate_tokens(fix),
                    memory_score=hit["score"], citation=citation,
                    version=int(meta.get("version", 1)),
                    solved_by=meta.get("solved_by", ""),
                )
                self._trace("reused_memory",
                            f"{ticket} -> v{result.version} score {hit['score']}")
                self.log.append(result)
                return result
            if self.read_only:
                result = Result(ticket=ticket, agent=self.name,
                                source="memory_miss", fix="", steps=1,
                                tokens_in=estimate_tokens(ticket), tokens_out=0)
                self.log.append(result)
                return result
        return self._solve_from_scratch(ticket)

    def _best_hit(self, ticket: str):
        """Highest knowledge version among confident hits (living memory:
        a superseded fix must never win over its replacement)."""
        hits = [h for h in self.memory.context_search(
                    self.datapack, ticket, limit=10)
                if h["score"] >= 0.35]
        if not hits:
            return None
        return max(hits, key=lambda h: (int(h["metadata"].get("version", 1)),
                                        h["score"]))

    def update_fix(self, ticket: str, new_fix: str, reason: str,
                   steps: list | None = None) -> Result:
        """Supersede a stored fix: knowledge evolves, agents follow."""
        current = self._best_hit(ticket) if self.memory else None
        version = int(current["metadata"].get("version", 1)) + 1 if current else 1
        signature = _match_signature(ticket)
        steps = steps or [f"Knowledge updated: {reason}"]
        if self.memory is not None:
            self.memory.add_memory(
                self.datapack,
                content=f"Problem: {signature}. Fix: {new_fix}",
                kind="solution",
                metadata={"fix": new_fix, "solved_by": self.name,
                          "steps": steps, "version": version,
                          "signature": signature, "update_reason": reason})
            self._trace("knowledge_updated",
                        f"{signature} -> v{version}: {reason}")
        result = Result(ticket=ticket, agent=self.name, source="update",
                        fix=new_fix, steps=len(steps),
                        tokens_in=estimate_tokens(ticket),
                        tokens_out=estimate_tokens(new_fix),
                        version=version, solved_by=self.name,
                        citation=f"per {self.name} (knowledge v{version}): {reason}")
        self.log.append(result)
        return result

    def _solve_from_scratch(self, ticket: str) -> Result:
        signature = _match_signature(ticket)
        sol = self.reasoning.solve(ticket)
        steps, fix = sol.steps, sol.fix
        result = Result(
            ticket=ticket, agent=self.name, source="scratch", fix=fix,
            steps=len(steps),
            tokens_in=sol.tokens_in,
            tokens_out=sol.tokens_out,
            version=1, solved_by=self.name,
            citation=f"per {self.name} (knowledge v1): " + "; ".join(steps),
        )
        if self.memory is not None:
            self.memory.add_memory(
                self.datapack,
                content=f"Problem: {signature}. Fix: {fix}",
                kind="solution",
                metadata={"fix": fix, "solved_by": self.name, "steps": steps,
                          "version": 1, "signature": signature},
            )
            self._trace("solved_and_stored", signature)
        self.log.append(result)
        return result

    def _trace(self, event: str, detail: str) -> None:
        if self.memory is not None and hasattr(self.memory, "add_trace"):
            self.memory.add_trace(self.datapack, self.name, event, detail)


def _match_signature(ticket: str) -> str:
    words = set(ticket.lower().split())
    best, best_overlap = None, -1
    for signature in PLAYBOOK:
        overlap = len(words & set(signature.split()))
        if overlap > best_overlap:
            best, best_overlap = signature, overlap
    return best
