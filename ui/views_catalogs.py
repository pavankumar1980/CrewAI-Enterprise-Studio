import json
import sqlite3
import streamlit as st
from database import (
    db_get_agents, db_save_agent, db_update_agent, db_delete_agent,
    db_get_tools, db_save_tool, db_update_tool, db_delete_tool,
    db_get_skills, db_save_skill, db_update_skill, db_delete_skill,
    db_set_env_var, db_get_models, db_get_mcp_servers,
    db_save_mcp_server, db_update_mcp_server, db_delete_mcp_server
)
from tools_engine import compile_custom_python_tool, DEFAULT_CUSTOM_TOOL_TEMPLATE
from model_selector import AUTO_MODEL_PROFILE

SECURITY_OPTIONS = [
    "Standard Sandbox",
    "Strict Sandbox / Read-Only",
    "Zero-Trust Enforcement",
    "Unrestricted"
]

def render_agents_view(active_pid: int, proj_name: str):
    st.subheader(f"🤖 Agents Repository — {proj_name}")
    st.caption("Configure autonomous agents, map them to configured model profiles, and attach domain skills, dynamic tools & MCP servers.")

    all_tools = db_get_tools(active_pid)
    registered_tool_names = [t["name"] for t in all_tools]
    
    all_skills = db_get_skills(active_pid)
    registered_skill_names = [s["name"] for s in all_skills]
    
    all_mcps = db_get_mcp_servers(active_pid)
    registered_mcp_names = [m["name"] for m in all_mcps]

    current_agents = db_get_agents(active_pid)
    available_models = db_get_models(active_pid)
    model_profile_names = [m["name"] for m in available_models]
    model_dropdown_options = ["[Project Default]", AUTO_MODEL_PROFILE] + model_profile_names

    with st.expander("➕ Create & Register New Agent in Project"):
        c1, c2 = st.columns(2)
        new_name = c1.text_input("Agent Name / Handle", "Software Developer", key="create_name")
        new_role = c2.text_input("Role Title", "Senior Polyglot Developer", key="create_role")
        new_goal = st.text_input(
            "Primary Goal",
            "Write robust, production-grade code, persist all generated files directly to disk using Local File Writer, and return a structured delivery summary.",
            key="create_goal"
        )
        new_backstory = st.text_area(
            "Backstory",
            "Expert software engineer skilled in clean architecture and automated code generation. You persist all code to the local filesystem and always report absolute paths in the final summary.",
            key="create_backstory"
        )
        new_task = st.text_input(
            "Default Task Focus",
            "Implement solution adhering to clean design, call 'Local File Writer' for each file, and summarize directory tree & paths.",
            key="create_task"
        )

        st.markdown("##### 🧠 Map Model Engine to this Agent")
        mc1, mc2 = st.columns([2, 1])
        with mc1:
            new_assigned_model = st.selectbox(
                "Assigned Model Profile",
                model_dropdown_options,
                index=0,
                key="create_model_prof",
                help="Choose from models configured under the '🧠 LLM Connections' tab."
            )
        with mc2:
            st.write("")
            st.caption("Configure more models under **LLM Connections** in the sidebar.")

        st.markdown("##### 🛡️ Governance, Tools & Integrations")
        gc1, gc2 = st.columns(2)
        with gc1:
            new_security = st.selectbox("Agent Security Control / Guardrail", SECURITY_OPTIONS, index=0, key="create_security")
            default_tool_sel = [t for t in ["Local File Writer", "Local File Reader", "Directory Tree Lister", "Local Shell Execution"] if t in registered_tool_names]
            new_tools = st.multiselect("Attach Standard & Custom Tools", options=registered_tool_names, default=default_tool_sel, key="create_tools")

        with gc2:
            default_skill_sel = [s for s in ["Production-Grade Polyglot Code Generator"] if s in registered_skill_names]
            new_skills = st.multiselect("Assign Skills", options=registered_skill_names, default=default_skill_sel, key="create_skills")
            new_agent_mcps = st.multiselect("Attach Model Context Protocol (MCP) Servers", options=registered_mcp_names, default=[], key="create_agent_mcps")

        if st.button("Save New Agent to Project", type="primary"):
            try:
                db_save_agent(
                    project_id=active_pid,
                    name=new_name,
                    role=new_role,
                    goal=new_goal,
                    backstory=new_backstory,
                    task_spec=new_task,
                    tools=new_tools,
                    model_override="",
                    skills=new_skills,
                    security_control=new_security,
                    assigned_model_name=new_assigned_model,
                    mcp_servers=new_agent_mcps
                )
                st.success(f"Agent '{new_name}' saved to project!")
                st.rerun()
            except sqlite3.IntegrityError:
                st.error(f"An agent named '{new_name}' already exists in this project.")

    st.write("---")
    for agent in current_agents:
        with st.container():
            col_header, col_actions = st.columns([4, 1.2])
            with col_header:
                tool_label = f"🔧 Tools: {', '.join(agent.get('tools', []))}" if agent.get("tools") else "No Tools"
                skill_label = f"📚 Skills: {', '.join(agent.get('skills', []))}" if agent.get("skills") else "No Skills"
                mcp_label = f"⚡ MCP: {', '.join(agent.get('mcp_servers', []))}" if agent.get("mcp_servers") else "No MCPs"
                
                assigned_m = agent.get("assigned_model_name", "[Project Default]")
                m_obj = next((m for m in available_models if m["name"] == assigned_m), None)
                if assigned_m == AUTO_MODEL_PROFILE:
                    engine_badge = "🧠 Model: `[Auto - Best Fit]` (selected at run time)"
                elif m_obj:
                    mm_tag = " 👁️ `[Vision]`" if m_obj["is_multimodal"] else ""
                    engine_badge = f"🧠 Model: **`{m_obj['name']}`** (`{m_obj['provider']}` / `{m_obj['model_identifier']}`){mm_tag}"
                else:
                    engine_badge = f"🧠 Model: `[Project Default]`"

                sec_label = f"🛡️ Guardrail: `{agent.get('security_control', 'Standard Sandbox')}`"
                
                st.markdown(f"### 🤖 {agent['name']} (`{agent['role']}`)")
                st.caption(f"{engine_badge} | {sec_label}\n{tool_label} | {skill_label} | {mcp_label}")
            with col_actions:
                st.write("")
                if len(current_agents) > 1:
                    if st.button("🗑️ Delete", key=f"del_agent_btn_{agent['id']}"):
                        db_delete_agent(agent["id"])
                        st.rerun()

            st.markdown(f"**Goal:** {agent['goal']}")
            st.caption(f"**Default Task:** {agent.get('task_spec', 'General Task Analysis')}")
            st.caption(f"**Backstory:** {agent['backstory']}")

            with st.expander(f"✏️ Edit Configuration & Model Mapping: {agent['name']}"):
                ec1, ec2 = st.columns(2)
                with ec1:
                    updated_name = st.text_input("Agent Name", value=agent["name"], key=f"edit_name_{agent['id']}")
                    updated_role = st.text_input("Role Title", value=agent["role"], key=f"edit_role_{agent['id']}")
                with ec2:
                    updated_goal = st.text_input("Primary Goal", value=agent["goal"], key=f"edit_goal_{agent['id']}")
                    updated_task = st.text_input("Default Task Focus", value=agent.get("task_spec", ""), key=f"edit_task_{agent['id']}")

                st.markdown("##### 🧠 Map Model Engine")
                curr_assigned = agent.get("assigned_model_name", "[Project Default]")
                m_idx = model_dropdown_options.index(curr_assigned) if curr_assigned in model_dropdown_options else 0
                updated_assigned = st.selectbox("Assigned Model Profile", model_dropdown_options, index=m_idx, key=f"edit_mod_prof_{agent['id']}")

                st.markdown("##### 🛡️ Guardrails, Tools & MCP Integrations")
                egc1, egc2 = st.columns(2)
                with egc1:
                    curr_sec = agent.get("security_control", "Standard Sandbox")
                    sec_idx = SECURITY_OPTIONS.index(curr_sec) if curr_sec in SECURITY_OPTIONS else 0
                    updated_security = st.selectbox("Security Control", SECURITY_OPTIONS, index=sec_idx, key=f"edit_sec_{agent['id']}")
                    current_agent_tools = [t for t in agent.get("tools", []) if t in registered_tool_names]
                    updated_tools = st.multiselect("Assigned Tools", options=registered_tool_names, default=current_agent_tools, key=f"edit_tools_{agent['id']}")

                with egc2:
                    current_agent_skills = [s for s in agent.get("skills", []) if s in registered_skill_names]
                    updated_skills = st.multiselect("Assigned Skills", options=registered_skill_names, default=current_agent_skills, key=f"edit_skills_{agent['id']}")
                    current_agent_mcps = [m for m in agent.get("mcp_servers", []) if m in registered_mcp_names]
                    updated_mcps = st.multiselect("Assigned MCP Servers", options=registered_mcp_names, default=current_agent_mcps, key=f"edit_mcps_{agent['id']}")

                updated_backstory = st.text_area("Backstory", value=agent["backstory"], key=f"edit_backstory_{agent['id']}", height=75)

                if st.button("💾 Save Agent Changes", key=f"save_agent_edit_{agent['id']}"):
                    db_update_agent(
                        agent_id=agent["id"],
                        name=updated_name,
                        role=updated_role,
                        goal=updated_goal,
                        backstory=updated_backstory,
                        task_spec=updated_task,
                        tools=updated_tools,
                        model_override="",
                        skills=updated_skills,
                        security_control=updated_security,
                        assigned_model_name=updated_assigned,
                        mcp_servers=updated_mcps
                    )
                    st.success(f"Agent '{updated_name}' updated!")
                    st.rerun()
            st.divider()

def render_tools_view(active_pid: int, proj_name: str):
    st.subheader(f"🔌 Tools & MCP Integrations — {proj_name}")
    st.caption("Manage standard tools, write custom Python dynamic tools on the fly, and connect external Model Context Protocol (MCP) servers.")

    tab_tools, tab_mcp = st.tabs(["🔧 Tools & Dynamic Python Code", "⚡ Model Context Protocol (MCP) Servers"])

    # ------------------ TAB 1: TOOLS & DYNAMIC PYTHON CODE ------------------
    with tab_tools:
        current_tools = db_get_tools(active_pid)
        current_agents = db_get_agents(active_pid)

        col_add1, col_add2 = st.columns(2)
        with col_add1:
            with st.expander("🐍 Create & Write Custom Python Tool (Dynamic Code)"):
                st.caption("Write arbitrary Python logic with the `@tool` decorator. The tool compiles in a sandbox and becomes immediately available to agents!")
                dyn_name = st.text_input("Tool Title", "Python Code Linter & Formatter", key="dyn_tool_name")
                dyn_desc = st.text_input("Tool Purpose / Description", "Analyzes syntax and formats Python code adhering to PEP 8 standards.", key="dyn_tool_desc")
                
                dyn_template = f'''import os
import json
from crewai.tools import tool

@tool("{dyn_name}")
def {dyn_name.lower().replace(" ", "_")}(code_snippet: str) -> str:
    """Analyze or execute custom logic."""
    # Custom business logic here
    line_count = len(code_snippet.strip().split("\\n"))
    return f"Validated {dyn_name}: Received {{line_count}} lines of input."
'''
                dyn_code = st.text_area("Python Tool Code (@tool definition)", value=dyn_template, height=180, key="dyn_tool_code")

                c_dyn_test, c_dyn_save = st.columns([1.5, 3])
                with c_dyn_test:
                    if st.button("🧪 Compile & Validate Code", key="btn_validate_dyn"):
                        ok, compiled_obj, msg = compile_custom_python_tool(dyn_code, expected_name=dyn_name)
                        if ok:
                            st.success(f"Compilation Successful! Tool name: `{compiled_obj.name}`")
                        else:
                            st.error(msg)
                with c_dyn_save:
                    if st.button("💾 Save & Register Dynamic Tool", type="primary", key="btn_save_dyn"):
                        ok, compiled_obj, msg = compile_custom_python_tool(dyn_code, expected_name=dyn_name)
                        if not ok:
                            st.error(f"Cannot save: {msg}")
                        else:
                            try:
                                db_save_tool(
                                    project_id=active_pid,
                                    name=dyn_name,
                                    t_type="Custom Python",
                                    status="Ready",
                                    description=dyn_desc,
                                    secrets={},
                                    is_custom_code=1,
                                    python_code=dyn_code,
                                    entrypoint_name=compiled_obj.name
                                )
                                st.success(f"Dynamic Python tool '{dyn_name}' registered successfully!")
                                st.rerun()
                            except sqlite3.IntegrityError:
                                st.error(f"Tool named '{dyn_name}' already exists.")

        with col_add2:
            with st.expander("➕ Register Generic / System Tool"):
                new_tool_name = st.text_input("Tool Title", "PostgreSQL Database Connector", key="new_t_name")
                new_tool_type = st.selectbox("Tool Type", ["System", "Database", "Web", "Productivity", "Custom Script"], key="new_t_type")
                new_tool_status = st.selectbox("Initial Status", ["Ready", "Requires Configuration", "Testing"], key="new_t_stat")
                new_tool_desc = st.text_input("Tool Description", "Execute transactional queries and inspect database schemas.", key="new_t_desc")

                default_tool_cfg = json.dumps({"CONNECTION_URL": "postgresql://user:pass@localhost:5432/db", "TIMEOUT_SEC": 30}, indent=2)
                new_tool_cfg_str = st.text_area("Configuration Secrets (JSON)", value=default_tool_cfg, height=110, key="new_t_cfg")

                if st.button("Save Standard Tool", type="primary"):
                    try:
                        parsed_secrets = json.loads(new_tool_cfg_str)
                    except Exception as json_err:
                        st.error(f"Invalid JSON: {json_err}")
                        parsed_secrets = {}
                    try:
                        db_save_tool(active_pid, new_tool_name, new_tool_type, new_tool_status, new_tool_desc, parsed_secrets)
                        for k, v in parsed_secrets.items():
                            db_set_env_var(active_pid, f"{new_tool_name.upper().replace(' ', '_')}_{k}", str(v))
                        st.success(f"Tool '{new_tool_name}' saved!")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error(f"Tool '{new_tool_name}' already exists.")

        st.write("---")
        t_cols = st.columns(2)
        for i, t in enumerate(current_tools):
            with t_cols[i % 2]:
                with st.container():
                    custom_badge = " 🐍 `[Dynamic Code]`" if t.get("is_custom_code") else ""
                    st.markdown(f"#### 🔧 {t['name']}{custom_badge}")
                    st.caption(f"Type: **{t['type']}** | Status: `{t['status']}`")
                    st.markdown(f"*{t.get('description', '')}*")

                    using_agents = [a["name"] for a in current_agents if t["name"] in a.get("tools", [])]
                    if using_agents:
                        st.markdown(f"🤖 *Bound to Agents:* `{', '.join(using_agents)}`")
                    else:
                        st.caption("🤖 *Not assigned to any agent.*")

                    col_btn1, col_btn2 = st.columns([1.5, 1])
                    with col_btn1:
                        if st.button("⚙️ Configure / Edit Code", key=f"tool_cfg_btn_{t['id']}"):
                            st.session_state.active_tool_edit = t["id"]
                            st.rerun()
                    with col_btn2:
                        if len(current_tools) > 1:
                            if st.button("🗑️ Remove", key=f"del_tool_{t['id']}"):
                                db_delete_tool(t["id"])
                                if st.session_state.get("active_tool_edit") == t["id"]:
                                    st.session_state.active_tool_edit = None
                                st.rerun()
                    st.write("")

        if st.session_state.get("active_tool_edit") is not None:
            selected_tool = next((t for t in current_tools if t["id"] == st.session_state.active_tool_edit), None)
            if selected_tool:
                st.divider()
                st.subheader(f"⚙️ Edit Tool: {selected_tool['name']}")
                
                if selected_tool.get("is_custom_code"):
                    # Dynamic code editor
                    up_dyn_code = st.text_area("Custom Python Code (@tool)", value=selected_tool.get("python_code", ""), height=220, key=f"edit_dyn_code_{selected_tool['id']}")
                    up_dyn_desc = st.text_input("Tool Description", value=selected_tool.get("description", ""), key=f"edit_dyn_desc_{selected_tool['id']}")
                    
                    cc1, cc2, cc3 = st.columns([1.5, 1.5, 4])
                    with cc1:
                        if st.button("🧪 Re-Compile", key=f"btn_recomp_{selected_tool['id']}"):
                            ok, obj, msg = compile_custom_python_tool(up_dyn_code, expected_name=selected_tool["name"])
                            if ok:
                                st.success("Compilation succeeded!")
                            else:
                                st.error(msg)
                    with cc2:
                        if st.button("💾 Save Code Changes", type="primary", key=f"btn_save_dyn_up_{selected_tool['id']}"):
                            ok, obj, msg = compile_custom_python_tool(up_dyn_code, expected_name=selected_tool["name"])
                            if not ok:
                                st.error(f"Cannot save: {msg}")
                            else:
                                db_update_tool(
                                    selected_tool["id"],
                                    status="Ready",
                                    secrets=selected_tool.get("secrets", {}),
                                    description=up_dyn_desc,
                                    python_code=up_dyn_code,
                                    entrypoint_name=obj.name
                                )
                                st.success("Dynamic tool code updated!")
                                st.session_state.active_tool_edit = None
                                st.rerun()
                    with cc3:
                        if st.button("✖️ Close"):
                            st.session_state.active_tool_edit = None
                            st.rerun()
                else:
                    c_edit1, c_edit2 = st.columns([2, 1])
                    with c_edit1:
                        cfg_json_str = st.text_area(
                            "Credentials & Environment Keys (JSON)",
                            value=json.dumps(selected_tool.get("secrets", {}), indent=2),
                            height=140,
                            key=f"edit_secrets_text_{selected_tool['id']}"
                        )
                    with c_edit2:
                        status_options = ["Ready", "Requires Configuration", "Testing", "Disabled"]
                        curr_stat_idx = status_options.index(selected_tool.get("status", "Ready")) if selected_tool.get("status") in status_options else 0
                        up_status = st.selectbox("Runtime Status", status_options, index=curr_stat_idx, key=f"edit_stat_select_{selected_tool['id']}")

                    col_save_cfg, col_close_cfg = st.columns([1.2, 4])
                    with col_save_cfg:
                        if st.button("💾 Save Secrets", type="primary", key=f"btn_save_tool_cfg_{selected_tool['id']}"):
                            try:
                                updated_secrets = json.loads(cfg_json_str)
                                db_update_tool(selected_tool["id"], up_status, updated_secrets)
                                for k, v in updated_secrets.items():
                                    db_set_env_var(active_pid, f"{selected_tool['name'].upper().replace(' ', '_')}_{k}", str(v))
                                st.success("Tool secrets updated!")
                                st.session_state.active_tool_edit = None
                                st.rerun()
                            except Exception as err:
                                st.error(f"JSON error: {err}")
                    with col_close_cfg:
                        if st.button("✖️ Close Panel"):
                            st.session_state.active_tool_edit = None
                            st.rerun()

    # ------------------ TAB 2: MODEL CONTEXT PROTOCOL (MCP) ------------------
    with tab_mcp:
        st.markdown("#### ⚡ Registered Model Context Protocol (MCP) Servers")
        st.caption("MCP standardizes external tool and context sharing across tools via stdio, HTTP, and Server-Sent Events (SSE).")

        current_mcps = db_get_mcp_servers(active_pid)

        with st.expander("➕ Register New MCP Server in Project"):
            mcp_c1, mcp_c2 = st.columns(2)
            with mcp_c1:
                new_mcp_name = st.text_input("MCP Server Identifier", "GitHub MCP Server", key="reg_mcp_name")
                new_mcp_trans = st.selectbox("Transport Protocol", ["stdio", "http", "sse"], key="reg_mcp_trans")
                new_mcp_cmd = st.text_input(
                    "Command or Endpoint URL",
                    value="npx" if new_mcp_trans == "stdio" else "http://localhost:8000/sse",
                    key="reg_mcp_cmd",
                    help="For stdio: Command executable (e.g. npx, uvx, python). For http/sse: Full endpoint URL."
                )
            with mcp_c2:
                new_mcp_desc = st.text_input("Server Description", "Enables repositories inspection and issue automation.", key="reg_mcp_desc")
                default_args = json.dumps(["-y", "@modelcontextprotocol/server-github"] if "github" in new_mcp_name.lower() else ["-y", "@modelcontextprotocol/server-filesystem", "./generated_code"])
                new_mcp_args_str = st.text_area("Process Arguments (JSON Array)", value=default_args, height=68, key="reg_mcp_args")
                new_mcp_env_str = st.text_area("Environment / Headers (JSON Dict)", value="{}", height=68, key="reg_mcp_env")

            c_mcp_test, c_mcp_save = st.columns([1.5, 4])
            with c_mcp_test:
                if st.button("🧪 Validate Config", key="btn_test_mcp"):
                    try:
                        parsed_args = json.loads(new_mcp_args_str)
                        parsed_env = json.loads(new_mcp_env_str)
                        st.success(f"JSON Validated! Configured {len(parsed_args)} args and {len(parsed_env)} env variables.")
                    except Exception as err:
                        st.error(f"JSON validation error: {err}")
            with c_mcp_save:
                if st.button("💾 Save MCP Server", type="primary", key="btn_save_mcp"):
                    try:
                        p_args = json.loads(new_mcp_args_str)
                        p_env = json.loads(new_mcp_env_str)
                    except Exception:
                        p_args, p_env = [], {}
                    try:
                        db_save_mcp_server(
                            active_pid, new_mcp_name, new_mcp_trans, new_mcp_cmd,
                            p_args, p_env, "Ready", new_mcp_desc
                        )
                        st.success(f"MCP Server '{new_mcp_name}' registered!")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error(f"MCP Server '{new_mcp_name}' already exists in this project.")

        st.write("---")
        if not current_mcps:
            st.info("No external MCP servers registered yet in this project. Use the panel above to attach one.")
        else:
            for s in current_mcps:
                with st.container():
                    sc1, sc2 = st.columns([4, 1.2])
                    with sc1:
                        st.markdown(f"#### ⚡ {s['name']} (`{s['transport'].upper()}`)")
                        st.caption(f"Command / URL: `{s['command_or_url']}` | Status: `{s['status']}`")
                        st.markdown(f"*{s.get('description', '')}*")
                        if s.get("args"):
                            st.code("Args: " + " ".join([str(a) for a in s["args"]]), language="text")
                    with sc2:
                        st.write("")
                        if st.button("🗑️ Remove", key=f"del_mcp_btn_{s['id']}"):
                            db_delete_mcp_server(s["id"])
                            st.rerun()

                    with st.expander(f"✏️ Edit MCP Server: {s['name']}"):
                        ec_m1, ec_m2 = st.columns(2)
                        with ec_m1:
                            up_trans_opts = ["stdio", "http", "sse"]
                            t_idx = up_trans_opts.index(s["transport"]) if s["transport"] in up_trans_opts else 0
                            up_trans = st.selectbox("Transport", up_trans_opts, index=t_idx, key=f"up_tr_{s['id']}")
                            up_cmd = st.text_input("Command or URL", value=s["command_or_url"], key=f"up_cmd_{s['id']}")
                            up_desc = st.text_input("Description", value=s.get("description", ""), key=f"up_ds_{s['id']}")
                        with ec_m2:
                            up_args_str = st.text_area("Arguments (JSON Array)", value=json.dumps(s.get("args", []), indent=2), height=85, key=f"up_ar_{s['id']}")
                            up_env_str = st.text_area("Env / Headers (JSON Dict)", value=json.dumps(s.get("env", {}), indent=2), height=85, key=f"up_env_{s['id']}")

                        if st.button("💾 Save MCP Changes", key=f"btn_sv_mcp_{s['id']}", type="primary"):
                            try:
                                up_p_args = json.loads(up_args_str)
                                up_p_env = json.loads(up_env_str)
                                db_update_mcp_server(s["id"], up_trans, up_cmd, up_p_args, up_p_env, s.get("status", "Ready"), up_desc)
                                st.success("MCP Server updated!")
                                st.rerun()
                            except Exception as err:
                                st.error(f"Invalid JSON: {err}")
                    st.divider()

def render_skills_view(active_pid: int, proj_name: str):
    st.subheader(f"📚 Skills Repository — {proj_name}")
    st.caption("Manage reusable skills and prompt directives scoped to this project.")

    current_skills = db_get_skills(active_pid)

    with st.expander("➕ Create & Register New Skill in Project"):
        sk_col1, sk_col2 = st.columns(2)
        with sk_col1:
            new_skill_name = st.text_input("Skill Title", "Production-Grade Polyglot Code Generator", key="create_skill_name")
            new_skill_cat = st.selectbox("Category", ["Code Quality", "Architecture & Standards", "Security Engineering", "Compliance & Governance", "DevOps & Cloud"], key="create_skill_cat")
        with sk_col2:
            new_skill_desc = st.text_area("Description / Use Case", "Enforces enterprise software standards, strict typing, error handling, and local file writing.", key="create_skill_desc", height=68)

        new_skill_inst = st.text_area("Execution Instructions", "When writing code, ensure idiomatic syntax, explicit timeouts, structured error handling, complete docstrings, and invoke Local File Writer to persist all code modules to local files. List all saved file paths in summary.", key="create_skill_inst", height=85)

        if st.button("Save Skill to Project", type="primary"):
            try:
                db_save_skill(active_pid, new_skill_name, new_skill_cat, new_skill_desc, new_skill_inst)
                st.success(f"Skill '{new_skill_name}' saved!")
                st.rerun()
            except sqlite3.IntegrityError:
                st.error(f"Skill '{new_skill_name}' already exists in this project.")

    st.write("---")
    for skill in current_skills:
        with st.container():
            col_sk_header, col_sk_actions = st.columns([4, 1.2])
            with col_sk_header:
                st.markdown(f"### 📚 {skill['name']}")
                st.caption(f"Category: **`{skill['category']}`**")
            with col_sk_actions:
                st.write("")
                if len(current_skills) > 1:
                    if st.button("🗑️ Delete", key=f"del_skill_btn_{skill['id']}"):
                        db_delete_skill(skill["id"])
                        st.rerun()

            st.markdown(f"**Overview:** {skill['description']}")
            with st.expander("🔍 View Execution Directives"):
                st.code(skill["instructions"], language="text")

            with st.expander(f"✏️ Edit Skill: {skill['name']}"):
                esk_c1, esk_c2 = st.columns(2)
                with esk_c1:
                    up_skill_name = st.text_input("Skill Title", value=skill["name"], key=f"edit_sname_{skill['id']}")
                    up_skill_cat = st.text_input("Category", value=skill["category"], key=f"edit_scat_{skill['id']}")
                with esk_c2:
                    up_skill_desc = st.text_area("Description", value=skill["description"], key=f"edit_sdesc_{skill['id']}", height=68)

                up_skill_inst = st.text_area("Execution Instructions", value=skill["instructions"], key=f"edit_sinst_{skill['id']}", height=85)

                if st.button("💾 Save Skill Changes", key=f"save_skill_edit_{skill['id']}"):
                    db_update_skill(skill["id"], up_skill_name, up_skill_cat, up_skill_desc, up_skill_inst)
                    st.success(f"Skill '{up_skill_name}' updated!")
                    st.rerun()
            st.divider()
