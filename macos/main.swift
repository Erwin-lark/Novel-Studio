import AppKit
import WebKit

func message(_ title: String, _ text: String) {
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = text
    alert.runModal()
}

@MainActor final class Application: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let studio = Studio()
    private var browser: Browser { studio.browser }
    private let updates = Updates()
    private var service: Service { browser.engine }
    private let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1220, height: 810),
                                  styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                  backing: .buffered, defer: false)
    private var exiting = false
    private var failed = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        makeMenu()
        window.isReleasedWhenClosed = false
        window.title = "合页 · \(Release.appName)"
        window.minSize = NSSize(width: 600, height: 490)
        window.collectionBehavior = [.fullScreenPrimary]
        window.delegate = self
        studio.install(in: window)
        window.setContentSize(NSSize(width: 1220, height: 770))
        if let screen = window.screen {
            window.setFrame(window.constrainFrameRect(window.frame, to: screen), display: false)
        }
        window.center()
        window.setFrameAutosaveName("Studio")
        showWindow()
        studio.restoreSidebar()
        service.onReady = { [weak self] in
            self?.failed = false
            self?.browser.connect()
        }
        service.onDuplicate = { [weak self] in
            self?.failed = true
            NSApp.terminate(nil)
        }
        service.onFailure = { [weak self] reason in self?.failure(reason) }
        service.onStopped = { NSApp.reply(toApplicationShouldTerminate: true) }
        startEngine()
    }

    private func startEngine() {
        do { try service.start() } catch { failure("无法打开内置引擎。请检查应用是否完整。") }
    }

    private func failure(_ reason: String) {
        failed = true
        guard window.attachedSheet == nil else { return }
        showWindow()
        let alert = NSAlert()
        alert.messageText = "需要重新连接制书引擎"
        alert.informativeText = reason
        alert.addButton(withTitle: "重试")
        let editing = browser.loaded
        alert.addButton(withTitle: editing ? "返回书稿" : "退出")
        if editing { alert.addButton(withTitle: "放弃未保存修改并退出").hasDestructiveAction = true }
        alert.beginSheetModal(for: window) { [weak self] result in
            guard let self else { return }
            if result == .alertFirstButtonReturn { self.startEngine() }
            else if !editing || result == .alertThirdButtonReturn {
                self.discardOnExit = true
                NSApp.terminate(nil)
            }
        }
    }

    @objc private func showWindow() { window.makeKeyAndOrderFront(nil) }

    func applicationDidBecomeActive(_ notification: Notification) {
        if !window.isVisible { showWindow() }
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        studio.open(urls)
        if window.contentViewController != nil { showWindow() }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if !browser.loaded { return true }
        if failed { failure("请先重新连接，保存未完成的书稿。"); return false }
        guard !studio.busy, !exiting else { NSSound.beep(); return false }
        Task {
            do {
                try await browser.send("save")
                if !studio.busy && !exiting { sender.close() }
            } catch { message("暂时无法关闭窗口", error.localizedDescription) }
        }
        return false
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return true
    }

    private var discardOnExit = false
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        studio.rememberSidebar()
        if failed {
            guard browser.loaded && !discardOnExit else { return .terminateNow }
            failure("请先重新连接，保存未完成的书稿。")
            return .terminateCancel
        }
        guard !exiting else { return .terminateLater }
        if studio.busy {
            message("操作进行中", "请等待当前操作完成后再退出或重启。")
            return .terminateCancel
        }
        exiting = true
        studio.terminating = true
        Task {
            if browser.loaded {
                do {
                    let ready = try await browser.view.callAsyncJavaScript("""
                        if (actionBusy || composing || macStudio.composing || transfer || $('modal').open) return "busy";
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
        studio.terminating = false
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
        let app = submenu(Release.appName)
        app.addItem(withTitle: "关于 \(Release.appName)", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        studio.add("settings", to: app, key: ",")
        app.addItem(withTitle: Updates.menuTitle, action: #selector(Updates.check(_:)), keyEquivalent: "").target = updates
        app.addItem(.separator())
        app.addItem(withTitle: "隐藏 \(Release.appName)", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        app.addItem(withTitle: "退出 \(Release.appName)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let file = submenu("文件")
        studio.add("import", to: file, key: "o")
        studio.add("open", to: file)
        studio.add("home", to: file, key: "l")
        file.addItem(.separator())
        for name in ["bind", "transfer", "web", "jobs", "add", "history"] { studio.add(name, to: file) }
        file.addItem(.separator())
        studio.add("save", to: file, key: "s")
        studio.add("review", to: file, key: "e", modifiers: [.command, .shift])
        file.addItem(.separator())
        studio.add("remove", to: file, key: "\u{8}")
        studio.add("restore", to: file)
        file.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = submenu("编辑")
        studio.add("undo", to: edit, key: "z")
        studio.add("redo", to: edit, key: "z", modifiers: [.command, .shift])
        edit.addItem(.separator())
        for (title, key, selector) in [("剪切", "x", "cut:"),
                                       ("拷贝", "c", "copy:"), ("粘贴", "v", "paste:"), ("全选", "a", "selectAll:")] {
            edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key)
        }
        studio.add("find", to: edit, key: "f")
        edit.addItem(.separator())
        studio.add("rename", to: edit)
        studio.add("structure", to: edit)
        studio.add("cleanup", to: edit)
        let display = submenu("显示")
        studio.add("sidebar", to: display, key: "s", modifiers: [.command, .control])
        studio.add("preview", to: display, key: "p", modifiers: [.command, .shift])
        for name in ["style", "info", "agent"] { studio.add(name, to: display) }
        display.addItem(.separator())
        studio.add("prev", to: display, key: "[")
        studio.add("next", to: display, key: "]")
        display.addItem(withTitle: "进入全屏幕", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
            .keyEquivalentModifierMask = [.control, .command]
        let windows = submenu("窗口")
        windows.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "缩放", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windows.addItem(withTitle: "显示合页", action: #selector(showWindow), keyEquivalent: "1").target = self
        NSApp.windowsMenu = windows
        studio.add("help", to: submenu("帮助"))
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
