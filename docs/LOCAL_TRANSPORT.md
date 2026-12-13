# Chaturbate TV – Local Playback Fix for Kodi / LibreELEC

## Purpose

This branch adds an alternative HTTP transport to the original Chaturbate TV add-on for HLS streams that MMCDN started rejecting with HTTP 403 Forbidden errors for some clients on December 11, 2026.

The goal is to preserve the original add-on functionality and restore playback.

## Identified Problem

The original HLS proxy uses Python's standard HTTP/TLS client. MMCDN started rejecting some of its requests even though the Chaturbate API continues to return valid HLS URLs.

## Implemented Solution

- Alternative HLS fetching using `curl_cffi` with a Chrome browser profile.
- Running `curl_cffi` in an isolated local Python process to avoid native library conflicts within Kodi.
- Communication over `127.0.0.1`, protected by a local authentication secret.
- Automatic worker startup when playback requires it.
- Automatic worker restart when unavailable.
- Automatic shutdown after 15 minutes of inactivity.
- Restricting requests to trusted CDN hosts.
- Preserving the original HLS proxy, playlist rewriting, and segment handling.
- Fixing the Trans category filter (`Gender.TRANS: "t"`).

## Tested Environment

- Raspberry Pi 4
- LibreELEC 12.2.1
- Linux ARM64 / aarch64
- Python 3.11.13
- Kodi with InputStream Adaptive
- `curl_cffi` 0.17.1

## Results

The original transport returned HTTP 403. The alternative transport successfully fetched multiple HLS manifests with HTTP 200.

After introducing the isolated local worker process, playback in Kodi was successfully restored.

## Install / upgrade on Raspberry Pi 4 (LibreELEC)

### Recommended: standalone Kodi ZIP

Download **`plugin.video.chaturbatetv-0.7.67.1-libreelec-arm64.zip`** from [GitHub Releases](https://github.com/zafodtom/plugin.video.chaturbatetv/releases/tag/v0.7.67.1). In Kodi select **Add-ons → Install from ZIP file**. All native dependencies are included, and the alternative CDN transport activates automatically on a clean installation.

GitHub's automatic **Source code (zip)** archive is *not* an installable self-contained ARM64 add-on. Keep a backup of your favorites and settings before uninstalling an existing add-on.

### Developer/source installation

**Status:** Fork version `0.7.67.1`, based on upstream 0.7.67. The standalone ZIP was tested by clean installation through Kodi on Raspberry Pi 4 / LibreELEC 12.2.1, with successful playback and user-data restoration. For this platform, the recommended download is the [GitHub Release ZIP](https://github.com/zafodtom/plugin.video.chaturbatetv/releases/tag/v0.7.67.1) which already bundles ARM64 dependencies.

1. Back up the entire `/storage/.kodi/addons/plugin.video.chaturbatetv` directory and the addon-data directory.
2. Install this branch as the Kodi add-on (same add-on ID; it replaces the upstream installation). **Do not remove the existing addon-data directory.**
3. Connect to Anubis over SSH:

   ```sh
   cd /storage/.kodi/addons/plugin.video.chaturbatetv
   python3 tools/install_vendor_arm64.py
   python3 tools/enable_local_cdn.py
   systemctl restart kodi
   ```

4. Play several live models and check the Kodi and feature logs for errors.

The installer fetches pinned, SHA256-verified manylinux aarch64 wheels from PyPI. **It requires an internet connection and is not an offline/self-contained binary build.** No NAS or Docker is used. Do not copy ARM64 wheels into an x86 installation.

The `mode` may be set to `disabled` in `cdn_transport.json` to use the original pooled HTTP client instead.

## Diagnostics

- `/storage/.kodi/temp/chaturbatetv_feature.log`
- `/storage/.kodi/userdata/addon_data/plugin.video.chaturbatetv/cdn_local_worker.log`

Do not publish tokenized HLS URLs or the `.cdn_local_worker_secret` file.

## Relationship to the Original Project

This modification is not intended to compete with or permanently diverge from the original add-on.

The fork exists to preserve a working solution and support further fixes if necessary. If the original project resolves the issue, returning to the upstream add-on will be the preferred approach.

The original author attribution and project license are preserved.
