import unittest

from model_selector import (
    AUTO_MODEL_PROFILE,
    Hardware,
    classify_task,
    estimate_params_b,
    select_best_model,
)
from specialist_orchestration import validate_specialist_profile


LOCAL = "Ollama (Local Default)"


def model(name, identifier, provider=LOCAL, **extra):
    return {
        "name": name,
        "model_identifier": identifier,
        "provider": provider,
        "is_multimodal": False,
        **extra,
    }


MODELS = [
    model("coder14", "qwen2.5-coder:14b"),
    model("coder7", "qwen2.5-coder:7b"),
    model("qwen7", "qwen2.5:7b-instruct"),
    model("llama3b", "llama3.2:latest"),
    model("gemma26", "gemma4:26b"),
    model("r1", "deepseek-r1:8b"),
    model("embed", "nomic-embed-text:latest"),
    model("vision", "llama3.2-vision", is_multimodal=True),
    model("cloud", "gpt-4o", provider="OpenAI"),
]
GPU16 = Hardware(ram_total_gb=32, ram_available_gb=20, vram_gb=16)
CPU8 = Hardware(ram_total_gb=16, ram_available_gb=8, vram_gb=0)


class ModelSelectorTests(unittest.TestCase):
    def test_task_classification(self):
        self.assertEqual(
            classify_task("Implement the Java Spring service and call Local File Writer"),
            "code",
        )
        self.assertEqual(classify_task("Audit the HLD for fault tolerance and backpressure"), "review")
        self.assertEqual(classify_task("hello"), "general")

    def test_parameter_estimation(self):
        self.assertEqual(estimate_params_b("qwen2.5-coder:14b"), 14.0)
        self.assertEqual(estimate_params_b("llama3.2:latest"), 3.0)
        self.assertEqual(estimate_params_b("qwen3.5:4b"), 4.0)

    def test_code_task_prefers_a_fitting_code_model(self):
        choice = select_best_model("Implement Java 21 Spring Boot code", MODELS, GPU16, None)
        self.assertEqual(choice.profile["name"], "coder14")

    def test_review_task_avoids_coder_models(self):
        choice = select_best_model("Audit the HLD for fault tolerance", MODELS, GPU16, None)
        self.assertNotIn("coder", choice.profile["model_identifier"])

    def test_hardware_limits_exclude_oversized_models(self):
        small = Hardware(ram_total_gb=8, ram_available_gb=5, vram_gb=6)
        choice = select_best_model("Implement code", MODELS, small, None)
        self.assertIn(choice.profile["name"], {"coder7", "llama3b", "qwen7"})
        reasons = dict(choice.considered)
        self.assertIn("skipped", str(reasons["coder14"]))

    def test_cpu_only_choice_fits_system_memory_budget(self):
        choice = select_best_model("Audit the design", MODELS, CPU8, None)
        self.assertLessEqual(choice.required_gb, CPU8.budget_gb)

    def test_only_installed_models_are_candidates_when_inventory_is_known(self):
        installed = {"llama3.2:latest": {"size_gb": 2.0, "params_b": 3.2}}
        choice = select_best_model("Implement code", MODELS, GPU16, installed)
        self.assertEqual(choice.profile["name"], "llama3b")
        self.assertTrue(any("not installed" in str(reason) for _, reason in choice.considered))

    def test_embedding_vision_and_cloud_models_are_excluded(self):
        choice = select_best_model("anything", MODELS, GPU16, None)
        self.assertNotIn(choice.profile["name"], {"embed", "vision", "cloud"})

    def test_returns_none_when_no_model_fits(self):
        tiny = Hardware(ram_total_gb=2, ram_available_gb=1, vram_gb=0)
        self.assertIsNone(select_best_model("code", MODELS, tiny, None))

    def test_system_ram_can_allow_gpu_offload_fallback(self):
        hardware = Hardware(ram_total_gb=16, ram_available_gb=10, vram_gb=2)
        choice = select_best_model("Audit the HLD", MODELS, hardware, None)
        self.assertIsNotNone(choice)
        self.assertLessEqual(choice.required_gb, hardware.budget_gb)
        self.assertIn("CPU/RAM offload", choice.reason)
        self.assertFalse(hardware.fits_gpu(choice.required_gb))

    def test_auto_profile_is_valid_for_specialists(self):
        validate_specialist_profile(
            {
                "name": "x",
                "assigned_model_name": AUTO_MODEL_PROFILE,
                "tools": [],
                "mcp_servers": [],
            },
            [],
            [],
            [],
        )


if __name__ == "__main__":
    unittest.main()
