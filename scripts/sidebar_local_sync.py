#!/usr/bin/env python3
"""Copy this Mac's part of the Claude Code-tab sidebar from the account used last to every
other account on this Mac. Run by sync_claude_sessions.py, which ClaudeSync runs each time
Claude quits.

Claude keeps two parts of each account's sidebar:
  * The section list (names, order, sort, collapsed). It lives in that account's cloud copy;
    Claude replaces anything written to it from outside.
  * Where this Mac's sessions are filed, and the order they were dragged into inside a section.
    That lives only on this Mac, in claude_desktop_config.json under
    preferences.epitaxyPrefs["dframe-group-scopes"]["<account>/<org>"]. Claude reads it again at
    every start and keeps it when the account signs in (tested on 2026-12-05).

When Claude quits, this script:
  1. Reads the filing of the account signed in at quit (the source) and saves it as the local
     layout: sidebar_local_layout.json (earlier versions in sidebar_backups/).
  2. Learns that account's section ids by name (sidebar_section_ids.json). While an account is
     signed in, its slot lists all of its sections; while it is signed out, only those that hold
     sessions from this Mac. So each account's ids are learned whenever it was used last.
  3. Writes the same filing into every other account's slot, matching sections by name:
       * a session the source account has is filed as in the source, or taken out of its section
         if it is not filed there;
       * a session the source account does not have keeps the target's filing;
       * a section's dragged order is copied when the source has one;
       * a session whose section the target does not have, or whose id is not known yet, is left
         as it is and reported.

Nothing is written while Claude is open, and the section list itself is never changed: create
sections once per account inside Claude (by hand, or by asking Claude to use its sidebar tools);
the account's cloud copy then
keeps them, also on other Macs.

By hand: python3 ~/.claude/scripts/sidebar_local_sync.py [--dry-run]   (Claude must be closed)
         python3 ~/.claude/scripts/sidebar_local_sync.py status
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

APP = Path.home() / "Library" / "Application Support" / "Claude"
CONFIG = APP / "claude_desktop_config.json"
APPCFG = APP / "config.json"
SESSIONS = APP / "claude-code-sessions"
SCRIPTS = Path.home() / ".claude" / "scripts"
LAYOUT = SCRIPTS / "sidebar_local_layout.json"
IDS = SCRIPTS / "sidebar_section_ids.json"
BACKUPS = SCRIPTS / "sidebar_backups"
LABELS = SCRIPTS / "claudesync_accounts.json"
GS, CS = "dframe-group-scopes", "dframe-code-sections"
KEEP_LAYOUT_BACKUPS = 50

# Testing only: SIDEBAR_LOCAL_TEST_DIR=<folder> uses <folder>/claude_desktop_config.json (a copy)
# and keeps the layout, ids and backups there; Claude being open is then ignored.
TEST_DIR = os.environ.get("SIDEBAR_LOCAL_TEST_DIR")
if TEST_DIR:
    CONFIG = Path(TEST_DIR) / "claude_desktop_config.json"
    LAYOUT, IDS, BACKUPS = (Path(TEST_DIR) / n for n in
                            ("sidebar_local_layout.json", "sidebar_section_ids.json", "backups"))


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def write_json(path, data):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    tmp.replace(path)


def label(acct):
    return (read_json(LABELS, {}) or {}).get(acct, f"account {acct[:8]}")


def claude_is_running():
    if TEST_DIR:
        return False
    out = subprocess.run(["ps", "-axo", "comm"], capture_output=True, text=True).stdout
    return any(l.strip().endswith("/Claude.app/Contents/MacOS/Claude") for l in out.splitlines())


def window_account():
    return (read_json(APPCFG, {}) or {}).get("lastKnownAccountUuid")


def manual(sections):
    return [s for s in sections or [] if s.get("kind") == "manual" and s.get("name")]


def session_id(key):
    return key.split(":", 1)[-1]


def session_records(acct):
    """{session id: title} for the sessions the account has on this Mac."""
    out = {}
    root = SESSIONS / acct
    for p in root.glob("*/local_*.json") if root.is_dir() else []:
        out[p.stem] = (read_json(p, {}) or {}).get("title") or p.stem
    return out


def learn_ids(ids, acct, slot_sections, groups):
    """Remember the account's section ids by name. Never forgets a name: an id that is gone only
    means a session filed there shows up unfiled, and a newer id replaces it."""
    entry = ids.setdefault(acct, {"names": {}})
    for g in groups or []:
        if g.get("name") and g.get("id"):
            entry["names"][g["name"]] = g["id"]
    for s in manual(slot_sections):
        entry["names"][s["name"]] = s["id"]
    return entry["names"]


def capture(prefs, scope):
    """The source account's filing, by section name."""
    cs = (prefs.get(CS, {}).get(scope) or {}).get("sections", [])
    gs = prefs.get(GS, {}).get(scope) or {}
    id2name = {g["id"]: g["name"] for g in gs.get("groups", []) if g.get("id") and g.get("name")}
    id2name.update({s["id"]: s["name"] for s in manual(cs)})
    return {
        "sections": [s["name"] for s in sorted(manual(cs), key=lambda s: s.get("order", 0))],
        "filing": {k: id2name[g] for k, g in gs.get("assignments", {}).items() if g in id2name},
        "order": {id2name[g]: list(v) for g, v in (gs.get("order") or {}).items() if g in id2name and v},
        "filedApart": list(gs.get("filedApart") or []),
    }


def apply_to(prefs, scope, layout, src_known, name2id):
    """Writes the layout's filing into one target slot. Returns (new slot, report)."""
    old = prefs.get(GS, {}).get(scope) or {"groups": [], "assignments": {}, "order": {}}
    g = copy.deepcopy(old)
    ids = dict(name2id)
    for s in manual((prefs.get(CS, {}).get(scope) or {}).get("sections", [])):
        ids[s["name"]] = s["id"]          # the slot's own ids are the newest
    before = dict(g.get("assignments", {}))
    assign = {k: v for k, v in before.items() if session_id(k) not in src_known}
    skipped = {}
    for k, name in layout["filing"].items():
        if name in ids:
            assign[k] = ids[name]
        else:
            skipped[k] = name
            if k in before:
                assign[k] = before[k]
    order = dict(g.get("order") or {})
    for name, lst in layout["order"].items():
        if name in ids:
            order[ids[name]] = list(lst)
    id2name = {v: k for k, v in ids.items()}
    id2name.update({x["id"]: x["name"] for x in g.get("groups", []) if x.get("id")})
    used = list(dict.fromkeys(list(assign.values()) + list(order)))
    have = {x["id"]: x for x in g.get("groups", []) if x.get("id")}
    g["groups"] = [have.get(i) or {"id": i, "name": id2name.get(i, i), "mode": "code"} for i in used]
    g["assignments"] = assign
    g["order"] = order
    if "filedApart" in g or layout["filedApart"]:
        g["filedApart"] = list(dict.fromkeys(
            [x for x in g.get("filedApart", []) if session_id(x) not in src_known]
            + [x for x in layout["filedApart"] if x in assign]))
    report = {
        "filed": {k: id2name.get(v, v) for k, v in assign.items() if before.get(k) != v},
        "unfiled": [k for k in before if k not in assign],
        "skipped": skipped,
        "changed": g != old,
    }
    return g, report


def run(active, dry=False, backup_dir=None, out=print):
    """The quit-time step. Returns the number of accounts whose filing changed."""
    if not active:
        out("Sidebar filing: no account was signed in; skipped.")
        return 0
    if claude_is_running():
        out("Sidebar filing: skipped because Claude is open.")
        return 0
    cfg = read_json(CONFIG)
    if cfg is None:
        out("Sidebar filing: could not read Claude's settings file; skipped.")
        return 0
    prefs = cfg.setdefault("preferences", {}).setdefault("epitaxyPrefs", {})
    scopes = list(dict.fromkeys(list(prefs.get(CS, {})) + list(prefs.get(GS, {}))))
    src = next((s for s in scopes if s.startswith(active + "/")), None)
    if not src or not manual((prefs.get(CS, {}).get(src) or {}).get("sections")):
        out(f"Sidebar filing: {label(active)} has no sections on this Mac yet; nothing copied.")
        return 0

    now = datetime.now().astimezone()
    when = now.isoformat(timespec="seconds")
    ids = read_json(IDS, {}) or {}
    for s in scopes:      # every slot lists real ids; the source's lists all of them
        learn_ids(ids, s.split("/")[0], (prefs.get(CS, {}).get(s) or {}).get("sections"),
                  (prefs.get(GS, {}).get(s) or {}).get("groups"))
    ids[active]["all_sections_seen"] = when
    layout = capture(prefs, src)
    records = session_records(active)
    src_known = set(records)

    changed, summary = 0, {}
    for s in scopes:
        if s == src or not prefs.get(CS, {}).get(s):
            continue
        acct = s.split("/")[0]
        new, rep = apply_to(prefs, s, layout, src_known, ids.get(acct, {}).get("names", {}))
        summary[acct] = {"label": label(acct), "filed": len(rep["filed"]), "unfiled": len(rep["unfiled"]),
                         "skipped": {session_id(k): v for k, v in rep["skipped"].items()}}
        if rep["changed"]:
            prefs.setdefault(GS, {})[s] = new
            changed += 1
        parts = []
        if rep["filed"]:
            parts.append("filed " + ", ".join(f"{records.get(session_id(k), session_id(k))} -> {v}"
                                              for k, v in rep["filed"].items()))
        if rep["unfiled"]:
            parts.append("took out " + ", ".join(records.get(session_id(k), session_id(k)) for k in rep["unfiled"]))
        known = ids.get(acct, {}).get("names", {})
        if rep["skipped"] and not known and not rep["filed"] and not rep["unfiled"]:
            out(f"Sidebar filing [{label(acct)}]: no sections known there yet; create them once in "
                f"Claude on that account, then use that account until Claude quits once.")
            continue
        if rep["skipped"]:
            parts.append("left as they are (no section of that name known there yet): " + ", ".join(
                f"{records.get(session_id(k), session_id(k))} ({v})" for k, v in rep["skipped"].items()))
        out(f"Sidebar filing [{label(acct)}]: " + ("; ".join(parts) if parts else "already matched"))

    if dry:
        out(f"Sidebar filing: dry run; would copy from {label(active)} to {changed} account(s).")
        return changed

    if LAYOUT.exists():
        BACKUPS.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LAYOUT, BACKUPS / f"sidebar_local_layout-{now:%Y%m%d-%H%M%S}.json")
        old = sorted(BACKUPS.glob("sidebar_local_layout-*.json"))
        for p in old[:-KEEP_LAYOUT_BACKUPS]:
            p.unlink()
    write_json(LAYOUT, {
        "about": "This Mac's sidebar filing, saved from the account signed in when Claude quit, and copied "
                 "to the other accounts. Written by sidebar_local_sync.py; do not edit.",
        "version": 1, "account": active, "label": label(active), "saved": when, "saved_epoch": now.timestamp(),
        "sections": layout["sections"],
        "filing": {session_id(k): v for k, v in layout["filing"].items()},
        "titles": {session_id(k): records.get(session_id(k), "") for k in layout["filing"]},
        "order": {n: [session_id(x) for x in v] for n, v in layout["order"].items()},
        "copied_to": summary,
    })
    write_json(IDS, ids)
    if changed:
        if claude_is_running():
            out("Sidebar filing: Claude was opened again before the write; nothing written.")
            return 0
        if backup_dir is not None:
            Path(backup_dir).mkdir(parents=True, exist_ok=True)
            shutil.copy2(CONFIG, Path(backup_dir) / "claude_desktop_config.before-sidebar-filing.json")
        tmp = CONFIG.with_suffix(".json.sidebartmp")
        tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
        tmp.replace(CONFIG)
    out(f"Sidebar filing: copied from {label(active)} to {changed} account(s).")
    return changed


def status():
    m = read_json(LAYOUT)
    if not m:
        print("No local layout saved yet. It is saved the next time Claude quits.")
        return 0
    print(f"Saved from {m['label']} on {m['saved']}: {len(m['filing'])} sessions filed in "
          f"{len(set(m['filing'].values()))} of {len(m['sections'])} sections.")
    for acct, r in m.get("copied_to", {}).items():
        sk = f", {len(r['skipped'])} left as they were" if r["skipped"] else ""
        print(f"  {r['label']}: {r['filed']} filed, {r['unfiled']} taken out{sk}")
    ids = read_json(IDS, {}) or {}
    print("Section ids known: " + ", ".join(f"{label(a)} {len(e.get('names', {}))}" for a, e in ids.items()))
    return 0


def main():
    if "status" in sys.argv[1:]:
        return status()
    dry = "--dry-run" in sys.argv[1:]
    backup = None if dry else (APP / "session-sync-backups" / time.strftime("%Y%m%d-%H%M%S"))
    run(window_account(), dry=dry, backup_dir=backup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
