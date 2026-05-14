# LangGraph + Microsoft Fabric Agentic AI

A production-style agentic AI system that connects a **LangGraph multi-agent pipeline** to a **Microsoft Fabric Lakehouse** to answer natural language business questions over real data.

Built on the **Olist Brazilian E-Commerce dataset** (99k orders, 9 source tables) with a full Medallion architecture (Bronze → Silver → Gold) running in Microsoft Fabric.

---

## Architecture

```
User Question
     │
     ▼
┌─────────────┐
│  Supervisor │  ← Plan-and-Execute orchestrator
└──────┬──────┘
       │ routes to
   ┌───┴────────────────────────┐
   ▼           ▼                ▼           ▼
Discovery   Query Agent    Insight     Report Agent
 Agent      (ReAct loop)    Agent     (self-reflection)
   │           │              │             │
Catalog    Fabric SQL      Patterns     Final answer
 search    Analytics EP    & trends     for user
```

**5 LangGraph nodes, 5 agentic patterns:**

| Agent | Pattern |
|---|---|
| Supervisor | Plan-and-Execute |
| Discovery | RAG over metadata catalog |
| Query | ReAct loop with self-correction |
| Insight | Pure reasoning |
| Report | Self-reflection (draft → critique → revise) |

---

## Data Pipeline (Medallion Architecture)

Three PySpark notebooks run inside Microsoft Fabric:

| Notebook | Layer | What it does |
|---|---|---|
| `01_bronze_ingest.ipynb` | Bronze | Reads raw Olist CSV files from Lakehouse Files |
| `02_silver_transform.ipynb` | Silver | Cleans, standardises, adds computed columns |
| `03_gold_aggregate.ipynb` | Gold | Creates business-ready aggregate tables |

**Gold tables created:**
- `gold_revenue_by_state` — revenue per Brazilian state
- `gold_revenue_by_category` — revenue per product category
- `gold_monthly_trend` — monthly revenue with MoM growth %
- `gold_review_scores` — average review score per order status

---

## Tech Stack

| Component | Technology |
|---|---|
| Agent framework | LangGraph (StateGraph + MemorySaver) |
| LLM | Anthropic API (claude-opus-4-7 + claude-haiku-4-5) |
| Data platform | Microsoft Fabric Lakehouse |
| SQL engine | Microsoft Fabric SQL Analytics Endpoint (T-SQL) |
| Auth | Azure AD — AzureCliCredential / DeviceCodeCredential |
| UI | Streamlit |
| Data processing | PySpark (in Fabric notebooks) |

---

## Quickstart

### 1. Clone and install

```bash
git clone https://github.com/Pranitha-Seemalamudi/fabric-langgraph-agent.git
cd fabric-langgraph-agent
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
ANTHROPIC_API_KEY=your-anthropic-api-key

# Optional — leave blank to use built-in mock data
FABRIC_SQL_ENDPOINT=your-workspace.datawarehouse.fabric.microsoft.com
FABRIC_DATABASE=your_lakehouse_name
```

### 3. Run the agent (CLI)

```bash
python run.py "What are the top 5 product categories by total revenue?"
```

### 4. Run the Streamlit UI

```bash
streamlit run app.py
```

---

## Example Questions

```bash
python run.py "Which Brazilian state has the highest revenue?"
python run.py "What is the most popular payment method?"
python run.py "Do late deliveries get lower review scores?"
python run.py "Which product category has the highest average order value?"
python run.py "Show me monthly revenue trends for 2018"
```

---

## Connecting to Microsoft Fabric

1. Run the 3 notebooks inside your Fabric Lakehouse (in order)
2. Set `FABRIC_SQL_ENDPOINT` and `FABRIC_DATABASE` in `.env`
3. Authenticate:
   - **Option A:** `az login` in your terminal (silent from then on)
   - **Option B:** First run shows a device code — complete it once, token is cached
4. Test the connection:
   ```bash
   python test_connection.py
   ```

Without a Fabric endpoint, the agent runs against built-in mock data automatically.

---

## Project Structure

```
fabric-langgraph-agent/
├── src/
│   ├── graph/
│   │   └── pipeline.py       # LangGraph StateGraph — all 5 agent nodes
│   ├── tools/
│   │   ├── sql_tools.py      # Fabric SQL connection + execute_sql tool
│   │   └── catalog_tools.py  # Data catalog search (simulated RAG)
│   └── state.py              # AgentState TypedDict
├── notebooks/
│   ├── 01_bronze_ingest.ipynb
│   ├── 02_silver_transform.ipynb
│   └── 03_gold_aggregate.ipynb
├── app.py                    # Streamlit UI
├── run.py                    # CLI runner
├── test_connection.py        # Fabric connection diagnostic
└── requirements.txt
```
