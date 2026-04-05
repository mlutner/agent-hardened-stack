"""Multi-tenant agent setup — per-tenant permission policies.

Shows how Recon V2 (and future platforms) give each tenant/workspace
its own permission scope. Tenants can't read or write to other tenants' data.
"""

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).absolute().parent.parent))

from stack import build_pipeline, PermissionPolicy


class TenantContext:
    """Represents a tenant/workspace with its own permission boundaries."""
    
    def __init__(self, tenant_id: str, workspace_root: str, tier: str = "standard"):
        self.tenant_id = tenant_id
        self.workspace_root = Path(workspace_root)
        self.tier = tier
        
        # Higher tiers get more permissions
        if tier == "enterprise":
            self.mode = "danger-full-access"
            self.max_cost = 50.0
        elif tier == "standard":
            self.mode = "workspace-write"
            self.max_cost = 10.0
        else:  # trial
            self.mode = "read-only"
            self.max_cost = 2.0
    
    def create_pipeline(self) -> tuple:
        """Create the full hardened pipeline for this tenant."""
        deny_prefixes = [
            "sudo ", "rm -rf ", "mkfs", "fdisk", "dd ",
            "> /dev/", "> /proc/", "> /sys/",
        ]
        
        # Deny terminal tool entirely in read-only mode
        deny_tools = []
        if self.mode == "read-only":
            deny_tools = ["terminal", "execute_code", "write_file"]
        
        return build_pipeline(
            mode=self.mode,
            workspace_root=str(self.workspace_root),
            deny_tools=deny_tools,
            deny_prefixes=deny_prefixes,
        )


def verify_tenant_isolation():
    """Test that tenants cannot access each other's data."""
    
    tenant_a = TenantContext("clearpoint-hr", "/data/tenants/clearpoint-hr", "enterprise")
    tenant_b = TenantContext("acme-corp", "/data/tenants/acme-corp", "standard")
    tenant_c = TenantContext("trial-demo", "/data/tenants/trial-demo", "trial")
    
    pipeline_a = tenant_a.create_pipeline()
    policy_a = pipeline_a.policy
    
    pipeline_b = tenant_b.create_pipeline()
    policy_b = pipeline_b.policy
    
    pipeline_c = tenant_c.create_pipeline()
    policy_c = pipeline_c.policy
    
    print("Tenant isolation tests:")
    print()
    
    # Tenant A can write to its own data
    a_write_self = policy_a.authorize_tool(
        "write_file",
        {"path": "/data/tenants/clearpoint-hr/reports/tam.json", "content": "..."}
    )
    print(f"  A writes to own data: {'✅ PASS' if a_write_self[0] else '❌ FAIL'}")
    
    # Tenant A can't read Tenant B's data (outside workspace)
    a_read_b = policy_a.authorize_tool(
        "read_file",
        {"path": "/data/tenants/acme-corp/config.json"}
    )
    print(f"  A reads B's data → {'✅ BLOCKED (correct)' if not a_read_b[0] else '❌ LEAKED!'}")
    print(f"    Reason: {a_read_b[1][:80]}")
    
    # Tenant B can't write to system config
    b_write_system = policy_b.authorize_tool(
        "write_file",
        {"path": "/etc/nginx/nginx.conf", "content": "hacked"}
    )
    print(f"  B writes to /etc/ → {'✅ BLOCKED' if not b_write_system[0] else '❌ LEAKED!'}")
    
    # Trial tenant can't write anywhere
    c_write = policy_c.authorize_tool(
        "write_file",
        {"path": "/data/tenants/trial-demo/test.txt", "content": "hello"}
    )
    print(f"  Trial tenant writes to own data → {'✅ BLOCKED (correct)' if not c_write[0] else '❌ TRIAL CAN WRITE!'}")
    
    # Trial tenant can read
    c_read = policy_c.authorize_tool(
        "read_file",
        {"path": "/data/tenants/trial-demo/config.json"}
    )
    print(f"  Trial tenant reads own data → {'✅ PASS' if c_read[0] else '❌ FAIL'}")
    
    # Enterprise tenant can use terminal (danger-full-access mode)
    a_terminal = policy_a.authorize_tool(
        "terminal",
        {"command": "npx vite build"}
    )
    print(f"  Enterprise uses terminal → {'✅ PASS' if a_terminal[0] else '❌ FAIL'}")
    
    # Standard tenant can use terminal
    b_terminal = policy_b.authorize_tool(
        "terminal",
        {"command": "echo hello"}
    )
    print(f"  Standard uses terminal → {'✅ PASS' if b_terminal[0] else '❌ FAIL'}")
    
    # Trial tenant can't use terminal
    c_terminal = policy_c.authorize_tool(
        "terminal",
        {"command": "echo hello"}
    )
    print(f"  Trial uses terminal → {'✅ BLOCKED (correct)' if not c_terminal[0] else '❌ TRIAL CAN EXECUTE!'}")
    
    print()
    print(f"Guard status A: {pipeline_a.policy.mode}, cost cap: ${tenant_a.max_cost}")
    print(f"Guard status B: {pipeline_b.policy.mode}, cost cap: ${tenant_b.max_cost}")
    print(f"Guard status C: {pipeline_c.policy.mode}, cost cap: ${tenant_c.max_cost}")


def test_subagent_delegation():
    """Test that subagents get scoped down permissions."""
    from stack import PermissionPolicy
    
    print()
    print("Subagent delegation tests:")
    
    # Parent: enterprise tenant with full access
    parent = PermissionPolicy(
        mode="enterprise",
        workspace_root="/data/tenants/clearpoint-hr",
    )
    
    # Spawn a research-only subagent
    research_agent = PermissionPolicy(
        mode="read-only",
        workspace_root="/data/tenants/clearpoint-hr",
    )
    
    # Spawn a data-processing subagent
    data_agent = PermissionPolicy(
        mode="workspace-write",
        workspace_root="/data/tenants/clearpoint-hr/data",
    )
    
    test_cases = [
        ("Research agent reads config", research_agent.authorize_tool("read_file", {"path": "config.json"})),
        ("Research agent writes data", research_agent.authorize_tool("write_file", {"path": "output.json", "content": "..."})),
        ("Data agent reads config", data_agent.authorize_tool("read_file", {"path": "config.json"})),
        ("Data agent writes to data/", data_agent.authorize_tool("write_file", {"path": "/data/tenants/clearpoint-hr/data/output.json", "content": "..."})),
        ("Data agent writes to project root", data_agent.authorize_tool("write_file", {"path": "/data/tenants/clearpoint-hr/main.py", "content": "..."})),
    ]
    
    for name, (allowed, reason) in test_cases:
        status = "✅" if allowed else "🔒"
        print(f"  {status} {name} → {allowed}")
        if not allowed:
            print(f"    Reason: {reason[:60]}")


if __name__ == "__main__":
    verify_tenant_isolation()
    test_subagent_delegation()
