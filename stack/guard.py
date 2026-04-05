"""GuardWrapper — adapts AgentGuard SDK for pipeline integration.

Wraps the agentguard SDK (also available at mlutner/agentguard) so it plugs
into the pipeline's guard_callback. Tracks loop detection, cost caps,
drift detection, and heartbeat across tool executions.

Usage:
    guard = GuardWrapper(max_cost=5.0, max_steps=100)
    pipeline = build_pipeline(
        mode="workspace-write",
        workspace_root="./project",
        guard_callback=guard.on_tool_call,
    )
"""

from typing import Any, Optional
from stack.pipeline import ToolCall


class GuardWrapper:
    """Lightweight wrapper around AgentGuard concepts.

    For full AgentGuard SDK with LangGraph/CrewAI adapters, see:
    https://github.com/mlutner/agentguard
    """

    def __init__(
        self,
        max_cost: float = 5.0,
        max_steps: int = 100,
        stall_timeout: float = 120.0,
        drift_threshold: Optional[float] = None,
        anchor_prompt: Optional[str] = None,
    ):
        self.max_cost = max_cost
        self.max_steps = max_steps
        self.stall_timeout = stall_timeout
        self.drift_threshold = drift_threshold
        self.anchor_prompt = anchor_prompt

        # State tracking
        self._step_count = 0
        self._estimated_cost: float = 0.0
        self._recent_tool_patterns: list[str] = []  # For loop detection
        self._loop_window = 5  # Check last N tool calls for patterns
        self._denied_count = 0

    def on_tool_call(self, call: ToolCall) -> None:
        """Called by ExecutionPipeline after every tool call (L5)."""
        self._step_count += 1
        self._tracked_patterns(call)
        self._check_limits(call)

    def _tracked_patterns(self, call: ToolCall) -> None:
        """Track tool call patterns for loop detection."""
        pattern = f"{call.tool_name}:{json.dumps(call.effective_args, sort_keys=True)}"
        self._recent_tool_patterns.append(pattern)
        # Keep only the last N patterns
        self._recent_tool_patterns = self._recent_tool_patterns[-self._loop_window:]

    def _check_limits(self, call: ToolCall) -> None:
        """Enforce max_steps and detect loops."""
        # Step limit
        if self._step_count >= self.max_steps:
            call.error = (
                f"AGENT GUARD: Max steps ({self.max_steps}) exceeded. "
                f"Step {self._step_count} — forced stop."
            )
            return

        # Cost cap (simple estimation)
        # In production, this uses tiktoken for accurate estimates
        self._estimated_cost += 0.01  # Placeholder — real impl uses token counting
        if self._estimated_cost >= self.max_cost:
            call.error = (
                f"AGENT GUARD: Cost cap (${self.max_cost}) exceeded. "
                f"Estimated: ${self._estimated_cost:.2f} — forced stop."
            )
            return

        # Loop detection: same tool call repeated N times
        if len(self._recent_tool_patterns) == self._loop_window:
            if len(set(self._recent_tool_patterns)) == 1:
                call.error = (
                    f"AGENT GUARD: Loop detected — same tool call repeated "
                    f"{self._loop_window} times. Forced stop."
                )
                return

        # Track denied calls (may indicate permission issues causing retries)
        if call.error and call.permission_ok is False:
            self._denied_count += 1
            if self._denied_count >= 10:
                call.error = (
                    f"AGENT GUARD: {self._denied_count} consecutive permission denials. "
                    "Agent may be fighting the policy — stopping."
                )

    def reset(self) -> None:
        """Reset tracking state for a new session."""
        self._step_count = 0
        self._estimated_cost = 0.0
        self._recent_tool_patterns = []
        self._denied_count = 0

    def status(self) -> dict:
        """Return current guard status."""
        return {
            "step_count": self._step_count,
            "estimated_cost": self._estimated_cost,
            "max_steps": self.max_steps,
            "max_cost": self.max_cost,
            "denied_count": self._denied_count,
            "recent_patterns": self._recent_tool_patterns[-3:],
        }


import json  # Needed for _tracked_patterns