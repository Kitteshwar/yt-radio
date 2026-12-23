// musicctl queue URL TITLE : opens the song's page in Music without focusing it and picks Play Next
import AppKit
import ApplicationServices

let began = Date()
func ms() -> Int { Int(Date().timeIntervalSince(began) * 1000) }
func done(_ s: String, _ code: Int32 = 0) -> Never { print("\(s) (\(ms()) ms)"); exit(code) }

func attr(_ e: AXUIElement, _ name: String) -> AnyObject? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
}
func kids(_ e: AXUIElement) -> [AXUIElement] { attr(e, "AXChildren") as? [AXUIElement] ?? [] }
func str(_ e: AXUIElement, _ name: String) -> String { attr(e, name) as? String ?? "" }
func find(_ e: AXUIElement, depth: Int = 0, _ ok: (AXUIElement, String) -> Bool) -> AXUIElement? {
    let role = str(e, "AXRole")
    if ok(e, role) { return e }
    if depth > 25 || role == "AXMenuBar" { return nil }
    for k in kids(e) { if let hit = find(k, depth: depth + 1, ok) { return hit } }
    return nil
}

// Titles on the page can differ from the search result in case, accents or quote style.
func norm(_ s: String) -> String {
    s.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil)
        .components(separatedBy: CharacterSet.alphanumerics.union(.nonBaseCharacters).inverted).filter { !$0.isEmpty }.joined(separator: " ")
}
func moreButton(_ row: AXUIElement) -> AXUIElement? {
    find(row) { e, role in (role == "AXButton" || role == "AXMenuButton" || role == "AXPopUpButton") && str(e, "AXDescription") == "More" }
}
var seen: [String] = []      // song rows on the page, reported if the search fails

let args = CommandLine.arguments
guard args.count == 4, args[1] == "queue", let url = URL(string: args[2]) else { done("usage: musicctl queue URL TITLE", 2) }
let title = args[3], musicID = "com.apple.Music"
guard AXIsProcessTrusted() else { done("NO accessibility permission", 1) }

func front() -> String { NSWorkspace.shared.frontmostApplication?.bundleIdentifier ?? "" }
func open(_ args: [String]) {
    let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/open"); p.arguments = args
    try? p.run(); p.waitUntilExit()
}
let previous = front()
let wasFront = previous == musicID || previous.isEmpty
var mayStayInFront = wasFront, frontMs = 0, lastTick = ms(), opens = 0

/// Counts how long Music is in front and hands focus straight back.
func tick() {
    let n = ms(); defer { lastTick = ms() }
    guard !wasFront, front() == musicID else { return }
    frontMs += n - lastTick
    if !mayStayInFront { open(["-b", previous]) }
}
func pause(_ s: Double) {
    let end = Date().addingTimeInterval(s)
    repeat { RunLoop.current.run(until: min(end, Date().addingTimeInterval(0.03))); tick() } while Date() < end
}
// Music only loads a linked page if it comes forward for a moment (measured: about 50 ms is enough).
func openPage() { opens += 1; open([url.absoluteString]); lastTick = ms(); pause(0.05) }
openPage()

func attempt(_ seconds: Double) -> String {
    let limit = Date().addingTimeInterval(seconds)
    var last = "song not on page"
    var reopenAt = Date().addingTimeInterval(2)     // in case Music ignored the link
    while Date() < limit {
        pause(0.06)
        if last != "menu did not open", Date() > reopenAt { openPage(); reopenAt = Date().addingTimeInterval(3) }
        guard let music = NSRunningApplication.runningApplications(withBundleIdentifier: musicID).first else { last = "Music not running"; continue }
        let app = AXUIElementCreateApplication(music.processIdentifier)
        AXUIElementSetMessagingTimeout(app, 1)
        let windows = attr(app, "AXWindows") as? [AXUIElement] ?? []
        if windows.isEmpty { last = "no Music window"; continue }
        var row: AXUIElement?
        for w in windows where row == nil {
            row = find(w) { e, role in
                guard role == "AXGroup" else { return false }
                let d = str(e, "AXDescription")
                guard !d.isEmpty, kids(e).count >= 3 else { return false }
                if !seen.contains(d) { seen.append(d) }
                return norm(d) == norm(title) && moreButton(e) != nil
            }
        }
        guard let row, let more = moreButton(row) else { last = "song not on page"; continue }
        let found = ms()
        AXUIElementSetMessagingTimeout(more, 0.4)          // an open menu can hold up the reply
        AXUIElementPerformAction(more, "AXPress" as CFString)
        let isItem: (AXUIElement, String) -> Bool = { e, role in role == "AXMenuItem" && str(e, "AXTitle") == "Play Next" }
        for _ in 0..<12 {
            pause(0.1)
            if let item = find(more, isItem) ?? find(app, isItem) {
                AXUIElementSetMessagingTimeout(item, 1)
                let r = AXUIElementPerformAction(item, "AXPress" as CFString)
                if r == .success || r == .cannotComplete { return "PICKED row at \(found) ms, link opened \(opens)x" }
                last = "menu item error \(r.rawValue)"
            }
        }
        if let menu = find(app, { _, role in role == "AXMenu" }) { AXUIElementPerformAction(menu, "AXCancel" as CFString) }
        if last == "song not on page" { last = "menu did not open" }
        pause(0.3)
    }
    return last
}

func focus() -> String { wasFront ? "Music was already in front" : "Music in front for \(frontMs) ms" }
var result = attempt(6)
if result.hasPrefix("PICKED") { pause(0.2); done("\(result), \(focus())") }
// Still nothing: keep Music in front while doing it, then go back.
let why = result
mayStayInFront = true; open(["-b", musicID]); openPage(); result = attempt(4)
pause(0.2); if !wasFront { open(["-b", previous]) }
let ok = result.hasPrefix("PICKED")
done((ok ? result : "NO " + result) + ", needed Music in front (first try: \(why)), \(focus())" + (ok ? "" : "; rows seen: \(seen.prefix(25))"), ok ? 0 : 1)
