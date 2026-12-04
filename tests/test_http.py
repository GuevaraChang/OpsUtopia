import http.cookiejar
import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from opsutopia.server import App, make_server


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = App(Path(self.temp.name) / "http.sqlite")
        self.server = make_server("127.0.0.1", 0, self.app)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, path, body=None, client=None, headers=None):
        req = urllib.request.Request(
            self.url + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        return (client or self.client).open(req, timeout=5)

    def test_static_and_csp(self):
        with self.request("/") as r:
            self.assertIn("OpsUtopia", r.read().decode())
            self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])

    def test_http_persistence_and_cookie_isolation(self):
        with self.request("/api/runs", {"mode": "manual"}) as r:
            w = json.load(r)
        with self.request("/api/runs/" + w["id"]) as r:
            self.assertEqual(json.load(r)["id"], w["id"])
        other = urllib.request.build_opener()
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.request("/api/runs/" + w["id"], client=other)
        self.assertEqual(c.exception.code, 404)

    def test_cross_site_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.request(
                "/api/runs",
                {"mode": "manual"},
                headers={"Origin": "https://evil.example"},
            )
        self.assertEqual(c.exception.code, 403)

    def test_access_token_login(self):
        self.app.token = "local-test-passphrase"
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.request("/api/bootstrap")
        self.assertEqual(c.exception.code, 401)
        with self.request("/api/login", {"token": "local-test-passphrase"}) as r:
            self.assertTrue(json.load(r)["ok"])
        with self.request("/api/bootstrap") as r:
            self.assertIn("roles", json.load(r))

    def test_invalid_body_and_path(self):
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.request("/api/runs", {"mode": "unknown"})
        self.assertEqual(c.exception.code, 400)
        with self.assertRaises(urllib.error.HTTPError) as c:
            self.request("/data/opsutopia.sqlite")
        self.assertEqual(c.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
