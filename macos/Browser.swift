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
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.frameInfo.securityOrigin.host == "app",
              message.frameInfo.securityOrigin.protocol == "studio", let owner else {
            replyHandler(nil, "无效的本地操作请求。")
            return
        }
        switch message.name {
        case "exportLocation":
            guard let handler = owner.handleExportLocation,
                  let body = message.body as? [String: Any],
                  let action = body["action"] as? String else {
                replyHandler(nil, "无法读取导出位置请求。")
                return
            }
            Task {
                do { replyHandler(try await handler(action), nil) }
                catch { replyHandler(nil, error.localizedDescription) }
            }
        case "singleExport":
            guard let save = owner.saveSingle,
                  let body = message.body as? [String: Any],
                  let data = try? JSONSerialization.data(withJSONObject: body),
                  let item = try? JSONDecoder().decode(BatchExportFiles.Item.self, from: data) else {
                replyHandler(nil, "无法读取当前书籍的版本。")
                return
            }
            Task {
                do { replyHandler(try await save(item), nil) }
                catch { replyHandler(nil, error.localizedDescription) }
            }
        case "batchExport":
            guard let save = owner.saveBatch else {
                replyHandler(nil, "批量导出服务不可用。")
                return
            }
            let rawItems: Any
            let mode: String
            if let dict = message.body as? [String: Any], let list = dict["items"] {
                rawItems = list
                mode = (dict["mode"] as? String) ?? "default"
            } else {
                rawItems = message.body
                mode = "default"
            }
            guard let batch = rawItems as? [[String: Any]],
                  let data = try? JSONSerialization.data(withJSONObject: batch),
                  let items = try? JSONDecoder().decode([BatchExportFiles.Item].self, from: data) else {
                replyHandler(nil, "无法读取所选书籍的版本。")
                return
            }
            Task {
                do { replyHandler(try await save(items, mode), nil) }
                catch { replyHandler(nil, error.localizedDescription) }
            }
        default:
            replyHandler(nil, "不支持的本地操作。")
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

@MainActor final class Browser: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
    let view: WKWebView
    let engine = Service()
    var receive: ((Data) -> Void)?
    var saveBatch: (([BatchExportFiles.Item], String) async throws -> [String: Any])?
    var saveSingle: ((BatchExportFiles.Item) async throws -> [String: Any])?
    var handleExportLocation: ((String) async throws -> [String: Any])?
    private(set) var workingDirectory: URL?
    private let bootstrap = URL(string: "studio://app/")!
    private var destinations = [ObjectIdentifier: (temporary: URL, target: URL)]()
    private(set) var loaded = false
    var downloading: Bool { !destinations.isEmpty }

    override init() {
        let configuration = WKWebViewConfiguration()
        let bridge = Bridge()
        configuration.userContentController.add(bridge, name: "studio")
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "batchExport")
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "singleExport")
        configuration.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "exportLocation")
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

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                  suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        guard let window = view.window, (response as? HTTPURLResponse)?.statusCode ?? 200 == 200 else {
            completionHandler(nil)
            message("无法下载文件", "请重新生成后再试。")
            return
        }
        let panel = NSSavePanel()
        if let workingDirectory { panel.directoryURL = workingDirectory }
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for: window) { [self] result in
            guard result == .OK, let target = panel.url else { completionHandler(nil); return }
            workingDirectory = target.deletingLastPathComponent()
            let temporary = target.deletingLastPathComponent().appendingPathComponent(".\(UUID()).download")
            destinations[ObjectIdentifier(download)] = (temporary, target)
            completionHandler(temporary)
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        guard let file = destinations.removeValue(forKey: ObjectIdentifier(download)) else { return }
        do {
            if FileManager.default.fileExists(atPath: file.target.path) {
                _ = try FileManager.default.replaceItemAt(file.target, withItemAt: file.temporary)
            } else {
                try FileManager.default.moveItem(at: file.temporary, to: file.target)
            }
        } catch {
            try? FileManager.default.removeItem(at: file.temporary)
            message("保存失败", "请检查目标文件夹的权限和可用空间，然后重新导出。")
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        if let file = destinations.removeValue(forKey: ObjectIdentifier(download)) {
            try? FileManager.default.removeItem(at: file.temporary)
            message("下载中断", "请检查磁盘空间，然后重新导出。")
        }
    }
}
