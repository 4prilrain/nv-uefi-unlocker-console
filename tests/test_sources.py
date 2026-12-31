"""Download-source tests: manifest parsing, channel selection and the GitHub fallback."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nv_gui import sources  # noqa: E402

MANIFEST = {
    "schema": 1,
    "versions": [
        {"tag": "v2.2.1", "prerelease": False,
         "files": {"nv-uefi-unlocker-v2.2.1.zip": {"sha256": "a" * 64, "size": 10},
                   "SHA256SUMS.2.2.1": {"sha256": "b" * 64, "size": 20}}},
        {"tag": "v2.3.0-rc7", "prerelease": True,
         "files": {"nv-uefi-unlocker-v2.3.0-rc7.zip": {"sha256": "c" * 64, "size": 30}}},
    ],
}
MIRROR = "https://gitee.com/o/r/raw/master/mirror"


class FakeHttp:
    """Serves the manifest or a GitHub payload and records the requested URLs."""

    def __init__(self, manifest=MANIFEST, github=None, fail=()):
        self.manifest, self.github, self.fail = manifest, github, set(fail)
        self.urls = []

    def __call__(self, url, timeout=30):
        self.urls.append(url)
        if any(token in url for token in self.fail):
            raise sources.SourceError("boom")
        if url.endswith("manifest.json"):
            return json.dumps(self.manifest).encode("utf-8")
        return json.dumps(self.github or {}).encode("utf-8")


class SourceTests(unittest.TestCase):
    def setUp(self):
        self._orig = sources.http_get
        sources.http_get = FakeHttp()

    def tearDown(self):
        sources.http_get = self._orig

    def test_stable_channel(self):
        rel = sources.gitee_release(MIRROR, "stable")
        self.assertEqual(rel["tag"], "v2.2.1")
        self.assertEqual(rel["source"], "Gitee 镜像")
        self.assertEqual(rel["assets"][0]["url"], f"{MIRROR}/v2.2.1/nv-uefi-unlocker-v2.2.1.zip")
        self.assertEqual(rel["assets"][0]["size"], 10)

    def test_prerelease_channel(self):
        rel = sources.gitee_release(MIRROR + "/", "prerelease")
        self.assertEqual(rel["tag"], "v2.3.0-rc7")

    def test_missing_channel(self):
        sources.http_get = FakeHttp(manifest={"versions": [MANIFEST["versions"][0]]})
        with self.assertRaises(sources.SourceError):
            sources.gitee_release(MIRROR, "prerelease")

    def test_unconfigured_mirror(self):
        original = sources.DEFAULT_MIRROR
        sources.DEFAULT_MIRROR = ""
        try:
            with self.assertRaises(sources.SourceError):
                sources.gitee_release("", "stable")
        finally:
            sources.DEFAULT_MIRROR = original

    def test_builtin_default_points_at_gitee(self):
        self.assertTrue(sources.DEFAULT_MIRROR.startswith("https://gitee.com/"))
        self.assertTrue(sources.PROJECT_URL.startswith("https://gitee.com/"))
        self.assertIn("/raw/", sources.DEFAULT_MIRROR)

    def test_falls_back_to_github(self):
        github = {"tag_name": "v9.9.9",
                  "assets": [{"name": "x.zip", "browser_download_url": "https://gh/x.zip", "size": 1}]}
        sources.http_get = FakeHttp(fail=("manifest.json",), github=github)
        rel = sources.release_meta(MIRROR, "stable")
        self.assertEqual(rel["source"], "GitHub")
        self.assertEqual(rel["tag"], "v9.9.9")

    def test_all_sources_fail(self):
        sources.http_get = FakeHttp(fail=("manifest.json", "api.github.com"))
        with self.assertRaises(sources.SourceError) as ctx:
            sources.release_meta(MIRROR, "stable")
        self.assertIn("Gitee 镜像", str(ctx.exception))
        self.assertIn("GitHub", str(ctx.exception))

    def test_project_url_derived_from_mirror(self):
        original, original_default = sources.PROJECT_URL, sources.DEFAULT_MIRROR
        sources.PROJECT_URL = ""
        try:
            self.assertEqual(sources.project_url(MIRROR), "https://gitee.com/o/r")
            sources.DEFAULT_MIRROR = ""
            self.assertEqual(sources.project_url(""), "")
        finally:
            sources.PROJECT_URL, sources.DEFAULT_MIRROR = original, original_default
        self.assertEqual(sources.project_url(MIRROR), sources.PROJECT_URL)


if __name__ == "__main__":
    unittest.main()
