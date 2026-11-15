# CrewAI Enterprise Studio

A Streamlit application for building and running project-scoped, multi-agent CrewAI workflows. Configure agents, LLM profiles, tools, MCP servers, skills, and embeddings, then execute crews and review or export their traces.

## Features

- Manage multiple projects and their crew objectives.
- Compose agents with individual roles, goals, task instructions, model profiles, tools, skills, and MCP integrations.
- Run sequential, hierarchical, parallel, and peer-review orchestration patterns.
- In the bounded dynamic-specialist hierarchical mode, let the manager route tasks to active workers, who can dispatch up to three one-time tasks to inactive agents already configured in the project catalog.
- Configure worker and manager LLM profiles, including local Ollama and supported API providers.
- Optionally choose an `[Auto - Best Fit]` local model per agent or enable project-wide task-aware model selection using the available Ollama inventory and hardware.
- Configure embedding providers independently from chat models for semantic PDF and CSV search.
- Use built-in tools for local file reading/writing, directory listing, shell diagnostics, web search, and document search.
- Browse execution traces and export deliverables as Markdown or PDF.
- Export and import project bundles.

## Architecture overview

```mermaid
flowchart LR
    user["User"] --> app["Streamlit app and navigation"]
    app --> pages["Projects, Crew Studio, catalogs, traces, and settings"]
    pages --> db["Project-scoped SQLite configuration and traces"]
    pages --> studio["Crew Studio"]
    db --> studio
    studio --> crew["CrewAI agents, tasks, and orchestration"]
    studio --> llm_factory["Worker and optional manager LLM construction"]
    llm_factory --> providers["Ollama or configured API model providers"]
    providers --> crew
    studio --> resolver["Assigned tool and MCP resolution"]
    db --> resolver
    resolver --> builtin["Built-in and custom Python tools"]
    resolver --> mcp["MCP clients"]
    mcp --> servers["Configured MCP servers"]
    resolver --> documents["PDF and CSV document search"]
    documents --> embeddings["Optional embedding provider"]
    documents --> crew
    builtin --> files["Local files and generated artifacts"]
    crew --> result["Execution result and task outputs"]
    result --> traces["Project trace history in SQLite"]
    result --> exports["Markdown and PDF deliverables"]
    pages --> bundle["Project bundle export and import"]
    result --> logs["Local execution log"]
```

The SQLite database, CrewAI storage, generated files, and execution log are local runtime data stored separately from the source code and excluded from version control.

## Requirements

- Python with `pip` and virtual-environment support.
- Provider credentials and services for the LLMs, MCP servers, and tools you choose to use.
- Ollama running locally if you use a local Ollama model.

Install the Python dependencies listed in `requirements.txt`. The DeepSeek token-estimation utility loads its tokenizer on first use and may download tokenizer files.

## Quick start

From the project directory, create and activate a virtual environment, install dependencies, and start Streamlit:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit. On first launch, the application initializes its SQLite database and creates a starter project.

## Typical workflow

1. Select or create a project in **Projects & Automations Hub**.
2. Add and test model profiles in **LLM Connections**. Mark a profile as the project-default worker model if desired; choose a separate profile for the hierarchical manager when needed.
3. Configure agents and assign the tools, skills, MCP servers, and model profiles they need.
4. Choose an orchestration pattern and set the objective in **Crew Studio**, then execute the automation. For runtime specialist selection, choose **Hierarchical (Manager + Bounded Dynamic Specialists)**; the manager routes tasks to active agents, who can use up to three different configured agent profiles that are not already active in the crew.
5. Review the result and per-agent task outputs. Use **Traces** to revisit and export completed runs.

Tool availability depends on each agent's assigned tools and security control. In particular, file-writing, shell, and custom Python tools can affect the local machine; only enable them for trusted workflows.
Dynamic specialists cannot create agents or tools, do not receive project credentials in their prompts, and cannot recursively dispatch further specialists. Their model, enabled tools, security control, and MCP servers come from their existing project agent profile.
Specialist execution timeouts can be configured in Crew Studio. Auto model selection prefers an installed, task-appropriate Ollama profile that fits the detected memory budget; if no candidate qualifies, execution falls back to the assigned or project-default model.

## Generated code sample

The generated Spring Boot example shows a Kafka listener handing messages to an ingestion service, with a circuit-breaker fallback for persistence failures. The UUIDv7 generation, ISO 20022 mapping, persistence, and DLQ actions are placeholders or simulations in this sample.

```mermaid
flowchart LR
    T["Kafka ledger topic"] -->|"raw message"| C["LedgerKafkaConsumer (@KafkaListener)"]
    C --> S["LedgerIngestionService"]
    S --> I["Generate transaction ID (UUIDv7 placeholder)"]
    I --> M["Map payload to ISO 20022 (placeholder)"]
    M --> CB["Resilience4j circuit breaker: persistTransaction (simulated persistence)"]
    CB -->|"success"| OK["Transaction persisted"]
    CB -->|"failure, open circuit, or timeout"| F["fallbackToDLQ (DLQ publication placeholder)"]
```

The listener generates an ID, maps the incoming payload, and calls the persistence service:

```java
String transactionId = ingestionService.generateTransactionId();
String isoPayload = ingestionService.mapToIso20022(rawMessage);

try {
    ingestionService.persistTransaction(transactionId, isoPayload);
} catch (Exception e) {
    // Fallback handled by CircuitBreaker, but catching here for explicit logging if needed.
}
```

Persistence is annotated with Resilience4j's circuit breaker, with a fallback method for failures:

```java
@CircuitBreaker(name = "persistenceService", fallbackMethod = "fallbackToDLQ")
public void persistTransaction(String transactionId, String isoPayload) throws Exception {
    Thread.sleep(100); // Must complete < 500ms
    System.out.println("SUCCESS: Transaction " + transactionId + " persisted successfully.");
}

public void fallbackToDLQ(String transactionId, String isoPayload, Throwable t) {
    System.err.println("FAILURE: Circuit Breaker tripped for " + transactionId
            + ". Routing to DLQ. Error: " + t.getMessage());
    // Logic to push to Dead Letter Queue (DLQ)
}
```

These excerpts are from `src/main/java/com/ledger/ingestion/LedgerIngestionPipeline.java` in the generated sample.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Streamlit entry point and navigation |
| `config.py` | Application paths, platform setup, and embedding-provider configuration |
| `database.py` | SQLite schema, project defaults, and persistence functions |
| `llm_factory.py` | Worker and manager LLM construction |
| `tools_engine.py` | Built-in, custom, and MCP tool resolution |
| `token_utils.py` | Optional DeepSeek prompt-token estimation |
| `export_utils.py` | PDF, Markdown, and project bundle export/import |
| `ui/` | Streamlit pages for projects, studio, catalogs, traces, and settings |

## Security notes

- Never commit API keys, passwords, private keys, `.env` files, or project databases containing secrets.
- Store provider credentials in the application configuration or environment appropriate to your deployment.
- Review custom tools and MCP commands before enabling them. A private GitHub repository is visible only to you and people or teams you grant access to.

## Dependencies

See [`requirements.txt`](requirements.txt) for the application dependencies. This project uses CrewAI, Streamlit, FPDF2, Ollama integration, and Transformers for optional tokenizer support.
