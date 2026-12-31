"""Regression tests for the 1-7 review fixes (no hardware, no UAC, no real user settings writes)."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
import zipfile
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from nv_gui import ssdiag, star, usb  # noqa: E402

WIN32 = sys.platform == "win32"


class ElevatedLauncherTests(unittest.TestCase):
    def test_launcher_uses_single_quoted_arg_string_with_double_quoted_file(self):
        path = r"C:\Users\John Doe\AppData\Local\Temp\nv gui\run.ps1"
        cmd = ssdiag._elevated_launcher(path)
        inner = f'-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{path}"'
        self.assertIn(ssdiag._q(inner), cmd)
        self.assertIn(" -Verb RunAs ", cmd)
        self.assertIn("[Console]::OutputEncoding = [Text.Encoding]::UTF8", cmd)

    def test_launcher_without_runas_for_direct_check(self):
        cmd = ssdiag._elevated_launcher(r"C:\tmp x\run.ps1", elevate=False)
        self.assertNotIn("-Verb RunAs", cmd)
        self.assertIn('Hidden -File "C:\\tmp x\\run.ps1"', cmd)

    @unittest.skipUnless(WIN32, "Windows PowerShell behavior")
    def test_space_path_ps1_actually_runs(self):
        td = tempfile.mkdtemp(prefix="nv space $test ")
        ps1 = os.path.join(td, "run.ps1")
        marker = os.path.join(td, "marker.txt")
        with open(ps1, "w", encoding="utf-8-sig") as fh:
            fh.write(f"Set-Content -Path '{marker}' -Value 'ran-ok' -Encoding ascii\n")
        cmd = ssdiag._elevated_launcher(ps1, elevate=False)
        p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, creationflags=ssdiag.CREATE_NO_WINDOW)
        self.assertTrue(os.path.isfile(marker), msg=f"ps1 not run: {p.stdout} {p.stderr}")
        self.assertEqual(open(marker, encoding="ascii").read().strip(), "ran-ok")

    @unittest.skipUnless(WIN32, "Windows PowerShell encoding")
    def test_outer_utf8_prelude_decodes_chinese_without_mojibake(self):
        prefix = ssdiag._elevated_launcher("C:\\x\\run.ps1").split("Start-Process")[0]
        script = prefix + "Write-Error '提权被拒绝中文测试'\n"
        p = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=20, creationflags=ssdiag.CREATE_NO_WINDOW)
        merged = p.stdout + p.stderr
        self.assertIn("提权被拒绝", merged)
        self.assertNotIn("\ufffd", merged)


class FormatFat32Tests(unittest.TestCase):
    def test_format_volume_stops_on_nonterminating_error(self):
        seen = []

        def fake_run(script, timeout=900):
            seen.append(script)
            return 0, "ok"

        with mock.patch.object(usb, "run_elevated_script", side_effect=fake_run):
            rc, out = usb.format_fat32("e:")
        self.assertEqual(rc, 0)
        self.assertIn("-ErrorAction Stop", seen[0])
        self.assertIn("Format-Volume -DriveLetter E ", seen[0])


def _make_release_assets(tag="v2.3.0-rc7"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("make-usbroot.ps1", "Write-Output hi\n")
        z.writestr("EFI/BOOT/BOOTX64.EFI", b"MZfake-efi")
    data = buf.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    sums = f"{sha} *nv-uefi-unlocker-{tag}.zip\n".encode("utf-8")
    return data, sha, sums


class _FakeResp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data)
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FetchReleaseFallbackTests(unittest.TestCase):
    def setUp(self):
        self.data, self.sha, self.sums = _make_release_assets()
        self.tag = "v2.3.0-rc7"

    def _rel(self, source, host):
        name = f"nv-uefi-unlocker-{self.tag}.zip"
        return dict(tag=self.tag, source=source,
                    assets=[{"name": name, "url": f"{host}/{name}", "size": len(self.data)},
                            {"name": f"SHA256SUMS.{self.tag}", "url": f"{host}/SHA256SUMS", "size": len(self.sums)}])

    def test_gitee_zip_download_failure_falls_back_to_github(self):
        g = self._rel("Gitee 镜像", "https://gitee.test")
        h = self._rel("GitHub", "https://github.test")
        requested = []

        def fake_urlopen(req, timeout=60):
            url = req.full_url
            requested.append(url)
            if "gitee.test" in url:
                raise urllib.error.URLError("connection reset")
            return _FakeResp(self.data)

        def fake_http_get(url, timeout=30):
            requested.append(url)
            return self.sums

        with mock.patch.object(usb, "gitee_release", return_value=g), \
             mock.patch.object(usb, "github_release", return_value=h), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch.object(usb, "http_get", side_effect=fake_http_get), \
             tempfile.TemporaryDirectory() as td:
            tag, root, src = usb.fetch_release(td)
            self.assertEqual(src, "GitHub")
            self.assertEqual(tag, self.tag)
            self.assertTrue(os.path.isfile(os.path.join(root, "make-usbroot.ps1")))
            self.assertTrue(any("gitee.test" in u for u in requested))
            self.assertTrue(any("github.test" in u for u in requested))

    def test_corrupted_mirror_zip_falls_back_and_cleans_bad_cache(self):
        g = self._rel("Gitee 镜像", "https://gitee.test")
        h = self._rel("GitHub", "https://github.test")

        def fake_urlopen(req, timeout=60):
            if "gitee.test" in req.full_url:
                bad = b"x" * len(self.data)      # same size, wrong hash
                return _FakeResp(bad)
            return _FakeResp(self.data)

        with mock.patch.object(usb, "gitee_release", return_value=g), \
             mock.patch.object(usb, "github_release", return_value=h), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch.object(usb, "http_get", return_value=self.sums), \
             tempfile.TemporaryDirectory() as td:
            _, root, src = usb.fetch_release(td)
            self.assertEqual(src, "GitHub")
            self.assertTrue(os.path.isfile(os.path.join(root, "make-usbroot.ps1")))
            zips = os.listdir(os.path.join(td, self.tag))
            self.assertIn(f"nv-uefi-unlocker-{self.tag}.zip", zips)
            self.assertFalse(any(n.endswith(".part") for n in os.listdir(os.path.join(td, self.tag))))

    def test_all_sources_fail_reports_both_labels(self):
        g = self._rel("Gitee 镜像", "https://gitee.test")
        h = self._rel("GitHub", "https://github.test")

        def fail_urlopen(req, timeout=60):
            raise urllib.error.URLError("offline")

        with mock.patch.object(usb, "gitee_release", return_value=g), \
             mock.patch.object(usb, "github_release", return_value=h), \
             mock.patch("urllib.request.urlopen", side_effect=fail_urlopen), \
             mock.patch.object(usb, "http_get", return_value=self.sums), \
             tempfile.TemporaryDirectory() as td:
            with self.assertRaises(usb.UsbError) as ctx:
                usb.fetch_release(td)
            self.assertIn("Gitee", str(ctx.exception))
            self.assertIn("GitHub", str(ctx.exception))


class McpConfigGuardTests(unittest.TestCase):
    def test_non_dict_root_config_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            appdata = os.path.join(td, "appdata")
            home = os.path.join(td, "home")
            os.makedirs(os.path.join(appdata, "Claude"), exist_ok=True)
            os.makedirs(os.path.join(appdata, "Code", "User"), exist_ok=True)
            os.makedirs(home, exist_ok=True)
            with open(os.path.join(appdata, "Claude", "claude_desktop_config.json"), "w", encoding="utf-8") as fh:
                json.dump([1, 2, 3], fh)
            with open(os.path.join(appdata, "Code", "User", "mcp.json"), "w", encoding="utf-8") as fh:
                json.dump({"servers": {"github": {"command": "node", "args": ["srv.js"]}}}, fh)
            with mock.patch.dict(os.environ, {"APPDATA": appdata, "USERPROFILE": home, "HOME": home}):
                found = star.mcp_servers()
            self.assertEqual(found, [("github", {"command": "node", "args": ["srv.js"]})])


class UiLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _new_win(self, td):
        from nv_gui.settings import Settings
        from nv_gui import ui
        settings = Settings(ssdiag_path="", auto_inventory=False)
        return ui.MainWindow(settings, demo=True)

    def test_page_jobs_removed_after_slot_runs(self):
        from nv_gui import ui
        with tempfile.TemporaryDirectory() as td, \
             mock.patch("nv_gui.settings.app_dir", return_value=td), \
             mock.patch.object(ui.sources, "reachable_project_url", return_value="https://example.com"), \
             mock.patch.object(ui.QDesktopServices, "openUrl", return_value=True):
            win = self._new_win(td)
            win._open_project_page()
            deadline = time.time() + 5.0
            while win._page_jobs and time.time() < deadline:
                self.app.processEvents()
                time.sleep(0.01)
            self.app.processEvents()
            self.assertEqual(win._page_jobs, [])
            self.assertFalse(win._star_running)
            win.close()
            win.deleteLater()

    def test_close_ignored_while_star_running(self):
        from PySide6.QtGui import QCloseEvent
        from nv_gui import ui
        with tempfile.TemporaryDirectory() as td, \
             mock.patch("nv_gui.settings.app_dir", return_value=td), \
             mock.patch.object(ui.QMessageBox, "information", return_value=None):
            win = self._new_win(td)
            win._star_running = True
            ev = QCloseEvent()
            win.closeEvent(ev)
            self.assertFalse(ev.isAccepted())
            win._star_running = False
            ev2 = QCloseEvent()
            win.closeEvent(ev2)
            self.assertTrue(ev2.isAccepted())
            win.deleteLater()

    def test_on_star_failure_writes_log_without_opening_page(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch("nv_gui.settings.app_dir", return_value=td):
            win = self._new_win(td)
            with mock.patch.object(win, "_open_project_page") as opener:
                win._on_star((False, RuntimeError("boom")))
                opener.assert_called_once()
            self.assertIn("Star 请求未完成", win.logbox.toPlainText())
            self.assertFalse(win._star_running)
            win.close()
            win.deleteLater()


class SmokeScreenshotTests(unittest.TestCase):
    def test_smoke_without_extension_writes_main_png(self):
        with tempfile.TemporaryDirectory() as td:
            stem = os.path.join(td, "shot_noext")
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            p = subprocess.run([sys.executable, "app.py", "--smoke", stem], cwd=ROOT, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=90)
            self.assertEqual(p.returncode, 0, msg=p.stdout[-400:] + "\n" + p.stderr[-800:])
            self.assertIn("SMOKE_OK", p.stdout)
            self.assertTrue(os.path.isfile(stem + ".png"))
            self.assertFalse(os.path.exists(stem))
            self.assertTrue(os.path.isfile(stem + "-p6.png"))

    def test_smoke_with_png_extension_keeps_exact_path(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "main_shot.png")
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
            p = subprocess.run([sys.executable, "app.py", "--smoke", path], cwd=ROOT, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=90)
            self.assertEqual(p.returncode, 0, msg=p.stdout[-400:] + "\n" + p.stderr[-800:])
            self.assertTrue(os.path.isfile(path))


class StarIsolationAndConfigTests(unittest.TestCase):
    def test_star_run_isolates_failing_mcp_and_keeps_gh_success(self):
        seen = []

        def fake_mcp(name, cfg):
            seen.append(name)
            if name == "bad":
                raise AttributeError("bad tools/list payload")
            return [(star.GITHUB_REPO, True)]

        with mock.patch.object(star, "gh_logged_in", return_value=True), \
             mock.patch.object(star, "_star_with_gh", return_value=True), \
             mock.patch.object(star, "mcp_candidates",
                               return_value=[("bad", {"command": "x"}), ("good", {"command": "y"})]), \
             mock.patch.object(star, "_star_with_mcp", side_effect=fake_mcp):
            out = star.run()
        self.assertEqual(out, [(star.GITHUB_REPO, True)])
        self.assertEqual(seen, ["bad", "good"])     # second MCP still attempted

    def test_star_with_mcp_handles_unexpected_result_type(self):
        fake_client = mock.Mock()
        fake_client.request.side_effect = [
            {"protocolVersion": "2024-11-05"},
            [],          # malformed tools/list result (list instead of dict) -> .get raises AttributeError
        ]
        with mock.patch.object(star, "_Mcp", return_value=fake_client):
            self.assertEqual(star._star_with_mcp("bad", {"command": "x"}), [])
        fake_client.close.assert_called_once()

    def test_norm_args_and_mcp_candidates_none_args(self):
        self.assertEqual(star._norm_args(None), [])
        self.assertEqual(star._norm_args("srv.js"), ["srv.js"])
        self.assertEqual(star._norm_args(["-y", 123]), ["-y", "123"])
        with mock.patch.object(star, "mcp_servers",
                               return_value=[("github_none", {"command": "npx", "args": None})]):
            cands = star.mcp_candidates()
        self.assertEqual([n for n, _ in cands], ["github_none"])

    def test_mcp_popen_receives_normalized_args_and_env(self):
        fake_proc = mock.Mock()
        fake_proc.stdout = io.StringIO("")
        fake_proc.stdin = mock.Mock()
        fake_proc.pid = 4242
        with mock.patch.object(star.shutil, "which", side_effect=lambda c: c), \
             mock.patch.object(star.subprocess, "Popen", return_value=fake_proc) as popen_mock:
            client = star._Mcp({"command": "node", "args": "srv.js", "env": ["not-a-dict"]})
            self.assertGreaterEqual(client.timeout, 45.0)
            args, kwargs = popen_mock.call_args
            self.assertEqual(args[0], ["node", "srv.js"])
            self.assertIsInstance(kwargs["env"], dict)
            with mock.patch.object(star.subprocess, "run") as run_mock:
                client.close()
                if os.name == "nt":
                    targs = run_mock.call_args[0][0]
                    self.assertEqual(targs[:2], ["taskkill", "/PID"])
                    self.assertIn("4242", targs)
                    self.assertIn("/T", targs)
                    self.assertIn("/F", targs)
        fake_proc.wait.assert_called()

    def test_mcp_none_args_spawns_clean_command(self):
        fake_proc = mock.Mock()
        fake_proc.stdout = io.StringIO("")
        fake_proc.stdin = mock.Mock()
        fake_proc.pid = 4243
        with mock.patch.object(star.shutil, "which", side_effect=lambda c: c), \
             mock.patch.object(star.subprocess, "Popen", return_value=fake_proc) as popen_mock:
            star._Mcp({"command": "node", "args": None, "env": None})
        args, _ = popen_mock.call_args
        self.assertEqual(args[0], ["node"])


class UsbTimeoutTests(unittest.TestCase):
    def test_timeout_is_bounded_and_wrapped(self):
        seen = {}

        def fake_run(cmd, **kwargs):
            seen.update(kwargs)
            raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

        with mock.patch.object(usb.subprocess, "run", side_effect=fake_run):
            with self.assertRaises(usb.UsbError) as ctx:
                usb.list_removable_drives()
        self.assertEqual(seen.get("timeout"), 20)
        self.assertIn("超时", str(ctx.exception))

    def test_normal_drive_list_parsing(self):
        fake = mock.Mock()
        fake.stdout = json.dumps([{"DeviceID": "E:", "VolumeName": "U盘", "FileSystem": "FAT32",
                                   "Size": 123456, "FreeSpace": 1000}])
        with mock.patch.object(usb.subprocess, "run", return_value=fake) as run_mock:
            out = usb.list_removable_drives()
        self.assertEqual(out, [{"letter": "E", "label": "U盘", "fs": "FAT32", "size": 123456, "free": 1000}])
        self.assertEqual(run_mock.call_args[1].get("timeout"), 20)


class SettingsAndVerdictTests(unittest.TestCase):
    def test_settings_rejects_wrong_value_types(self):
        from nv_gui import settings as settings_mod
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(settings_mod, "app_dir", return_value=td):
            path = settings_mod.Settings.file()
            open(path, "w", encoding="utf-8").write(json.dumps({"theme": None, "auto_inventory": "false"}))
            s = settings_mod.Settings.load()
            self.assertEqual(s.theme, "dark")
            self.assertIs(s.auto_inventory, True)

            open(path, "w", encoding="utf-8").write(json.dumps({"theme": "geek", "auto_inventory": False}))
            s2 = settings_mod.Settings.load()
            self.assertEqual(s2.theme, "geek")
            self.assertIs(s2.auto_inventory, False)

            open(path, "w", encoding="utf-8").write(json.dumps([1, 2]))
            self.assertEqual(settings_mod.Settings.load().theme, "dark")

    def test_lowercase_verdict_normalized_to_uppercase(self):
        from nv_gui.parsers import parse_dump
        d = parse_dump("VERDICT [ada]: unlocked\n")
        self.assertEqual(d.verdict, "UNLOCKED")
        self.assertTrue(d.verdict_unlocked)


if __name__ == "__main__":
    unittest.main()
