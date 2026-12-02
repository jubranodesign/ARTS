# ARTS — Quickstart (condensed)

**Agentic Repo Test System.** Full details: [README.md](../README.md).

**Demos:** [LinkedIn (~5 min)](https://www.linkedin.com/feed/update/urn:li:activity:7470499709799821313/) · [YouTube (~30 min)](https://www.youtube.com/watch?v=hKFgm7mVf7I)

**Bring your own repo:** set `REPO_PATH`; add **`seed_data/`**; install **target repo deps** ([TARGET_REPO.md](TARGET_REPO.md)); **`ingest --both`**. Architecture: [ARCHITECTURE.md](ARCHITECTURE.md). Optional HTTP RAG (Postgres): [RAG.md](RAG.md). Researcher search via MCP: [MCP.md](MCP.md). Repo file tools via HTTP/MCP: [FILES.md](FILES.md). Isolated pytest: [SANDBOX.md](SANDBOX.md).

**Demo task (default):** `Write unit tests for the file analysis_service/analysis.py` — smoke runs only; **complex cases were not validated**. See README § Demo / Limitations.

```bash
git clone https://github.com/jubranodesign/ARTS.git
cd ARTS
cp .env.example .env
# Set REPO_PATH and MISTRAL_API_KEY (or other provider key)
pip install -e .
python ingest.py --repo-path "%REPO_PATH%" --both
python main.py --repo-path "%REPO_PATH%"
```

Or edit `run_local.py` (`RUN = "both"`) and run `python run_local.py`.

**Risk gate:** if the run ends after one node, check logs for `Risk low` — set `RISK_THRESHOLD=0.0` in `.env` to experiment.

**Debug:** `LOG_LEVEL=DEBUG` in `.env`.

**Eval (after ingest):** `python evaluation.py retrieval` or `python run_eval_local.py` — retrieval eval is **Chroma-only** (keywords matched on LLM summaries, not BM25/raw code). RAG: `pip install -e ".[eval]"` then `RUN=rag`. See README § [Offline evaluation](../README.md#offline-evaluation) and [Ingestion & retrieval storage](../README.md#ingestion--retrieval-storage).
