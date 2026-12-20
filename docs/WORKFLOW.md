# Cloud Workflow

`workflow.yaml` is the Cloud Workflow `arts-graph-flow`. It runs the graph, then opens a GitHub pull request only when the test passed.

```
execute arts-graph-flow
  → POST /runs on arts-graph
  → if test_run_status is passed: read the test from Files, open a PR
```

The workflow service account is `arts-workflow`. It calls private Cloud Run with OIDC. The GitHub token is Secret Manager `arts-workflow-github-token`, read at runtime. Do not put that token in the workflow YAML.

## Steps

1. `POST /runs` on `arts-graph` with `user_task`.
2. If `test_run_status` is not `passed`, skip GitHub and return the graph result.
3. If the test passed, `POST /read` on `arts-files` for `test_file_path`.
4. Create branch `arts-<thread_id>` from the default branch of `jubranodesign/BackendPython`.
5. Create or update that test file on the branch.
6. Open a pull request into the default branch.

A merged pull request does not change `GITHUB_SHA` on Files, Sandbox, or RAG. Update that SHA after merge if the next snapshot should include the new test.

## IAM

| Caller | Target | Role |
|--------|--------|------|
| `arts-workflow` | `arts-graph` | `roles/run.invoker` |
| `arts-workflow` | `arts-files` | `roles/run.invoker` |
| `arts-workflow` | secret `arts-workflow-github-token` | `roles/secretmanager.secretAccessor` |

The GitHub fine-grained token needs Contents and Pull requests read/write on `BackendPython`.

## Deploy and execute

From the repo root:

```powershell
gcloud workflows deploy arts-graph-flow --location=me-west1 --source=workflow.yaml --service-account="arts-workflow@PROJECT.iam.gserviceaccount.com"
gcloud workflows execute arts-graph-flow --location=me-west1 --data="{\"user_task\":\"...\"}"
```

`--data-file=-` does not work in PowerShell. Pass the JSON with `--data`.
