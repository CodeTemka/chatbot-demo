import sqlite3
import unittest

from api.readiness import build_readiness_payload


class ReadinessTests(unittest.TestCase):
    def test_ready_when_required_env_and_db_ok(self):
        conn = sqlite3.connect(":memory:")
        env = {
            "PROJECT_ENDPOINT": "https://example.services.ai.azure.com/api/projects/p",
            "AZURE_AI_CHAT_DEPLOYMENT_NAME": "gpt-4o-mini",
        }

        import os
        old = dict(os.environ)
        try:
            os.environ.update(env)
            payload = build_readiness_payload(db=conn, search_helper=None)
        finally:
            os.environ.clear()
            os.environ.update(old)

        self.assertTrue(payload["ready"])
        self.assertTrue(payload["checks"]["required_env_ok"])
        self.assertTrue(payload["checks"]["db_ok"])

    def test_not_ready_when_required_env_missing(self):
        conn = sqlite3.connect(":memory:")

        import os
        old = dict(os.environ)
        try:
            os.environ.pop("PROJECT_ENDPOINT", None)
            os.environ.pop("AZURE_AI_CHAT_DEPLOYMENT_NAME", None)
            payload = build_readiness_payload(db=conn, search_helper=None)
        finally:
            os.environ.clear()
            os.environ.update(old)

        self.assertFalse(payload["ready"])
        self.assertFalse(payload["checks"]["required_env_ok"])
        self.assertGreaterEqual(len(payload["issues"]), 1)


if __name__ == "__main__":
    unittest.main()
