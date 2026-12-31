"""Download sources for the official release: Gitee mirror first, GitHub as fallback.

The mirror is a plain repository layout - no API and no credentials - so it keeps working when
GitHub is unreachable:

    <mirror_url>/manifest.json          versions + per-file sha256/size
    <mirror_url>/<tag>/<file>           the files themselves (raw)

``DEFAULT_MIRROR`` is the built-in address; 设置 → 镜像地址 overrides it.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Dict, List

UPSTREAM_URL = "https://github.com/physicsdolphin/nv-uefi-unlocker"
UPSTREAM_API = "https://api.github.com/repos/physicsdolphin/nv-uefi-unlocker"
PROJECT_URL = "https://gitee.com/shanyuduo/nv-uefi-unlocker-console"
DEFAULT_MIRROR = "https://gitee.com/shanyuduo/nv-uefi-unlocker-console/raw/master/mirror"
GITHUB_REPO = "4prilrain/nv-uefi-unlocker-console"
GITHUB_URL = "https://github.com/4prilrain/nv-uefi-unlocker-console"
UA = {"User-Agent": "nv-unlocker-console"}


class SourceError(RuntimeError):
    pass


def http_get(url: str, timeout: int = 30) -> bytes:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise SourceError(f"接口限流（HTTP {exc.code}）") from exc
        raise SourceError(f"HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise SourceError(f"网络错误：{exc.reason}") from exc


def project_url(mirror_url: str = "") -> str:
    """Repository page of the mirror (explicit constant, else derived from the raw base URL)."""
    if PROJECT_URL:
        return PROJECT_URL
    match = re.match(r"(https?://[^/]+/[^/]+/[^/]+)/raw/", (mirror_url or DEFAULT_MIRROR).rstrip("/"))
    return match.group(1) if match else ""


def reachable(url: str, timeout: int = 8) -> bool:
    """Can this page actually be opened right now?"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
            r.read(1)
            return r.status < 400
    except Exception:  # noqa: BLE001 - any failure just means "not reachable"
        return False


def reachable_project_url(timeout: int = 8) -> str:
    """The one project page the user can get into right now: Gitee by default, GitHub as fallback."""
    for url in (PROJECT_URL, GITHUB_URL):
        if reachable(url, timeout):
            return url
    return ""


def github_release(channel: str = "stable") -> Dict:
    if channel == "prerelease":
        releases = json.loads(http_get(f"{UPSTREAM_API}/releases?per_page=10").decode("utf-8"))
        rel = next((r for r in releases if r.get("prerelease")), None)
        if not rel:
            raise SourceError("没有预发布版本")
    else:
        rel = json.loads(http_get(f"{UPSTREAM_API}/releases/latest").decode("utf-8"))
    return dict(tag=rel.get("tag_name", ""),
                assets=[dict(name=a["name"], url=a["browser_download_url"], size=a.get("size", 0))
                        for a in rel.get("assets", [])],
                source="GitHub")


def gitee_release(mirror_url: str = "", channel: str = "stable") -> Dict:
    base = (mirror_url or DEFAULT_MIRROR).rstrip("/")
    if not base:
        raise SourceError("未配置镜像地址")
    manifest = json.loads(http_get(f"{base}/manifest.json").decode("utf-8"))
    versions = manifest.get("versions") or []
    want_pre = channel == "prerelease"
    pick = next((v for v in versions if bool(v.get("prerelease")) == want_pre), None)
    if not pick:
        raise SourceError("镜像里没有对应通道的版本")
    tag = pick.get("tag", "")
    files = pick.get("files") or {}
    return dict(tag=tag,
                assets=[dict(name=name, url=f"{base}/{tag}/{name}", size=meta.get("size", 0))
                        for name, meta in files.items()],
                source="Gitee 镜像")


def release_meta(mirror_url: str = "", channel: str = "stable") -> Dict:
    """Release metadata from the mirror, falling back to GitHub; reports both failures together."""
    errors: List[str] = []
    for label, fn in (("Gitee 镜像", lambda: gitee_release(mirror_url, channel)),
                      ("GitHub", lambda: github_release(channel))):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - any failure just means "try the next source"
            errors.append(f"{label}：{exc}")
    raise SourceError("所有下载源都失败 —— " + "；".join(errors))
