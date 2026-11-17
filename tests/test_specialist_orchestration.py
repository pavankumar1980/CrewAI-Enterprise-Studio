import io
import os
import sys
import tempfile
import types
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

from crewai import Agent, Crew, Process, Task
from crewai.mcp import MCPServerStdio
from specialist_orchestration import (
    DEFAULT_SPECIALIST_TIMEOUT_SECONDS,
    DISPATCH_TOOL_NAME,
    MAX_FAILED_ATTEMPTS_PER_SPECIALIST,
    MAX_SPECIALIST_TIMEOUT_SECONDS,
    MIN_SPECIALIST_TIMEOUT_SECONDS,
    MAX_SPECIALIST_OBJECTIVE_LENGTH,
    SpecialistDispatchBudget,
    SpecialistDispatchError,
    build_bounded_dispatch_tool,
    build_bounded_hierarchical_crew_kwargs,
    build_bounded_task_description,
    format_specialist_catalog,
    redact_secrets,
    resolve_specialist_timeout,
    select_dynamic_specialists,
    validate_specialist_profile,
)
from tools_engine import resolve_mcp_servers_for_agent
from ui.views_studio import DualLogger


class SpecialistOrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.profiles = [
            {"name": "Researcher", "assigned_model_name": "Research Model", "tools": ["Search"], "mcp_servers": ["Docs"]},
            {"name": "Reviewer", "assigned_model_name": "[Project Default]", "tools": [], "mcp_servers": []},
        ]

    def test_dispatch_uses_only_exact_catalog_profile_and_objective(self):
        budget = SpecialistDispatchBudget(self.profiles, max_dispatches=1)
        received = []

        result = budget.dispatch(
            "Researcher",
            "Find current API guidance.",
            lambda profile, objective: received.append((profile["name"], objective)) or "Research complete",
        )

        self.assertEqual(result, "Research complete")
        self.assertEqual(received, [("Researcher", "Find current API guidance.")])
        with self.assertRaises(SpecialistDispatchError):
            budget.dispatch("researcher", "Use an unconfigured identity.", lambda *_: "unexpected")

    def test_dispatch_budget_and_single_use_are_enforced(self):
        budget = SpecialistDispatchBudget(self.profiles, max_dispatches=1)
        runner = lambda profile, objective: "done"
        budget.dispatch("Researcher", "First task", runner)

        with self.assertRaisesRegex(SpecialistDispatchError, "only be dispatched once"):
            budget.dispatch("Researcher", "Repeated task", runner)
        with self.assertRaisesRegex(SpecialistDispatchError, "limit"):
            budget.dispatch("Reviewer", "Second specialist", runner)

    def test_catalog_describes_profiles_without_using_secrets_as_identity_filters(self):
        profiles = [
            {
                "name": "Researcher-AbC123",
                "role": "API researcher",
                "goal": "Find reliable docs",
                "task_spec": "Summarize API behavior and examples.",
                "assigned_model_name": "Research Model",
                "tools": ["Search"],
                "mcp_servers": ["Docs"],
            },
            {"name": "Active Agent", "role": "Active", "goal": "Already selected"},
        ]
        candidates = select_dynamic_specialists(profiles, {"Active Agent"})
        budget = SpecialistDispatchBudget(candidates)
        description = format_specialist_catalog(budget.catalog_entries, ["AbC123"])

        self.assertEqual(len(candidates), 1)
        self.assertEqual(budget.available_names, ("Researcher-AbC123",))
        self.assertIn("specialist_1", description)
        self.assertIn("Name=Researcher-[REDACTED]", description)
        self.assertIn("Role=API researcher", description)
        self.assertIn("Goal=Find reliable docs", description)
        self.assertIn("Task=Summarize API behavior and examples.", description)
        self.assertIn("Tools=Search", description)
        self.assertIn("MCP=Docs", description)
        self.assertNotIn("AbC123", description)

        dispatched = []
        budget.dispatch_reference(
            "specialist_1",
            "Research the API.",
            lambda profile, objective: dispatched.append(profile["name"]) or "done",
        )
        self.assertEqual(dispatched, ["Researcher-AbC123"])
        with self.assertRaises(SpecialistDispatchError):
            budget.dispatch_reference("Researcher-[REDACTED]", "Try by name", lambda *_: "no")

    def test_bounded_hierarchical_routing_uses_worker_dispatcher_and_unassigned_tasks(self):
        budget = SpecialistDispatchBudget([{
            "name": "Researcher",
            "role": "API researcher",
            "goal": "Find reliable docs",
            "task_spec": "Summarize API behavior.",
            "assigned_model_name": "Research Model",
            "tools": ["Search"],
            "mcp_servers": ["Docs"],
        }])
        catalog = format_specialist_catalog(budget.catalog_entries, [])
        task_description = build_bounded_task_description(
            "Review API design", "Assess compatibility", catalog
        )
        self.assertIn("Role=API researcher", task_description)
        self.assertIn("Assign this task to the most suitable active project worker", task_description)

        dispatch_tool = build_bounded_dispatch_tool(budget, lambda *_: "done", [])
        worker = Agent(role="Worker", goal="Do work", backstory="Configured worker")
        task = Task(
            description=task_description,
            expected_output="A reviewed design",
            agent=worker,
        )
        crew_kwargs = build_bounded_hierarchical_crew_kwargs(
            [worker], [task], "test-manager-model", dispatch_tool
        )

        self.assertNotIn("manager_agent", crew_kwargs)
        self.assertIsNone(task.agent)
        self.assertIn(dispatch_tool, worker.tools)
        crew = Crew(**crew_kwargs)
        self.assertEqual(crew.process, Process.hierarchical)
        self.assertIsNone(crew.manager_agent)
        self.assertIn(dispatch_tool, crew.agents[0].tools)
        with patch("crewai.crew.create_llm", return_value=None):
            crew._create_manager_agent()
        self.assertFalse(any(
            item.name == DISPATCH_TOOL_NAME
            for item in crew.manager_agent.tools
        ))

    def test_failed_dispatch_can_retry_but_total_attempts_stay_bounded(self):
        budget = SpecialistDispatchBudget(self.profiles, max_dispatches=2)

        with self.assertRaises(TimeoutError):
            budget.dispatch(
                "Researcher",
                "First attempt",
                lambda *_: (_ for _ in ()).throw(TimeoutError("timed out")),
            )
        self.assertEqual(budget.dispatch("Researcher", "Retry", lambda *_: "ok"), "ok")
        with self.assertRaisesRegex(SpecialistDispatchError, "only be dispatched once"):
            budget.dispatch("Researcher", "Third call", lambda *_: "unexpected")
        with self.assertRaisesRegex(SpecialistDispatchError, "limit"):
            budget.dispatch("Reviewer", "Beyond run attempt cap", lambda *_: "unexpected")

    def test_failed_attempts_per_specialist_are_capped(self):
        budget = SpecialistDispatchBudget(self.profiles, max_dispatches=4)

        for _ in range(MAX_FAILED_ATTEMPTS_PER_SPECIALIST):
            with self.assertRaises(RuntimeError):
                budget.dispatch(
                    "Reviewer",
                    "Try",
                    lambda *_: (_ for _ in ()).throw(RuntimeError("failure")),
                )
        with self.assertRaisesRegex(SpecialistDispatchError, "failed 2 times"):
            budget.dispatch("Reviewer", "Try again", lambda *_: "unexpected")

    def test_dispatch_reference_tolerates_unambiguous_name_and_role_aliases(self):
        profiles = [
            {"name": "On Call Engineer", "role": "Reliability Lead"},
            {"name": "Platform Reviewer", "role": "Platform Reviewer"},
            {"name": "Duplicate Role A", "role": "Shared Role"},
            {"name": "Duplicate Role B", "role": "Shared Role"},
        ]
        budget = SpecialistDispatchBudget(profiles)
        self.assertEqual(budget.resolve_profile("SPECIALIST-1")["name"], "On Call Engineer")
        self.assertEqual(budget.resolve_profile("'specialist 1'")["name"], "On Call Engineer")
        self.assertEqual(budget.resolve_profile(" reliability lead ")["name"], "On Call Engineer")
        self.assertEqual(budget.resolve_profile("PLATFORM REVIEWER")["name"], "Platform Reviewer")
        self.assertIsNone(budget.resolve_profile("Shared Role"))
        self.assertIsNone(budget.resolve_profile("Unconfigured Agent"))

    def test_dispatch_tool_name_matches_its_prompt_reference(self):
        budget = SpecialistDispatchBudget(self.profiles)
        dispatch_tool = build_bounded_dispatch_tool(budget, lambda *_: "done", [])
        self.assertEqual(dispatch_tool.name, DISPATCH_TOOL_NAME)

    def test_task_description_names_active_coworkers_and_specialist_route(self):
        description = build_bounded_task_description(
            "Goal",
            "Spec",
            "specialist_1: Researcher",
            ["Reliability Lead"],
        )
        self.assertIn("Reliability Lead", description)
        self.assertIn("specialist_N", description)
        self.assertIn(DISPATCH_TOOL_NAME, description)

    def test_specialist_timeout_uses_safe_defaults_bounds_and_environment(self):
        self.assertEqual(resolve_specialist_timeout(None), DEFAULT_SPECIALIST_TIMEOUT_SECONDS)
        self.assertEqual(resolve_specialist_timeout("1200"), 1200)
        self.assertEqual(resolve_specialist_timeout("5"), MIN_SPECIALIST_TIMEOUT_SECONDS)
        self.assertEqual(resolve_specialist_timeout("999999"), MAX_SPECIALIST_TIMEOUT_SECONDS)
        self.assertEqual(resolve_specialist_timeout("garbage"), DEFAULT_SPECIALIST_TIMEOUT_SECONDS)
        with patch.dict(os.environ, {"SPECIALIST_MAX_EXECUTION_SECONDS": "600"}):
            self.assertEqual(resolve_specialist_timeout(""), 600)
            self.assertEqual(resolve_specialist_timeout("1200"), 1200)

    def test_invalid_or_oversized_objectives_are_rejected(self):
        budget = SpecialistDispatchBudget(self.profiles)
        runner = lambda profile, objective: "unexpected"

        with self.assertRaisesRegex(SpecialistDispatchError, "required"):
            budget.dispatch("Researcher", "  ", runner)
        with self.assertRaisesRegex(SpecialistDispatchError, "characters or fewer"):
            budget.dispatch(
                "Researcher",
                "x" * (MAX_SPECIALIST_OBJECTIVE_LENGTH + 1),
                runner,
            )

    def test_profile_assignments_must_be_configured_and_enabled(self):
        models = [{"name": "Research Model"}]
        tools = [{"name": "Search", "status": "Ready"}]
        mcps = [{"name": "Docs", "status": "Ready"}]
        validate_specialist_profile(self.profiles[0], models, tools, mcps)

        with self.subTest("missing model"):
            with self.assertRaisesRegex(SpecialistDispatchError, "model profile"):
                validate_specialist_profile(self.profiles[0], [], tools, mcps)
        with self.subTest("disabled tool"):
            with self.assertRaisesRegex(SpecialistDispatchError, "tool that is not enabled"):
                validate_specialist_profile(
                    self.profiles[0], models, [{"name": "Search", "status": "Disabled"}], mcps
                )
        with self.subTest("unconfigured tool"):
            with self.assertRaisesRegex(SpecialistDispatchError, "unconfigured tool"):
                validate_specialist_profile(self.profiles[0], models, [], mcps)
        with self.subTest("missing MCP"):
            with self.assertRaisesRegex(SpecialistDispatchError, "unconfigured MCP"):
                validate_specialist_profile(self.profiles[0], models, tools, [])

    def test_mcp_assignments_resolve_to_native_crewai_clients(self):
        configured_server = {
            "name": "Project Docs",
            "transport": "stdio",
            "command_or_url": "node",
            "args": ["docs-server"],
            "env": {},
            "status": "Ready",
        }
        with patch("tools_engine.db_get_mcp_servers", return_value=[configured_server]):
            clients = resolve_mcp_servers_for_agent(12, ["Project Docs"])

        self.assertEqual(len(clients), 1)
        self.assertIsInstance(clients[0], MCPServerStdio)
        self.assertEqual(clients[0].command, "node")
        self.assertEqual(clients[0].args, ["docs-server"])

    def test_configured_secrets_are_redacted_case_insensitively(self):
        self.assertEqual(
            redact_secrets("Authorization: AbC123 and abc123", ["AbC123"]),
            "Authorization: [REDACTED] and [REDACTED]",
        )

    def test_execution_logger_redacts_secrets_added_after_setup(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "execution.log"
            terminal = io.StringIO()
            secrets = []
            with patch("sys.stdout", terminal):
                logger = DualLogger(str(log_path), secrets)
                secrets.append("AbC123")
                logger.write("Token AbC123\n")
                logger.close()

            self.assertNotIn("AbC123", terminal.getvalue())
            self.assertNotIn("AbC123", log_path.read_text(encoding="utf-8"))
            self.assertIn("[REDACTED]", terminal.getvalue())

    def test_web_search_prefers_ddgs_without_deprecation_warning(self):
        fake_ddgs = types.ModuleType("ddgs")
        calls = []

        class FakeDDGS:
            def text(self, query, max_results=3):
                calls.append((query, max_results))
                return [{"title": "Title", "body": "Snippet", "href": "https://example.test"}]

        fake_ddgs.DDGS = FakeDDGS
        with patch.dict(sys.modules, {"ddgs": fake_ddgs}):
            from tools_engine import duckduckgo_tool
            with patch.dict(os.environ, {"DUCKDUCKGO_SEARCH_MAX_RESULTS": "4"}):
                with warnings.catch_warnings():
                    warnings.simplefilter("error")
                    result = duckduckgo_tool.run(query="safe test query")
        self.assertIn("**Title**", result)
        self.assertEqual(calls, [("safe test query", 4)])

    def test_web_search_falls_back_to_legacy_package(self):
        legacy = types.ModuleType("duckduckgo_search")

        class LegacyDDGS:
            pass

        legacy.DDGS = LegacyDDGS
        with patch.dict(sys.modules, {"ddgs": None, "duckduckgo_search": legacy}):
            from tools_engine import _load_ddgs_class

            self.assertIs(_load_ddgs_class(), LegacyDDGS)


if __name__ == "__main__":
    unittest.main()
