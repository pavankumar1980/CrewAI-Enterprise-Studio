import sys
import threading
import time
import warnings
import streamlit as st

warnings.filterwarnings("ignore", category=DeprecationWarning, module="pydantic")
warnings.filterwarnings("ignore", category=ResourceWarning)

if "is_executing" not in st.session_state:
    st.session_state.is_executing = False
if "log_file_path" not in st.session_state:
    st.session_state.log_file_path = "execution_logs.txt"

from config import init_platform_env
from database import init_db
from ui.sidebar import render_sidebar
from ui.views_home import render_home_view
from ui.views_studio import render_studio_view
from ui.views_catalogs import render_agents_view, render_tools_view, render_skills_view
from ui.views_operations import (
    render_traces_view, render_llm_view,
    render_env_view, render_control_plane_view
)

st.set_page_config(
    page_title="CrewAI Multi-Project Enterprise Studio",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

init_platform_env()
init_db()

active_pid, active_proj, nav = render_sidebar()

if nav == "🗂️ Projects & Automations Hub":
    render_home_view(active_pid)
elif nav == "🛠️ Crew Studio":
    render_studio_view(active_pid, active_proj)
elif nav == "🤖 Agents Repository":
    render_agents_view(active_pid, active_proj["name"])
elif nav == "🔌 Tools & MCP Integrations":
    render_tools_view(active_pid, active_proj["name"])
elif nav == "📚 Skills Repository":
    render_skills_view(active_pid, active_proj["name"])
elif nav == "📊 Traces":
    render_traces_view(active_pid, active_proj["name"])
elif nav == "🧠 LLM Connections":
    render_llm_view(active_pid, active_proj["name"])
elif nav == "🔑 Environment Variables":
    render_env_view(active_pid, active_proj["name"])
elif nav == "🎛️ Agent Control Plane":
    render_control_plane_view(active_pid, active_proj["name"])
