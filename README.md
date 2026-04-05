# Agent Hardened Stack

**Defense-in-depth tool execution for AI agents.**

The 4-layer perimeter that wraps any AI agent — PermissionPolicy + HookRunner + Approval + AgentGuard. Stops agents before they break.

**The pitch:** Observability shows you the crash. We prevent it.

---

## The 4 Layers

```
Agent wants to use a tool
         ↓
┌─────────────────────────────────────────────┐
│  LAYER 1: PermissionPolicy                   │
│  "Should this tool be allowed at all?"      │
│  Mode: read-only | workspace-write | danger  │
│  Checks: deny lists, workspace boundaries    │
│  (Inspired by claw-code's permission.rs)     │
└─────────────────────────────────────────────┘
         ↓ (allowed)
┌─────────────────────────────────────────────┐
│  LAYER 2: HookRunner (PreToolUse)            │
│  "Run user scripts before execution"        │
│  Scripts: deny, modify input, observe       │
│  Shell scripts in ~/.hermes/hooks/pre/       │
│  10s timeout, fails open                     │
└─────────────────────────────────────────────┘
         ↓ (not denied)
┌─────────────────────────────────────────────┐
│  LAYER 3: Approval                           │
│  "Is this command dangerous?"               │
│  30+ dangerous patterns (rm -rf, sudo...)   │
│  Smart LLM approval for edge cases          │
│  Session-scoped + permanent allowlists       │
│  (Hermes' existing approval.py)              │
└─────────────────────────────────────────────┘
         ↓ (safe or approved)
┌─────────────────────────────────────────────┐
│  EXECUTE the tool                            │
└─────────────────────────────────────────────┘
         ↓ (result)
┌─────────────────────────────────────────────┐
│  LAYER 4: HookRunner (PostToolUse)           │
│  "Run user scripts after execution"         │
│  Attach feedback, validate output           │
│  Shell scripts in ~/.hermes/hooks/post/      │
│                                              │
│  LAYER 5: AgentGuard                         │
│  "Is the agent looping, stalling, drifting?" │
│  Loop breaker + Heartbeat + Drift detector   │
│  Cost caps with hard stops                   │
│  (agentguard SDK, also available separately) │
└─────────────────────────────────────────────┘
         ↓
    Return result to agent
```

## Why 5 Layers?

| Layer | Problem | Failure Mode Without It |
|-------|---------|----------------------|
| Permission | Tool shouldn't run in this mode | Agent writes to wrong directory |
| PreHook | Custom policy (not coded) | Can't change rules without redeploying |
| Approval | Command is dangerous | `rm -rf /` destroys system |
| PostHook | Output validation needed | Silent corruption in results |
| AgentGuard | Agent is looping/stalling | Cost explosion, infinite loops |

**Layers 1+2 authorize.** Layers 3+4 validate. **Layer 5 monitors.**
Together: complete perimeter.

---

## Quick Start

```python
from stack import HardenedAgent, build_pipeline

# Build the full 5-layer pipeline
pipeline = build_pipeline(
    mode="workspace-write",
    workspace_root="./my-project",
    deny_tools=["rm", "git_push --force"],
    deny_prefixes=["sudo ", "rm -rf "],
    guard_max_cost=5.0,
    guard_max_steps=100,
    hooks_dir="./hooks",
)

# Create the agent
agent = HardenedAgent(
    pipeline=pipeline,
    model="your-model",
    tools=["read_file", "write_file", "terminal", "search_files"],
)

# Run a task
result = agent.run("Refactor the auth module")
```

### Permission Modes

```python
# Read-only: agent can inspect but not modify
pipeline = build_pipeline(mode="read-only")

# Workspace-write: read + write within project (safe default)
pipeline = build_pipeline(mode="workspace-write", workspace_root="./project")

# Danger-full-access: anything goes (approval.py still catches dangerous cmds)
pipeline = build_pipeline(mode="danger-full-access")
```

### Subagent Delegation

```python
# Parent delegates scoped permissions to child
child_policy = parent_pipeline.policy.derive(
    mode="read-only"  # subagent can only read
)

# Or for specific work
child_policy = parent_pipeline.policy.derive(
    mode="workspace-write",
    workspace_root="./project/data/",
)
```

---

## Example Hooks

### Block sudo commands
```bash
# ~/.hermes/hooks/pre/terminal/deny-sudo.sh
#!/bin/bash
cmd=$(python3 -c "import sys,json; print(json.load(sys.stdin)['args'].get('command',''))")
case "$cmd" in
  "sudo"*) echo "Blocked: sudo is denied" >&2; exit 1;;
esac
exit 0
```

### Log all tool calls
```bash
# ~/.hermes/hooks/posttask/audit-log.sh
#!/bin/bash
ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
tool=$(python3 -c "import sys,json; print(json.load(sys.stdin)['tool_name'])")
echo "$ts $tool" >> ~/.hermes/audit.log
exit 0
```

---

## Examples

| Example | What it shows |
|---------|--------------|
| `examples/minimal_agent.py` | Standalone agent using the stack |
| `examples/hermes_integration.py` | Wiring into Hermes Agent |
| `examples/claude_code_wrapper.py` | Hardened Claude Code delegation |
| `examples/multi_tenant.py` | Per-tenant permission policies |

---

## Architecture Decisions

### Fail-open design
Every layer catches its own exceptions and continues. If PermissionPolicy crashes, the tool call proceeds. If a hook times out, it's skipped. This means **zero regression risk** — you can add and remove layers without breaking existing workflows.

### Shell hooks, not Python
The HookRunner runs shell scripts, not Python callbacks. This means:
- **No code changes needed** — drop a script, it runs
- **Language agnostic** — bash, Python, Node, whatever
- **User-configurable** — customize without touching the codebase
- **Auditable** — human-readable scripts in a known directory

### Workspace boundary enforcement
When `mode="workspace-write"` and `workspace_root` is set, the PermissionPolicy blocks any write operation outside the workspace. Relative paths are allowed (they resolve via the working directory). This is perfect for giving Claude Code a worktree directory — it can't touch system files or configs outside the project.

---

## License

MIT
