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

    static func writeError(_ error: Error) -> String {
        switch (error as? CocoaError)?.code {
        case .fileWriteNoPermission, .fileWriteVolumeReadOnly:
            return "写入目标文件夹失败，请检查权限或重新选择文件夹。"
        case .fileWriteOutOfSpace:
            return "磁盘空间不足，请清理空间或选择其他磁盘。"
        case .fileNoSuchFile, .fileReadNoSuchFile:
            return "目标文件夹已不存在，请重新选择保存位置。"
        default:
            return "写入目标文件夹失败，请检查保存位置或选择其他文件夹。"
        }
    }

    static func writeWithoutReplacing(_ data: Data, named name: String, into folder: URL) throws -> String {
        let temporary = folder.appendingPathComponent(".novel-studio-\(UUID().uuidString).tmp")
        do {
            try data.write(to: temporary, options: .withoutOverwriting)
            let stem = (name as NSString).deletingPathExtension
            let ext = (name as NSString).pathExtension
            let suffix = ext.isEmpty ? ".epub" : ".\(ext)"
            var candidate = name
            var index = 2
            while true {
                let target = folder.appendingPathComponent(candidate)
                do {
                    try FileManager.default.moveItem(at: temporary, to: target)
                    return candidate
                } catch {
                    guard FileManager.default.fileExists(atPath: target.path) else { throw error }
                    candidate = "\(stem) (\(index))\(suffix)"
                    index += 1
                }
            }
        } catch {
            try? FileManager.default.removeItem(at: temporary)
            throw error
        }
    }
}
