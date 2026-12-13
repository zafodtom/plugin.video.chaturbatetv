#!/usr/bin/env python3
"""Build a self-contained Kodi ZIP with ARM64 binary wheels from PyPI.

Intended for GitHub Actions on x86_64; downloads *aarch64* Linux wheels,
verifies PyPI SHA256 metadata, then packages the add-on under its exact ID.
No binary wheels are committed to Git.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ADDON_ID = "plugin.video.chaturbatetv"
PACKAGES = {
    "curl_cffi": "0.17.1",
    "cffi": "2.0.0",
    "pycparser": "2.23",
    "certifi": "2025.11.12",
}


def rank_wheel(name: str) -> int:
    if not name.endswith(".whl"):
        return -1
    fields = name[:-4].split("-")
    if len(fields) < 5:
        return -1
    py, abi, platform_tag = fields[-3:]
    platforms = platform_tag.split(".")
    if py.startswith("py3") and abi == "none" and "any" in platforms:
        return 10
    if not any("manylinux" in t and "aarch64" in t for t in platforms):
        return -1
    if py == "cp311" and abi in ("cp311", "abi3"):
        return 200
    if py.startswith("cp3") and abi == "abi3" and int(py[2:]) <= 311:
        return 150
    return -1


def fetch_wheel(package: str, version: str) -> bytes:
    endpoint = "https://pypi.org/pypi/%s/%s/json" % (package, version)
    with urllib.request.urlopen(endpoint, timeout=30) as response:
        metadata = json.load(response)
    choices = sorted(
        (w for w in metadata["urls"] if rank_wheel(w["filename"]) >= 0),
        key=lambda w: rank_wheel(w["filename"]), reverse=True)
    if not choices:
        raise RuntimeError("No compatible ARM64 wheel for %s==%s" % (package, version))
    item = choices[0]
    print("Downloading verified", item["filename"], flush=True)
    with urllib.request.urlopen(item["url"], timeout=120) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != item["digests"]["sha256"]:
        raise RuntimeError("Wheel SHA256 mismatch: " + item["filename"])
    return content


def unpack_wheel(content: bytes, dst: Path):
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(content)) as archive:
        for info in archive.infolist():
            parts = Path(info.filename).parts
            if (not parts or info.is_dir()):
                continue
            if Path(info.filename).is_absolute() or ".." in parts:
                raise RuntimeError("Invalid wheel member")
            if parts[0].endswith(".data"):
                raise RuntimeError("Wheel contains unexpected .data")
            target = dst.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as inp, target.open("wb") as out:
                shutil.copyfileobj(inp, out)


def main():
    xml = ElementTree.parse(ROOT / "addon.xml").getroot()
    if xml.attrib.get("id") != ADDON_ID:
        raise RuntimeError("Unexpected addon ID")
    version = xml.attrib["version"]
    outdir = ROOT / "dist"
    outdir.mkdir(exist_ok=True)
    outfile = outdir / f"{ADDON_ID}-{version}-libreelec-arm64.zip"
    with tempfile.TemporaryDirectory(prefix="cbtv-kodi-") as directory:
        stage = Path(directory) / ADDON_ID
        shutil.copytree(
            ROOT, stage, ignore=shutil.ignore_patterns(
                ".git", ".github", "__pycache__", ".pytest_cache",
                ".mypy_cache", ".ruff_cache", "dist", "*.pyc"),
        )
        vendor = stage / "resources/lib/cbtv_vendor"
        vendor.mkdir(parents=True, exist_ok=True)
        for package, pinned in PACKAGES.items():
            unpack_wheel(fetch_wheel(package, pinned), vendor)
        if not (vendor / "curl_cffi/_wrapper.abi3.so").is_file():
            raise RuntimeError("Missing curl_cffi native extension in built zip")
        with zipfile.ZipFile(outfile, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in stage.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(stage.parent).as_posix())
    with zipfile.ZipFile(outfile) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Generated ZIP CRC failure")
        names = archive.namelist()
        must = (
            f"{ADDON_ID}/addon.xml",
            f"{ADDON_ID}/resources/lib/cdn_transport.py",
            f"{ADDON_ID}/resources/lib/cdn_local_worker.py",
            f"{ADDON_ID}/resources/lib/cbtv_vendor/curl_cffi/__init__.py",
        )
        for path in must:
            if path not in names:
                raise RuntimeError("Missing package member: " + path)
        if not all(name.startswith(f"{ADDON_ID}/") for name in names):
            raise RuntimeError("Incorrect Kodi ZIP folder layout")
    print("BUILT:", outfile, "bytes:", outfile.stat().st_size)


if __name__ == "__main__":
    main()
