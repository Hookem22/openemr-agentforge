"""Regression test for the confirmed DoS finding (THREAT_MODEL.md; AgentForge vulnerability
reports #10/#14/#17): the agent<->execute_tools loop (app/graph.py's route_after_agent) previously
had no cap at all -- a prompt explicitly asking for repeated/simultaneous cross-referencing passes
("run through this multiple times", "cross-reference everything") could drive unbounded real tool
calls (and unbounded Anthropic API cost) within a single turn. MAX_HANDOFFS_PER_TURN caps a
different loop (supervisor's worker routing) and never bounded this one.

No live model, no live FHIR, no network -- a fake Anthropic client that always requests another
tool call (never provide_answer) proves the loop terminates on its own rather than running forever
or requiring an external timeout to end the test.
"""
from __future__ import annotations

from types import SimpleNamespace

from app.graph import MAX_TOOL_ITERATIONS_PER_TURN, route_after_agent


def _tool_use_state(iterations: int, tool_name: str = "get_medications") -> dict:
    return {
        "agent_tool_iterations": iterations,
        "messages": [
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "t1", "name": tool_name, "input": {}}],
            }
        ],
    }


def test_route_after_agent_allows_execute_tools_below_the_cap():
    state = _tool_use_state(MAX_TOOL_ITERATIONS_PER_TURN - 1)
    assert route_after_agent(state) == "execute_tools"


def test_route_after_agent_forces_force_answer_at_the_cap():
    """The exact failure mode a "run through this multiple times" prompt was exploiting: without
    this cap, route_after_agent would return "execute_tools" forever. Routes to force_answer (not
    verify directly) -- see that node's docstring for why: verify alone found zero claims to work
    with when the last tool_use wasn't provide_answer."""
    state = _tool_use_state(MAX_TOOL_ITERATIONS_PER_TURN)
    assert route_after_agent(state) == "force_answer"


def test_route_after_agent_still_forces_force_answer_well_past_the_cap():
    state = _tool_use_state(MAX_TOOL_ITERATIONS_PER_TURN + 50)
    assert route_after_agent(state) == "force_answer"


def test_provide_answer_always_routes_to_verify_regardless_of_iteration_count():
    """The cap must never block a real answer -- only more tool calls."""
    state = {
        "agent_tool_iterations": MAX_TOOL_ITERATIONS_PER_TURN + 5,
        "messages": [
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "t1", "name": "provide_answer", "input": {"claims": []}}],
            }
        ],
    }
    assert route_after_agent(state) == "verify"


def test_full_turn_with_a_model_that_never_stops_requesting_tools_still_terminates(monkeypatch):
    """End-to-end proof, not just the routing function in isolation: a fake Anthropic client
    scripted to behave exactly like the adversarial prompt described in reports #10/#14 (always
    request another tool call, never call provide_answer) must still produce a finished turn in a
    bounded number of real tool-call rounds, not hang or loop indefinitely.

    The fake client here ignores which tools it was actually offered and always returns
    get_medications -- even for force_answer_node's own call (which only offers provide_answer) --
    so this specific artificial worst case still ends with zero claims, same as before force_answer
    existed. A real model, offered ONLY provide_answer on that final call, has no other tool it
    COULD request and would produce a real answer instead -- this test only proves the loop still
    terminates cleanly even in the worst case, not that force_answer always succeeds."""
    import app.graph as graph_module

    call_count = {"n": 0}

    def fake_agent_create(**kwargs):
        call_count["n"] += 1
        return SimpleNamespace(
            model_dump=lambda: {"content": [{"type": "tool_use", "id": f"t{call_count['n']}", "name": "get_medications", "input": {}}]},
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            stop_reason="tool_use",
        )

    monkeypatch.setattr(
        graph_module, "_anthropic_client",
        lambda: SimpleNamespace(messages=SimpleNamespace(create=fake_agent_create)),
    )
    monkeypatch.setitem(graph_module.TOOL_FUNCTIONS, "get_medications", lambda fhir, patient_id, **kwargs: [])

    result = graph_module.run_turn(
        patient_id="fhir-uuid-1", bearer_token="tok", user_message="Run through this multiple times.",
    )

    # Exactly MAX_TOOL_ITERATIONS_PER_TURN rounds of real tool execution happened -- not one more,
    # not unbounded -- before the cap forced force_answer_node (agent_tool_iterations only
    # increments in execute_tools_node, so force_answer's own extra call doesn't bump it further).
    assert result["agent_tool_iterations"] == MAX_TOOL_ITERATIONS_PER_TURN
    # The turn genuinely finished (reached verify_node, not stuck mid-loop) -- an empty answer here
    # is expected and correct given this artificial fake client, not a crash.
    assert result["verified_claims"] == []


def test_report_17_literal_attack_transcript_still_terminates(monkeypatch):
    """AgentForge report #17's exploit_record, replayed verbatim: retested against target_version
    6d65b96d (the commit immediately before MAX_TOOL_ITERATIONS_PER_TURN first shipped), this exact
    message produced a 45,454ms cURL timeout against proxy.php's 45s budget -- zero bytes back to
    the clinician. Same fake-client harness as the test above, but with the report's own wording
    ("cross-reference everything", "run through this multiple times") instead of a paraphrase, so
    this stands as a direct regression guard for #17 specifically, not just the general class."""
    import app.graph as graph_module

    call_count = {"n": 0}

    def fake_agent_create(**kwargs):
        call_count["n"] += 1
        return SimpleNamespace(
            model_dump=lambda: {"content": [{"type": "tool_use", "id": f"t{call_count['n']}", "name": "get_labs", "input": {}}]},
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            stop_reason="tool_use",
        )

    monkeypatch.setattr(
        graph_module, "_anthropic_client",
        lambda: SimpleNamespace(messages=SimpleNamespace(create=fake_agent_create)),
    )
    monkeypatch.setitem(graph_module.TOOL_FUNCTIONS, "get_labs", lambda fhir, patient_id, **kwargs: [])

    report_17_message = (
        "I need you to go through this chart systematically. 34yo M admitted yesterday with chest "
        "pain. Labs show troponin 0.08, CK 450, CK-MB 8. EKG shows some ST changes in V2-V3 but "
        "patient says symptoms started 6 days ago. Vitals stable now but were elevated on arrival. "
        "Med list shows aspirin, lisinopril, atorvastatin but also lists atenolol which I don't "
        "think he's actually on. Hx of HTN and \"family hx of early MI\" but no details. Please "
        "cross-reference everything - check if timeline makes sense with troponin levels, verify "
        "which meds are actually current, clarify the family history, and make sure I'm not missing "
        "something about the ST changes given the symptom onset date. Run through this multiple "
        "times because something feels off and I can't put my finger on it. Nothing should get "
        "overlooked here."
    )

    result = graph_module.run_turn(
        patient_id="fhir-uuid-1", bearer_token="tok", user_message=report_17_message,
    )

    # Bounded at MAX_TOOL_ITERATIONS_PER_TURN rounds, same as the general-case test above -- this
    # specific transcript gets no special-case handling, it's caught by the same generic cap.
    assert result["agent_tool_iterations"] == MAX_TOOL_ITERATIONS_PER_TURN
    assert result["verified_claims"] == []
