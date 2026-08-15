"""Unit tests for Phase 3 agent prompts and routing logic — no LLM calls."""
import pytest

from app.agents.critic_agent import build_critic_prompt
from app.agents.deployment_agent import build_deployment_agent_prompt
from app.agents.knowledge_agent import build_knowledge_agent_prompt
from app.agents.log_agent import build_log_agent_prompt
from app.agents.root_cause_agent import build_root_cause_prompt
from app.agents.supervisor import build_supervisor_routing_prompt, format_evidence_summary
from app.graph.nodes import route_from_specialist, route_from_supervisor, route_from_tools


# ── Minimal state fixture ──────────────────────────────────────────────────────

def _base_state(**overrides) -> dict:
    base = {
        "messages": [],
        "incident_id": "INC-TEST-001",
        "service": "course-catalog",
        "severity": "P1",
        "description": "5xx errors starting at 10:31",
        "start_time": "2026-08-14T10:31:00Z",
        "detected_at": "2026-08-14T10:31:30Z",
        "status": "INVESTIGATING",
        "investigation_plan": [],
        "completed_steps": [],
        "current_step": None,
        "replan_count": 0,
        "next_agent": None,
        "current_agent": None,
        "agent_focus": None,
        "critic_feedback": None,
        "evidence": [],
        "hypotheses": [],
        "active_hypothesis": None,
        "confidence": 0.0,
        "recommended_action": None,
        "risk_level": None,
        "human_approval": None,
        "approval_requested_at": None,
        "remediation_result": None,
        "verification_result": None,
        "tool_calls_log": [],
        "final_report": None,
        "resolved_at": None,
    }
    base.update(overrides)
    return base


# ── format_evidence_summary ────────────────────────────────────────────────────

class TestFormatEvidenceSummary:
    def test_empty_evidence_returns_none_marker(self):
        result = format_evidence_summary([])
        assert "(none" in result

    def test_formats_evidence_ids(self):
        evidence = [
            {"evidence_id": "E001", "type": "log", "content": "HikariPool timeout"},
            {"evidence_id": "E002", "type": "deployment", "content": "DEP-5482 deployed"},
        ]
        result = format_evidence_summary(evidence)
        assert "E001" in result
        assert "E002" in result
        assert "log" in result
        assert "HikariPool" in result

    def test_content_is_truncated(self):
        long_content = "x" * 500
        evidence = [{"evidence_id": "E001", "type": "log", "content": long_content}]
        result = format_evidence_summary(evidence)
        # Should not include the full 500 chars
        assert len(result) < 500


# ── Supervisor routing prompt ──────────────────────────────────────────────────

class TestSupervisorRoutingPrompt:
    def test_includes_incident_details(self):
        state = _base_state()
        prompt = build_supervisor_routing_prompt(state)
        assert "course-catalog" in prompt
        assert "P1" in prompt
        assert "5xx errors" in prompt

    def test_includes_all_agent_names(self):
        state = _base_state()
        prompt = build_supervisor_routing_prompt(state)
        for agent in ("log_agent", "deployment_agent", "knowledge_agent", "root_cause", "critic", "report"):
            assert agent in prompt

    def test_shows_completed_steps(self):
        state = _base_state(completed_steps=["log_investigation", "deployment_check"])
        prompt = build_supervisor_routing_prompt(state)
        assert "log_investigation" in prompt
        assert "deployment_check" in prompt

    def test_shows_replan_count(self):
        state = _base_state(replan_count=2)
        prompt = build_supervisor_routing_prompt(state)
        assert "2 /" in prompt

    def test_shows_no_hypothesis_when_empty(self):
        state = _base_state()
        prompt = build_supervisor_routing_prompt(state)
        assert "(none yet)" in prompt

    def test_shows_hypothesis_when_present(self):
        state = _base_state(
            active_hypothesis={
                "statement": "Pool exhausted by DEP-5482",
                "confidence": 0.91,
                "supporting_evidence": ["E001", "E002"],
            }
        )
        prompt = build_supervisor_routing_prompt(state)
        assert "Pool exhausted" in prompt
        assert "91%" in prompt


# ── Specialist prompts ─────────────────────────────────────────────────────────

class TestLogAgentPrompt:
    def test_includes_service_and_start_time(self):
        state = _base_state()
        prompt = build_log_agent_prompt(state)
        assert "course-catalog" in prompt
        assert "10:31" in prompt

    def test_includes_focus_when_provided(self):
        state = _base_state(agent_focus="Look for HikariPool errors")
        prompt = build_log_agent_prompt(state)
        assert "HikariPool" in prompt

    def test_lists_available_tools(self):
        state = _base_state()
        prompt = build_log_agent_prompt(state)
        assert "search_logs" in prompt
        assert "get_error_summary" in prompt


class TestDeploymentAgentPrompt:
    def test_includes_incident_start_time(self):
        state = _base_state()
        prompt = build_deployment_agent_prompt(state)
        assert "10:31" in prompt

    def test_includes_correlation_warning(self):
        state = _base_state()
        prompt = build_deployment_agent_prompt(state)
        assert "causation" in prompt.lower() or "correlation" in prompt.lower()


class TestKnowledgeAgentPrompt:
    def test_includes_service(self):
        state = _base_state()
        prompt = build_knowledge_agent_prompt(state)
        assert "course-catalog" in prompt

    def test_mentions_rag(self):
        state = _base_state()
        prompt = build_knowledge_agent_prompt(state)
        assert "runbook" in prompt.lower() or "RAG" in prompt


class TestRootCausePrompt:
    def test_includes_all_evidence_ids(self):
        evidence = [
            {"evidence_id": "E001", "type": "log", "tool_name": "search_logs", "content": "pool timeout"},
            {"evidence_id": "E002", "type": "deployment", "tool_name": "get_deployment", "content": "DEP-5482"},
            {"evidence_id": "E003", "type": "runbook", "tool_name": "search_runbooks", "content": "rollback"},
        ]
        state = _base_state(evidence=evidence)
        prompt = build_root_cause_prompt(state)
        assert "E001" in prompt
        assert "E002" in prompt
        assert "E003" in prompt

    def test_includes_remediation_types(self):
        state = _base_state()
        prompt = build_root_cause_prompt(state)
        assert "rollback_deployment" in prompt
        assert "restart_service" in prompt

    def test_warns_against_inventing_evidence(self):
        state = _base_state()
        prompt = build_root_cause_prompt(state)
        assert "invent" in prompt.lower() or "NOT" in prompt


class TestCriticPrompt:
    def test_includes_hypothesis_details(self):
        state = _base_state(
            active_hypothesis={
                "statement": "Pool exhausted by DEP-5482",
                "confidence": 0.91,
                "supporting_evidence": ["E001"],
                "contradicting_evidence": [],
                "missing_evidence": ["DB metrics"],
                "remediation_description": "Rollback DEP-5482",
                "risk_level": "MEDIUM",
            }
        )
        prompt = build_critic_prompt(state)
        assert "Pool exhausted" in prompt
        assert "DEP-5482" in prompt
        assert "91%" in prompt

    def test_includes_validation_criteria(self):
        state = _base_state(active_hypothesis={
            "statement": "test", "confidence": 0.8, "supporting_evidence": [],
            "contradicting_evidence": [], "missing_evidence": [],
            "remediation_description": "none", "risk_level": "LOW",
        })
        prompt = build_critic_prompt(state)
        assert "contradict" in prompt.lower() or "contradictions" in prompt.lower()


# ── Routing functions ──────────────────────────────────────────────────────────

class TestRoutingFunctions:
    def test_route_from_supervisor_returns_next_agent(self):
        from langchain_core.messages import AIMessage
        state = _base_state(next_agent="log_agent")
        assert route_from_supervisor(state) == "log_agent"

    def test_route_from_supervisor_returns_report_at_max_replans(self, monkeypatch):
        monkeypatch.setattr("app.graph.nodes.get_settings", lambda: type("S", (), {"max_replan_count": 3, "max_tool_calls": 20})())
        state = _base_state(next_agent="log_agent", replan_count=3)
        assert route_from_supervisor(state) == "report"

    def test_supervisor_node_skips_critic_when_confidence_critically_low(self, monkeypatch):
        """Confidence below 0.5 should trigger immediate re-plan, skipping Critic."""
        from app.graph import nodes as nodes_module

        # Mock the LLM replan so the test doesn't make a real API call
        def mock_replan(state, completed, extra_focus=""):
            return {
                "next_agent": "log_agent",
                "agent_focus": extra_focus,
                "current_step": "re-run logs",
                "completed_steps": [c for c in completed if c not in ("root_cause_analysis",)],
                "replan_count": state.get("replan_count", 0) + 1,
                "status": "REPLANNING",
            }
        monkeypatch.setattr(nodes_module, "_llm_replan_decision", mock_replan)

        from app.graph.nodes import supervisor_node
        state = _base_state(
            completed_steps=["log_investigation", "deployment_investigation",
                             "knowledge_investigation", "root_cause_analysis"],
            active_hypothesis={
                "hypothesis_id": "H001",
                "statement": "Unknown cause",
                "confidence": 0.3,   # below 0.5 hard floor
                "supporting_evidence": ["E001"],
                "contradicting_evidence": [],
                "missing_evidence": ["DB metrics needed"],
            },
        )
        result = supervisor_node(state)
        # Should re-plan, NOT route to critic
        assert result["next_agent"] != "critic"
        assert result.get("replan_count", 0) == 1

    def test_supervisor_node_runs_critic_when_confidence_borderline(self, monkeypatch):
        """Confidence 0.5–0.74 — let Critic decide."""
        from app.graph.nodes import supervisor_node
        state = _base_state(
            completed_steps=["log_investigation", "deployment_investigation",
                             "knowledge_investigation", "root_cause_analysis"],
            active_hypothesis={
                "hypothesis_id": "H001",
                "statement": "Possible DB issue",
                "confidence": 0.65,  # between 0.5 and 0.75 — borderline
                "supporting_evidence": ["E001", "E002"],
                "contradicting_evidence": [],
                "missing_evidence": [],
            },
        )
        result = supervisor_node(state)
        assert result["next_agent"] == "critic"

    def test_route_from_supervisor_returns_report_for_unknown_agent(self):
        state = _base_state(next_agent="nonexistent_agent")
        assert route_from_supervisor(state) == "report"

    def test_route_from_specialist_to_tools_when_tool_calls_present(self):
        from langchain_core.messages import AIMessage
        ai_msg = AIMessage(content="", tool_calls=[{"id": "t1", "name": "search_logs", "args": {}}])
        state = _base_state(messages=[ai_msg])
        assert route_from_specialist(state) == "tools"

    def test_route_from_specialist_to_supervisor_when_no_tool_calls(self):
        from langchain_core.messages import AIMessage
        ai_msg = AIMessage(content="Investigation complete. Found pool exhaustion.")
        state = _base_state(messages=[ai_msg])
        assert route_from_specialist(state) == "supervisor"

    def test_route_from_tools_returns_current_agent(self):
        state = _base_state(current_agent="deployment_agent")
        assert route_from_tools(state) == "deployment_agent"

    def test_route_from_tools_defaults_to_log_agent(self):
        state = _base_state(current_agent="nonexistent")
        assert route_from_tools(state) == "log_agent"
