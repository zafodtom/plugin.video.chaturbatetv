"""Regression tests for isolated Kodi CDN worker; no Kodi or network required."""
from __future__ import annotations

import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch

LIB = pathlib.Path(__file__).resolve().parents[1] / "resources/lib"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, LIB / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LocalTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.transport = load("cbtv_test_local_transport", "cdn_transport.py")

    def test_allowed_hosts(self):
        for url in (
            "https://edge1-waw.live.mmcdn.com/llhls.m3u8",
            "https://EDGE42-HEL.LIVE.MMCDN.COM/chunklist_1.m3u8",
        ):
            self.assertTrue(self.transport._allowed(url), url)
        for url in (
            "https://example.com/",
            "http://edge1-waw.live.mmcdn.com/x",
            "https://edge1-waw.live.mmcdn.com.evil.com/x",
            "https://live.mmcdn.com/x",
            "https://user@edge1-waw.live.mmcdn.com/x",
            "https://edge1-waw.live.mmcdn.com:8443/x",
        ):
            self.assertFalse(self.transport._allowed(url), url)

    def test_disabled_falls_back_to_original_http_client(self):
        with patch.object(self.transport, "_config", return_value={"mode": "disabled"}):
            result = self.transport.try_fetch(
                "https://edge1-waw.live.mmcdn.com/llhls.m3u8", {}, 10)
        self.assertIsNone(result)

    def test_retries_after_worker_is_unavailable(self):
        success = (200, b"#EXTM3U", {
            "Content-Type": "application/vnd.apple.mpegurl",
            "X-Upstream-Status": "200",
        })
        with patch.object(self.transport, "_get_secret", return_value="x" * 40), \
             patch.object(self.transport, "_ensure_worker") as start, \
             patch.object(self.transport, "_request",
                          side_effect=[ConnectionRefusedError(), success]) as request:
            body, ct, enc, status, reason, loc = self.transport._native_fetch(
                "https://edge1-waw.live.mmcdn.com/llhls.m3u8", {}, 10)
        self.assertEqual(body, b"#EXTM3U")
        self.assertEqual(status, 200)
        self.assertEqual(start.call_count, 2)
        self.assertEqual(request.call_count, 2)

    def test_secret_created_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as td:
            path = pathlib.Path(td) / "secret"
            with patch.object(self.transport, "_SECRET", path), \
                 patch.object(self.transport, "_CONFIG", pathlib.Path(td) / "cfg"):
                first = self.transport._get_secret()
                second = self.transport._get_secret()
            self.assertEqual(first, second)
            self.assertGreaterEqual(len(first), 24)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
