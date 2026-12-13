"""Isolated localhost-only curl_cffi CDN worker for LibreELEC.

The helper runs outside Kodi's process to avoid native libcurl collisions.
"""
from __future__ import annotations

import hmac
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "cbtv_vendor"))
from curl_cffi import requests

SECRET_PATH = Path("/storage/.kodi/userdata/addon_data/plugin.video.chaturbatetv/.cdn_local_worker_secret")
PORT = 18766
MAX_RESPONSE = 24 * 1024 * 1024
MAX_REQUEST = 16 * 1024
IDLE_SECONDS = 900
LOCAL = threading.local()
LAST_FETCH = time.monotonic()
ACTIVE_FETCHES = 0
TRACK_LOCK = threading.Lock()


def allowed(url):
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        return (p.scheme == "https" and host.endswith(".live.mmcdn.com")
                and host != ".live.mmcdn.com"
                and p.username is None and p.password is None
                and p.port in (None, 443))
    except (TypeError, ValueError):
        return False


def fetch(url, headers, timeout):
    session = getattr(LOCAL, "session", None)
    if session is None:
        session = requests.Session(impersonate="chrome")
        LOCAL.session = session
    r = session.get(url, headers=headers, timeout=timeout, allow_redirects=False)
    if len(r.content) > MAX_RESPONSE:
        raise ValueError("upstream response too large")
    location = r.headers.get("Location", "")
    if location:
        location = urljoin(url, location)
        if not allowed(location):
            location = ""
    return r.status_code, r.content, r.headers.get("Content-Type", ""), location


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass  # never log tokenized HLS URLs or local credentials

    def reply(self, status, body=b"", headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, str(v))
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def authenticated(self):
        try:
            secret = SECRET_PATH.read_text(encoding="ascii").strip()
        except OSError:
            return False
        return len(secret) >= 24 and hmac.compare_digest(
            self.headers.get("X-CB-Local-Secret", ""), secret)

    def do_GET(self):
        if self.path != "/health" or not self.authenticated():
            return self.reply(403)
        self.reply(200, b"cbtv-local-v4")

    def do_POST(self):
        global LAST_FETCH, ACTIVE_FETCHES
        if self.path != "/fetch" or not self.authenticated():
            return self.reply(403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not (0 < length <= MAX_REQUEST):
                return self.reply(413)
            data = json.loads(self.rfile.read(length))
            url, headers = data.get("url"), data.get("headers")
            timeout = float(data.get("timeout", 15))
            if not isinstance(url, str) or not allowed(url):
                return self.reply(400)
            if not isinstance(headers, dict) or not (1 <= timeout <= 30):
                return self.reply(400)
            clean = {k: v for k, v in headers.items()
                     if isinstance(k, str) and isinstance(v, str)
                     and k.lower() in ("referer", "origin", "range")}
            with TRACK_LOCK:
                ACTIVE_FETCHES += 1
                LAST_FETCH = time.monotonic()
            try:
                status, body, ct, location = fetch(url, clean, timeout)
            finally:
                with TRACK_LOCK:
                    ACTIVE_FETCHES -= 1
                    LAST_FETCH = time.monotonic()
            response_headers = {"X-Upstream-Status": status,
                                "Content-Type": ct or "application/octet-stream"}
            if location:
                response_headers["X-Upstream-Location"] = location
            self.reply(200, body, response_headers)
        except (ValueError, TypeError, KeyError):
            self.reply(400)
        except Exception as exc:
            print("CDN worker request error:", type(exc).__name__, flush=True)
            self.reply(502)


def main():
    if not (HERE / "cbtv_vendor/curl_cffi").is_dir():
        raise SystemExit("Missing bundled curl_cffi dependencies; see docs/LOCAL_TRANSPORT.md")
    with requests.Session(impersonate="chrome") as session:
        response = session.get("https://example.com/", timeout=10)
        if response.status_code != 200:
            raise SystemExit("HTTPS self-test failed: " + str(response.status_code))
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    server.timeout = 2.0
    print("Local CDN worker v4 listening on loopback", flush=True)
    try:
        while True:
            server.handle_request()
            with TRACK_LOCK:
                idle = ACTIVE_FETCHES == 0 and time.monotonic() - LAST_FETCH > IDLE_SECONDS
            if idle:
                print("CDN worker idle timeout; exiting", flush=True)
                break
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
