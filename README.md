# ClaudeSync

A macOS menu bar app for people who use more than one account in the Claude desktop app's Code tab.

The desktop app keeps a separate session list for each account. When you switch account, the sessions
you started on the other account are not there. The conversations themselves live in `~/.claude/projects`,
which every account on the Mac shares, so only the app's small session records need copying. ClaudeSync
copies them.

![ClaudeSync app icon and menu bar glyph](docs/icon-preview.png)

| When | What ClaudeSync does |
|---|---|
| Claude quits (Cmd+Q, logging out, restarting the Mac) | Syncs sessions to every account |
| You choose **Switch Account** in its menu | Quits Claude, syncs, then opens Claude again so you can pick the other account |
| ClaudeSync starts | Syncs once, if Claude is closed |

A sync:

* gives every account the sessions it is missing, and the newest version of the ones it has;
* gives every account the sidebar filing of the account used last: which session sits in which
  section, and the order you dragged them into (see [Sidebar sections](#sidebar-sections));
* gives a brand-new account (one with no sidebar yet) a copy of the sidebar sections of the account
  used last (see [Sidebar sections](#sidebar-sections));
* never copies a session you deleted in any account;
* never deletes anything, and backs up every file before changing it.

ClaudeSync is unofficial. It is not made by or affiliated with Anthropic, and it works with the
desktop app's internal files, which a Claude update could change.

## Install

Requires macOS 13 or later and Apple's command line tools (`xcode-select --install` if you do not
have them).

```bash
git clone https://github.com/angmiayang/ClaudeSync.git
cd ClaudeSync
./install.sh
```

`install.sh` copies the files to `~/.claude/scripts`, builds `~/Applications/ClaudeSync.app` and starts
it. macOS then shows a notice that a login item was added. That is expected: ClaudeSync opens at login.

Before the first sync, open Claude, sign in to each account once, start one session in the Code tab
and quit Claude. The app only creates an account's files after that.

## The menu

| Menu line | What it does |
|---|---|
| Claude is open / closed | Which account Claude is using, or used last |
| Sidebar filing saved from ... | Which account the sidebar filing was last copied from, and when |
| Last sync | What the last sync did, for example "2 sessions added, sidebar filing copied to 3 accounts" |
| **Switch Account (quit, sync sessions and sidebar, reopen Claude)** | Quits Claude, syncs, opens Claude again. Then choose the account in Claude. |
| Open at login | Ticked from the start. Untick it to stop ClaudeSync opening at login. |
| Quit ClaudeSync | Closes ClaudeSync. Nothing syncs until you open it again or log in again. |

The icon dims while a sync runs and turns into a warning triangle if a sync failed. A failed sync also
shows a notification; the details are in `~/Library/Logs/claude-sync.log`.

## Account names

The menu shows an account as "account" plus the first 8 characters of its id until you name it in
`~/.claude/scripts/claudesync_accounts.json`:

```json
{
  "the-full-account-id": "Main account",
  "another-account-id": "Backup account"
}
```

The id of the account Claude used last is `lastKnownAccountUuid` in
`~/Library/Application Support/Claude/config.json`. This file stays on your Mac and is not part of the
repository.

## Sidebar sections

Claude keeps each account's Code-tab sidebar in two parts, and ClaudeSync handles only one of them.

* **The section list** (names, order, sort, collapsed) belongs to the account and is stored in its cloud
  copy, so it follows the account to your other Macs. Claude replaces anything written to it from
  outside, so ClaudeSync never changes it. **Create the sections inside Claude, once per account**: by
  hand in the sidebar, or by asking Claude in a Code session to create them with its sidebar tools
  while that account is signed in. Claude adds a new section at the end; drag it where you want it,
  once. The account then keeps them.
* **The filing** (which of this Mac's sessions is in which section, and the order you dragged them
  into) is kept only on this Mac, in `claude_desktop_config.json`. Claude reads it again at every
  start. Each time Claude quits, ClaudeSync copies the filing of the account you were using to every
  other account, so you file a session once and find it in the same section on every account. Nothing
  to press. Sections are matched by name, so a session only lands in a section that exists on that
  account; one whose section is missing there stays where it was, and the log says so.

ClaudeSync learns an account's sections while that account is the one signed in. For an account you
just set up, create its sections, use it until Claude quits once, and the copying covers it from then on.
A brand-new account, one Claude has not shown a sidebar for yet, also starts with a copy of the sidebar
of the account used last.

## How it works

| File | What it is |
|---|---|
| `scripts/sync_claude_sessions.py` | The sync. Python 3 standard library only. |
| `scripts/sidebar_local_sync.py` | Copies the sidebar filing between accounts. Run by the sync before it copies sessions. |
| `scripts/ClaudeSync.swift` | The menu bar app. It runs the sync and watches for Claude quitting. |
| `scripts/ClaudeSyncIcon.swift` | Draws the app icon. |
| `scripts/build_claudesync.sh` | Builds, installs and starts the app. |

The app's data it reads and writes, all under `~/Library/Application Support/Claude/`:

* `claude-code-sessions/<account>/<organisation>/local_*.json`: one small record per session;
* `claude_desktop_config.json`: the sidebar filing of every account, under
  `preferences.epitaxyPrefs["dframe-group-scopes"]`, written only while Claude is closed;
* `config.json`: read only, for the account used last.

Backups go to `session-sync-backups/<date-time>/` in the same folder. To undo a sync, quit
Claude and copy the files from a backup folder back to the same place.

In `~/.claude/scripts`, the sidebar copy keeps `sidebar_local_layout.json` (the filing saved at the
last quit, with earlier versions in `sidebar_backups/`) and `sidebar_section_ids.json` (each account's
section ids by name).

## Uninstall

```bash
./uninstall.sh
```

This quits ClaudeSync and stops it opening at login. The app, the files in `~/.claude/scripts` and the
backups stay; delete them by hand if you want.

## Caveats

* ClaudeSync cannot choose the account for you. Choosing an account happens inside Claude.
* Switch Account waits up to 30 seconds for Claude to quit. If Claude asks you to confirm and you take
  longer, you get a notice; the sync still runs when Claude closes, but open Claude yourself afterwards.
* Quitting Claude stops commands Claude started inside the app. Let long jobs finish, or run them detached
  (for example with `nohup` or `tmux`), before you switch account.
* Sessions do not move between Macs. ClaudeSync works within one Mac, and so does the sidebar filing;
  the section list itself follows each account.

## Working on the code

See what a sync would change, without changing anything:

```bash
python3 ~/.claude/scripts/sync_claude_sessions.py --dry-run
```

See what the sidebar copy would file where, and which accounts' sections it knows (Claude must be
closed for the dry run):

```bash
python3 ~/.claude/scripts/sidebar_local_sync.py --dry-run
python3 ~/.claude/scripts/sidebar_local_sync.py status
```

Build without installing:

```bash
./install.sh --only /tmp/claudesync-test
```

Test the app with another app standing in for Claude, so quitting does not end your Claude session. The
sync runs as a dry run in this mode:

```bash
CLAUDE_SYNC_TEST_TARGET=com.apple.TextEdit CLAUDE_SYNC_TEST_LOG=/tmp/claudesync-test.log \
  CLAUDE_SYNC_TEST_EXIT_AFTER=60 /tmp/claudesync-test/ClaudeSync.app/Contents/MacOS/ClaudeSync
```

Add `CLAUDE_SYNC_TEST_ACTION=switch` to run Switch Account at start. After editing a file, run
`./install.sh` again to rebuild and reinstall; the replaced app is saved as a zip in
`~/.claude/backups/`.

## License

MIT. See [LICENSE](LICENSE).
