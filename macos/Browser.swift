import AppKit
import WebKit

final class Browser: NSObject, WKUIDelegate, WKNavigationDelegate, WKDownloadDelegate {
    let view: WKWebView
    private var origin: URL?
    private var bootstrap: URL?
    private var destinations = [ObjectIdentifier: (temporary: URL, target: URL)]()
    private(set) var loaded = false
    var downloading: Bool { !destinations.isEmpty }

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        view = WKWebView(frame: .zero, configuration: configuration)
        super.init()
        view.uiDelegate = self
        view.navigationDelegate = self
        view.allowsBackForwardNavigationGestures = false
    }

    func connect(_ runtime: Service.Runtime) {
        origin = runtime.url
        var url = URLComponents(url: runtime.url, resolvingAgainstBaseURL: false)!
        url.path = "/"
        url.queryItems = [URLQueryItem(name: "key", value: runtime.key)]
        bootstrap = url.url
        view.load(URLRequest(url: bootstrap!))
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
        guard let origin, let url = action.request.url else { decisionHandler(.cancel); return }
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
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.beginSheetModal(for: window) { completionHandler($0 == .OK ? panel.urls : nil) }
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
        panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for: window) { [self] result in
            guard result == .OK, let target = panel.url else { completionHandler(nil); return }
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
