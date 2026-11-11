import os
import datetime
import sys
import streamlit as st
from crewai import Agent, Crew, Process, Task
from config import get_project_storage_dir
from database import (
    db_get_agents, db_get_skills, db_get_setting,
    db_update_project_studio, db_save_trace, db_get_models, db_get_model_by_name
)
from llm_factory import create_llm_instance, build_worker_llm, build_manager_llm
from tools_engine import resolve_tools, resolve_mcp_servers_for_agent
from token_utils import DeepSeekTokenCalculator

def generate_mermaid_sequential(selected_agents, all_agents, configured_models, def_label):
    code = "graph LR\n"
    code += '    Start(("👤 User Input"))\n'
    prev_node = "Start"
    
    for i, ag_name in enumerate(selected_agents):
        ag_info = next((a for a in all_agents if a["name"] == ag_name), None)
        t_list = ag_info.get("tools", []) if ag_info else []
        m_list = ag_info.get("mcp_servers", []) if ag_info else []
        ag_m_name = ag_info.get("assigned_model_name", "[Project Default]") if ag_info else "[Project Default]"
        m_obj = next((m for m in configured_models if m["name"] == ag_m_name), None)
        disp_m = f"{m_obj['name']}" if m_obj else def_label
        
        tools_str = "<br/>⚙️ " + ", ".join(t_list) if t_list else ""
        mcp_str = "<br/>⚡ " + ", ".join(m_list) if m_list else ""
        label = f"🤖 <b>{ag_name}</b><br/>🧠 <i>{disp_m}</i>{tools_str}{mcp_str}"
        
        node_id = f"A{i}"
        code += f'    {node_id}["{label}"]\n'
        if prev_node == "Start":
            code += f'    {prev_node} --> {node_id}\n'
        else:
            code += f'    {prev_node} -->|"Data Pipeline"| {node_id}\n'
        prev_node = node_id
        
    code += f'    {prev_node} -->|"Context Forwarded"| End(("🎯 Final Delivery"))\n'
    code += "    classDef default fill:#1E293B,stroke:#475569,stroke-width:2px,color:#F8FAFC;\n"
    code += "    classDef startend fill:#0F172A,stroke:#0284C7,stroke-width:2px,color:#F8FAFC;\n"
    code += "    class Start,End startend;\n"
    return f"```mermaid\n{code}\n```"

def generate_mermaid_hierarchical(selected_agents, all_agents, configured_models, mgr_label, def_label):
    code = "graph TD\n"
    code += '    Start(("👤 User Input")) --> Mgr{"👑 <b>Manager Agent</b><br/>🧠 <i>' + mgr_label + '</i>"}\n'
    code += '    Mgr -->|"Single Final Output"| End(("🎯 Final Delivery"))\n'
    
    for i, ag_name in enumerate(selected_agents):
        ag_info = next((a for a in all_agents if a["name"] == ag_name), None)
        t_list = ag_info.get("tools", []) if ag_info else []
        m_list = ag_info.get("mcp_servers", []) if ag_info else []
        ag_m_name = ag_info.get("assigned_model_name", "[Project Default]") if ag_info else "[Project Default]"
        m_obj = next((m for m in configured_models if m["name"] == ag_m_name), None)
        disp_m = f"{m_obj['name']}" if m_obj else def_label
        
        tools_str = "<br/>⚙️ " + ", ".join(t_list) if t_list else ""
        mcp_str = "<br/>⚡ " + ", ".join(m_list) if m_list else ""
        label = f"🤖 <b>{ag_name}</b><br/>🧠 <i>{disp_m}</i>{tools_str}{mcp_str}"
        
        node_id = f"A{i}"
        code += f'    {node_id}["{label}"]\n'
        code += f'    Mgr <-->|"Delegates & Reviews"| {node_id}\n'
        
    code += "    classDef default fill:#1E293B,stroke:#475569,stroke-width:2px,color:#F8FAFC;\n"
    code += "    classDef mgr fill:#331b00,stroke:#d97706,stroke-width:2px,color:#F8FAFC;\n"
    code += "    classDef startend fill:#0F172A,stroke:#0284C7,stroke-width:2px,color:#F8FAFC;\n"
    code += "    class Start,End startend;\n"
    code += "    class Mgr mgr;\n"
    return f"```mermaid\n{code}\n```"

def generate_mermaid_parallel(selected_agents, all_agents, configured_models, def_label, is_consensual=False):
    code = "graph TD\n"
    bus_label = "⚖️ Peer-Review Hardening Loop" if is_consensual else "🗄️ Shared Message Bus / Memory"
    code += f'    Bus[/"<b>{bus_label}</b>"\\]\n'
    code += '    Bus -->|"Aggregated Synthesis"| End(("🎯 Final Unified Delivery"))\n'
    
    for i, ag_name in enumerate(selected_agents):
        ag_info = next((a for a in all_agents if a["name"] == ag_name), None)
        t_list = ag_info.get("tools", []) if ag_info else []
        m_list = ag_info.get("mcp_servers", []) if ag_info else []
        ag_m_name = ag_info.get("assigned_model_name", "[Project Default]") if ag_info else "[Project Default]"
        m_obj = next((m for m in configured_models if m["name"] == ag_m_name), None)
        disp_m = f"{m_obj['name']}" if m_obj else def_label
        
        tools_str = "<br/>⚙️ " + ", ".join(t_list) if t_list else ""
        mcp_str = "<br/>⚡ " + ", ".join(m_list) if m_list else ""
        label = f"🤖 <b>{ag_name}</b><br/>🧠 <i>{disp_m}</i>{tools_str}{mcp_str}"
        
        node_id = f"A{i}"
        code += f'    {node_id}["{label}"]\n'
        edge_label = "Drafts & Audits" if is_consensual else "Async Swarm Sync"
        code += f'    {node_id} <-->|"{edge_label}"| Bus\n'
        
    code += "    classDef default fill:#1E293B,stroke:#475569,stroke-width:2px,color:#F8FAFC;\n"
    code += "    classDef bus fill:#064e3b,stroke:#10b981,stroke-width:2px,color:#F8FAFC;\n"
    code += "    classDef startend fill:#0F172A,stroke:#0284C7,stroke-width:2px,color:#F8FAFC;\n"
    code += "    class End startend;\n"
    code += "    class Bus bus;\n"
    return f"```mermaid\n{code}\n```"

# --- LOGGING UTILITY ---
class DualLogger:
    def __init__(self, filename):
        import sys
        import re
        self.terminal = getattr(sys.stdout, "terminal", sys.stdout)
        self.log = open(filename, "w", encoding="utf-8")
        self._closed = False
        self.ansi_escape = re.compile(r'(?:\x1B|\033|←|\u2190|)\[[0-9;]*[a-zA-Z]')
        
    def write(self, message):
        self.terminal.write(message)
        if not self._closed and not self.log.closed:
            clean_message = self.ansi_escape.sub('', message)
            clean_message = clean_message.replace('←', '')
            self.log.write(clean_message)
            self.log.flush()
        
    def flush(self):
        self.terminal.flush()
        if not self._closed and not self.log.closed:
            self.log.flush()

    def close(self):
        if self._closed:
            return
        self.terminal.flush()
        if not self.log.closed:
            self.log.flush()
            self.log.close()
        self._closed = True
        
    def isatty(self):
        return True
        
    def __getattr__(self, attr):
        return getattr(self.terminal, attr)
        
    def isatty(self):
        # Tricks CrewAI/Rich into rendering UI boxes in the console
        return True
        
    def __getattr__(self, attr):
        # Pass all other requests (like .fileno() or .encoding) directly to the real terminal
        return getattr(self.terminal, attr)

def render_studio_view(active_pid: int, active_proj: dict):
    st.subheader(f"🛠️ Crew Studio — Workspace: {active_proj['name']}")
    st.caption("Construct multi-agent topologies mapped to heterogeneous models, dynamic Python tools & MCP servers.")

    all_agents = db_get_agents(active_pid)
    all_skills = db_get_skills(active_pid)
    configured_models = db_get_models(active_pid)

    orchestration_modes = [
        "Sequential Pipeline (Deterministic Handoff)",
        "Hierarchical (Manager-Delegated Orchestration)",
        "Parallel Concurrency (Async Execution + Synthesis)",
        "Consensual / Peer-Review (Draft -> Audit -> Hardening Loop)"
    ]

    saved_mode = active_proj.get("process_mode", orchestration_modes[0])
    mode_idx = orchestration_modes.index(saved_mode) if saved_mode in orchestration_modes else 0

    col_setup, col_preview = st.columns([1, 1.2])
    with col_setup:
        crew_name = st.text_input("Crew Automation Title", value=active_proj.get("crew_title", "Enterprise Code & Architecture Review Crew"))
        process_mode = st.selectbox("Orchestration Pattern", orchestration_modes, index=mode_idx)
        st.markdown("#### Assign Project Agents to this Crew")
        agent_names = [a["name"] for a in all_agents]
        saved_ag = [a for a in active_proj.get("selected_agents", []) if a in agent_names]
        if not saved_ag and agent_names:
            saved_ag = agent_names[:2]
        selected_agents = st.multiselect("Active Agents", agent_names, default=saved_ag)
        mission_goal = st.text_area("Mission Objective / High-Level Prompt", value=active_proj.get("mission_goal", "Design and generate a modular order processing microservice. Save all code to ./generated_code/order_service/ and summarize file paths."), height=110)
        # --- EXPLICIT SAVE BUTTON ---
        if st.button("💾 Save Studio Configuration"):
            db_update_project_studio(active_pid, crew_name, process_mode, selected_agents, active_proj.get("selected_skills", []), mission_goal)
            st.toast("Configuration saved to database!")


    with col_preview:
        st.markdown("#### Topology Preview")
        def_model = next((m for m in configured_models if m["is_default"]), None)
        def_label = def_model["name"] if def_model else "Local Default"
        
        if "Sequential" in process_mode:
            mermaid_code = generate_mermaid_sequential(selected_agents, all_agents, configured_models, def_label)
        elif "Hierarchical" in process_mode:
            mgr_model = db_get_setting(active_pid, "manager_model", def_label)
            mermaid_code = generate_mermaid_hierarchical(selected_agents, all_agents, configured_models, mgr_model, def_label)
        else:
            is_consensual = "Consensual" in process_mode
            mermaid_code = generate_mermaid_parallel(selected_agents, all_agents, configured_models, def_label, is_consensual)
            
        st.markdown(mermaid_code)

    st.divider()

    # --- PERSISTENT EXECUTION BUTTON ---
    if st.button("🚀 Execute Automation"):
        db_update_project_studio(active_pid, crew_name, process_mode, selected_agents, active_proj.get("selected_skills", []), mission_goal)
        st.session_state.is_executing = True
        st.rerun()

    # --- STATE-AWARE EXECUTION LOOP ---
    if st.session_state.get("is_executing", False):
        with st.status("Executing Multi-Agent Workflow...", expanded=True) as status_box:
            log_container = st.empty()
            original_stdout = sys.stdout
            log_path = st.session_state.get("log_file_path", "execution_logs.txt")
            dual_logger = DualLogger(log_path)
            sys.stdout = dual_logger
            crew = None
            try:
                start_t = datetime.datetime.now()
                
                # --- DYNAMIC CREW BUILDER ---
                active_agents = []
                active_tasks = []
                deepseek_task_prompts = []
                deepseek_manager_model = None
                
                for ag_name in selected_agents:
                    ag_info = next((a for a in all_agents if a["name"] == ag_name), None)
                    if not ag_info: continue
                    
                    ag_tools = resolve_tools(ag_info.get("tools", []), active_pid, ag_info.get("security_control", "Standard Sandbox"))
                    
                    m_name = ag_info.get("assigned_model_name", "[Project Default]")
                    if m_name == "[Project Default]":
                        llm = build_worker_llm(active_pid)
                        model_info = next(
                            (m for m in configured_models if m.get("is_default")),
                            None
                        )
                    else:
                        m_obj = db_get_model_by_name(active_pid, m_name)
                        llm = create_llm_instance(m_obj["provider"], m_obj["model_identifier"], m_obj["base_url"], m_obj["api_key"], m_obj["temperature"]) if m_obj else build_worker_llm(active_pid)
                        model_info = m_obj

                    model_identifier = (
                        model_info.get("model_identifier", "")
                        if model_info else ""
                    )
                    if "deepseek" in model_identifier.lower():
                        deepseek_task_prompts.append({
                            "agent": ag_info["role"],
                            "model": model_identifier,
                            "messages": [
                                {
                                    "role": "system",
                                    "content": (
                                        f"Role: {ag_info['role']}\n"
                                        f"Goal: {ag_info['goal']}\n"
                                        f"Backstory: {ag_info['backstory']}"
                                    ),
                                },
                                {
                                    "role": "user",
                                    "content": (
                                        f"Objective: {mission_goal}\n\n"
                                        f"Task Specification:\n{ag_info['task_spec']}"
                                    ),
                                },
                            ],
                        })
                            
                    agent = Agent(
                        role=ag_info["role"],
                        goal=ag_info["goal"],
                        backstory=ag_info["backstory"],
                        verbose=True,
                        allow_delegation=("Hierarchical" in process_mode),
                        tools=ag_tools,
                        llm=llm
                    )
                    active_agents.append(agent)
                    
                    task = Task(
                        description=f"Objective: {mission_goal}\n\nTask Specification:\n{ag_info['task_spec']}",
                        expected_output="Final synthesized deliverable.",
                        agent=agent
                    )
                    active_tasks.append(task)
                    
                crew_kwargs = {"agents": active_agents, "tasks": active_tasks, "verbose": True}
                if "Hierarchical" in process_mode:
                    crew_kwargs["process"] = Process.hierarchical
                    crew_kwargs["manager_llm"] = build_manager_llm(active_pid)
                    manager_profile = db_get_setting(active_pid, "manager_model_profile", "")
                    if manager_profile and manager_profile != "[Same as Worker / Selected Model]":
                        manager_model = db_get_model_by_name(active_pid, manager_profile)
                        if manager_model:
                            deepseek_manager_model = manager_model["model_identifier"]
                    else:
                        manager_provider = db_get_setting(
                            active_pid, "manager_provider", "Same as Worker Provider"
                        )
                        if manager_provider == "Same as Worker Provider":
                            manager_model = next(
                                (m for m in configured_models if m.get("is_default")),
                                None,
                            )
                            if manager_model:
                                deepseek_manager_model = manager_model["model_identifier"]
                        else:
                            deepseek_manager_model = db_get_setting(
                                active_pid, "manager_model", ""
                            )
                else:
                    crew_kwargs["process"] = Process.sequential
                
                crew = Crew(**crew_kwargs)
                # ---------------------------------------

                manager_uses_deepseek = (
                    deepseek_manager_model
                    and "deepseek" in deepseek_manager_model.lower()
                )
                if deepseek_task_prompts or manager_uses_deepseek:
                    st.markdown("#### DeepSeek prompt token estimate")
                    st.caption(
                        "Counts the app-provided role, goal, backstory, objective, and task text "
                        "with the DeepSeek-V3 tokenizer. CrewAI-generated instructions, tool "
                        "schemas, and runtime history are not included; this is not the exact "
                        "request token count."
                    )
                    if manager_uses_deepseek:
                        st.info(
                            f"The manager uses {deepseek_manager_model}. Its generated "
                            "orchestration prompt and tool schemas are created inside CrewAI "
                            "and are not available for this preflight count."
                        )
                    token_status = st.empty()
                    if deepseek_task_prompts:
                        token_status.info("Loading tokenizer and estimating selected task prompts...")
                        try:
                            calculator = DeepSeekTokenCalculator()
                            token_results = [
                                (
                                    entry,
                                    calculator.count_message_payload_tokens(entry["messages"]),
                                    calculator.last_count_method,
                                )
                                for entry in deepseek_task_prompts
                            ]
                            token_status.empty()
                            total_tokens = sum(count for _, count, _ in token_results)
                            st.metric(
                                "Estimated DeepSeek task-prompt tokens",
                                f"{total_tokens:,}",
                            )
                            for entry, count, count_method in token_results:
                                st.caption(
                                    f"{entry['agent']} ({entry['model']}): "
                                    f"{count:,} tokens — {count_method}"
                                )
                        except Exception as exc:
                            token_status.warning(
                                f"DeepSeek token estimate unavailable: {exc}. "
                                "The workflow will continue."
                            )
                
                result = crew.kickoff() 
                
                # Update UI with logs
                with open(log_path, "r", encoding="utf-8") as f:
                    log_container.text_area("Execution Logs", f.read(), height=400)
                
                duration = (datetime.datetime.now() - start_t).total_seconds()
                final_text = getattr(result, "raw", str(result))

                task_outputs_summary = []
                for i, t in enumerate(crew.tasks):
                    agent_name = t.agent.role if t.agent else f"Orchestrated Step {i+1}"
                    t_out = t.output.raw if hasattr(t, "output") and t.output else "Executed"
                    task_outputs_summary.append({"agent": agent_name, "task_desc": t.description, "output": t_out})

                db_save_trace(active_pid, crew_name, datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), f"{duration:.2f}s", task_outputs_summary, final_text)

                status_box.update(label="Automation Completed Successfully!", state="complete", expanded=False)
                st.subheader("🎯 Output Delivery")
                st.markdown(final_text)

                with st.expander("🔍 Intermediate Task Deliverables & Steps", expanded=True):
                    for step in task_outputs_summary:
                        st.markdown(f"#### 🤖 {step['agent']}")
                        st.markdown(step["output"])
                        st.divider()

            except Exception as e:
                status_box.update(label="Execution Failed", state="error", expanded=True)
                st.error(f"Error during execution: {str(e)}")
            finally:
                sys.stdout = original_stdout
                if crew is not None:
                    try:
                        for tp in getattr(crew, "_thread_pool_executors", []):
                            tp.shutdown(wait=False, cancel_futures=True)
                    except Exception:
                        pass
                dual_logger.close()
                st.session_state.is_executing = False
