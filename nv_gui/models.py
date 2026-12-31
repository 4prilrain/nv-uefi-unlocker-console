"""Data models for parsed ssdiag output. Pure dataclasses, no Qt imports."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional


@dataclass
class GpuInfo:
    index: int
    name: str = ""
    vendor_id: str = "10de"
    device_id: str = ""          # e.g. "2783"
    subsys: str = ""
    bdf: str = ""
    family: str = ""             # ad10x / ga10x / tu10x / tu11x
    arch: str = ""               # Ada / Ampere / Turing
    in_scope: Optional[bool] = None
    vbios: str = ""
    driver: str = ""             # marketing version, e.g. 621.47
    driver_full: str = ""        # WDDM version, e.g. 32.0.16.2147
    gsp: str = ""
    rtd3: str = ""               # absent / 0x0 / 0x1
    power_mapping: str = ""

    @property
    def select_id(self) -> str:
        """Value for ssdiag --select (accepts vendor:device shorthand)."""
        return f"{self.vendor_id}:{self.device_id}" if self.device_id else ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PlatformInfo:
    secure_boot: Optional[str] = None
    hvci: Optional[str] = None
    hvci_runtime: Optional[str] = None
    blocklist: Optional[str] = None
    secure_launch: Optional[str] = None
    vbs: Optional[str] = None
    advisories: List[str] = field(default_factory=list)
    advisory_clean: Optional[bool] = None   # True when ssdiag reports no known cautions

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Inventory:
    version: str = ""
    os: str = ""
    cpu: str = ""
    board: str = ""
    bios: str = ""
    gpus: List[GpuInfo] = field(default_factory=list)
    platform: PlatformInfo = field(default_factory=PlatformInfo)
    raw: str = ""

    def to_dict(self) -> dict:
        return dict(version=self.version, os=self.os, cpu=self.cpu, board=self.board, bios=self.bios,
                    gpus=[g.to_dict() for g in self.gpus], platform=self.platform.to_dict())

    def gpu(self, index: int) -> Optional[GpuInfo]:
        for g in self.gpus:
            if g.index == index:
                return g
        return None


@dataclass
class TpcMatrix:
    die: str = ""
    gpc_count: int = 0
    tpc_per_gpc: int = 0
    sm_per_tpc: int = 2
    rows: List[List[str]] = field(default_factory=list)   # per GPC: "ON" / "OFF" / "REC" / "DEF" / "??"

    @property
    def total_tpc(self) -> int:
        return sum(len(r) for r in self.rows)

    @property
    def active_tpc(self) -> int:
        return sum(1 for r in self.rows for c in r if c == "ON")

    @property
    def rec_tpc(self) -> int:
        return sum(1 for r in self.rows for c in r if c == "REC")

    @property
    def off_tpc(self) -> int:
        return sum(1 for r in self.rows for c in r if c == "OFF")

    @property
    def def_tpc(self) -> int:
        return sum(1 for r in self.rows for c in r if c == "DEF")

    @property
    def total_sm(self) -> int:
        return self.total_tpc * self.sm_per_tpc

    @property
    def active_sm(self) -> int:
        return self.active_tpc * self.sm_per_tpc

    @property
    def reclaimable_sm(self) -> int:
        return self.rec_tpc * self.sm_per_tpc

    def to_dict(self) -> dict:
        return dict(die=self.die, gpc_count=self.gpc_count, tpc_per_gpc=self.tpc_per_gpc,
                    sm_per_tpc=self.sm_per_tpc, rows=self.rows)


@dataclass
class DumpInfo:
    inventory: Inventory = field(default_factory=Inventory)
    matrix: Optional[TpcMatrix] = None
    ss0: Optional[str] = None            # hex without 0x
    ss1: Optional[str] = None
    feat_plm: Optional[str] = None       # 0x823804 gate
    reconfig_plm: Optional[str] = None   # 0x8200d8 gate (needed by --ovr-race)
    readout1: Optional[str] = None
    verdict_family: str = ""
    verdict: str = ""                    # UNLOCKED / NOT_UNLOCKED / ...
    canary_a: Optional[str] = None
    canary_b: Optional[str] = None
    raw: str = ""

    @staticmethod
    def _hex_is(value: Optional[str], target: int) -> bool:
        """Compare a captured hex string numerically (ssdiag prints zero-padded values)."""
        try:
            return int((value or "").strip(), 16) == target
        except ValueError:
            return False

    @property
    def ss_unlocked(self) -> bool:
        """SS overrides live: SS0 == 0x88888888 and SS1 == 0x8 (read back from the card)."""
        return self._hex_is(self.ss0, 0x88888888) and self._hex_is(self.ss1, 0x8)

    @property
    def feat_gate_open(self) -> bool:
        return self._hex_is(self.feat_plm, 0xFFFFFFFF)

    @property
    def reconfig_gate_open(self) -> bool:
        return self._hex_is(self.reconfig_plm, 0xFFFFFFFF)

    @property
    def verdict_unlocked(self) -> bool:
        return self.verdict == "UNLOCKED"

    @property
    def unlocked(self) -> bool:
        """Read-back shows the overrides, or ssdiag's own verdict says unlocked."""
        return self.ss_unlocked or self.verdict_unlocked

    @property
    def canary_cleared(self) -> bool:
        return self._hex_is(self.canary_a, 0) and self._hex_is(self.canary_b, 0)

    def to_dict(self) -> dict:
        return dict(inventory=self.inventory.to_dict(),
                    matrix=self.matrix.to_dict() if self.matrix else None,
                    ss0=self.ss0, ss1=self.ss1, feat_plm=self.feat_plm, reconfig_plm=self.reconfig_plm,
                    readout1=self.readout1, verdict_family=self.verdict_family, verdict=self.verdict,
                    canary_a=self.canary_a, canary_b=self.canary_b)
