import AppKit
import WebKit

private final class Bridge: NSObject, WKScriptMessageHandler {
    weak var owner: Browser?
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let owner, let origin = owner.runtime?.url,
              message.frameInfo.securityOrigin.host == origin.host,
              message.frameInfo.securityOrigin.protocol == origin.scheme,
              message.frameInfo.securityOrigin.port == origin.port,
              let json = message.body as? String else { return }
        owner.receive?(Data(json.utf8))
    }
}

final class Browser: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
    let view: WKWebView
    fileprivate var runtime: Service.Runtime?
    var receive: ((Data) -> Void)?
    private let session = URLSession(configuration: .ephemeral)
    private(set) var workingDirectory: URL?
    private var bootstrap: URL?
    private var destinations = [ObjectIdentifier: (temporary: URL, target: URL)]()
    private(set) var loaded = false
    var downloading: Bool { !destinations.isEmpty }

    override init() {
        let configuration = WKWebViewConfiguration()
        let bridge = Bridge()
        configuration.userContentController.add(bridge, name: "studio")
        configuration.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        bridge.owner = self
        view.uiDelegate = self
        view.navigationDelegate = self
        view.allowsBackForwardNavigationGestures = false
    }

    func connect(_ runtime: Service.Runtime) {
        self.runtime = runtime
        var url = URLComponents(url: runtime.url, resolvingAgainstBaseURL: false)!
        url.path = "/"
        url.queryItems = [URLQueryItem(name: "key", value: runtime.key)]
        bootstrap = url.url
        view.load(URLRequest(url: bootstrap!))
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
        guard let runtime, UUID(uuidString: book.id) != nil else { return nil }
        let url = runtime.url.appendingPathComponent("api/projects/\(book.id)/cover")
        var request = URLRequest(url: url)
        request.setValue("epub_studio=" + runtime.key, forHTTPHeaderField: "Cookie")
        guard let (data, response) = try? await session.data(for: request), !Task.isCancelled,
              (response as? HTTPURLResponse)?.statusCode == 200,
              let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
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
        guard let runtime, file.isFileURL, ["txt", "epub", "epubstudio"].contains(ext),
              try file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
            throw StudioError(reason: "请选择 TXT、EPUB 或 .epubstudio 项目备份。")
        }
        var url = URLComponents(url: runtime.url, resolvingAgainstBaseURL: false)!
        url.path = ext == "epubstudio" ? "/api/restore" : "/api/import"
        url.queryItems = [URLQueryItem(name: "name", value: file.lastPathComponent)]
        url.percentEncodedQuery = url.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        var request = URLRequest(url: url.url!, timeoutInterval: 180)
        request.httpMethod = "POST"
        request.setValue("epub_studio=" + runtime.key, forHTTPHeaderField: "Cookie")
        request.setValue("1", forHTTPHeaderField: "X-Studio-Request")
        let (data, response) = try await session.upload(for: request, fromFile: file)
        struct Result: Decodable {
            let id: String?
            let error: String?
        }
        let result = try JSONDecoder().decode(Result.self, from: data)
        guard (response as? HTTPURLResponse)?.statusCode == 200, let id = result.id else {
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
        if alert.runModal() == .alertFirstButtonReturn, let bootstrap {
            view.load(URLRequest(url: bootstrap))
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let origin = runtime?.url, let url = action.request.url else { decisionHandler(.cancel); return }
        let local = url.scheme == origin.scheme && url.host == origin.host && url.port == origin.port
        let blob = url.absoluteString.hasPrefix("blob:" + origin.absoluteString + "/")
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
