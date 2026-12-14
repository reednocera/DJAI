import Cocoa
import Darwin

enum Updates {
    static let fm = FileManager.default
    static let identifier = "local.cuebranch.songmap"
    static let home = fm.homeDirectoryForCurrentUser
    static let installed = home.appendingPathComponent("Applications/Cuebranch.app")
    static let folder = home.appendingPathComponent("Library/Application Support/Cuebranch/Updates")
    static let running = Bundle.main.bundleURL
    static let current = Int(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "") ?? 0

    static func build(_ app: URL) -> Int {
        guard let info = NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist")),
              info["CFBundleIdentifier"] as? String == identifier,
              let value = info["CFBundleVersion"] as? String, let version = Int(value),
              fm.isExecutableFile(atPath: app.appendingPathComponent("Contents/MacOS/Cuebranch").path) else { return -1 }
        return version
    }

    static func verify(_ app: URL) throws {
        let check = Process()
        check.executableURL = URL(fileURLWithPath: "/usr/bin/codesign")
        check.arguments = ["--verify","--strict","--deep",app.path]
        try check.run()
        check.waitUntilExit()
        guard check.terminationStatus == 0 else { throw CocoaError(.fileReadCorruptFile) }
    }

    // Stage on the destination volume, then exchange directories in one operation.
    static func install(_ source: URL, at destination: URL, expected: Int) throws {
        let parent = destination.deletingLastPathComponent()
        try fm.createDirectory(at: parent, withIntermediateDirectories: true)
        let temporary = parent.appendingPathComponent(".cuebranch-" + UUID().uuidString + ".app")
        defer { try? fm.removeItem(at: temporary) }
        try fm.copyItem(at: source, to: temporary)
        try verify(temporary)
        guard build(temporary) == expected, expected > 0 else { throw CocoaError(.fileReadCorruptFile) }
        if fm.fileExists(atPath: destination.path) {
            guard build(destination) > 0, build(destination) < expected,
                  (try destination.resourceValues(forKeys: [.isSymbolicLinkKey])).isSymbolicLink != true
            else { throw CocoaError(.fileWriteFileExists) }
            guard renamex_np(temporary.path, destination.path, UInt32(RENAME_SWAP)) == 0 else {
                throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
            }
        } else {
            try fm.moveItem(at: temporary, to: destination)
        }
    }

    static func pending() -> URL? {
        let files = (try? fm.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)) ?? []
        return files.filter { $0.pathExtension == "ready" && build($0) > current &&
            String(build($0)) == $0.deletingPathExtension().lastPathComponent }.max { build($0) < build($1) }
    }

    static func openInstalled() throws {
        let launch = Process()
        launch.executableURL = URL(fileURLWithPath: "/usr/bin/open")
        launch.arguments = ["-n", installed.path]
        try launch.run()
    }

    static func start() -> Bool {
        do {
            if running.resolvingSymlinksInPath().path != installed.resolvingSymlinksInPath().path {
                if build(installed) < current {
                    try install(running, at: installed, expected: current)
                }
                try verify(installed)
                try openInstalled()
                return true
            }
            if let source = pending() {
                try install(source, at: installed, expected: build(source))
                try? fm.removeItem(at: source)
                try openInstalled()
                return true
            }
        } catch {
            let alert = NSAlert(error: error)
            alert.messageText = "Cuebranch could not install the app or update. Your song map has not been changed."
            alert.runModal()
        }
        return false
    }

    static func check() -> String {
        if pending() != nil { return "ready" }
        let command = Process()
        let output = Pipe()
        command.executableURL = URL(fileURLWithPath: "/bin/bash")
        command.arguments = [running.appendingPathComponent("Contents/Resources/update.sh").path,
                             running.appendingPathComponent("Contents/Helpers/gh").path, String(current), folder.path]
        command.standardOutput = output
        command.standardError = FileHandle.nullDevice
        do {
            try command.run()
            let text = output.fileHandleForReading.readDataToEndOfFile()
            command.waitUntilExit()
            if command.terminationStatus == 0 {
                return String(decoding: text, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            }
        } catch {}
        return "error"
    }

    static func smokeTest() throws {
        try verify(running)
        precondition(build(running) == current && current > 0)
        let temp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? fm.removeItem(at: temp) }
        let test = temp.appendingPathComponent("Cuebranch.app")
        try install(running, at: test, expected: current)
        precondition(build(test) == current)
        let info = test.appendingPathComponent("Contents/Info.plist")
        let old = NSMutableDictionary(contentsOf: info)!
        old["CFBundleVersion"] = "1"
        precondition(old.write(to: info, atomically: true))
        try install(running, at: test, expected: current)
        try verify(test)
        precondition(build(test) == current)
        print("Cuebranch verified install and upgrade to build \(current)")
    }
}
