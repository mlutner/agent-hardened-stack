"""PermissionPolicy — pre-execution tool authorization.

Wraps OUTSIDE approval.py. approval.py handles dangerous command detection.
PermissionPolicy handles mode-based tool gating, tool name allow/deny lists,
and workspace path validation.

This module provides THREE things approval.py does not:
1. Mode-based tool gating (read-only | workspace-write | danger-full-access)
2. Tool name allow/deny lists (e.g., deny "terminal" entirely in read-only)
3. Workspace boundary enforcement (path checking)

Everything else (dangerous patterns, smart approval, allowlists) is handled by approval.py.
"""

import os
from pathlib import Path
from typing import Optional


class PermissionPolicy:
    """Three-tier tool execution authorization."""

    _RO_TOOLS = frozenset({
        "read_file", "search_files", "browser_snapshot", "browser_get_images",
        "session_search", "memory", "clarify", "vision_analyze", "browser_vision",
        "mixture_of_agents", "skill_view", "skills_list", "cronjob", "process",
        "browser_close", "patch",
    })

    _WRITE_TOOLS = frozenset({
        "write_file", "terminal", "execute_code", "browser_navigate",
        "browser_click", "browser_type", "browser_press", "browser_scroll",
        "browser_back", "delegate_task", "skill_manage",
    })

    def __init__(
        self,
        mode: str = "danger-full-access",
        workspace_root: Optional[str] = None,
        deny_tools: Optional[list[str]] = None,
        allow_tools: Optional[list[str]] = None,
        deny_prefixes: Optional[list[str]] = None,
    ):
        self.mode = mode
        self.workspace_root = Path(workspace_root).resolve() if workspace_root else None
        self.deny_tools = frozenset(deny_tools or [])
        self.allow_tools = frozenset(allow_tools or [])
        self.deny_prefixes = tuple(deny_prefixes or [])

    def authorize_tool(self, tool_name: str, tool_input: dict) -> tuple[bool, str]:
        """Check if a tool call is allowed. Returns (allowed, reason)."""
        # 1. Explicit deny always wins
        if tool_name in self.deny_tools:
            return False, f"Tool '{tool_name}' is explicitly denied by permission policy."

        # 2. Explicit allow bypasses mode
        if tool_name in self.allow_tools:
            return True, ""

        # 3. Terminal prefix check
        if tool_name == "terminal" and "command" in tool_input:
            cmd = tool_input["command"].strip()
            for prefix in self.deny_prefixes:
                if cmd.startswith(prefix):
                    return False, f"Command starting with '{prefix}' is blocked by permission policy."

        # 4. Mode gating
        if self.mode == "read-only":
            if tool_name not in self._RO_TOOLS:
                return False, (
                    f"Tool '{tool_name}' is blocked in read-only mode. "
                    "Use 'workspace-write' or 'danger-full-access' for write operations."
                )
            return True, ""

        if self.mode == "workspace-write":
            if tool_name in self._RO_TOOLS:
                return True, ""
            if tool_name in self._WRITE_TOOLS:
                return self._check_workspace_boundary(tool_name, tool_input)
            return False, f"Tool '{tool_name}' is not recognized. Denied in workspace-write mode."

        # danger-full-access: allow everything (approval.py catches dangerous commands)
        return True, ""

    def _check_workspace_boundary(self, tool_name: str, tool_input: dict) -> tuple[bool, str]:
        if not self.workspace_root:
            return False, (
                f"Tool '{tool_name}' requires workspace_root for path validation, "
                "but none is configured."
            )

        paths = self._extract_paths(tool_name, tool_input)
        for path_str in paths:
            try:
                p = Path(path_str)
                if not p.is_absolute():
                    continue
                resolved = p.resolve()
                if not self._is_in_workspace(resolved):
                    return False, (
                        f"Path '{path_str}' is outside workspace '{self.workspace_root}'. "
                        "Denied in workspace-write mode."
                    )
            except (OSError, ValueError) as e:
                return False, f"Cannot resolve path '{path_str}': {e}"

        return True, ""

    def _extract_paths(self, tool_name: str, tool_input: dict) -> list[str]:
        paths = []
        for key in ("path",):
            if key in tool_input:
                paths.append(tool_input[key])
        return paths

    def _is_in_workspace(self, path: Path) -> bool:
        if not self.workspace_root:
            return True
        try:
            path.relative_to(self.workspace_root)
            return True
        except ValueError:
            return False
    def derive(self, mode: Optional[str] = None, **kwargs) -> "PermissionPolicy":
        """Create a child policy based on this one, for subagent delegation."""
        return PermissionPolicy(
            mode=mode or self.mode,
            workspace_root=kwargs.get("workspace_root", str(self.workspace_root) if self.workspace_root else None),
            deny_tools=frozenset(self.deny_tools) | frozenset(kwargs.get("deny_tools", [])),
            allow_tools=frozenset(self.allow_tools) | frozenset(kwargs.get("allow_tools", [])),
            deny_prefixes=kwargs.get("deny_prefixes", list(self.deny_prefixes)),
        )

    def to_dict(self) -> dict:
        """Serialize policy for passing to subagents."""
        return {
            "mode": self.mode,
            "workspace_root": str(self.workspace_root) if self.workspace_root else None,
            "deny_tools": list(self.deny_tools),
            "allow_tools": list(self.allow_tools),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PermissionPolicy":
        """Reconstruct policy from dict (used by subagents)."""
        return cls(
            mode=data.get("mode", "danger-full-access"),
            workspace_root=data.get("workspace_root"),
            deny_tools=data.get("deny_tools"),
            allow_tools=data.get("allow_tools"),
        )

def create_default_policy() -> PermissionPolicy:
    """Create the default policy from env vars."""
    enabled = os.environ.get("HERMES_PERMISSION_ENABLED", "false").lower() == "true"
    if not enabled:
        return PermissionPolicy(mode="danger-full-access")

    mode = os.environ.get("HERMES_PERMISSION_MODE", "danger-full-access")
    workspace_root = os.environ.get("HERMES_PERMISSION_WORKSPACE_ROOT")
    deny_to = os.environ.get("HERMES_PERMISSION_DENY_TOOLS", "")
    allow_to = os.environ.get("HERMES_PERMISSION_ALLOW_TOOLS", "")
    deny_px = os.environ.get("HERMES_PERMISSION_DENY_PREFIXES", "")

    return PermissionPolicy(
        mode=mode,
        workspace_root=workspace_root or None,
        deny_tools=[t.strip() for t in deny_to.split(",") if t.strip()] if deny_to else [],
        allow_tools=[t.strip() for t in allow_to.split(",") if t.strip()] if allow_to else [],
        deny_prefixes=[p.strip() for p in deny_px.split(",") if p.strip()] if deny_px else [],
    )
