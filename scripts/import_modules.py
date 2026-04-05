"""Reference implementation — permission module.

Copied from ~/Dev/hermes-agent/tools/permission.py with Hermes dependency removal.
See: tools/permission.py in the Hermes Agent repo.
"""
import sys, os
from pathlib import Path

# Copy from hermes-agent
hermes_agent = Path.home() / ".hermes" / "hermes-agent"
src = hermes_agent / "tools" / "permission.py"

if not src.exists():
    print(f"ERROR: {src} not found — is hermes-agent installed?")
    sys.exit(1)

content = src.read_text()
# Update imports to use relative stack references
content = content.replace(
    'from pathlib import Path',
    'from pathlib import Path\nimport sys\nsys.path.insert(0, str(Path(__file__).parent.parent.parent / "hermes-agent"))'
)

dest = Path(__file__).parent / "stack" / "permission_ref.py"
dest.write_text(content)
print(f"Copied {src.name} → {dest}")

# Also check hooks.py
src_hooks = hermes_agent / "tools" / "hooks.py"
if src_hooks.exists():
    dest_hooks = Path(__file__).parent / "stack" / "hooks_ref.py"
    hooks_content = src_hooks.read_text()
    dest_hooks.write_text(hooks_content)
    print(f"Copied {src_hooks.name} → {dest_hooks}")
else:
    print(f"WARNING: {src_hooks} not found")
