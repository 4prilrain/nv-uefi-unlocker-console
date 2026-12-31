"""Blocking ssdiag runner: unelevated (plain subprocess) and elevated (UAC) runs.

All functions here block; the UI calls them from worker threads.
The GUI never touches GPU registers itself - every read and write goes through ssdiag.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from typing import List, Optional, Tuple

from . import resource_path
from .models import DumpInfo, Inventory
from .parsers import parse_dump, parse_inventory

CREATE_NO_WINDOW = 0x08000000

# PowerShell 5.1 decodes native command output with the console's OEM code page, which mangles
# ssdiag's UTF-8 Chinese text; force UTF-8 on both sides before anything runs.
PS_PRELUDE = ("$ErrorActionPreference = 'Continue'\n"
              "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
              "$OutputEncoding = [Text.Encoding]::UTF8\n"
              "$global:NV_RC = $null\n")


class SsdiagError(RuntimeError):
    pass


def _q(s: str) -> str:
    """PowerShell single-quoted literal."""
    return "'" + s.replace("'", "''") + "'"


def read_text_auto(path: str) -> str:
    """Read a text file, auto-detecting UTF-16 (PowerShell Out-File) vs UTF-8.

    Retries briefly: a file just written by the elevated process can still be locked by AV/indexer.
    """
    last: Optional[OSError] = None
    for attempt in range(5):
        try:
            with open(path, "rb") as fh:
                head = fh.read(2)
            enc = "utf-16" if head in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
            with open(path, encoding=enc, errors="replace") as fh:
                return fh.read()
        except PermissionError as exc:
            last = exc
            time.sleep(0.4 * (attempt + 1))
    raise SsdiagError(f"无法读取提权进程的输出文件 {path}：{last}")


def _make_workdir() -> str:
    """Temp dir whose ACLs stay readable for this (non-elevated) process after an elevated run.

    tempfile.mkdtemp() gives the directory SYSTEM/Administrators/OWNER RIGHTS only - no inheritable ACE
    for the current user - so files written into it by the elevated PowerShell inherit nothing that the
    non-elevated GUI can read, and reading them back fails with PermissionError. A plain os.mkdir()
    inherits %TEMP%'s ACEs (SYSTEM, Administrators, current user) and keeps the hand-back readable.
    """
    base = tempfile.gettempdir()
    while True:
        path = os.path.join(base, "nv-gui-" + uuid.uuid4().hex[:8])
        try:
            os.mkdir(path)
            return path
        except FileExistsError:
            continue


def require_exe(path: str) -> str:
    if not path or not os.path.isfile(path):
        raise SsdiagError("未设置 ssdiag.exe 路径，或文件不存在。请到「设置」里指定。")
    return path


def run_unelevated(exe: str, args: List[str], timeout: int = 180) -> Tuple[int, str, str]:
    p = subprocess.run([require_exe(exe), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout,
                       creationflags=CREATE_NO_WINDOW)
    return p.returncode, p.stdout, p.stderr


def _elevated_launcher(ps1_path: str, elevate: bool = True) -> str:
    """Outer PowerShell command launching run.ps1.

    Passes -ArgumentList as ONE pre-quoted string (PowerShell 5.1 joins string[] without
    quoting elements, which splits paths containing spaces). Output is forced to UTF-8 to
    match subprocess.run's decoding on Chinese (GBK/OEM 936) Windows.
    """
    runas = " -Verb RunAs" if elevate else ""
    inner = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{ps1_path}"'
    return ("[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
            "$OutputEncoding = [Text.Encoding]::UTF8\n"
            f"Start-Process powershell.exe{runas} -Wait -PassThru -ArgumentList {_q(inner)} | Out-Null\n")


def run_elevated_script(script: str, timeout: int = 900) -> Tuple[int, str]:
    """Run a PowerShell script body elevated (UAC prompt) and return (exit code, merged output).

    The script may write its own output to the file literal {OUT} and may set $global:NV_RC
    to override the exit code (otherwise the last native exit code is used). PowerShell-level
    failures are captured into {OUT} as well, so the caller never gets a silent empty result.
    """
    tmp = _make_workdir()
    keep = False
    try:
        ps1 = os.path.join(tmp, "run.ps1")
        out = os.path.join(tmp, "out.txt")
        code = os.path.join(tmp, "code.txt")
        body = (PS_PRELUDE
                + "try {\n" + script.replace("{OUT}", _q(out)) + "\n} catch {\n"
                + f"  ($_ | Out-String) | Out-File -FilePath {_q(out)} -Append -Encoding utf8\n"
                + "  $global:NV_RC = 1\n}\n"
                "if ($null -eq $global:NV_RC) { $global:NV_RC = $LASTEXITCODE }\n"
                "if ($null -eq $global:NV_RC) { $global:NV_RC = 0 }\n"   # nothing ran and nothing threw
                f"Set-Content -Path {_q(code)} -Value $global:NV_RC -Encoding ascii\n")
        with open(ps1, "w", encoding="utf-8-sig") as fh:
            fh.write(body)
        launcher = _elevated_launcher(ps1)
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-Command", launcher],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=timeout, creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            keep = True    # the elevated child may still be running and writing into tmp
            return 1, (f"提权进程超过 {timeout} 秒没有结束，已停止等待。它可能仍在后台运行，"
                       f"请在任务管理器里确认后再重试。临时文件保留在 {tmp}")
        text = read_text_auto(out) if os.path.exists(out) else ""
        if not os.path.exists(code):
            msg = (p.stdout + p.stderr).strip() or "提权被拒绝，或进程没有运行。"
            return 1, msg + ("\n" + text if text else "")
        with open(code, encoding="ascii", errors="replace") as fh:
            rc = int((fh.read().strip() or "1"))
        return rc, text
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)


def run_elevated(exe: str, args: List[str], timeout: int = 900) -> Tuple[int, str]:
    """Run ssdiag elevated; stdout and stderr are merged into one text."""
    exe = require_exe(exe)
    argline = " ".join(_q(a) for a in args)
    script = f"& {_q(exe)} {argline} 2>&1 | Out-File -FilePath {{OUT}} -Encoding utf8"
    return run_elevated_script(script, timeout=timeout)


def ssdiag_version(exe: str) -> str:
    rc, out, _ = run_unelevated(exe, ["--help"], timeout=60)
    first = out.splitlines()[0] if out.splitlines() else ""
    return first.strip() or f"ssdiag (exit {rc})"


def inventory(exe: str) -> Inventory:
    """Unelevated, read-only hardware inventory."""
    rc, out, err = run_unelevated(exe, ["--inventory"])
    if rc != 0 and not out.strip():
        raise SsdiagError(f"ssdiag --inventory 失败（退出码 {rc}）：{err.strip()[:400]}")
    return parse_inventory(out)


def dump(exe: str, select_id: str) -> DumpInfo:
    """Elevated read-only register dump (loads the signed pmxdrv for the duration of the probe)."""
    rc, out = run_elevated(exe, ["--select", select_id])
    if "admin required" in out.lower() or "需要管理员" in out:
        raise SsdiagError("需要管理员权限，请在 UAC 弹窗中点「是」。")
    if rc != 0 and "VERDICT" not in out and "TPC" not in out:
        if not out.strip():
            raise SsdiagError("没有拿到 ssdiag 的输出：可能拒绝了 UAC 弹窗，或 ssdiag 被安全软件拦截。")
        raise SsdiagError(f"只读诊断失败（退出码 {rc}）：{out.strip()[-400:]}")
    return parse_dump(out)


def reapply(exe: str, select_id: str) -> Tuple[int, str]:
    """Elevated: re-apply SS0/SS1 overrides (separate-lock method). Writes GPU registers."""
    return run_elevated(exe, ["--reapply", "--select", select_id])


def ovr_race(exe: str, select_id: str) -> Tuple[int, str]:
    """Elevated: timed OVR race to reclaim plain [REC] TPCs on Ada. Writes GPU registers."""
    return run_elevated(exe, ["--ovr-race", "--sync-wpr", "--select", select_id])


def find_ssdiag() -> Optional[str]:
    """Best-effort discovery of a locally available ssdiag binary (installed next to the exe, or bundled)."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.join(os.path.dirname(sys.executable), "tools", "ssdiag", "ssdiag.exe"))
    candidates.append(resource_path("tools/ssdiag/ssdiag.exe"))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return shutil.which("ssdiag.exe") or shutil.which("ssdiag")
