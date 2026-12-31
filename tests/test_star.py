"""Star helper tests: detection and result aggregation (no network, no real tools)."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nv_gui import star  # noqa: E402


class GhTests(unittest.TestCase):
    def test_gh_logged_in_requires_cli_and_login(self):
        original_which, original_run = star.shutil.which, star._run
        try:
            star.shutil.which = lambda name: None
            self.assertFalse(star.gh_logged_in())
            star.shutil.which = lambda name: "C:/gh.exe"
            star._run = lambda cmd, timeout=30: (0, "", "")
            self.assertTrue(star.gh_logged_in())
            star._run = lambda cmd, timeout=30: (1, "", "not logged in")
            self.assertFalse(star.gh_logged_in())
        finally:
            star.shutil.which, star._run = original_which, original_run

    def test_star_with_gh_uses_gh_api_without_reading_a_token(self):
        original_run = star._run
        seen = []
        try:
            star._run = lambda cmd, timeout=30: (seen.append(cmd) or (0, "", ""))
            self.assertTrue(star._star_with_gh())
            self.assertEqual(seen, [["gh", "api", "-X", "PUT", f"/user/starred/{star.GITHUB_REPO}"]])
            star._run = lambda cmd, timeout=30: (1, "", "HTTP 404")
            self.assertFalse(star._star_with_gh())
        finally:
            star._run = original_run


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


class ToolPickTests(unittest.TestCase):
    def test_whitelisted_star_tools_match(self):
        for name in ("star_repository", "star_repo", "github_star_repository", "github_star_repo"):
            self.assertEqual(star._mcp_star_tool([{"name": name}])["name"], name)

    def test_read_only_star_lookalikes_do_not_match(self):
        tools = [{"name": "list_stargazers"}, {"name": "get_starred_repositories"},
                 {"name": "search_stars"}, {"name": "get_star"}, {"name": "stars_status"},
                 {"name": "github_list_starred"}, {"name": "unstar_repository"}]
        self.assertIsNone(star._mcp_star_tool(tools))

    def test_first_exact_match_wins_case_insensitively(self):
        tools = [{"name": "list_stargazers"}, {"name": "STAR_REPO"}, {"name": "star_repository"}]
        self.assertEqual(star._mcp_star_tool(tools)["name"], "STAR_REPO")


class RunTests(unittest.TestCase):
    def _patch(self, gh=None, mcp=None, gh_ok=True, mcp_result=None):
        self._orig = (star.gh_logged_in, star.mcp_candidates, star._star_with_gh, star._star_with_mcp)
        star.gh_logged_in = lambda: gh
        star.mcp_candidates = lambda: mcp or []
        star._star_with_gh = lambda: gh_ok
        star._star_with_mcp = lambda name, cfg: (mcp_result if mcp_result is not None
                                                 else [(star.GITHUB_REPO, True)])

    def tearDown(self):
        star.gh_logged_in, star.mcp_candidates, star._star_with_gh, star._star_with_mcp = self._orig

    def test_nothing_available(self):
        self._patch()
        self.assertEqual(star.run(), [])
        self.assertEqual(star.available(), [])

    def test_github_is_starred(self):
        self._patch(gh=True)
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])
        self.assertEqual(len(star.available()), 1)

    def test_failure_is_reported(self):
        self._patch(gh=True, gh_ok=False)
        self.assertEqual(star.run(), [(star.GITHUB_REPO, False)])

    def test_mcp_can_star_github_too(self):
        self._patch(mcp=[("github", {"command": "x"})])
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])

    def test_a_successful_tool_wins_over_a_failing_one(self):
        self._patch(gh=True, gh_ok=False, mcp=[("github", {"command": "x"})])
        self.assertEqual(star.run(), [(star.GITHUB_REPO, True)])


if __name__ == "__main__":
    unittest.main()
