import os
import streamlit as st
from database import db_get_projects, db_get_tools, db_get_env_vars, db_get_agents, db_get_models
from export_utils import generate_project_export_zip, package_source_code_zip
from ui.theme import apply_enterprise_theme

def render_sidebar():
    projects = db_get_projects()
    if "active_project_id" not in st.session_state or not any(p["id"] == st.session_state.active_project_id for p in projects):
        st.session_state.active_project_id = projects[0]["id"]

    if "ui_theme_mode" not in st.session_state:
        st.session_state.ui_theme_mode = "🖥️ System Default"

    with st.sidebar:
        st.markdown("### ⚡ **CrewAI Enterprise Studio**")
        st.caption("v3.0 • Multi-Project • 8 Orchestration Topologies")

        theme_options = ["🖥️ System Default", "🌙 Enterprise Dark", "☀️ Executive Light"]
        t_idx = theme_options.index(st.session_state.ui_theme_mode) if st.session_state.ui_theme_mode in theme_options else 0
        chosen_theme = st.selectbox(
            "🎨 Appearance / Theme",
            options=theme_options,
            index=t_idx
        )
        if chosen_theme != st.session_state.ui_theme_mode:
            st.session_state.ui_theme_mode = chosen_theme
            st.rerun()

        apply_enterprise_theme(st.session_state.ui_theme_mode)

        st.divider()
        st.markdown("📁 **ACTIVE PROJECT WORKSPACE**")
        proj_map = {p["id"]: f"{p['name']} (ID: {p['id']})" for p in projects}
        proj_ids = list(proj_map.keys())
        curr_idx = proj_ids.index(st.session_state.active_project_id) if st.session_state.active_project_id in proj_ids else 0

        selected_pid = st.selectbox(
            "Select Active Project",
            options=proj_ids,
            format_func=lambda x: proj_map[x],
            index=curr_idx,
            label_visibility="collapsed"
        )

        if selected_pid != st.session_state.active_project_id:
            st.session_state.active_project_id = selected_pid
            st.session_state.active_tool_edit = None
            st.session_state.pending_hitl_state = None
            st.rerun()

        active_proj = next(p for p in projects if p["id"] == st.session_state.active_project_id)

        for k, v in db_get_env_vars(selected_pid).items():
            os.environ[k] = str(v)
        for t in db_get_tools(selected_pid):
            for k, v in t["secrets"].items():
                os.environ[f"{t['name'].upper().replace(' ', '_')}_{k}"] = str(v)

        ag_count = len(db_get_agents(selected_pid))
        mod_count = len(db_get_models(selected_pid))
        st.caption(f"🤖 **{ag_count}** Agents | 🧠 **{mod_count}** Models Configured")

        zip_bytes = generate_project_export_zip(selected_pid)
        safe_p_name = active_proj["name"].replace(" ", "_")
        st.download_button(
            label="📦 Export Project Bundle (.zip)",
            data=zip_bytes,
            file_name=f"{safe_p_name}_export.zip",
            mime="application/zip",
            use_container_width=True
        )

        st.divider()
        st.markdown("**WORKSPACE NAVIGATION**")
        nav = st.radio(
            "Navigation",
            [
                "🗂️ Projects & Automations Hub",
                "🛠️ Crew Studio",
                "🤖 Agents Repository",
                "🔌 Tools & MCP Integrations",
                "📚 Skills Repository",
                "📊 Traces",
                "🧠 LLM Connections",
                "🔑 Environment Variables",
                "🎛️ Agent Control Plane"
            ],
            label_visibility="collapsed"
        )

        st.divider()
        st.download_button(
            label="💻 Download Studio Source (.zip)",
            data=package_source_code_zip(),
            file_name="crewai_enterprise_studio.zip",
            mime="application/zip",
            use_container_width=True,
            help="Download all modular Python files for this studio as a single ZIP archive."
        )

    return selected_pid, active_proj, nav
