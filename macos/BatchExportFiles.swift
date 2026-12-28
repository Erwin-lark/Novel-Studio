import Foundation

enum BatchExportFiles {
    // GET /projects/{id} returns a full project, with different fields from a shelf row.
    static func exportBody(for project: Data) throws -> Data {
        struct Revision: Codable { let revision: Int }
        let current = try JSONDecoder().decode(Revision.self, from: project)
        return try JSONEncoder().encode(current)
    }

    static func safeName(_ raw: String, id: String) -> String {
        let leaf = URL(fileURLWithPath: raw).lastPathComponent
        let stem = (leaf as NSString).deletingPathExtension
            .replacingOccurrences(of: "[\\\\/:*?\"<>|\\p{Cc}]", with: "_", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        return (stem.isEmpty ? "书籍-\(id.prefix(8))" : String(stem.prefix(180))) + ".epub"
    }

    static func writeWithoutReplacing(_ data: Data, named name: String, into folder: URL) throws {
        let temporary = folder.appendingPathComponent(".novel-studio-\(UUID().uuidString).tmp")
        do {
            try data.write(to: temporary, options: .withoutOverwriting)
            let stem = (name as NSString).deletingPathExtension
            var candidate = name
            var index = 2
            while true {
                let target = folder.appendingPathComponent(candidate)
                do {
                    try FileManager.default.moveItem(at: temporary, to: target)
                    return
                } catch {
                    guard FileManager.default.fileExists(atPath: target.path) else { throw error }
                    candidate = "\(stem) (\(index)).epub"
                    index += 1
                }
            }
        } catch {
            try? FileManager.default.removeItem(at: temporary)
            throw error
        }
    }
}
