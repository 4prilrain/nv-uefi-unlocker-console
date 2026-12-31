"""nv-unlocker-gui: a thin PySide6 shell around ssdiag."""
import os
import sys

__version__ = "1.0.0"


def resource_path(rel: str) -> str:
    """Absolute path to a bundled data file; works from source and from a PyInstaller one-file build."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *rel.split("/"))
