# CrewAI Enterprise Studio

A Streamlit application for building and running project-scoped, multi-agent CrewAI workflows. Configure agents, LLM profiles, tools, MCP servers, skills, and embeddings, then execute crews and review or export their traces.

## Features

- Manage multiple projects and their crew objectives.
- Compose agents with individual roles, goals, task instructions, model profiles, tools, skills, and MCP integrations.
- Run sequential, hierarchical, parallel, and peer-review orchestration patterns.
- Configure worker and manager LLM profiles, including local Ollama and supported API providers.
- Configure embedding providers independently from chat models for semantic PDF and CSV search.
- Use built-in tools for local file reading/writing, directory listing, shell diagnostics, web search, and document search.
- Browse execution traces and export deliverables as Markdown or PDF.
- Export and import project bundles.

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
4. Choose an orchestration pattern and set the objective in **Crew Studio**, then execute the automation.
5. Review the result and per-agent task outputs. Use **Traces** to revisit and export completed runs.

Tool availability depends on each agent's assigned tools and security control. In particular, file-writing, shell, and custom Python tools can affect the local machine; only enable them for trusted workflows.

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

The SQLite database, CrewAI storage, generated files, and execution log are runtime data and are intentionally excluded from version control.

## Security notes

- Never commit API keys, passwords, private keys, `.env` files, or project databases containing secrets.
- Store provider credentials in the application configuration or environment appropriate to your deployment.
- Review custom tools and MCP commands before enabling them. A private GitHub repository is visible only to you and people or teams you grant access to.

## Dependencies

See [`requirements.txt`](requirements.txt) for the application dependencies. This project uses CrewAI, Streamlit, FPDF2, Ollama integration, and Transformers for optional tokenizer support.
