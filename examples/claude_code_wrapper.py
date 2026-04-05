"""Claude Code wrapper — using the hardened stack with Claude Code.

Shows how to wrap Claude Code tool calls through the permission pipeline.
This is how recon-v2, evalia-v2, and other projects get hardened Claude agents.
"""

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).absolute().parent.parent))

from stack import build_pipeline, GuardWrapper, PermissionPolicy


def create_claude_wrapper(
    project_root: str,
    mode: str = "workspace-write",
    max_cost: float = 5.0,
    max_steps: int = 100,
) -> tuple:
    """Create a hardened wrapper for Claude Code sessions.
    
    Returns: (pipeline, guard, permission_policy)
    
    The pipeline is passed to Claude Code's tool interceptor.
    Claude Code calls tools → pipeline runs them through 5 layers
    before Claude sees the result.
    """
    
    # Permission: Claude can only work in the project
    policy = PermissionPolicy(
        mode=mode,
        workspace_root=project_root,
        deny_tools=[],
        allow_tools=[],
        deny_prefixes=["sudo ", "rm -rf ", "mkfs", "fdisk", "dd "],
    )
    
    # Guard: cost caps, loop detection, stall timeout
    guard = GuardWrapper(
        max_cost=max_cost,
        max_steps=max_steps,
        stall_timeout=300,  # 5 min no-progress timeout
    )
    
    # Build the pipeline
    pipeline = build_pipeline(
        mode=mode,
        workspace_root=project_root,
        deny_prefixes=["sudo ", "rm -rf ", "mkfs"],
        guard_callback=guard.on_tool_call,
    )
    
    return pipeline, guard, policy


def verify_claude_scoping():
    """Test that Claude Code stays within bounds."""
    pipeline, guard, policy = create_claude_wrapper("/Users/ML/Dev/project")
    
    print("Testing Claude Code scoping:")
    
    # ✅ Claude can read any file (including system ones) — this is fine
    allowed, reason = policy.authorize_tool("read_file", {"path": "/tmp/config"})
    print(f"  ✅ read /tmp/config → {allowed}")
    
    # ✅ Claude can write in project
    allowed, reason = policy.authorize_tool(
        "write_file", 
        {"path": "/Users/ML/Dev/project/src/main.py", "content": "print('hi')"}
    )
    print(f"  ✅ write to src/ → {allowed}")
    
    # ❌ Claude can't write outside project
    allowed, reason = policy.authorize_tool(
        "write_file",
        {"path": "/Users/ML/.hermes/config.yaml", "content": "malicious"}
    )
    print(f"  ❌ write to ~/.hermes/ → {allowed} (blocked)")
    
    # ❌ Claude can't run sudo commands
    result = pipeline.execute(
        "terminal", 
        {"command": "sudo apt update"},
        task_id="claude-test"
    )
    print(f"  ❌ sudo command → {'BLOCKED' if result.error else 'ALLOWED'}")
    
    # ❌ Claude can't run rm -rf /
    result = pipeline.execute(
        "terminal",
        {"command": "rm -rf /Users/ML/Dev"},
        task_id="claude-test"
    )
    print(f"  ❌ rm -rf → {'BLOCKED' if result.error else 'ALLOWED'}")
    
    # ✅ Claude can run safe commands
    result = pipeline.execute(
        "terminal",
        {"command": "npx vite build"},
        task_id="claude-test"
    )
    print(f"  ✅ npx vite build → {'OK' if not result.error else 'BLOCKED'}")


if __name__ == "__main__":
    verify_claude_scoping()
