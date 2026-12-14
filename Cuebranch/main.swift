import Cocoa
import WebKit

final class Cuebranch: NSObject, NSApplicationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    let file = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Cuebranch", isDirectory: true).appendingPathComponent("map.json")
    var opened = false
    var checking = false
    var updateItem: NSMenuItem!
    var connectItem: NSMenuItem!
    var timer: Timer?

    @objc func connectGitHub() {
        let url = Updates.running.appendingPathComponent("Contents/Resources/Connect GitHub.command")
        NSWorkspace.shared.open(url)
    }
    @objc func requestUpdate() { check(true) }
    func check(_ interactive: Bool) {
        if checking { return }
        checking = true
        updateItem.title = "Checking for Updates…"
        DispatchQueue.global(qos: .utility).async {
            let result = Updates.check()
            DispatchQueue.main.async {
                self.checking = false
                let ready = result.hasPrefix("ready")
                self.updateItem.title = ready ? "Update Ready · Reopen Cuebranch" : "Check for Updates…"
                self.connectItem.isHidden = !(result == "login" || result == "error")
                self.window.title = ready ? "Cuebranch — Update ready on reopen" : "Cuebranch"
                let first = !UserDefaults.standard.bool(forKey: "offeredConnection")
                if result == "login" && (interactive || first) {
                    UserDefaults.standard.set(true, forKey: "offeredConnection")
                    let alert = NSAlert()
                    alert.messageText = "Connect GitHub for automatic updates?"
                    alert.informativeText = "Cuebranch uses the official GitHub CLI to download private releases from reednocera/DJAI. Sign in once in Terminal. Your songs and notes stay on this Mac. You can connect later from the Cuebranch menu."
                    alert.addButton(withTitle: "Connect GitHub")
                    alert.addButton(withTitle: "Later")
                    if alert.runModal() == .alertFirstButtonReturn { self.connectGitHub() }
                } else if interactive {
                    let alert = NSAlert()
                    alert.messageText = ready ? "Update ready" : result == "current" ? "Cuebranch is up to date" : "Could not check for updates"
                    alert.informativeText = ready ? "Close Cuebranch and reopen it to install." : result == "current" ? "Build \(Updates.current)" : "Check your internet connection and GitHub access to reednocera/DJAI."
                    alert.runModal()
                }
            }
        }
    }
    func applicationDidBecomeActive(_ notification: Notification) {
        if updateItem != nil && !connectItem.isHidden { check(false) }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if Updates.start() { NSApp.terminate(nil); return }
        let menu = NSMenu()
        let appMenu = NSMenu()
        let appItem = NSMenuItem()
        menu.addItem(appItem)
        appItem.submenu = appMenu
        appMenu.addItem(withTitle: "About Cuebranch", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        updateItem = appMenu.addItem(withTitle: "Check for Updates…", action: #selector(requestUpdate), keyEquivalent: "")
        updateItem.target = self
        connectItem = appMenu.addItem(withTitle: "Connect GitHub…", action: #selector(connectGitHub), keyEquivalent: "")
        connectItem.target = self
        connectItem.isHidden = true
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Cuebranch", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Cuebranch", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenu(title: "Edit")
        let editItem = NSMenuItem()
        menu.addItem(editItem)
        editItem.submenu = edit
        for (name, key, selector) in [("Undo","z","undo:"),("Cut","x","cut:"),("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] {
            edit.addItem(withTitle: name, action: NSSelectorFromString(selector), keyEquivalent: key)
        }
        let windowMenu = NSMenu(title: "Window")
        let windowItem = NSMenuItem()
        menu.addItem(windowItem)
        windowItem.submenu = windowMenu
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.mainMenu = menu
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "cuebranch")
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 800), styleMask: [.titled,.closable,.resizable,.miniaturizable], backing: .buffered, defer: false)
        window.title = "Cuebranch"
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 880, height: 540)
        window.center()
        window.setFrameAutosaveName("CuebranchMap")
        web = WKWebView(frame: window.contentView!.bounds, configuration: config)
        web.uiDelegate = self
        window.contentView = web
        let page = Bundle.main.url(forResource: "index", withExtension: "html")!
        web.loadFileURL(page, allowingReadAccessTo: page)
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        check(false)
        timer = Timer.scheduledTimer(withTimeInterval: 300, repeats: true) { [weak self] _ in self?.check(false) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        panel.title = "Import Rekordbox XML or audio files"
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = false
        panel.beginSheetModal(for: window) { response in
            completionHandler(response == .OK ? panel.urls : nil)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url?.isFileURL == true else { return }
        if message.body as? String == "load" {
            do {
                let raw: Any
                do { raw = try String(contentsOf: file, encoding: .utf8) }
                catch let e as NSError where e.domain == NSCocoaErrorDomain && e.code == NSFileReadNoSuchFileError { raw = NSNull() }
                let args = try JSONSerialization.data(withJSONObject: [raw])
                opened = true
                web.evaluateJavaScript("load.apply(null," + String(decoding: args, as: UTF8.self) + ")", completionHandler: nil)
            } catch {
                opened = false
                web.evaluateJavaScript("failed()", completionHandler: nil)
            }
            return
        }
        guard opened, let body = message.body as? [String:String], let raw = body["save"] else {return}
        do {
            let folder = file.deletingLastPathComponent()
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try Data(raw.utf8).write(to: file, options: .atomic)
            web.evaluateJavaScript("stored(true)", completionHandler: nil)
        } catch {
            web.evaluateJavaScript("stored(false)", completionHandler: nil)
        }
    }
}
if CommandLine.arguments.contains("--smoke-test") {
    try Updates.smokeTest()
    exit(0)
}
let app = NSApplication.shared
let delegate = Cuebranch()
app.setActivationPolicy(.regular)
app.delegate = delegate
app.run()
