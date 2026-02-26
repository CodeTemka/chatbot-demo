import unittest

from api.validate_env import evaluate_env


class EvaluateEnvTests(unittest.TestCase):
    def test_required_vars_missing_marks_not_ok(self):
        result = evaluate_env({})

        self.assertFalse(result["ok"])
        self.assertIn("PROJECT_ENDPOINT", result["required_missing"])
        self.assertIn("AZURE_AI_CHAT_DEPLOYMENT_NAME", result["required_missing"])

    def test_rag_and_openai_key_mode_fully_configured(self):
        env = {
            "PROJECT_ENDPOINT": "https://example.services.ai.azure.com/api/projects/test",
            "AZURE_AI_CHAT_DEPLOYMENT_NAME": "gpt-4o-mini",
            "AZURE_AI_SEARCH_ENDPOINT": "https://search-example.search.windows.net",
            "AZURE_AI_SEARCH_INDEX_NAME": "kb-index",
            "AZURE_AI_EMBED_DEPLOYMENT_NAME": "text-embedding-3-large",
            "AZURE_OPENAI_API_KEY": "test-key",
            "AZURE_OPENAI_ENDPOINT": "https://example.openai.azure.com",
        }

        result = evaluate_env(env)

        self.assertTrue(result["ok"])
        self.assertTrue(result["rag_enabled"])
        self.assertTrue(result["openai_key_mode"])
        self.assertEqual(result["warnings"], [])

    def test_partial_rag_and_openai_key_mode_emit_warnings(self):
        env = {
            "PROJECT_ENDPOINT": "https://example.services.ai.azure.com/api/projects/test",
            "AZURE_AI_CHAT_DEPLOYMENT_NAME": "gpt-4o-mini",
            "AZURE_AI_SEARCH_ENDPOINT": "https://search-example.search.windows.net",
            "AZURE_OPENAI_API_KEY": "test-key",
        }

        result = evaluate_env(env)

        self.assertTrue(result["ok"])
        self.assertFalse(result["rag_enabled"])
        self.assertFalse(result["openai_key_mode"])
        self.assertIn("AZURE_AI_SEARCH_INDEX_NAME", result["rag_missing"])
        self.assertIn("AZURE_AI_EMBED_DEPLOYMENT_NAME", result["rag_missing"])
        self.assertIn("AZURE_OPENAI_ENDPOINT", result["openai_key_mode_missing"])
        self.assertEqual(len(result["warnings"]), 2)
        self.assertIn("RAG is partially configured", result["warnings"][0])
        self.assertIn("OpenAI API-key mode is partially configured", result["warnings"][1])


if __name__ == "__main__":
    unittest.main()
