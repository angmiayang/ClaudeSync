#!/usr/bin/env python3
"""Keep Claude desktop (Code tab) sessions the same on every account on this Mac.

The desktop app keeps a separate session list and sidebar layout per account:
  sessions: ~/Library/Application Support/Claude/claude-code-sessions/<account>/<id>/local_*.json
  sidebar:  ~/Library/Application Support/Claude/claude_desktop_config.json
            (preferences.epitaxyPrefs: dframe-code-sections and dframe-group-scopes)
The conversation histories live in ~/.claude/projects and are shared by every account,
so copying the small session records is enough for a session to appear on another account.

This script is run by the ClaudeSync menu bar app (~/Applications/ClaudeSync.app) every time
Claude quits, and by its Switch Account menu item (quit Claude, sync, reopen Claude).
To run it by hand: python3 ~/.claude/scripts/sync_claude_sessions.py
Add --dry-run to only show what would change.

Rules:
  * Nothing is ever deleted. Every file that gets changed is backed up first to
    ~/Library/Application Support/Claude/session-sync-backups/<timestamp>/.
  * Sessions: each account gets the sessions it is missing and the newest version of
    the ones it has. While Claude is open, the account you are signed in to only
    receives missing sessions, because the app is using its records.
  * A session you deleted in any account is not copied anywhere else.
  * Sidebar filing (which of this Mac's sessions is in which section, and their dragged
    order): copied from the account signed in when Claude quit to every other account, by
    sidebar_local_sync.py, before the sessions are synced. Claude keeps this part only on
    this Mac and reads it again at every start.
  * Sidebar sections: each account's section list lives in its cloud copy, and Claude
    replaces anything written to it from outside. Create sections once per account inside
    Claude (by hand, or by asking Claude to use its sidebar tools); they then stay. This script only gives a brand-new
    account (one with no sidebar yet) the sidebar of the account used last, when Claude
    is quit.
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

APP = Path.home() / "Library" / "Application Support" / "Claude"
ROOT = APP / "claude-code-sessions"
CONFIG = APP / "claude_desktop_config.json"
BACKUPS = APP / "session-sync-backups"
SIDEBAR_KEYS = ("dframe-code-sections", "dframe-group-scopes")


def claude_is_running() -> bool:
    out = subprocess.run(["ps", "-axo", "comm"], capture_output=True, text=True).stdout
    return any(line.strip().endswith("/Claude.app/Contents/MacOS/Claude") for line in out.splitlines())


def activity(path: Path) -> float:
    try:
        data = json.loads(path.read_text())
        return float(data.get("lastActivityAt") or 0) / 1000.0 or path.stat().st_mtime
    except Exception:
        return path.stat().st_mtime


def title(path: Path) -> str:
    try:
        return json.loads(path.read_text()).get("title") or path.name
    except Exception:
        return path.name


def sync_sessions(folders, active, running, dry, backup_dir):
    deleted = {p.name[len("deleted_"):] for f in folders for p in f.glob("deleted_*")}
    best = {}
    for f in folders:
        for rec in f.glob("local_*.json"):
            sid = rec.name[len("local_"):-len(".json")]
            if sid in deleted:
                continue
            if sid not in best or activity(rec) > activity(best[sid]):
                best[sid] = rec

    added = updated = 0
    for f in folders:
        acct = f.parent.name
        protect = running and acct == active
        label = acct[:8] + (" (signed in now)" if acct == active else "")
        for sid, src in sorted(best.items()):
            if src.parent == f:
                continue
            dst = f / src.name
            if not dst.exists():
                action = "add"
            elif not protect and activity(src) > activity(dst):
                action = "update"
            else:
                continue
            print(f"[{label}] session {action}: {title(src)}")
            if dry:
                continue
            if action == "update":
                bdir = backup_dir / "claude-code-sessions" / acct / f.name
                bdir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, bdir / dst.name)
                updated += 1
            else:
                added += 1
            tmp = dst.with_suffix(".json.synctmp")
            shutil.copy2(src, tmp)
            tmp.replace(dst)
    return added, updated


def manual_sections(prefs, scope):
    secs = prefs.get("dframe-code-sections", {}).get(scope, {}).get("sections", [])
    return [s for s in secs if s.get("kind") == "manual"]


def pick_source(prefs, scopes, active):
    """The account used last is the master, unless it has no sections of its own yet
    (a brand-new account). Then the account with the most sections is used instead,
    so a new, empty account never wipes the others."""
    last = next((s for s in scopes if active and s.startswith(active + "/")), None)
    if last and manual_sections(prefs, last):
        return last
    ranked = sorted(scopes, key=lambda s: len(manual_sections(prefs, s)), reverse=True)
    if ranked and manual_sections(prefs, ranked[0]):
        return ranked[0]
    # Nobody has sections yet (a new Mac): build them in the account used last, if the
    # app has already written a sidebar layout for it.
    return last if last and prefs.get("dframe-code-sections", {}).get(last) else None


def sync_sidebar(folders, active, dry, backup_dir):
    cfg = json.loads(CONFIG.read_text())
    prefs = cfg.setdefault("preferences", {}).setdefault("epitaxyPrefs", {})
    scopes = [f"{f.parent.name}/{f.name}" for f in folders]
    source = pick_source(prefs, scopes, active)
    if not source:
        print("Sidebar: no account has sections yet; skipped.")
        return 0
    # Only a brand-new account (no sidebar yet) gets a copy. Claude keeps the sidebar of an
    # account it already knows in its own storage and would overwrite a copy anyway.
    changed = 0
    for target in scopes:
        if target == source or prefs.get("dframe-code-sections", {}).get(target):
            continue
        print(f"[{target[:8]}] new account: starting its sidebar from {source[:8]}")
        for key in SIDEBAR_KEYS:
            src_val = prefs.get(key, {}).get(source)
            if src_val is None or prefs.get(key, {}).get(target) == src_val:
                continue
            prefs.setdefault(key, {})[target] = json.loads(json.dumps(src_val))
            changed += 1

    if changed and not dry:
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CONFIG, backup_dir / CONFIG.name)
        tmp = CONFIG.with_suffix(".json.synctmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
        tmp.replace(CONFIG)
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not ROOT.is_dir():
        print(f"No session folder found at {ROOT}")
        return 1
    try:
        active = json.loads((APP / "config.json").read_text()).get("lastKnownAccountUuid")
    except Exception:
        active = None

    folders = [sub for acct in sorted(ROOT.iterdir()) if acct.is_dir()
               for sub in sorted(acct.iterdir()) if sub.is_dir()]
    if not folders:
        print("No account folders found yet. Open Claude, sign in, start one session, then run this again.")
        return 0

    running = claude_is_running()
    backup_dir = BACKUPS / time.strftime("%Y%m%d-%H%M%S")

    # The sidebar filing goes first: it must see only the sessions the account used last really
    # had, before the session sync copies the other accounts' sessions into it.
    filing = 0
    if not running:
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import sidebar_local_sync
            filing = sidebar_local_sync.run(active, dry=args.dry_run, backup_dir=backup_dir)
        except Exception as e:
            print(f"Sidebar filing: failed ({e!r}); the sessions are still synced.")

    added, updated = sync_sessions(folders, active, running, args.dry_run, backup_dir)
    if running:
        print("Sidebar: skipped because Claude is open. A new account gets its sidebar the next time Claude quits.")
        sidebar = 0
    else:
        sidebar = sync_sidebar(folders, active, args.dry_run, backup_dir)

    if args.dry_run:
        print("Dry run only. Nothing was changed.")
    else:
        print(f"Done: {added} sessions added, {updated} updated, {sidebar} sidebar settings copied, "
              f"{filing} accounts got the sidebar filing."
              + (f" Backups in {backup_dir}" if backup_dir.exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
