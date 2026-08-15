"""LangGraph incident investigation graph — Phase 3+ multi-agent architecture."""
from functools import lru_cache

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.graph.nodes import (
    agent_tool_node,
    approval_gate_node,
    critic_node,
    deployment_agent_node,
    execution_node,
    knowledge_agent_node,
    log_agent_node,
    report_node,
    root_cause_node,
    route_from_approval_gate,
    route_from_specialist,
    route_from_supervisor,
    route_from_tools,
    route_from_verification,
    supervisor_node,
    verification_node,
)
from app.graph.state import IncidentState


@lru_cache(maxsize=1)
def build_graph():
    """Build and compile the multi-agent LangGraph investigation graph.

    Topology:

        START → supervisor
        supervisor → log_agent | deployment_agent | knowledge_agent
                   | root_cause | critic | execution | report

        Each specialist ← agent_tools (tool-call loop)
        root_cause   → supervisor
        critic       → supervisor
        execution    → verification → report (resolved) or supervisor (still failing)
        report       → END
    """
    builder = StateGraph(IncidentState)

    # ── Nodes ────────────────────────────────────────────────────────────────
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("log_agent", log_agent_node)
    builder.add_node("deployment_agent", deployment_agent_node)
    builder.add_node("knowledge_agent", knowledge_agent_node)
    builder.add_node("root_cause", root_cause_node)
    builder.add_node("critic", critic_node)
    builder.add_node("approval_gate", approval_gate_node)
    builder.add_node("execution", execution_node)
    builder.add_node("verification", verification_node)
    builder.add_node("tools", agent_tool_node)
    builder.add_node("report", report_node)

    # ── Edges ─────────────────────────────────────────────────────────────────
    builder.add_edge(START, "supervisor")

    builder.add_conditional_edges(
        "supervisor",
        route_from_supervisor,
        {
            "log_agent": "log_agent",
            "deployment_agent": "deployment_agent",
            "knowledge_agent": "knowledge_agent",
            "root_cause": "root_cause",
            "critic": "critic",
            "approval_gate": "approval_gate",
            "report": "report",
        },
    )

    for agent_name in ("log_agent", "deployment_agent", "knowledge_agent"):
        builder.add_conditional_edges(
            agent_name,
            route_from_specialist,
            {"tools": "tools", "supervisor": "supervisor"},
        )

    builder.add_conditional_edges(
        "tools",
        route_from_tools,
        {
            "log_agent": "log_agent",
            "deployment_agent": "deployment_agent",
            "knowledge_agent": "knowledge_agent",
        },
    )

    # Analysis nodes return to supervisor
    builder.add_edge("root_cause", "supervisor")
    builder.add_edge("critic", "supervisor")

    # Approval gate — pauses for human, then routes to execution or supervisor
    builder.add_conditional_edges(
        "approval_gate",
        route_from_approval_gate,
        {"execution": "execution", "supervisor": "supervisor"},
    )

    # Execution → verification → report or re-plan
    builder.add_edge("execution", "verification")
    builder.add_conditional_edges(
        "verification",
        route_from_verification,
        {"report": "report", "supervisor": "supervisor"},
    )

    builder.add_edge("report", END)

    memory = MemorySaver()
    return builder.compile(checkpointer=memory)




def get_graph():
    return build_graph()
