import streamlit as st
from database import db_get_setting, db_update_setting

def render_env_view(active_pid: int, proj_name: str):
    st.subheader(f"🔑 Environment Variables & Advanced Overrides: {proj_name}")
    st.markdown("Override the global default worker model specifically for the Manager Agent during Hierarchical Orchestration.")

    providers = [
        "Ollama (Local Default)",
        "OpenAI",
        "NVIDIA",
        "Anthropic",
        "Groq",
        "Google Gemini",
                "Mistral",
        "Custom / OpenAI-Compatible",
        "Same as Worker Provider"
    ]

    current_prov = db_get_setting(active_pid, "manager_provider", "Same as Worker Provider")
    idx = providers.index(current_prov) if current_prov in providers else 8

    st.markdown("### 👑 Hierarchical Manager Engine (Optional Override)")
    
    with st.form("manager_override_form"):
        mgr_provider = st.selectbox("Manager LLM Provider", providers, index=idx)
        mgr_model = st.text_input("Manager Model Identifier", value=db_get_setting(active_pid, "manager_model", ""))
        mgr_base_url = st.text_input("Manager Base URL (Optional)", value=db_get_setting(active_pid, "manager_base_url", ""))
        mgr_api_key = st.text_input("Manager API Key", type="password", value=db_get_setting(active_pid, "manager_api_key", ""))
        
        submitted = st.form_submit_button("💾 Save Manager Settings")
        
        if submitted:
            db_update_setting(active_pid, "manager_provider", mgr_provider)
            db_update_setting(active_pid, "manager_model", mgr_model)
            db_update_setting(active_pid, "manager_base_url", mgr_base_url)
            db_update_setting(active_pid, "manager_api_key", mgr_api_key)
            st.success("Manager LLM Override settings securely saved to the database.")
            st.toast("Manager settings updated!")
