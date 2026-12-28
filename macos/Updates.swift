import AppKit

#if MANUAL_PREVIEW
@MainActor final class Updates: NSObject {
    static let menuTitle = "手动更新…"

    @objc func check(_ sender: Any?) {
        let version = Bundle.main.infoDictionary!["CFBundleShortVersionString"] as! String
        let download = Release.assetStem(for: "v…")
        let alert = NSAlert()
        alert.messageText = "\(Release.appName) \(version)"
        alert.informativeText = """
            手动更新版采用临时签名，未经 Apple 公证。\n
            在 GitHub Releases 选择标明“手动更新”的更高版本，下载配套的两个文件：
            \(download).dmg
            \(download).sha256\n
            核对 SHA-256 后，保存书稿并退出，再替换已安装的 \(Release.appName).app 手动版。书架保存在应用外。
            """
        alert.addButton(withTitle: "打开发布页")
        alert.addButton(withTitle: "取消")
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let releases = URL(string: "https://github.com/\(Release.repo)/releases")!
        if !NSWorkspace.shared.open(releases) {
            message("无法打开发布页", releases.absoluteString)
        }
    }
}
#else
import Sparkle

@MainActor final class Updates: NSObject, SPUUpdaterDelegate {
    static let menuTitle = "检查更新…"
    private var controller: SPUStandardUpdaterController?
    private var checking = false
    private var base = ""
    private var tag: String?
    private let version = Bundle.main.infoDictionary!["CFBundleShortVersionString"] as! String

    @objc func check(_ sender: Any?) {
        guard !checking else { return }
        if controller?.updater.sessionInProgress == true {
            controller?.checkForUpdates(sender)
            return
        }
        checking = true
        let alert = NSAlert()
        alert.messageText = "正在检查更新…"
        alert.informativeText = "当前版本 \(version)"
        alert.addButton(withTitle: "取消")
        var task: Task<Void, Never>?
        let window = NSApp.mainWindow
        if let window {
            alert.beginSheetModal(for: window) { result in
                if result == .alertFirstButtonReturn { task?.cancel() }
            }
        }
        task = Task {
            defer { checking = false }
            do {
                #if CANDIDATE && !DIRECT_UPDATES
                base = Bundle.main.infoDictionary!["CandidateOrigin"] as! String
                #else
                tag = try await Release.latest()
                guard !Task.isCancelled else { return }
                guard let tag else {
                    window?.endSheet(alert.window, returnCode: .stop)
                    message("暂无 Mac 发行版", "当前版本 \(version)。请稍后再检查。")
                    return
                }
                base = "\(Release.downloads)/\(tag)"
                #endif
                window?.endSheet(alert.window, returnCode: .stop)
                if controller == nil {
                    controller = SPUStandardUpdaterController(startingUpdater: true, updaterDelegate: self,
                                                              userDriverDelegate: nil)
                }
                controller?.checkForUpdates(sender)
            } catch {
                guard !Task.isCancelled else { return }
                window?.endSheet(alert.window, returnCode: .stop)
                message("无法检查更新", "当前版本 \(version)。请检查网络连接，稍后重新选择“检查更新…”。")
            }
        }
    }

    func feedURLString(for updater: SPUUpdater) -> String? { base + "/" + Release.feed }

    func updater(_ updater: SPUUpdater, shouldProceedWithUpdate item: SUAppcastItem,
                 updateCheck: SPUUpdateCheck) throws {
        let nextTag = "v" + item.displayVersionString
        let file = Release.assetStem(for: nextTag) + ".dmg"
        guard let build = Release.build(item.displayVersionString), String(build) == item.versionString,
              let current = Release.build(version), build > current,
              tag == nil || tag == nextTag, item.fileURL?.absoluteString == base + "/" + file,
              item.hardwareRequirements.contains("arm64"), item.minimumSystemVersion != nil else {
            throw NSError(domain: "NovelStudio", code: 1, userInfo: [NSLocalizedDescriptionKey:
                "更新来源、平台或版本不匹配。请稍后重试。"])
        }
    }
}
#endif
