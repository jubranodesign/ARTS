# ARTS — Quickstart (condensed)

**Agentic Repo Test System.** Full details: [README.md](../README.md).

**Demos:** [LinkedIn (~5 min)](https://www.linkedin.com/feed/update/urn:li:activity:7470499709799821313/) · [YouTube (~30 min)](https://www.youtube.com/watch?v=hKFgm7mVf7I)

**Bring your own repo:** set `REPO_PATH`; add **`seed_data/`**; start Postgres and the HTTP services (`docker compose up -d --build`); **ingest**. Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). RAG: [RAG.md](RAG.md). Researcher search via MCP: [MCP.md](MCP.md). Repo file tools: [FILES.md](FILES.md). Pytest for the executor: [SANDBOX.md](SANDBOX.md).

**Demo task (default):** `Write unit tests for the file analysis_service/analysis.py` — smoke runs only; **complex cases were not validated**. See README § Demo / Limitations.

```bash
git clone https://github.com/jubranodesign/ARTS.git
cd ARTS
cp .env.example .env
# Set REPO_PATH, DATABASE_URL, and the model API key
python -m venv .venv
pip install -e .
docker compose up -d --build
python ingest.py --repo-path "%REPO_PATH%" --both
# or: curl -X POST http://127.0.0.1:8002/ingest -H "Content-Type: application/json" -d "{\"mode\":\"both\"}"
python main.py --repo-path "%REPO_PATH%"
```

`POST /ingest` does not take `repo_path`; the RAG container uses the mounted repo. `main.py` needs Postgres, RAG, both MCP servers, Files, and Sandbox.

Or edit `run_local.py` (`RUN = "both"`) and run `python run_local.py`.

**Risk gate:** if the run ends after one node, check logs for `Risk low` — set `RISK_THRESHOLD=0.0` in `.env` to experiment.

**Debug:** `LOG_LEVEL=DEBUG` in `.env`.

**Eval (after ingest):** `python evaluation.py retrieval` or `python run_eval_local.py` — retrieval eval matches keywords on LLM summaries in pgvector, not on BM25 or raw code. RAG eval: `pip install -e ".[eval]"` then `RUN=rag`. See README § [Offline evaluation](../README.md#offline-evaluation) and [Ingestion & retrieval storage](../README.md#ingestion--retrieval-storage).
