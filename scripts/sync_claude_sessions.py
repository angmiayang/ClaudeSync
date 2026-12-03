#!/usr/bin/env python3
"""Keep Claude desktop (Code tab) sessions and sidebar sections the same on every account on this Mac.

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
  * Sidebar sections (01_AdminOS etc.) are copied from the account you used last to
    the other accounts, so they look the same. This step only runs when Claude is quit,
    because the app rewrites that settings file while it is open.
  * A session you deleted in any account is not copied anywhere else.
  * Sections keep the order you arranged them in (drag them in the sidebar).
  * Every folder named like ~/ClaudeOS/<NN_Name>/ always has a section called <NN_Name>.
    If one goes missing (or you add a new folder), it is created again next to its
    number neighbours. To remove a section for good, rename or remove its folder first.
  * A session started inside ~/ClaudeOS/<NN_Name>/ is filed into the section <NN_Name>,
    unless you have already filed it somewhere yourself.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

APP = Path.home() / "Library" / "Application Support" / "Claude"
ROOT = APP / "claude-code-sessions"
CONFIG = APP / "claude_desktop_config.json"
BACKUPS = APP / "session-sync-backups"
CLAUDEOS = Path.home() / "ClaudeOS"
NUMBERED = re.compile(r"^(\d+)_")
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


def ensure_sections(prefs, scope):
    """Make sure every ~/ClaudeOS/<NN_Name> folder has a section called <NN_Name>.
    A missing section is inserted after the nearest lower-numbered section, so the
    order you arranged stays as it is."""
    entry = prefs.get("dframe-code-sections", {}).get(scope)
    if not CLAUDEOS.is_dir() or not entry or not entry.get("sections"):
        return 0
    secs = sorted(entry["sections"], key=lambda s: s.get("order", 0))
    have = {s.get("name") for s in secs if s.get("kind") == "manual"}
    wanted = sorted((d.name for d in CLAUDEOS.iterdir() if d.is_dir() and NUMBERED.match(d.name)),
                    key=lambda n: int(NUMBERED.match(n).group(1)))
    template = next((s for s in reversed(secs) if s.get("kind") == "manual"), {})
    added = 0
    for name in wanted:
        if name in have:
            continue
        num = int(NUMBERED.match(name).group(1))
        pos = None
        for i, s in enumerate(secs):
            m = s.get("kind") == "manual" and NUMBERED.match(s.get("name") or "")
            if m and int(m.group(1)) < num:
                pos = i + 1
        if pos is None:  # nothing lower: put it before the first section of yours, else before Recents
            pos = next((i for i, s in enumerate(secs) if s.get("kind") == "manual"),
                       next((i for i, s in enumerate(secs) if s.get("kind") == "sessions"), len(secs)))
        secs.insert(pos, {
            "id": f"cg-{uuid.uuid4()}", "kind": "manual", "v": 2, "name": name, "members": [],
            "sortBy": template.get("sortBy", "recency"), "ascending": template.get("ascending", False),
            "show": json.loads(json.dumps(template.get("show") or
                                          {"metadata": False, "emptyGroups": False, "sideChats": False, "slack": True})),
            "collapsed": False, "shown": True})
        have.add(name)
        print(f"[{scope[:8]}] sidebar: section {name} was missing; created it again")
        added += 1
    if added:
        for i, s in enumerate(secs):
            s["order"] = i
        entry["sections"] = secs
    return added


def auto_file(prefs, scope, folders):
    """File sessions started inside ~/ClaudeOS/<NN_Name>/ into the section called <NN_Name>.
    Sessions you have already filed (or moved) yourself are left alone, as are archived
    sessions and sessions nested under another session. A session whose section was
    deleted is filed again."""
    by_name = {s.get("name"): s.get("id") for s in manual_sections(prefs, scope)}
    section_ids = set(by_name.values())
    gs = prefs.setdefault("dframe-group-scopes", {}).setdefault(
        scope, {"groups": [], "assignments": {}, "order": {}})
    assignments = gs.setdefault("assignments", {})
    groups = gs.setdefault("groups", [])
    deleted = {p.name[len("deleted_"):] for f in folders for p in f.glob("deleted_*")}
    seen, filed = set(), 0
    for f in folders:
        for rec in f.glob("local_*.json"):
            sid = rec.name[len("local_"):-len(".json")]
            if sid in seen or sid in deleted:
                continue
            seen.add(sid)
            try:
                d = json.loads(rec.read_text())
            except Exception:
                continue
            if d.get("isArchived") or d.get("spawnedFrom") or d.get("forkedFromSessionId"):
                continue
            try:
                rel = Path(d.get("cwd") or d.get("originCwd") or "").relative_to(CLAUDEOS)
            except ValueError:
                continue
            section_id = by_name.get(rel.parts[0]) if rel.parts else None
            key = "code:" + d.get("sessionId", "local_" + sid)
            if not section_id or assignments.get(key) in section_ids:
                continue
            assignments[key] = section_id
            if not any(g.get("id") == section_id for g in groups):
                groups.append({"id": section_id, "name": rel.parts[0], "mode": "code"})
            print(f"[{scope[:8]}] sidebar: file \"{d.get('title') or sid}\" under {rel.parts[0]}")
            filed += 1
    return filed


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
    print(f"Sidebar: using the layout from {source[:8]}")

    # The section order is copied exactly as you arranged it in the sidebar.
    changed = ensure_sections(prefs, source)
    changed += auto_file(prefs, source, folders)
    for target in scopes:
        if target == source:
            continue
        for key in SIDEBAR_KEYS:
            src_val = prefs.get(key, {}).get(source)
            if src_val is None or prefs.get(key, {}).get(target) == src_val:
                continue
            print(f"[{target[:8]}] sidebar: copy {key} from {source[:8]}")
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

    added, updated = sync_sessions(folders, active, running, args.dry_run, backup_dir)
    if running:
        print("Sidebar sections: skipped because Claude is open. They are copied the next time Claude quits.")
        sidebar = 0
    else:
        sidebar = sync_sidebar(folders, active, args.dry_run, backup_dir)

    if args.dry_run:
        print("Dry run only. Nothing was changed.")
    else:
        print(f"Done: {added} sessions added, {updated} updated, {sidebar} sidebar settings copied."
              + (f" Backups in {backup_dir}" if backup_dir.exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
