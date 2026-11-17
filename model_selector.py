"""Task-aware, hardware-aware model selection for local (Ollama) models."""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import urllib.request
from dataclasses import dataclass, field


AUTO_MODEL_PROFILE = "[Auto - Best Fit]"
LOCAL_PROVIDER = "Ollama (Local Default)"

KNOWN_PARAMS_B = {
    "llama3.2": 3.0,
    "llama3.1": 8.0,
    "llama3": 8.0,
    "mistral-nemo": 12.0,
    "gemma2": 9.0,
    "granite3-dense": 8.0,
    "deepseek-coder-v2": 16.0,
    "llama3-groq-tool-use": 8.0,
    "hermes-2-pro-llama-3-8b-tools": 8.0,
    "mistral": 7.0,
    "qwen2.5": 7.0,
}
NON_CHAT_MARKERS = ("embed", "rerank", "vision", "llava")
CODE_MARKERS = ("coder", "codellama", "codegemma", "starcoder", "deepseek-coder")
NO_TOOL_MARKERS = ("gemma2", "deepseek-r1", "codellama", "starcoder")
TOOL_OK_MARKERS = (
    "llama3.1",
    "llama3.2",
    "qwen2.5",
    "qwen3",
    "mistral-nemo",
    "tools",
    "tool-use",
    "granite3",
    "gemma4",
    "mistral",
)
REASONING_MARKERS = ("deepseek-r1", "qwen3", "gemma4")

TASK_KEYWORDS = {
    "code": (
        "implement", "generate code", "write code", "java", "spring", "python",
        "pom.xml", "source file", "unit test", "refactor", "local file writer",
        "class ", "function",
    ),
    "review": (
        "audit", "review", "validate", "approve", "assess", "threat", "security",
        "fault", "resilien", "backpressure", "quality gate", "critique",
    ),
    "design": (
        "design", "architecture", "hld", "lld", "topology", "rfc", "diagram",
        "standards",
    ),
}


def classify_task(text: str) -> str:
    low = (text or "").lower()
    scores = {kind: sum(low.count(keyword) for keyword in keywords) for kind, keywords in TASK_KEYWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "general"


@dataclass
class Hardware:
    ram_total_gb: float = 0.0
    ram_available_gb: float = 0.0
    vram_gb: float = 0.0
    unified_memory: bool = False

    @property
    def budget_gb(self) -> float:
        return max(self.vram_gb * 0.9, self.ram_available_gb * 0.7)

    @property
    def has_gpu(self) -> bool:
        return self.vram_gb > 0

    def fits_gpu(self, need_gb: float) -> bool:
        return self.vram_gb > 0 and need_gb <= self.vram_gb * 0.9

    def describe(self) -> str:
        gpu = f"{self.vram_gb:.0f} GB VRAM" if self.vram_gb else "no GPU"
        return f"{self.ram_available_gb:.0f}/{self.ram_total_gb:.0f} GB RAM free, {gpu}"


def detect_hardware() -> Hardware:
    hardware = Hardware()
    try:
        import psutil
        memory = psutil.virtual_memory()
        hardware.ram_total_gb = memory.total / 1e9
        hardware.ram_available_gb = memory.available / 1e9
    except Exception:
        pass

    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            output = subprocess.run(
                [nvidia_smi, "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            ).stdout
            values = [
                float(value)
                for value in output.split()
                if value.strip().replace(".", "").isdigit()
            ]
            if values:
                hardware.vram_gb = max(values) * 1.048576 / 1000
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

    import platform
    if not hardware.vram_gb and platform.system() == "Darwin" and platform.machine() == "arm64":
        hardware.unified_memory = True
        hardware.vram_gb = hardware.ram_total_gb * 0.65
    return hardware


def fetch_installed_ollama_models(base_url: str = "") -> dict | None:
    """Return Ollama model inventory, or None when the daemon cannot be reached."""
    url = (base_url or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
    if url.endswith("/v1"):
        url = url[:-3]
    if not url.startswith("http"):
        url = "http://" + url
    try:
        with urllib.request.urlopen(f"{url}/api/tags", timeout=3) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, TimeoutError):
        return None

    installed = {}
    for model in data.get("models", []):
        name = model.get("name") or model.get("model")
        if not name:
            continue
        parameter_size = (model.get("details") or {}).get("parameter_size", "")
        match = re.match(r"([\d.]+)\s*([BM])", str(parameter_size).upper())
        params_b = None
        if match:
            params_b = float(match.group(1)) / (1000 if match.group(2) == "M" else 1)
        installed[name] = {
            "size_gb": (model.get("size") or 0) / 1e9,
            "params_b": params_b,
        }
    return installed


def _strip_prefix(identifier: str) -> str:
    return re.sub(r"^(ollama|ollama_chat)/", "", identifier.strip())


def _installed_entry(identifier: str, installed: dict) -> dict | None:
    ident = _strip_prefix(identifier)
    for candidate in (ident, ident if ":" in ident else f"{ident}:latest"):
        if candidate in installed:
            return installed[candidate]
    return None


def estimate_params_b(identifier: str, info: dict | None = None) -> float:
    if info and info.get("params_b"):
        return info["params_b"]
    ident = _strip_prefix(identifier).lower()
    match = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)b(?![a-z])", ident)
    if match:
        return float(match.group(1))
    base = ident.split(":")[0]
    for key in sorted(KNOWN_PARAMS_B, key=len, reverse=True):
        if base.startswith(key) or key in ident:
            return KNOWN_PARAMS_B[key]
    return 7.0


def estimate_memory_gb(identifier: str, info: dict | None = None) -> float:
    params = estimate_params_b(identifier, info)
    weights = info["size_gb"] if info and info.get("size_gb") else params * 0.6
    return weights + 2.0


@dataclass
class ModelChoice:
    profile: dict
    score: float
    task_kind: str
    reason: str
    required_gb: float = 0.0
    considered: list = field(default_factory=list)


def select_best_model(
    task_text: str,
    models: list[dict],
    hardware: Hardware | None = None,
    installed: dict | None = None,
    needs_tools: bool = True,
) -> ModelChoice | None:
    """Choose a configured, suitable local model; None means use the assigned/default model."""
    hardware = hardware or detect_hardware()
    kind = classify_task(task_text)
    budget = hardware.budget_gb
    scored, skipped = [], []

    for profile in models:
        identifier = str(profile.get("model_identifier", ""))
        low = identifier.lower()
        if profile.get("provider") != LOCAL_PROVIDER:
            continue
        if any(marker in low for marker in NON_CHAT_MARKERS) or profile.get("is_multimodal"):
            skipped.append((profile.get("name", "Unknown"), "not a text chat model"))
            continue
        info = None
        if installed is not None:
            info = _installed_entry(identifier, installed)
            if info is None:
                skipped.append((profile.get("name", "Unknown"), "not installed in Ollama"))
                continue
        need = estimate_memory_gb(identifier, info)
        params = estimate_params_b(identifier, info)
        if budget and need > budget:
            skipped.append((profile.get("name", "Unknown"), f"needs ~{need:.0f} GB > {budget:.0f} GB available"))
            continue

        score = 10 * math.log2(params + 1)
        notes = [f"{params:g}B"]
        is_code = any(marker in low for marker in CODE_MARKERS)
        if kind == "code":
            score += 12 if is_code else 0
            if is_code:
                notes.append("code-specialised")
        elif is_code:
            score -= 12
        if kind in ("review", "design") and any(marker in low for marker in REASONING_MARKERS) and not needs_tools:
            score += 6
            notes.append("reasoning")
        if "instruct" in low:
            score += 2
        if needs_tools:
            if any(marker in low for marker in NO_TOOL_MARKERS):
                score -= 15
                notes.append("weak tool-calling")
            elif any(marker in low for marker in TOOL_OK_MARKERS):
                score += 8
                notes.append("tool-calling")
        if budget and need > 0.8 * budget:
            score -= 6
            notes.append("tight fit")
        if not hardware.fits_gpu(need):
            score -= 0.5 * params
            notes.append("CPU/RAM offload")
        scored.append((score, profile, need, ", ".join(notes)))

    if not scored:
        return None
    scored.sort(key=lambda row: row[0], reverse=True)
    score, profile, need, notes = scored[0]
    return ModelChoice(
        profile=profile,
        score=score,
        task_kind=kind,
        reason=f"{kind} task on {hardware.describe()}: {notes}, needs ~{need:.0f} GB",
        required_gb=need,
        considered=[
            (profile_item.get("name", "Unknown"), round(item_score, 1))
            for item_score, profile_item, _, _ in scored
        ] + [(name, f"skipped: {reason}") for name, reason in skipped],
    )
