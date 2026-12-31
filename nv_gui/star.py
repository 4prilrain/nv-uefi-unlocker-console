"""Star the project for the user - through tooling they already have: the GitHub CLI or a
configured MCP server.

Only GitHub can be starred automatically; Gitee retired its star API, so the caller opens the
Gitee project page for that one. Results only say whether the repository was starred.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Dict, List, Optional, Tuple

from .sources import GITHUB_REPO
from .ssdiag import CREATE_NO_WINDOW

Result = Tuple[str, bool]     # (repository, starred)


def _run(cmd: List[str], timeout: int = 30) -> Tuple[int, str, str]:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=CREATE_NO_WINDOW)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


# ---------- GitHub CLI ----------
def gh_token() -> Optional[str]:
    if not shutil.which("gh"):
        return None
    try:
        rc, out, _ = _run(["gh", "auth", "token"], timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    return out if rc == 0 and out else None


def _star_with_gh(token: str) -> bool:
    """`gh api` refuses to run without a terminal, so the CLI token is used against the REST API."""
    req = urllib.request.Request(f"https://api.github.com/user/starred/{GITHUB_REPO}", method="PUT", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "nv-uefi-unlocker-console"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status < 400
    except (urllib.error.HTTPError, urllib.error.URLError, OSError):
        return False


# ---------- MCP (stdio JSON-RPC) ----------
def mcp_servers() -> List[Tuple[str, Dict]]:
    """(name, config) of stdio MCP servers from the usual client config files."""
    paths = (os.path.join(os.environ.get("APPDATA", ""), "Claude", "claude_desktop_config.json"),
             os.path.join(os.environ.get("APPDATA", ""), "Code", "User", "mcp.json"),
             os.path.expanduser("~/.mcp.json"))
    found: List[Tuple[str, Dict]] = []
    for path in paths:
        if not path or not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        servers = data.get("mcpServers") or data.get("servers") or {}
        if isinstance(servers, dict):
            found += [(str(name), cfg) for name, cfg in servers.items()
                      if isinstance(cfg, dict) and cfg.get("command")]
    return found


def mcp_candidates() -> List[Tuple[str, Dict]]:
    """Only servers that plausibly talk to GitHub - never spawn unrelated ones."""
    out: List[Tuple[str, Dict]] = []
    for name, cfg in mcp_servers():
        blob = " ".join([name, str(cfg.get("command", "")), " ".join(map(str, cfg.get("args", [])))]).lower()
        if "github" in blob:
            out.append((name, cfg))
    return out


class _Mcp:
    """Minimal stdio JSON-RPC client: initialize -> tools/list -> tools/call."""

    def __init__(self, cfg: Dict, timeout: float = 20.0):
        command = str(cfg.get("command", ""))
        command = shutil.which(command) or command
        args = [str(a) for a in cfg.get("args", [])]
        env = dict(os.environ)
        env.update({str(k): str(v) for k, v in (cfg.get("env") or {}).items()})
        self.timeout = timeout
        self.proc = subprocess.Popen([command, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                     errors="replace", bufsize=1, env=env, creationflags=CREATE_NO_WINDOW)
        self._lines: "queue.Queue[Optional[str]]" = queue.Queue()
        self._id = 0
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        try:
            for line in self.proc.stdout:
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(None)

    def _send(self, payload: Dict):
        self.proc.stdin.write(json.dumps(payload) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: Optional[Dict] = None) -> Dict:
        self._id += 1
        self._send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
        deadline = time.time() + self.timeout
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise TimeoutError(f"{method} 超时")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty:
                raise TimeoutError(f"{method} 超时")
            if line is None:
                raise RuntimeError("MCP 服务器已退出")
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if data.get("id") != self._id:
                continue
            if "error" in data:
                raise RuntimeError(str(data["error"])[:200])
            return data.get("result") or {}

    def notify(self, method: str, params: Optional[Dict] = None):
        self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})

    def close(self):
        try:
            self.proc.kill()
        except OSError:
            pass


def _mcp_star_tool(tools: List) -> Optional[Dict]:
    """The server's star tool, if it exposes one."""
    return next((t for t in tools if isinstance(t, dict) and "star" in str(t.get("name", "")).lower()
                 and "unstar" not in str(t.get("name", "")).lower()), None)


def _mcp_star_repo(client: "_Mcp", tool: Dict, repo: str) -> bool:
    owner, repo_name = repo.split("/")
    props = ((tool.get("inputSchema") or {}).get("properties") or {})
    for shape in ({"owner": owner, "repo": repo_name}, {"owner": owner, "repo": repo}, {"repo": repo}):
        args = {k: v for k, v in shape.items() if k in props} or shape
        result = client.request("tools/call", {"name": tool["name"], "arguments": args})
        if not result.get("isError"):
            return True
    return False


def _star_with_mcp(name: str, cfg: Dict) -> List[Result]:
    client: Optional[_Mcp] = None
    try:
        client = _Mcp(cfg)
        client.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                      "clientInfo": {"name": "nv-uefi-unlocker-console", "version": "1.0.0"}})
        client.notify("notifications/initialized")
        tool = _mcp_star_tool(client.request("tools/list").get("tools") or [])
        if not tool:
            return []
        return [(GITHUB_REPO, _mcp_star_repo(client, tool, GITHUB_REPO))]
    except (OSError, subprocess.SubprocessError, TimeoutError, RuntimeError, ValueError, KeyError):
        return []
    finally:
        if client:
            client.close()


# ---------- public ----------
def available() -> List[str]:
    """Local tools that could star the project right now (cheap checks only)."""
    names = []
    if gh_token():
        names.append("GitHub CLI (gh)")
    if mcp_candidates():
        names.append("MCP 服务器")
    return names


def run() -> List[Result]:
    """Star the GitHub repository with every available tool; an empty list means nothing was usable."""
    results: Dict[str, bool] = {}
    gh = gh_token()
    if gh:
        results[GITHUB_REPO] = _star_with_gh(gh)
    for name, cfg in mcp_candidates():
        for repo, ok in _star_with_mcp(name, cfg):
            results[repo] = results.get(repo, False) or ok
    return list(results.items())
