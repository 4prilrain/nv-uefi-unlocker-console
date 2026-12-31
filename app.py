"""Entry point.

  python app.py                 normal launch
  python app.py --ssdiag X.exe  launch with an explicit ssdiag binary
  python app.py --smoke [png]   sample-data smoke test (optionally saves screenshots)
"""
import argparse
import os
import sys


def _hide_own_console():
    """Hide the console window when this process owns it (double-click / Start-Process launch).

    A console shared with a shell (`python app.py` typed in a terminal) is left alone.
    """
    if sys.platform != "win32" or "--smoke" in sys.argv:
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        hwnd = k32.GetConsoleWindow()
        if not hwnd:
            return
        if k32.GetConsoleProcessList((ctypes.c_ulong * 4)(), 4) == 1:
            ctypes.windll.user32.ShowWindow(hwnd, 0)      # SW_HIDE
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ssdiag", help="path to ssdiag.exe")
    ap.add_argument("--theme", choices=["dark", "light", "geek", "system"], help="override the saved theme")
    ap.add_argument("--smoke", nargs="?", const="", default=None, help="sample-data smoke test; optional PNG path")
    args = ap.parse_args()
    smoke = args.smoke is not None
    if not smoke:
        _hide_own_console()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from nv_gui import resource_path, ssdiag
    from nv_gui.parsers import parse_dump, parse_inventory
    from nv_gui.settings import Settings
    from nv_gui.ui import MainWindow

    app = QApplication(sys.argv)
    icon_path = resource_path("assets/icon.png")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    settings = Settings.load()
    if args.ssdiag:
        settings.ssdiag_path = args.ssdiag
    elif not settings.ssdiag_path or not os.path.isfile(settings.ssdiag_path):
        # a saved path goes stale (temp downloads, moved installs): fall back to the bundled binary
        settings.ssdiag_path = ssdiag.find_ssdiag() or settings.ssdiag_path
    if args.theme:
        settings.theme = args.theme
    win = MainWindow(settings, demo=smoke)

    if not smoke:
        win.show()
        return app.exec()

    with open(resource_path("tests/fixtures/inventory_sample.txt"), encoding="utf-8-sig") as fh:
        inv = parse_inventory(fh.read())
    with open(resource_path("tests/fixtures/dump_sample.txt"), encoding="utf-8-sig") as fh:
        dump = parse_dump(fh.read())
    win.load_sample(inv, dump)
    win.ensurePolished()
    app.processEvents()
    try:
        win.usb_refresh_drives()
    except Exception as exc:  # noqa: BLE001 - smoke must not fail on environment quirks
        print("usb_refresh_drives:", exc)
    for i in range(win.nav.count()):
        win.nav.setCurrentRow(i)
        app.processEvents()
        if args.smoke:
            stem, ext = os.path.splitext(args.smoke)
            win.grab().save(f"{stem}-p{i}{ext or '.png'}")
    win.nav.setCurrentRow(0)
    app.processEvents()
    if args.smoke:
        _, ext = os.path.splitext(args.smoke)
        out_path = args.smoke if ext else args.smoke + ".png"
        if not win.grab().save(out_path):
            print(f"保存主截图失败：{out_path}", file=sys.stderr)
            return 1
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
