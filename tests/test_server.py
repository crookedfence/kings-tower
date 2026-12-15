import http.client
import unittest
from urllib.parse import urlencode

from kings_tower import config
from kings_tower.server import App

PIN = "246810"


def payload():
    return {"ok": True, "app": "Kings Tower", "share": {"pin": PIN, "enabled": True}, "pads": []}


class ServerTests(unittest.TestCase):
    allow_query_pin = False

    def setUp(self):
        self.app = App(config.Settings(), host="127.0.0.1", port=0, pin=PIN,
                       builder=payload, allow_query_pin=self.allow_query_pin)
        self.app.start()
        self.addCleanup(self.app.stop)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def login(self):
        status, headers, _body = self.request(
            "POST", "/login", urlencode({"pin": PIN}),
            {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 303)
        cookie = headers["Set-Cookie"].split(";")[0]
        return {"Cookie": cookie}

    def test_api_needs_the_pin(self):
        status, _headers, body = self.request("GET", "/api/state")
        self.assertEqual(status, 401)
        self.assertIn(b"PIN required", body)
        self.assertNotIn(PIN.encode(), body)

    def test_page_shows_the_login_form(self):
        status, _headers, body = self.request("GET", "/")
        self.assertEqual(status, 401)
        self.assertIn(b"Enter the PIN", body)
        status, _headers, body = self.request("GET", "/login")
        self.assertEqual(status, 200)
        self.assertIn(b"View-only page", body)

    def test_login_sets_a_session_cookie(self):
        headers = self.login()
        status, _headers, body = self.request("GET", "/api/state", headers=headers)
        self.assertEqual(status, 200)
        self.assertTrue(b'"ok": true' in body)
        self.assertNotIn(PIN.encode(), body)
        self.assertNotIn(b"share", body)

    def test_wrong_pin_is_refused(self):
        status, _headers, body = self.request(
            "POST", "/login", urlencode({"pin": "000000"}),
            {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 401)
        self.assertIn(b"not right", body)

    def test_page_is_served_only_with_a_session(self):
        headers = self.login()
        status, hdrs, body = self.request("GET", "/", headers=headers)
        self.assertEqual(status, 200)
        self.assertIn(b"Kings Tower", body)
        self.assertIn("text/html", hdrs["Content-Type"])
        self.assertIn("no-store", hdrs["Cache-Control"])
        self.assertIn("DENY", hdrs["X-Frame-Options"])

    def test_static_assets_need_the_pin(self):
        status, _headers, body = self.request("GET", "/assets/app.css")
        self.assertEqual(status, 401)
        self.assertNotIn(b"--gold", body)
        headers = self.login()
        status, hdrs, body = self.request("GET", "/assets/app.css", headers=headers)
        self.assertEqual(status, 200)
        self.assertIn("text/css", hdrs["Content-Type"])
        self.assertIn(b"--gold", body)

    def test_a_bad_content_length_is_refused(self):
        for length in ("-1", "nope"):
            status, _headers, body = self.request(
                "POST", "/login", "pin=" + PIN,
                {"Content-Type": "application/x-www-form-urlencoded", "Content-Length": length})
            self.assertEqual(status, 401, length)
            self.assertIn(b"not right", body)

    def test_path_traversal_is_refused(self):
        for path in ("/assets/../kings_tower/config.py", "/assets/../../README.md"):
            status, _headers, _body = self.request("GET", path)
            self.assertEqual(status, 401, path)
            headers = self.login()
            status, _headers, _body = self.request("GET", path, headers=headers)
            self.assertEqual(status, 404, path)

    def test_writes_are_refused(self):
        headers = self.login()
        headers["Content-Type"] = "application/json"
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            status, _headers, _body = self.request(method, "/api/state", "{}", headers)
            self.assertEqual(status, 405, method)

    def test_health_needs_no_pin(self):
        status, _headers, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertIn(b"kings-tower", body)

    def test_repeated_failures_are_throttled(self):
        for _ in range(6):
            self.request("POST", "/login", urlencode({"pin": "111111"}),
                         {"Content-Type": "application/x-www-form-urlencoded"})
        status, _headers, body = self.request(
            "POST", "/login", urlencode({"pin": PIN}),
            {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 429)
        self.assertIn(b"Too many tries", body)


class QueryPinTests(ServerTests):
    """The desktop window signs in with ?pin= on its own loopback server."""

    allow_query_pin = True

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_query_pin_signs_the_window_in(self):
        status, headers, _body = self.request("GET", f"/?pin={PIN}")
        self.assertEqual(status, 303)
        self.assertIn("Set-Cookie", headers)
        status, _headers, _body = self.request("GET", "/?pin=000000")
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
