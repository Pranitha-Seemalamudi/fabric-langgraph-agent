from typing import Annotated, TypedDict
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    # Full conversation (auto-appended by add_messages)
    messages: Annotated[list, add_messages]

    # The original business question from the user
    question: str

    # Supervisor routing decision
    next_agent: str

    # Accumulated findings from each specialist agent
    discoveries: list[str]       # from discovery_agent: which tables are relevant
    query_results: list[dict]    # from query_agent: SQL results
    insights: list[str]          # from insight_agent: interpreted findings
    final_report: str            # from report_agent: polished answer

    # Guard against infinite loops
    iteration_count: int
