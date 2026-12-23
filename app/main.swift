import SwiftUI
import ApplicationServices
import ServiceManagement

/// A bundled Python script, ready to run.
func python(_ args: [String]) -> Process {
    let res = Bundle.main.resourcePath!, p = Process()
    p.executableURL = URL(fileURLWithPath: Bundle.main.infoDictionary!["RadioPython"] as! String)
    p.arguments = ["\(res)/\(args[0])"] + args.dropFirst()
    p.currentDirectoryURL = URL(fileURLWithPath: NSTemporaryDirectory())
    p.environment = ProcessInfo.processInfo.environment.merging(
        ["PYTHONPATH": "\(res)/lib", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"]) { $1 }
    return p
}

final class Radio: ObservableObject {
    @Published var seed = ""
    @Published var playing = ""
    @Published var next = ""
    @Published var status = ""
    @Published var recs: [String] = []
    @Published var video = ""
    @Published var liked = false
    @Published var auth = "unknown"          // in, out, none, unknown
    @Published var authNote = ""
    @Published var account = ""
    @Published var paused = false
    /// Show the window whenever Music opens; needs the app to start at login.
    @Published var openWithMusic: Bool { didSet { UserDefaults.standard.set(openWithMusic, forKey: "openWithMusic"); updateLoginItem() } }
    /// Any song started in Music becomes a radio.
    @Published var routeAll: Bool { didSet { UserDefaults.standard.set(routeAll, forKey: "routeAll"); ignored = "" } }
    private var timer: Timer?, musicTimer: Timer?
    private var ignored = ""                 // song playing when the radio was stopped or failed: don't restart on it
    private var window: NSPanel?

    init() {
        UserDefaults.standard.register(defaults: ["openWithMusic": true, "routeAll": false])
        openWithMusic = UserDefaults.standard.bool(forKey: "openWithMusic")
        routeAll = UserDefaults.standard.bool(forKey: "routeAll")
        updateLoginItem()
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didLaunchApplicationNotification, object: nil, queue: .main) { [weak self] n in
            let app = n.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication
            guard let self, app?.bundleIdentifier == "com.apple.Music", self.openWithMusic, !self.running else { return }
            self.showWindow()
        }
        musicTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.watchMusic() }
        checkLogin()
        timer = Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { [weak self] _ in self?.checkLogin() }
    }
    private func updateLoginItem() {
        do {
            if openWithMusic { if SMAppService.mainApp.status != .enabled { try SMAppService.mainApp.register() } }
            else if SMAppService.mainApp.status == .enabled { try SMAppService.mainApp.unregister() }
        } catch { status = "Couldn't change the login item: \(error.localizedDescription)" }
    }
    func showWindow() {
        if window == nil {
            let w = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 340, height: 300), styleMask: [.titled, .closable, .nonactivatingPanel], backing: .buffered, defer: false)
            w.title = "YT Radio"; w.isReleasedWhenClosed = false; w.hidesOnDeactivate = false
            let host = NSHostingController(rootView: Panel(radio: self)); host.sizingOptions = [.preferredContentSize]
            w.contentViewController = host
            if let s = NSScreen.main?.visibleFrame { w.setFrameTopLeftPoint(NSPoint(x: s.maxX - 360, y: s.maxY - 20)) }
            window = w
        }
        window?.orderFrontRegardless()
    }
    /// Title of the song playing in Music, or nil. Never launches Music.
    private func musicTitle() -> String? {
        guard !NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.Music").isEmpty else { return nil }
        var e: NSDictionary?
        let r = NSAppleScript(source: "tell application \"Music\"\nif player state is playing then return name of current track\nend tell\nreturn \"\"")?.executeAndReturnError(&e)
        let t = r?.stringValue ?? ""
        return t.isEmpty ? nil : t
    }
    private func watchMusic() {
        guard routeAll, !running, let title = musicTitle(), title != ignored else { return }
        ignored = title                      // one try per song
        start(["--current"])
    }
    func checkLogin() { ytauth("status") { ok, out, _ in if ok, out != "unknown" { self.setLogin(out) } } }
    private func setLogin(_ line: String) {
        let parts = line.components(separatedBy: "\t")
        auth = parts[0]
        account = parts.dropFirst().filter { !$0.isEmpty }.joined(separator: " · ")
    }
    func logOut() { ytauth("browser-logout") { ok, _, err in if ok { self.setLogin("none") } else { self.status = err } } }
    func saveLogin() {
        authNote = "Checking…"
        ytauth("browser-clip") { ok, out, err in
            if ok { self.setLogin(out); self.authNote = "" } else { self.authNote = err }
        }
    }
    private func ytauth(_ args: String..., then: @escaping (Bool, String, String) -> Void) {
        let p = python(["ytauth.py"] + args), out = Pipe(), err = Pipe()
        p.standardOutput = out; p.standardError = err
        p.terminationHandler = { p in
            let text = { (h: Pipe) in String(decoding: h.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines) }
            let o = text(out), e = text(err)
            DispatchQueue.main.async { then(p.terminationStatus == 0, o, String(e.suffix(200))) }
        }
        try? p.run()
    }
    @Published var running = false
    private var task: Process?
    private var buffer = Data()

    func start(_ args: [String]) {
        stop()
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        guard AXIsProcessTrustedWithOptions(opts) else {
            status = "Turn on YT Radio in Privacy & Security → Accessibility, then try again."; return
        }
        let country = UserDefaults.standard.string(forKey: "country").map { ["--country", $0] } ?? []
        let p = python(["radio.py", "--json"] + country + args), out = Pipe(), err = Pipe()
        p.standardOutput = out; p.standardError = err
        checkLogin()
        seed = ""; playing = ""; next = ""; recs = []; buffer = Data(); status = "Asking YouTube Music…"
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { if self?.task === p { self?.read(d) } }
        }
        var errors = Data()
        err.fileHandleForReading.readabilityHandler = { h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { errors.append(d) }
        }
        p.terminationHandler = { [weak self] _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                guard let self, self.task === p else { return }
                self.task = nil; self.running = false; self.paused = false
                if self.routeAll { self.ignored = self.musicTitle() ?? "" }
                let last = String(decoding: errors, as: UTF8.self).split(separator: "\n").last.map(String.init)
                self.status = last ?? (self.status.isEmpty ? "Radio ended." : self.status)
            }
        }
        do { try p.run(); task = p; running = true } catch { status = error.localizedDescription }
    }

    func like() {
        let id = video, p = python(["ytauth.py", "like", id]), err = Pipe()
        p.standardOutput = Pipe(); p.standardError = err
        p.terminationHandler = { [weak self] p in
            let text = String(decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            DispatchQueue.main.async {
                guard let self else { return }
                if p.terminationStatus == 0 { if self.video == id { self.liked = true } } else { self.status = text }
            }
        }
        do { try p.run() } catch { status = error.localizedDescription }
    }

    func stopByUser() { ignored = musicTitle() ?? ""; stop() }
    func stop() {
        let p = task; task = nil; p?.terminate()
        running = false; paused = false; status = ""; recs = []; next = ""; playing = ""; seed = ""; video = ""
    }

    private func read(_ d: Data) {
        buffer.append(d)
        while let i = buffer.firstIndex(of: 10) {
            let line = buffer[buffer.startIndex..<i]; buffer = Data(buffer[(i + 1)...])
            guard let o = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
                  let kind = o["kind"] as? String, let text = o["text"] as? String else { continue }
            switch kind {
            case "seed": seed = text; status = playing.isEmpty ? "Starting in Music…" : ""; next = ""; recs = []
            case "state": paused = text == "paused"
            case "ended": status = "Radio ended: \(text)"
            case "waiting": status = text
            case "recs": recs = o["songs"] as? [String] ?? []
            case "playing": playing = text; video = o["video"] as? String ?? ""; liked = false; paused = false; next = ""; status = ""
            case "next": next = text; status = ""
                if let how = o["how"] as? String, !how.hasPrefix("PICKED") { status = "Couldn't queue it; will start it directly." }
            case "history": status = "Added to your YouTube Music history: \(text)"
            case "skip" where text.hasPrefix("history not updated"): status = text; checkLogin()
            case "skip", "failed": status = "Skipped: \(text)"
            default: break
            }
        }
    }
}

struct Suggestion: Decodable, Equatable { let title: String, artist: String, length: String, pick: String }

/// Keeps one search helper running and asks it for songs while the user types.
final class Suggester: ObservableObject {
    private struct Answer: Decodable { let q: String, songs: [Suggestion] }
    @Published var songs: [Suggestion] = []
    private var task: Process?, input: FileHandle?, buffer = Data(), wanted = "", pending: DispatchWorkItem?

    func type(_ text: String) {
        pending?.cancel()
        wanted = text.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: "\n", with: " ")
        guard wanted.count >= 2, !wanted.contains("://") else { songs = []; return }
        let work = DispatchWorkItem { [weak self] in self?.ask() }
        pending = work; DispatchQueue.main.asyncAfter(deadline: .now() + 0.25, execute: work)
    }
    func clear() { pending?.cancel(); wanted = ""; songs = [] }

    private func ask() {
        if task?.isRunning != true { launch() }
        try? input?.write(contentsOf: Data((wanted + "\n").utf8))
    }
    private func launch() {
        let p = python(["suggest.py"]), i = Pipe(), o = Pipe()
        p.standardInput = i; p.standardOutput = o; p.standardError = FileHandle.nullDevice
        _ = fcntl(i.fileHandleForWriting.fileDescriptor, F_SETNOSIGPIPE, 1)
        buffer = Data()
        o.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { if self?.task === p { self?.read(d) } }
        }
        do { try p.run(); task = p; input = i.fileHandleForWriting } catch { task = nil; input = nil }
    }
    private func read(_ d: Data) {
        buffer.append(d)
        while let n = buffer.firstIndex(of: 10) {
            let line = Data(buffer[buffer.startIndex..<n]); buffer = Data(buffer[(n + 1)...])
            if let a = try? JSONDecoder().decode(Answer.self, from: line), a.q == wanted { songs = a.songs }
        }
    }
}

struct Panel: View {
    @ObservedObject var radio: Radio
    @State private var text = ""
    @State private var showLogin = false
    @State private var confirmLogout = false
    @StateObject private var suggester = Suggester()
    @State private var selected = -1
    func pick(_ s: Suggestion) { text = ""; selected = -1; suggester.clear(); radio.start(["--pick", s.pick]) }
    func move(_ by: Int) -> KeyPress.Result {
        guard !suggester.songs.isEmpty else { return .ignored }
        selected = max(-1, min(suggester.songs.count - 1, selected + by)); return .handled
    }
    func go() {
        if suggester.songs.indices.contains(selected) { pick(suggester.songs[selected]); return }
        let t = text.trimmingCharacters(in: .whitespaces); if !t.isEmpty { text = ""; suggester.clear(); radio.start(["--", t]) }
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if radio.auth == "out" || radio.auth == "none" {
                VStack(alignment: .leading, spacing: 6) {
                    Label(radio.auth == "out" ? "You've been logged out of YouTube Music" : "Not logged in to YouTube Music",
                          systemImage: "exclamationmark.triangle.fill").bold()
                    Text("Recommendations aren't personal and your history isn't being updated.").font(.caption)
                    if showLogin {
                        Text("1. Log in at music.youtube.com in a Chrome Incognito window\n2. Press Cmd+Option+I, open Network, filter for browse, then click Library\n3. Right-click the browse request → Copy → Copy as cURL\n4. Click Save login, then close the window without logging out").font(.caption)
                        Button("Save login") { radio.saveLogin() }
                    } else { Button("Log in again…") { showLogin = true } }
                    if !radio.authNote.isEmpty { Text(radio.authNote).font(.caption).bold() }
                }
                .fixedSize(horizontal: false, vertical: true).padding(8).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.orange.opacity(0.2), in: RoundedRectangle(cornerRadius: 8))
            }
            if radio.auth == "in" {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(.green)
                    Text("Logged in as \(radio.account)").lineLimit(1)
                    Spacer()
                    if confirmLogout {
                        Button("Confirm") { radio.logOut(); confirmLogout = false; showLogin = false }
                        Button("Cancel") { confirmLogout = false }
                    } else { Button("Log out") { confirmLogout = true } }
                }.font(.caption).buttonStyle(.link)
            } else if radio.auth == "unknown" {
                Text("Checking YouTube Music login…").font(.caption).foregroundStyle(.secondary)
            }
            HStack {
                TextField("Song, or YouTube Music link", text: $text).textFieldStyle(.roundedBorder).onSubmit(go)
                    .onChange(of: text) { selected = -1; suggester.type(text) }
                    .onKeyPress(.downArrow) { move(1) }.onKeyPress(.upArrow) { move(-1) }
                Button("Start", action: go).disabled(text.isEmpty)
            }
            if !suggester.songs.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(suggester.songs.enumerated()), id: \.offset) { i, s in
                        Button { pick(s) } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(s.title).lineLimit(1)
                                    Text(s.artist).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                                }
                                Spacer()
                                Text(s.length).font(.caption).foregroundStyle(.secondary)
                            }.padding(.horizontal, 8).padding(.vertical, 4).contentShape(Rectangle())
                        }.buttonStyle(.plain)
                            .background(i == selected ? Color.accentColor.opacity(0.25) : .clear, in: RoundedRectangle(cornerRadius: 5))
                    }
                }.background(Color.primary.opacity(0.05), in: RoundedRectangle(cornerRadius: 8))
            }
            HStack {
                Button("My mix") { radio.start(["--likes"]) }.help("From your YouTube Music home page, or your liked songs")
                Button("From the song playing now") { radio.start(["--current"]) }
            }
            if !radio.seed.isEmpty { Text("Radio from \(radio.seed)").font(.caption).foregroundStyle(.secondary) }
            if !radio.playing.isEmpty {
                HStack {
                    Label(radio.playing, systemImage: radio.paused ? "pause.fill" : "speaker.wave.2.fill").bold()
                    Spacer()
                    if !radio.video.isEmpty {
                        Button { radio.like() } label: { Image(systemName: radio.liked ? "heart.fill" : "heart") }
                            .buttonStyle(.borderless).help("Like on YouTube Music").disabled(radio.liked)
                    }
                }
            }
            if !radio.next.isEmpty { Label(radio.next, systemImage: "forward.fill") }
            if !radio.recs.isEmpty {
                Divider()
                Text("YouTube Music recommends").font(.caption).foregroundStyle(.secondary)
                ForEach(Array(radio.recs.enumerated()), id: \.offset) { Text($0.element).font(.callout).lineLimit(1) }
            }
            if !radio.status.isEmpty { Text(radio.status).font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true) }
            Divider()
            Toggle("Always route songs through the radio", isOn: $radio.routeAll).help("Any song you play in Music starts a radio")
            Toggle("Open with Apple Music", isOn: $radio.openWithMusic).help("Starts YT Radio at login and shows it when Music opens")
            HStack {
                Button("Stop radio") { radio.stopByUser() }.disabled(!radio.running)
                Spacer()
                Button("Quit") { radio.stop(); NSApp.terminate(nil) }
            }
        }.padding(14).frame(width: 340)
    }
}

@main struct YTRadioApp: App {
    @StateObject private var radio = Radio()
    var body: some Scene {
        MenuBarExtra { Panel(radio: radio) } label: { Image(systemName: radio.auth == "out" ? "exclamationmark.triangle" : radio.running ? "dot.radiowaves.left.and.right" : "music.note.list") }
            .menuBarExtraStyle(.window)
    }
}
