"""Boot-USB wizard helpers.

Thin shell: downloads and verifies the official release, lists/format drives, then hands the
actual USB layout work to upstream's make-usbroot.ps1 and verifies the result.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from typing import Callable, Dict, List, Optional, Tuple

from .sources import UA, SourceError, gitee_release, github_release, http_get
from .ssdiag import CREATE_NO_WINDOW, run_elevated_script


class UsbError(RuntimeError):
    pass


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(name: str) -> str:
    """Release tags / asset names come from the release metadata - never let one escape its directory."""
    clean = os.path.basename(name.strip())
    if not clean or clean != name.strip() or clean in (".", ".."):
        raise UsbError(f"release 名称不安全：{name!r}")
    return clean


def _download_asset(url: str, zpath: str, expected_size: int,
                    progress: Optional[Callable[[int, int], None]] = None) -> None:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=60) as r, open(zpath, "wb") as fh:
            total, done = int(r.headers.get("Content-Length") or 0) or expected_size, 0
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    except (urllib.error.URLError, OSError) as exc:
        raise UsbError(f"下载 release 失败：{exc}") from exc


def _download_and_extract(rel: Dict, releases_dir: str,
                          progress: Optional[Callable[[int, int], None]] = None) -> Tuple[str, str]:
    zip_asset = next((a for a in rel["assets"] if a["name"].startswith("nv-uefi-unlocker") and a["name"].endswith(".zip")), None)
    sums_asset = next((a for a in rel["assets"] if a["name"].startswith("SHA256SUMS")), None)
    if not zip_asset:
        raise UsbError("release 里没有找到 nv-uefi-unlocker-*.zip")
    if not sums_asset:
        raise UsbError("release 里没有 SHA256SUMS，无法校验，拒绝继续")
    tag, zip_name = _safe_name(rel["tag"] or "unknown"), _safe_name(zip_asset["name"])
    dest = os.path.join(releases_dir, tag)
    os.makedirs(dest, exist_ok=True)
    zpath = os.path.join(dest, zip_name)
    want = None
    try:
        for line in http_get(sums_asset["url"]).decode("utf-8", "replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[1].lstrip("*") == zip_name:
                want = parts[0].lower()
    except SourceError as exc:
        raise UsbError(f"下载 SHA256SUMS 失败：{exc}") from exc
    if not want:
        raise UsbError("SHA256SUMS 里没有这个 zip 的条目，拒绝继续")
    for attempt in range(2):
        if not os.path.exists(zpath) or os.path.getsize(zpath) != zip_asset["size"]:
            _download_asset(zip_asset["url"], zpath, zip_asset["size"], progress)
        got = sha256_file(zpath)
        if got == want:
            break
        os.remove(zpath)
        if attempt == 1:
            raise UsbError(f"SHA256 不匹配：期望 {want}，实际 {got}。已删除下载文件。")
    out = os.path.join(dest, "extracted")
    if not os.path.isdir(out):
        staging = out + ".part"          # extract aside, so a half-extracted tree never blocks a retry
        shutil.rmtree(staging, ignore_errors=True)
        try:
            with zipfile.ZipFile(zpath) as z:
                z.extractall(staging)
            os.replace(staging, out)
        except Exception as exc:
            shutil.rmtree(staging, ignore_errors=True)
            raise UsbError(f"解压 release 失败：{exc}") from exc
    root = out
    if not os.path.isfile(os.path.join(root, "make-usbroot.ps1")):
        for name in os.listdir(out):
            sub = os.path.join(out, name)
            if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, "make-usbroot.ps1")):
                root = sub
                break
    if not os.path.isfile(os.path.join(root, "make-usbroot.ps1")):
        raise UsbError("解压目录里没有 make-usbroot.ps1")
    return tag, root


def fetch_release(releases_dir: str, progress: Optional[Callable[[int, int], None]] = None,
                  mirror_url: str = "", channel: str = "stable") -> Tuple[str, str, str]:
    """Download the release zip from the mirror (GitHub as fallback), verify it, extract it.

    The fallback covers the whole pipeline (metadata, zip download, SHA256SUMS download and
    hash verification), not just the metadata step. Returns (tag, script dir, source label).
    """
    errors: List[str] = []
    attempts = (("Gitee 镜像", lambda: gitee_release(mirror_url, channel)),
                ("GitHub", lambda: github_release(channel)))
    for label, get_meta in attempts:
        try:
            rel = get_meta()
            tag, root = _download_and_extract(rel, releases_dir, progress)
            return tag, root, rel["source"]
        except (SourceError, UsbError) as exc:
            errors.append(f"{label}：{exc}")
    raise UsbError("所有下载源都失败 —— " + "；".join(errors))


def list_removable_drives() -> List[Dict]:
    ps = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
          "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=2' | "
          "Select-Object DeviceID,VolumeName,FileSystem,Size,FreeSpace | ConvertTo-Json -Compress")
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20, creationflags=CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise UsbError("枚举 U 盘超时（超过 20 秒），请检查系统磁盘管理服务状态后重试。") from exc
    out = p.stdout.strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    return [dict(letter=str(d.get("DeviceID", "")).rstrip(":"), label=d.get("VolumeName") or "",
                 fs=d.get("FileSystem") or "", size=int(d.get("Size") or 0), free=int(d.get("FreeSpace") or 0))
            for d in data]


def find_drive(letter: str) -> Optional[Dict]:
    """Re-read the drive list and return the entry for this letter (None when it is gone)."""
    letter = letter.rstrip(":").upper()
    return next((d for d in list_removable_drives() if d["letter"].upper() == letter), None)


def format_fat32(letter: str) -> Tuple[int, str]:
    """Elevated Format-Volume. Destructive - the UI requires a typed confirmation first."""
    letter = letter.rstrip(":").upper()
    script = ("try {\n"
              f"  Format-Volume -DriveLetter {letter} -FileSystem FAT32 -NewFileSystemLabel NVUNLOCK "
              "-Force -Confirm:$false -ErrorAction Stop | Out-File -FilePath {OUT} -Encoding utf8\n"
              "  $global:NV_RC = 0\n"
              "} catch {\n"
              "  ($_ | Out-String) | Out-File -FilePath {OUT} -Encoding utf8\n"
              "  $global:NV_RC = 1\n"
              "}\n")
    return run_elevated_script(script, timeout=300)


def launch_make_usbroot(release_root: str, letter: str, family: str) -> None:
    """Open a visible PowerShell window running upstream's make-usbroot.ps1 with -InstallTo."""
    args = ["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-File",
            os.path.join(release_root, "make-usbroot.ps1"),
            "-InstallTo", f"{letter.rstrip(':').upper()}:\\", "-NoInstallPrompt"]
    if family and family != "auto":
        args += ["-Family", family]
    subprocess.Popen(args, cwd=release_root)


def verify_install(letter: str) -> Dict:
    root = f"{letter.rstrip(':').upper()}:\\"
    efi = os.path.join(root, "EFI", "BOOT", "BOOTX64.EFI")
    bins: List[str] = []
    if os.path.isdir(root):
        try:
            bins = [n for n in os.listdir(root) if n.lower().endswith(".bin")]
        except OSError:
            bins = []
    return dict(root=root, efi=os.path.isfile(efi), stick=os.path.isfile(os.path.join(root, "nvuu-stick.json")),
                bins=len(bins), ok=os.path.isfile(efi) and bool(bins))
