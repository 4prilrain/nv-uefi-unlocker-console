"""Star helper tests: detection and result aggregation (no network, no real tools)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nv_gui import star  # noqa: E402


class TokenTests(unittest.TestCase):
    def test_gh_token_requires_cli(self):
        original_which, original_run = star.shutil.which, star._run
        try:
            star.shutil.which = lambda name: None
            self.assertIsNone(star.gh_token())
            star.shutil.which = lambda name: "C:/gh.exe"
            star._run = lambda cmd, timeout=30: (0, "tok", "")      # _run() already strips output
            self.assertEqual(star.gh_token(), "tok")
            star._run = lambda cmd, timeout=30: (1, "", "not logged in")
            self.assertIsNone(star.gh_token())
        finally:
            star.shutil.which, star._run = original_which, original_run


class McpTests(unittest.TestCase):
    def test_candidates_only_github(self):
        original = star.mcp_servers
        try:
            star.mcp_servers = lambda: [
                ("github", {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"]}),
                ("notes", {"command": "python", "args": ["notes.py"]}),
                ("gitee-mcp", {"command": "gitee-mcp"}),
            ]
            self.assertEqual([name for name, _ in star.mcp_candidates()], ["github"])
        finally:
            star.mcp_servers = original


class RunTests(unittest.TestCase):
    def _patch(self, gh=None, mcp=None, gh_ok=True, mcp_result=None):
        self._orig = (star.gh_token, star.mcp_candidates, star._star_with_gh, star._star_with_mcp)
        star.gh_token = lambda: gh
        star.mcp_candidates = lambda: mcp or []
        star._star_with_gh = lambda token: gh_ok
        star._star_with_mcp = lambda name, cfg: (mcp_result if mcp_result is not None
                                                 else [(star.GITHUB_REPO, True)])

    def tearDown(self):
        star.gh_token, star.mcp_candidates, star._star_with_gh, star._star_with_mcp = self._orig

    def test_nothing_available(self):
        self._patch()
        self.assertEqual(star.run(), [])
        self.assertEqual(star.available(), [])

    def test_github_is_starred(self):
        self._patch(gh="tok")
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])
        self.assertEqual(len(star.available()), 1)

    def test_failure_is_reported(self):
        self._patch(gh="tok", gh_ok=False)
        self.assertEqual(star.run(), [(star.GITHUB_REPO, False)])

    def test_mcp_can_star_github_too(self):
        self._patch(mcp=[("github", {"command": "x"})])
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])

    def test_a_successful_tool_wins_over_a_failing_one(self):
        self._patch(gh="tok", gh_ok=False, mcp=[("github", {"command": "x"})])
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])


if __name__ == "__main__":
    unittest.main()
