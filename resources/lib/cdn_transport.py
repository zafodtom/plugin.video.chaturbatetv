"""Authenticated loopback gateway from Kodi to isolated curl_cffi worker."""
from __future__ import annotations

import fcntl
import http.client
import json
import os
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

_CONFIG = Path("/storage/.kodi/userdata/addon_data/plugin.video.chaturbatetv/cdn_transport.json")
_SECRET = _CONFIG.with_name(".cdn_local_worker_secret")
_WORKER_LOG = _CONFIG.with_name("cdn_local_worker.log")
_STARTUP_LOCK = _CONFIG.with_name(".cdn_worker_v4.lock")
_PORT = 18766
_MAX_BODY = 24 * 1024 * 1024
_START_LOCK = threading.Lock()


def _allowed(url: str) -> bool:
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower()
        return (p.scheme == "https" and host.endswith(".live.mmcdn.com")
                and host != ".live.mmcdn.com"
                and p.username is None and p.password is None
                and p.port in (None, 443))
    except (ValueError, TypeError):
        return False


def _config():
    try:
        return json.loads(_CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _get_secret() -> str:
    _CONFIG.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(_SECRET), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(secrets.token_urlsafe(32))
    secret = _SECRET.read_text(encoding="ascii").strip()
    if len(secret) < 24:
        raise RuntimeError("invalid local worker secret")
    return secret


def _request(path: str, secret: str, payload: bytes | None, timeout: float):
    conn = http.client.HTTPConnection("127.0.0.1", _PORT, timeout=timeout)
    try:
        headers = {"X-CB-Local-Secret": secret}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        conn.request("POST" if payload is not None else "GET",
                     path, body=payload, headers=headers)
        response = conn.getresponse()
        data = response.read(_MAX_BODY + 1)
        if len(data) > _MAX_BODY:
            raise ValueError("local worker response too large")
        return response.status, data, dict(response.getheaders())
    finally:
        conn.close()


def _is_ready(secret: str) -> bool:
    try:
        status, body, _ = _request("/health", secret, None, 0.6)
        return status == 200 and body == b"cbtv-local-v4"
    except (OSError, http.client.HTTPException):
        return False


def _ensure_worker(secret: str):
    if _is_ready(secret):
        return
    with _START_LOCK:
        _CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with _STARTUP_LOCK.open("a+b") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            if _is_ready(secret):
                return
            executable = shutil.which("python3") or "/usr/bin/python3"
            if not Path(executable).exists():
                raise RuntimeError("python3 not found for CDN worker")
            worker = Path(__file__).with_name("cdn_local_worker.py")
            if not worker.is_file():
                raise RuntimeError("CDN worker script missing")
            env = os.environ.copy()
            for key in ("LD_PRELOAD", "LD_LIBRARY_PATH", "PYTHONPATH", "PYTHONHOME"):
                env.pop(key, None)
            with _WORKER_LOG.open("ab") as log:
                process = subprocess.Popen(
                    [executable, "-I", str(worker)], stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT, env=env,
                    start_new_session=True, close_fds=True)
            for _ in range(60):
                if _is_ready(secret):
                    return
                if process.poll() is not None:
                    raise RuntimeError("CDN worker exited during startup; check local log")
                time.sleep(0.1)
            raise RuntimeError("CDN worker startup timeout; check local log")


def _native_fetch(url, headers, timeout):
    secret = _get_secret()
    for attempt in range(2):
        _ensure_worker(secret)
        body = json.dumps({
            "url": url,
            "headers": {k: v for k, v in headers.items()
                        if isinstance(k, str) and isinstance(v, str)
                        and k.lower() in ("referer", "origin", "range")},
            "timeout": min(max(timeout, 1.0), 30.0)
        }).encode("utf-8")
        try:
            status, content, h = _request("/fetch", secret, body, timeout + 8.0)
        except (OSError, http.client.HTTPException):
            if attempt == 0:
                continue
            raise
        if status != 200:
            raise RuntimeError("local CDN worker HTTP " + str(status))
        h = {k.lower(): v for k, v in h.items()}
        return (content, h.get("content-type", ""), "",
                int(h.get("x-upstream-status", "502")), "CDN",
                h.get("x-upstream-location"))
    raise RuntimeError("local CDN worker unavailable")


def try_fetch(url: str, headers: dict[str, str], timeout: float):
    if not _allowed(url):
        return None
    # A clean Kodi ZIP already contains its ARM64 vendor libraries; enable
    # local transport automatically unless the user opted out explicitly.
    bundled = Path(__file__).with_name("cbtv_vendor") / "curl_cffi"
    default_mode = "local" if bundled.is_dir() else "disabled"
    mode = str(_config().get("mode", default_mode)).lower()
    if mode in ("local", "auto", "direct"):
        return _native_fetch(url, headers, timeout)
    return None
