import AppKit
import Sparkle

@MainActor final class Updates: NSObject, SPUUpdaterDelegate {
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
                #if CANDIDATE
                base = Bundle.main.infoDictionary!["CandidateOrigin"] as! String
                #else
                tag = try await Release.latest()
                guard !Task.isCancelled else { return }
                guard let tag else {
                    window?.endSheet(alert.window, returnCode: .stop)
                    message("暂无 Mac 发行版", "当前版本 \(version)。请稍后再检查。")
                    return
                }
                base = "https://github.com/\(Release.repo)/releases/download/\(tag)"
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
        let file = "Novel-Studio-\(nextTag)-arm64.dmg"
        guard let build = Release.build(item.displayVersionString), String(build) == item.versionString,
              let current = Release.build(version), build > current,
              tag == nil || tag == nextTag, item.fileURL?.absoluteString == base + "/" + file,
              item.hardwareRequirements.contains("arm64") else {
            throw NSError(domain: "NovelStudio", code: 1, userInfo: [NSLocalizedDescriptionKey:
                "更新来源、平台或版本不匹配。请稍后重试。"])
        }
    }
}
