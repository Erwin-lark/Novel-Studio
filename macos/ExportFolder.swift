import AppKit
import Foundation

enum ExportFolderState: String, Codable {
    case unset
    case valid
    case missing
    case unauthorized
}

struct ExportFolderRecord: Codable, Equatable {
    var path: String
    var displayName: String
    var bookmarkData: Data
    var securityScoped: Bool
}

struct ExportFolderStatus: Codable, Equatable {
    let state: ExportFolderState
    let path: String
    let displayName: String
    let detail: String

    var dictionary: [String: Any] {
        [
            "mode": "mac",
            "state": state.rawValue,
            "path": path,
            "displayName": displayName,
            "detail": detail,
        ]
    }
}

enum ExportFolderError: LocalizedError {
    case unset
    case missing(String)
    case unauthorized(String)
    case notWritable(String)

    var errorDescription: String? {
        switch self {
        case .unset:
            return "尚未设置默认导出文件夹。"
        case .missing(let path):
            return "默认导出文件夹不存在或已被移动（\(path)）。"
        case .unauthorized(let path):
            return "默认导出文件夹读写权限已失效（\(path)）。"
        case .notWritable(let path):
            return "所选文件夹没有写入权限（\(path)），请选择其他文件夹。"
        }
    }
}

final class ScopedFolderToken {
    private let url: URL
    private let accessed: Bool
    private var released = false

    fileprivate init(url: URL, accessed: Bool) {
        self.url = url
        self.accessed = accessed
    }

    var folderURL: URL { url }

    func release() {
        guard !released else { return }
        released = true
        if accessed {
            url.stopAccessingSecurityScopedResource()
        }
    }

    deinit {
        release()
    }
}

final class ExportFolderManager {
    private let defaults: UserDefaults
    private let key: String
    private let fileManager: FileManager

    init(defaults: UserDefaults = .standard, key: String = "defaultExportFolder", fileManager: FileManager = .default) {
        self.defaults = defaults
        self.key = key
        self.fileManager = fileManager
    }

    var hasConfiguration: Bool {
        readRecord() != nil
    }

    func status() -> ExportFolderStatus {
        guard let record = readRecord() else {
            return ExportFolderStatus(
                state: .unset,
                path: "",
                displayName: "",
                detail: "未设置默认导出位置。每次单本导出或批量导出时都会弹出系统窗口询问保存位置。"
            )
        }
        do {
            let result = try resolveRecord(record)
            defer { result.token.release() }
            let url = result.token.folderURL
            let name = fileManager.displayName(atPath: url.path)
            return ExportFolderStatus(
                state: .valid,
                path: url.path,
                displayName: name.isEmpty ? url.lastPathComponent : name,
                detail: "已授予读写权限。单本导出与书架批量导出将直接保存到此文件夹，重名时自动编号保留原文件。"
            )
        } catch let error as ExportFolderError {
            switch error {
            case .unset:
                return ExportFolderStatus(state: .unset, path: "", displayName: "", detail: error.localizedDescription)
            case .missing(let path):
                return ExportFolderStatus(
                    state: .missing,
                    path: path,
                    displayName: record.displayName,
                    detail: "原默认导出文件夹不存在或已被移动。请重新选择文件夹或清除此设置。"
                )
            case .unauthorized(let path), .notWritable(let path):
                return ExportFolderStatus(
                    state: .unauthorized,
                    path: path,
                    displayName: record.displayName,
                    detail: "原默认导出文件夹的读写权限已失效。请重新授权或选择其他文件夹。"
                )
            }
        } catch {
            return ExportFolderStatus(
                state: .unauthorized,
                path: record.path,
                displayName: record.displayName,
                detail: "无法恢复默认导出文件夹的访问权限：\(error.localizedDescription)"
            )
        }
    }

    @discardableResult
    func saveFolder(_ url: URL) throws -> ExportFolderStatus {
        let standardized = url.standardizedFileURL
        let accessed = standardized.startAccessingSecurityScopedResource()
        defer { if accessed { standardized.stopAccessingSecurityScopedResource() } }
        try validateDirectoryWritable(standardized)
        let record = try makeRecord(for: standardized)
        try writeRecord(record)
        return status()
    }

    func clearFolder() {
        defaults.removeObject(forKey: key)
    }

    func beginAccess() throws -> ScopedFolderToken {
        guard let record = readRecord() else {
            throw ExportFolderError.unset
        }
        return try resolveRecord(record).token
    }

    func withAuthorizedFolder<T>(_ body: (URL) throws -> T) throws -> T {
        let token = try beginAccess()
        defer { token.release() }
        return try body(token.folderURL)
    }

    static func isAvailabilityError(_ error: Error) -> Bool {
        if error is ExportFolderError { return true }
        let ns = error as NSError
        if ns.domain == NSCocoaErrorDomain {
            return [
                NSFileNoSuchFileError,
                NSFileReadNoSuchFileError,
                NSFileWriteNoPermissionError,
                NSFileReadNoPermissionError,
                NSFileWriteVolumeReadOnlyError,
            ].contains(ns.code)
        }
        if ns.domain == NSPOSIXErrorDomain {
            return [ENOENT, ENOTDIR, EACCES, EPERM, EROFS].contains(Int32(ns.code))
        }
        return false
    }

    private func readRecord() -> ExportFolderRecord? {
        guard let data = defaults.data(forKey: key) else { return nil }
        return try? JSONDecoder().decode(ExportFolderRecord.self, from: data)
    }

    private func writeRecord(_ record: ExportFolderRecord) throws {
        let data = try JSONEncoder().encode(record)
        defaults.set(data, forKey: key)
    }

    private func makeRecord(for url: URL) throws -> ExportFolderRecord {
        let bookmarkData: Data
        let securityScoped: Bool
        do {
            bookmarkData = try url.bookmarkData(
                options: [.withSecurityScope],
                includingResourceValuesForKeys: nil,
                relativeTo: nil
            )
            securityScoped = true
        } catch {
            bookmarkData = try url.bookmarkData(
                options: [],
                includingResourceValuesForKeys: nil,
                relativeTo: nil
            )
            securityScoped = false
        }
        let name = fileManager.displayName(atPath: url.path)
        return ExportFolderRecord(
            path: url.path,
            displayName: name.isEmpty ? url.lastPathComponent : name,
            bookmarkData: bookmarkData,
            securityScoped: securityScoped
        )
    }

    private func resolveBookmark(_ record: ExportFolderRecord) throws -> (url: URL, stale: Bool) {
        let preferred: URL.BookmarkResolutionOptions = record.securityScoped ? [.withSecurityScope] : []
        let fallback: URL.BookmarkResolutionOptions = record.securityScoped ? [] : [.withSecurityScope]
        var stale = false
        do {
            let url = try URL(
                resolvingBookmarkData: record.bookmarkData,
                options: preferred,
                relativeTo: nil,
                bookmarkDataIsStale: &stale
            )
            return (url, stale)
        } catch {
            var fallbackStale = false
            let url = try URL(
                resolvingBookmarkData: record.bookmarkData,
                options: fallback,
                relativeTo: nil,
                bookmarkDataIsStale: &fallbackStale
            )
            return (url, true)
        }
    }

    private func resolveRecord(_ record: ExportFolderRecord) throws -> (token: ScopedFolderToken, refreshed: Bool) {
        let resolved: URL
        let stale: Bool
        do {
            (resolved, stale) = try resolveBookmark(record)
        } catch {
            var isDir: ObjCBool = false
            if !fileManager.fileExists(atPath: record.path, isDirectory: &isDir) || !isDir.boolValue {
                throw ExportFolderError.missing(record.path)
            }
            throw ExportFolderError.unauthorized(record.path)
        }

        let accessed = resolved.startAccessingSecurityScopedResource()
        let token = ScopedFolderToken(url: resolved, accessed: accessed)
        do {
            try validateDirectoryWritable(resolved)
        } catch {
            token.release()
            throw error
        }

        var refreshed = false
        if stale || resolved.path != record.path {
            if let updated = try? makeRecord(for: resolved) {
                try? writeRecord(updated)
                refreshed = true
            }
        }
        return (token, refreshed)
    }

    private func validateDirectoryWritable(_ url: URL) throws {
        var isDir: ObjCBool = false
        guard fileManager.fileExists(atPath: url.path, isDirectory: &isDir), isDir.boolValue else {
            throw ExportFolderError.missing(url.path)
        }
        guard fileManager.isWritableFile(atPath: url.path) else {
            throw ExportFolderError.unauthorized(url.path)
        }
        if let values = try? url.resourceValues(forKeys: [.isDirectoryKey, .isWritableKey]),
           values.isDirectory != true || values.isWritable == false {
            throw ExportFolderError.unauthorized(url.path)
        }
    }
}
