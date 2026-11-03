# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project overview

A **single MAF agent with one knowledge base**, deployed as an **Azure AI Foundry Hosted Agent**.
Everything about the agent — endpoint, name, model, instruction, the knowledge base, guardrail,
observability — comes from the scaffolding UI's payload, which differs per developer and use case.
The code is generic: it builds whatever agent the payload describes and attaches its KB on the fly.

The knowledge base is either **classic RAG** or **agentic RAG**, selected by the tool's `type`:

| Payload `tools[0].type` | Mode | Backed by | Built by |
|---|---|---|---|
| `azure_search` | classic | Azure AI Search **index** query (REST) | `src/agent/tools/classic_rag_tool.py` |
| `azure_search_agentic` | agentic | Azure AI Search **Knowledge Base** retrieval (query planning) | `src/agent/tools/agentic_rag_tool.py` |

Sibling templates: `azure/azure-multiagent-handoff-orchestrator` (multi-agent),
`aws/aws-singleagent` (same idea on Strands/AgentCore).

**Stack:** Python 3.11 · Microsoft Agent Framework 1.19 (`agent_framework`) ·
`agent-framework-foundry-hosting` (`ResponsesHostServer`) · `azure-ai-projects` 2.3 ·
`azure-search-documents` 12.1.0b2 (preview — needed for agentic reasoning effort / output mode) ·
`azure-identity`.

## Rules that must not be broken

1. **The KB is attached only as an `@tool` `FunctionTool`.** Each builder decorates an inner
   function with `@tool(name=..., description=...)` from `agent_framework`; endpoint/index/KB
   settings are captured in the closure and the model only supplies `query`.
   `ToolsBuilder.build` dispatches on the tool `type`. No raw callables, no context providers,
   no `AzureAISearchContextProvider`.
2. **The payload is used as-is.** At scaffold time the scaffolder renders `config/yaml_config_template/agent.yaml`
   (as declared in `render.yaml`) against the payload into `config/yaml-config/agent.yaml`; the agent reads that file directly —
   nothing builds or derives a value. Required keys are checked
   where they are used (`load_agent_config` in `src/config/config_reader.py`, each KB tool builder).
3. **The hosted object is a real MAF `Agent`** — never a wrapper agent: the hosting server only forwards
   per-request options to `RawAgent` subclasses. Telemetry needs no agent code: MAF's own OpenTelemetry
   spans go to Fiddler, and each turn ships when its root span ends (`common/` Layer 1).
4. **Don't manage history yourself.** `ResponsesHostServer` owns conversation history and session state
   (official Foundry hosted-agent docs); the agent is built without `store`/history options.
5. **Port 8088, linux/amd64.** Foundry's readiness probe hits 8088; Foundry runs amd64 only.
6. **Never put `FOUNDRY_*` / `AGENT_*` in the container's environment variables** — reserved.

## Architecture

```
config/yaml_config_template/       ${placeholder} template + render.yaml (template repo only)
   │  scaffolder renders against the UI payload
   ▼
config/yaml-config/agent.yaml       rendered config, committed to the generated repo, baked into the image
   │  python -m src.main            (container, port 8088)
   ▼
SingleAgentBuilder.build()
   ├─ build_client(model)                     FoundryChatClient
   ├─ ToolsBuilder.build(tools)               @tool FunctionTool (classic | agentic)
   └─ Agent(client, name, instructions, tools=[kb_tool])
   ▼
ResponsesHostServer(agent).run()
```

## Pipeline (each step is its own command)

| Step | Command | Does |
|---|---|---|
| 1 build-image | `docker build --platform linux/amd64 …` + push | image repo = agent name |
| 2 metadata-create | `python -m src.utils.metadata_create` | `in_progress` version record (agent_id from `workspace_id`:`project_id`:`name`; skipped if either id is missing) |
| 3 deploy | `python -m src.agent_deploy` | `create_version` (+ guardrail), waits until the version is `active`; never raises, writes `deploy_result.json` |
| 4 metadata-update | `python -m src.utils.metadata_update` | reports outcome (`foundry_version` on success, Foundry's exact error on failure); **exits 1 on a failed deploy** |
| 5 evaluate / monitor | `common.evaluation…run_experiment`, `common.monitoring…setup_evaluator_rules` | Fiddler, opt-in: experiment over the ground-truth CSV; Evaluator Rules that score live spans server-side |

Automated by `.github/workflows/github-actions-workflow.yaml`.

## RBAC (manual, once per agent name)

- **Search Index Data Reader** on the search service → the **per-agent** identity (its object id
  is logged by `agent_deploy`; a KB 403 logs a reminder of this grant). Applies to both modes. Without it the
  KB silently returns nothing and the agent answers "no relevant information".
- **AcrPull** on the registry → the **Foundry project's** managed identity.
- **Key Vault Secrets User** on the vault → the **per-agent** identity, when Fiddler is enabled (the agent
  reads `FIDDLER-URL` / `FIDDLER-TOKEN` at runtime; secrets never go into its environment variables).
- Agentic mode: the Knowledge Base itself must already exist on the search service (with its
  knowledge sources and, for low/medium effort, its planning model) — this template only names it.

## Conventions

- **All imports at module top** — no imports inside functions or methods.
- **Config:** only `src/config/config.py` reads `os.environ`; everything else uses `get_config()` (a cached,
  frozen `Config`). Fiddler secrets come ONLY from Key Vault (`KEY_VAULT_NAME`, read with the agent's
  managed identity) — never from environment variables; other settings: env / `.env` → defaults.
- Credential + model client: `src/agent/client/client_builder.py` (`AZURE_CREDENTIAL_TYPE` = `cli` |
  `managed_identity` | `default`); call `client_builder.get_credential()` through the module so tests can patch it.
- `ConfigError` for payload problems; KB clients log a failure and re-raise (MAF reports the failed tool call to the model).
- UTC logging via `src/utils/log_helper.py`, emoji markers ✅ ❌ ⚠️ ▶️ 🔍 🔑.
- `common/` (Fiddler) is copied in at scaffold time — see `common/CLAUDE.md`; `src/observability/fiddler.py`
  is the only importer and every call is best-effort. Fiddler project = `<agent-name>-project`, application =
  `<agent-name>-application`.
- Tests: `uv run pytest` (`tests/` + `common/tests/`); lint `uv run ruff check src tests`; types `uv run mypy src`.
