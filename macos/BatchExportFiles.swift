import Foundation

enum BatchExportFiles {
    struct Item: Decodable {
        let id: String
        let revision: Int

        func exportBody() throws -> Data {
            try JSONEncoder().encode(["revision": revision])
        }
    }

    static func safeName(_ raw: String, id: String) -> String {
        let leaf = URL(fileURLWithPath: raw).lastPathComponent
        let stem = (leaf as NSString).deletingPathExtension
            .replacingOccurrences(of: "[\\\\/:*?\"<>|\\p{Cc}]", with: "_", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return (stem.isEmpty ? "书籍-\(id.prefix(8))" : String(stem.prefix(180))) + ".epub"
    }

    static func safeExportName(_ raw: String, fallbackStem: String = "导出书籍") -> String {
        let leaf = URL(fileURLWithPath: raw).lastPathComponent
        let ns = leaf as NSString
        let ext = ns.pathExtension
            .replacingOccurrences(of: "[\\\\/:*?\"<>|\\p{Cc}]", with: "", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let rawStem = ext.isEmpty ? leaf : ns.deletingPathExtension
        let stem = rawStem
            .replacingOccurrences(of: "[\\\\/:*?\"<>|\\p{Cc}]", with: "_", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanStem = stem.isEmpty ? fallbackStem : String(stem.prefix(180))
        return ext.isEmpty ? cleanStem : "\(cleanStem).\(ext)"
    }

    static func writeError(_ error: Error) -> String {
        switch (error as? CocoaError)?.code {
        case .fileWriteNoPermission, .fileWriteVolumeReadOnly:
            return "写入所选文件夹失败，请选择有写入权限的文件夹。"
        case .fileWriteOutOfSpace:
            return "磁盘空间不足，请清理空间或选择其他磁盘。"
        default:
            return "写入所选文件夹失败，请检查保存位置或选择其他文件夹。"
        }
    }

    @discardableResult
    static func writeWithoutReplacing(_ data: Data, named name: String, into folder: URL) throws -> URL {
        let temporary = folder.appendingPathComponent(".novel-studio-\(UUID().uuidString).tmp")
        do {
            try data.write(to: temporary, options: .withoutOverwriting)
            return try moveWithoutReplacing(from: temporary, named: name, into: folder)
        } catch {
            try? FileManager.default.removeItem(at: temporary)
            throw error
        }
    }

    @discardableResult
    static func moveWithoutReplacing(from temporary: URL, named name: String, into folder: URL) throws -> URL {
        let ns = name as NSString
        let stem = ns.deletingPathExtension
        let ext = ns.pathExtension
        let suffix = ext.isEmpty ? "" : ".\(ext)"
        var candidate = name
        var index = 2
        while index <= 10_000 {
            let target = folder.appendingPathComponent(candidate)
            do {
                try FileManager.default.moveItem(at: temporary, to: target)
                return target
            } catch {
                guard FileManager.default.fileExists(atPath: target.path) else { throw error }
                candidate = "\(stem) (\(index))\(suffix)"
                index += 1
            }
        }
        throw NSError(domain: NSCocoaErrorDomain, code: NSFileWriteFileExistsError,
                      userInfo: [NSLocalizedDescriptionKey: "目标文件夹中同名文件过多，请更换保存位置或清理旧文件。"])
    }
}
