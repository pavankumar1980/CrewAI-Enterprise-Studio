import os
from crewai import LLM
from config import configure_embedding_provider
from database import db_get_setting, db_get_models, db_get_model_by_name

def _clean_base_url(base_url: str, default_url: str = "") -> str:
    url = (base_url or "").strip()
    if not url:
        return default_url
    for suffix in ["/chat/completions/", "/chat/completions"]:
        if url.endswith(suffix):
            url = url[:-len(suffix)]
    return url.rstrip("/")

def create_llm_instance(provider: str, model: str, base_url: str, api_key: str, temperature: float = 0.7):
    try:
        temp_val = float(temperature)
    except (ValueError, TypeError):
        temp_val = 0.7

    llm_kwargs = {
        "temperature": temp_val,
        "timeout": 600,
        "max_retries": 5,
        "stop": ["\nObservation:", "Observation:"]
    }

    clean_key = (api_key or "").strip()
    if clean_key in ("NA", "mock-key-not-used"):
        clean_key = ""

    if provider == "Ollama (Local Default)":
        model_name = model if model.startswith("ollama/") else f"ollama/{model}"
        llm_kwargs["model"] = model_name
        llm_kwargs["base_url"] = _clean_base_url(base_url, "http://localhost:11434")

    elif provider == "OpenAI":
        model_name = model if model.startswith("openai/") else f"openai/{model}"
        llm_kwargs["model"] = model_name
        if clean_key:
            llm_kwargs["api_key"] = clean_key
            # Only set global OPENAI_API_KEY if embedding provider is API
            if os.environ.get("EMBEDDING_PROVIDER_TYPE", "local").lower() == "api":
                os.environ["OPENAI_API_KEY"] = clean_key
        cleaned_url = _clean_base_url(base_url)
        if cleaned_url:
            llm_kwargs["base_url"] = cleaned_url

    elif provider == "Anthropic":
        model_name = model if model.startswith("anthropic/") else f"anthropic/{model}"
        llm_kwargs["model"] = model_name
        if clean_key:
            llm_kwargs["api_key"] = clean_key
            os.environ["ANTHROPIC_API_KEY"] = clean_key
        cleaned_url = _clean_base_url(base_url)
        if cleaned_url:
            llm_kwargs["base_url"] = cleaned_url

    elif provider == "Groq":
        model_name = model if model.startswith("groq/") else f"groq/{model}"
        llm_kwargs["model"] = model_name
        if clean_key:
            llm_kwargs["api_key"] = clean_key
            os.environ["GROQ_API_KEY"] = clean_key

    elif provider == "Google Gemini":
        model_name = model if model.startswith("gemini/") else f"gemini/{model}"
        llm_kwargs["model"] = model_name
        if clean_key:
            llm_kwargs["api_key"] = clean_key
            os.environ["GEMINI_API_KEY"] = clean_key

    elif provider == "Mistral":
        model_name = model if model.startswith("mistral/") else f"mistral/{model}"
        llm_kwargs["model"] = model_name
        if clean_key:
            llm_kwargs["api_key"] = clean_key
            os.environ["MISTRAL_API_KEY"] = clean_key

    elif provider == "NVIDIA":
        clean_model = model[len("openai/"):] if model.startswith("openai/") else model
        llm_kwargs["model"] = f"openai/{clean_model}"
        llm_kwargs["base_url"] = _clean_base_url(base_url, "https://integrate.api.nvidia.com/v1")

        final_key = clean_key or os.environ.get("NVIDIA_API_KEY", "").strip()
        if final_key and final_key not in ("NA", "mock-key-not-used"):
            llm_kwargs["api_key"] = final_key
            os.environ["NVIDIA_API_KEY"] = final_key
            # CRITICAL: Do NOT overwrite os.environ["OPENAI_API_KEY"] with final_key!
            # Passing api_key directly in llm_kwargs authenticates LiteLLM for this model
            # without polluting ChromaDB / Embedchain's OpenAI embedding client.

    elif provider == "Custom / OpenAI-Compatible":
        clean_model = model[len("openai/"):] if model.startswith("openai/") else model
        llm_kwargs["model"] = f"openai/{clean_model}"
        cleaned_url = _clean_base_url(base_url)
        if cleaned_url:
            llm_kwargs["base_url"] = cleaned_url
        if clean_key:
            llm_kwargs["api_key"] = clean_key

    # Re-verify embedding environment isolation after model creation
    configure_embedding_provider()

    return LLM(**llm_kwargs)

def build_worker_llm(project_id: int):
    models = db_get_models(project_id)
    default_m = next((m for m in models if m.get("is_default")), None)
    if default_m:
        return create_llm_instance(
            default_m["provider"],
            default_m["model_identifier"],
            default_m["base_url"],
            default_m["api_key"],
            default_m["temperature"]
        )

    provider = db_get_setting(project_id, "provider", "Ollama (Local Default)")
    model = db_get_setting(project_id, "model", "llama3.2").strip()
    base_url = db_get_setting(project_id, "base_url", "http://localhost:11434").strip()
    api_key = db_get_setting(project_id, "api_key", "").strip()
    temp = db_get_setting(project_id, "temperature", "0.7")
    return create_llm_instance(provider, model, base_url, api_key, temp)

def build_manager_llm(project_id: int):
    # 1. Primary: Check 'manager_model_profile' set in the 'LLM Connections' tab
    profile_name = db_get_setting(project_id, "manager_model_profile", "")
    if profile_name and profile_name != "[Same as Worker / Selected Model]":
        m_obj = db_get_model_by_name(project_id, profile_name)
        if m_obj:
            return create_llm_instance(
                m_obj["provider"],
                m_obj["model_identifier"],
                m_obj["base_url"],
                m_obj["api_key"],
                m_obj.get("temperature", 0.3)
            )

    # 2. Fallback: Check settings table keys from 'Environment Variables' override form
    m_prov = db_get_setting(project_id, "manager_provider", "Same as Worker Provider")
    if m_prov == "Same as Worker Provider" or not m_prov:
        return build_worker_llm(project_id)

    model = db_get_setting(project_id, "manager_model", "llama3.2").strip()
    base_url = db_get_setting(project_id, "manager_base_url", "http://localhost:11434").strip()
    api_key = db_get_setting(project_id, "manager_api_key", "").strip()

    # 3. If api_key is still empty, look up matching model in the models catalog
    if not api_key or api_key in ("NA", "mock-key-not-used"):
        all_models = db_get_models(project_id)
        matched = next(
            (m for m in all_models if m["model_identifier"] == model or m["name"] == model or m["provider"] == m_prov),
            None
        )
        if matched and matched.get("api_key"):
            api_key = matched["api_key"].strip()
            if not base_url or "localhost" in base_url:
                base_url = matched.get("base_url", base_url)

    return create_llm_instance(m_prov, model, base_url, api_key, temperature=0.3)
