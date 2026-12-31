"""Tolerant parsers for ssdiag text output.

Design rules:
- Parse on machine tokens (hex values, [ON]/[OFF]/[REC]/[DEF], 10de:xxxx, GPCn rows, VERDICT ...)
  so both the upstream English build and the Chinese-localized fork build parse the same way.
- Everything is best-effort: a missing field stays None/"" and the UI falls back to the raw log.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from .models import DumpInfo, GpuInfo, Inventory, PlatformInfo, TpcMatrix

RE_INV_HEADER = re.compile(r"ssdiag inventory v([\d.]+)", re.I)
RE_GPU_LINE = re.compile(r"^\s*GPU\s+(\d+)\s*([^:：]{0,24}?)\s*[:：]\s*(.*)$")
RE_VENDOR = re.compile(r"\b([0-9a-f]{4}):([0-9a-f]{4})\b", re.I)
RE_SUBSYS = re.compile(r"SUBSYS\s+([0-9a-fA-F]{8})")
RE_BDF = re.compile(r"BDF\s+([0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7])")
RE_SCOPE = re.compile(r"\b(IN-SCOPE|OUT-OF-SCOPE)\b")
RE_FAMILY = re.compile(r"\b([a-z]{2}\d{2,3}x)\s*[（(]\s*([A-Za-z]+)\s*[)）]", re.I)
RE_VBIOS = re.compile(r"\b(\d{2}\.\d{2}\.\d{2}\.\d{2}\.[0-9a-fA-F]{2})\b")
RE_DRIVER = re.compile(r"\b(\d+\.\d+\.\d+\.\d+)\s*[（(]\s*(\d+\.\d+)\s*[)）]")
RE_RTD3 = re.compile(r"EnableRuntimePowerManagement\s*=\s*([^\s;)，,]+)", re.I)
RE_GSP = re.compile(r"EnableGpuFirmware\s+([^\s;)，,]+(?:\s*[（(][^)）]*[)）])?)", re.I)
RE_LABEL = re.compile(r"^\s*(OS|CPU|BOARD|BIOS)\s*[:：]\s*(.+?)\s*$")

RE_SS_PAIR = re.compile(r"SS0=0x([0-9a-f]+)\s+SS1=0x([0-9a-f]+)", re.I)
RE_SS0 = re.compile(r"\bSS0=0x([0-9a-f]+)", re.I)
RE_SS1 = re.compile(r"\bSS1=0x([0-9a-f]+)", re.I)
RE_FEAT_PLM = re.compile(r"FEAT_PLM=0x([0-9a-f]+)", re.I)
RE_PLM_823804 = re.compile(r"0x00823804\s*=\s*0x([0-9a-f]+)", re.I)
RE_PLM_8200D8 = re.compile(r"0x008200d8\s*=\s*0x([0-9a-f]+)", re.I)
RE_READOUT = re.compile(r"READOUT_1=0x([0-9a-f]+)", re.I)
RE_VERDICT = re.compile(r"VERDICT\s*\[([^\]]+)\]\s*[:：]\s*([A-Z_]+)", re.I)
RE_CANARY = re.compile(r"CANARY_A/B[^=\n]*=\s*(0x[0-9a-f]+)\s*/\s*(0x[0-9a-f]+)", re.I)
RE_DIE = re.compile(
    r"([A-Z]{2}\d{3})\s*[（(]PMC_BOOT_0=0x[0-9a-f]+\s+die=0x[0-9a-f]+[;；]\s*(\d+)\s*GPC\s*x\s*(\d+)\s*TPC\s*x\s*(\d+)\s*SM",
    re.I)
RE_GPC_ROW = re.compile(r"^\s*GPC(\d+)\s+((?:\[\s*[A-Za-z?]{2,3}\s*\]\s*)+)", re.M)
RE_CELL = re.compile(r"\[\s*([A-Za-z?]{2,3})\s*\]")


def _find(text: str, pattern: str) -> Optional[str]:
    m = re.search(pattern, text, re.I | re.M)
    return m.group(1).strip() if m else None


def _classify(key: str, rest: str) -> str:
    low = rest.lower()
    if RE_VENDOR.search(rest) or key == "pci":
        return "pci"
    if RE_SCOPE.search(rest) or "family" in key or "家族" in key:
        return "family"
    if "vbios" in key or "vbios" in low or RE_VBIOS.search(rest):
        return "vbios"
    if RE_RTD3.search(rest) or "rtd3" in key:
        return "rtd3"
    if RE_DRIVER.search(rest) or "driver" in key or "驱动" in key:
        return "driver"
    if "power" in key or "电源" in key:
        return "power"
    return "name"


def parse_inventory(text: str) -> Inventory:
    inv = Inventory(raw=text)
    m = RE_INV_HEADER.search(text)
    if m:
        inv.version = m.group(1)
    gpus: Dict[int, GpuInfo] = {}
    for line in text.splitlines():
        lm = RE_LABEL.match(line)
        if lm:
            key, val = lm.group(1).upper(), lm.group(2)
            if key == "OS" and not inv.os:
                inv.os = val
            elif key == "CPU" and not inv.cpu:
                inv.cpu = val
            elif key == "BOARD" and not inv.board:
                inv.board = val
            elif key == "BIOS" and not inv.bios:
                inv.bios = val
            continue
        gm = RE_GPU_LINE.match(line)
        if not gm:
            continue
        idx = int(gm.group(1))
        key, rest = gm.group(2).strip().lower(), gm.group(3).strip()
        gpu = gpus.setdefault(idx, GpuInfo(index=idx))
        kind = _classify(key, rest)
        if kind == "pci":
            vm = RE_VENDOR.search(rest)
            if vm:
                gpu.vendor_id, gpu.device_id = vm.group(1).lower(), vm.group(2).lower()
            sm = RE_SUBSYS.search(rest)
            if sm:
                gpu.subsys = sm.group(1).upper()
            bm = RE_BDF.search(rest)
            if bm:
                gpu.bdf = bm.group(1).lower()
        elif kind == "family":
            scope = RE_SCOPE.search(rest)
            gpu.in_scope = scope.group(1) == "IN-SCOPE" if scope else None
            head = rest[:scope.start()] if scope else rest
            fm = RE_FAMILY.search(head)
            if fm:
                gpu.family, gpu.arch = fm.group(1).lower(), fm.group(2)
        elif kind == "vbios":
            vm = RE_VBIOS.search(rest)
            if vm:
                gpu.vbios = vm.group(1)
        elif kind == "rtd3":
            rm = RE_RTD3.search(rest)
            if rm:
                gpu.rtd3 = rm.group(1)
        elif kind == "driver":
            dm = RE_DRIVER.search(rest)
            if dm:
                gpu.driver_full, gpu.driver = dm.group(1), dm.group(2)
            gs = RE_GSP.search(rest)
            if gs:
                gpu.gsp = gs.group(1)
        elif kind == "power":
            gpu.power_mapping = rest
        elif kind == "name" and not gpu.name:
            gpu.name = rest
    inv.gpus = [gpus[k] for k in sorted(gpus)]

    p = PlatformInfo()
    p.secure_boot = _find(text, r"(?:Secure Boot|安全启动)[^=\n]*=\s*([^\r\n]+)")
    p.hvci = _find(text, r"core isolation\s*[（(]HVCI[)）][^=\n]*=\s*([^\r\n]+)")
    p.hvci_runtime = _find(text, r"HVCI runtime[^=\n]*=\s*([^\r\n]+)")
    p.blocklist = _find(text, r"vulnerable-driver blocklist\s*=\s*([^\r\n]+)")
    p.secure_launch = _find(text, r"Secure Launch[^=\n]*=\s*([^\r\n]+)")
    p.vbs = _find(text, r"VBS status[^=\n]*=\s*([^\r\n]+)")
    for line in text.splitlines():
        s = line.strip()
        if re.match(r"^(ADVISORY|注意|警告)\b", s):
            if re.search(r"none of the known|无已知|没有已知", s, re.I):
                p.advisory_clean = True
            else:
                p.advisories.append(s)
                p.advisory_clean = False
    inv.platform = p
    return inv


def _norm_cell(raw: str) -> str:
    c = raw.strip().upper()
    return c if c in ("ON", "OFF", "REC", "DEF") else "??"


def parse_matrix(text: str) -> Optional[TpcMatrix]:
    rows: Dict[int, List[str]] = {}
    for m in RE_GPC_ROW.finditer(text):
        idx = int(m.group(1))
        cells = [_norm_cell(c) for c in RE_CELL.findall(m.group(2))]
        if cells:
            rows[idx] = cells
    if not rows:
        return None
    mx = TpcMatrix()
    dm = RE_DIE.search(text)
    if dm:
        mx.die = dm.group(1).upper()
        mx.gpc_count, mx.tpc_per_gpc, mx.sm_per_tpc = int(dm.group(2)), int(dm.group(3)), int(dm.group(4))
    # Never let the die geometry hide parsed rows, and never let a short row shrink the totals:
    # missing cells stay "??" (unknown) so they count as present but inactive.
    mx.gpc_count = max(mx.gpc_count, max(rows) + 1)
    mx.tpc_per_gpc = max(mx.tpc_per_gpc, max(len(v) for v in rows.values()))
    mx.rows = [(rows.get(i, []) + ["??"] * (mx.tpc_per_gpc - len(rows.get(i, []))))[:mx.tpc_per_gpc]
               for i in range(mx.gpc_count)]
    return mx


def parse_dump(text: str) -> DumpInfo:
    d = DumpInfo(raw=text)
    d.inventory = parse_inventory(text)
    d.matrix = parse_matrix(text)
    m = RE_SS_PAIR.search(text)
    if m:
        d.ss0, d.ss1 = m.group(1).lower(), m.group(2).lower()
    else:  # tolerate SS0 / SS1 printed apart from each other
        s0, s1 = RE_SS0.search(text), RE_SS1.search(text)
        d.ss0 = s0.group(1).lower() if s0 else None
        d.ss1 = s1.group(1).lower() if s1 else None
    d.feat_plm = (_find(text, RE_FEAT_PLM.pattern) or _find(text, RE_PLM_823804.pattern))
    d.reconfig_plm = _find(text, RE_PLM_8200D8.pattern)
    d.readout1 = _find(text, RE_READOUT.pattern)
    vm = RE_VERDICT.search(text)
    if vm:
        d.verdict_family, d.verdict = vm.group(1), vm.group(2).upper()
    cm = RE_CANARY.search(text)
    if cm:
        d.canary_a, d.canary_b = cm.group(1).lower(), cm.group(2).lower()
    if d.feat_plm:
        d.feat_plm = d.feat_plm.lower()
    if d.reconfig_plm:
        d.reconfig_plm = d.reconfig_plm.lower()
    return d
