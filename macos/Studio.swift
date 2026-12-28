import AppKit
import UniformTypeIdentifiers

// AppKit's default validation skips items with a custom view.
@MainActor private final class ToolbarButtonItem: NSToolbarItem {
    override func validate() {
        if let validator = target as? NSToolbarItemValidation {
            isEnabled = validator.validateToolbarItem(self)
        }
    }
}

// Only presentation state crosses the bridge. The editor owns the revision,
// selection and undo stack used by both the menu and the toolbar.
private struct Snapshot: Decodable {
    let id, current, title, mode: String
    let preview, modal, composing, dirty, saving, undo, redo, typing, prev, next: Bool
    let tree: [Chapter]?
    let books: [Book]?
    let createdBook: String?
}

@MainActor final class Studio: NSSplitViewController, NSMenuItemValidation, NSToolbarDelegate, NSToolbarItemValidation {
    let browser = Browser()
    let exportLocation = ExportLocation()
    private let sidebar = Sidebar()
    private let library = Library()
    private let bar = NSToolbar(identifier: "Studio")
    private let left: NSSplitViewItem
    private var state: Snapshot?
    private var pendingFiles = [URL]()
    private var working = false
    private var editor: Bool { state?.id.isEmpty == false }
    private var compact = false
    private var condensedBar = false
    private var switching = false
    var busy: Bool { working || browser.downloading || !pendingFiles.isEmpty }
    var terminating = false
    private var preferredSidebar: Bool {
        get { !UserDefaults.standard.bool(forKey: "hideSidebar") }
        set { UserDefaults.standard.set(!newValue, forKey: "hideSidebar") }
    }

    init() {
        left = NSSplitViewItem(sidebarWithViewController: sidebar)
        super.init(nibName: nil, bundle: nil)
    }
    required init?(coder: NSCoder) { fatalError() }

    func install(in window: NSWindow) {
        left.minimumThickness = 210
        left.maximumThickness = 390
        left.preferredThicknessFraction = 0.215
        left.canCollapse = true
        left.allowsFullHeightLayout = true
        left.automaticMaximumThickness = 320
        let main = NSViewController()
        main.view = NSView()
        browser.view.fill(main.view)
        browser.saveBatch = { [weak self] items, mode in
            guard let self else { throw Browser.StudioError(reason: "窗口已关闭。") }
            return try await self.saveBatch(items, mode: mode)
        }
        browser.saveSingle = { [weak self] item in
            guard let self else { throw Browser.StudioError(reason: "窗口已关闭。") }
            return try await self.saveSingle(item)
        }
        browser.handleExportLocation = { [weak self] action in
            guard let self else { throw Browser.StudioError(reason: "窗口已关闭。") }
            return try await self.handleExportLocation(action)
        }
        library.browser = browser
        library.view.fill(main.view)
        splitView.isVertical = true
        addSplitViewItem(left)
        addSplitViewItem(.init(viewController: main))
        window.contentViewController = self
        bar.delegate = self
        bar.displayMode = .iconAndLabel
        window.toolbarStyle = .expanded
        window.toolbar = bar
        left.isCollapsed = !preferredSidebar
        sidebar.command = { [weak self] in self?.performCommand($0) }
        sidebar.select = { [weak self] id in
            guard let self else { return }
            if self.editor { self.run("chapter", id) }
            else { self.run(id) }
        }
        sidebar.filter = { [weak self] query in
            guard let self else { return }
            self.library.search = query
            self.library.refresh()
            self.updateTitle()
        }
        sidebar.focusResults = { [weak self] in
            guard let self, self.library.count > 0 else { return }
            self.view.window?.makeFirstResponder(self.library.table)
            self.library.table.selectRowIndexes([0], byExtendingSelection: false)
        }
        sidebar.move = { [weak self] id, parent, index in
            self?.run("moveNode", ["id": id, "parent_id": parent, "index": index] as [String: Any])
        }
        sidebar.rename = { [weak self] in self?.performCommand("rename") }
        library.table.target = self
        library.table.doubleAction = #selector(doubleClick)
        library.onSelection = { [weak self] in self?.updateTitle() }
        library.onFiles = { [weak self] files in self?.open(files) }
        browser.receive = { [weak self] in self?.receive($0) }
        configureControls()
    }

    // A sidebar item can shrink to minimumThickness while the window is being
    // restored. Apply its saved width after AppKit has laid out the real frame.
    func restoreSidebar() {
        let width = UserDefaults.standard.double(forKey: "sidebarWidth")
        guard width > 0, !compact, !left.isCollapsed else { return }
        splitView.setPosition(width, ofDividerAt: 0)
    }

    func rememberSidebar() {
        guard !compact, !left.isCollapsed, let pane = splitView.arrangedSubviews.first else { return }
        // AppKit can inset the sidebar content. Save the divider in the coordinates setPosition uses.
        UserDefaults.standard.set(pane.frame.maxX, forKey: "sidebarWidth")
    }

    override func viewDidLayout() {
        super.viewDidLayout()
        guard !switching, view.window != nil, view.bounds.width > 0 else { return }
        let condensed = view.bounds.width < 1010
        if condensedBar != condensed {
            condensedBar = condensed
            configureControls()
        }
        let narrow = view.bounds.width < 800
        if narrow != compact {
            if narrow && state != nil { rememberSidebar() }
            compact = narrow
            switching = true
            left.isCollapsed = narrow || !preferredSidebar
            if !narrow { restoreSidebar() }
            switching = false
        }
    }

    private func receive(_ data: Data) {
        struct Trash: Decodable { let trash: [Book] }
        let decoder = JSONDecoder()
        if let change = try? decoder.decode(Trash.self, from: data) {
            library.trash = true
            library.refresh(removed: change.trash)
            sidebar.display(tree: nil, editing: false, current: "trash", newBook: false)
            configureControls()
            return
        }
        guard let next = try? decoder.decode(Snapshot.self, from: data) else { return }
        let old = state
        state = next
        let changedBook = old?.id != next.id
        let showLibrary = !editor && !next.modal
        let visibilityChanged = library.view.isHidden == showLibrary
        library.view.isHidden = !showLibrary
        if let books = next.books {
            library.importing(false)
            if changedBook { library.trash = false }
            if next.createdBook != nil { sidebar.clearSearch() }
            let selection = next.createdBook.map { [$0] } ?? old.flatMap { changedBook ? [$0.id] : nil }
            library.refresh(active: books, select: selection)
        }
        if next.title != old?.title { sidebar.showTitle(next.title) }
        sidebar.display(tree: next.tree, editing: editor,
                        current: editor ? next.current : (library.trash ? "trash" : "home"), newBook: changedBook)
        if changedBook { configureControls() }
        if visibilityChanged || old == nil { view.window?.makeFirstResponder(showLibrary ? library.table : browser.view) }
        if next.modal != old?.modal || next.composing != old?.composing { updateAvailability() }
        updateTitle()
        drainFiles()
    }

    private func updateTitle() {
        guard let window = view.window else { return }
        window.title = editor ? state!.title : (library.trash ? "最近删除" : "我的书架")
        if editor {
            window.subtitle = state!.saving ? "保存中…" : (state!.dirty ? "待保存" : "已保存")
        } else {
            let selected = library.table.numberOfSelectedRows
            window.subtitle = selected > 0 ? "已选 \(selected) 本，共 \(library.count) 本" : "\(library.count) 本书"
        }
        window.isDocumentEdited = editor && state!.dirty
        bar.validateVisibleItems()
    }

    private func updateAvailability() {
        let enabled = state != nil && state?.modal == false && !working && !terminating
        sidebar.commandsEnabled = enabled
        sidebar.outline.isEnabled = enabled
        sidebar.search.isEnabled = enabled
        library.acceptsFiles = enabled
        bar.validateVisibleItems()
    }

    private func run(_ action: String, _ value: Any = "") {
        guard !working, !terminating, state != nil else { sidebar.sync(); return }
        working = true
        updateAvailability()
        Task {
            defer {
                working = false
                sidebar.sync()
                updateAvailability()
                drainFiles()
            }
            do {
                try await browser.send(action, value)
                if action == "home" && library.trash {
                    library.trash = false
                    library.refresh()
                    sidebar.display(tree: nil, editing: false, current: "home", newBook: false)
                    configureControls()
                }
                if action == "trash" || action == "home" {
                    if action == "trash" { sidebar.clearSearch() }
                    view.window?.makeFirstResponder(library.table)
                }
            } catch { message("操作未完成", error.localizedDescription) }
        }
    }

    func open(_ files: [URL]) {
        pendingFiles.append(contentsOf: files)
        drainFiles()
    }

    private func drainFiles() {
        guard !pendingFiles.isEmpty, !working, !terminating, let state, !state.modal, !state.composing else { return }
        let files = pendingFiles
        pendingFiles.removeAll()
        working = true
        updateAvailability()
        Task {
            defer {
                working = false
                library.importing(false)
                updateAvailability()
                drainFiles()
            }
            do {
                // Leaving the current book saves its draft before any imports start.
                try await browser.send("home")
                library.trash = false
                sidebar.clearSearch()
                library.importing(true)
                configureControls()
                var imported = [String]()
                var failures = [String]()
                for file in files {
                    view.window?.subtitle = "正在导入 \(file.lastPathComponent)…"
                    do { imported.append(try await browser.importFile(file)) }
                    catch { failures.append(file.lastPathComponent + " · " + error.localizedDescription) }
                }
                try await browser.send("home")
                library.refresh(select: imported)
                if !failures.isEmpty { message("部分文件无法导入", failures.joined(separator: "\n")) }
                if files.count == 1, let id = imported.first { try await browser.send("open", id) }
            } catch { message("导入未完成", error.localizedDescription) }
        }
    }

    private func browse() {
        guard let window = view.window else { return }
        let panel = NSOpenPanel()
        if let folder = browser.workingDirectory { panel.directoryURL = folder }
        panel.allowedContentTypes = ["txt", "epub", "epubstudio"].compactMap { UTType(filenameExtension: $0) }
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = true
        panel.prompt = "导入"
        panel.beginSheetModal(for: window) { [weak self] result in
            if result == .OK { self?.open(panel.urls) }
        }
    }

    private func remove() {
        let ids = library.selection
        guard !ids.isEmpty else { return }
        let alert = NSAlert()
        alert.messageText = "将所选 \(ids.count) 本书移入最近删除？"
        alert.informativeText = "可以从侧栏恢复这些项目。"
        alert.addButton(withTitle: "移入最近删除").hasDestructiveAction = true
        alert.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
        if alert.runModal() == .alertFirstButtonReturn { run("remove", ids) }
    }

    @objc private func doubleClick() { performCommand(library.trash ? "restore" : "open") }

    private func openAgent() {
        if editor {
            view.window?.makeFirstResponder(browser.view)
            run("agent")
            return
        }
        let targets = library.agentTargets
        if library.selection.count == 1 {
            run("openAgent", targets[0].id)
            return
        }
        let alert = NSAlert()
        alert.messageText = "选择一本书使用 Agent"
        if targets.isEmpty {
            alert.informativeText = library.search.isEmpty ? "先导入一本书，再选择要整理的章节。" : "没有匹配的书。请清空搜索或导入书籍。"
            alert.addButton(withTitle: "导入书籍…")
            alert.addButton(withTitle: "返回书架").keyEquivalent = "\u{1b}"
            if alert.runModal() == .alertFirstButtonReturn { browse() }
            return
        }
        alert.informativeText = "对话只作用于以下选中的一本书。核对建议后，再决定应用哪些修改。"
        let picker = NSPopUpButton(frame: NSRect(x: 0, y: 0, width: 280, height: 28))
        picker.setAccessibilityLabel("目标书籍")
        for (index, book) in targets.enumerated() {
            let author = book.author.isEmpty ? "未填写作者" : book.author
            picker.addItem(withTitle: "\(index + 1). \(book.title) · \(author) · \(book.chapters) 章")
        }
        alert.accessoryView = picker
        alert.addButton(withTitle: "开始对话")
        alert.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
        if alert.runModal() == .alertFirstButtonReturn, targets.indices.contains(picker.indexOfSelectedItem) {
            run("openAgent", targets[picker.indexOfSelectedItem].id)
        }
    }

    private func performCommand(_ name: String) {
        guard enabled(name) else { return }
        switch name {
        case "sidebar":
            rememberSidebar()
            left.isCollapsed.toggle()
            if !compact { preferredSidebar = !left.isCollapsed }
            restoreSidebar()
        case "find":
            if left.isCollapsed {
                left.isCollapsed = false
                restoreSidebar()
            }
            view.window?.makeFirstResponder(sidebar.search)
            sidebar.search.selectText(nil)
        case "import": browse()
        case "agent": openAgent()
        case "bind": run("bind", library.selection)
        case "selectAll": library.selectVisibleResults()
        case "clearSelection": library.clearSelectionNow()
        case "batchExport": run(name, library.selection)
        case "open": run("open", library.selection[0])
        case "restore": run("restore", library.selection)
        case "remove": remove()
        case "preview": run(state?.preview == true ? "editMode" : "preview")
        case "undo", "redo":
            if let text = NSApp.keyWindow?.firstResponder as? NSTextView {
                if name == "undo" { text.undoManager?.undo() } else { text.undoManager?.redo() }
            } else { run(name) }
        default: run(name)
        }
    }

    private func handleExportLocation(_ action: String) async throws -> [String: Any] {
        switch action {
        case "status":
            return exportLocation.status().dictionary()
        case "clear":
            return exportLocation.clear().dictionary()
        case "choose":
            guard let window = view.window, !terminating else {
                throw Browser.StudioError(reason: "当前无法打开文件夹选择器。")
            }
            let wasWorking = working
            working = true
            updateAvailability()
            defer {
                working = wasWorking
                updateAvailability()
            }
            let panel = NSOpenPanel()
            panel.title = "选择默认导出位置"
            panel.message = "选择后将验证该文件夹的读写权限，仅限所选目录。导出 EPUB 时优先保存到此处。"
            panel.prompt = "选择并授权"
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.canCreateDirectories = true
            panel.allowsMultipleSelection = false
            panel.directoryURL = exportLocation.currentDirectory() ?? browser.workingDirectory
            guard await panel.beginSheetModal(for: window) == .OK, let folder = panel.url else {
                return ["cancelled": true, "state": exportLocation.status().dictionary()]
            }
            do {
                let state = try exportLocation.save(folder: folder)
                return ["cancelled": false, "state": state.dictionary()]
            } catch {
                return ["cancelled": false, "error": error.localizedDescription,
                        "state": exportLocation.status().dictionary()]
            }
        default:
            throw Browser.StudioError(reason: "不支持的导出位置操作。")
        }
    }

    private func saveSingle(_ item: BatchExportFiles.Item) async throws -> [String: Any] {
        guard view.window != nil, !terminating, UUID(uuidString: item.id) != nil else {
            throw Browser.StudioError(reason: "当前无法导出，请重试。")
        }
        let wasWorking = working
        working = true
        updateAvailability()
        defer {
            working = wasWorking
            updateAvailability()
        }
        do {
            return try await exportLocation.withAuthorizedFolder { folder in
                let exported = try await browser.engine.request("/api/projects/\(item.id)/export",
                    method: "POST", data: item.exportBody())
                guard exported.header.status == 200, let raw = exported.header.name else {
                    let info = (try? JSONSerialization.jsonObject(with: exported.data)) as? [String: Any]
                    let reason = info?["error"] as? String ?? "导出接口未返回 EPUB。"
                    return ["status": "error", "error": reason]
                }
                let safe = BatchExportFiles.safeName(raw, id: item.id)
                do {
                    let name = try BatchExportFiles.writeWithoutReplacing(exported.data, named: safe, into: folder)
                    return ["status": "saved", "name": name, "folderName": folder.lastPathComponent]
                } catch {
                    return ["status": "write_error", "error": BatchExportFiles.writeError(error),
                            "folder": exportLocation.status().dictionary()]
                }
            }
        } catch ExportLocation.LocationError.unset {
            return ["status": "unset"]
        } catch ExportLocation.LocationError.invalid(let reason) {
            return ["status": "folder_invalid", "error": reason, "folder": exportLocation.status().dictionary()]
        }
    }

    private func saveBatch(_ items: [BatchExportFiles.Item], mode: String) async throws -> [String: Any] {
        let ids = Set(items.map(\.id))
        guard let window = view.window, !editor, !library.trash, !terminating,
              !items.isEmpty, ids.count == items.count, ids.isSubset(of: library.selection),
              ids.allSatisfy({ UUID(uuidString: $0) != nil }) else {
            throw Browser.StudioError(reason: "书架选择已变化，请重新选书。")
        }
        let wasWorking = working
        working = true
        updateAvailability()
        defer {
            working = wasWorking
            updateAvailability()
        }
        if mode != "choose" {
            do {
                return try await exportLocation.withAuthorizedFolder { folder in
                    let results = await writeBatch(items, to: folder)
                    return ["status": "done", "folderName": folder.lastPathComponent,
                            "results": results, "folder": exportLocation.status().dictionary()]
                }
            } catch ExportLocation.LocationError.unset {
                // No default folder configured; keep the original NSOpenPanel flow.
            } catch ExportLocation.LocationError.invalid(let reason) {
                return ["status": "folder_invalid", "error": reason,
                        "folder": exportLocation.status().dictionary()]
            }
        }
        let panel = NSOpenPanel()
        panel.title = "选择 EPUB 保存文件夹"
        panel.prompt = "选择文件夹"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.allowsMultipleSelection = false
        panel.directoryURL = exportLocation.currentDirectory() ?? browser.workingDirectory
        guard await panel.beginSheetModal(for: window) == .OK, let folder = panel.url else {
            return ["status": "cancelled"]
        }
        let results = await writeBatch(items, to: folder)
        return ["status": "done", "folderName": folder.lastPathComponent, "results": results]
    }

    private func writeBatch(_ items: [BatchExportFiles.Item], to folder: URL) async -> [[String: String]] {
        var results = [[String: String]]()
        for (index, item) in items.enumerated() {
            _ = try? await browser.view.evaluateJavaScript("macStudio.progress(\(index), \(items.count))")
            do {
                let exported = try await browser.engine.request("/api/projects/\(item.id)/export",
                    method: "POST", data: item.exportBody())
                guard exported.header.status == 200, let raw = exported.header.name else {
                    let info = (try? JSONSerialization.jsonObject(with: exported.data)) as? [String: Any]
                    throw Browser.StudioError(reason: info?["error"] as? String ?? "导出接口未返回 EPUB。")
                }
                let safe = BatchExportFiles.safeName(raw, id: item.id)
                do {
                    let name = try BatchExportFiles.writeWithoutReplacing(exported.data, named: safe, into: folder)
                    results.append(["id": item.id, "name": name])
                } catch {
                    results.append(["id": item.id, "error": BatchExportFiles.writeError(error), "kind": "write"])
                }
            } catch {
                results.append(["id": item.id, "error": error.localizedDescription, "kind": "book"])
            }
        }
        return results
    }

    private func enabled(_ name: String) -> Bool {
        if name == "undo" || name == "redo", let text = NSApp.keyWindow?.firstResponder as? NSTextView {
            if text.hasMarkedText() { return false }
            return name == "undo" ? text.undoManager?.canUndo == true : text.undoManager?.canRedo == true
        }
        guard let state, !working, !terminating, !state.composing, view.window?.attachedSheet == nil else { return false }
        guard NSApp.keyWindow === view.window else { return false }
        if name == "undo" || name == "redo" {
            return state.typing || (!state.modal && editor && (name == "undo" ? state.undo : state.redo))
        }
        guard !state.modal else { return false }
        switch name {
        case "agent": return editor || !library.trash
        case "open": return !editor && !library.trash && library.table.numberOfSelectedRows == 1
        case "remove": return !editor && !library.trash && library.table.numberOfSelectedRows > 0 &&
            !(view.window?.firstResponder is NSTextView)
        case "restore": return !editor && library.trash && library.table.numberOfSelectedRows > 0
        case "batchExport", "clearSelection": return !editor && !library.trash && library.table.numberOfSelectedRows > 0
        case "select", "selectAll": return !editor && !library.trash && library.count > 0
        case "home": return editor || library.trash
        case "bind", "trash", "web", "jobs", "transfer": return !editor && !library.trash
        case "sidebar", "find", "settings", "import", "help": return true
        case "next": return editor && state.next
        case "prev": return editor && state.prev
        case "rename", "structure", "preview": return editor && !state.current.isEmpty
        default: return editor
        }
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        let name = item.identifier!.rawValue
        if name == "preview" || ["style", "agent", "info"].contains(name) {
            item.state = isSelected(name) ? .on : .off
        }
        return enabled(name)
    }
    private func isSelected(_ name: String) -> Bool {
        editor && (name == "preview" ? state?.preview == true : state?.mode == name)
    }
    func validateToolbarItem(_ item: NSToolbarItem) -> Bool {
        let name = item.itemIdentifier.rawValue
        if ["style", "info", "agent", "preview"].contains(name), let (_, image) = commands[name] {
            let icon = symbol(image, item.label)
            item.image = isSelected(name) ? symbol(image + ".fill", item.label) ?? icon : icon
        }
        if name == "preview" {
            item.label = state?.preview == true ? "返回书稿" : "成书预览"
            item.toolTip = item.label
            item.view?.setAccessibilityLabel(item.label)
        }
        if name == "more" { return state?.modal == false && !working && !terminating }
        return enabled(name)
    }
    @objc private func menuAction(_ sender: NSMenuItem) { performCommand(sender.identifier!.rawValue) }
    @objc private func toolbarAction(_ sender: Any) {
        let button = (sender as? NSButton) ?? (sender as? NSToolbarItem)?.view as? NSButton
        guard let button, let name = button.identifier?.rawValue else { return }
        if let menu = button.menu {
            let x = view.convert(button.bounds, from: button).minX
            let top = view.isFlipped ? view.bounds.minY : view.bounds.maxY
            menu.popUp(positioning: nil, at: NSPoint(x: x, y: top), in: view)
        } else {
            performCommand(name)
        }
    }

    private let commands: [String: (String, String)] = [
        "sidebar": ("切换侧栏", "sidebar.left"), "home": ("返回书架", "books.vertical"),
        "import": ("导入书籍…", "plus"), "open": ("打开所选书籍", "book"),
        "select": ("选择", "checkmark.circle"), "selectAll": ("全选当前结果", "checkmark.circle"),
        "clearSelection": ("取消选择", "xmark.circle"), "batchExport": ("导出所选书籍为 EPUB…", "square.and.arrow.down"),
        "trash": ("最近删除", "trash"),
        "remove": ("移入最近删除…", "trash"), "restore": ("恢复所选书籍", "arrow.uturn.backward.circle"),
        "bind": ("合页 · 合并书籍…", "books.vertical"),
        "transfer": ("排版迁移…", "doc.on.doc"), "web": ("采页 · 采集小说…", "globe"), "jobs": ("采集记录…", "clock"),
        "preview": ("成书预览", "eye"), "review": ("核对与导出…", "square.and.arrow.up"),
        "info": ("书籍信息", "info.circle"), "style": ("排版", "text.alignleft"), "agent": ("Agent", "sparkles"),
        "structure": ("整理章节…", "list.bullet.indent"), "rename": ("修改章节标题…", "pencil"),
        "cleanup": ("噪声处理", "line.3.horizontal.decrease.circle"),
        "more": ("更多操作", "ellipsis.circle"),
        "add": ("向当前书添加内容…", "text.badge.plus"), "history": ("本书采集记录…", "clock"),
        "undo": ("撤销", "arrow.uturn.backward"), "redo": ("重做", "arrow.uturn.forward"),
        "find": ("查找…", "magnifyingglass"), "save": ("保存", "square.and.arrow.down"),
        "next": ("下一章", "chevron.right"), "prev": ("上一章", "chevron.left"),
        "settings": ("设置…", "gearshape"), "help": ("使用说明", "questionmark.circle")
    ]

    func add(_ name: String, to menu: NSMenu, key: String = "", modifiers: NSEvent.ModifierFlags = .command) {
        let item = menu.addItem(withTitle: commands[name]!.0, action: #selector(menuAction), keyEquivalent: key)
        item.keyEquivalentModifierMask = modifiers
        item.identifier = .init(name)
        item.target = self
    }
    private func configureControls() {
        let context = NSMenu()
        for name in library.trash ? ["restore"] : ["open", "agent", "bind", "transfer", "remove"] { add(name, to: context) }
        library.table.menu = context
        while !bar.items.isEmpty { bar.removeItem(at: bar.items.count - 1) }
        for identifier in toolbarDefaultItemIdentifiers(bar) { bar.insertItem(withItemIdentifier: identifier, at: bar.items.count) }
        updateAvailability()
        updateTitle()
    }
    func toolbarAllowedItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        commands.keys.map { .init($0) } + [.flexibleSpace]
    }
    func toolbarDefaultItemIdentifiers(_ toolbar: NSToolbar) -> [NSToolbarItem.Identifier] {
        var names: [NSToolbarItem.Identifier] = [.init("sidebar")]
        if editor { names.append(.init("home")) }
        names.append(.flexibleSpace)
        let controls: [String]
        if editor {
            controls = condensedBar ? ["cleanup", "preview", "agent", "review", "more"] :
                ["undo", "redo", "add", "structure", "cleanup", "preview", "style", "info", "agent", "review", "more"]
        } else if library.trash {
            controls = ["home", "restore"]
        } else {
            controls = ["select", "import", "batchExport", "jobs", "agent", "more"]
        }
        return names + controls.map { .init($0) }
    }
    func toolbar(_ toolbar: NSToolbar, itemForItemIdentifier id: NSToolbarItem.Identifier,
                 willBeInsertedIntoToolbar flag: Bool) -> NSToolbarItem? {
        guard let (name, image) = commands[id.rawValue] else { return nil }
        let item = ToolbarButtonItem(itemIdentifier: id)
        let short = ["add": "添加内容", "restore": "恢复所选", "sidebar": "切换侧栏",
                     "import": "导入", "batchExport": "导出", "more": editor ? "更多操作" : "更多"]
        item.label = short[id.rawValue] ?? name.replacingOccurrences(of: "…", with: "")
        // The longest visible label is five CJK characters. AppKit draws the label below the slot.
        let button = NSButton(title: "", target: self, action: #selector(toolbarAction))
        button.image = symbol(image, name)
        button.imagePosition = .imageOnly
        button.identifier = .init(id.rawValue)
        button.setAccessibilityLabel(item.label)
        button.bezelStyle = .texturedRounded
        button.symbolConfiguration = .init(pointSize: 15, weight: .regular)
        button.widthAnchor.constraint(equalToConstant: 65).isActive = true
        item.view = button
        item.toolTip = id.rawValue == "agent" ? "打开 Agent，核对处理范围与修改建议" : name
        if id.rawValue == "select" || id.rawValue == "more" {
            let menu = NSMenu()
            var extra: [String]
            if id.rawValue == "select" {
                extra = ["selectAll", "clearSelection"]
            } else if editor {
                extra = ["save", "rename", "history", "settings"]
                if condensedBar { extra = ["undo", "redo", "add", "structure", "style", "info"] + extra }
            } else {
                extra = ["open", "remove", "trash", "web", "settings"]
            }
            for action in extra { add(action, to: menu) }
            button.menu = menu
            let overflow = NSMenuItem(title: name, action: nil, keyEquivalent: "")
            overflow.submenu = menu
            item.menuFormRepresentation = overflow
            item.visibilityPriority = .user
        } else if ["import", "review", "home", "preview", "agent", "cleanup"].contains(id.rawValue) {
            item.visibilityPriority = .high
        }
        return item
    }
}
