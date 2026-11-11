import streamlit as st
import streamlit.components.v1 as components

def apply_enterprise_theme(theme_mode: str = "🖥️ System Default"):
    """Injects executive typography, refined card surfaces, and System/Light/Dark CSS rules."""
    base_css = """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    code, pre, .stCodeBlock {
        font-family: 'JetBrains Mono', monospace !important;
    }
    .block-container {
        padding-top: 4.5rem !important;
        padding-bottom: 2.5rem !important;
        max-width: 96% !important;
    }
    div[data-testid="stExpander"] {
        border-radius: 10px !important;
        overflow: hidden;
        transition: all 0.2s ease;
    }
    .stButton > button {
        border-radius: 8px !important;
        font-weight: 600 !important;
        transition: all 0.18s ease-in-out !important;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
    }
    .studio-kpi-card {
        padding: 14px 18px;
        border-radius: 10px;
        margin-bottom: 12px;
        border: 1px solid rgba(148, 163, 184, 0.25);
    }
    .studio-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 6px;
    }
    """

    dark_rules = """
    :root {
        --studio-bg: #0B0F19;
        --studio-surface: #111827;
        --studio-card: #1E293B;
        --studio-text: #F8FAFC;
        --studio-muted: #94A3B8;
        --studio-accent: #38BDF8;
        --studio-border: rgba(148, 163, 184, 0.2);
    }
    .stApp {
        background-color: var(--studio-bg) !important;
        color: var(--studio-text) !important;
    }
    section[data-testid="stSidebar"] {
        background-color: var(--studio-surface) !important;
        border-right: 1px solid var(--studio-border) !important;
    }
    div[data-testid="stExpander"] {
        background-color: rgba(30, 41, 59, 0.55) !important;
        border: 1px solid var(--studio-border) !important;
    }
    .studio-kpi-card {
        background: linear-gradient(145deg, rgba(30,41,59,0.85), rgba(15,23,42,0.9));
        color: #F8FAFC;
    }
    """

    light_rules = """
    :root {
        --studio-bg: #F8FAFC;
        --studio-surface: #F1F5F9;
        --studio-card: #FFFFFF;
        --studio-text: #0F172A;
        --studio-muted: #475569;
        --studio-accent: #0284C7;
        --studio-border: rgba(15, 23, 42, 0.12);
    }
    .stApp {
        background-color: var(--studio-bg) !important;
        color: var(--studio-text) !important;
    }
    section[data-testid="stSidebar"] {
        background-color: var(--studio-surface) !important;
        border-right: 1px solid var(--studio-border) !important;
    }
    .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp p, .stApp label, .stApp span {
        color: var(--studio-text);
    }
    div[data-testid="stExpander"] {
        background-color: #FFFFFF !important;
        border: 1px solid var(--studio-border) !important;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
    }
    .studio-kpi-card {
        background: #FFFFFF;
        color: #0F172A;
        box-shadow: 0 2px 5px rgba(15, 23, 42, 0.05);
    }
    """

    if "Light" in theme_mode:
        final_css = base_css + light_rules + "</style>"
    elif "Dark" in theme_mode:
        final_css = base_css + dark_rules + "</style>"
    else:
        final_css = (
            base_css
            + "@media (prefers-color-scheme: dark) {" + dark_rules + "}\n"
            + "@media (prefers-color-scheme: light) {" + light_rules + "}\n"
            + "</style>"
        )

    st.markdown(final_css, unsafe_allow_html=True)

def is_light_theme(theme_mode: str) -> bool:
    return "Light" in theme_mode

def render_mermaid_diagram(mermaid_code: str, theme_mode: str = "🖥️ System Default", height: int = 400):
    clean_code = mermaid_code.replace("```mermaid", "").replace("```", "").strip()
    is_light = "Light" in theme_mode
    is_dark = "Dark" in theme_mode

    bg_color = "#FFFFFF" if is_light else ("#0F172A" if is_dark else "transparent")
    border_color = "#CBD5E1" if is_light else "#334155"
    mermaid_theme = "default" if is_light else "dark"

    html_payload = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
        <style>
            body {{
                margin: 0;
                padding: 12px;
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-radius: 12px;
                display: flex;
                justify-content: center;
                align-items: center;
                overflow-x: auto;
                font-family: 'Inter', sans-serif;
            }}
            .mermaid {{
                width: 100%;
                text-align: center;
            }}
        </style>
    </head>
    <body>
        <div class="mermaid">
{clean_code}
        </div>
        <script>
            let targetTheme = "{mermaid_theme}";
            if ("{theme_mode}".includes("System")) {{
                const prefersLight = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;
                targetTheme = prefersLight ? "default" : "dark";
                document.body.style.backgroundColor = prefersLight ? "#FFFFFF" : "#0F172A";
            }}
            mermaid.initialize({{
                startOnLoad: true,
                theme: targetTheme,
                securityLevel: 'loose',
                flowchart: {{
                    useMaxWidth: true,
                    htmlLabels: true,
                    curve: 'basis'
                }}
            }});
        </script>
    </body>
    </html>
    """
    components.html(html_payload, height=height, scrolling=True)
