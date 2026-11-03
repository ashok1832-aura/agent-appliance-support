# Azure Single Agent + Knowledge Base (MAF)

One Microsoft Agent Framework agent with one Azure AI Search knowledge base, hosted on
**Azure AI Foundry** as a Hosted Agent. The agent and its knowledge base are built at startup from
the scaffolding UI's payload — nothing about a specific use case lives in the code.

The knowledge base is attached as a single `@tool`, in one of two modes:

- **Classic RAG** (`type: azure_search`) — the tool queries an Azure AI Search **index**
  (simple or semantic) and returns the top results with `[SOURCE: …]` labels.
- **Agentic RAG** (`type: azure_search_agentic`) — the tool calls an Azure AI Search
  **Knowledge Base**, which plans sub-queries, retrieves across its knowledge sources and returns
  grounding data or a synthesized answer.

## Payload (sent by the UI, used as-is)

```yaml
scaffold_type: singleagent
agent:
  foundry_project_endpoint: https://<account>.services.ai.azure.com/api/projects/<project>
  name: leave-policy-agent          # lowercase, digits, '-'  (Foundry agent + ACR repo name)
  description: ...
  workspace_id: ws-1                # with project_id + name → metadata agent_id (sha256[:12])
  project_id: proj-1
  model: gpt-5.4-mini                   # model deployment in the Foundry project
  instruction: ...
  tools:                                # the knowledge-base tool
    - name: query_leave_policy
      type: azure_search                # or azure_search_agentic
      description: ...                  # what the model reads to decide when to call it
      config: {...}                     # see below
Observability: {Platform_Name, Evaluation, Evaluator_Model, Evaluator_Credential}   # optional
Guardrail: {rai_policy_resource_id: /subscriptions/.../raiPolicies/<name>}          # optional
metadata_fields: {...}                                                              # optional
```

| `config` key | classic (`azure_search`) | agentic (`azure_search_agentic`) |
|---|---|---|
| `endpoint` | required | required |
| `index_name` | required | — |
| `search_type` | required: `simple` \| `semantic` | — |
| `top_k` | required, > 0 | — |
| `semantic_configuration_name` | optional (index default if omitted) | — |
| `knowledge_base_name` | — | required |
| `reasoning_effort` | — | optional: `minimal` \| `low` (default) \| `medium` |
| `output_mode` | — | optional: `extractive_data` (default) \| `answer_synthesis` |

At scaffold time the scaffolder renders `config/yaml_config_template/agent.yaml` against this payload (as
declared in `render.yaml`) and commits the result as `config/yaml-config/agent.yaml` — the file the agent reads.

## Project layout

```
config/
  yaml_config_template/          agent.yaml (${placeholder} template) + render.yaml — template repo only
  yaml-config/agent.yaml         rendered from the payload at scaffold time (in the generated repo)
src/
  main.py                        container entry: build agent → ResponsesHostServer (8088)
  agent_deploy.py                register image as a Foundry Hosted Agent version
  config/
    config.py                    the one Config (frozen dataclass, get_config()) — env > Key Vault > defaults
    config_reader.py             Key Vault secret reader + agent-config loader
  agent/
    single_agent_builder.py      client + KB tool → MAF Agent
    client/
      client_builder.py          Azure credential (one per process) + FoundryChatClient
    tools/
      tools_builder.py           tool type → builder (classic | agentic)
      classic_rag_tool.py        @tool over an AI Search index
      azure_search_client.py     index query over REST
      agentic_rag_tool.py        @tool over an AI Search Knowledge Base
      knowledge_base_client.py   Knowledge Base retrieval (azure-search-documents preview)
  observability/
    fiddler.py                   best-effort hook into common/ (Fiddler tracing)
  utils/                         logging, exceptions (ConfigError), metadata service client/create/update
tests/unit/                      unit + end-to-end (scripted model) tests
```

## Run locally

```bash
az login
cp .env.example .env                                   # AZURE_CREDENTIAL_TYPE=cli
# config/yaml-config/agent.yaml is already rendered in a scaffolded repo; edit it to point at your own resources
uv sync --group dev
uv run python -m src.main                               # serves on :8088
```

Your own identity needs *Search Index Data Reader* on the search service and access to the
Foundry project's model deployment.

## Deploy manually

```bash
az acr login --name <acr>
docker build --platform linux/amd64 -t <acr>.azurecr.io/<agent-name>:<tag> .
docker push <acr>.azurecr.io/<agent-name>:<tag>
ACR_NAME=<acr> FOUNDRY_AGENT_IMAGE_TAG=<tag> uv run python -m src.agent_deploy
```

Then, once per agent name: grant **Search Index Data Reader** on the search service to the agent's
identity (object id printed by `agent_deploy`, and in any KB 403 log as `[oid=…]`):

```bash
az role assignment create --assignee-object-id <agent-oid> --assignee-principal-type ServicePrincipal \
  --role "Search Index Data Reader" \
  --scope /subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.Search/searchServices/<service>
```

If Fiddler is enabled, grant the same agent identity **Key Vault Secrets User** on the Key Vault that
holds `FIDDLER-URL` / `FIDDLER-TOKEN` — the hosted agent reads them at runtime; secrets are never put
in the agent's environment variables.

The Foundry **project** identity needs **AcrPull** on the registry (once).

## CI/CD

`.github/workflows/github-actions-workflow.yaml` runs on push to `main` or manual dispatch:
**build** (config → tests → image) → **deploy** (metadata → deploy → metadata outcome) →
**evaluate** / **monitor** (Fiddler, only when the payload enables it: a deploy-time experiment over the
ground-truth CSV, and Evaluator Rules that score live traces server-side — see `common/README.md`).

Repository variables: `RUNNER_LABEL`, `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`, `ACR_NAME`, `METADATA_SERVICE_URL`, `KEY_VAULT_NAME`.

## Tests

```bash
uv run pytest              # tests/ + common/tests/, incl. end-to-end runs of the real MAF Agent
uv run ruff check src tests
uv run mypy src
```
