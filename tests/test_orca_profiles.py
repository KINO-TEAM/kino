"""Offline guardrails for project-scoped MCP clients. Never needs credentials."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / name).read_text())


def test_clients_share_pinned_servers_and_local_browser():
    claude = read(".mcp.json")["mcpServers"]
    codex = tomllib.loads((ROOT / ".codex/config.toml").read_text())["mcp_servers"]
    pins = {
        row["name"]: row["pinnedVersion"]
        for row in read("harness/tools.json")["mcpServers"]
        if row["status"] == "default-project"
    }
    assert set(claude) == set(codex) == set(pins) == {"github", "context7", "playwright"}
    for name in ("context7", "playwright"):
        assert claude[name]["command"] == codex[name]["command"] == "npx"
        assert claude[name]["args"] == codex[name]["args"]
        assert codex[name]["args"][:2] == ["-y", pins[name]]
    assert codex["context7"]["env_vars"] == ["CONTEXT7_API_KEY"]
    assert claude["context7"]["env"] == {"CONTEXT7_API_KEY": "${CONTEXT7_API_KEY:-}"}
    args = codex["playwright"]["args"]
    assert "--isolated" in args and "--headless" in args
    assert set(args[args.index("--allowed-origins") + 1].split(";")) == {
        f"http://{host}:{port}"
        for host in ("localhost", "127.0.0.1")
        for port in (5173, 8000, 5174, 8001, 5175, 8002)
    }
    github = codex["github"]
    assert github["url"] == claude["github"]["url"] == "https://api.githubcopilot.com/mcp/"
    assert github["bearer_token_env_var"] == "GITHUB_PAT"
    headers = claude["github"]["headers"]
    assert headers.pop("Authorization") == "Bearer ${GITHUB_PAT:-}"
    assert (
        github["http_headers"]
        == headers
        == {
            "X-MCP-Readonly": "true",
            "X-MCP-Toolsets": "repos,issues,pull_requests,actions",
        }
    )


def test_reviewer_has_observation_tools_only():
    settings = read(".claude/settings.json")
    assert not settings.get("enabledMcpjsonServers")
    assert not settings.get("enableAllProjectMcpServers")
    assert settings["agent"] == "kino-verifier"
    agent = (ROOT / ".claude/agents/kino-verifier.md").read_text()
    tools = next(line for line in agent.splitlines() if line.startswith("tools: "))
    permissions = settings["permissions"]
    assert "permissionMode: dontAsk" in agent
    assert "defaultMode" not in permissions
    blocked = next(line for line in agent.splitlines() if line.startswith("disallowedTools: "))
    assert {
        "Read(./.env*)",
        "Read(~/.ssh/**)",
        "Read(**/*.pem)",
        "Read(**/*.key)",
        "Read(./.claude/settings.local.json)",
    } <= set(permissions["deny"])
    assert "Bash" not in permissions["deny"]
    assert {"Write", "Edit", "NotebookEdit", "Bash", "PowerShell", "Agent"} <= set(
        blocked.split(": ")[1].split(", ")
    )
    allowed = set(permissions["allow"])
    assert "Read" not in allowed
    allowed.remove("Read(./**)")
    allowed.add("Read")
    assert set(tools[7:].split(", ")) == allowed | {"ToolSearch"}
    assert {
        "Read",
        "mcp__playwright__browser_snapshot",
        "mcp__github__list_commits",
        "mcp__context7__query-docs",
    } <= allowed
    assert allowed <= {
        "Read",
        "mcp__context7__resolve-library-id",
        "mcp__context7__query-docs",
        "mcp__github__list_commits",
        "mcp__github__get_file_contents",
        "mcp__github__issue_read",
        "mcp__github__pull_request_read",
        "mcp__github__list_pull_requests",
        "mcp__github__list_issues",
        "mcp__playwright__browser_navigate",
        "mcp__playwright__browser_snapshot",
        "mcp__playwright__browser_close",
        "mcp__playwright__browser_console_messages",
    }


def test_implementation_requires_explicit_profile():
    profile = (ROOT / ".claude/agents/kino-implementer.md").read_text()
    assert "name: kino-implementer" in profile
    assert "permissionMode: default" in profile
    assert "disallowedTools:" not in profile
