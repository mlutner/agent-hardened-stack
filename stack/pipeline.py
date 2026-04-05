"""ExecutionPipeline — chains all 5 defense layers together.

This is THE core integration: PermissionPolicy → PreHook → Approval → Execute → PostHook → Guard

Each layer has a clean interface. Each fails open independently.
"""

import json
from typing import Any, Callable, Optional

from stack.permission import PermissionPolicy
from stack.hooks import HookRunner, HookResult


def _default_approver(tool_name: str, tool_input: dict, task_id: str = "") -> tuple[bool, str]:
    """Default approval: approve everything.

    Override this with your own approval logic (LLM review, user prompt, etc.)
    """
    return True, ""


class ToolCall:
    """Represents a single tool call with authorization state."""

    def __init__(self, tool_name: str, tool_input: dict, task_id: str = ""):
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.task_id = task_id

        self.effective_args = tool_input  # May be modified by hooks
        self.result: Optional[Any] = None
        self.error: Optional[str] = None

        # Layer results
        self.permission_ok: Optional[bool] = None
        self.permission_reason: str = ""
        self.hook_denied: bool = False
        self.hook_feedback: list[str] = []
        self.approved: bool = False
        self.approval_reason: str = ""


class ExecutionPipeline:
    """Chains the 5 defense layers.

    L1: PermissionPolicy (mode-based authorization)
    L2: PreToolUse hooks (deny, modify, observe)
    L3: Approval (dangerous command detection)
    [ Tool executes here ]
    L4: PostToolUse hooks (feedback, validation)
    L5: AgentGuard (loop/heartbeat/drift monitoring) — external, called separately
    """

    def __init__(
        self,
        policy: PermissionPolicy,
        hooks: Optional[HookRunner] = None,
        approver: Optional[Callable[[str, dict, str], tuple[bool, str]]] = None,
        guard_callback: Optional[Callable[[ToolCall], None]] = None,
    ):
        self.policy = policy
        self.hooks = hooks or HookRunner()
        self.approver = approver or _default_approver
        self.guard_callback = guard_callback  # Called for AgentGuard monitoring

    def execute(
        self,
        tool_name: str,
        tool_input: dict,
        task_id: str = "",
        executor: Optional[Callable[[str, dict, str], str]] = None,
    ) -> ToolCall:
        """Run a tool call through all 5 layers.

        Args:
            tool_name: Name of the tool being called
            tool_input: Tool arguments
            task_id: Session identifier
            executor: Function that actually runs the tool

        Returns:
            ToolCall with result, error, and authorization state
        """
        call = ToolCall(tool_name, tool_input, task_id)

        # ─── L1: PermissionPolicy ────────────────────────────────────────
        call.permission_ok, call.permission_reason = self.policy.authorize_tool(
            tool_name, tool_input
        )
        if not call.permission_ok:
            call.error = f"PERMISSION DENIED: {call.permission_reason}"
            if self.guard_callback:
                self.guard_callback(call)
            return call

        # ─── L2: PreToolUse Hooks ────────────────────────────────────────
        pre_result = self.hooks.run_pre_hooks(tool_name, tool_input, task_id)
        if pre_result.denied:
            call.hook_denied = True
            call.hook_feedback = pre_result.feedback_messages
            call.error = f"HOOK DENIED: {pre_result.to_report()}"
            if self.guard_callback:
                self.guard_callback(call)
            return call

        if pre_result.modified_input is not None:
            call.effective_args = pre_result.modified_input
            call.hook_feedback = pre_result.feedback_messages

        # ─── L3: Approval ────────────────────────────────────────────────
        call.approved, call.approval_reason = self.approver(
            tool_name, call.effective_args, task_id
        )
        if not call.approved:
            call.error = f"APPROVAL DENIED: {call.approval_reason}"
            if self.guard_callback:
                self.guard_callback(call)
            return call

        # ─── EXECUTE ─────────────────────────────────────────────────────
        if executor:
            try:
                call.result = executor(tool_name, call.effective_args, task_id)
            except Exception as e:
                call.error = f"EXECUTION ERROR: {e}"
                call.result = None
        else:
            call.result = json.dumps({"note": "no executor provided"})

        # ─── L4: PostToolUse Hooks ───────────────────────────────────────
        post_result = self.hooks.run_post_hooks(
            tool_name, call.effective_args, str(call.result), task_id
        )
        call.hook_feedback.extend(post_result.feedback_messages)

        # ─── L5: AgentGuard (external monitoring) ────────────────────────
        if self.guard_callback:
            self.guard_callback(call)

        return call


# ─── Factory function ────────────────────────────────────────────────────

def build_pipeline(
    mode: str = "danger-full-access",
    workspace_root: Optional[str] = None,
    deny_tools: Optional[list[str]] = None,
    allow_tools: Optional[list[str]] = None,
    deny_prefixes: Optional[list[str]] = None,
    hooks_dir: Optional[str] = None,
    approver: Optional[Callable] = None,
    guard_callback: Optional[Callable] = None,
) -> ExecutionPipeline:
    """Build a complete 5-layer execution pipeline.

    Args:
        mode: permission mode (read-only | workspace-write | danger-full-access)
        workspace_root: root directory for workspace-write mode
        deny_tools: list of tools to always block
        allow_tools: list of tools to always allow (bypasses mode)
        deny_prefixes: list of terminal command prefixes to block
        hooks_dir: directory containing hook scripts
        approver: function(tool_name, args, task_id) -> (bool, reason)
        guard_callback: function(call) — called for AgentGuard monitoring

    Returns:
        ExecutionPipeline ready to use
    """
    policy = PermissionPolicy(
        mode=mode,
        workspace_root=workspace_root,
        deny_tools=deny_tools,
        allow_tools=allow_tools,
        deny_prefixes=deny_prefixes,
    )

    hooks = HookRunner(hooks_dir)

    return ExecutionPipeline(
        policy=policy,
        hooks=hooks,
        approver=approver,
        guard_callback=guard_callback,
    )


# ─── Example agent wrapper ──────────────────────────────────────────────

class HardenedAgent:
    """Minimal agent that runs every tool through the hardened pipeline."""

    def __init__(
        self,
        pipeline: ExecutionPipeline,
        tools: Optional[dict[str, Callable]] = None,
    ):
        self.pipeline = pipeline
        self.tools = tools or {}

    def run(
        self,
        tool_name: str,
        tool_input: dict,
        task_id: str = "",
    ) -> ToolCall:
        """Execute a tool through all 5 defense layers."""
        def executor(name, args, tid):
            tool_fn = self.tools.get(name)
            if not tool_fn:
                return json.dumps({"error": f"unknown tool: {name}"})
            return tool_fn(**args)

        return self.pipeline.execute(tool_name, tool_input, task_id, executor)
