import json
import sqlite3
import streamlit as st
from database import (
    db_get_projects, create_new_project, db_update_project_meta,
    db_delete_project, db_get_agents, db_get_tools, db_get_skills,
    db_get_traces, db_get_models
)
from export_utils import generate_project_export_zip, import_project_from_dict

def render_home_view(active_pid: int):
    st.subheader("🗂️ Enterprise Projects & Automations Hub")
    st.caption("Create isolated multi-agent workspaces, manage heterogeneous model catalogs, and export/import portable blueprints.")

    all_projects = db_get_projects()
    total_agents = sum(len(db_get_agents(p["id"])) for p in all_projects)
    total_tools = sum(len(db_get_tools(p["id"])) for p in all_projects)
    total_traces = sum(len(db_get_traces(p["id"])) for p in all_projects)

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("📁 Active Workspaces", len(all_projects))
    k2.metric("🤖 Total Registered Agents", total_agents)
    k3.metric("🔧 Tools & Dynamic Scripts", total_tools)
    k4.metric("📊 Recorded Execution Traces", total_traces)

    st.write("")
    col_act1, col_act2 = st.columns(2)
    with col_act1:
        with st.expander("➕ Create New Project Workspace"):
            new_p_name = st.text_input("Project Name", "Zero-Trust API Gateway Audit", key="new_proj_name")
            new_p_desc = st.text_area("Project Description", "Security engineering and STRIDE threat modeling workspace for external gateways.", height=68, key="new_proj_desc")
            new_p_crew = st.text_input("Default Crew Title", "Gateway Security Audit Crew", key="new_proj_crew")
            new_p_goal = st.text_area("Initial Mission Objective", "Audit ingress/egress API boundaries for token replay and rate-limit bypass.", height=68, key="new_proj_goal")

            if st.button("🚀 Create & Switch to Project", type="primary", use_container_width=True):
                if not new_p_name.strip():
                    st.warning("Project name cannot be empty.")
                else:
                    try:
                        created_id = create_new_project(new_p_name, new_p_desc, new_p_crew, new_p_goal)
                        st.session_state.active_project_id = created_id
                        st.success(f"Project '{new_p_name}' created!")
                        st.rerun()
                    except sqlite3.IntegrityError:
                        st.error(f"A project named '{new_p_name}' already exists.")

    with col_act2:
        with st.expander("📥 Import Project Blueprint (.json)"):
            st.caption("Upload a `project_blueprint.json` file from a previously exported project bundle.")
            uploaded_file = st.file_uploader("Upload JSON Blueprint", type=["json"])
            if uploaded_file is not None:
                if st.button("📥 Import & Initialize Workspace", type="primary", use_container_width=True):
                    try:
                        bundle_data = json.load(uploaded_file)
                        imported_pid = import_project_from_dict(bundle_data)
                        st.session_state.active_project_id = imported_pid
                        st.success("Project imported successfully!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Failed to import blueprint: {e}")

    st.divider()
    st.markdown("### All Registered Project Workspaces")

    p_cols = st.columns(2)
    for idx, proj in enumerate(all_projects):
        pid = proj["id"]
        is_active = (pid == active_pid)
        with p_cols[idx % 2]:
            with st.container():
                badge = "🟢 **ACTIVE WORKSPACE**" if is_active else "⚪ *Standby*"
                st.markdown(f"### 📁 {proj['name']}")
                st.caption(f"{badge} • Created: `{proj['created_at']}` • Pattern: `{proj['process_mode'].split('(')[0].strip()}`")
                st.markdown(f"*{proj['description']}*")

                ag_cnt = len(db_get_agents(pid))
                tl_cnt = len(db_get_tools(pid))
                sk_cnt = len(db_get_skills(pid))
                tr_cnt = len(db_get_traces(pid))
                models = db_get_models(pid)
                def_m = next((m for m in models if m["is_default"]), models[0] if models else None)
                mod_str = f"{def_m['name']} ({def_m['model_identifier']})" if def_m else "Local Default"

                st.info(f"🤖 **{ag_cnt}** Agents | 🔧 **{tl_cnt}** Tools | 📚 **{sk_cnt}** Skills | 📊 **{tr_cnt}** Traces\n\n🧠 Default Model: `{mod_str}`")

                b1, b2, b3 = st.columns([1.2, 1.3, 1])
                with b1:
                    if not is_active:
                        if st.button("🔄 Switch Here", key=f"sw_proj_{pid}", type="primary", use_container_width=True):
                            st.session_state.active_project_id = pid
                            st.rerun()
                    else:
                        st.button("✅ Active", key=f"act_dis_{pid}", disabled=True, use_container_width=True)

                with b2:
                    p_zip = generate_project_export_zip(pid)
                    st.download_button(
                        label="📦 Export ZIP",
                        data=p_zip,
                        file_name=f"{proj['name'].replace(' ', '_')}_export.zip",
                        mime="application/zip",
                        key=f"dl_zip_{pid}",
                        use_container_width=True
                    )

                with b3:
                    if len(all_projects) > 1:
                        if st.button("🗑️ Delete", key=f"del_proj_{pid}", use_container_width=True):
                            db_delete_project(pid)
                            if st.session_state.active_project_id == pid:
                                remaining = db_get_projects()
                                st.session_state.active_project_id = remaining[0]["id"]
                            st.rerun()

                with st.expander(f"✏️ Modify Project Details: {proj['name']}"):
                    ed_name = st.text_input("Project Name", value=proj["name"], key=f"ed_pname_{pid}")
                    ed_desc = st.text_area("Description", value=proj["description"], key=f"ed_pdesc_{pid}", height=68)
                    if st.button("💾 Save Project Changes", key=f"sv_proj_{pid}"):
                        try:
                            db_update_project_meta(pid, ed_name, ed_desc)
                            st.success("Project updated!")
                            st.rerun()
                        except sqlite3.IntegrityError:
                            st.error("Project name already exists.")

                st.divider()
