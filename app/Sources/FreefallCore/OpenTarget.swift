import Foundation

/// An app, plain folder, web link, mail draft or a new Claude Code session with
/// a message written in it.
///
/// Pure: the file system is injected, so tests need no real apps. Paths
/// resolve only to existing plain folders (never a file, a package or a
/// program); names resolve to `<name>.app` in the usual application folders,
/// else to a well-known home folder ("downloads", "desktop"),
/// case-insensitively; "<name> folder" resolves to the home folder first. The client opens folders in Finder and apps with
/// NSWorkspace; nothing here launches anything.
public enum OpenTarget: Equatable, Sendable {
    case folder(path: String)
    case app(path: String)
    case link(url: URL, browser: URL?)

    public enum LinkError: String, Error {
        case scheme = "open_scheme_refused"
        case invalid = "open_invalid_url"
    }

    /// A new session in the Claude app. Its links do more than that (sign in,
    /// resume a session, open a folder), and none of it is allowed here: only
    /// an empty session, or one with a message that is written, not sent.
    public static let codeSession = "claude://code/new"
    public static let maxCodeSessionChars = 8000

    public static func isCodeSession(_ url: URL) -> Bool { url.scheme?.lowercased() == "claude" }

    private static func codeSessionURL(_ text: String) throws -> URL {
        guard text == codeSession || text.hasPrefix(codeSession + "?q="), text.count <= maxCodeSessionChars,
              let url = URL(string: text, encodingInvalidCharacters: false),
              let parts = URLComponents(url: url, resolvingAgainstBaseURL: false), parts.fragment == nil,
              (parts.queryItems ?? []).allSatisfy({ item in
                  item.name == "q" && item.value?.isEmpty == false && item.value?.unicodeScalars.allSatisfy {
                      $0 == "\n" || !CharacterSet.controlCharacters.contains($0)
                  } == true
              }), (parts.queryItems ?? []).count == (text == codeSession ? 0 : 1)
        else { throw LinkError.invalid }
        return url
    }

    /// A refused scheme never falls through to an application lookup.
    public static func linkURL(_ name: String) throws -> URL? {
        let text = name.trimmingCharacters(in: .whitespaces)
        guard text.range(of: #"^[a-zA-Z][a-zA-Z0-9+.-]*:"#, options: .regularExpression) != nil else { return nil }
        let scheme = text.prefix { $0 != ":" }.lowercased()
        if scheme == "claude" { return try codeSessionURL(text) }
        guard ["http", "https", "mailto"].contains(scheme) else { throw LinkError.scheme }
        guard text.count <= 200, !text.contains("\\"),
              let decoded = text.removingPercentEncoding,
              decoded.rangeOfCharacter(from: .controlCharacters) == nil,
              let url = URL(string: text, encodingInvalidCharacters: false),
              let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.user == nil, parts.password == nil else { throw LinkError.invalid }
        if scheme == "mailto" {
            guard parts.host == nil, parts.fragment == nil,
                  parts.percentEncodedPath.range(of: #"^[^@/:,;?&%]+@[\w.-]+$"#, options: .regularExpression) != nil,
                  (parts.queryItems ?? []).allSatisfy({ ["subject", "body"].contains($0.name.lowercased()) && $0.value != nil })
            else { throw LinkError.invalid }
        } else {
            guard let host = parts.percentEncodedHost, !host.isEmpty, !host.contains("%"),
                  parts.port.map({ (1...65535).contains($0) }) ?? true else { throw LinkError.invalid }
        }
        return url
    }

    /// Spoken folder names -> path under the home folder ("" = home itself),
    /// or an absolute path.
    public static let folders: [String: String] = [
        "home": "", "home folder": "", "desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
        "pictures": "Pictures", "music": "Music", "movies": "Movies", "public": "Public",
        "applications": "/Applications",
    ]

    public static func appDirectories(home: String) -> [String] {
        ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
         home + "/Applications"]
    }

    /// - Parameters:
    ///   - isFolder: true when `path` is an existing plain folder (not a package).
    ///   - list: the entry names of a directory.
    public static func resolve(_ name: String, home: String, isFolder: (String) -> Bool,
                               list: (String) -> [String]) -> OpenTarget? {
        let n = name.trimmingCharacters(in: .whitespaces)
        guard !n.isEmpty, !n.contains("\0") else { return nil }
        if n.hasPrefix("/") || n == "~" || n.hasPrefix("~/") {
            let raw = n.hasPrefix("~") ? home + n.dropFirst() : n
            let path = (raw as NSString).standardizingPath
            return isFolder(path) ? .folder(path: path) : nil
        }
        let low = n.lowercased()
        // A name that is both an app and a home folder ("Music") opens the
        // app (real-404: open "Music" showed ~/Music in Finder). The folder
        // opens when the line says so ("Music folder") or gives a path; a
        // folder-only name ("Downloads") opens the folder. "home" is the
        // exception: people mean their home folder, so it opens the folder
        // and Home.app needs "Home app" or "Home.app".
        let saysFolder = low.hasSuffix(" folder")
        let saysApp = low.hasSuffix(" app")
        let bare = saysFolder ? String(low.dropLast(" folder".count)).trimmingCharacters(in: .whitespaces)
            : saysApp ? String(low.dropLast(" app".count)).trimmingCharacters(in: .whitespaces) : low
        func homeFolder() -> OpenTarget? {
            guard let sub = folders[low] ?? (saysFolder ? folders[bare] : nil) else { return nil }
            let path = sub.hasPrefix("/") ? sub : sub.isEmpty ? home : home + "/" + sub
            return isFolder(path) ? .folder(path: path) : nil
        }
        func findApp(_ name: String) -> OpenTarget? {
            let want = name.hasSuffix(".app") ? name : name + ".app"
            for dir in appDirectories(home: home) {
                if let hit = list(dir).first(where: { $0.lowercased() == want }) { return .app(path: dir + "/" + hit) }
            }
            return nil
        }
        if saysFolder, let f = homeFolder() { return f }
        if foldersFirst.contains(low), let f = homeFolder() { return f }
        guard !n.contains("/") else { return nil }
        if saysApp, !bare.isEmpty, let a = findApp(bare) { return a }
        return findApp(low) ?? homeFolder()
    }

    /// Names that open the home folder even when an app has the same name
    /// ("home": Home.app opens with "Home app" or "Home.app").
    public static let foldersFirst: Set<String> = ["home"]
}
