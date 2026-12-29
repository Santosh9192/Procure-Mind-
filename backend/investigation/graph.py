"""Fixed LangGraph for the investigation workflow.

The graph has no cycles. A supervisor step limit and LangGraph's recursion limit
both stop runaway execution.
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from investigation.context import InvestigationContext
from investigation.nodes import (
    audit_logging,
    evidence_aggregation,
    evidence_retrieval,
    human_review,
    instrument,
    invoice_analysis,
    purchase_order_matching,
    recommendation,
    report_generation,
    route_after_supervisor,
    supervisor,
    synthesis,
    vendor_analysis,
)
from investigation.state import InvestigationState


def build_graph(ctx: InvestigationContext):
    graph = StateGraph(InvestigationState)

    graph.add_node("supervisor", instrument(ctx, "supervisor", lambda state: supervisor(ctx, state)))
    graph.add_node(
        "invoice_analysis", instrument(ctx, "invoice_analysis", lambda state: invoice_analysis(ctx, state))
    )
    graph.add_node(
        "vendor_analysis", instrument(ctx, "vendor_analysis", lambda state: vendor_analysis(ctx, state))
    )
    graph.add_node(
        "purchase_order_matching",
        instrument(ctx, "purchase_order_matching", lambda state: purchase_order_matching(ctx, state)),
    )
    graph.add_node(
        "evidence_retrieval",
        instrument(ctx, "evidence_retrieval", lambda state: evidence_retrieval(ctx, state)),
    )
    graph.add_node(
        "evidence_aggregation",
        instrument(ctx, "evidence_aggregation", lambda state: evidence_aggregation(ctx, state)),
    )
    graph.add_node("synthesis", instrument(ctx, "synthesis", lambda state: synthesis(ctx, state)))
    graph.add_node(
        "recommendation", instrument(ctx, "recommendation", lambda state: recommendation(ctx, state))
    )
    graph.add_node(
        "report_generation",
        instrument(ctx, "report_generation", lambda state: report_generation(ctx, state)),
    )
    graph.add_node("human_review", instrument(ctx, "human_review", lambda state: human_review(ctx, state)))
    graph.add_node(
        "audit_logging", instrument(ctx, "audit_logging", lambda state: audit_logging(ctx, state))
    )

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_after_supervisor,
        {"invoice_analysis": "invoice_analysis", "end": END},
    )
    graph.add_edge("invoice_analysis", "vendor_analysis")
    graph.add_edge("vendor_analysis", "purchase_order_matching")
    graph.add_edge("purchase_order_matching", "evidence_retrieval")
    graph.add_edge("evidence_retrieval", "evidence_aggregation")
    graph.add_edge("evidence_aggregation", "synthesis")
    graph.add_edge("synthesis", "recommendation")
    graph.add_edge("recommendation", "report_generation")
    graph.add_edge("report_generation", "human_review")
    graph.add_edge("human_review", "audit_logging")
    graph.add_edge("audit_logging", END)
    return graph.compile()
