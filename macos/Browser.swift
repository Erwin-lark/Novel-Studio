import AppKit
import WebKit

@MainActor private final class Bridge: NSObject, WKScriptMessageHandler, WKScriptMessageHandlerWithReply, WKURLSchemeHandler {
    weak var owner: Browser?
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let owner,
              message.frameInfo.securityOrigin.host == "app",
              message.frameInfo.securityOrigin.protocol == "studio",
              let json = message.body as? String else { return }
        if ["copy:", "cut:", "paste:"].contains(json) {
            guard owner.view.window?.firstResponder === owner.view else { return }
            owner.view.tryToPerform(Selector(json), with: nil)
            return
        }
        owner.receive?(Data(json.utf8))
    }
    func userContentController(_ userContentController: WKUserContentController,
                               didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard message.frameInfo.isMainFrame, let owner,
              message.frameInfo.securityOrigin.host == "app",
              message.frameInfo.securityOrigin.protocol == "studio" else {
            return (nil, "无效的本地调用。")
        }
        if message.name == "batchExport" {
            guard let save = owner.saveBatch,
                  let batch = message.body as? [[String: Any]],
                  let data = try? JSONSerialization.data(withJSONObject: batch),
                  let items = try? JSONDecoder().decode([BatchExportFiles.Item].self, from: data) else {
                return (nil, "无法读取所选书籍的版本。")
            }
            do {
                return (try await save(items), nil)
            } catch {
                return (nil, error.localizedDescription)
            }
        }
        guard message.name == "studioNative",
              let payload = message.body as? [String: Any],
              let op = payload["op"] as? String else {
            return (nil, "无效的本地调用。")
        }
        do {
            switch op {
            case "getExportFolderStatus":
                return (owner.exportFolder.status().dictionary, nil)
            case "chooseExportFolder":
                let result = await owner.chooseDefaultExportFolder()
                return (["cancelled": result.cancelled, "status": result.status.dictionary], nil)
            case "clearExportFolder":
                owner.exportFolder.clearFolder()
                return (["status": owner.exportFolder.status().dictionary], nil)
            case "exportProjectFile":
                guard let path = payload["path"] as? String,
                      (path.hasPrefix("/api/projects/") || path.hasPrefix("/api/migration/download")),
                      !path.contains(".."),
                      !path.contains("://") else {
                    return (nil, "无效的导出路径。")
                }
                let method = (payload["method"] as? String) == "GET" ? "GET" : "POST"
                let filename = (payload["filename"] as? String) ?? "导出书籍.epub"
                let bodyData: Data
                if let body = payload["body"], !(body is NSNull) {
                    bodyData = try JSONSerialization.data(withJSONObject: body)
                } else {
                    bodyData = Data()
                }
                let result = try await owner.exportProjectFile(
                    path: path,
                    method: method,
                    body: bodyData,
                    suggestedFilename: filename
                )
                return (result, nil)
            default:
                return (nil, "未知操作。")
            }
        } catch {
            return (nil, error.localizedDescription)
        }
    }
    private var tasks = [ObjectIdentifier: Task<Void, Never>]()

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let key = ObjectIdentifier(task)
        tasks[key] = Task {
            defer { if !Task.isCancelled { tasks.removeValue(forKey: key) } }
            guard !Task.isCancelled else { return }
            do {
                let request = task.request
                guard let url = request.url, url.host == "app", let owner else { throw URLError(.badURL) }
                let data: Data, media: String, status: Int
                if url.path.hasPrefix("/api/") {
                    let path = url.path + (url.query.map { "?" + $0 } ?? "")
                    let method = request.httpMethod ?? "GET"
                    guard method == "GET" || request.value(forHTTPHeaderField: "X-Studio-Request") == "1" else {
                        throw URLError(.badURL)
                    }
                    let response = try await owner.engine.request(path, method: method, data: request.httpBody ?? Data())
                    data = response.data
                    media = response.header.media
                    status = response.header.status
                } else {
                    let assets = ["/": "text/html; charset=utf-8", "/style.css": "text/css", "/app.js": "text/javascript",
                                  "/format.js": "text/javascript",
                                  "/binding.js": "text/javascript", "/transfer.js": "text/javascript", "/favicon.svg": "image/svg+xml"]
                    guard let type = assets[url.path] else { throw URLError(.badURL) }
                    let name = url.path == "/" ? "index.html" : url.lastPathComponent
                    data = try Data(contentsOf: Bundle.main.resourceURL!.appendingPathComponent("studio/web/static/" + name))
                    media = type
                    status = 200
                }
                var headers = ["Content-Type": media, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"]
                if url.path == "/" {
                    headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-src 'self' blob:; connect-src 'self'; base-uri 'none'; form-action 'self'"
                }
                guard !Task.isCancelled else { return }
                task.didReceive(HTTPURLResponse(url: url, statusCode: status, httpVersion: nil, headerFields: headers)!)
                task.didReceive(data)
                task.didFinish()
            } catch {
                if !Task.isCancelled { task.didFailWithError(error) }
            }
        }
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {
        tasks.removeValue(forKey: ObjectIdentifier(task))?.cancel()
    }

}

enum FolderRecoveryChoice {
    case useDefault(URL)
    case oneTimeFile(URL)
    case oneTimeFolder(URL)
    case cancelled
}

@MainActor final class Browser: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
    private struct DownloadDestination {
        let temporary: URL
        let target: URL?
        let folderAccess: ScopedFolderToken?
        let filename: String?
    }

    let view: WKWebView
    let engine = Service()
    let exportFolder = ExportFolderManager()
    var receive: ((Data) -> Void)?
    var saveBatch: (([BatchExportFiles.Item]) async throws -> [[String: String]]?)?
    private(set) var workingDirectory: URL?
    private let bootstrap = URL(string: "studio://app/")!
    private var destinations = [ObjectIdentifier: DownloadDestination]()
    private(set) var loaded = false
    var downloading: Bool { !destinations.isEmpty }

    override init() {
        let configuration = WKWebViewConfiguration()
        let bridge = Bridge()
        configuration.userContentController.add(bridge, name: "studio")
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "studioNative")
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "batchExport")
        configuration.setURLSchemeHandler(bridge, forURLScheme: "studio")
        configuration.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        bridge.owner = self
        view.uiDelegate = self
        view.navigationDelegate = self
        view.allowsBackForwardNavigationGestures = false
    }

    func connect() {
        if loaded {
            view.evaluateJavaScript("""
                if (!state) home().catch(error);
                else notify('制书引擎已恢复，请确认书稿并保存。');
                """)
        } else {
            view.load(URLRequest(url: bootstrap))
        }
    }

    @MainActor func send(_ action: String, _ value: Any = "") async throws {
        let result = try await view.callAsyncJavaScript("return await macStudio.send(action, value)",
            arguments: ["action": action, "value": value], in: nil, contentWorld: .page)
        if let reason = result as? String, !reason.isEmpty {
            throw StudioError(reason: reason)
        }
    }

    struct StudioError: LocalizedError {
        let reason: String
        var errorDescription: String? { reason }
    }

    private let covers = NSCache<NSString, NSImage>()

    @MainActor func thumbnail(_ book: Book) async -> NSImage? {
        let key = "\(book.id)-\(book.revision)" as NSString
        if let image = covers.object(forKey: key) { return image }
        guard UUID(uuidString: book.id) != nil,
              let response = try? await engine.request("/api/projects/\(book.id)/cover"),
              response.header.status == 200, !Task.isCancelled,
              let source = CGImageSourceCreateWithData(response.data as CFData, nil) else { return nil }
        let options: [CFString: Any] = [kCGImageSourceThumbnailMaxPixelSize: 96,
                                        kCGImageSourceCreateThumbnailFromImageAlways: true,
                                        kCGImageSourceCreateThumbnailWithTransform: true]
        guard let pixels = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
        let image = NSImage(cgImage: pixels, size: .zero)
        covers.countLimit = 128
        covers.setObject(image, forKey: key)
        return image
    }

    func importFile(_ file: URL) async throws -> String {
        let ext = file.pathExtension.lowercased()
        guard file.isFileURL, ["txt", "epub", "epubstudio"].contains(ext),
              try file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
            throw StudioError(reason: "请选择 TXT、EPUB 或 .epubstudio 项目备份。")
        }
        var url = URLComponents()
        url.path = ext == "epubstudio" ? "/api/restore" : "/api/import"
        url.queryItems = [URLQueryItem(name: "name", value: file.lastPathComponent)]
        url.percentEncodedQuery = url.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        let data = try await Task.detached { try Data(contentsOf: file, options: .mappedIfSafe) }.value
        let response = try await engine.request(url.string!, method: "POST", data: data)
        struct Result: Decodable {
            let id: String?
            let error: String?
        }
        let result = try JSONDecoder().decode(Result.self, from: response.data)
        guard response.header.status == 200, let id = result.id else {
            throw StudioError(reason: result.error ?? "请检查文件格式。")
        }
        workingDirectory = file.deletingLastPathComponent()
        return id
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { loaded = true }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        guard (error as NSError).code != NSURLErrorCancelled else { return }
        retry("无法打开书架")
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        loaded = false
        retry("编辑窗口已中断，重新打开后可恢复到上次保存的版本。")
    }

    private func retry(_ title: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.addButton(withTitle: "重新打开")
        alert.addButton(withTitle: "取消")
        if alert.runModal() == .alertFirstButtonReturn {
            view.load(URLRequest(url: bootstrap))
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if action.navigationType == .linkActivated,
           let scheme = url.scheme?.lowercased(),
           scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        let local = url.scheme == "studio" && url.host == "app" && url.port == nil
        let blob = url.scheme == "blob"
        if action.shouldPerformDownload && action.sourceFrame.isMainFrame && (local || blob) {
            decisionHandler(.download)
        } else if action.targetFrame?.isMainFrame == false {
            decisionHandler(local || blob || url.absoluteString == "about:blank" ? .allow : .cancel)
        } else {
            decisionHandler(local && url.path == "/" && !loaded ? .allow : .cancel)
        }
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url,
           let scheme = url.scheme?.lowercased(),
           scheme == "http" || scheme == "https" {
            NSWorkspace.shared.open(url)
        }
        return nil
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame, let window = view.window else { completionHandler(nil); return }
        let panel = NSOpenPanel()
        if let workingDirectory { panel.directoryURL = workingDirectory }
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { [weak self] result in
            if result == .OK { self?.workingDirectory = panel.urls.first?.deletingLastPathComponent() }
            completionHandler(result == .OK ? panel.urls : nil)
        }
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction,
                 didBecome download: WKDownload) { download.delegate = self }

    func promptOpenFolder(title: String, message: String, prompt: String, initialDirectory: URL? = nil) async -> URL? {
        guard let window = view.window else { return nil }
        let panel = NSOpenPanel()
        panel.title = title
        panel.message = message
        panel.prompt = prompt
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        if let initialDirectory {
            panel.directoryURL = initialDirectory
        } else if let current = try? exportFolder.withAuthorizedFolder({ $0 }) {
            panel.directoryURL = current
        } else if let workingDirectory {
            panel.directoryURL = workingDirectory
        }
        return await withCheckedContinuation { continuation in
            panel.beginSheetModal(for: window) { response in
                continuation.resume(returning: response == .OK ? panel.url : nil)
            }
        }
    }

    func promptSaveFile(suggestedFilename: String, initialDirectory: URL? = nil) async -> URL? {
        guard let window = view.window else { return nil }
        let panel = NSSavePanel()
        if let dir = initialDirectory ?? workingDirectory {
            panel.directoryURL = dir
        }
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        return await withCheckedContinuation { continuation in
            panel.beginSheetModal(for: window) { response in
                continuation.resume(returning: response == .OK ? panel.url : nil)
            }
        }
    }

    func chooseDefaultExportFolder() async -> (cancelled: Bool, status: ExportFolderStatus) {
        guard let url = await promptOpenFolder(
            title: "选择默认导出文件夹",
            message: "所选文件夹将用于直接保存导出的书籍，并向本应用授予读写权限。",
            prompt: "授权并设为默认"
        ) else {
            return (true, exportFolder.status())
        }
        do {
            let status = try exportFolder.saveFolder(url)
            workingDirectory = url
            return (false, status)
        } catch {
            message("无法设为默认导出位置", error.localizedDescription + "\n原设置保持不变。")
            return (true, exportFolder.status())
        }
    }

    func handleUnavailableDefaultFolder(status: ExportFolderStatus, allowOneTimeFileSave: Bool,
                                        suggestedFilename: String?) async -> FolderRecoveryChoice {
        guard let window = view.window else { return .cancelled }
        let problem = status.state == .missing ? "不存在或已被移动" : "读写权限已失效"
        let alert = NSAlert()
        alert.messageText = "默认导出文件夹不可用"
        alert.informativeText = "原默认导出位置（\(status.path)）\(problem)。\n\n你可以重新选择并授权默认文件夹、仅本次改选其他保存位置，或取消（原设置不会丢失）。"
        alert.addButton(withTitle: "重新选择默认文件夹…")
        alert.addButton(withTitle: allowOneTimeFileSave ? "本次另存为…" : "本次改选其他文件夹…")
        alert.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
        let response = await withCheckedContinuation { continuation in
            alert.beginSheetModal(for: window) { result in
                alert.window.orderOut(nil)
                continuation.resume(returning: result)
            }
        }
        if response == .alertFirstButtonReturn {
            let picked = await chooseDefaultExportFolder()
            guard !picked.cancelled, let authorized = try? exportFolder.withAuthorizedFolder({ $0 }) else {
                return .cancelled
            }
            return .useDefault(authorized)
        }
        if response == .alertSecondButtonReturn {
            if allowOneTimeFileSave {
                guard let target = await promptSaveFile(suggestedFilename: suggestedFilename ?? "导出书籍.epub") else {
                    return .cancelled
                }
                return .oneTimeFile(target)
            }
            guard let folder = await promptOpenFolder(
                title: "选择本次导出文件夹",
                message: "本次导出将保存到此文件夹，不影响原有的默认导出设置。",
                prompt: "选择文件夹"
            ) else {
                return .cancelled
            }
            return .oneTimeFolder(folder)
        }
        return .cancelled
    }

    func exportProjectFile(path: String, method: String, body: Data, suggestedFilename: String) async throws -> [String: Any] {
        let response = try await engine.request(path, method: method, data: body)
        guard response.header.status == 200 else {
            let info = (try? JSONSerialization.jsonObject(with: response.data)) as? [String: Any]
            throw StudioError(reason: info?["error"] as? String ?? "导出失败，请检查书稿内容或稍后重试。")
        }
        let safeName = BatchExportFiles.safeExportName(suggestedFilename)
        let currentStatus = exportFolder.status()
        if currentStatus.state == .unset {
            guard let target = await promptSaveFile(suggestedFilename: safeName) else {
                return ["ok": false, "cancelled": true, "status": currentStatus.dictionary]
            }
            workingDirectory = target.deletingLastPathComponent()
            try response.data.write(to: target, options: .atomic)
            return [
                "ok": true,
                "filename": target.lastPathComponent,
                "folder": target.deletingLastPathComponent().path,
                "usedDefault": false,
                "status": currentStatus.dictionary,
            ]
        }

        if currentStatus.state == .valid {
            do {
                let target = try exportFolder.withAuthorizedFolder { folder in
                    try BatchExportFiles.writeWithoutReplacing(response.data, named: safeName, into: folder)
                }
                return [
                    "ok": true,
                    "filename": target.lastPathComponent,
                    "folder": target.deletingLastPathComponent().path,
                    "usedDefault": true,
                    "status": exportFolder.status().dictionary,
                ]
            } catch {
                guard ExportFolderManager.isAvailabilityError(error) else {
                    throw error
                }
            }
        }

        let recovery = await handleUnavailableDefaultFolder(
            status: exportFolder.status(),
            allowOneTimeFileSave: true,
            suggestedFilename: safeName
        )
        switch recovery {
        case .useDefault:
            let target = try exportFolder.withAuthorizedFolder { folder in
                try BatchExportFiles.writeWithoutReplacing(response.data, named: safeName, into: folder)
            }
            return [
                "ok": true,
                "filename": target.lastPathComponent,
                "folder": target.deletingLastPathComponent().path,
                "usedDefault": true,
                "status": exportFolder.status().dictionary,
            ]
        case .oneTimeFile(let target):
            workingDirectory = target.deletingLastPathComponent()
            try response.data.write(to: target, options: .atomic)
            return [
                "ok": true,
                "filename": target.lastPathComponent,
                "folder": target.deletingLastPathComponent().path,
                "usedDefault": false,
                "status": exportFolder.status().dictionary,
            ]
        case .oneTimeFolder(let folder):
            let target = try BatchExportFiles.writeWithoutReplacing(response.data, named: safeName, into: folder)
            return [
                "ok": true,
                "filename": target.lastPathComponent,
                "folder": folder.path,
                "usedDefault": false,
                "status": exportFolder.status().dictionary,
            ]
        case .cancelled:
            return ["ok": false, "cancelled": true, "status": exportFolder.status().dictionary]
        }
    }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping @MainActor (URL?) -> Void) {
        guard view.window != nil, (response as? HTTPURLResponse)?.statusCode ?? 200 == 200 else {
            completionHandler(nil)
            message("无法下载文件", "请重新生成后再试。")
            return
        }
        let safeName = BatchExportFiles.safeExportName((suggestedFilename as NSString).lastPathComponent)
        if let token = try? exportFolder.beginAccess() {
            let temporary = token.folderURL.appendingPathComponent(".\(UUID()).download")
            destinations[ObjectIdentifier(download)] = DownloadDestination(
                temporary: temporary,
                target: nil,
                folderAccess: token,
                filename: safeName
            )
            completionHandler(temporary)
            return
        }
        Task { @MainActor [weak self] in
            guard let self else { completionHandler(nil); return }
            let status = exportFolder.status()
            if status.state == .missing || status.state == .unauthorized {
                let choice = await handleUnavailableDefaultFolder(
                    status: status,
                    allowOneTimeFileSave: true,
                    suggestedFilename: safeName
                )
                switch choice {
                case .useDefault:
                    if let token = try? exportFolder.beginAccess() {
                        let temporary = token.folderURL.appendingPathComponent(".\(UUID()).download")
                        destinations[ObjectIdentifier(download)] = DownloadDestination(
                            temporary: temporary, target: nil, folderAccess: token, filename: safeName
                        )
                        completionHandler(temporary)
                        return
                    }
                    completionHandler(nil)
                    return
                case .oneTimeFile(let target):
                    workingDirectory = target.deletingLastPathComponent()
                    let temporary = target.deletingLastPathComponent().appendingPathComponent(".\(UUID()).download")
                    destinations[ObjectIdentifier(download)] = DownloadDestination(
                        temporary: temporary, target: target, folderAccess: nil, filename: nil
                    )
                    completionHandler(temporary)
                    return
                case .oneTimeFolder, .cancelled:
                    completionHandler(nil)
                    return
                }
            }
            guard let target = await promptSaveFile(suggestedFilename: safeName) else {
                completionHandler(nil)
                return
            }
            workingDirectory = target.deletingLastPathComponent()
            let temporary = target.deletingLastPathComponent().appendingPathComponent(".\(UUID()).download")
            destinations[ObjectIdentifier(download)] = DownloadDestination(
                temporary: temporary,
                target: target,
                folderAccess: nil,
                filename: nil
            )
            completionHandler(temporary)
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard let file = destinations.removeValue(forKey: ObjectIdentifier(download)) else { return }
        defer { file.folderAccess?.release() }
        do {
            if let token = file.folderAccess, let filename = file.filename {
                try BatchExportFiles.moveWithoutReplacing(from: file.temporary, named: filename, into: token.folderURL)
            } else if let target = file.target {
                if FileManager.default.fileExists(atPath: target.path) {
                    _ = try FileManager.default.replaceItemAt(target, withItemAt: file.temporary)
                } else {
                    try FileManager.default.moveItem(at: file.temporary, to: target)
                }
            }
        } catch {
            try? FileManager.default.removeItem(at: file.temporary)
            message("保存失败", "请检查目标文件夹的权限和可用空间，然后重新导出。")
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if let file = destinations.removeValue(forKey: ObjectIdentifier(download)) {
            defer { file.folderAccess?.release() }
            try? FileManager.default.removeItem(at: file.temporary)
            message("下载中断", "请检查磁盘空间，然后重新导出。")
        }
    }
}
