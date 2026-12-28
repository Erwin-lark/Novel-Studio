import Foundation

struct Release: Decodable {
    static let appName = "Novel-Studio"
    static let repo = "Erwin-lark/Novel-Studio"

    static func assetStem(for tag: String) -> String {
        "\(appName)-\(tag)-arm64"
    }

    #if !MANUAL_PREVIEW
    struct Asset: Decodable {
        let name: String
        let state: String
    }
    let tag_name: String
    let prerelease: Bool
    let draft: Bool
    let assets: [Asset]

    static let feed = "mac-arm64.xml"

    static func build(_ version: String) -> Int? {
        let parts = version.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3, let major = Int(parts[0]), let minor = Int(parts[1]),
              let patch = Int(parts[2]), (0...9999).contains(major), (0...99).contains(minor),
              (0...99).contains(patch), version == "\(major).\(minor).\(patch)" else { return nil }
        let value = major * 10000 + minor * 100 + patch
        return value > 0 ? value : nil
    }

    var eligibleBuild: Int? {
        let names = Set(assets.filter { $0.state == "uploaded" }.map(\.name))
        let stem = Self.assetStem(for: tag_name)
        // A versioned checksum identifies the manual channel, even with a stray appcast.
        guard !draft, !prerelease, tag_name.hasPrefix("v"), names.contains(Self.feed),
              names.contains(stem + ".dmg"), !names.contains(stem + ".sha256") else { return nil }
        return Self.build(String(tag_name.dropFirst()))
    }

    static func latest() async throws -> String? {
        var best: (build: Int, tag: String)?
        var page = 1
        while true {
            let url = URL(string: "https://api.github.com/repos/\(repo)/releases?per_page=100&page=\(page)")!
            var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 20)
            request.setValue("Novel-Studio-macOS", forHTTPHeaderField: "User-Agent")
            let (data, response) = try await URLSession.shared.data(for: request)
            guard (response as? HTTPURLResponse)?.statusCode == 200, response.url == url else {
                throw URLError(.badServerResponse)
            }
            let releases = try JSONDecoder().decode([Release].self, from: data)
            for release in releases {
                if let build = release.eligibleBuild, build > (best?.build ?? -1) {
                    best = (build, release.tag_name)
                }
            }
            if releases.count < 100 { return best?.tag }
            page += 1
        }
    }
    #endif
}
