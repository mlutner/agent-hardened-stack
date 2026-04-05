"""HookRunner — pre/post tool execution interception via shell scripts.

Complements the existing hermes_cli.plugins.invoke_hook() Python callback system
by providing USER-CONFIGURABLE shell script hooks. Users drop scripts in
~/.hermes/hooks/<when>/<tool_name>.sh and they run automatically.

Claw Code pattern: shell hooks let users intercept tool calls without modifying
any Python code. Scripts can:
  - DENY execution (exit 1) → tool call is blocked
  - MODIFY input (print JSON to stdout) → tool call uses modified args
  - OBSERVE (exit 0, no output) → tool call proceeds normally
  - APPEND feedback → stdout is attached to the tool result

This runs BEFORE approval.py (after PermissionPolicy) for pre hooks,
and AFTER tool execution for post hooks.

Hook directories:
  ~/.hermes/hooks/pretask/     → Runs before ANY tool call
  ~/.hermes/hooks/pre/<tool>/  → Runs before specific tool
  ~/.hermes/hooks/posttask/    → Runs after ANY tool call
  ~/.hermes/hooks/post/<tool>/ → Runs after specific tool

Script receives JSON on stdin:
  {"tool_name": "terminal", "args": {"command": "echo hi"}, "task_id": "..."}

Script prints modified JSON to stdout to override input.
Script exits 1 to deny execution.
"""

import glob
import json
import os
import stat
import subprocess
from pathlib import Path
from typing import Optional


def get_hermes_home() -> Path:
    """Get the Hermes home directory, respecting profile override."""
    custom = os.environ.get("HERMES_HOME")
    if custom:
        return Path(custom)
    return Path.home() / ".hermes"


class HookResult:
    """Result from running a hook script."""

    def __init__(self):
        self.denied = False
        self.modified_input: Optional[dict] = None
        self.feedback_messages: list[str] = []
        self.hook_path: Optional[str] = None

    def to_report(self) -> str:
        parts = []
        if self.denied:
            parts.append(f"HOOK DENIED by {self.hook_path}")
        if self.modified_input is not None:
            parts.append(f"HOOK MODIFIED input by {self.hook_path}")
        if self.feedback_messages:
            parts.extend(self.feedback_messages)
        return " | ".join(parts) if parts else ""


class HookRunner:
    """Runs shell script hooks for tool execution interception."""

    def __init__(self, hooks_dir: Optional[str] = None):
        base = Path(hooks_dir) if hooks_dir else get_hermes_home() / "hooks"
        self.hooks_dir = base

    def run_pre_hooks(self, tool_name: str, tool_input: dict,
                      task_id: str = "") -> HookResult:
        """Run pre-execution hooks. Can deny or modify input."""
        result = HookResult()
        payload = json.dumps({
            "tool_name": tool_name,
            "args": tool_input,
            "task_id": task_id,
            "phase": "pre",
        })

        # Run general pre-task hooks first
        for hook in self._find_hooks("pretask"):
            self._run_hook(hook, payload, result)
            if result.denied:
                return result

        # Run tool-specific pre hooks
        for hook in self._find_hooks(f"pre/{tool_name}"):
            self._run_hook(hook, payload, result)
            if result.denied:
                return result

        return result

    def run_post_hooks(self, tool_name: str, tool_input: dict,
                       tool_result: str, task_id: str = "") -> HookResult:
        """Run post-execution hooks. Can append feedback."""
        result = HookResult()
        payload = json.dumps({
            "tool_name": tool_name,
            "args": tool_input,
            "result": tool_result,
            "task_id": task_id,
            "phase": "post",
        })

        # Run general post-task hooks
        for hook in self._find_hooks("posttask"):
            self._run_hook(hook, payload, result)

        # Run tool-specific post hooks
        for hook in self._find_hooks(f"post/{tool_name}"):
            self._run_hook(hook, payload, result)

        return result

    def _find_hooks(self, subdir: str) -> list[Path]:
        """Find executable scripts in a hooks subdirectory."""
        hook_path = self.hooks_dir / subdir
        if not hook_path.is_dir():
            return []

        hooks = []
        for pattern in ("*.sh", "*.py", "*"):
            for f in sorted(hook_path.glob(pattern)):
                if f.is_file() and os.access(f, os.X_OK):
                    if f.name not in (h.name for h in hooks):
                        hooks.append(f)
        return hooks

    def _run_hook(self, hook_path: Path, payload: str, result: HookResult) -> None:
        """Execute a single hook script.

        The script receives JSON on stdin and can:
        - Exit 0 with no output → proceed normally
        - Exit 0 with JSON stdout → use modified input
        - Exit 1 → deny execution
        """
        try:
            proc = subprocess.run(
                [str(hook_path)],
                input=payload,
                capture_output=True,
                text=True,
                timeout=10,
            )

            result.hook_path = str(hook_path)

            if proc.returncode != 0:
                result.denied = True
                if proc.stderr.strip():
                    result.feedback_messages.append(
                        f"Hook {hook_path.name} denied: {proc.stderr.strip()}"
                    )
                return

            # Check for modified input (stdout with valid JSON)
            stdout = proc.stdout.strip()
            if stdout:
                try:
                    modified = json.loads(stdout)
                    if isinstance(modified, dict) and "args" in modified:
                        result.modified_input = modified["args"]
                    else:
                        result.feedback_messages.append(stdout)
                except json.JSONDecodeError:
                    # Plain text output → feedback
                    result.feedback_messages.append(stdout)

        except subprocess.TimeoutExpired:
            result.feedback_messages.append(f"Hook {hook_path.name} timed out (10s)")
            # Don't deny on timeout — proceed with original input
        except Exception as e:
            result.feedback_messages.append(f"Hook {hook_path.name} error: {e}")


def create_default_runner() -> HookRunner:
    """Create a HookRunner from the default hooks directory."""
    hooks_dir = os.environ.get("HERMES_HOOKS_DIR")
    return HookRunner(hooks_dir)
