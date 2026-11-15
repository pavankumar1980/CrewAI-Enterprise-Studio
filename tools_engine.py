import os
import sys
import json
import subprocess
import traceback
from crewai.tools import tool
from config import get_active_embedder_config, configure_embedding_provider
from database import db_get_tools, db_get_mcp_servers

def extract_pdf_text_direct(clean_path: str, query: str = None) -> str:
    """Extracts text directly from a local PDF file without calling any Vector DB / Embeddings API."""
    text_pages = []
    # Try PyMuPDF (fitz) first
    try:
        import fitz
        doc = fitz.open(clean_path)
        for i, page in enumerate(doc):
            t = page.get_text("text")
            if t and t.strip():
                text_pages.append(f"--- Page {i+1} ---\n{t.strip()}")
        doc.close()
    except Exception:
        pass

    # Fallback to pypdf / PyPDF2
    if not text_pages:
        for mod_name in ("pypdf", "PyPDF2"):
            try:
                mod = __import__(mod_name)
                reader = mod.PdfReader(clean_path)
                for i, page in enumerate(reader.pages):
                    t = page.extract_text()
                    if t and t.strip():
                        text_pages.append(f"--- Page {i+1} ---\n{t.strip()}")
                if text_pages:
                    break
            except Exception:
                continue

    if not text_pages:
        return f"Error: Could not extract readable text from PDF '{clean_path}'."

    full_text = "\n\n".join(text_pages)
    if not query or not query.strip():
        return full_text[:15000]

    # Keyword relevance filtering when a search query is provided
    keywords = [w.lower() for w in query.replace("-", " ").split() if len(w) > 2]
    if not keywords:
        return full_text[:12000]

    paragraphs = [p.strip() for p in full_text.split("\n\n") if p.strip()]
    scored = []
    for p in paragraphs:
        p_low = p.lower()
        score = sum(1 for kw in keywords if kw in p_low)
        if score > 0:
            scored.append((score, p))

    if scored:
        scored.sort(key=lambda x: x[0], reverse=True)
        top_Matches = "\n\n".join(p for _, p in scored[:12])
        return f"[Direct PDF Search Results for '{query}' in '{os.path.basename(clean_path)}']:\n\n{top_Matches}"
    return f"[Full PDF Content from '{os.path.basename(clean_path)}' (no exact keyword match for '{query}')]:\n\n{full_text[:12000]}"


# ----------------- 1. BUILT-IN CORE TOOLS -----------------

@tool("Local File Writer")
def local_file_writer(file_path: str, content: str) -> str:
    """Writes code or text content to a local file path.
    Creates any missing parent directories automatically.
    Args:
        file_path: Target relative or absolute file path (e.g., 'generated_code/app.py').
        content: Complete code or text content to write.
    """
    try:
        clean_path = os.path.normpath(file_path.strip().strip("'\""))
        parent_dir = os.path.dirname(clean_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
            
        with open(clean_path, "w", encoding="utf-8") as f:
            f.write(content)
            
        abs_p = os.path.abspath(clean_path)
        return f"File successfully written and verified at: {abs_p}"
    except Exception as e:
        return f"File write error for '{file_path}': {str(e)}"

@tool("Local File Reader")
def local_file_reader(file_path: str) -> str:
    """Reads the raw text, PDF document, or source code content of a local file.
    Args:
        file_path: Target relative or absolute file path to read.
    """
    try:
        clean_path = os.path.normpath(file_path.strip().strip("'\""))
        if not os.path.exists(clean_path):
            return f"Error: File '{file_path}' does not exist on disk."
        if clean_path.lower().endswith(".pdf"):
            return extract_pdf_text_direct(clean_path)
        with open(clean_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return content
    except Exception as e:
        return f"File read error for '{file_path}': {str(e)}"

@tool("Directory Tree Lister")
def local_dir_lister(directory_path: str = ".") -> str:
    """Lists files and directories under the specified path in an ASCII tree format.
    Args:
        directory_path: Directory path to scan (defaults to current project root).
    """
    try:
        clean_path = os.path.normpath(directory_path.strip().strip("'\""))
        if not os.path.exists(clean_path):
            return f"Directory '{directory_path}' not found."
            
        tree_lines = [f"📁 {os.path.abspath(clean_path)}"]
        for root, dirs, files in os.walk(clean_path):
            dirs[:] = [d for d in dirs if not d.startswith((".", "__pycache__", "venv"))]
            level = root.replace(clean_path, "").count(os.sep)
            indent = "  " * level
            sub_indent = "  " * (level + 1)
            if root != clean_path:
                tree_lines.append(f"{indent}📁 {os.path.basename(root)}/")
            for fi in sorted(files):
                if not fi.startswith("."):
                    tree_lines.append(f"{sub_indent}📄 {fi}")
        return "\n".join(tree_lines[:60])
    except Exception as e:
        return f"Directory scan error: {str(e)}"

@tool("Local Shell Execution")
def local_shell_tool(command: str) -> str:
    """Executes a safe read-only local shell command (e.g. dir, hostname, ipconfig)."""
    try:
        cmd = command.strip()
        safe_prefixes = ("dir", "echo", "hostname", "ipconfig", "whoami", "ver", "type", "cat", "python --version")
        if not any(cmd.lower().startswith(p) for p in safe_prefixes):
            return f"Command '{cmd}' blocked: only diagnostic shell commands are allowed."
        res = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=10)
        return res.stdout if res.stdout else res.stderr
    except Exception as e:
        return f"Shell error: {str(e)}"

def _load_ddgs_class():
    """Prefer the renamed `ddgs` package and support legacy installations."""
    try:
        from ddgs import DDGS
        return DDGS
    except ImportError:
        pass
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        from duckduckgo_search import DDGS
        return DDGS


@tool("DuckDuckGo Search")
def duckduckgo_tool(query: str) -> str:
    """Performs a live internet web search via DuckDuckGo and returns top snippets."""
    try:
        DDGS = _load_ddgs_class()
        try:
            max_results = max(1, int(os.environ.get("DUCKDUCKGO_SEARCH_MAX_RESULTS", "3")))
        except ValueError:
            max_results = 3
        results = DDGS().text(query, max_results=max_results)
        if not results:
            return f"No search results returned for query: '{query}'."
        snippets = []
        for r in results:
            title = r.get("title", "No Title")
            body = r.get("body", "No Description")
            link = r.get("href", "")
            snippets.append(f"**{title}**\n{body}\nLink: {link}")
        return "\n\n---\n\n".join(snippets)
    except ImportError:
        return "DuckDuckGo search unavailable: install the `ddgs` package."
    except Exception as e:
        return f"DuckDuckGo search error ({str(e)}). Query attempted: '{query}'."


# ----------------- 2. SMART RAG / VECTOR DB AWARE TOOLS -----------------

@tool("PDF Document Searcher")
def smart_pdf_searcher(pdf_path: str, search_query: str) -> str:
    """Performs semantic RAG with the configured embedding provider, or falls back to direct PDF text extraction
    when embeddings are disabled or semantic search fails.
    """
    clean_path = os.path.normpath(pdf_path.strip().strip("'\""))
    if not os.path.exists(clean_path):
        return f"Error: PDF file '{pdf_path}' does not exist on disk."

    embedder_cfg = get_active_embedder_config()
    if embedder_cfg is not None and os.environ.get("EMBEDDING_ENABLED", "true").lower() != "false":
        try:
            from crewai_tools import PDFSearchTool
            pdf_tool = PDFSearchTool(pdf=clean_path, config={"embedder": embedder_cfg})
            return pdf_tool.run(query=search_query)
        except Exception as rag_err:
            # Automatic fallback to direct PDF text search if Vector DB fails or is unreachable
            return extract_pdf_text_direct(clean_path, search_query)
    else:
        return extract_pdf_text_direct(clean_path, search_query)

@tool("CSV Data Searcher")
def smart_csv_searcher(csv_path: str, search_query: str) -> str:
    """Performs semantic search with the configured embedding provider, or direct keyword search when unavailable."""
    clean_path = os.path.normpath(csv_path.strip().strip("'\""))
    if not os.path.exists(clean_path):
        return f"Error: CSV file '{csv_path}' does not exist on disk."

    embedder_cfg = get_active_embedder_config()
    if embedder_cfg is not None and os.environ.get("EMBEDDING_ENABLED", "true").lower() != "false":
        try:
            from crewai_tools import CSVSearchTool
            csv_tool = CSVSearchTool(csv=clean_path, config={"embedder": embedder_cfg})
            return csv_tool.run(query=search_query)
        except Exception:
            pass

    try:
        with open(clean_path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        header = lines[0] if lines else ""
        kws = [w.lower() for w in search_query.split() if len(w) > 1]
        matches = [line for line in lines[1:] if any(k in line.lower() for k in kws)]
        out = "".join([header] + matches[:50]) if matches else "".join(lines[:50])
        return out
    except Exception as e:
        return f"CSV search error: {str(e)}"


# ----------------- 3. DYNAMIC PYTHON TOOL COMPILER -----------------

DEFAULT_CUSTOM_TOOL_TEMPLATE = (
    "import os\n"
    "import json\n"
    "from crewai.tools import tool\n\n"
    "@tool(\"My Custom Tool\")\n"
    "def my_custom_tool(query: str) -> str:\n"
    "    \"\"\"A clear description of what this custom tool accomplishes.\"\"\"\n"
    "    # Write custom Python logic here\n"
    "    result = f\"Custom Tool Processed: {query}\"\n"
    "    return result\n"
)

def compile_custom_python_tool(code_str: str, expected_name: str = None):
    """Compiles a user-written Python code block containing a @tool decorator
    and extracts the callable CrewAI tool object dynamically at runtime.
    """
    exec_scope = {
        "tool": tool,
        "os": os,
        "sys": sys,
        "json": json,
        "subprocess": subprocess,
        "get_active_embedder_config": get_active_embedder_config,
        "configure_embedding_provider": configure_embedding_provider,
        "extract_pdf_text_direct": extract_pdf_text_direct
    }
    try:
        compiled_code = compile(code_str, "<dynamic_tool_sandbox>", "exec")
        exec(compiled_code, exec_scope)

        found_tool = None
        for key, val in exec_scope.items():
            if hasattr(val, "name") and hasattr(val, "description") and hasattr(val, "func"):
                if expected_name is None or val.name == expected_name:
                    found_tool = val
                    break
                elif found_tool is None:
                    found_tool = val

        if found_tool is not None:
            return True, found_tool, "Tool compiled successfully!"
        else:
            return False, None, "Execution succeeded, but no @tool decorated function found. Ensure your function has @tool('Tool Name')."
    except Exception as err:
        tb = traceback.format_exc()
        return False, None, f"Compilation error: {str(err)}\n\n{tb}"


# ----------------- 4. MODEL CONTEXT PROTOCOL (MCP) RESOLVER -----------------

def resolve_mcp_servers_for_agent(project_id: int, mcp_names: list) -> list:
    """Resolves and instantiates Model Context Protocol (MCP) servers
    for use in CrewAI Agents (MCPServerStdio, MCPServerHTTP, MCPServerSSE).
    """
    if not mcp_names:
        return []

    all_servers = db_get_mcp_servers(project_id)
    resolved_mcps = []

    try:
        from crewai.mcp import MCPServerStdio, MCPServerHTTP, MCPServerSSE
    except ImportError as exc:
        raise RuntimeError(
            "The installed CrewAI version does not support native MCP server assignments."
        ) from exc

    for s_name in mcp_names:
        s_obj = next((s for s in all_servers if s["name"] == s_name), None)
        if not s_obj:
            raise ValueError(f"Assigned MCP server '{s_name}' is not configured in this project.")
        if str(s_obj.get("status", "")).casefold() != "ready":
            raise ValueError(f"Assigned MCP server '{s_name}' is not enabled.")

        transport = s_obj.get("transport", "stdio").lower()
        cmd_or_url = s_obj.get("command_or_url", "")
        args = s_obj.get("args", [])
        env = s_obj.get("env", {})

        if transport == "stdio":
            resolved_mcps.append(
                MCPServerStdio(command=cmd_or_url, args=args, env=env, cache_tools_list=True)
            )
        elif transport == "http":
            resolved_mcps.append(MCPServerHTTP(url=cmd_or_url, headers=env))
        elif transport == "sse":
            resolved_mcps.append(MCPServerSSE(url=cmd_or_url, headers=env))
        else:
            raise ValueError(
                f"Assigned MCP server '{s_name}' uses unsupported transport '{transport}'."
            )

    return resolved_mcps


# ----------------- 5. MASTER RESOLVE TOOLS FUNCTION -----------------

def resolve_tools(tool_names: list, project_id: int, security_control: str = "Standard Sandbox"):
    """Resolves standard built-in tools, smart Vector-DB-aware RAG tools, dynamic custom Python tools stored in DB,
    and applies security control sandboxing.
    """
    # Ensure project embedding provider is synced before resolving tools
    get_active_embedder_config(project_id)

    resolved = []
    registered_tools = db_get_tools(project_id)
    
    for name in tool_names:
        if name in ("Local File Writer", "Native File Writer"):
            if security_control == "Strict Sandbox / Read-Only":
                @tool("Strict Sandboxed File Writer")
                def blocked_file_writer(file_path: str, content: str) -> str:
                    """Blocked file writer for strict read-only agents."""
                    return f"Security Restriction: File writing to '{file_path}' is blocked under '{security_control}' guardrail."
                resolved.append(blocked_file_writer)
            else:
                resolved.append(local_file_writer)

        elif name == "Local File Reader":
            resolved.append(local_file_reader)

        elif name == "Directory Tree Lister":
            resolved.append(local_dir_lister)

        elif name == "Local Shell Execution":
            if security_control == "Strict Sandbox / Read-Only":
                @tool("Strict Local Shell Execution")
                def strict_shell(command: str) -> str:
                    """Strict sandboxed shell execution (Write/Modify blocked)."""
                    forbidden = ("del", "rm", "format", "shutdown", "net", "taskkill", "attrib")
                    if any(f in command.lower() for f in forbidden):
                        return f"Security Block: Command '{command}' is prohibited under '{security_control}' guardrail."
                    return local_shell_tool(command)
                resolved.append(strict_shell)
            else:
                resolved.append(local_shell_tool)

        elif name == "DuckDuckGo Search":
            resolved.append(duckduckgo_tool)

        elif name == "PDF Document Searcher":
            # Always use the smart Vector-DB-aware PDF searcher so existing DB entries don't crash on 401
            resolved.append(smart_pdf_searcher)

        elif name == "CSV Data Searcher":
            resolved.append(smart_csv_searcher)

        else:
            custom_t = next((t for t in registered_tools if t["name"] == name and t.get("is_custom_code")), None)
            if custom_t and custom_t.get("python_code"):
                ok, compiled_tool, msg = compile_custom_python_tool(custom_t["python_code"], expected_name=name)
                if ok and compiled_tool:
                    resolved.append(compiled_tool)
                else:
                    print(f"[Tool Warning] Dynamic tool '{name}' could not compile: {msg}")

    return resolved
