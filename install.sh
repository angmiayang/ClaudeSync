#!/bin/bash
# ClaudeSync installer.
#
#   ./install.sh    copy the files to ~/.claude/scripts, then build, install and start ClaudeSync
#
# Builds from source on purpose, like TeamsAwake: a locally built app is not quarantined by
# Gatekeeper. Needs macOS 13 or later and Apple's command line tools (xcode-select --install).
# Any older copy of a file in ~/.claude/scripts that differs is kept as <file>.bak-<date-time>.
set -euo pipefail
cd "$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.claude/scripts"
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"

for f in sync_claude_sessions.py sidebar_local_sync.py ClaudeSync.swift ClaudeSyncIcon.swift build_claudesync.sh; do
  if [ -e "$DEST/$f" ] && ! cmp -s "scripts/$f" "$DEST/$f"; then
    cp -p "$DEST/$f" "$DEST/$f.bak-$STAMP"
    echo "Kept your previous $f as $f.bak-$STAMP"
  fi
  cp "scripts/$f" "$DEST/$f"
done
chmod +x "$DEST/build_claudesync.sh"

if [ ! -e "$DEST/claudesync_accounts.json" ]; then
  cp scripts/claudesync_accounts.example.json "$DEST/claudesync_accounts.json"
  echo "Optional: add your account names to $DEST/claudesync_accounts.json"
fi

exec "$DEST/build_claudesync.sh" "$@"
