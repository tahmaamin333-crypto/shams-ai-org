import os, sys, json, tempfile, unittest, urllib.error, io
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ["SHAMS_ROOT"] = tempfile.mkdtemp()
os.makedirs(os.path.join(os.environ["SHAMS_ROOT"], "config"))
for f in os.listdir(os.path.join(ROOT, "config")):
    open(os.path.join(os.environ["SHAMS_ROOT"], "config", f), "w").write(open(os.path.join(ROOT, "config", f)).read())
from core import store, guard, llm, agent


def ok_resp(text, tokens=10):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}], "usageMetadata": {"totalTokenCount": tokens}}


class T(unittest.TestCase):
    def test_dedupe(self):
        _, a = store.create_task("qa_engineer", "x", "same")
        _, b = store.create_task("qa_engineer", "x", "same")
        self.assertTrue(a)
        self.assertFalse(b)

    def test_kill_switch(self):
        os.environ["KILL_SWITCH"] = "1"
        try:
            with self.assertRaises(guard.Blocked):
                guard.check("ceo", "run_agent")
        finally:
            del os.environ["KILL_SWITCH"]

    def test_forbidden_and_approval(self):
        with self.assertRaises(guard.Blocked):
            guard.check("ceo", "read_secret_value")
        self.assertEqual(guard.check("ceo", "deploy"), "needs_approval")
        self.assertEqual(guard.check("ceo", "write_report"), "ok")

    def test_llm_fallback_on_error_then_success(self):
        calls = []

        def tr(model, body):
            calls.append(model)
            if len(calls) < 3:
                raise urllib.error.HTTPError("u", 503, "x", {}, io.BytesIO(b""))
            return ok_resp("hi")
        r = llm.generate("p", transport=tr)
        self.assertEqual(r["text"], "hi")
        self.assertEqual(len(calls), 3)

    def test_llm_all_fail(self):
        def tr(model, body):
            raise TimeoutError()
        with self.assertRaises(llm.LLMError):
            llm.generate("p", transport=tr)

    def test_tier(self):
        self.assertEqual(llm.pick_tier("security_review"), "smart")
        self.assertEqual(llm.pick_tier("ping"), "fast")

    def test_agent_handoff_and_approval(self):
        resp = {"summary": "weak page", "severity": "warn", "findings": ["a"],
                "handoffs": [{"to": "content_manager", "subject": "improve page", "detail": "d"},
                             {"to": "ceo", "subject": "not allowed target", "detail": "d"}],
                "needs_approval": [{"action": "publish_site", "summary": "publish fix"}]}
        from core import tools
        tools.fetch = lambda u, timeout=20: {"url": u, "status": 200, "ms": 5, "bytes": 5, "body": "<title>t</title>"}
        tools.sitemap_urls = lambda b: [b + "/"]
        out = agent.run_agent("seo_manager", transport=lambda m, b: ok_resp(json.dumps(resp)))
        self.assertEqual(out["results"][0]["handoffs_created"], 1)
        self.assertEqual(len(out["results"][0]["approvals"]), 1)
        self.assertEqual(len(store.open_tasks("content_manager")), 1)

    def test_agent_survives_llm_failure(self):
        def tr(m, b):
            raise TimeoutError()
        out = agent.run_agent("qa_engineer", transport=tr)
        self.assertIn("failed", out["results"][0])

    def test_all_agents_have_profiles(self):
        _, ag = agent.profiles()
        self.assertEqual(len(ag), 12)
        for a in ag.values():
            for t in a["handoff_to"]:
                self.assertIn(t, ag)
            self.assertFalse(a["permissions"]["publish"])


if __name__ == "__main__":
    unittest.main()
