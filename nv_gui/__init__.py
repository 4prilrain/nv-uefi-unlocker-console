"""nv-unlocker-gui: a thin PySide6 shell around ssdiag."""
import os
import sys

__version__ = "1.0.0"

PROJECT_AUTHOR = "4prilrain"          # this console
UPSTREAM_AUTHOR = "physicsdolphin"    # author of nv-uefi-unlocker, which all unlock capability comes from


def resource_path(rel: str) -> str:
    """Absolute path to a bundled data file; works from source and from a PyInstaller one-file build."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *rel.split("/"))
