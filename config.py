import sys
import os
import asyncio
import logging
import json

def init_platform_env():
    if sys.platform == "win32":
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            for handle_id in (-11, -12):  # STD_OUTPUT_HANDLE, STD_ERROR_HANDLE
                handle = kernel32.GetStdHandle(handle_id)
                mode = ctypes.c_ulong()
                if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                    kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            pass

init_platform_env()

class AsyncioConnectionLostFilter(logging.Filter):
    def filter(self, record):
        msg = record.getMessage()
        return not (
            "_call_connection_lost" in msg
            or "10054" in msg
            or "connection was forcibly closed" in msg
        )

logging.getLogger("asyncio").addFilter(AsyncioConnectionLostFilter())

BASE_DIR = os.getcwd()
STORAGE_ROOT = os.path.join(BASE_DIR, ".crewai_storage")
DB_FILE = os.path.join(BASE_DIR, "crewai_studio_multiproject.db")
GENERATED_CODE_DIR = os.path.join(BASE_DIR, "generated_code")

os.makedirs(STORAGE_ROOT, exist_ok=True)
os.makedirs(GENERATED_CODE_DIR, exist_ok=True)

os.environ["CREWAI_STORAGE_DIR"] = STORAGE_ROOT
os.environ["OLLAMA_KEEP_ALIVE"] = "10m"
os.environ["LITELLM_REQUEST_TIMEOUT"] = "1200"

def configure_embedding_provider(
    provider_type: str = None,
    model_name: str = None,
    base_url: str = None,
    api_key: str = None,
    provider_config: dict = None
) -> dict:
    if provider_type is not None:
        os.environ["EMBEDDING_PROVIDER_TYPE"] = str(provider_type)
    if model_name is not None:
        os.environ["EMBEDDING_MODEL_NAME"] = str(model_name)
    if base_url is not None:
        os.environ["EMBEDDING_BASE_URL"] = str(base_url)
    if api_key is not None:
        os.environ["EMBEDDING_API_KEY"] = str(api_key)
    if provider_config is not None:
        os.environ["EMBEDDING_PROVIDER_CONFIG"] = json.dumps(provider_config)

    resolved_type = os.environ.get("EMBEDDING_PROVIDER_TYPE", "local").strip().lower()
    if not resolved_type:
        raise ValueError("Embedding provider must be specified, or explicitly set to disabled.")
    if resolved_type in ("ollama", "ollama (local default)"):
        resolved_type = "local"
    elif resolved_type in ("api", "openai", "custom / openai-compatible", "openai-compatible"):
        resolved_type = "api"

    resolved_model = os.environ.get("EMBEDDING_MODEL_NAME", "nomic-embed-text").strip() or "nomic-embed-text"
    resolved_url = os.environ.get("EMBEDDING_BASE_URL", "").strip()
    resolved_key = os.environ.get("EMBEDDING_API_KEY", "").strip()
    try:
        extra_config = json.loads(os.environ.get("EMBEDDING_PROVIDER_CONFIG", "{}"))
    except json.JSONDecodeError as exc:
        raise ValueError("Embedding provider configuration must be valid JSON.") from exc
    if not isinstance(extra_config, dict):
        raise ValueError("Embedding provider configuration must be a JSON object.")

    if resolved_type in ("disabled", "none", "off", "false"):
        os.environ["EMBEDDING_ENABLED"] = "false"
        os.environ.pop("EMBEDDINGS_OLLAMA_MODEL_NAME", None)
        os.environ.pop("EMBEDDINGS_OLLAMA_BASE_URL", None)
        return None

    os.environ["EMBEDDING_ENABLED"] = "true"

    if resolved_type == "local":
        clean_url = (resolved_url or "http://localhost:11434").rstrip("/")
        if clean_url.endswith("/v1"):
            clean_url = clean_url[:-3].rstrip("/")
        os.environ["EMBEDDINGS_OLLAMA_MODEL_NAME"] = resolved_model
        os.environ["EMBEDDINGS_OLLAMA_BASE_URL"] = clean_url
        os.environ["OLLAMA_HOST"] = clean_url

        os.environ["OPENAI_API_KEY"] = "mock-key-not-used"
        os.environ["OPENAI_API_BASE"] = f"{clean_url}/v1"

        return {
            "provider": "ollama",
            "config": {
                "model": resolved_model,
                "base_url": clean_url
            }
        }

    os.environ.pop("EMBEDDINGS_OLLAMA_MODEL_NAME", None)
    os.environ.pop("EMBEDDINGS_OLLAMA_BASE_URL", None)

    if resolved_type == "api":
        provider = "openai"
        resolved_url = "" if resolved_url == "http://localhost:11434" else resolved_url
        os.environ["OPENAI_API_KEY"] = resolved_key or "mock-key-not-used"
        if resolved_url:
            os.environ["OPENAI_API_BASE"] = resolved_url
        else:
            os.environ.pop("OPENAI_API_BASE", None)
    else:
        provider = resolved_type
        os.environ["OPENAI_API_KEY"] = "mock-key-not-used"
        os.environ.pop("OPENAI_API_BASE", None)

    cfg = {"model": resolved_model}
    if resolved_key:
        cfg["api_key"] = resolved_key
    if resolved_url and resolved_type != "local":
        cfg["api_base"] = resolved_url
    cfg.update(extra_config)
    return {
        "provider": provider,
        "config": cfg
    }


def get_active_embedder_config(project_id: int = None):
    if project_id is not None:
        from database import db_get_setting
        prov_type = db_get_setting(project_id, "embed_provider_type", None)
        if not prov_type:
            legacy_prov = db_get_setting(project_id, "embed_provider", "ollama").strip().lower()
            if legacy_prov in ("ollama", "ollama (local default)", "local"):
                prov_type = "local"
            elif legacy_prov in ("disable", "disabled", "none", "off"):
                prov_type = "disabled"
            elif legacy_prov in ("openai", "api", "custom / openai-compatible", "openai-compatible"):
                prov_type = "api"
            else:
                prov_type = legacy_prov
        mod_name = db_get_setting(project_id, "embed_model", "nomic-embed-text")
        base_url = db_get_setting(project_id, "embed_base_url", "")
        api_key = db_get_setting(project_id, "embed_api_key", "")
        provider_config = db_get_setting(project_id, "embed_config_json", "{}")
        return configure_embedding_provider(
            prov_type,
            mod_name,
            base_url,
            api_key,
            json.loads(provider_config or "{}")
        )
    return configure_embedding_provider()

configure_embedding_provider()

def get_project_storage_dir(project_id: int) -> str:
    path = os.path.join(STORAGE_ROOT, f"project_{project_id}")
    os.makedirs(path, exist_ok=True)
    return path