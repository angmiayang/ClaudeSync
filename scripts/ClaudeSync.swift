// ClaudeSync: a menu bar app that keeps Claude's sessions the same on every account on this Mac,
// and starts a brand-new account with your sidebar sections. It runs ~/.claude/scripts/sync_claude_sessions.py:
//   * every time Claude quits (Cmd+Q, Switch Account, logging out of the Mac, restarting),
//   * when you choose Switch Account (it quits Claude, syncs, then reopens Claude),
//   * and once when ClaudeSync starts.
// Sidebar (version 3.3): each sync first runs sidebar_local_sync.py, which copies where this Mac's
// sessions are filed in the sidebar from the account used last to every other account. Nothing to
// press: it happens every time Claude quits. The section list itself stays in each account's cloud
// copy; create the sections once per account inside Claude.
// Menu: when the sidebar filing was last saved, Last sync, Switch Account, Open at login (a normal
// macOS login item, the same as TeamsAwake; it is ticked the first time ClaudeSync runs), Quit ClaudeSync.
// Menu bar glyph: SF Symbol rectangle.2.swap (two windows swapping) at 17 pt, TeamsAwake's size.
// Log: ~/Library/Logs/claude-sync.log
// Account names shown in the menu: ~/.claude/scripts/claudesync_accounts.json
// Build, install or rebuild after editing: ~/.claude/scripts/build_claudesync.sh
import AppKit
import ServiceManagement

let env = ProcessInfo.processInfo.environment
let home = FileManager.default.homeDirectoryForCurrentUser
// The CLAUDE_SYNC_TEST_* variables are only for testing: they point ClaudeSync at another app
// instead of Claude and make the sync a dry run that changes nothing.
let testMode = env["CLAUDE_SYNC_TEST_TARGET"] != nil
let claudeID = env["CLAUDE_SYNC_TEST_TARGET"] ?? "com.anthropic.claudefordesktop"
let script = home.appendingPathComponent(".claude/scripts/sync_claude_sessions.py")
let labelsFile = home.appendingPathComponent(".claude/scripts/claudesync_accounts.json")
let appConfig = home.appendingPathComponent("Library/Application Support/Claude/config.json")
let logFile = env["CLAUDE_SYNC_TEST_LOG"].map { URL(fileURLWithPath: $0) }
    ?? home.appendingPathComponent("Library/Logs/claude-sync.log")
let iconPointSize: CGFloat = 17   // TeamsAwake's default ("Larger")
let quitTimeout = 30.0
// Written by sidebar_local_sync.py (run by the sync script) each time Claude quits.
let localLayout = env["CLAUDE_SYNC_TEST_LAYOUT"].map { URL(fileURLWithPath: $0) }
    ?? home.appendingPathComponent(".claude/scripts/sidebar_local_layout.json")

/// The account Claude's window is on now.
func windowAccount() -> String? {
    guard let data = try? Data(contentsOf: appConfig),
          let cfg = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
    return cfg["lastKnownAccountUuid"] as? String
}

/// The last sidebar filing saved at a quit: (account it came from, time).
func lastFilingCopy() -> (String, Date)? {
    guard let data = try? Data(contentsOf: localLayout),
          let m = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          let acct = m["account"] as? String,
          let epoch = m["saved_epoch"] as? Double else { return nil }
    return (acct, Date(timeIntervalSince1970: epoch))
}

func labelFor(_ uuid: String) -> String {
    if let d = try? Data(contentsOf: labelsFile),
       let labels = try? JSONSerialization.jsonObject(with: d) as? [String: String],
       let label = labels[uuid] { return label }
    return "account \(uuid.prefix(8))"
}

func notify(_ title: String, _ text: String) {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
    p.arguments = ["-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)",
                   "-e", "end run", title, text]
    try? p.run()
}

func runScript() -> (Int32, String) {
    let p = Process(), pipe = Pipe()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
    p.arguments = [script.path] + (testMode ? ["--dry-run"] : [])
    p.standardOutput = pipe
    p.standardError = pipe
    do { try p.run() } catch { return (127, "Could not start the sync script: \(error.localizedDescription)\n") }
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return (p.terminationStatus, String(decoding: data, as: UTF8.self))
}

func appendLog(_ trigger: String, _ output: String, _ status: Int32) {
    let f = DateFormatter()
    f.dateFormat = "yyyy-MM-dd HH:mm:ss"
    var text = "\n=== \(f.string(from: Date())) (\(trigger)) ===\n" + output
    if status != 0 { text += "Exit status \(status)\n" }
    if !FileManager.default.fileExists(atPath: logFile.path) {
        FileManager.default.createFile(atPath: logFile.path, contents: nil)
    }
    if let h = try? FileHandle(forWritingTo: logFile) {
        h.seekToEndOfFile()
        h.write(Data(text.utf8))
        try? h.close()
    }
}

/// Turns the script's "Done: ..." line into a few words for the menu.
func summary(_ output: String) -> String {
    if output.contains("Dry run only") { return "dry run" }
    guard let line = output.split(separator: "\n").first(where: { $0.hasPrefix("Done:") }) else { return "done" }
    let n = line.split(whereSeparator: { !$0.isNumber }).compactMap { Int($0) }
    guard n.count >= 3 else { return "done" }
    var parts: [String] = []
    if n[0] > 0 { parts.append("\(n[0]) sessions added") }
    if n[1] > 0 { parts.append("\(n[1]) sessions updated") }
    if n[2] > 0 { parts.append("new account set up") }
    if n.count >= 4 && n[3] > 0 { parts.append("sidebar filing copied to \(n[3]) account\(n[3] == 1 ? "" : "s")") }
    var s = parts.isEmpty ? "everything already matched" : parts.joined(separator: ", ")
    return s
}

/// The account Claude used last, by the name given in claudesync_accounts.json.
func accountLabel() -> String {
    guard let uuid = windowAccount() else { return "unknown account" }
    return labelFor(uuid)
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private var statusItem: NSStatusItem!
    private var syncing = false
    private var reopenAfterQuit = false
    private var waiting: [(String, (() -> Void)?)] = []
    private var lastResult = "not run yet"
    private var lastFailed = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Only one ClaudeSync at a time.
        let me = NSRunningApplication.current
        if !testMode, let id = Bundle.main.bundleIdentifier,
           NSRunningApplication.runningApplications(withBundleIdentifier: id)
               .contains(where: { $0 != me && !$0.isTerminated }) {
            exit(0)
        }
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        let menu = NSMenu()
        menu.autoenablesItems = false
        menu.delegate = self
        statusItem.menu = menu
        updateIcon()
        NSWorkspace.shared.notificationCenter.addObserver(
            self, selector: #selector(appDidQuit(_:)),
            name: NSWorkspace.didTerminateApplicationNotification, object: nil)
        // Open at login starts ticked: switched on the first time ClaudeSync runs, then left to you.
        if !testMode && !UserDefaults.standard.bool(forKey: "loginItemDefaultSet") {
            try? SMAppService.mainApp.register()
            UserDefaults.standard.set(true, forKey: "loginItemDefaultSet")
        }
        // Catch up on anything that changed while ClaudeSync was not running.
        if claude() == nil { sync("ClaudeSync started") }
        if env["CLAUDE_SYNC_TEST_ACTION"] == "switch" { switchAccount() }
        if let s = env["CLAUDE_SYNC_TEST_EXIT_AFTER"], let secs = Double(s) {
            DispatchQueue.main.asyncAfter(deadline: .now() + secs) { NSApp.terminate(nil) }
        }
    }

    // Opening ClaudeSync again (from Finder or Spotlight) syncs and opens Claude.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if let app = claude() { app.activate(options: []) } else { sync("Open Claude") { self.openClaude() } }
        return false
    }

    private func claude() -> NSRunningApplication? {
        NSRunningApplication.runningApplications(withBundleIdentifier: claudeID).first { !$0.isTerminated }
    }

    /// Two windows swapping normally, dimmed while syncing, a triangle if the last sync failed.
    private func updateIcon() {
        guard let button = statusItem.button else { return }
        let name = lastFailed && !syncing ? "exclamationmark.triangle" : "rectangle.2.swap"
        let cfg = NSImage.SymbolConfiguration(pointSize: iconPointSize, weight: .regular)
        let img = NSImage(systemSymbolName: name, accessibilityDescription: "ClaudeSync")?.withSymbolConfiguration(cfg)
        img?.isTemplate = true
        button.image = img
        button.appearsDisabled = syncing
        button.toolTip = "ClaudeSync: last sync \(lastResult)"
    }

    // MARK: Menu

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        note(menu, claude() != nil ? "Claude is open: \(accountLabel())" : "Claude is closed. Last used: \(accountLabel())")
        if let (acct, when) = lastFilingCopy() {
            let time = DateFormatter.localizedString(from: when, dateStyle: .short, timeStyle: .short)
            note(menu, "Sidebar filing saved from \(labelFor(acct)), \(time)")
        }
        note(menu, "Last sync: \(lastResult)")
        if syncing { note(menu, "Syncing now...") }
        let busy = syncing || reopenAfterQuit
        menu.addItem(.separator())
        item(menu, "Switch Account (quit, sync sessions and sidebar, reopen Claude)", #selector(switchAccount),
             enabled: !busy)
        menu.addItem(.separator())
        let login = NSMenuItem(title: "Open at login", action: #selector(toggleLoginItem), keyEquivalent: "")
        login.target = self
        login.state = SMAppService.mainApp.status == .enabled ? .on : .off
        menu.addItem(login)
        let quit = NSMenuItem(title: "Quit ClaudeSync", action: #selector(NSApplication.terminate(_:)),
                              keyEquivalent: "q")
        quit.target = NSApp
        menu.addItem(quit)
    }

    @objc private func toggleLoginItem() {
        do {
            if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
            else { try SMAppService.mainApp.register() }
        } catch {
            NSApp.activate(ignoringOtherApps: true)
            let a = NSAlert()
            a.messageText = "Could not change the login item"
            a.informativeText = error.localizedDescription
            a.runModal()
        }
        // macOS asks for approval if the item was switched off in System Settings before.
        if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
    }

    private func note(_ menu: NSMenu, _ title: String) {
        let i = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        i.isEnabled = false
        menu.addItem(i)
    }

    private func item(_ menu: NSMenu, _ title: String, _ action: Selector, enabled: Bool) {
        let i = NSMenuItem(title: title, action: action, keyEquivalent: "")
        i.target = self
        i.isEnabled = enabled
        menu.addItem(i)
    }

    // MARK: Actions

    /// Switch Account: quit Claude; when it has quit, the sync copies the sessions and the sidebar
    /// filing to every account, then Claude reopens so you can sign in to another account.
    @objc func switchAccount() {
        quitAndSwitch()
    }

    /// Quits Claude (the same as Cmd+Q); appDidQuit then syncs and reopens it.
    private func quitAndSwitch() {
        guard let app = claude() else { sync("Switch Account") { self.openClaude() }; return }
        reopenAfterQuit = true
        app.terminate()  // the same as Cmd+Q
        DispatchQueue.main.asyncAfter(deadline: .now() + quitTimeout) {
            guard self.reopenAfterQuit, self.claude() != nil else { return }
            self.reopenAfterQuit = false
            notify("Claude did not quit",
                   "It may be asking you to confirm. Nothing was changed. ClaudeSync still syncs when Claude closes.")
        }
    }

    @objc func appDidQuit(_ n: Notification) {
        guard let app = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication,
              app.bundleIdentifier == claudeID else { return }
        let reopen = reopenAfterQuit
        reopenAfterQuit = false
        // Give Claude a moment to finish writing its files.
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            self.sync(reopen ? "Switch Account" : "Claude quit") { if reopen { self.openClaude() } }
        }
    }

    private func openClaude() {
        guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: claudeID) else {
            notify("ClaudeSync", "Could not find the Claude app.")
            return
        }
        NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration(),
                                           completionHandler: nil)
    }

    // MARK: Sync

    /// Runs the sync script in the background. Requests that arrive while it runs wait their turn.
    private func sync(_ trigger: String, then done: (() -> Void)? = nil) {
        if syncing { waiting.append((trigger, done)); return }
        syncing = true
        updateIcon()
        DispatchQueue.global(qos: .userInitiated).async {
            let (status, output) = runScript()
            appendLog(trigger, output, status)
            DispatchQueue.main.async {
                self.syncing = false
                self.lastFailed = status != 0
                let time = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .short)
                self.lastResult = "\(time), " + (status == 0 ? summary(output) : "failed")
                self.updateIcon()
                if status != 0 { notify("ClaudeSync: sync failed", "Details are in ~/Library/Logs/claude-sync.log") }
                done?()
                if !self.waiting.isEmpty {
                    let (t, d) = self.waiting.removeFirst()
                    self.sync(t, then: d)
                }
            }
        }
    }
}

// Used by build_claudesync.sh --uninstall: switch Open at login off, then exit.
if CommandLine.arguments.contains("--remove-login-item") {
    try? SMAppService.mainApp.unregister()
    exit(0)
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
