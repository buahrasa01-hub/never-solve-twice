import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agents import PARAPHRASES, SupportAgent
from memory import LocalMekoMock


def test_second_agent_reuses_first_agents_fix():
    mem = LocalMekoMock()
    a = SupportAgent("A", mem)
    b = SupportAgent("B", mem)
    ticket = "vpn drops every few minutes on hotel wifi"
    r1 = a.handle(ticket)
    r2 = b.handle(PARAPHRASES[ticket])
    assert r1.source == "scratch"
    assert r2.source == "memory"
    assert r1.fix == r2.fix
    assert r2.tokens < r1.tokens * 0.2


def test_baseline_never_reuses():
    a = SupportAgent("A", None)
    ticket = "csv export truncates long product names"
    assert a.handle(ticket).source == "scratch"
    assert a.handle(PARAPHRASES[ticket]).source == "scratch"


def test_datapack_isolation():
    mem = LocalMekoMock()
    mem.add_memory("pack-1", "Problem: vpn drops hotel wifi. Fix: MTU 1280")
    assert mem.context_search("pack-2", "vpn hotel wifi") == []
    assert mem.datapack_list()[0]["id"] == "pack-1"


def test_remote_meko_normalizes_official_wire_shapes():
    """Fake transport replaying the official repo's documented shapes."""
    from memory import RemoteMeko
    calls = []

    def transport(payload):
        calls.append(payload)
        tool = payload["params"]["name"]
        if tool == "datapack_list":
            body = [{"datapack_id": "dp-1", "datapack_name": "support-shared"}]
        elif tool == "memory_add":
            body = {"results": [{"id": "m1", "event": "ADD"}]}
        elif tool == "context_search":
            body = {"results": {"knowledge_base": [], "conversation": {"hits": []},
                                "memory": [{"id": "m1", "score": 0.91,
                                            "memory": "Problem: vpn. Fix: MTU 1280",
                                            "metadata": {"kind": "solution",
                                                         "fix": "MTU 1280"}}]},
                    "token_savings": {"tokens_saved": 9800}}
        else:
            raise AssertionError(tool)
        import json as _json
        return {"jsonrpc": "2.0", "id": payload["id"],
                "result": {"content": [{"type": "text", "text": _json.dumps(body)}],
                           "structuredContent": {"result": _json.dumps(body)}}}

    remote = RemoteMeko("http://127.0.0.1:7777/mcp", "dummy", transport=transport)
    assert remote.datapack_list() == [{"id": "dp-1", "name": "support-shared"}]
    remote.add_memory("dp-1", "Problem: vpn. Fix: MTU 1280",
                      metadata={"fix": "MTU 1280"})
    hits = remote.context_search("dp-1", "vpn drops on hotel wifi")
    assert hits[0]["score"] == 0.91 and hits[0]["metadata"]["fix"] == "MTU 1280"
    # Write tool must be memory_add, with conversation/agent ids present.
    write = [c for c in calls if c["params"]["name"] == "memory_add"][0]
    args = write["params"]["arguments"]
    assert args["conversation_id"] and args["agent_id"] and args["datapack_id"] == "dp-1"


def test_llm_reasoning_parses_and_accounts_usage():
    from reasoning import LLMReasoning
    def transport(payload):
        assert payload["model"] == "qwen2.5:3b"
        return {"choices": [{"message": {"content":
                    '```json\n{"steps": ["check MTU", "check NAT"],'
                    ' "fix": "MTU 1280"}\n```'}}],
                "usage": {"prompt_tokens": 111, "completion_tokens": 22}}
    llm = LLMReasoning("http://127.0.0.1:11434/v1", "qwen2.5:3b",
                       transport=transport)
    sol = llm.solve("vpn drops on hotel wifi")
    assert sol.steps == ["check MTU", "check NAT"] and sol.fix == "MTU 1280"
    assert (sol.tokens_in, sol.tokens_out) == (111, 22)


def test_llm_failure_falls_back_to_playbook():
    from agents import default_reasoning
    from reasoning import FallbackReasoning, LLMReasoning
    def boom(payload):
        raise ConnectionError("endpoint down")
    llm = LLMReasoning("http://127.0.0.1:9/v1", "x", transport=boom)
    agent_reasoning = FallbackReasoning(llm, default_reasoning())
    sol = agent_reasoning.solve("vpn drops every few minutes on hotel wifi")
    assert "MTU 1280" in sol.fix and "LLM failed" in sol.backend


def test_three_agents_trace_citation_and_living_memory():
    from agents import PARAPHRASES, SupportAgent
    from memory import LocalMekoMock
    mem = LocalMekoMock()
    a = SupportAgent("Agent-A", mem, datapack="dp")
    b = SupportAgent("Agent-B", mem, datapack="dp")
    c = SupportAgent("Agent-C", mem, datapack="dp", read_only=True)
    t = "vpn drops every few minutes on hotel wifi"
    a.handle(t)
    r2 = b.handle(PARAPHRASES[t])
    assert r2.source == "memory" and r2.version == 1
    assert "Agent-A" in r2.citation and "MTU" in r2.citation  # trace quoted
    a.update_fix(t, "WireGuard-over-HTTPS, MTU 1280.", "TCP fallback deprecated")
    r4 = c.handle(PARAPHRASES[t])  # read-only fresh agent, newest knowledge
    assert r4.source == "memory" and r4.version == 2
    assert "WireGuard" in r4.fix and "v2" in r4.citation
    miss = c.handle("quantum flux capacitor recalibration schedule")
    assert miss.source == "memory_miss" and miss.fix == ""


if __name__ == "__main__":
    test_second_agent_reuses_first_agents_fix()
    test_baseline_never_reuses()
    test_datapack_isolation()
    test_remote_meko_normalizes_official_wire_shapes()
    test_llm_reasoning_parses_and_accounts_usage()
    test_llm_failure_falls_back_to_playbook()
    test_three_agents_trace_citation_and_living_memory()
    print("7 tests passed (incl. RemoteMeko wire shapes + LLM reasoning)")
