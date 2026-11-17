import os
import re
import threading
from collections.abc import Callable, Mapping, Sequence


MAX_DYNAMIC_SPECIALISTS_PER_RUN = 3
MAX_SPECIALIST_OBJECTIVE_LENGTH = 8000
MAX_FAILED_ATTEMPTS_PER_SPECIALIST = 2
PROJECT_DEFAULT_MODEL = "[Project Default]"
DEFAULT_SPECIALIST_TIMEOUT_SECONDS = 900
MIN_SPECIALIST_TIMEOUT_SECONDS = 60
MAX_SPECIALIST_TIMEOUT_SECONDS = 7200
DISPATCH_TOOL_NAME = "Dispatch Dynamic Specialist"

from model_selector import AUTO_MODEL_PROFILE


def resolve_specialist_timeout(configured=None) -> int:
    """Resolve the project or environment timeout, clamped to a safe range."""
    for raw in (configured, os.environ.get("SPECIALIST_MAX_EXECUTION_SECONDS")):
        try:
            value = int(float(str(raw).strip()))
        except (TypeError, ValueError):
            continue
        if value > 0:
            return max(MIN_SPECIALIST_TIMEOUT_SECONDS, min(value, MAX_SPECIALIST_TIMEOUT_SECONDS))
    return DEFAULT_SPECIALIST_TIMEOUT_SECONDS


def _normalize_identifier(value) -> str:
    text = str(value or "").strip().strip("'\"`[]()")
    return " ".join(text.replace("_", " ").replace("-", " ").split()).casefold()


class SpecialistDispatchError(ValueError):
    """Raised when a dynamic specialist request is outside the configured boundary."""


class SpecialistDispatchBudget:
    def __init__(self, profiles: list[dict], max_dispatches: int = MAX_DYNAMIC_SPECIALISTS_PER_RUN):
        if max_dispatches < 1:
            raise ValueError("The specialist dispatch limit must be at least one.")
        self._profiles = {}
        for profile in profiles:
            name = profile.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Every specialist profile must have a name.")
            if name in self._profiles:
                raise ValueError(f"Duplicate specialist profile name: {name}")
            self._profiles[name] = profile
        self._references = {
            f"specialist_{index}": profile
            for index, profile in enumerate(self._profiles.values(), start=1)
        }
        aliases = {}
        ambiguous = set()
        for reference, profile in self._references.items():
            for candidate in (reference, profile.get("name"), profile.get("role")):
                key = _normalize_identifier(candidate)
                if key and key in aliases and aliases[key] is not profile:
                    ambiguous.add(key)
                elif key:
                    aliases[key] = profile
        for key in ambiguous:
            aliases.pop(key, None)
        for reference, profile in self._references.items():
            aliases[_normalize_identifier(reference)] = profile
        self._aliases = aliases
        self._max_dispatches = max_dispatches
        self._dispatched = set()
        self._failed_attempts = {}
        self._dispatch_attempts = 0
        self._lock = threading.Lock()

    @property
    def available_names(self) -> tuple[str, ...]:
        return tuple(self._profiles)

    @property
    def catalog_entries(self) -> tuple[dict, ...]:
        return tuple(
            {"reference": reference, "profile": profile}
            for reference, profile in self._references.items()
        )

    def resolve_profile(self, identifier) -> dict | None:
        """Resolve only unambiguous aliases of a profile from this project's catalog."""
        return self._aliases.get(_normalize_identifier(identifier))

    def dispatch(self, agent_name: str, objective: str, runner: Callable[[dict, str], str]) -> str:
        if not isinstance(agent_name, str):
            raise SpecialistDispatchError("A specialist name from the project catalog is required.")
        if not isinstance(objective, str) or not objective.strip():
            raise SpecialistDispatchError("A delegated objective is required.")
        if len(objective) > MAX_SPECIALIST_OBJECTIVE_LENGTH:
            raise SpecialistDispatchError(
                f"Delegated objectives must be {MAX_SPECIALIST_OBJECTIVE_LENGTH} characters or fewer."
            )

        with self._lock:
            profile = self._profiles.get(agent_name)
            if profile is None:
                raise SpecialistDispatchError(
                    "The requested specialist is not in this project's available agent catalog."
                )
            if agent_name in self._dispatched:
                raise SpecialistDispatchError(
                    "A specialist profile can only be dispatched once per run; reuse its result."
                )
            failures = self._failed_attempts.get(agent_name, 0)
            if failures >= MAX_FAILED_ATTEMPTS_PER_SPECIALIST:
                raise SpecialistDispatchError(
                    f"This specialist already failed {MAX_FAILED_ATTEMPTS_PER_SPECIALIST} times. "
                    "Proceed without it or simplify the objective."
                )
            if self._dispatch_attempts >= self._max_dispatches:
                raise SpecialistDispatchError(
                    f"The per-run specialist dispatch limit ({self._max_dispatches}) has been reached."
                )
            self._dispatch_attempts += 1
            self._dispatched.add(agent_name)

        try:
            return runner(profile, objective.strip())
        except Exception:
            with self._lock:
                self._dispatched.discard(agent_name)
                self._failed_attempts[agent_name] = failures + 1
            raise

    def dispatch_reference(
        self,
        reference: str,
        objective: str,
        runner: Callable[[dict, str], str],
    ) -> str:
        profile = self.resolve_profile(reference) if isinstance(reference, str) else None
        if profile is None:
            raise SpecialistDispatchError(
                "The requested specialist reference is not in this project's available agent catalog."
            )
        return self.dispatch(profile["name"], objective, runner)


def select_dynamic_specialists(profiles: list[dict], active_names: set[str]) -> list[dict]:
    return [profile for profile in profiles if profile.get("name") not in active_names]


def format_specialist_catalog(entries: tuple[dict, ...], secrets: list[str]) -> str:
    def summarize(value, limit=120):
        text = " ".join(str(value or "").split())
        text = redact_secrets(text, secrets)
        if len(text) > limit:
            return text[:limit - 1].rstrip() + "…"
        return text or "not specified"

    def list_capabilities(values):
        names = [summarize(value, 40) for value in values[:4]]
        if len(values) > 4:
            names.append(f"+{len(values) - 4} more")
        return ", ".join(names) or "none"

    rows = []
    for entry in entries:
        profile = entry["profile"]
        rows.append(
            f"{entry['reference']}: Name={summarize(profile.get('name'), 60)}; "
            f"Role={summarize(profile.get('role'), 100)}; "
            f"Goal={summarize(profile.get('goal'), 100)}; "
            f"Task={summarize(profile.get('task_spec'), 100)}; "
            f"Model={summarize(profile.get('assigned_model_name') or PROJECT_DEFAULT_MODEL, 60)}; "
            f"Tools={list_capabilities(profile.get('tools', []))}; "
            f"MCP={list_capabilities(profile.get('mcp_servers', []))}"
        )
    return "\n".join(rows)


def build_bounded_task_description(
    mission_goal: str,
    task_spec: str,
    specialist_catalog: str,
    active_names: Sequence[str] = (),
) -> str:
    delegation_rules = ""
    if active_names:
        delegation_rules = (
            "\n\nDelegation rules:\n"
            f"- Active coworkers (valid ordinary delegation values): {', '.join(active_names)}.\n"
            "- Configured specialists are not active coworkers. Ask an active worker to use "
            f"'{DISPATCH_TOOL_NAME}' with specialist_reference='specialist_N' exactly as listed.\n"
            "- Each specialist can return one successful result per run; reuse it instead of "
            "dispatching that specialist again."
        )
    return (
        f"Workflow objective:\n{mission_goal}\n\n"
        f"Suggested task focus:\n{task_spec}\n\n"
        "Available configured specialists (dispatch by specialist_reference when useful):\n"
        f"{specialist_catalog or 'No inactive specialist profiles are available.'}\n\n"
        "Assign this task to the most suitable active project worker, who may use the bounded "
        "specialist dispatcher when additional expertise is needed. Synthesize the results."
        f"{delegation_rules}"
    )


def build_bounded_dispatch_tool(
    dispatch_budget: SpecialistDispatchBudget,
    runner: Callable[[dict, str], str],
    secrets: list[str],
):
    from crewai.tools import tool

    def dispatch_to_specialist(specialist_reference: str, objective: str) -> str:
        """Dispatch a focused objective to a configured project specialist."""
        try:
            return dispatch_budget.dispatch_reference(
                specialist_reference,
                redact_secrets(objective, secrets),
                runner,
            )
        except Exception as exc:
            safe_error = redact_secrets(str(exc), secrets)
            if safe_error != str(exc):
                raise SpecialistDispatchError(safe_error) from None
            raise

    dispatch_to_specialist.__doc__ = (
        "Dispatch a focused task using one specialist_reference from the configured catalog. "
        f"Available profiles:\n{format_specialist_catalog(dispatch_budget.catalog_entries, secrets)}\n"
        f"At most {MAX_DYNAMIC_SPECIALISTS_PER_RUN} distinct specialists can run, once each. "
        "Each specialist uses its assigned model, enabled tools, security control, and MCP servers."
    )
    return tool(DISPATCH_TOOL_NAME)(dispatch_to_specialist)


def build_bounded_hierarchical_crew_kwargs(
    agents: list,
    tasks: list,
    manager_llm,
    dispatcher_tool,
) -> dict:
    from crewai import Process

    for agent in agents:
        agent.tools = [*(agent.tools or []), dispatcher_tool]
    for task in tasks:
        task.agent = None
    return {
        "agents": agents,
        "tasks": tasks,
        "verbose": True,
        "process": Process.hierarchical,
        "manager_llm": manager_llm,
    }


def validate_specialist_profile(
    profile: dict,
    models: list[dict],
    tools: list[dict],
    mcp_servers: list[dict],
) -> None:
    """Ensure every capability used for a specialist is currently configured and enabled."""
    assigned_model = profile.get("assigned_model_name") or PROJECT_DEFAULT_MODEL
    if assigned_model not in (PROJECT_DEFAULT_MODEL, AUTO_MODEL_PROFILE) and not any(
        model.get("name") == assigned_model for model in models
    ):
        raise SpecialistDispatchError(
            f"Specialist '{profile.get('name', 'Unknown')}' references an unavailable model profile."
        )

    tool_catalog = {item.get("name"): item for item in tools}
    for tool_name in profile.get("tools", []):
        configured_tool = tool_catalog.get(tool_name)
        if configured_tool is None:
            raise SpecialistDispatchError(
                f"Specialist '{profile.get('name', 'Unknown')}' has an unconfigured tool assignment."
            )
        if str(configured_tool.get("status", "")).casefold() != "ready":
            raise SpecialistDispatchError(
                f"Specialist '{profile.get('name', 'Unknown')}' has a tool that is not enabled."
            )

    mcp_catalog = {item.get("name"): item for item in mcp_servers}
    for server_name in profile.get("mcp_servers", []):
        configured_server = mcp_catalog.get(server_name)
        if configured_server is None:
            raise SpecialistDispatchError(
                f"Specialist '{profile.get('name', 'Unknown')}' has an unconfigured MCP assignment."
            )
        if str(configured_server.get("status", "")).casefold() != "ready":
            raise SpecialistDispatchError(
                f"Specialist '{profile.get('name', 'Unknown')}' has an MCP server that is not enabled."
            )


def redact_secrets(value: str, secrets: list[str]) -> str:
    redacted = value
    for secret in sorted(set(secrets), key=len, reverse=True):
        if secret:
            redacted = re.sub(re.escape(secret), "[REDACTED]", redacted, flags=re.IGNORECASE)
    return redacted


def collect_project_secrets(project_id: int) -> list[str]:
    from database import (
        db_get_agents,
        db_get_all_settings,
        db_get_env_vars,
        db_get_mcp_servers,
        db_get_models,
        db_get_tools,
    )

    secrets = set()

    def add_secret(value):
        if isinstance(value, str) and value.strip():
            cleaned = value.strip()
            if cleaned.casefold() not in {"mock-key-not-used", "na", "none", "null"}:
                secrets.add(cleaned)

    def walk_sensitive_values(value, key=""):
        if isinstance(value, Mapping):
            for child_key, child_value in value.items():
                normalized_key = str(child_key).casefold()
                if any(marker in normalized_key for marker in ("key", "token", "secret", "password", "credential", "auth")):
                    add_secret(child_value)
                walk_sensitive_values(child_value, normalized_key)
        elif isinstance(value, (list, tuple)):
            for child_value in value:
                walk_sensitive_values(child_value, key)

    for model in db_get_models(project_id):
        add_secret(model.get("api_key", ""))
    for agent in db_get_agents(project_id):
        add_secret(agent.get("llm_api_key", ""))
    for settings in (db_get_all_settings(project_id), db_get_env_vars(project_id)):
        walk_sensitive_values(settings)
    walk_sensitive_values(os.environ)
    for server in db_get_mcp_servers(project_id):
        walk_sensitive_values(server.get("env", {}))
    for configured_tool in db_get_tools(project_id):
        walk_sensitive_values(configured_tool.get("secrets", {}))

    return sorted(secrets, key=len, reverse=True)
