import os
import tempfile
import unittest
from contextlib import contextmanager
from types import SimpleNamespace

import fastapi
from fastapi.testclient import TestClient

from api import routes
from api.db import init_db


class _MockCompletions:
    @staticmethod
    def create(model, messages, stream):
        del model, messages, stream
        return [
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="Hello"))]),
            SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=" world"))]),
        ]


class _MockOpenAIClient:
    chat = SimpleNamespace(completions=_MockCompletions())


@contextmanager
def patched_env(**updates):
    original = dict(os.environ)
    try:
        os.environ.update(updates)
        yield
    finally:
        os.environ.clear()
        os.environ.update(original)


class ApiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.temp_dir.name, "test.db")

        self.app = fastapi.FastAPI()
        self.app.include_router(routes.router)
        self.app.state.chat_model = "test-chat-model"
        self.app.state.search_helper = None
        self.app.state.retrieval_mode = "hybrid"
        self.app.state.retrieval_top_k = 5
        self.app.state.openai_client = _MockOpenAIClient()
        self.app.state.db = init_db(db_path)

        self.client = TestClient(self.app)

    def tearDown(self):
        self.app.state.db.close()
        self.temp_dir.cleanup()

    def test_health_and_chat_config(self):
        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev", ASSISTANT_STYLE="balanced"):
            health = self.client.get("/health")
            config = self.client.get("/chat-config", headers={"X-User-Id": "smoke-user"})

        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

        self.assertEqual(config.status_code, 200)
        payload = config.json()
        self.assertEqual(payload["chat_model"], "test-chat-model")
        self.assertIn("assistant_style", payload)
        self.assertIn("retrieval_mode", payload)

    def test_ready_endpoint_reports_ready_when_required_env_present(self):
        with patched_env(
            PROJECT_ENDPOINT="https://example.services.ai.azure.com/api/projects/test",
            AZURE_AI_CHAT_DEPLOYMENT_NAME="gpt-4o-mini",
        ):
            response = self.client.get("/ready")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ready"])
        self.assertTrue(payload["checks"]["required_env_ok"])
        self.assertTrue(payload["checks"]["db_ok"])

    def test_chat_sse_response_contains_completion(self):
        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "Say hi"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertIn('"type": "completed_message"', text)
        self.assertIn("Hello world", text)
        self.assertIn('"type": "stream_end"', text)


if __name__ == "__main__":
    unittest.main()
