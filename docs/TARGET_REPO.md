# Target repository (BYOR)

ARTS **does not ship** your application code, golden tests, or third-party libraries. Everything under **`REPO_PATH`** is your responsibility.

## What you must provide

| Item | Location | Purpose |
|------|----------|---------|
| Application source | Your repo tree | Ingest + research |
| Golden test examples | `<REPO_PATH>/seed_data/` (or `REPO_SEED_PATH`) | `search_golden_tests_semantic` patterns |
| **Runtime dependencies** | `requirements.txt`, `package.json`, etc. | Must resolve when **your test runner** executes |
| **Test runner** (non-Python or custom) | `ARTS_TEST_RUNNER` or `<REPO_PATH>/.arts/runner.py` | See README § BYOR test runner |
| **Risk metrics** (non-Python or custom) | `ARTS_METRICS_EXTRACTOR` or `<REPO_PATH>/.arts/metrics.py` | JM1 columns for ML gate — see README § Risk gate |

ARTS installs **only its own** dependencies (`pip install -e .` in the ARTS clone). It does **not** run `pip install` on `REPO_PATH` for you.

## Python packages for pytest (default)

When `REPO_LANGUAGE=python` and no custom runner is set, the graph executor calls Sandbox HTTP. The sandbox process runs:

```text
python -m pytest <test_file>
```

inside the sandbox container, with `cwd` at that service's `REPO_PATH`. The graph sends `install: false`, so this does **not** pip-install the target repo on each run. Packages the generated test imports must already be available in that container (or send `install: true` on `POST /run`, which installs `requirements.txt` or `pip install .`). See [SANDBOX.md](SANDBOX.md).

A host-side `python ingest.py` still uses your ARTS venv and `DATABASE_URL`. That venv does not need the target repo's packages unless you run pytest yourself outside the sandbox.

## Golden seed data

Before `python ingest.py --repo-path "%REPO_PATH%" --both`:

- Add test files under **`seed_data/`** with extensions matching **`REPO_LANGUAGE`** (e.g. `.py`, `.ts`).
- Seeds are indexed separately from production source; the researcher retrieves them semantically.

See README § Golden seed data.

## Isolation and safety

- **Pytest:** the graph executor calls Sandbox HTTP. That container runs the tests against its mounted `REPO_PATH`. It does not clone a fresh copy per job. See [SANDBOX.md](SANDBOX.md).
- **Writes:** the writer, through Files HTTP, can create or modify files under that `REPO_PATH` (usually `tests/`). Use a **clone or branch**, not production.
- **Not done:** a job that clones the repo, installs deps in a disposable environment, and tears it down. See [ARCHITECTURE.md](ARCHITECTURE.md) and [ROADMAP.md](ROADMAP.md).

## Checklist before first agent run

- [ ] `REPO_PATH` points at the repo you want to test
- [ ] `seed_data/` populated and **`ingest --both`** completed
- [ ] Target repo **dependencies installed** (and runner configured if not Python/pytest)
- [ ] Read README **[Limitations](../README.md#limitations)** (risk gate, BYOR scope, demo)
