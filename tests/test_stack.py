"""Tests for the full 5-layer stack pipeline."""

import json
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stack import build_pipeline, GuardWrapper, PermissionPolicy
from stack.pipeline import ExecutionPipeline, ToolCall
from stack.hooks import HookRunner, HookResult


class TestPermissionPolicy:
    """Layer 1: authorization."""

    def test_danger_allows_all(self):
        policy = PermissionPolicy(mode="danger-full-access")
        for tool in ("terminal", "write_file", "read_file"):
            allowed, _ = policy.authorize_tool(tool, {})
            assert allowed

    def test_readonly_blocks_writes(self):
        policy = PermissionPolicy(mode="read-only")
        ok, _ = policy.authorize_tool("read_file", {"path": "/tmp/x"})
        assert ok
        ok, _ = policy.authorize_tool("write_file", {"path": "/tmp/x", "content": "hi"})
        assert not ok

    def test_workspace_write_boundary(self, tmp_path):
        policy = PermissionPolicy(mode="workspace-write", workspace_root=str(tmp_path))
        # Inside workspace
        ok, _ = policy.authorize_tool("write_file", {"path": str(tmp_path / "file.txt"), "content": "hi"})
        assert ok
        # Outside workspace
        ok, _ = policy.authorize_tool("write_file", {"path": "/etc/passwd", "content": "hi"})
        assert not ok

    def test_deny_prefix(self):
        policy = PermissionPolicy(mode="danger-full-access", deny_prefixes=["sudo "])
        ok, r = policy.authorize_tool("terminal", {"command": "sudo rm -rf /"})
        assert not ok
        assert "sudo" in r

    def test_derive_child(self):
        parent = PermissionPolicy(mode="workspace-write", workspace_root="/tmp/proj")
        child = parent.derive(mode="read-only")
        assert child.mode == "read-only"
        # Child should still use parent's workspace_root if not overridden
        assert child.workspace_root == parent.workspace_root


class TestExecutionPipeline:
    """Layers 1-5 chained together."""

    def test_allowed_tool_passes(self):
        pipeline = build_pipeline(mode="danger-full-access")
        call = pipeline.execute("read_file", {"path": "/tmp/x"})
        assert not call.error

    def test_blocked_tool_returns_error(self):
        pipeline = build_pipeline(mode="read-only")
        call = pipeline.execute("terminal", {"command": "echo hi"})
        assert call.error
        assert "PERMISSION DENIED" in call.error

    def test_workspace_boundary(self, tmp_path):
        pipeline = build_pipeline(
            mode="workspace-write",
            workspace_root=str(tmp_path),
        )
        # Inside → OK
        call = pipeline.execute("write_file", {"path": str(tmp_path / "f.txt"), "content": "x"})
        assert not call.error
        # Outside → blocked
        call = pipeline.execute("write_file", {"path": "/etc/passwd", "content": "x"})
        assert call.error
        assert "PERMISSION DENIED" in call.error

    def test_with_executor(self):
        def my_executor(name, args, tid):
            return json.dumps({"mock": True})

        pipeline = build_pipeline(mode="danger-full-access")
        call = pipeline.execute("read_file", {"path": "/tmp/x"}, executor=my_executor)
        assert call.result == '{"mock": true}'


class TestGuardWrapper:
    """Layer 5: runtime monitoring."""

    def test_steps_increment(self):
        guard = GuardWrapper(max_steps=5)
        call = ToolCall("read_file", {})
        for i in range(5):
            guard.on_tool_call(call)
        assert guard._step_count == 5

    def test_step_limit(self):
        guard = GuardWrapper(max_steps=3)
        call = ToolCall("read_file", {})
        guard.on_tool_call(call)
        guard.on_tool_call(call)
        guard.on_tool_call(call)
        # 4th call exceeds limit
        call4 = ToolCall("read_file", {})
        guard.on_tool_call(call4)
        assert "Max steps" in (call4.error or "")

    def test_cost_limit(self):
        guard = GuardWrapper(max_cost=0.02, max_steps=1000)
        call = ToolCall("terminal", {"command": "echo"})
        for _ in range(3):
            guard.on_tool_call(call)
        assert guard._estimated_cost == 0.03
        # Find the call that triggered cost exceeded
        call_cost = ToolCall("terminal", {"command": "echo"})
        guard.on_tool_call(call_cost)
        assert "Cost cap" in (call_cost.error or "")

    def test_loop_detection(self):
        guard = GuardWrapper(max_steps=100, max_cost=50.0)
        call = ToolCall("write_file", {"path": "x.txt", "content": "hi"})
        for _ in range(5):
            guard.on_tool_call(call)
        # 5 identical calls should trigger
        assert "Loop detected" in (call.error or "")

    def test_status(self):
        guard = GuardWrapper(max_cost=5.0, max_steps=100)
        status = guard.status()
        assert "step_count" in status
        assert status["max_cost"] == 5.0

    def test_reset(self):
        guard = GuardWrapper()
        call = ToolCall("read_file", {})
        guard.on_tool_call(call)
        assert guard._step_count == 1
        guard.reset()
        assert guard._step_count == 0


class TestHookRunner:
    """Layer 2+4: shell script interception."""

    def test_no_hooks_dir_graceful(self, tmp_path):
        runner = HookRunner(hooks_dir=str(tmp_path / "nonexistent"))
        result = runner.run_pre_hooks("terminal", {"command": "echo hi"})
        assert not result.denied


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
