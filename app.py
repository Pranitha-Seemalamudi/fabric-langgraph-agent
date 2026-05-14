"""Streamlit UI for the Multi-Agent Fabric Data Insights System."""
import os
import uuid
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(
    page_title="Fabric AI Analyst",
    page_icon="🤖",
    layout="wide",
)

st.title("Multi-Agent Data Insights — Microsoft Fabric + LangGraph")
st.caption("Ask any business question. A team of AI agents investigates your Fabric Lakehouse and returns insights.")

# ── Sidebar: architecture diagram ─────────────────────────────────────────────
with st.sidebar:
    st.header("Agent Architecture")
    st.markdown("""
```
User Question
      ↓
 [Supervisor]        ← Plan & Execute
  ↙  ↓  ↘  ↘
[D] [Q] [I] [R]
 ↓   ↓   ↓   ↓
Discovery Query Insight Report
Agent   Agent  Agent  Agent
  ↑_____|_____|_____|
  All return to Supervisor
```

**Patterns shown:**
- Plan-and-Execute (Supervisor)
- ReAct loop (Query Agent)
- Tool Use (all agents)
- Self-Reflection (Report Agent)
- Memory (MemorySaver)

**Data source:**
""")
    endpoint = os.getenv("FABRIC_SQL_ENDPOINT", "")
    if endpoint:
        st.success(f"Microsoft Fabric: {endpoint[:30]}...")
    else:
        st.info("Mock data (set FABRIC_SQL_ENDPOINT to connect to real Fabric)")

    st.header("Sample Questions")
    sample_qs = [
        "Which region has the highest revenue?",
        "What are our top 5 products by revenue?",
        "Which product category performs best?",
        "Give me a full sales performance summary",
    ]
    for q in sample_qs:
        if st.button(q, use_container_width=True):
            st.session_state["prefill"] = q

# ── Main area ─────────────────────────────────────────────────────────────────
if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = str(uuid.uuid4())

if "history" not in st.session_state:
    st.session_state["history"] = []

# Question input
prefill = st.session_state.pop("prefill", "")
question = st.text_input(
    "Your business question:",
    value=prefill,
    placeholder="e.g. Which region has the highest revenue this year?",
)

col1, col2 = st.columns([1, 5])
with col1:
    run = st.button("Analyze", type="primary", use_container_width=True)
with col2:
    if st.button("New conversation", use_container_width=True):
        st.session_state["thread_id"] = str(uuid.uuid4())
        st.session_state["history"] = []
        st.rerun()

if run and question.strip():
    if not os.getenv("ANTHROPIC_API_KEY"):
        st.error("Set ANTHROPIC_API_KEY in your .env file first.")
        st.stop()

    from src.graph.pipeline import run_pipeline

    with st.spinner("Agents are investigating..."):
        result = run_pipeline(
            question=question.strip(),
            thread_id=st.session_state["thread_id"],
        )

    st.session_state["history"].append({"question": question, "result": result})

# ── Display results ────────────────────────────────────────────────────────────
for item in reversed(st.session_state["history"]):
    q = item["question"]
    r = item["result"]

    st.divider()
    st.subheader(f"Q: {q}")

    # Final report (most prominent)
    st.markdown("### Answer")
    st.markdown(r["report"])

    # Agent steps (expandable)
    with st.expander("Agent reasoning steps"):
        for i, step in enumerate(r["steps"], 1):
            st.markdown(f"**Step {i}:**")
            st.markdown(step)
            st.markdown("---")

    col_d, col_i = st.columns(2)
    with col_d:
        with st.expander("Table discoveries"):
            for d in r["discoveries"]:
                st.markdown(d)

    with col_i:
        with st.expander("Key insights"):
            for ins in r["insights"]:
                st.markdown(ins)

if not st.session_state["history"]:
    st.info("Ask a question above to start. The agents will investigate your Fabric Lakehouse and return a report.")
