"""History store: every diagnosis is saved as JSON + raw log; Markdown export."""
from __future__ import annotations

import json
import os
import time
from typing import Dict, List, Optional

from .settings import Settings


def _paths(settings: Settings):
    return settings.history_dir, settings.logs_dir


def save(settings: Settings, kind: str, summary: Dict, raw: str) -> str:
    """Store one entry; returns its id (timestamp based, de-duplicated within the same second)."""
    hid, logs = _paths(settings)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = f"{stamp}-{kind}"
    n = 1
    while os.path.exists(os.path.join(hid, base + ".json")):
        base = f"{stamp}-{kind}-{n}"
        n += 1
    log_name = f"{base}.log"
    with open(os.path.join(logs, log_name), "w", encoding="utf-8") as fh:
        fh.write(raw)
    entry = dict(id=base, kind=kind, time=time.strftime("%Y-%m-%d %H:%M:%S"), log=log_name, summary=summary)
    with open(os.path.join(hid, base + ".json"), "w", encoding="utf-8") as fh:
        json.dump(entry, fh, ensure_ascii=False, indent=2)
    return base


def list_entries(settings: Settings) -> List[Dict]:
    """Newest first; incomplete or hand-edited files are skipped instead of breaking the window."""
    hid, _ = _paths(settings)
    out: List[Dict] = []
    for name in sorted(os.listdir(hid), reverse=True):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(hid, name), encoding="utf-8") as fh:
                entry = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("summary"), dict):
            continue
        if not all(k in entry for k in ("id", "kind", "time")):
            continue
        out.append(entry)
    return out


def delete(settings: Settings, entry_id: str) -> None:
    hid, logs = _paths(settings)
    for path in (os.path.join(hid, entry_id + ".json"), os.path.join(logs, entry_id + ".log")):
        try:
            os.remove(path)
        except OSError:
            pass


def raw_log(settings: Settings, entry: Dict) -> str:
    _, logs = _paths(settings)
    try:
        with open(os.path.join(logs, entry.get("log", "")), encoding="utf-8-sig", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def _fmt_matrix(mx: Optional[Dict]) -> List[str]:
    if not mx:
        return ["（无矩阵数据）"]
    lines = [f"芯片 {mx.get('die', '?')} · {mx.get('gpc_count')} GPC × {mx.get('tpc_per_gpc')} TPC × {mx.get('sm_per_tpc')} SM",
             "", "```text"]
    for i, row in enumerate(mx.get("rows", [])):
        lines.append(f"GPC{i}  " + " ".join(f"[{c:>3}]" for c in row))
    lines.append("```")
    return lines


def export_markdown(settings: Settings, entry: Dict, path: str) -> None:
    s = entry.get("summary", {})
    lines = ["# nv-uefi-unlocker-console 诊断报告", "",
             f"- 时间：{entry.get('time', '')}", f"- 类型：{entry.get('kind', '')}"]
    # inventory entries store the inventory at the top level; dumps nest it; write entries only carry one GPU
    inv = s.get("inventory") if isinstance(s.get("inventory"), dict) else (s if "gpus" in s or "platform" in s else {})
    for key, label in (("os", "系统"), ("cpu", "CPU"), ("board", "主板"), ("bios", "BIOS"), ("version", "ssdiag")):
        if inv.get(key):
            lines.append(f"- {label}：{inv[key]}")
    gpus = inv.get("gpus") or ([s["gpu"]] if isinstance(s.get("gpu"), dict) else [])
    for g in gpus:
        lines += ["", "## 显卡", "",
                  f"- 名称：{g.get('name', '')}",
                  f"- 设备：{g.get('vendor_id')}:{g.get('device_id')} · SUBSYS {g.get('subsys')} · BDF {g.get('bdf')}",
                  f"- 家族：{g.get('family')} ({g.get('arch')}) · 准入：{'IN-SCOPE' if g.get('in_scope') else 'OUT-OF-SCOPE' if g.get('in_scope') is False else '未知'}",
                  f"- VBIOS：{g.get('vbios')} · 驱动：{g.get('driver')} ({g.get('driver_full')})",
                  f"- RTD3：{g.get('rtd3')}"]
    p = inv.get("platform", {})
    if p:
        lines += ["", "## 平台前置", "",
                  f"- Secure Boot：{p.get('secure_boot')}", f"- HVCI：{p.get('hvci')}（runtime：{p.get('hvci_runtime')}）",
                  f"- 驱动黑名单：{p.get('blocklist')}", f"- Secure Launch：{p.get('secure_launch')}"]
        for a in p.get("advisories", []):
            lines.append(f"- 提示：{a}")
    if "rc" in s:
        lines += ["", "## 写操作结果", "", f"- 退出码：{s.get('rc')}"]
        tail = s.get("tail")
        if tail:
            lines += ["", "```text", tail, "```"]
    if s.get("matrix") or s.get("ss0"):
        lines += ["", "## 深度诊断（只读寄存器转储）", "",
                  f"- SS0：0x{s.get('ss0')} · SS1：0x{s.get('ss1')} · READOUT_1：0x{s.get('readout1')}",
                  f"- FEAT PLM：0x{s.get('feat_plm')} · RECONFIG PLM：0x{s.get('reconfig_plm')}",
                  f"- 判定：{s.get('verdict_family')} / {s.get('verdict')}",
                  f"- Canary：{s.get('canary_a')} / {s.get('canary_b')}", ""]
        lines += _fmt_matrix(s.get("matrix"))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
