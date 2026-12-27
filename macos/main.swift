import AppKit
import WebKit

func message(_ title: String, _ text: String) {
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = text
    alert.runModal()
}

@MainActor final class Application: NSObject, NSApplicationDelegate {
    private let browser = Browser()
    private let updates = Updates()
    private let service = Service()
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1220, height: 810),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
    private var exiting = false
    private var failed = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        makeMenu()
        window.isReleasedWhenClosed = false
        window.title = "合页 · Novel Studio"
        window.minSize = NSSize(width: 660, height: 500)
        if let screen = window.screen {
            window.setFrame(window.constrainFrameRect(window.frame, to: screen), display: false)
        }
        window.center()
        window.setFrameAutosaveName("Studio")
        window.contentView = browser.view
        showWindow()
        service.onReady = browser.connect
        service.onFailure = { [weak self] reason in self?.failure(reason) }
        service.onStopped = { NSApp.reply(toApplicationShouldTerminate: true) }
        do { try service.start() } catch { failure("请重新安装完整的应用程序。") }
    }

    private func failure(_ reason: String) {
        failed = true
        showWindow()
        message("本地服务不可用", reason + " 请复制尚未保存的文字，再退出并重新打开应用。")
    }

    @objc private func showWindow() { window.makeKeyAndOrderFront(nil) }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if failed { return .terminateNow }
        guard !exiting else { return .terminateLater }
        exiting = true
        Task {
            if browser.loaded {
                do {
                    let ready = try await browser.view.callAsyncJavaScript("""
                        if (actionBusy || composing || transfer || $('modal').open) return "busy";
                        document.body.inert = true;
                        try {
                            await save();
                            if (dirty || draft || writing) return "busy";
                            return planDraft ? "plan" : "ready";
                        } catch (e) { error(e); return "failed"; }
                        """, arguments: [:], in: nil, contentWorld: .page)
                    guard let state = ready as? String, state == "ready" || state == "plan",
                          !browser.downloading, window.attachedSheet == nil else {
                        cancelTermination()
                        return
                    }
                    if state == "plan" {
                        let alert = NSAlert()
                        alert.messageText = "采集记录中有尚未校对的分章修改"
                        alert.informativeText = "返回采集记录重新校对，可保留这些修改。"
                        alert.addButton(withTitle: "返回编辑")
                        alert.addButton(withTitle: "放弃分章修改并退出")
                        if alert.runModal() != .alertSecondButtonReturn {
                            cancelTermination(explain: false)
                            return
                        }
                    }
                } catch { cancelTermination(); return }
            }
            service.stop()
        }
        return .terminateLater
    }

    private func cancelTermination(explain: Bool = true) {
        exiting = false
        browser.view.evaluateJavaScript("document.body.inert = false")
        NSApp.reply(toApplicationShouldTerminate: false)
        showWindow()
        if explain { message("暂时无法退出或重启", "请先完成下载、保存草稿并关闭对话框，再重试。") }
    }

    private func makeMenu() {
        let menu = NSMenu()
        func submenu(_ name: String) -> NSMenu {
            let child = NSMenu(title: name)
            menu.addItem(withTitle: name, action: nil, keyEquivalent: "").submenu = child
            return child
        }
        let app = submenu("Novel Studio")
        app.addItem(withTitle: "关于 Novel Studio", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        app.addItem(withTitle: "检查更新…", action: #selector(Updates.check(_:)), keyEquivalent: "").target = updates
        app.addItem(.separator())
        app.addItem(withTitle: "隐藏 Novel Studio", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "退出 Novel Studio", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = submenu("编辑")
        for (title, key, selector) in [("撤销", "z", "undo:"), ("重做", "Z", "redo:"), ("剪切", "x", "cut:"),
                                       ("拷贝", "c", "copy:"), ("粘贴", "v", "paste:"), ("全选", "a", "selectAll:")] {
            edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key)
        }
        let windows = submenu("窗口")
        windows.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windows.addItem(withTitle: "显示合页", action: #selector(showWindow), keyEquivalent: "1").target = self
        NSApp.windowsMenu = windows
        NSApp.mainMenu = menu
    }
}

@main enum Main {
    @MainActor static func main() {
        let application = NSApplication.shared
        let delegate = Application()
        application.delegate = delegate
        application.setActivationPolicy(.regular)
        withExtendedLifetime(delegate) { application.run() }
    }
}
