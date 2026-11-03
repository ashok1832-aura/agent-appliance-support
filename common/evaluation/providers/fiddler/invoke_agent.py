"""Ask the deployed Foundry hosted agent one question through the project's Responses API.
Evaluation traffic is the real agent, so it is also traced to Fiddler by Layer 1.
"""

from __future__ import annotations

from typing import Any

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

NO_DOCUMENTS = "No documents were retrieved from the knowledge base."


def make_agent_client(project_endpoint: str, agent_name: str) -> Any:
    """An OpenAI Responses client bound to the deployed hosted agent."""
    project = AIProjectClient(endpoint=project_endpoint, credential=DefaultAzureCredential(), allow_preview=True)
    return project.get_openai_client(agent_name=agent_name)


def invoke_agent_with_context(question: str, client: Any) -> tuple[str, list[str]]:
    """``(answer, retrieved_documents)`` — the documents are the knowledge-base tool's outputs.

    The RAG judges reject an empty list, so a turn that retrieved nothing says so explicitly.
    """
    response = client.responses.create(input=question, store=True)
    documents = [str(item.output) for item in response.output
                 if item.type == "function_call_output" and item.output]
    return response.output_text, documents or [NO_DOCUMENTS]
