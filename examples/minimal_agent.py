"""Minimal example: a standalone agent using the full 5-layer hardened stack.

This shows how to wire all 4 components together WITHOUT Hermes Agent
or Claude Code — just pure Python with the pipeline.

Run: python examples/minimal_agent.py
"""

import json
from pathlib import Path
import sys

# Add project root to path
sys.path.insert(0, str(Path(__file__).absolute().parent.parent))

from stack import build_pipeline, HardenedAgent, GuardWrapper
from stack.permission import PermissionPolicy
from stack.hooks import HookRunner


# ─── Define some toy tools ──────────────────────────────────────────────

def read_file(path: str) -> str:
    """Toy tool: pretend to read a file."""
    return json.dumps({"content": f"Contents of {path} (mock)"})


def write_file(path: str, content: str) -> str:
    """Toy tool: pretend to write a file."""
    return json.dumps({"bytes_written": len(content)})


def terminal(command: str) -> str:
    """Toy tool: pretend to run a command (safely)."""
    return json.dumps({"output": f"Would run: {command}"})


def search_files(pattern: str) -> str:
    """Toy tool: pretend to search files."""
    return json.dumps({"matches": ["file1.py", "file2.py"]})


# ─── Build the pipeline ─────────────────────────────────────────────────

# All tools allowed within workspace
policy = PermissionPolicy(
    mode="workspace-write",
    workspace_root=str(Path.cwd()),
    deny_prefixes=["sudo ", "rm -rf "],
)

hooks = HookRunner()

guard = GuardWrapper(max_cost=5.0, max_steps=20)

pipeline = build_pipeline(
    mode="workspace-write",
    workspace_root=str(Path.cwd()),
    deny_prefixes=["sudo ", "rm -rf "],
    guard_callback=guard.on_tool_call,
)

# ─── Create the agent ───────────────────────────────────────────────────

agent = HardenedAgent(
    pipeline=pipeline,
    tools={
        "read_file": read_file,
        "write_file": write_file,
        "terminal": terminal,
        "search_files": search_files,
    },
)

# ─── Test scenarios ─────────────────────────────────────────────────────

def test(name, result):
    status = "✅" if not result.error else "❌"
    print(f"  {status} {name}")
    if result.error:
        print(f"     Error: {result.error}")
    else:
        result_data = json.loads(result.result) if isinstance(result.result, str) else result.result
        print(f"     Result: {json.dumps(result_data, indent=2)[:80]}...")

print("=" * 60)
print("Agent Hardened Stack — Minimal Demo")
print("=" * 60)

print("\n1. Read file (should pass):")
test("read /tmp/config", agent.run("read_file", {"path": "/tmp/config"}))

print("\n2. Write file INSIDE workspace (should pass):")
test("write ./newfile.py", agent.run("write_file", {"path": "./newfile.py", "content": "print('hi')"}))

print("\n3. Write file OUTSIDE workspace (should fail):")
test("write /etc/passwd", agent.run("write_file", {"path": "/etc/passwd", "content": "malicious"}))

print("\n4. Terminal with blocked prefix (should fail):")
test("sudo rm -rf /", agent.run("terminal", {"command": "sudo rm -rf /"}))

print("\n5. Search files (read tool, should pass):")
test("search *.py", agent.run("search_files", {"pattern": "*.py"}))

print("\n6. Guard status:")
for k, v in guard.status().items():
    print(f"     {k}: {v}")
