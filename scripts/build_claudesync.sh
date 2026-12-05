#!/bin/bash
# Builds ClaudeSync (the menu bar app) from ClaudeSync.swift and its icon from ClaudeSyncIcon.swift,
# installs it as ~/Applications/ClaudeSync.app and starts it. ClaudeSync opens at login through
# "Open at login" in its own menu (a normal macOS login item, the same as TeamsAwake), which is
# ticked the first time it runs.
# A replaced app is saved as a zip in ~/.claude/backups/claudesync-app-<date-time>/.
#
#   build_claudesync.sh               build, install and start
#   build_claudesync.sh --only DIR    only build, into DIR (for testing)
#   build_claudesync.sh --uninstall   quit ClaudeSync and stop it opening at login (the app stays)
#
# Needs Apple's command line tools (install with: xcode-select --install).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NAME="ClaudeSync"
ID="local.claude-sync"
APP="$HOME/Applications/$NAME.app"
LSREG=/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister
# Version 3.0 used a launchd agent instead of a login item. It is moved into the backup folder.
OLD_LABEL="local.claudesync"
OLD_AGENT="$HOME/Library/LaunchAgents/$OLD_LABEL.plist"
BK="$HOME/.claude/backups/claudesync-app-$(date +%Y%m%d-%H%M%S)"

stop_running() {
  launchctl bootout "gui/$(id -u)/$OLD_LABEL" 2>/dev/null || true
  for p in "$NAME" "Claude Sync"; do
    if pgrep -xq "$p"; then
      osascript -e "tell application id \"$ID\" to quit" 2>/dev/null || true
      sleep 1
      pkill -x "$p" 2>/dev/null || true
    fi
  done
}

retire_old_agent() {
  if [ -e "$OLD_AGENT" ]; then
    mkdir -p "$BK"
    mv "$OLD_AGENT" "$BK/"
    echo "Old launch agent moved to $BK"
  fi
}

if [ "${1:-}" = "--uninstall" ]; then
  stop_running
  if [ -x "$APP/Contents/MacOS/$NAME" ]; then "$APP/Contents/MacOS/$NAME" --remove-login-item || true; fi
  retire_old_agent
  echo "ClaudeSync quit and will not open at login. The app is still in $APP."
  exit 0
fi

OUT="$(mktemp -d)"
[ "${1:-}" = "--only" ] && OUT="$2"
if [ -e "$OUT/$NAME.app" ]; then echo "$OUT/$NAME.app already exists" >&2; exit 1; fi
WORK="$(mktemp -d)"
C="$OUT/$NAME.app/Contents"
mkdir -p "$C/MacOS" "$C/Resources"

swiftc -O -swift-version 5 -o "$C/MacOS/$NAME" "$HERE/ClaudeSync.swift"
swiftc -O -swift-version 5 -o "$WORK/makeicon" "$HERE/ClaudeSyncIcon.swift"
"$WORK/makeicon" "$WORK/AppIcon.iconset" >/dev/null
iconutil -c icns "$WORK/AppIcon.iconset" -o "$C/Resources/AppIcon.icns"
cat > "$C/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleIdentifier</key><string>$ID</string>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleDisplayName</key><string>$NAME</string>
  <key>CFBundleExecutable</key><string>$NAME</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>3.3</string>
  <key>CFBundleVersion</key><string>6</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleIconName</key><string>AppIcon</string>
  <key>LSUIElement</key><true/>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
</dict></plist>
PLIST
codesign --force --deep -s - "$OUT/$NAME.app" 2>/dev/null
if [ "${1:-}" = "--only" ]; then echo "Built: $OUT/$NAME.app"; exit 0; fi

# Install: stop what is running, save older apps as zips (a zipped app cannot start by mistake),
# put the new app in place and start it.
stop_running
for old in "$APP" "$HOME/Applications/Claude Sync.app"; do
  if [ -e "$old" ]; then
    mkdir -p "$BK"
    ditto -c -k --keepParent "$old" "$BK/$(basename "$old").zip"
    "$LSREG" -u "$old" 2>/dev/null || true
    rm -rf "$old"
    echo "Previous app saved as $BK/$(basename "$old").zip"
  fi
done
retire_old_agent
mkdir -p "$HOME/Applications"
mv "$OUT/$NAME.app" "$APP"
"$LSREG" -f "$APP" 2>/dev/null || true
open "$APP"
sleep 3
if pgrep -xq "$NAME"; then echo "ClaudeSync is installed and running: $APP"; else echo "WARNING: ClaudeSync did not start" >&2; exit 1; fi
