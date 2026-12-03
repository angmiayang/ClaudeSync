# ClaudeSync

A macOS menu bar app for people who use more than one account in the Claude desktop app's Code tab.

The desktop app keeps a separate session list and sidebar for each account. When you switch account,
the sessions you started on the other account are not there, and neither are your sidebar sections.
The conversations themselves live in `~/.claude/projects`, which every account on the Mac shares,
so only the app's small session records and sidebar settings need copying. ClaudeSync copies them.

![ClaudeSync app icon and menu bar glyph](docs/icon-preview.png)

| When | What ClaudeSync does |
|---|---|
| Claude quits (Cmd+Q, logging out, restarting the Mac) | Syncs sessions and sidebar sections to every account |
| You choose **Switch Account** in its menu | Quits Claude, syncs, then opens Claude again so you can pick the other account |
| ClaudeSync starts | Syncs once, if Claude is closed |

A sync:

* gives every account the sessions it is missing, and the newest version of the ones it has;
* copies the sidebar sections, in the order you arranged them, from the account you used last;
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
| Last sync | When the last sync ran and what it changed |
| **Switch Account (sync and reopen Claude)** | Quits Claude, syncs, opens Claude again. Then choose the account in Claude. |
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

## Sections for project folders

If you keep project folders named like `~/ClaudeOS/01_Admin`, `~/ClaudeOS/02_Research` (a number, an
underscore, a name), ClaudeSync makes sure each has a sidebar section with the same name, and files a new
session started inside one of these folders into its section unless you have filed it yourself. To remove
such a section for good, rename or remove its folder first. Without a `~/ClaudeOS` folder this step does
nothing.

## How it works

| File | What it is |
|---|---|
| `scripts/sync_claude_sessions.py` | The sync. Python 3 standard library only. |
| `scripts/ClaudeSync.swift` | The menu bar app. It runs the sync and watches for Claude quitting. |
| `scripts/ClaudeSyncIcon.swift` | Draws the app icon. |
| `scripts/build_claudesync.sh` | Builds, installs and starts the app. |

The app's data it reads and writes, all under `~/Library/Application Support/Claude/`:

* `claude-code-sessions/<account>/<organisation>/local_*.json`: one small record per session;
* `claude_desktop_config.json`: the sidebar layout, under `preferences.epitaxyPrefs`;
* `config.json`: read only, for the account used last.

Sidebar sections are only copied while Claude is closed, because Claude rewrites its settings file while
it is open. Backups go to `session-sync-backups/<date-time>/` in the same folder. To undo a sync, quit
Claude and copy the files from a backup folder back to the same place.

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
* Sessions do not move between Macs. ClaudeSync works within one Mac.

## Working on the code

See what a sync would change, without changing anything:

```bash
python3 ~/.claude/scripts/sync_claude_sessions.py --dry-run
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
