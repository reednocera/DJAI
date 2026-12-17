import Cocoa
import WebKit
import PDFKit
import UniformTypeIdentifiers

// Render each sheet in an isolated, script-free view so zoom and scrolling
// in the live editor cannot crop the PDF.
final class SheetWriter: NSObject, WKNavigationDelegate {
    let view: WKWebView
    let document = PDFDocument()
    let pages: [String]
    let finish: (PDFDocument?) -> Void

    init(_ pages: [String], finish: @escaping (PDFDocument?) -> Void) {
        self.pages = pages
        self.finish = finish
        let config = WKWebViewConfiguration()
        config.defaultWebpagePreferences.allowsContentJavaScript = false
        config.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: NSRect(x: 0, y: 0, width: 792, height: 612), configuration: config)
        super.init()
        view.navigationDelegate = self
    }

    func next() {
        if document.pageCount == pages.count { finish(document); return }
        let html = """
        <!doctype html><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
        <style>body{margin:0}svg{display:block}</style>
        \(pages[document.pageCount])
        """
        view.loadHTMLString(html, baseURL: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let config = WKPDFConfiguration()
        config.rect = webView.bounds
        webView.createPDF(configuration: config) { result in
            guard let data = try? result.get(), let page = PDFDocument(data: data)?.page(at: 0) else {
                self.finish(nil)
                return
            }
            self.document.insert(page, at: self.document.pageCount)
            self.next()
        }
    }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { finish(nil) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { finish(nil) }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { finish(nil) }
}


final class Cuebranch: NSObject, NSApplicationDelegate, WKUIDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    let file = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Cuebranch", isDirectory: true).appendingPathComponent("map.json")
    var writer: SheetWriter?
    @objc func printMap() { web.evaluateJavaScript("openPrint()", completionHandler: nil) }

    func exportSheets(_ sheets: [String], printNow: Bool) {
        guard writer == nil, !sheets.isEmpty else { return }
        web.evaluateJavaScript("graphNotice('Preparing PDF…')", completionHandler: nil)
        writer = SheetWriter(sheets) { [weak self] document in
            guard let self = self else { return }
            self.writer = nil
            self.web.evaluateJavaScript("$('feedback').hidden=true", completionHandler: nil)
            guard let pdf = document else {
                self.web.evaluateJavaScript("graphNotice('Could not create PDF. Try again.')", completionHandler: nil)
                return
            }
            if printNow {
                let info = NSPrintInfo.shared.copy() as! NSPrintInfo
                info.orientation = .landscape
                pdf.printOperation(for: info, scalingMode: .pageScaleToFit, autoRotate: true)?.run()
            } else {
                let panel = NSSavePanel()
                panel.allowedContentTypes = [.pdf]
                panel.nameFieldStringValue = "Cuebranch.pdf"
                panel.beginSheetModal(for: self.window) { response in
                    guard response == .OK, let url = panel.url else { return }
                    do {
                        guard let bytes = pdf.dataRepresentation() else { throw CocoaError(.fileWriteUnknown) }
                        try bytes.write(to: url, options: .atomic)
                        NSWorkspace.shared.open(url)
                    } catch { NSAlert(error: error).runModal() }
                }
            }
        }
        writer?.next()
    }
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
        let fileMenu = NSMenu(title: "File")
        let fileItem = NSMenuItem()
        menu.addItem(fileItem)
        fileItem.submenu = fileMenu
        fileMenu.addItem(withTitle: "Print / PDF…", action: #selector(printMap), keyEquivalent: "p").target = self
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
        if opened, let body = message.body as? [String:Any], let sheets = body["sheets"] as? [String] {
            exportSheets(sheets, printNow: body["output"] as? String == "print")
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
if CommandLine.arguments.contains("--pdf-test") {
    _ = NSApplication.shared
    let sheets = ["Afterglow", "Daybreak"].map { title in
        "<svg width='792' height='612'><text x='35' y='60'>\(title)</text></svg>"
    }
    var result: Bool?
    let writer = SheetWriter(sheets) { pdf in
        guard let bytes = pdf?.dataRepresentation(), let copy = PDFDocument(data: bytes) else {
            result = false
            return
        }
        result = copy.pageCount == 2 && copy.page(at: 0)?.string?.contains("Afterglow") == true
            && copy.page(at: 1)?.string?.contains("Daybreak") == true
    }
    writer.next()
    let deadline = Date().addingTimeInterval(45)
    while result == nil && Date() < deadline { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
    guard result == true else { print("PDF rendering failed"); exit(1) }
    print("Verified native two-page PDF and searchable text")
    exit(0)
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
