"""Update the installed app from inside it: find the newest release on GitHub, download its
installer in the background, check it, then run it silently. The installer closes this app,
replaces the program files and opens the new version.

Only ever downloads the .exe attached to the latest release of GITHUB_REPO, and only runs it
when its SHA-256 matches the digest GitHub publishes for that file."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import APP_NAME, __version__

log = logging.getLogger(__name__)

GITHUB_REPO = "RanaRedoan/QuantAnalyst"
API = "https://api.github.com/repos/{repo}/releases/latest"
PAGE = "https://github.com/{repo}/releases/latest"  # redirects to …/releases/tag/vX.Y.Z
RECHECK_OK = 3600      # ask GitHub again after an hour, while the app stays open
RECHECK_FAILED = 120   # offline or GitHub busy: try again soon instead of staying silent
ALLOWED_HOSTS = ("https://github.com/", "https://objects.githubusercontent.com/",
                 "https://release-assets.githubusercontent.com/")
INSTALLER_FLAGS = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
                   "/FORCECLOSEAPPLICATIONS"]

_lock = threading.Lock()
_latest: dict = {}      # what GitHub said, and when (re-asked after RECHECK_OK / RECHECK_FAILED)
_snoozed: set = set()   # versions the user said "Later" to (until the app is opened again)
_download: dict = {"state": "idle"}  # idle | downloading | ready | failed


def data_dir() -> Path:
    custom = os.environ.get("QUANTANALYST_DATA_DIR")
    if custom:
        return Path(custom)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    return Path.home() / ".quantanalyst"


def version_tuple(v: str):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)
    except ValueError:
        return (0,)


def whats_new(body: str, version: str) -> list[str]:
    """The bullet points under the release-notes heading that names this version, as plain text."""
    lines, inside = [], False
    for raw in (body or "").splitlines():
        line = raw.strip()
        if line.startswith("#"):
            if inside:
                break
            inside = version in line
            continue
        if inside and line.startswith(("- ", "* ")):
            text = line[2:]
            lead = re.match(r"\*\*(.+?)\*\*\s*:", text)
            if lead:  # "**Short title**: long explanation" → just the title, so the box stays small
                text = lead.group(1)
            text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)  # [text](link) → text
            lines.append(re.sub(r"[*_`]+", "", text).strip())
    return lines[:8]


def _fetch_latest() -> dict:
    req = urllib.request.Request(API.format(repo=GITHUB_REPO),
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": APP_NAME})
    with urllib.request.urlopen(req, timeout=6) as resp:  # noqa: S310 — fixed https URL
        return json.loads(resp.read().decode("utf-8"))


def windows_app() -> bool:
    """Only the installed Windows app can update itself; anywhere else the pop-up links to the download page."""
    return os.name == "nt" and bool(getattr(sys, "frozen", False))


def _fetch_tag_from_page() -> str:
    """When the API refuses (it allows 60 requests an hour per network), the release page still says
    which version is newest: it redirects to …/releases/tag/vX.Y.Z."""
    req = urllib.request.Request(PAGE.format(repo=GITHUB_REPO), method="HEAD", headers={"User-Agent": APP_NAME})
    with urllib.request.urlopen(req, timeout=6) as resp:  # noqa: S310 — fixed https URL
        return resp.geturl().rstrip("/").rsplit("/", 1)[-1]


def check() -> dict:
    """{"update": bool, "version", "url", "notes", "can_install", "snoozed"}. GitHub is asked again
    after an hour, or after two minutes when the last try failed (offline, rate limit)."""
    with _lock:
        age = time.time() - _latest.get("at", 0)
        if "result" not in _latest or age > (RECHECK_FAILED if _latest.get("failed") else RECHECK_OK):
            result, failed = {"update": False}, False
            try:
                data = _fetch_latest()
                version = (data.get("tag_name") or "").lstrip("vV")
                if version_tuple(version) > version_tuple(__version__):
                    exe = next((a for a in data.get("assets", [])
                                if a.get("name", "").lower().endswith(".exe")), None) or {}
                    digest = exe.get("digest") or ""
                    result = {
                        "update": True, "version": version, "url": data.get("html_url", ""),
                        "notes": whats_new(data.get("body", ""), version),
                        "asset_url": exe.get("browser_download_url", ""),
                        "asset_name": exe.get("name", ""),
                        "size": int(exe.get("size") or 0),
                        "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else "",
                    }
            except Exception as exc:  # noqa: BLE001 — offline, rate-limited …
                log.info("Update check via the API failed: %s", exc)
                failed = True
                try:  # still show that a new version exists; it is then installed from the download page
                    version = _fetch_tag_from_page().lstrip("vV")
                    if re.fullmatch(r"\d+(\.\d+)*", version) and version_tuple(version) > version_tuple(__version__):
                        result = {"update": True, "version": version, "notes": [], "asset_url": "", "sha256": "",
                                  "url": f"https://github.com/{GITHUB_REPO}/releases/tag/v{version}"}
                except Exception as exc2:  # noqa: BLE001 — offline: say nothing now, try again soon
                    log.info("Update check skipped: %s", exc2)
            if _latest.get("result", {}).get("update") and not result.get("update") and failed:
                result = _latest["result"]  # keep what we knew rather than hide a known update
            _latest.update(result=result, at=time.time(), failed=failed)
        result = dict(_latest["result"])
    result["current"] = __version__
    if result.get("update"):
        result["can_install"] = bool(windows_app() and result["asset_url"]
                                     and result["asset_url"].startswith(ALLOWED_HOSTS) and result["sha256"])
        result["snoozed"] = result["version"] in _snoozed
    return {k: v for k, v in result.items() if k not in ("asset_url", "sha256")}


def forget():
    """Ask GitHub again next time (the "Check for updates" link)."""
    with _lock:
        _latest.clear()


def snooze(version: str):
    _snoozed.add(version)


def updates_dir() -> Path:
    folder = data_dir() / "updates"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def status() -> dict:
    d = dict(_download)
    d.pop("path", None)
    if d.get("total"):
        d["percent"] = min(100, int(d.get("done", 0) * 100 / d["total"]))
    return d


def start_download() -> dict:
    """Start downloading the new installer in the background (once)."""
    with _lock:
        info = _latest.get("result") or {}
        if not info.get("update") or not info.get("asset_url") or not info.get("sha256"):
            return {"state": "failed", "error": "No installer to download. Use the download page instead."}
        if not info["asset_url"].startswith(ALLOWED_HOSTS):
            return {"state": "failed", "error": "Unexpected download address."}
        if _download.get("state") in ("downloading", "ready") and _download.get("version") == info["version"]:
            return status()
        _download.clear()
        _download.update(state="downloading", version=info["version"], done=0, total=info.get("size", 0))
    threading.Thread(target=_download_worker, args=(info,), name="update-download", daemon=True).start()
    return status()


def _download_worker(info: dict):
    name = Path(info.get("asset_name") or "").name or f"{APP_NAME}-Setup-{info['version']}.exe"
    target = updates_dir() / name
    part = target.with_suffix(".part")
    sha = hashlib.sha256()
    try:
        req = urllib.request.Request(info["asset_url"], headers={"User-Agent": APP_NAME,
                                                                 "Accept": "application/octet-stream"})
        with urllib.request.urlopen(req, timeout=30) as resp, open(part, "wb") as out:  # noqa: S310
            if not resp.geturl().startswith(ALLOWED_HOSTS):
                raise ValueError("the download was sent somewhere unexpected")
            _download["total"] = int(resp.headers.get("Content-Length") or info.get("size") or 0)
            while chunk := resp.read(256 * 1024):
                out.write(chunk)
                sha.update(chunk)
                _download["done"] = _download.get("done", 0) + len(chunk)
        if sha.hexdigest() != info["sha256"]:
            raise ValueError("the downloaded file is not the one GitHub published (checksum differs)")
        part.replace(target)
        _download.update(state="ready", path=str(target))
        log.info("Update %s downloaded to %s", info["version"], target)
    except Exception as exc:  # noqa: BLE001
        log.warning("Update download failed: %s", exc)
        part.unlink(missing_ok=True)
        _download.update(state="failed", error=str(exc))


def _quit():
    os._exit(0)


def install() -> dict:
    """Run the downloaded installer silently and close this app so it can be replaced."""
    if _download.get("state") != "ready" or not _download.get("path"):
        return {"ok": False, "error": "The update has not finished downloading."}
    path = Path(_download["path"])
    info = _latest.get("result") or {}
    sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""
    if not sha or sha != info.get("sha256"):  # checked again right before it runs
        _download.update(state="failed", error="The downloaded installer is missing or changed. Download it again.")
        return {"ok": False, "error": _download["error"]}
    flags = INSTALLER_FLAGS + [f"/LOG={updates_dir() / 'install.log'}"]
    # detached, so the installer keeps running after this app has closed
    creation = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), *flags], creationflags=creation, close_fds=True)  # noqa: S603
    log.info("Installer started for %s; closing the app", info.get("version"))
    timer = threading.Timer(1.5, _quit)  # let the page get its answer first
    timer.daemon = True
    timer.start()
    return {"ok": True}


def clean_old_installers():
    """Delete installers left from earlier updates (called at app start)."""
    try:
        for f in updates_dir().glob(f"{APP_NAME}-Setup-*"):
            if time.time() - f.stat().st_mtime > 3600:
                f.unlink(missing_ok=True)
    except OSError:
        pass
