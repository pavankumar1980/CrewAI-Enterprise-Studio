import os
import json
import shutil
import urllib.request
import subprocess
import re
import streamlit as st
from config import get_project_storage_dir
from database import (
    db_get_traces, db_get_setting, db_set_setting,
    db_get_env_vars, db_set_env_var, db_delete_env_var, db_get_tools,
    db_get_models, db_save_model, db_update_model, db_delete_model,
    db_set_default_model
)
from llm_factory import create_llm_instance
from export_utils import generate_markdown_trace, generate_pdf_bytes

PROVIDER_LIST = [
    "Ollama (Local Default)",
    "OpenAI",
        "NVIDIA",
    "Anthropic",
    "Groq",
    "Google Gemini",
        "Mistral",
    "Custom / OpenAI-Compatible"
]

@st.cache_data(ttl=3600)
def get_machine_specs():
    ram_gb = 0
    vram_gb = 0
    try:
        import psutil
        ram_gb = psutil.virtual_memory().total / (1024**3)
    except ImportError:
        pass
    
    try:
        creationflags = 0
        if os.name == 'nt':
            creationflags = 0x08000000  # CREATE_NO_WINDOW
        res = subprocess.run(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'], capture_output=True, text=True, creationflags=creationflags)
        if res.returncode == 0:
            vram_mb = sum(int(x.strip()) for x in res.stdout.strip().split('\n') if x.strip().isdigit())
            vram_gb = vram_mb / 1024
    except Exception:
        pass
    return ram_gb, vram_gb

def eval_model_compatibility(model_id: str, provider: str):
    if not model_id:
        return ""
    if "ollama" not in provider.lower() and "local" not in provider.lower():
        return "<span style='color:#38BDF8;'>☁️ Cloud Model (No local hardware limits)</span>"
    
    ram_gb, vram_gb = get_machine_specs()
    if ram_gb == 0:
        return "<span style='color:#94A3B8;'>ℹ️ Cannot detect system RAM.</span>"
        
    match = re.search(r'(\d+(?:\.\d+)?)\s*b', model_id.lower())
    if match:
        params = float(match.group(1))
    elif 'llama3.2' in model_id.lower() and 'vision' not in model_id.lower():
        params = 3.2
    else:
        return "<span style='color:#94A3B8;'>ℹ️ Unknown local model size.</span>"
        
    # Rough estimation: params * 0.7 GB (for 4-bit quant) + 1.5 GB overhead
    req_mem = params * 0.7 + 1.5
    total_mem = ram_gb + vram_gb
    
    hw_str = f"Your HW: {ram_gb:.1f}GB RAM"
    if vram_gb > 0:
        hw_str += f", {vram_gb:.1f}GB VRAM"
        
    if total_mem >= req_mem * 1.3:
        return f"<span style='color:#10B981;'>✅ <b>Compatible</b> (~{req_mem:.1f}GB required | {hw_str})</span>"
    elif total_mem >= req_mem:
        return f"<span style='color:#F59E0B;'>⚠️ <b>Borderline</b> (~{req_mem:.1f}GB required | {hw_str})</span>"
    else:
        return f"<span style='color:#F43F5E;'>❌ <b>Likely Incompatible/Slow</b> (~{req_mem:.1f}GB required | {hw_str})</span>"

def render_traces_view(active_pid: int, proj_name: str):
    st.subheader(f"📊 Execution Traces — {proj_name}")
    st.caption("Monitor and export execution history scoped to this project.")

    traces_list = db_get_traces(active_pid)
    if not traces_list:
        st.info("No execution traces recorded for this project yet. Run a crew from Crew Studio.")
        return

    st.write(f"**Total Executions in Project:** {len(traces_list)}")
    for idx, trace in enumerate(traces_list):
        trace_id = trace.get("timestamp", "").replace(":", "-").replace(" ", "_")
        safe_crew_title = trace.get("crew", "Crew_Report").replace(" ", "_")

        with st.expander(f"⚡ {trace['crew']} — {trace['timestamp']} (Duration: {trace['duration']})", expanded=(idx == 0)):
            col_exp1, col_exp2, _ = st.columns([1.5, 1.5, 4])
            with col_exp1:
                md_payload = generate_markdown_trace(
                    trace["crew"],
                    trace["timestamp"],
                    trace["duration"],
                    trace["result"],
                    trace.get("tasks", []),
                )
                st.download_button(
                    label="📥 Export Markdown (.md)",
                    data=md_payload,
                    file_name=f"{safe_crew_title}_{trace_id}.md",
                    mime="text/markdown",
                    key=f"btn_md_{trace['id']}",
                    use_container_width=True
                )
            with col_exp2:
                try:
                    pdf_data = generate_pdf_bytes(trace["crew"], trace["timestamp"], trace["result"], trace.get("tasks", []))
                    st.download_button(
                        label="📑 Export PDF (.pdf)",
                        data=pdf_data,
                        file_name=f"{safe_crew_title}_{trace_id}.pdf",
                        mime="application/pdf",
                        key=f"btn_pdf_{trace['id']}",
                        use_container_width=True
                    )
                except Exception as err:
                    st.caption(f"PDF error: {err}")

            st.divider()
            st.markdown("### Final Synthesized Deliverable")
            st.markdown(trace["result"])

            if trace.get("tasks"):
                st.divider()
                st.markdown("### Per-Agent Task Breakdown")
                for step in trace["tasks"]:
                    st.markdown(f"**🤖 Agent:** `{step['agent']}`")
                    st.caption(f"**Task Objective:** {step['task_desc']}")
                    st.markdown(step["output"])
                    st.divider()

def render_llm_view(active_pid: int, proj_name: str):
    st.subheader(f"🧠 Models Catalog & LLM Connections — {proj_name}")
    st.caption("Manage your inventory of configured LLM models, test provider connectivity, and auto-detect local Ollama models.")

    current_models = db_get_models(active_pid)

    col_top1, col_top2 = st.columns([2, 1])
    with col_top1:
        st.markdown(f"#### 📚 Configured Model Profiles ({len(current_models)})")
    with col_top2:
        if st.button("🔍 Scan & Import Local Ollama Models", use_container_width=True, help="Queries localhost:11434 to auto-detect models already pulled locally."):
            try:
                req = urllib.request.Request("http://localhost:11434/api/tags", headers={"User-Agent": "CrewAI-Studio"})
                with urllib.request.urlopen(req, timeout=4) as response:
                    data = json.loads(response.read().decode())
                    tags = data.get("models", [])
                    added_count = 0
                    for m in tags:
                        tag_name = m.get("name", "")
                        if not any(cm["model_identifier"] == tag_name for cm in current_models):
                            is_mm = "vision" in tag_name.lower()
                            clean_label = f"Ollama {tag_name}"
                            db_save_model(
                                project_id=active_pid,
                                name=clean_label,
                                provider="Ollama (Local Default)",
                                model_identifier=tag_name,
                                base_url="http://localhost:11434",
                                api_key="",
                                temperature="0.7",
                                is_multimodal=is_mm,
                                is_default=False
                            )
                            added_count += 1
                    if added_count > 0:
                        st.success(f"Discovered and registered {added_count} new local Ollama models!")
                        st.rerun()
                    else:
                        st.info("All local Ollama models are already registered in the catalog.")
            except Exception as e:
                st.error(f"Cannot reach Ollama at http://localhost:11434: {e}")

    with st.expander("➕ Register New Model Profile"):
        mc1, mc2 = st.columns(2)
        with mc1:
            new_m_name = st.text_input("Profile Display Name", "Qwen 2.5 Coder 14B", key="new_prof_name")
            new_m_prov = st.selectbox("Provider", PROVIDER_LIST, key="new_prof_prov")
            new_m_id = st.text_input("Model Identifier", "qwen2.5-coder:14b", key="new_prof_id")
            compat_msg = eval_model_compatibility(new_m_id, new_m_prov)
            if compat_msg:
                st.markdown(f"<div style='font-size: 0.8rem; margin-top: -12px; margin-bottom: 10px;'>{compat_msg}</div>", unsafe_allow_html=True)

        with mc2:
            default_burl = "http://localhost:11434" if "Ollama" in new_m_prov else ""
            new_m_burl = st.text_input("Host URL / Endpoint", value=default_burl, key="new_prof_burl")
            new_m_key = st.text_input("API Key (if required)", type="password", key="new_prof_key")
            new_m_temp = st.slider("Temperature", 0.0, 1.0, 0.7, step=0.05, key="new_prof_temp")

        m_sub1, m_sub2 = st.columns(2)
        with m_sub1:
            new_m_multi = st.checkbox("Enable Multimodal / Vision Support", value=False, key="new_prof_multi")
        with m_sub2:
            new_m_def = st.checkbox("Set as Project Default Worker Model", value=False, key="new_prof_def")

        c_test_n, c_save_n = st.columns([1.5, 4])
        with c_test_n:
            if st.button("🧪 Test Model", key="test_new_btn"):
                try:
                    create_llm_instance(new_m_prov, new_m_id, new_m_burl, new_m_key, new_m_temp)
                    st.success("Configuration validated successfully!")
                except Exception as err:
                    st.error(f"Test failed: {err}")
        with c_save_n:
            if st.button("💾 Save Model to Catalog", type="primary", key="save_new_btn"):
                if not new_m_name.strip() or not new_m_id.strip():
                    st.warning("Display name and Model Identifier are required.")
                else:
                    db_save_model(
                        active_pid, new_m_name, new_m_prov, new_m_id,
                        new_m_burl, new_m_key, str(new_m_temp),
                        new_m_multi, new_m_def
                    )
                    st.success(f"Model '{new_m_name}' added to project catalog!")
                    st.rerun()

    st.write("---")

    for m in current_models:
        with st.container():
            rc1, rc2, rc3 = st.columns([4, 2, 2])
            with rc1:
                def_badge = " ⭐ **[PROJECT DEFAULT]**" if m["is_default"] else ""
                mm_badge = " 👁️ `[Multimodal Vision]`" if m["is_multimodal"] else ""
                st.markdown(f"#### 🧠 {m['name']}{def_badge}{mm_badge}")
                st.caption(f"Provider: **`{m['provider']}`** | Model ID: **`{m['model_identifier']}`** | Temp: `{m['temperature']}`")
                if m["base_url"]:
                    st.caption(f"Host: `{m['base_url']}`")
            with rc2:
                st.write("")
                if not m["is_default"]:
                    if st.button("⭐ Make Default", key=f"set_def_{m['id']}", use_container_width=True):
                        db_set_default_model(active_pid, m["id"])
                        st.success(f"'{m['name']}' set as project default model!")
                        st.rerun()
                else:
                    st.button("✅ Active Default", key=f"def_act_{m['id']}", disabled=True, use_container_width=True)
            with rc3:
                st.write("")
                col_m_t, col_m_d = st.columns(2)
                with col_m_t:
                    if st.button("🧪 Test", key=f"tst_m_{m['id']}", use_container_width=True):
                        try:
                            create_llm_instance(m["provider"], m["model_identifier"], m["base_url"], m["api_key"], float(m["temperature"]))
                            st.success("Handshake verified!")
                        except Exception as e:
                            st.error(f"Error: {e}")
                with col_m_d:
                    if len(current_models) > 1 and not m["is_default"]:
                        if st.button("🗑️ Del", key=f"del_m_{m['id']}", use_container_width=True):
                            db_delete_model(m["id"])
                            st.rerun()

            with st.expander(f"✏️ Edit Profile: {m['name']}"):
                ec1, ec2 = st.columns(2)
                with ec1:
                    ed_name = st.text_input("Profile Display Name", value=m["name"], key=f"ed_nm_{m['id']}")
                    p_idx = PROVIDER_LIST.index(m["provider"]) if m["provider"] in PROVIDER_LIST else 0
                    ed_prov = st.selectbox("Provider", PROVIDER_LIST, index=p_idx, key=f"ed_pr_{m['id']}")
                    ed_mid = st.text_input("Model Identifier", value=m["model_identifier"], key=f"ed_mid_{m['id']}")
                    
                    compat_msg = eval_model_compatibility(ed_mid, ed_prov)
                    if compat_msg:
                        st.markdown(f"<div style='font-size: 0.8rem; margin-top: -12px; margin-bottom: 10px;'>{compat_msg}</div>", unsafe_allow_html=True)
                        
                with ec2:
                    ed_burl = st.text_input("Host URL / Endpoint", value=m["base_url"], key=f"ed_bu_{m['id']}")
                    ed_key = st.text_input("API Key", value=m["api_key"], type="password", key=f"ed_ky_{m['id']}")
                    try:
                        t_val = float(m["temperature"])
                    except ValueError:
                        t_val = 0.7
                    ed_temp = st.slider("Temperature", 0.0, 1.0, t_val, step=0.05, key=f"ed_tp_{m['id']}")

                ed_sub1, ed_sub2 = st.columns(2)
                with ed_sub1:
                    ed_multi = st.checkbox("Enable Multimodal / Vision Support", value=m["is_multimodal"], key=f"ed_mm_{m['id']}")
                with ed_sub2:
                    ed_def = st.checkbox("Set as Project Default", value=m["is_default"], key=f"ed_df_{m['id']}")

                if st.button("💾 Save Profile Changes", key=f"btn_sv_m_{m['id']}", type="primary"):
                    db_update_model(
                        m["id"], active_pid, ed_name, ed_prov, ed_mid,
                        ed_burl, ed_key, str(ed_temp), ed_multi, ed_def
                    )
                    st.success(f"Profile '{ed_name}' updated!")
                    st.rerun()

            st.divider()

    st.markdown("### 👑 Hierarchical Manager Engine (Optional Override)")
    st.caption("Designate a specific manager engine when running Crews in 'Hierarchical Orchestration' mode.")
    model_choices = ["[Same as Worker / Selected Model]"] + [m["name"] for m in current_models]
    saved_m_name = db_get_setting(active_pid, "manager_model_profile", model_choices[0])
    m_choice_idx = model_choices.index(saved_m_name) if saved_m_name in model_choices else 0
    selected_m_profile = st.selectbox("Manager LLM Profile", model_choices, index=m_choice_idx)

    st.markdown("### 🧠 Vector Embeddings Engine (ChromaDB Memory)")
    st.caption("Embedding settings are independent of the worker and manager LLM. Use a provider identifier supported by CrewAI's embedding integration.")
    ec1, ec2 = st.columns(2)
    with ec1:
        saved_embed_prov = db_get_setting(active_pid, "embed_provider", "ollama")
        up_embed_prov = st.text_input(
            "Embedding Provider",
            value=saved_embed_prov,
            help="Examples: ollama, openai, or another provider identifier supported by CrewAI."
        )
        saved_embed_mod = db_get_setting(active_pid, "embed_model", "nomic-embed-text")
        up_embed_mod = st.text_input("Embedding Model", value=saved_embed_mod)
    with ec2:
        up_embed_url = st.text_input(
            "Embedding Base URL (Optional)",
            value=db_get_setting(active_pid, "embed_base_url", ""),
            help="For example, the Ollama server URL or an OpenAI-compatible API base URL."
        )
        up_embed_key = st.text_input(
            "Embedding API Key (Optional)",
            value=db_get_setting(active_pid, "embed_api_key", ""),
            type="password"
        )
    saved_embed_config = db_get_setting(active_pid, "embed_config_json", "{}")
    up_embed_config = st.text_area(
        "Additional provider configuration (JSON object)",
        value=saved_embed_config,
        help="Optional provider-specific CrewAI embedder config. Values here override the model, API key, or base URL fields above when duplicated."
    )

    if st.button("💾 Save Manager & Embedding Settings", type="primary"):
        try:
            parsed_embed_config = json.loads(up_embed_config or "{}")
            if not isinstance(parsed_embed_config, dict):
                raise ValueError("Embedding provider configuration must be a JSON object.")
        except (json.JSONDecodeError, ValueError) as exc:
            st.error(f"Invalid embedding provider configuration: {exc}")
        else:
            db_set_setting(active_pid, "manager_model_profile", selected_m_profile)
            db_set_setting(active_pid, "embed_provider", up_embed_prov.strip())
            db_set_setting(active_pid, "embed_model", up_embed_mod.strip())
            db_set_setting(active_pid, "embed_base_url", up_embed_url.strip())
            db_set_setting(active_pid, "embed_api_key", up_embed_key.strip())
            db_set_setting(active_pid, "embed_config_json", json.dumps(parsed_embed_config))
            st.success("Global manager & embedding settings updated!")
            st.rerun()

def render_env_view(active_pid: int, proj_name: str):
    st.subheader(f"🔑 Environment Variables — {proj_name}")
    st.caption("Edit project-scoped environment variables and secrets in place.")

    current_env_db = db_get_env_vars(active_pid)
    for t in db_get_tools(active_pid):
        for k, v in t.get("secrets", {}).items():
            comp_k = f"{t['name'].upper().replace(' ', '_')}_{k}"
            if comp_k not in current_env_db:
                db_set_env_var(active_pid, comp_k, str(v))
                current_env_db[comp_k] = str(v)

    with st.expander("➕ Add New Project Environment Variable"):
        ac1, ac2, ac3 = st.columns([2, 3, 1])
        with ac1:
            new_env_k = st.text_input("Key (e.g. MODAL_API_KEY)", key="add_env_key")
        with ac2:
            new_env_v = st.text_input("Value", key="add_env_val")
        with ac3:
            st.write("")
            st.write("")
            if st.button("➕ Add", type="primary", use_container_width=True):
                if new_env_k.strip():
                    db_set_env_var(active_pid, new_env_k, new_env_v)
                    st.rerun()

    st.write("---")
    for env_key, env_val in sorted(current_env_db.items()):
        row_c1, row_c2, row_c3, row_c4 = st.columns([2.5, 4, 1, 1])
        with row_c1:
            st.text_input("Key", value=env_key, disabled=True, key=f"k_{active_pid}_{env_key}", label_visibility="collapsed")
        with row_c2:
            is_secret = any(s in env_key.upper() for s in ["KEY", "SECRET", "PASSWORD", "TOKEN", "AUTH"])
            val_input = st.text_input("Value", value=env_val, type="password" if is_secret else "default", key=f"v_{active_pid}_{env_key}", label_visibility="collapsed")
        with row_c3:
            if st.button("💾 Save", key=f"sv_{active_pid}_{env_key}", use_container_width=True):
                db_set_env_var(active_pid, env_key, val_input)
                st.success(f"Saved {env_key}")
                st.rerun()
        with row_c4:
            if st.button("🗑️ Del", key=f"dl_{active_pid}_{env_key}", use_container_width=True):
                db_delete_env_var(active_pid, env_key)
                st.rerun()

    st.divider()
    with st.expander("🛠️ Bulk JSON View / Import"):
        raw_json_str = st.text_area("JSON Format", value=json.dumps(current_env_db, indent=2), height=220)
        if st.button("💾 Bulk Save JSON"):
            try:
                for pk, pv in json.loads(raw_json_str).items():
                    db_set_env_var(active_pid, pk, pv)
                st.success("Updated!")
                st.rerun()
            except Exception as e:
                st.error(f"Invalid JSON: {e}")

def render_control_plane_view(active_pid: int, proj_name: str):
    st.subheader(f"🎛️ Agent Control Plane — {proj_name}")
    st.caption("Govern execution ceilings and isolated ChromaDB memory for this project.")

    current_mem = db_get_setting(active_pid, "enable_memory", "false") == "true"
    current_rpm = int(db_get_setting(active_pid, "max_rpm", "30"))
    proj_storage_dir = get_project_storage_dir(active_pid)

    col_cp1, col_cp2 = st.columns(2)
    with col_cp1:
        st.markdown("#### Governance Settings")
        up_mem = st.checkbox("Enable Isolated Project Vector Memory (ChromaDB)", value=current_mem)
        up_rpm = st.slider("Max Requests Per Minute (RPM)", 5, 120, current_rpm)

        if st.button("💾 Save Governance to Project", type="primary"):
            db_set_setting(active_pid, "enable_memory", "true" if up_mem else "false")
            db_set_setting(active_pid, "max_rpm", str(up_rpm))
            st.success("Governance settings saved!")
            st.rerun()

    with col_cp2:
        st.markdown("#### Isolated Vector Memory Status")
        st.success(f"Project Storage Path:\n`{proj_storage_dir}`")
        if st.button("🗑️ Purge This Project's Vector Memory"):
            if os.path.exists(proj_storage_dir):
                shutil.rmtree(proj_storage_dir)
                os.makedirs(proj_storage_dir, exist_ok=True)
                st.warning("Project ChromaDB store cleared.")
                st.rerun()
