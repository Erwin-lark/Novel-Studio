import Foundation

/// Per-user default export directory with persistent macOS bookmark authorization.
struct ExportLocation {
    enum LocationError: LocalizedError {
        case unset
        case invalid(String)
        case probeFailed(String)

        var errorDescription: String? {
            switch self {
            case .unset: return "尚未设置默认导出位置。"
            case .invalid(let reason), .probeFailed(let reason): return reason
            }
        }
    }

    struct State {
        let status: String
        let name: String
        let path: String
        let reason: String

        func dictionary() -> [String: Any] {
            ["supported": true, "status": status, "name": name, "path": path, "reason": reason]
        }
    }

    private let defaults: UserDefaults
    private let bookmarkKey = "defaultExportBookmark"
    private let securityScopedKey = "defaultExportSecurityScoped"
    private let labelKey = "defaultExportLabel"

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    func status() -> State {
        guard let bookmark = defaults.data(forKey: bookmarkKey) else {
            return State(status: "unset", name: "", path: "", reason: "")
        }
        let label = defaults.string(forKey: labelKey) ?? ""
        let securityScoped = defaults.bool(forKey: securityScopedKey)
        do {
            let (url, stale) = try resolve(bookmark: bookmark, securityScoped: securityScoped)
            let accessed = securityScoped ? url.startAccessingSecurityScopedResource() : false
            defer { if accessed { url.stopAccessingSecurityScopedResource() } }
            guard Self.directoryExists(url) else {
                return State(status: "invalid", name: label.isEmpty ? url.lastPathComponent : label,
                             path: "", reason: "默认导出文件夹已不存在，请重新选择。")
            }
            guard (try? FileManager.default.contentsOfDirectory(atPath: url.path)) != nil,
                  FileManager.default.isWritableFile(atPath: url.path) else {
                return State(status: "invalid", name: label.isEmpty ? url.lastPathComponent : label,
                             path: "", reason: "默认导出文件夹当前无读写权限或授权已失效，请重新选择。")
            }
            if stale { refreshBookmark(for: url) }
            return State(status: "ready", name: url.lastPathComponent, path: Self.displayPath(url), reason: "")
        } catch {
            return State(status: "invalid", name: label, path: "",
                         reason: Self.resolveError(error))
        }
    }

    func currentDirectory() -> URL? {
        guard let bookmark = defaults.data(forKey: bookmarkKey) else { return nil }
        let securityScoped = defaults.bool(forKey: securityScopedKey)
        guard let (url, _) = try? resolve(bookmark: bookmark, securityScoped: securityScoped) else { return nil }
        let accessed = securityScoped ? url.startAccessingSecurityScopedResource() : false
        defer { if accessed { url.stopAccessingSecurityScopedResource() } }
        return Self.directoryExists(url) ? url : nil
    }

    func save(folder: URL) throws -> State {
        let normalized = folder.standardizedFileURL
        try Self.probeWritable(normalized)
        let (bookmark, securityScoped) = try Self.makeBookmark(for: normalized)
        let (resolved, _) = try resolve(bookmark: bookmark, securityScoped: securityScoped)
        let accessed = securityScoped ? resolved.startAccessingSecurityScopedResource() : false
        defer { if accessed { resolved.stopAccessingSecurityScopedResource() } }
        try Self.probeWritable(resolved)
        defaults.set(bookmark, forKey: bookmarkKey)
        defaults.set(securityScoped, forKey: securityScopedKey)
        defaults.set(resolved.lastPathComponent, forKey: labelKey)
        return State(status: "ready", name: resolved.lastPathComponent, path: Self.displayPath(resolved), reason: "")
    }

    @discardableResult
    func clear() -> State {
        defaults.removeObject(forKey: bookmarkKey)
        defaults.removeObject(forKey: securityScopedKey)
        defaults.removeObject(forKey: labelKey)
        return State(status: "unset", name: "", path: "", reason: "")
    }

    func withAuthorizedFolder<T>(_ work: (URL) throws -> T) throws -> T {
        guard let bookmark = defaults.data(forKey: bookmarkKey) else { throw LocationError.unset }
        let securityScoped = defaults.bool(forKey: securityScopedKey)
        let url: URL
        let stale: Bool
        do {
            (url, stale) = try resolve(bookmark: bookmark, securityScoped: securityScoped)
        } catch {
            throw LocationError.invalid(Self.resolveError(error, withFallbackOption: true))
        }
        let accessed = securityScoped ? url.startAccessingSecurityScopedResource() : false
        defer { if accessed { url.stopAccessingSecurityScopedResource() } }
        do {
            try Self.probeWritable(url)
        } catch {
            throw LocationError.invalid(error.localizedDescription)
        }
        if stale { refreshBookmark(for: url) }
        return try work(url)
    }

    func withAuthorizedFolder<T>(_ work: (URL) async throws -> T) async throws -> T {
        guard let bookmark = defaults.data(forKey: bookmarkKey) else { throw LocationError.unset }
        let securityScoped = defaults.bool(forKey: securityScopedKey)
        let url: URL
        let stale: Bool
        do {
            (url, stale) = try resolve(bookmark: bookmark, securityScoped: securityScoped)
        } catch {
            throw LocationError.invalid(Self.resolveError(error, withFallbackOption: true))
        }
        let accessed = securityScoped ? url.startAccessingSecurityScopedResource() : false
        defer { if accessed { url.stopAccessingSecurityScopedResource() } }
        do {
            try Self.probeWritable(url)
        } catch {
            throw LocationError.invalid(error.localizedDescription)
        }
        if stale { refreshBookmark(for: url) }
        return try await work(url)
    }

    static func probeWritable(_ folder: URL) throws {
        guard directoryExists(folder) else {
            throw LocationError.probeFailed("默认导出文件夹已不存在，请重新选择默认位置或本次另选位置。")
        }
        let probe = folder.appendingPathComponent(".novel-studio-access-\(UUID().uuidString).tmp")
        do {
            _ = try FileManager.default.contentsOfDirectory(atPath: folder.path)
            try Data().write(to: probe, options: .withoutOverwriting)
            try FileManager.default.removeItem(at: probe)
        } catch {
            try? FileManager.default.removeItem(at: probe)
            throw LocationError.probeFailed(Self.probeError(error))
        }
    }

    private static func resolveError(_ error: Error, withFallbackOption: Bool = false) -> String {
        let suffix = withFallbackOption ? "请重新选择默认位置或本次另选位置。" : "请重新选择。"
        if let cocoa = error as? CocoaError, [.fileReadNoSuchFile, .fileNoSuchFile].contains(cocoa.code) {
            return "默认导出文件夹已不存在，\(suffix)"
        }
        let ns = error as NSError
        if (ns.domain == NSCocoaErrorDomain && [4, 260].contains(ns.code))
            || (ns.domain == NSOSStatusErrorDomain && ns.code == -43)
            || (ns.domain == NSPOSIXErrorDomain && ns.code == Int(ENOENT)) {
            return "默认导出文件夹已不存在，\(suffix)"
        }
        if let underlying = ns.userInfo[NSUnderlyingErrorKey] as? NSError,
           (underlying.domain == NSOSStatusErrorDomain && underlying.code == -43)
            || (underlying.domain == NSPOSIXErrorDomain && underlying.code == Int(ENOENT)) {
            return "默认导出文件夹已不存在，\(suffix)"
        }
        return "原默认导出位置已不可用或授权已失效，\(suffix)"
    }

    private static func probeError(_ error: Error) -> String {
        if let cocoa = error as? CocoaError {
            switch cocoa.code {
            case .fileReadNoPermission, .fileWriteNoPermission, .fileWriteVolumeReadOnly:
                return "无法读写所选文件夹，请授予访问权限或选择其他可写文件夹。"
            case .fileWriteOutOfSpace:
                return "所选磁盘空间不足，请清理空间或选择其他文件夹。"
            case .fileNoSuchFile, .fileReadNoSuchFile:
                return "默认导出文件夹已不存在，请重新选择默认位置或本次另选位置。"
            default:
                break
            }
        }
        if let posix = error as? POSIXError {
            switch posix.code {
            case .EACCES, .EPERM, .EROFS:
                return "无法读写所选文件夹，请授予访问权限或选择其他可写文件夹。"
            case .ENOSPC:
                return "所选磁盘空间不足，请清理空间或选择其他文件夹。"
            case .ENOENT, .ENOTDIR:
                return "默认导出文件夹已不存在，请重新选择默认位置或本次另选位置。"
            default:
                break
            }
        }
        return "无法读写所选文件夹，请检查权限或重新选择其他文件夹。"
    }

    private static func directoryExists(_ url: URL) -> Bool {
        var isDir: ObjCBool = false
        return FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir) && isDir.boolValue
    }

    private static func makeBookmark(for folder: URL) throws -> (Data, Bool) {
        if let scoped = try? folder.bookmarkData(options: [.withSecurityScope],
                                                 includingResourceValuesForKeys: nil, relativeTo: nil) {
            return (scoped, true)
        }
        let standard = try folder.bookmarkData(options: [], includingResourceValuesForKeys: nil, relativeTo: nil)
        return (standard, false)
    }

    private func resolve(bookmark: Data, securityScoped: Bool) throws -> (URL, Bool) {
        var stale = false
        let options: URL.BookmarkResolutionOptions = securityScoped ? [.withSecurityScope] : []
        let url = try URL(resolvingBookmarkData: bookmark, options: options, relativeTo: nil,
                          bookmarkDataIsStale: &stale)
        return (url, stale)
    }

    private func refreshBookmark(for url: URL) {
        guard let (fresh, scoped) = try? Self.makeBookmark(for: url) else { return }
        defaults.set(fresh, forKey: bookmarkKey)
        defaults.set(scoped, forKey: securityScopedKey)
        defaults.set(url.lastPathComponent, forKey: labelKey)
    }

    private static func displayPath(_ url: URL) -> String {
        let path = url.path
        let home = NSHomeDirectory()
        if path == home { return "~" }
        if path.hasPrefix(home + "/") { return "~" + path.dropFirst(home.count) }
        return path
    }
}
