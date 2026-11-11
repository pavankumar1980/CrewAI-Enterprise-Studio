import io
import os
import json
import re
import zipfile
from fpdf import FPDF
from fpdf.enums import WrapMode
from database import (
    db_get_project, db_get_agents, db_get_tools, db_get_skills,
    db_get_traces, db_get_all_settings, db_get_env_vars, db_get_models,
    db_get_mcp_servers, create_new_project, db_update_project_studio, get_db
)

def _find_unicode_font_files():
    candidates = [
        (
            os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
            {
                "": "arial.ttf",
                "B": "arialbd.ttf",
                "I": "ariali.ttf",
                "BI": "arialbi.ttf",
            },
        ),
        (
            "/usr/share/fonts/truetype/dejavu",
            {
                "": "DejaVuSans.ttf",
                "B": "DejaVuSans-Bold.ttf",
                "I": "DejaVuSans-Oblique.ttf",
                "BI": "DejaVuSans-BoldOblique.ttf",
            },
        ),
        (
            "/usr/share/fonts/truetype/liberation",
            {
                "": "LiberationSans-Regular.ttf",
                "B": "LiberationSans-Bold.ttf",
                "I": "LiberationSans-Italic.ttf",
                "BI": "LiberationSans-BoldItalic.ttf",
            },
        ),
    ]

    for directory, files in candidates:
        paths = {style: os.path.join(directory, filename) for style, filename in files.items()}
        if all(os.path.isfile(path) for path in paths.values()):
            break
    else:
        return None, []

    fallback_candidates = [
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "ARIALUNI.TTF"),
        os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguiemj.ttf"),
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
    ]
    fallback_paths = [path for path in fallback_candidates if os.path.isfile(path)]
    return paths, fallback_paths


def _set_export_font(pdf: FPDF, font_files, style: str = "", size: int = 10):
    family = "StudioUnicode" if font_files else "Helvetica"
    pdf.set_font(family, style=style, size=size)


def _write_wrapped(pdf: FPDF, text: str, height: float):
    text = str(text)
    width = pdf.w - pdf.r_margin - pdf.l_margin

    def split_oversized_token(match):
        token = match.group(0)
        if pdf.get_string_width(token) <= width:
            return token

        chunks = []
        chunk = ""
        for char in token:
            candidate = chunk + char
            if chunk and pdf.get_string_width(candidate) > width:
                chunks.append(chunk)
                chunk = char
            else:
                chunk = candidate
        if chunk:
            chunks.append(chunk)
        return "\n".join(chunks)

    safe_text = re.sub(r"\S+", split_oversized_token, text)
    pdf.multi_cell(
        0,
        height,
        text=safe_text,
        new_x="LMARGIN",
        new_y="NEXT",
        wrapmode=WrapMode.WORD,
    )


def generate_markdown_trace(crew: str, timestamp: str, duration: str, content: str, tasks: list = None) -> str:
    sections = [
        f"# {crew}",
        f"*Executed: {timestamp} | Latency: {duration}*",
        "",
        "## Final Synthesized Deliverable",
        "",
        str(content or ""),
    ]

    if tasks:
        sections.extend(["", "## Per-Agent Task Breakdown", ""])
        for idx, task in enumerate(tasks, start=1):
            agent = task.get("agent", f"Agent {idx}")
            task_desc = task.get("task_desc", "")
            output = task.get("output", "")
            sections.extend([
                f"### Step {idx} — {agent}",
                "",
                "**Task Objective**",
                "",
                str(task_desc),
                "",
                "**Output**",
                "",
                str(output),
                "",
                "---",
                "",
            ])

    return "\n".join(sections).rstrip() + "\n"


def generate_pdf_bytes(title: str, timestamp: str, content: str, tasks: list = None) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    font_files, fallback_font_files = _find_unicode_font_files()
    text_values = [title, timestamp, content]
    for task in tasks or []:
        text_values.extend(
            str(task.get(key, ""))
            for key in ("agent", "task_desc", "output")
        )
    if font_files:
        for style, path in font_files.items():
            pdf.add_font("StudioUnicode", style=style, fname=path)
        fallback_families = []
        for index, path in enumerate(fallback_font_files):
            family = f"StudioFallback{index}"
            pdf.add_font(family, fname=path)
            fallback_families.append(family)
        if fallback_families:
            pdf.set_fallback_fonts(fallback_families, exact_match=False)
    elif any(ord(char) > 255 for value in text_values for char in value):
        raise RuntimeError(
            "A Unicode TrueType font (Arial, DejaVu Sans, or Liberation Sans) is required "
            "to export this content without losing characters."
        )

    pdf.add_page()
    _set_export_font(pdf, font_files, style="B", size=16)
    _write_wrapped(pdf, "CrewAI Execution Deliverable", 10)
    _set_export_font(pdf, font_files, size=10)
    _write_wrapped(pdf, f"Automation Title: {title}", 6)
    _write_wrapped(pdf, f"Execution Timestamp: {timestamp}", 6)
    pdf.ln(4)
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
    pdf.ln(6)
    _set_export_font(pdf, font_files, style="B", size=12)
    _write_wrapped(pdf, "Synthesized Deliverable Output:", 8)
    _set_export_font(pdf, font_files, size=10)
    _write_wrapped(pdf, content, 6)

    if tasks:
        pdf.ln(6)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(6)
        _set_export_font(pdf, font_files, style="B", size=12)
        _write_wrapped(pdf, "Per-Agent Task Contributions:", 8)
        for idx, task in enumerate(tasks, start=1):
            pdf.ln(3)
            _set_export_font(pdf, font_files, style="B", size=10)
            _write_wrapped(pdf, f"Step {idx} - Agent: {task.get('agent', f'Agent {idx}')}", 6)
            _set_export_font(pdf, font_files, style="I", size=9)
            _write_wrapped(pdf, f"Goal: {task.get('task_desc', '')}", 5)
            _set_export_font(pdf, font_files, size=9)
            _write_wrapped(pdf, str(task.get('output', '')), 5)
            pdf.ln(2)

    return bytes(pdf.output())

def export_project_bundle_dict(project_id: int) -> dict:
    proj = db_get_project(project_id)
    return {
        "export_version": "2.5",
        "project": proj,
        "models": db_get_models(project_id),
        "agents": db_get_agents(project_id),
        "tools": db_get_tools(project_id),
        "mcp_servers": db_get_mcp_servers(project_id),
        "skills": db_get_skills(project_id),
        "settings": db_get_all_settings(project_id),
        "env_vars": db_get_env_vars(project_id),
        "traces": db_get_traces(project_id)
    }

def generate_project_export_zip(project_id: int) -> bytes:
    bundle = export_project_bundle_dict(project_id)
    proj_name = bundle["project"]["name"].replace(" ", "_")

    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{proj_name}/project_blueprint.json", json.dumps(bundle, indent=2))
        env_lines = [f"{k}={v}" for k, v in bundle["env_vars"].items()]
        zf.writestr(f"{proj_name}/.env.project", "\n".join(env_lines))

        for idx, t in enumerate(bundle["traces"], start=1):
            ts_clean = t["timestamp"].replace(":", "-").replace(" ", "_")
            md_text = f"# {t['crew']}\n*Timestamp: {t['timestamp']} | Duration: {t['duration']}*\n\n{t['result']}"
            zf.writestr(f"{proj_name}/traces/trace_{idx}_{ts_clean}.md", md_text)
            try:
                pdf_b = generate_pdf_bytes(t["crew"], t["timestamp"], t["result"], t.get("tasks", []))
                zf.writestr(f"{proj_name}/traces/trace_{idx}_{ts_clean}.pdf", pdf_b)
            except Exception:
                pass

    mem_zip.seek(0)
    return mem_zip.getvalue()

def import_project_from_dict(bundle: dict) -> int:
    proj_data = bundle.get("project", {})
    base_name = proj_data.get("name", "Imported Project")
    import datetime
    unique_name = f"{base_name} (Imported {datetime.datetime.now().strftime('%H:%M:%S')})"

    new_pid = create_new_project(
        name=unique_name,
        description=proj_data.get("description", "Imported workspace"),
        crew_title=proj_data.get("crew_title", "Imported Crew"),
        mission_goal=proj_data.get("mission_goal", "")
    )

    db_update_project_studio(
        new_pid,
        proj_data.get("crew_title", "Imported Crew"),
        proj_data.get("process_mode", "Sequential Pipeline (Deterministic Handoff)"),
        proj_data.get("selected_agents", []),
        proj_data.get("selected_skills", []),
        proj_data.get("mission_goal", "")
    )

    conn = get_db()
    for tbl in ["models", "agents", "tools", "mcp_servers", "skills", "settings", "env_vars"]:
        conn.execute(f"DELETE FROM {tbl} WHERE project_id=?", (new_pid,))

    for m in bundle.get("models", []):
        conn.execute("""
            INSERT INTO models (
                project_id, name, provider, model_identifier, base_url, api_key, temperature, is_multimodal, is_default
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_pid, m["name"], m["provider"], m["model_identifier"],
            m.get("base_url", ""), m.get("api_key", ""), m.get("temperature", "0.7"),
            1 if m.get("is_multimodal") else 0, 1 if m.get("is_default") else 0
        ))

    for mcp in bundle.get("mcp_servers", []):
        conn.execute("""
            INSERT INTO mcp_servers (
                project_id, name, transport, command_or_url, args_json, env_json, status, description
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_pid, mcp["name"], mcp.get("transport", "stdio"), mcp.get("command_or_url", ""),
            json.dumps(mcp.get("args", [])), json.dumps(mcp.get("env", {})),
            mcp.get("status", "Ready"), mcp.get("description", "")
        ))

    for a in bundle.get("agents", []):
        conn.execute("""
            INSERT INTO agents (
                project_id, name, role, goal, backstory, task_spec, tools_json,
                model_override, skills_json, security_control, llm_provider,
                llm_base_url, llm_api_key, llm_temperature, assigned_model_name, mcp_servers_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_pid, a["name"], a["role"], a["goal"], a["backstory"],
            a.get("task_spec", ""), json.dumps(a.get("tools", [])),
            a.get("model_override", ""), json.dumps(a.get("skills", [])),
            a.get("security_control", "Standard Sandbox"),
            a.get("llm_provider", "Inherit Project Default"),
            a.get("llm_base_url", ""),
            a.get("llm_api_key", ""),
            a.get("llm_temperature", "0.7"),
            a.get("assigned_model_name", "[Project Default]"),
            json.dumps(a.get("mcp_servers", []))
        ))

    for t in bundle.get("tools", []):
        conn.execute("""
            INSERT INTO tools (project_id, name, type, status, description, secrets_json, is_custom_code, python_code, entrypoint_name)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            new_pid, t["name"], t["type"], t["status"], t.get("description", ""),
            json.dumps(t.get("secrets", {})), 1 if t.get("is_custom_code") else 0,
            t.get("python_code", ""), t.get("entrypoint_name", "")
        ))

    for s in bundle.get("skills", []):
        conn.execute("""
            INSERT INTO skills (project_id, name, category, description, instructions)
            VALUES (?, ?, ?, ?, ?)
        """, (new_pid, s["name"], s["category"], s["description"], s["instructions"]))

    for k, v in bundle.get("settings", {}).items():
        conn.execute("INSERT INTO settings (project_id, key, value) VALUES (?, ?, ?)", (new_pid, k, str(v)))

    for k, v in bundle.get("env_vars", {}).items():
        conn.execute("INSERT INTO env_vars (project_id, key, value) VALUES (?, ?, ?)", (new_pid, k, str(v)))

    conn.commit()
    conn.close()
    return new_pid

def package_source_code_zip() -> bytes:
    mem_zip = io.BytesIO()
    with zipfile.ZipFile(mem_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk("."):
            dirs[:] = [d for d in dirs if d not in [".venv", "__pycache__", ".crewai_storage", ".git"]]
            for file in files:
                if file.endswith((".py", ".txt", ".md")):
                    full_p = os.path.join(root, file)
                    rel_p = os.path.relpath(full_p, ".")
                    zf.write(full_p, arcname=f"crewai_enterprise_studio/{rel_p}")
    mem_zip.seek(0)
    return mem_zip.getvalue()
