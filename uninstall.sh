#!/bin/bash
# ClaudeSync uninstaller: quits ClaudeSync and stops it opening at login.
# Leaves ~/Applications/ClaudeSync.app, the files in ~/.claude/scripts and the sync backups in
# ~/Library/Application Support/Claude/session-sync-backups in place. Delete them by hand if you want.
set -euo pipefail
S="$HOME/.claude/scripts/build_claudesync.sh"
[ -x "$S" ] || S="$(cd "$(dirname "$0")" && pwd)/scripts/build_claudesync.sh"
exec "$S" --uninstall
