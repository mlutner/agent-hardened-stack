"""Agent Hardened Stack — reference implementation.

5 layers of defense-in-depth tool execution protection.
"""

from stack.pipeline import build_pipeline, ExecutionPipeline, HardenedAgent
from stack.permission import PermissionPolicy
from stack.hooks import HookRunner, HookResult
from stack.guard import GuardWrapper

__all__ = [
    "PermissionPolicy",
    "HookRunner",
    "HookResult",
    "GuardWrapper",
    "build_pipeline",
    "ExecutionPipeline",
    "HardenedAgent",
]
