"""Authenticated reverse proxy and path prefixes."""
import http.cookiejar
import json
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app import Studio
from books import BookError
from test_integration import fixture

HERE = Path(__file__).resolve().parent


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ProxyModeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="epub-proxy-test-")
        self.token = secrets.token_urlsafe(32)
        self.server = Studio(("127.0.0.1", 0), self.temp.name, base_path="/epub",
                             public_origin="https://tools.example.test", proxy_token=self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.headers = {"Host": "tools.example.test", "Origin": "https://tools.example.test",
                        "X-Studio-Proxy": self.token, "X-Studio-Request": "1"}

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=3)
        self.temp.cleanup()

    def call(self, path, data=None, headers=None):
        req = urllib.request.Request(self.server.base_url + path, data=data,
                                     headers=self.headers if headers is None else headers)
        return urllib.request.urlopen(req, timeout=5)

    def test_prefix_covers_assets_api_preview_export(self):
        with self.call("/") as response:
            page = response.read().decode()
            self.assertIn('name="studio-base" content="/epub"', page)
            self.assertIn('src="./app.js"', page)
            self.assertNotIn("__STUDIO_", page)
        with self.call("/app.js") as response:
            self.assertIn(b"studio-base", response.read())
        with self.call("/api/collections") as response:
            self.assertEqual(json.load(response), [])
        with self.call("/api/projects", json.dumps({"title": "测试合集"}).encode()) as response:
            state = json.load(response)
        prefix = "/api/projects/" + state["id"]
        with self.call(prefix + "/upload?mode=template&name=template.epub&revision=0&include=true", fixture()) as response:
            state = json.load(response)
        node = state["tree"][0]["id"]
        with self.call(prefix + "/preview?node=" + node) as response:
            self.assertIn(b"Content-Security-Policy", response.read())
        body = json.dumps({"revision": state["revision"]}).encode()
        with self.call(prefix + "/confirm", body) as response:
            self.assertEqual(json.load(response)["confirmed_revision"], state["revision"])
        with self.call(prefix + "/export", body) as response:
            self.assertTrue(response.read().startswith(b"PK"))

    def test_proxy_mode_rejects_local_cookie_bootstrap_wrong_host_and_cross_site(self):
        attempts = [({}, "/api/projects"),
                    ({"Cookie": "epub_studio=" + self.server.web_token}, "/api/projects"),
                    ({}, "/?key=" + self.server.web_token),
                    ({**self.headers, "X-Studio-Proxy": "wrong"}, "/api/projects"),
                    ({**self.headers, "Host": "attacker.example"}, "/api/projects"),
                    ({**self.headers, "Origin": "https://attacker.example"}, "/api/projects")]
        for headers, path in attempts:
            with self.subTest(path=path, fields=list(headers)):
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    self.call(path, headers=headers)
                self.assertEqual(failure.exception.code, 403)

    def test_public_proxy_cannot_call_agent_tools_and_health_is_private(self):
        state = self.server.projects.create()
        with self.assertRaises(urllib.error.HTTPError) as failure:
            self.call("/api/projects/" + state["id"] + "/agent/tool", b'{"action":"snapshot"}',
                      {**self.headers})
        self.assertEqual(failure.exception.code, 403)
        with self.call("/healthz", headers={}) as response:
            self.assertEqual(json.load(response), {"status": "ok"})
        with self.assertRaises(urllib.error.HTTPError) as failure:
            self.call("/healthz")
        self.assertEqual(failure.exception.code, 403)

    def test_incomplete_proxy_configuration_cannot_enable_external_listener(self):
        for settings in ({}, {"public_origin": "https://tools.example.test"},
                         {"public_origin": "http://tools.example.test", "proxy_token": self.token},
                         {"public_origin": "https://tools.example.test", "proxy_token": "short"}):
            with self.assertRaises(BookError):
                Studio(("0.0.0.0", 0), self.temp.name, **settings)

    def test_local_desktop_mode_still_bootstraps_under_a_prefix(self):
        local_server = Studio(("127.0.0.1", 0), Path(self.temp.name)/"local", base_path="/local")
        thread = threading.Thread(target=local_server.serve_forever, daemon=True); thread.start()
        try:
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            with opener.open(local_server.base_url + "/?key=" + local_server.web_token, timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertIn(b'content="/local"', response.read())
            with opener.open(local_server.base_url + "/api/projects", timeout=5) as response:
                self.assertEqual(json.load(response), [])
        finally:
            local_server.shutdown(); local_server.server_close(); thread.join(timeout=3)
