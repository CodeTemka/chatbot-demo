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


class _ExplodingCompletions:
    @staticmethod
    def create(model, messages, stream):
        del model, messages, stream
        raise RuntimeError("sensitive backend stack trace")


class _ExplodingOpenAIClient:
    chat = SimpleNamespace(completions=_ExplodingCompletions())


class _BrokenSearchHelper:
    @staticmethod
    def retrieve(user_query, k=5, retrieval_mode="hybrid"):
        del user_query, k, retrieval_mode
        raise RuntimeError("sensitive-search-details")

    @staticmethod
    def build_context(docs):
        del docs
        return ""

    @staticmethod
    def build_citations(docs):
        del docs
        return []


class _TrackingSearchHelper:
    def __init__(self, docs):
        self.docs = docs
        self.retrieve_calls = 0

    def retrieve(self, user_query, k=5, retrieval_mode="hybrid"):
        del user_query, k, retrieval_mode
        self.retrieve_calls += 1
        return self.docs

    @staticmethod
    def build_context(docs):
        return "\n".join(str(doc.get("token", "")) for doc in docs)

    @staticmethod
    def build_citations(docs):
        return [
            {
                "source": str(doc.get("source", "unknown")),
                "title": str(doc.get("title", "untitled")),
                "snippet": str(doc.get("token", ""))[:120],
                "score": doc.get("score"),
            }
            for doc in docs
        ]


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

    def test_home_page_serves_backend_playground(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Chatbot Backend Playground", response.text)
        self.assertIn("Status: idle", response.text)

    def test_home_page_serves_frontend_dist_when_enabled(self):
        index_path = os.path.join(self.temp_dir.name, "frontend-index.html")
        with open(index_path, "w", encoding="utf-8") as f:
            f.write("<!doctype html><html><body>frontend-shell</body></html>")

        self.app.state.serve_frontend_dist = True
        self.app.state.frontend_index_path = index_path

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("frontend-shell", response.text)

    def test_playground_route_always_available(self):
        self.app.state.serve_frontend_dist = True
        self.app.state.frontend_index_path = os.path.join(self.temp_dir.name, "missing-index.html")

        response = self.client.get("/playground")

        self.assertEqual(response.status_code, 200)
        self.assertIn("Chatbot Backend Playground", response.text)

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

    def test_chat_sse_hides_internal_exception_details(self):
        self.app.state.openai_client = _ExplodingOpenAIClient()

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "Cause an error"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertIn("Something went wrong while generating a response. Please try again.", text)
        self.assertIn('"type": "stream_end"', text)
        self.assertNotIn("sensitive backend stack trace", text)

    def test_chat_sse_hides_rag_exception_details(self):
        self.app.state.search_helper = _BrokenSearchHelper()

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "Use docs"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertIn("Knowledge base is unavailable; continuing without retrieved documents.", text)
        self.assertIn("Hello world", text)
        self.assertNotIn("sensitive-search-details", text)

    def test_chat_sse_skips_rag_for_simple_math_query(self):
        helper = _TrackingSearchHelper(
            docs=[
                {
                    "token": "company policies and benefits guide " * 12,
                    "source": "sample_data.txt",
                    "title": "Company Info",
                    "score": 1.0,
                }
            ]
        )
        self.app.state.search_helper = helper

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "What is 1 + 9?"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertEqual(helper.retrieve_calls, 0)
        self.assertIn('"type": "rag_used", "content": false', text)
        self.assertNotIn('"type": "citations"', text)
        self.assertIn("Hello world", text)

    def test_chat_sse_filters_irrelevant_citations_when_overlap_is_weak(self):
        helper = _TrackingSearchHelper(
            docs=[
                {
                    "token": "employee badge process and cafeteria menu rotation " * 12,
                    "source": "sample_data.txt",
                    "title": "Company Info",
                    "score": 1.0,
                }
            ]
        )
        self.app.state.search_helper = helper

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "Explain cloud pricing models"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertEqual(helper.retrieve_calls, 1)
        self.assertIn('"type": "rag_used", "content": false', text)
        self.assertNotIn('"type": "citations"', text)
        self.assertIn("Hello world", text)

    def test_chat_sse_skips_rag_for_short_non_informational_query(self):
        helper = _TrackingSearchHelper(
            docs=[
                {
                    "token": "hello from the company knowledge base " * 12,
                    "source": "sample_data.txt",
                    "title": "Company Info",
                    "score": 1.0,
                }
            ]
        )
        self.app.state.search_helper = helper

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev", RAG_MIN_QUERY_TERMS="2"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "Howdy"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertEqual(helper.retrieve_calls, 0)
        self.assertIn('"type": "rag_used", "content": false', text)
        self.assertNotIn('"type": "citations"', text)

    def test_chat_sse_allows_org_intent_even_with_weak_overlap(self):
        helper = _TrackingSearchHelper(
            docs=[
                {
                    "token": "Our company provides internal IT support from 9AM to 6PM on weekdays. " * 6,
                    "source": "sample_data.txt",
                    "title": "Company Info",
                    "score": 1.0,
                }
            ]
        )
        self.app.state.search_helper = helper

        with patched_env(AUTH_REQUIRED="false", AUTH_MODE="dev"):
            response = self.client.post(
                "/chat",
                headers={"X-User-Id": "smoke-user"},
                json={
                    "messages": [{"role": "user", "content": "When does your organization open and close?"}],
                },
            )

        self.assertEqual(response.status_code, 200)
        text = response.text
        self.assertEqual(helper.retrieve_calls, 1)
        self.assertIn('"type": "rag_used", "content": true', text)
        self.assertIn('"type": "citations"', text)


if __name__ == "__main__":
    unittest.main()
