# Single Agent + Knowledge Base (MAF on Azure AI Foundry) — Specification

## Purpose

A reusable skeleton that builds **one** Microsoft Agent Framework agent and attaches **one**
knowledge base to it, entirely from a dynamic UI payload, and deploys it as an Azure AI Foundry
Hosted Agent. It is the single-agent counterpart of `azure-multiagent-handoff-orchestrator`.

## Requirements

| # | Requirement | Where |
|---|---|---|
| R1 | Agent, model, instruction and KB come only from the payload; no use-case code | `single_agent_builder.py` |
| R2 | Payload values are used as-is — never derived or rewritten | `config/yaml_config_template/` rendered to `config/yaml-config/agent.yaml`, read directly |
| R3 | The KB tool is classic **or** agentic, selected by its `type` | `tools_builder.py` |
| R4 | The KB is attached as an `@tool` `FunctionTool`, never a raw callable | `classic_rag_tool.py`, `agentic_rag_tool.py`, `tools_builder.py` |
| R5 | Classic RAG = Azure AI Search index query (simple / semantic) via `SearchClient` | `azure_search_client.py` |
| R6 | Agentic RAG = Azure AI Search Knowledge Base retrieval (reasoning effort, output mode) | `knowledge_base_client.py` |
| R7 | Hosted on Foundry via `ResponsesHostServer`, port 8088, linux/amd64 | `main.py`, `Dockerfile` |
| R8 | Optional content-safety guardrail (RAI policy ARM id) applied to the hosted agent | `agent_deploy.py` |
| R9 | Fiddler tracing / live monitoring / evaluation, opt-in and best-effort | `observability/`, workflow |
| R10 | Every deploy registered with the AURA metadata service (agent_id from `workspace_id` + `project_id` + name; records the Foundry version or the exact error); failed deploy fails the pipeline | `utils/metadata_*.py` |

## Classic vs agentic

| | Classic (`azure_search`) | Agentic (`azure_search_agentic`) |
|---|---|---|
| Azure resource | Search **index** | Search **Knowledge Base** (over one or more knowledge sources) |
| Who plans the search | The agent's model writes one query per tool call | The Knowledge Base plans sub-queries (effort `low`/`medium`); `minimal` = single semantic intent |
| Tool returns | Top-k chunks as `[SOURCE: …]` blocks | Grounding data (`extractive_data`) or a synthesized answer (`answer_synthesis`) + `[SOURCE: …]` |
| SDK | REST (`2024-07-01`) | `azure-search-documents` 12.1.0b2 (`2026-05-01-preview`) |

In both modes the agent decides when to call the tool, and may call it again with a reformulated
query; the tool's `description` (from the payload) is what the model reads to decide.

## Design decisions

- **`@tool` closures, not context providers.** Settings are captured per payload; the model sees a
  single `query` parameter. Keeps the KB visible in traces as a normal tool call.
- **A plain `Agent`, no wrapper.** `ResponsesHostServer` forwards per-request options only to a
  `RawAgent`; a `BaseAgent` wrapper would silently drop them. Telemetry needs no agent code: MAF's own
  OpenTelemetry spans go to Fiddler, each turn shipping as one batch when its root span ends, and
  Fiddler Evaluator Rules score them server-side (`common/README.md`).
- **No history collapsing / per-turn rebuild.** Those exist in the multi-agent template only because
  a Handoff workflow terminates each turn; a plain `Agent` on the history-replay path doesn't need them.
- **Preview search SDK.** Request-level reasoning effort / output mode exist only in the preview
  API; the GA build supports `minimal` effort only.

## Out of scope

MCP / builtin / function tools, multiple KBs, multi-agent orchestration, creating the search index
or Knowledge Base, RBAC automation.
