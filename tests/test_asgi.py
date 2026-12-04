import tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from opsutopia.server import App
from opsutopia.asgi import create_app


class Provider:
    def complete(self, system, payload):
        time.sleep(0.1)
        return {
            "public_plan": "共享信息并形成方案。",
            "action": {
                "type": "say",
                "target": "all",
                "message": "建议先确认共同范围。",
            },
        }, 45


class ASGITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = App(Path(self.temp.name) / "db", lambda cfg: Provider())
        self.client = TestClient(create_app(self.service))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def create(self):
        r = self.client.post(
            "/api/runs", json={"mode": "ai", "scenario": "product-studio"}
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def wait(self, jid):
        for _ in range(100):
            j = self.client.get("/api/jobs/" + jid).json()
            if j["status"] not in ("queued", "running"):
                return j
            time.sleep(0.02)
        self.fail("job did not finish")

    def test_durable_job_idempotency_and_trace(self):
        w = self.create()
        path = "/api/runs/" + w["id"] + "/jobs"
        headers = {"Idempotency-Key": "unique-test-command"}
        t = time.monotonic()
        r = self.client.post(path, json={"operation": "step"}, headers=headers)
        self.assertEqual(r.status_code, 202)
        self.assertLess(time.monotonic() - t, 0.5)
        j = r.json()
        again = self.client.post(
            path, json={"operation": "step"}, headers=headers
        ).json()
        self.assertEqual(again["id"], j["id"])
        self.assertEqual(self.wait(j["id"])["status"], "succeeded")
        retried = self.client.post(
            path,
            json={"operation": "step", "expected_revision": w["revision"]},
            headers=headers,
        )
        self.assertEqual(retried.status_code, 202)
        self.assertEqual(retried.json()["id"], j["id"])
        fresh = self.client.get("/api/runs/" + w["id"]).json()
        self.assertEqual(fresh["calls"], 1)
        self.assertEqual(fresh["events"][-1]["trace_id"], j["id"])
        events = self.client.get("/api/runs/" + w["id"] + "/events?after=1").json()[
            "events"
        ]
        self.assertEqual(len(events), 1)

    def test_job_and_world_session_isolation(self):
        w = self.create()
        j = self.client.post(
            "/api/runs/" + w["id"] + "/jobs",
            json={"operation": "step"},
            headers={"Idempotency-Key": "isolated-command"},
        ).json()
        self.wait(j["id"])
        other = TestClient(self.client.app)
        self.assertEqual(other.get("/api/jobs/" + j["id"]).status_code, 404)

    def test_typed_commands_and_openapi(self):
        self.assertEqual(
            self.client.post("/api/runs", json={"mode": "bad"}).status_code, 422
        )
        schema = self.client.get("/openapi.json").json()
        self.assertIn("JobCommand", schema["components"]["schemas"])
        w = self.create()
        self.assertEqual(
            self.client.post("/api/runs/" + w["id"] + "/step", json={}).status_code, 400
        )

    def test_explicit_public_origin_with_rewritten_proxy_host(self):
        public = "https://lab.example"
        with patch.dict("os.environ", {"OPSUTOPIA_PUBLIC_ORIGIN": public}):
            response = self.client.post(
                "/api/runs",
                json={"mode": "manual"},
                headers={"Origin": public, "Host": "internal:3001"},
            )
            self.assertEqual(response.status_code, 200)
            ident = response.json()["id"]
            self.assertEqual(self.client.get("/api/runs/" + ident).status_code, 200)
            for origin in [
                "https://lab.example.evil",
                "http://lab.example",
                "https://lab.example:444",
                "null",
                "https://lab.example/path",
            ]:
                self.assertEqual(
                    self.client.post(
                        "/api/runs",
                        json={"mode": "manual"},
                        headers={
                            "Origin": origin,
                            "Host": "internal:3001",
                            "X-Forwarded-Host": "lab.example",
                        },
                    ).status_code,
                    403,
                    origin,
                )

    def test_forwarded_host_does_not_authorize_an_origin(self):
        with patch.dict("os.environ", {"OPSUTOPIA_PUBLIC_ORIGIN": ""}):
            self.assertEqual(
                self.client.post(
                    "/api/runs",
                    json={"mode": "manual"},
                    headers={
                        "Origin": "https://lab.example",
                        "Host": "internal:3001",
                        "X-Forwarded-Host": "lab.example",
                    },
                ).status_code,
                403,
            )
            self.assertEqual(
                self.client.post(
                    "/api/runs",
                    json={"mode": "manual"},
                    headers={"Origin": "http://testserver"},
                ).status_code,
                200,
            )

    def test_security_boundary(self):
        self.assertEqual(
            self.client.post(
                "/api/runs",
                json={"mode": "manual"},
                headers={"Origin": "https://evil.example"},
            ).status_code,
            403,
        )
        self.assertEqual(self.client.get("/data/opsutopia.sqlite").status_code, 404)
        self.assertIn(
            "script-src 'self'", self.client.get("/").headers["content-security-policy"]
        )


if __name__ == "__main__":
    unittest.main()
