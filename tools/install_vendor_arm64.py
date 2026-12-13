#!/usr/bin/env python3
"""Install locked Linux aarch64 CPython 3.11 wheels into the Kodi addon.

Run on the Raspberry Pi itself. No pip or system package modifications needed.
Artifacts are downloaded from PyPI, SHA256-checked against the PyPI metadata.
"""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "resources/lib/cbtv_vendor"
PACKAGES = {
    "curl_cffi": "0.17.1",
    "cffi": "2.0.0",
    "pycparser": "2.23",
    "certifi": "2025.11.12",
}


def check_platform():
    if platform.machine() != "aarch64" or sys.version_info[:2] != (3, 11):
        raise RuntimeError("Expected Linux aarch64 Python 3.11; got %s %s"
                           % (platform.machine(), sys.version))
    if not (ROOT / "addon.xml").is_file():
        raise RuntimeError("Run installer from extracted addon tree")


def wheel_score(filename):
    if not filename.endswith(".whl"):
        return -1
    parts = filename[:-4].split("-")
    if len(parts) < 5:
        return -1
    python, abi, platform_tag = parts[-3:]
    tags = platform_tag.split(".")
    if python.startswith("py3") and abi == "none" and "any" in tags:
        return 10
    if not any("aarch64" in tag and "manylinux" in tag for tag in tags):
        return -1
    if python in ("cp311", "cp310") and abi in ("cp311", "abi3"):
        return 100 + (20 if python == "cp311" else 10)
    return -1


def main():
    check_platform()
    with tempfile.TemporaryDirectory(prefix="cbtv-wheel-") as directory:
        tmp = Path(directory)
        staging = tmp / "vendor"
        staging.mkdir()
        for name, version in PACKAGES.items():
            endpoint = "https://pypi.org/pypi/%s/%s/json" % (name, version)
            with urllib.request.urlopen(endpoint, timeout=25) as response:
                info = json.load(response)
            wheels = sorted(
                (item for item in info["urls"]
                 if wheel_score(item["filename"]) >= 0),
                key=lambda item: wheel_score(item["filename"]),
                reverse=True)
            if not wheels:
                raise RuntimeError("No compatible wheel for %s==%s" % (name, version))
            wheel = wheels[0]
            print("Downloading", wheel["filename"], flush=True)
            with urllib.request.urlopen(wheel["url"], timeout=90) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
                raise RuntimeError("SHA256 mismatch for " + wheel["filename"])
            wheel_path = tmp / wheel["filename"]
            wheel_path.write_bytes(data)
            with zipfile.ZipFile(wheel_path) as archive:
                for entry in archive.infolist():
                    rel = Path(entry.filename)
                    if rel.is_absolute() or ".." in rel.parts:
                        raise RuntimeError("Unexpected wheel path")
                    if ".data" in rel.parts[0]:
                        raise RuntimeError("Unexpected wheel .data layout")
                    if entry.is_dir():
                        continue
                    target = staging / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)

        if VENDOR.exists():
            shutil.rmtree(VENDOR)
        shutil.copytree(staging, VENDOR)
    sys.path.insert(0, str(VENDOR))
    from curl_cffi import requests
    with requests.Session(impersonate="chrome") as session:
        response = session.get("https://example.com/", timeout=15)
        if response.status_code != 200:
            raise RuntimeError("curl_cffi HTTPS self-test returned HTTP %d"
                               % response.status_code)
    print("SUCCESS: local CDN dependencies installed and HTTPS tested")
    print("NEXT: python3 tools/enable_local_cdn.py")


if __name__ == "__main__":
    main()
