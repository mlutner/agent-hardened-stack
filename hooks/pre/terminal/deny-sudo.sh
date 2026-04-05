#!/bin/bash
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Block sudo commands via pre-execution hook
# ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Location: ~/.hermes/hooks/pre/terminal/deny-sudo.sh
#
# This hook runs BEFORE any terminal tool execution.
# It blocks commands starting with "sudo " regardless of the permission mode.
#
# To enable:
#   chmod +x ~/.hermes/hooks/pre/terminal/deny-sudo.sh

data=$(cat)
cmd=$(echo "$data" | python3 -c "import sys, json; print(json.load(sys.stdin)['args'].get('command', ''))")

case "$cmd" in
  "sudo "*)
    echo "Blocked: sudo is denied by workspace policy" >&2
    exit 1
    ;;
esac

exit 0
