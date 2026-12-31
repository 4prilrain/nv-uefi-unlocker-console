"""Application settings and on-disk locations."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass


def app_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "nv-uefi-unlocker-console")


def _sub(name: str) -> str:
    path = os.path.join(app_dir(), name)
    os.makedirs(path, exist_ok=True)
    return path


@dataclass
class Settings:
    ssdiag_path: str = ""
    theme: str = "dark"          # dark | light | geek | system
    family: str = "auto"         # auto | 16 | 20 | 30 | 40 | all  (make-usbroot -Family)
    auto_inventory: bool = True
    mirror_url: str = ""         # release 镜像地址；留空则用内置默认（sources.DEFAULT_MIRROR）
    channel: str = "stable"      # stable | prerelease
    star_asked: bool = False     # the post-diagnosis star request was already shown once

    @classmethod
    def file(cls) -> str:
        return os.path.join(app_dir(), "settings.json")

    @classmethod
    def load(cls) -> "Settings":
        try:
            with open(cls.file(), encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                return cls()
            defaults = asdict(cls())
            known = {k: v for k, v in ((k, data.get(k)) for k in defaults)
                     if k in data and type(v) is type(defaults[k])}
            return cls(**known)
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        os.makedirs(app_dir(), exist_ok=True)
        tmp = self.file() + ".tmp"      # atomic replace: a crash mid-write cannot leave broken JSON
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(asdict(self), fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.file())

    @property
    def logs_dir(self) -> str:
        return _sub("logs")

    @property
    def history_dir(self) -> str:
        return _sub("history")

    @property
    def releases_dir(self) -> str:
        return _sub("releases")
