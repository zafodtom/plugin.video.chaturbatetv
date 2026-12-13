#!/usr/bin/env python3
"""Enable isolated transport in the user's Kodi addon-data directory.

Keeps credentials in addon-data, not the source tree or Git.
"""
from __future__ import annotations
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path("/storage/.kodi/userdata/addon_data/plugin.video.chaturbatetv/cdn_transport.json")


def main():
    if not (ROOT / "resources/lib/cbtv_vendor/curl_cffi/__init__.py").exists():
        raise SystemExit("ERROR: run install_vendor_arm64.py first")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if CONFIG.exists():
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    data["mode"] = "local"
    tmp = CONFIG.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG)
    print("Enabled isolated local CDN transport in", CONFIG)
    print("Restart Kodi to apply the change.")


if __name__ == "__main__":
    main()
