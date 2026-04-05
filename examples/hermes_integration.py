"""Hermes integration — how to wire the stack into Hermes Agent.

This shows how the existing handle_function_call() in model_tools.py
was modified to include all 5 layers. The actual production version
is in ~/Dev/hermes-agent/model_tools.py.

The key insight: PermissionPolicy runs BEFORE approval.py, HookRunner
runs before AND after, and AgentGuard monitors the entire chain.
"""

from stack import build_pipeline, GuardWrapper


# ─── 1. Create the pipeline ─────────────────────────────────────────────

def create_hermes_pipeline(workspace_root: str = None):
    """Build the full 5-layer pipeline for Hermes Agent.
    
    This runs before EVERY tool call in handle_function_call().
    """
    guard = GuardWrapper(
        max_cost=10.0,       # Hard cap per session
        max_steps=200,       # Max tool calls
        stall_timeout=300,   # 5 min stall timeout
    )
    
    return build_pipeline(
        mode="danger-full-access",  # Users can override in config
        workspace_root=workspace_root,
        deny_tools=[],              # Per-user config
        deny_prefixes=["sudo ", "rm -rf /"],  # Safety defaults
        guard_callback=guard.on_tool_call,
    ), guard


# ─── 2. Integration point (pseudo-code) ─────────────────────────────────

def wire_into_hermes():
    """This is how it connects in model_tools.py, handle_function_call().
    
    Real code is in ~/Dev/hermes-agent/model_tools.py.
    
    The execution flow:
    
    def handle_function_call(tool_name, tool_args, task_id=None):
        # LAYER 1: PermissionPolicy
        perm_policy = PermissionPolicy(mode=config.mode, ...)
        allowed, reason = perm_policy.authorize_tool(tool_name, tool_args)
        if not allowed:
            return json.dumps({"error": f"Permission denied: {reason}"})
        
        # LAYER 2: PreToolUse hooks
        _effective_args = tool_args
        hook_result = hooks.run_pre_hooks(tool_name, tool_args, task_id)
        if hook_result.denied:
            return json.dumps({"error": f"Hook denied: {hook_result.to_report()}"})
        if hook_result.modified_input:
            _effective_args = hook_result.modified_input
        
        # LAYER 3: approval.py (existing)
        if is_dangerous(tool_name, _effective_args):
            # ask user for approval
            pass
        
        # EXECUTE tool
        result = registry.dispatch(tool_name, _effective_args, ...)
        
        # LAYER 4: PostToolUse hooks
        post_result = hooks.run_post_hooks(tool_name, _effective_args, result)
        
        # LAYER 5: AgentGuard (called by run_agent.py conversation loop)
        guard.on_step_complete()
        
        return result
    """
    pass


# ─── 3. Example: scoped subagent delegation ─────────────────────────────

def delegate_scoped_agent():
    """When spawning subagents, inherit and downgrade the permission policy.
    
    This ensures subagents have the MINIMUM permissions needed.
    """
    from stack import PermissionPolicy
    
    # Parent policy (can write anywhere in workspace)
    parent = PermissionPolicy(
        mode="workspace-write",
        workspace_root="/Users/ML/Dev/project",
    )
    
    # Subagent: read-only (can inspect code, can't modify anything)
    research_agent = parent.derive(mode="read-only")
    assert research_agent.authorize_tool("terminal", {"command": "echo hi"}) == (False, "")
    assert research_agent.authorize_tool("read_file", {"path": "/etc/hosts"}) == (True, "")
    
    # Subagent: write only to data directory
    tam_agent = parent.derive(mode="workspace-write", workspace_root="/Users/ML/Dev/project/data/")
    assert tam_agent.authorize_tool("write_file", {"path": "/Users/ML/Dev/project/data/output.json"}) == (True, "")
    assert tam_agent.authorize_tool("write_file", {"path": "/Users/ML/Dev/project/src/app.py"}) == (False, "")
    
    # Serialize for passing to subagent
    data = tam_agent.to_dict()
    restored = PermissionPolicy.from_dict(data)
    assert restored.mode == tam_agent.mode
    

if __name__ == "__main__":
    pipeline, guard = create_hermes_pipeline("/tmp/workspace")
    print("✅ Pipeline created with guard:")
    print(f"  steps: {guard._step_count}, cost: ${guard._estimated_cost:.2f}")
    
    print("\n✅ Subagent delegation example:")
    delegate_scoped_agent()
    print("  read-only agent: ✅")
    print("  scoped write agent: ✅")
