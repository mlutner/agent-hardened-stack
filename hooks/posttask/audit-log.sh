#!/bin/bash
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Audit log — record every tool call
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Location: ~/.hermes/hooks/posttask/audit-log.sh
#
# This hook runs AFTER every tool call, regardless of which tool.
# It appends a timestamp + tool name to the audit log.
#
# To enable:
#   chmod +x ~/.hermes/hooks/posttask/audit-log.sh
#   mkdir -p ~/.hermes/logs

ts=$(date -u +"%Y-%m-%dT%H:%M:%SZ")
tool_name=$(echo "$(cat)" | python3 -c "import sys, json; print(json.load(sys.stdin)['tool_name'])" 2>/dev/null)
task_id=$(echo "$(cat)" | python3 -c "import sys, json; print(json.load(sys.stdin).get('task_id', 'default'))" 2>/dev/null)

if [ -n "$tool_name" ]; then
    log_dir="${HERMES_HOME:-$HOME/.hermes}/logs"
    mkdir -p "$log_dir"
    echo "$ts [$task_id] $tool_name" >> "$log_dir/audit.log"
fi

exit 0
