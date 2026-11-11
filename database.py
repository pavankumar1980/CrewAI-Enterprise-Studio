import sqlite3
import json
import datetime
from config import DB_FILE, get_project_storage_dir

def get_db():
    conn = sqlite3.connect(DB_FILE, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            description TEXT,
            created_at TEXT,
            crew_title TEXT,
            process_mode TEXT,
            selected_agents_json TEXT,
            selected_skills_json TEXT,
            mission_goal TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS models (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            name TEXT,
            provider TEXT,
            model_identifier TEXT,
            base_url TEXT,
            api_key TEXT,
            temperature TEXT DEFAULT '0.7',
            is_multimodal INTEGER DEFAULT 0,
            is_default INTEGER DEFAULT 0,
            UNIQUE(project_id, name)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            name TEXT,
            role TEXT,
            goal TEXT,
            backstory TEXT,
            task_spec TEXT,
            tools_json TEXT,
            model_override TEXT,
            skills_json TEXT,
            security_control TEXT,
            llm_provider TEXT DEFAULT 'Inherit Project Default',
            llm_base_url TEXT DEFAULT '',
            llm_api_key TEXT DEFAULT '',
            llm_temperature TEXT DEFAULT '0.7',
            assigned_model_name TEXT DEFAULT '[Project Default]',
            mcp_servers_json TEXT DEFAULT '[]',
            UNIQUE(project_id, name)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tools (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            name TEXT,
            type TEXT,
            status TEXT,
            description TEXT,
            secrets_json TEXT,
            is_custom_code INTEGER DEFAULT 0,
            python_code TEXT DEFAULT '',
            entrypoint_name TEXT DEFAULT '',
            UNIQUE(project_id, name)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS mcp_servers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            name TEXT,
            transport TEXT,
            command_or_url TEXT,
            args_json TEXT DEFAULT '[]',
            env_json TEXT DEFAULT '{}',
            status TEXT DEFAULT 'Ready',
            description TEXT DEFAULT '',
            UNIQUE(project_id, name)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS skills (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            name TEXT,
            category TEXT,
            description TEXT,
            instructions TEXT,
            UNIQUE(project_id, name)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS traces (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            crew TEXT,
            timestamp TEXT,
            duration TEXT,
            tasks_json TEXT,
            result TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            project_id INTEGER,
            key TEXT,
            value TEXT,
            PRIMARY KEY (project_id, key)
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS env_vars (
            project_id INTEGER,
            key TEXT,
            value TEXT,
            PRIMARY KEY (project_id, key)
        )
    """)

    # Dynamic schema migrations
    cur.execute("PRAGMA table_info(agents)")
    existing_agent_cols = [c["name"] for c in cur.fetchall()]
    for col, c_type in [
        ("assigned_model_name", "TEXT DEFAULT '[Project Default]'"),
        ("mcp_servers_json", "TEXT DEFAULT '[]'"),
        ("llm_provider", "TEXT DEFAULT 'Inherit Project Default'"),
        ("llm_base_url", "TEXT DEFAULT ''"),
        ("llm_api_key", "TEXT DEFAULT ''"),
        ("llm_temperature", "TEXT DEFAULT '0.7'"),
    ]:
        if col not in existing_agent_cols:
            try:
                cur.execute(f"ALTER TABLE agents ADD COLUMN {col} {c_type}")
            except Exception:
                pass

    cur.execute("PRAGMA table_info(tools)")
    existing_tool_cols = [c["name"] for c in cur.fetchall()]
    for col, c_type in [
        ("is_custom_code", "INTEGER DEFAULT 0"),
        ("python_code", "TEXT DEFAULT ''"),
        ("entrypoint_name", "TEXT DEFAULT ''"),
    ]:
        if col not in existing_tool_cols:
            try:
                cur.execute(f"ALTER TABLE tools ADD COLUMN {col} {c_type}")
            except Exception:
                pass

    conn.commit()

    cur.execute("SELECT COUNT(*) as count FROM projects")
    if cur.fetchone()["count"] == 0:
        conn.close()
        create_new_project(
            name="Enterprise Ledger Architecture",
            description="High-throughput commercial banking ledger ingestion and resilience audit workspace.",
            crew_title="Enterprise Code & Architecture Review Crew",
            mission_goal="Design and generate a modular order processing microservice. Save all code to ./generated_code/order_service/ and summarize file paths."
        )
    else:
        conn.close()

def seed_project_defaults(project_id: int):
    conn = get_db()
    cur = conn.cursor()

    default_models = [
        (project_id, "Local Llama 3.2 (Default)", "Ollama (Local Default)", "llama3.2", "http://localhost:11434", "", "0.7", 0, 1),
        (project_id, "Qwen 2.5 Coder 14B", "Ollama (Local Default)", "qwen2.5-coder:14b", "http://localhost:11434", "", "0.2", 0, 0),
        (project_id, "Qwen 2.5 Coder 7B", "Ollama (Local Default)", "qwen2.5-coder:7b", "http://localhost:11434", "", "0.2", 0, 0),
        (project_id, "Llama 3.2 Vision (Multimodal)", "Ollama (Local Default)", "llama3.2-vision", "http://localhost:11434", "", "0.2", 1, 0),
        (project_id, "OpenAI GPT-4o (Multimodal)", "OpenAI", "gpt-4o", "", "", "0.7", 1, 0),
        (project_id, "Groq Llama 3.3 70B Fast", "Groq", "llama-3.3-70b-versatile", "", "", "0.5", 0, 0),
        (project_id, "Claude 3.5 Sonnet", "Anthropic", "claude-3-5-sonnet", "", "", "0.7", 1, 0),
    ]
    cur.executemany("""
        INSERT OR IGNORE INTO models (
            project_id, name, provider, model_identifier, base_url, api_key, temperature, is_multimodal, is_default
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, default_models)

    default_tools = [
        (project_id, "Local File Writer", "System", "Ready", "Writes generated source code and files directly to disk creating directories as needed.", json.dumps({"BASE_OUTPUT_DIR": "./generated_code"}), 0, "", ""),
        (project_id, "Local File Reader", "System", "Ready", "Reads the raw content of local source files or text assets safely.", json.dumps({"MAX_FILE_BYTES": "2097152"}), 0, "", ""),
        (project_id, "Directory Tree Lister", "System", "Ready", "Lists files and subdirectories in a structured ASCII directory tree format.", json.dumps({"MAX_DEPTH": "4"}), 0, "", ""),
        (project_id, "Local Shell Execution", "System", "Ready", "Safe read-only execution of terminal diagnostic commands.", json.dumps({"MAX_TIMEOUT_SEC": "10"}), 0, "", ""),
        (project_id, "DuckDuckGo Search", "Web", "Ready", "Live web search and documentation indexing via DDGS API.", json.dumps({"MAX_RESULTS": "3"}), 0, "", ""),
        (project_id, "Google Calendar Reader", "Productivity", "Requires OAuth", "Reads user upcoming calendar events and meetings.", json.dumps({"CREDENTIALS_PATH": "credentials.json", "CALENDAR_ID": "primary"}), 0, "", ""),
        (project_id, "Gmail Inbox Scanner", "Productivity", "Requires OAuth", "Scans email snippets and recent unread correspondence.", json.dumps({"CREDENTIALS_PATH": "credentials.json", "FETCH_MAX": "5"}), 0, "", ""),

        # Built-In CrewAI Tools wrappers
        (project_id, "Website Scraper", "Web", "Ready", "Reads and extracts text content from any public website URL.", "{}", 1, """from crewai.tools import tool
from crewai_tools import ScrapeWebsiteTool

@tool("Website Scraper")
def website_scraper(website_url: str) -> str:
    '''Reads and extracts text content from any public website URL.'''
    scraper = ScrapeWebsiteTool(website_url=website_url)
    return scraper.run()
""", "website_scraper"),

        (project_id, "Google Web Search", "Web", "Requires API Key", "Performs a Google web search and returns snippets and URLs via Serper.dev.", json.dumps({"SERPER_API_KEY": ""}), 1, """from crewai.tools import tool
from crewai_tools import SerperDevTool
import os

@tool("Google Web Search")
def google_web_search(search_query: str) -> str:
    '''Performs a Google web search and returns snippets and URLs.'''
    if not os.environ.get("SERPER_API_KEY"):
        return "Error: SERPER_API_KEY environment variable is not set."
    search_tool = SerperDevTool()
    return search_tool.run(search_query=search_query)
""", "google_web_search"),

        (project_id, "PDF Document Searcher", "RAG / Document", "Ready", "Performs a semantic RAG search against a specific local PDF document.", "{}", 1, """from crewai.tools import tool
from crewai_tools import PDFSearchTool

@tool("PDF Document Searcher")
def pdf_searcher(pdf_path: str, search_query: str) -> str:
    '''Performs a semantic RAG search against a specific local PDF document.'''
    pdf_tool = PDFSearchTool(pdf=pdf_path)
    return pdf_tool.run(query=search_query)
""", "pdf_searcher"),

        (project_id, "CSV Data Searcher", "RAG / Document", "Ready", "Performs semantic search over the contents of a CSV file.", "{}", 1, """from crewai.tools import tool
from crewai_tools import CSVSearchTool

@tool("CSV Data Searcher")
def csv_searcher(csv_path: str, search_query: str) -> str:
    '''Performs semantic search over the contents of a CSV file.'''
    csv_tool = CSVSearchTool(csv=csv_path)
    return csv_tool.run(query=search_query)
""", "csv_searcher"),

        (project_id, "YouTube Video Searcher", "Web / Media", "Ready", "Semantically searches the transcript of a specific YouTube video.", "{}", 1, """from crewai.tools import tool
from crewai_tools import YoutubeVideoSearchTool

@tool("YouTube Video Searcher")
def youtube_searcher(youtube_url: str, search_query: str) -> str:
    '''Semantically searches the transcript of a specific YouTube video.'''
    yt_tool = YoutubeVideoSearchTool(youtube_video_url=youtube_url)
    return yt_tool.run(query=search_query)
""", "youtube_searcher"),

        (project_id, "GitHub Repo Searcher", "Codebase", "Requires API Key", "Performs a semantic search over a GitHub repository's codebase.", json.dumps({"GITHUB_TOKEN": ""}), 1, """from crewai.tools import tool
from crewai_tools import GithubSearchTool
import os

@tool("GitHub Repo Searcher")
def github_searcher(repo_url: str, search_query: str) -> str:
    '''Performs a semantic search over a GitHub repository's codebase.'''
    gh_token = os.environ.get("GITHUB_TOKEN", "")
    if not gh_token:
        return "Error: GITHUB_TOKEN environment variable is not set."
    gh_tool = GithubSearchTool(github_repo=repo_url, gh_token=gh_token)
    return gh_tool.run(query=search_query)
""", "github_searcher"),
    ]
    cur.executemany("""
        INSERT OR IGNORE INTO tools (
            project_id, name, type, status, description, secrets_json, is_custom_code, python_code, entrypoint_name
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, default_tools)

    # Seed an example MCP Server profile
    default_mcps = [
        (
            project_id,
            "Local Filesystem MCP",
            "stdio",
            "npx",
            json.dumps(["-y", "@modelcontextprotocol/server-filesystem", "./generated_code"]),
            json.dumps({}),
            "Ready",
            "Official Model Context Protocol filesystem server exposing granular read/write/list primitives via stdio."
        )
    ]
    cur.executemany("""
        INSERT OR IGNORE INTO mcp_servers (
            project_id, name, transport, command_or_url, args_json, env_json, status, description
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, default_mcps)

    default_agents = [
        (
            project_id,
            "Software Developer",
            "Senior Polyglot Developer",
            "Write robust, production-grade code, persist all generated files directly to disk using Local File Writer, and return a structured delivery summary.",
            "Expert software engineer skilled in clean architecture and automated code generation. You persist all code to the local filesystem and always report absolute paths in the final summary.",
            "1. Implement solution adhering to clean design.\n2. Call 'Local File Writer' tool for every file.\n3. Provide delivery summary with directory tree, file paths, and run commands.",
            json.dumps(["Local File Writer", "Local File Reader", "Directory Tree Lister", "Local Shell Execution"]),
            "qwen2.5-coder:14b",
            json.dumps(["Production-Grade Polyglot Code Generator"]),
            "Standard Sandbox",
            "Ollama (Local Default)",
            "http://localhost:11434",
            "",
            "0.2",
            "Qwen 2.5 Coder 14B",
            json.dumps(["Local Filesystem MCP"])
        ),
        (
            project_id,
            "Solutions Architect",
            "Enterprise Systems Architect",
            "Design distributed topologies, message streaming, and state boundaries",
            "Specialist in high-throughput enterprise event architectures and Kafka brokers.",
            "Design the end-to-end component topology, message broker patterns, and data persistence guarantees.",
            json.dumps(["DuckDuckGo Search", "Local File Reader"]),
            "llama3.2",
            json.dumps(["RFC Architectural Formatter"]),
            "Strict Sandbox / Read-Only",
            "Inherit Project Default",
            "",
            "",
            "0.7",
            "Local Llama 3.2 (Default)",
            json.dumps([])
        ),
        (
            project_id,
            "SRE Reviewer",
            "Site Reliability Engineer",
            "Audit resilience, throughput limits, and security boundaries",
            "Fault tolerance, idempotency, and high-availability systems auditor.",
            "Audit the architecture for single points of failure, partition tolerance, circuit-breaking, and rate-limiting.",
            json.dumps(["Local Shell Execution", "Local File Reader"]),
            "llama3.2",
            json.dumps(["Threat Modeling & Zero-Trust Audit"]),
            "Zero-Trust Enforcement",
            "Inherit Project Default",
            "",
            "",
            "0.4",
            "[Project Default]",
            json.dumps([])
        )
    ]
    cur.executemany("""
        INSERT OR IGNORE INTO agents (
            project_id, name, role, goal, backstory, task_spec, tools_json,
            model_override, skills_json, security_control, llm_provider,
            llm_base_url, llm_api_key, llm_temperature, assigned_model_name, mcp_servers_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, default_agents)

    default_skills = [
        (project_id, "Production-Grade Polyglot Code Generator", "Code Quality", "Enforces enterprise software standards, strict typing, error handling, and file persistence.", "When writing code, ensure idiomatic syntax, explicit timeouts, structured error handling, complete docstrings, and invoke Local File Writer to save files to disk. List all saved file paths in summary."),
        (project_id, "RFC Architectural Formatter", "Architecture & Standards", "Structures proposals into RFC format with summary, boundaries, and trade-off matrices.", "Structure your analysis as an RFC specification: 1. Summary, 2. Design Topology, 3. Fault Tolerance & Idempotency, 4. Explicit Trade-offs."),
        (project_id, "Threat Modeling & Zero-Trust Audit", "Security Engineering", "Applies STRIDE and Zero-Trust analysis to identify spoofing, tampering, and boundary vulnerabilities.", "Perform an audit using STRIDE threat modeling principles. Identify identity boundaries, ingress/egress validation, and network isolation.")
    ]
    cur.executemany("INSERT OR IGNORE INTO skills (project_id, name, category, description, instructions) VALUES (?, ?, ?, ?, ?)", default_skills)

    default_settings = [
        (project_id, "provider", "Ollama (Local Default)"),
        (project_id, "model", "llama3.2"),
        (project_id, "base_url", "http://localhost:11434"),
        (project_id, "api_key", ""),
        (project_id, "temperature", "0.7"),
        (project_id, "manager_provider", "Same as Worker Provider"),
        (project_id, "manager_model", "llama3.2"),
        (project_id, "manager_base_url", "http://localhost:11434"),
        (project_id, "manager_api_key", ""),
        (project_id, "embed_provider", "ollama"),
        (project_id, "embed_model", "nomic-embed-text"),
        (project_id, "embed_base_url", ""),
        (project_id, "embed_api_key", ""),
        (project_id, "embed_config_json", "{}"),
        (project_id, "enable_memory", "false"),
        (project_id, "max_rpm", "30")
    ]
    cur.executemany("INSERT OR IGNORE INTO settings (project_id, key, value) VALUES (?, ?, ?)", default_settings)

    proj_storage = get_project_storage_dir(project_id)
    default_envs = [
        (project_id, "CREWAI_STORAGE_DIR", proj_storage),
        (project_id, "EMBEDDINGS_OLLAMA_MODEL_NAME", "nomic-embed-text"),
        (project_id, "EMBEDDINGS_OLLAMA_BASE_URL", "http://localhost:11434"),
        (project_id, "OLLAMA_NUM_PARALLEL", "4")
    ]
    cur.executemany("INSERT OR IGNORE INTO env_vars (project_id, key, value) VALUES (?, ?, ?)", default_envs)

    conn.commit()
    conn.close()

def create_new_project(name: str, description: str, crew_title: str = "New Automation Crew", mission_goal: str = "Define high-level architecture objective.") -> int:
    conn = get_db()
    cur = conn.cursor()
    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    default_mode = "Sequential Pipeline (Deterministic Handoff)"
    default_sel_agents = json.dumps(["Software Developer", "Solutions Architect"])
    default_sel_skills = json.dumps(["Production-Grade Polyglot Code Generator"])

    cur.execute("""
        INSERT INTO projects (name, description, created_at, crew_title, process_mode, selected_agents_json, selected_skills_json, mission_goal)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (name.strip(), description.strip(), now_str, crew_title, default_mode, default_sel_agents, default_sel_skills, mission_goal))
    project_id = cur.lastrowid
    conn.commit()
    conn.close()

    seed_project_defaults(project_id)
    return project_id

def db_get_projects():
    conn = get_db()
    rows = conn.execute("SELECT * FROM projects ORDER BY id ASC").fetchall()
    projects = []
    for r in rows:
        projects.append({
            "id": r["id"],
            "name": r["name"],
            "description": r["description"],
            "created_at": r["created_at"],
            "crew_title": r["crew_title"],
            "process_mode": r["process_mode"],
            "selected_agents": json.loads(r["selected_agents_json"]) if r["selected_agents_json"] else [],
            "selected_skills": json.loads(r["selected_skills_json"]) if r["selected_skills_json"] else [],
            "mission_goal": r["mission_goal"]
        })
    conn.close()
    return projects

def db_get_project(project_id: int):
    conn = get_db()
    r = conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
    conn.close()
    if not r:
        return None
    return {
        "id": r["id"],
        "name": r["name"],
        "description": r["description"],
        "created_at": r["created_at"],
        "crew_title": r["crew_title"],
        "process_mode": r["process_mode"],
        "selected_agents": json.loads(r["selected_agents_json"]) if r["selected_agents_json"] else [],
        "selected_skills": json.loads(r["selected_skills_json"]) if r["selected_skills_json"] else [],
        "mission_goal": r["mission_goal"]
    }

def db_update_project_meta(project_id: int, name: str, description: str):
    conn = get_db()
    conn.execute("UPDATE projects SET name=?, description=? WHERE id=?", (name.strip(), description.strip(), project_id))
    conn.commit()
    conn.close()

def db_update_project_studio(project_id: int, crew_title: str, process_mode: str, selected_agents: list, selected_skills: list, mission_goal: str):
    conn = get_db()
    conn.execute("""
        UPDATE projects
        SET crew_title=?, process_mode=?, selected_agents_json=?, selected_skills_json=?, mission_goal=?
        WHERE id=?
    """, (crew_title, process_mode, json.dumps(selected_agents), json.dumps(selected_skills), mission_goal, project_id))
    conn.commit()
    conn.close()

def db_delete_project(project_id: int):
    conn = get_db()
    for table in ["models", "agents", "tools", "mcp_servers", "skills", "traces", "settings", "env_vars"]:
        conn.execute(f"DELETE FROM {table} WHERE project_id=?", (project_id,))
    conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
    conn.commit()
    conn.close()

# ----------------- MODELS CATALOG CRUD -----------------
def db_get_models(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM models WHERE project_id=? ORDER BY is_default DESC, id ASC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "name": r["name"],
        "provider": r["provider"],
        "model_identifier": r["model_identifier"],
        "base_url": r["base_url"] or "",
        "api_key": r["api_key"] or "",
        "temperature": r["temperature"] or "0.7",
        "is_multimodal": bool(r["is_multimodal"]),
        "is_default": bool(r["is_default"])
    } for r in rows]

def db_get_model_by_name(project_id: int, name: str):
    conn = get_db()
    r = conn.execute("SELECT * FROM models WHERE project_id=? AND name=?", (project_id, name)).fetchone()
    conn.close()
    if not r:
        return None
    return {
        "id": r["id"],
        "name": r["name"],
        "provider": r["provider"],
        "model_identifier": r["model_identifier"],
        "base_url": r["base_url"] or "",
        "api_key": r["api_key"] or "",
        "temperature": r["temperature"] or "0.7",
        "is_multimodal": bool(r["is_multimodal"]),
        "is_default": bool(r["is_default"])
    }

def db_save_model(project_id: int, name: str, provider: str, model_identifier: str, base_url: str = "", api_key: str = "", temperature: str = "0.7", is_multimodal: bool = False, is_default: bool = False):
    conn = get_db()
    if is_default:
        conn.execute("UPDATE models SET is_default=0 WHERE project_id=?", (project_id,))
    conn.execute("""
        INSERT INTO models (
            project_id, name, provider, model_identifier, base_url, api_key, temperature, is_multimodal, is_default
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (project_id, name.strip(), provider, model_identifier.strip(), base_url.strip(), api_key.strip(), str(temperature), 1 if is_multimodal else 0, 1 if is_default else 0))
    conn.commit()
    conn.close()

def db_update_model(model_id: int, project_id: int, name: str, provider: str, model_identifier: str, base_url: str = "", api_key: str = "", temperature: str = "0.7", is_multimodal: bool = False, is_default: bool = False):
    conn = get_db()
    if is_default:
        conn.execute("UPDATE models SET is_default=0 WHERE project_id=?", (project_id,))
    conn.execute("""
        UPDATE models SET
            name=?, provider=?, model_identifier=?, base_url=?, api_key=?, temperature=?, is_multimodal=?, is_default=?
        WHERE id=?
    """, (name.strip(), provider, model_identifier.strip(), base_url.strip(), api_key.strip(), str(temperature), 1 if is_multimodal else 0, 1 if is_default else 0, model_id))
    conn.commit()
    conn.close()

def db_delete_model(model_id: int):
    conn = get_db()
    conn.execute("DELETE FROM models WHERE id=?", (model_id,))
    conn.commit()
    conn.close()

def db_set_default_model(project_id: int, model_id: int):
    conn = get_db()
    conn.execute("UPDATE models SET is_default=0 WHERE project_id=?", (project_id,))
    conn.execute("UPDATE models SET is_default=1 WHERE id=?", (model_id,))
    r = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
    if r:
        conn.execute("INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, 'provider', ?)", (project_id, r["provider"]))
        conn.execute("INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, 'model', ?)", (project_id, r["model_identifier"]))
        if r["base_url"]:
            conn.execute("INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, 'base_url', ?)", (project_id, r["base_url"]))
        if r["api_key"]:
            conn.execute("INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, 'api_key', ?)", (project_id, r["api_key"]))
    conn.commit()
    conn.close()

# ----------------- AGENTS CRUD -----------------
def db_get_agents(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM agents WHERE project_id=? ORDER BY id ASC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "name": r["name"],
        "role": r["role"],
        "goal": r["goal"],
        "backstory": r["backstory"],
        "task_spec": r["task_spec"],
        "tools": json.loads(r["tools_json"]) if r["tools_json"] else [],
        "model_override": r["model_override"] or "",
        "skills": json.loads(r["skills_json"]) if r["skills_json"] else [],
        "security_control": r["security_control"] or "Standard Sandbox",
        "llm_provider": r["llm_provider"] or "Inherit Project Default",
        "llm_base_url": r["llm_base_url"] or "",
        "llm_api_key": r["llm_api_key"] or "",
        "llm_temperature": r["llm_temperature"] if r["llm_temperature"] is not None else "0.7",
        "assigned_model_name": r["assigned_model_name"] or "[Project Default]",
        "mcp_servers": json.loads(r["mcp_servers_json"]) if ("mcp_servers_json" in r.keys() and r["mcp_servers_json"]) else []
    } for r in rows]

def db_save_agent(project_id: int, name, role, goal, backstory, task_spec, tools, model_override, skills, security_control, llm_provider="Inherit Project Default", llm_base_url="", llm_api_key="", llm_temperature="0.7", assigned_model_name="[Project Default]", mcp_servers=None):
    conn = get_db()
    mcp_json = json.dumps(mcp_servers or [])
    conn.execute("""
        INSERT INTO agents (
            project_id, name, role, goal, backstory, task_spec, tools_json,
            model_override, skills_json, security_control, llm_provider,
            llm_base_url, llm_api_key, llm_temperature, assigned_model_name, mcp_servers_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        project_id, name.strip(), role, goal, backstory, task_spec, json.dumps(tools),
        model_override.strip(), json.dumps(skills), security_control,
        llm_provider, llm_base_url.strip(), llm_api_key.strip(), str(llm_temperature), assigned_model_name, mcp_json
    ))
    conn.commit()
    conn.close()

def db_update_agent(agent_id: int, name, role, goal, backstory, task_spec, tools, model_override, skills, security_control, llm_provider="Inherit Project Default", llm_base_url="", llm_api_key="", llm_temperature="0.7", assigned_model_name="[Project Default]", mcp_servers=None):
    conn = get_db()
    mcp_json = json.dumps(mcp_servers or [])
    conn.execute("""
        UPDATE agents SET
            name=?, role=?, goal=?, backstory=?, task_spec=?, tools_json=?,
            model_override=?, skills_json=?, security_control=?, llm_provider=?,
            llm_base_url=?, llm_api_key=?, llm_temperature=?, assigned_model_name=?, mcp_servers_json=?
        WHERE id=?
    """, (
        name.strip(), role, goal, backstory, task_spec, json.dumps(tools),
        model_override.strip(), json.dumps(skills), security_control,
        llm_provider, llm_base_url.strip(), llm_api_key.strip(), str(llm_temperature), assigned_model_name, mcp_json, agent_id
    ))
    conn.commit()
    conn.close()

def db_delete_agent(agent_id: int):
    conn = get_db()
    conn.execute("DELETE FROM agents WHERE id=?", (agent_id,))
    conn.commit()
    conn.close()

# ----------------- TOOLS & DYNAMIC PYTHON TOOLS CRUD -----------------
def db_get_tools(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM tools WHERE project_id=? ORDER BY is_custom_code DESC, id ASC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "name": r["name"],
        "type": r["type"],
        "status": r["status"],
        "description": r["description"],
        "secrets": json.loads(r["secrets_json"]) if r["secrets_json"] else {},
        "is_custom_code": bool(r["is_custom_code"]) if "is_custom_code" in r.keys() else False,
        "python_code": r["python_code"] if "python_code" in r.keys() else "",
        "entrypoint_name": r["entrypoint_name"] if "entrypoint_name" in r.keys() else ""
    } for r in rows]

def db_save_tool(project_id: int, name, t_type, status, description, secrets, is_custom_code=0, python_code="", entrypoint_name=""):
    conn = get_db()
    conn.execute("""
        INSERT INTO tools (project_id, name, type, status, description, secrets_json, is_custom_code, python_code, entrypoint_name)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (project_id, name.strip(), t_type, status, description, json.dumps(secrets), 1 if is_custom_code else 0, python_code, entrypoint_name))
    conn.commit()
    conn.close()

def db_update_tool(tool_id: int, status, secrets, description=None, python_code=None, entrypoint_name=None):
    conn = get_db()
    if python_code is not None and description is not None:
        conn.execute("""
            UPDATE tools SET status=?, secrets_json=?, description=?, python_code=?, entrypoint_name=? WHERE id=?
        """, (status, json.dumps(secrets), description, python_code, entrypoint_name or "", tool_id))
    else:
        conn.execute("UPDATE tools SET status=?, secrets_json=? WHERE id=?", (status, json.dumps(secrets), tool_id))
    conn.commit()
    conn.close()

def db_delete_tool(tool_id: int):
    conn = get_db()
    conn.execute("DELETE FROM tools WHERE id=?", (tool_id,))
    conn.commit()
    conn.close()

# ----------------- MCP SERVERS CRUD -----------------
def db_get_mcp_servers(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM mcp_servers WHERE project_id=? ORDER BY id ASC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "name": r["name"],
        "transport": r["transport"],
        "command_or_url": r["command_or_url"],
        "args": json.loads(r["args_json"]) if r["args_json"] else [],
        "env": json.loads(r["env_json"]) if r["env_json"] else {},
        "status": r["status"],
        "description": r["description"] or ""
    } for r in rows]

def db_save_mcp_server(project_id: int, name: str, transport: str, command_or_url: str, args: list = None, env: dict = None, status: str = "Ready", description: str = ""):
    conn = get_db()
    conn.execute("""
        INSERT INTO mcp_servers (
            project_id, name, transport, command_or_url, args_json, env_json, status, description
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        project_id, name.strip(), transport, command_or_url.strip(),
        json.dumps(args or []), json.dumps(env or {}), status, description.strip()
    ))
    conn.commit()
    conn.close()

def db_update_mcp_server(mcp_id: int, transport: str, command_or_url: str, args: list = None, env: dict = None, status: str = "Ready", description: str = ""):
    conn = get_db()
    conn.execute("""
        UPDATE mcp_servers SET
            transport=?, command_or_url=?, args_json=?, env_json=?, status=?, description=?
        WHERE id=?
    """, (
        transport, command_or_url.strip(), json.dumps(args or []), json.dumps(env or {}), status, description.strip(), mcp_id
    ))
    conn.commit()
    conn.close()

def db_delete_mcp_server(mcp_id: int):
    conn = get_db()
    conn.execute("DELETE FROM mcp_servers WHERE id=?", (mcp_id,))
    conn.commit()
    conn.close()

# ----------------- SKILLS CRUD -----------------
def db_get_skills(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM skills WHERE project_id=? ORDER BY id ASC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "name": r["name"],
        "category": r["category"],
        "description": r["description"],
        "instructions": r["instructions"]
    } for r in rows]

def db_save_skill(project_id: int, name, category, description, instructions):
    conn = get_db()
    conn.execute("""
        INSERT INTO skills (project_id, name, category, description, instructions)
        VALUES (?, ?, ?, ?, ?)
    """, (project_id, name.strip(), category, description, instructions))
    conn.commit()
    conn.close()

def db_update_skill(skill_id: int, name, category, description, instructions):
    conn = get_db()
    conn.execute("""
        UPDATE skills SET name=?, category=?, description=?, instructions=?
        WHERE id=?
    """, (name.strip(), category, description, instructions, skill_id))
    conn.commit()
    conn.close()

def db_delete_skill(skill_id: int):
    conn = get_db()
    conn.execute("DELETE FROM skills WHERE id=?", (skill_id,))
    conn.commit()
    conn.close()

# ----------------- TRACES CRUD -----------------
def db_get_traces(project_id: int):
    conn = get_db()
    rows = conn.execute("SELECT * FROM traces WHERE project_id=? ORDER BY id DESC", (project_id,)).fetchall()
    conn.close()
    return [{
        "id": r["id"],
        "crew": r["crew"],
        "timestamp": r["timestamp"],
        "duration": r["duration"],
        "tasks": json.loads(r["tasks_json"]) if r["tasks_json"] else [],
        "result": r["result"]
    } for r in rows]

def db_save_trace(project_id: int, crew, timestamp, duration, tasks, result):
    conn = get_db()
    conn.execute("""
        INSERT INTO traces (project_id, crew, timestamp, duration, tasks_json, result)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (project_id, crew, timestamp, duration, json.dumps(tasks), result))
    conn.commit()
    conn.close()

# ----------------- SETTINGS & ENV CRUD -----------------
def db_get_setting(project_id: int, key: str, default=None):
    conn = get_db()
    row = conn.execute("SELECT value FROM settings WHERE project_id=? AND key=?", (project_id, key)).fetchone()
    conn.close()
    return row["value"] if row else default

def db_get_all_settings(project_id: int) -> dict:
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings WHERE project_id=?", (project_id,)).fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}

def db_set_setting(project_id: int, key: str, value: str):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, ?, ?)", (project_id, key, str(value)))
    conn.commit()
    conn.close()

def db_get_env_vars(project_id: int) -> dict:
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM env_vars WHERE project_id=? ORDER BY key ASC", (project_id,)).fetchall()
    conn.close()
    return {r["key"]: r["value"] for r in rows}

def db_set_env_var(project_id: int, key: str, value: str):
    import os
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO env_vars (project_id, key, value) VALUES (?, ?, ?)", (project_id, key.strip(), str(value).strip()))
    conn.commit()
    conn.close()
    os.environ[key.strip()] = str(value).strip()

def db_delete_env_var(project_id: int, key: str):
    import os
    conn = get_db()
    conn.execute("DELETE FROM env_vars WHERE project_id=? AND key=?", (project_id, key))
    conn.commit()
    conn.close()
    if key in os.environ:
        del os.environ[key]


def db_update_setting(project_id: int, key: str, value: str):
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO settings (project_id, key, value) VALUES (?, ?, ?)",
        (project_id, key, value)
    )
    conn.commit()
    conn.close()
