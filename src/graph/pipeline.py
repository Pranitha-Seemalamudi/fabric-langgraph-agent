"""
Multi-Agent Data Insights Pipeline built with LangGraph.

Agentic patterns demonstrated:
  1. Supervisor / Plan-and-Execute  — supervisor_node routes between specialists
  2. ReAct loop                     — query_agent reasons → acts → observes in a loop
  3. Tool use                       — every agent has dedicated tools
  4. Self-reflection                — report_agent reviews its own output before returning
  5. Human-in-the-loop ready        — iteration_count guard + interrupt hooks
"""
import json
from typing import Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langchain_core.tools import BaseTool
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from src.state import AgentState
from src.tools.sql_tools import (
    list_available_tables,
    get_table_schema,
    execute_sql,
    get_sample_data,
)
from src.tools.catalog_tools import search_data_catalog

# ── LLM setup ─────────────────────────────────────────────────────────────────

_llm = ChatAnthropic(model="claude-opus-4-7")          # supervisor + insight + report
_llm_haiku = ChatAnthropic(model="claude-haiku-4-5")   # lightweight catalog search

MAX_ITERATIONS = 6  # prevent runaway loops

# ── Helper: run a ReAct tool loop ─────────────────────────────────────────────

def _react_loop(
    llm: ChatAnthropic,
    tools: list[BaseTool],
    system_prompt: str,
    user_message: str,
    max_steps: int = 4,
) -> str:
    """
    ReAct pattern: Thought → Action (tool call) → Observation → repeat.
    Returns the final text response.
    """
    tool_map = {t.name: t for t in tools}
    llm_with_tools = llm.bind_tools(tools)

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_message),
    ]

    for _ in range(max_steps):
        response = llm_with_tools.invoke(messages)
        messages.append(response)

        # If no tool calls, we're done
        if not response.tool_calls:
            break

        # Execute each tool call and feed results back (Observation step)
        for call in response.tool_calls:
            tool_fn = tool_map.get(call["name"])
            if tool_fn:
                result = tool_fn.invoke(call["args"])
            else:
                result = f"Tool '{call['name']}' not found."
            messages.append({
                "role": "tool",
                "tool_call_id": call["id"],
                "content": str(result),
            })

    # Extract the last text reply
    last = messages[-1]
    if hasattr(last, "content"):
        content = last.content
        if isinstance(content, list):
            return " ".join(c.get("text", "") for c in content if isinstance(c, dict))
        return str(content)
    return str(last)


# ── Node 1: Supervisor (Plan-and-Execute pattern) ─────────────────────────────

def supervisor_node(state: AgentState) -> AgentState:
    """
    Orchestrator agent.
    - Reads accumulated findings
    - Decides which specialist to call next (or FINISH)
    - Never executes tasks itself — delegates everything
    """
    from pydantic import BaseModel

    class Route(BaseModel):
        reasoning: str
        next: Literal[
            "discovery_agent",
            "query_agent",
            "insight_agent",
            "report_agent",
            "FINISH",
        ]

    discoveries = state.get("discoveries", [])
    query_results = state.get("query_results", [])
    insights = state.get("insights", [])
    iteration = state.get("iteration_count", 0)

    if iteration >= MAX_ITERATIONS:
        return {"next_agent": "FINISH", "iteration_count": iteration + 1}

    system = """You are an orchestrator for a data analysis pipeline.
You have four specialist agents:
  - discovery_agent : finds which tables are relevant to the question
  - query_agent     : writes and executes SQL queries on those tables
  - insight_agent   : interprets query results and finds patterns
  - report_agent    : writes the final polished answer for the user

RULES:
1. Call discovery_agent first if no discoveries yet.
2. Call query_agent after discovery to get data.
3. Call insight_agent after we have query results.
4. Call report_agent only when we have insights.
5. Return FINISH after report_agent has produced the final_report.
6. Never call the same agent twice in a row.
"""

    status = f"""
Question: {state.get('question', '')}
Discoveries so far: {discoveries}
Query results so far: {len(query_results)} result sets
Insights so far: {insights}
Final report ready: {bool(state.get('final_report'))}
Iteration: {iteration}/{MAX_ITERATIONS}
"""

    structured_llm = _llm.with_structured_output(Route)
    result = structured_llm.invoke([
        SystemMessage(content=system),
        HumanMessage(content=status),
    ])

    return {
        "next_agent": result.next,
        "iteration_count": iteration + 1,
        "messages": [AIMessage(content=f"[Supervisor] → routing to {result.next}. Reason: {result.reasoning}")],
    }


def route_supervisor(state: AgentState) -> str:
    """Conditional edge: reads next_agent from state."""
    return state.get("next_agent", "FINISH")


# ── Node 2: Discovery Agent (RAG + catalog search) ───────────────────────────

def discovery_node(state: AgentState) -> AgentState:
    """
    Finds which tables in the lakehouse are relevant to the question.
    Uses catalog search (simulates RAG over a metadata store).
    """
    system = """You are a data discovery specialist for a Microsoft Fabric Lakehouse.
Your job: search the data catalog and list_available_tables to find which tables
are relevant to the user's question. Be concise — list table names and why each is relevant."""

    tools = [search_data_catalog, list_available_tables, get_table_schema]
    answer = _react_loop(
        llm=_llm_haiku,
        tools=tools,
        system_prompt=system,
        user_message=f"Find tables relevant to: {state['question']}",
    )

    return {
        "discoveries": state.get("discoveries", []) + [answer],
        "messages": [AIMessage(content=f"[Discovery Agent]\n{answer}")],
    }


# ── Node 3: Query Agent (ReAct loop with self-correction) ────────────────────

def query_node(state: AgentState) -> AgentState:
    """
    Writes SQL queries and executes them.
    ReAct loop: Think about what to query → execute → check result → refine if needed.
    Self-corrects on SQL errors automatically.
    """
    discoveries = "\n".join(state.get("discoveries", []))
    system = f"""You are a SQL data analyst for a Microsoft Fabric Lakehouse.

Available tables based on discovery:
{discoveries}

Your job:
1. Write a SQL query to answer the user's question
2. Execute it with execute_sql
3. If it errors, examine the schema with get_table_schema and retry
4. Return the query results as a clear summary

Always check get_table_schema before writing complex queries.
Only query gold_ layer tables — they are clean and reliable."""

    tools = [execute_sql, get_table_schema, get_sample_data, list_available_tables]
    answer = _react_loop(
        llm=_llm,
        tools=tools,
        system_prompt=system,
        user_message=f"Run queries to answer: {state['question']}",
        max_steps=5,
    )

    return {
        "query_results": state.get("query_results", []) + [{"summary": answer}],
        "messages": [AIMessage(content=f"[Query Agent]\n{answer}")],
    }


# ── Node 4: Insight Agent (pattern recognition) ───────────────────────────────

def insight_node(state: AgentState) -> AgentState:
    """
    Interprets the raw query results and finds meaningful business patterns.
    No tools needed — pure reasoning over the accumulated data.
    """
    results_text = "\n\n".join(
        r.get("summary", str(r)) for r in state.get("query_results", [])
    )

    response = _llm.invoke([
        SystemMessage(content="""You are a senior data analyst.
Given query results from a Microsoft Fabric Lakehouse, extract 3-5 actionable insights.
Focus on: trends, anomalies, top/bottom performers, business implications.
Be specific with numbers. Write for a non-technical business audience."""),
        HumanMessage(content=f"""
Business question: {state['question']}

Query results:
{results_text}

What are the key insights?
"""),
    ])

    insight_text = response.content if isinstance(response.content, str) else str(response.content)

    return {
        "insights": state.get("insights", []) + [insight_text],
        "messages": [AIMessage(content=f"[Insight Agent]\n{insight_text}")],
    }


# ── Node 5: Report Agent (self-reflection before output) ─────────────────────

def report_node(state: AgentState) -> AgentState:
    """
    Generates the final report.
    Self-reflection pattern: writes a draft → critiques it → rewrites if needed.
    """
    context = f"""
Question: {state['question']}

Discoveries:
{chr(10).join(state.get('discoveries', []))}

Query Results:
{chr(10).join(r.get('summary', '') for r in state.get('query_results', []))}

Insights:
{chr(10).join(state.get('insights', []))}
"""

    # Step 1: Write draft
    draft_response = _llm.invoke([
        SystemMessage(content="""You are a business intelligence report writer.
Write a clear, concise answer to the user's question using the provided data.
Format: 1 executive summary paragraph + bullet points of key findings."""),
        HumanMessage(content=context),
    ])
    draft = draft_response.content if isinstance(draft_response.content, str) else str(draft_response.content)

    # Step 2: Self-reflection — is this report good enough?
    reflection_response = _llm.invoke([
        SystemMessage(content="""You are a strict editor reviewing a data report.
Check:
- Does it directly answer the question asked?
- Are all numbers accurate and sourced from the data?
- Is it understandable to a non-technical manager?
- Is it concise (under 200 words)?

If ALL checks pass, respond with exactly: APPROVED
If any fail, respond with: REVISION NEEDED: <what to fix>"""),
        HumanMessage(content=f"Question: {state['question']}\n\nReport:\n{draft}"),
    ])

    reflection = reflection_response.content if isinstance(reflection_response.content, str) else str(reflection_response.content)

    # Step 3: If revision needed, rewrite once
    if "REVISION NEEDED" in reflection:
        fix_instruction = reflection.replace("REVISION NEEDED:", "").strip()
        revision_response = _llm.invoke([
            SystemMessage(content="Rewrite the report addressing the feedback. Be concise and data-driven."),
            HumanMessage(content=f"Original report:\n{draft}\n\nFeedback: {fix_instruction}\n\nRevised report:"),
        ])
        final = revision_response.content if isinstance(revision_response.content, str) else str(revision_response.content)
        note = f"\n\n_[Self-reflection applied: {fix_instruction}]_"
    else:
        final = draft
        note = "\n\n_[Self-reflection: report approved on first draft]_"

    return {
        "final_report": final + note,
        "messages": [AIMessage(content=f"[Report Agent]\n{final}")],
    }


# ── Build the LangGraph ───────────────────────────────────────────────────────

def build_graph():
    """Construct and compile the multi-agent StateGraph."""
    builder = StateGraph(AgentState)

    # Register nodes
    builder.add_node("supervisor", supervisor_node)
    builder.add_node("discovery_agent", discovery_node)
    builder.add_node("query_agent", query_node)
    builder.add_node("insight_agent", insight_node)
    builder.add_node("report_agent", report_node)

    # Entry point
    builder.add_edge(START, "supervisor")

    # Supervisor routes conditionally
    builder.add_conditional_edges(
        "supervisor",
        route_supervisor,
        {
            "discovery_agent": "discovery_agent",
            "query_agent": "query_agent",
            "insight_agent": "insight_agent",
            "report_agent": "report_agent",
            "FINISH": END,
        },
    )

    # All specialists return control to supervisor
    builder.add_edge("discovery_agent", "supervisor")
    builder.add_edge("query_agent", "supervisor")
    builder.add_edge("insight_agent", "supervisor")
    builder.add_edge("report_agent", "supervisor")

    # MemorySaver enables conversation persistence across turns
    memory = MemorySaver()
    return builder.compile(checkpointer=memory)


# Singleton compiled graph
graph = build_graph()


def run_pipeline(question: str, thread_id: str = "default") -> dict:
    """
    Public entry point.
    Returns: {"report": str, "steps": list[str], "discoveries": list, "insights": list}
    """
    initial_state: AgentState = {
        "messages": [HumanMessage(content=question)],
        "question": question,
        "next_agent": "",
        "discoveries": [],
        "query_results": [],
        "insights": [],
        "final_report": "",
        "iteration_count": 0,
    }

    config = {"configurable": {"thread_id": thread_id}}
    final_state = graph.invoke(initial_state, config=config)

    steps = [
        msg.content
        for msg in final_state.get("messages", [])
        if isinstance(msg, AIMessage)
    ]

    return {
        "report": final_state.get("final_report", "No report generated."),
        "steps": steps,
        "discoveries": final_state.get("discoveries", []),
        "insights": final_state.get("insights", []),
    }
