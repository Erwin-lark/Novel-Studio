import AppKit

final class Chapter: NSObject, Decodable {
    let id, title: String
    let children: [Chapter]
    let enabled: Bool

    init(_ id: String, _ title: String, children: [Chapter] = [], enabled: Bool = true) {
        self.id = id
        self.title = title
        self.children = children
        self.enabled = enabled
    }

    func matching(_ query: String) -> Chapter? {
        let matches = children.compactMap { $0.matching(query) }
        if matches.isEmpty && !title.localizedStandardContains(query) { return nil }
        return Chapter(id, title, children: matches, enabled: enabled)
    }
}

@MainActor final class Sidebar: NSViewController, NSOutlineViewDataSource, NSOutlineViewDelegate, NSSearchFieldDelegate {
    let search = NSSearchField()
    let outline = NSOutlineView()
    private let book = NSTextField(labelWithString: "")
    private let tools = NSStackView()
    private let settings = NSButton()
    private var editorHeight: NSLayoutConstraint!
    private var shelfHeight: NSLayoutConstraint!
    var command: ((String) -> Void)?
    var commandsEnabled = false {
        didSet {
            settings.isEnabled = commandsEnabled
            for button in tools.arrangedSubviews.compactMap({ $0 as? NSButton }) {
                button.isEnabled = commandsEnabled && current != "trash"
            }
        }
    }
    private let sections = [Chapter("home", "我的书架"), Chapter("trash", "最近删除")]
    private let heading = NSTextField(labelWithString: "资料库")
    private var tree = [Chapter]()
    private var displayed = [Chapter]()
    private var updating = false
    private var editing = false
    private var current = "home"
    private var shelfQuery = ""
    private var collapsed = Set<String>()
    var select: ((String) -> Void)?
    var move: ((String, String, Int) -> Void)?
    var rename: (() -> Void)?
    private let chapterType = NSPasteboard.PasteboardType("com.github.erwin-lark.NovelStudio.chapter")
    var filter: ((String) -> Void)?
    var focusResults: (() -> Void)?

    override func loadView() {
        view = StudioSurface(sidebar: true)
        let artwork = Bundle.main.url(forResource: "Studio", withExtension: "icns").flatMap(NSImage.init(contentsOf:))
        let logo = NSImageView(image: artwork ?? NSApp.applicationIconImage)
        logo.imageScaling = .scaleProportionallyUpOrDown
        let name = NSTextField(labelWithString: Release.appName)
        name.font = .systemFont(ofSize: 17, weight: .bold)
        let brand = NSStackView(views: [logo, name])
        brand.spacing = 8
        book.font = .systemFont(ofSize: 15, weight: .semibold)
        book.lineBreakMode = .byTruncatingTail
        book.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        book.isHidden = true
        let top = NSStackView(views: [brand, book, search])
        top.orientation = .vertical
        top.alignment = .leading
        top.spacing = 14
        tools.orientation = .vertical
        tools.alignment = .leading
        tools.spacing = 6
        let label = NSTextField(labelWithString: "制书工具")
        label.font = .systemFont(ofSize: 12, weight: .medium)
        label.textColor = .secondaryLabelColor
        tools.addArrangedSubview(label)
        for (id, title, image) in [("web", "采页 · 采集小说", "globe"), ("bind", "合页 · 合并书籍", "books.vertical"),
                                   ("transfer", "排版迁移", "doc.on.doc"), ("settings", "设置", "gearshape")] {
            let button = id == "settings" ? settings : NSButton()
            button.title = title
            button.image = symbol(image, title)
            button.imagePosition = .imageLeading
            button.bezelStyle = .accessoryBarAction
            button.showsBorderOnlyWhileMouseInside = true
            button.font = .systemFont(ofSize: 14)
            button.alignment = .left
            button.identifier = .init(id)
            button.target = self
            button.action = #selector(invoke)
            button.heightAnchor.constraint(equalToConstant: 30).isActive = true
            if id != "settings" { tools.addArrangedSubview(button) }
        }
        search.delegate = self
        outline.setAccessibilityLabel("书架与卷章导航")
        search.placeholderString = "搜索书名或作者"
        search.sendsSearchStringImmediately = true
        heading.font = .systemFont(ofSize: NSFont.smallSystemFontSize, weight: .semibold)
        heading.textColor = .secondaryLabelColor
        let column = NSTableColumn(identifier: .init("node"))
        outline.addTableColumn(column)
        outline.outlineTableColumn = column
        outline.headerView = nil
        outline.style = .inset
        outline.backgroundColor = .clear
        outline.rowHeight = 32
        outline.allowsEmptySelection = false
        outline.indentationPerLevel = 13
        outline.registerForDraggedTypes([chapterType])
        outline.setDraggingSourceOperationMask(.move, forLocal: true)
        outline.target = self
        outline.doubleAction = #selector(renameChapter)
        outline.delegate = self
        outline.dataSource = self
        let scroll = NSScrollView()
        scroll.drawsBackground = false
        scroll.documentView = outline
        scroll.hasVerticalScroller = true
        editorHeight = scroll.bottomAnchor.constraint(equalTo: settings.topAnchor, constant: -8)
        shelfHeight = scroll.heightAnchor.constraint(equalToConstant: 84)
        for control in [top, heading, scroll, tools, settings] {
            control.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(control)
        }
        NSLayoutConstraint.activate([
            logo.widthAnchor.constraint(equalToConstant: 34),
            logo.heightAnchor.constraint(equalToConstant: 34),
            top.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 14),
            top.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -14),
            top.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 18),
            book.widthAnchor.constraint(equalTo: top.widthAnchor),
            search.widthAnchor.constraint(equalTo: top.widthAnchor),
            heading.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 18),
            heading.topAnchor.constraint(equalTo: search.bottomAnchor, constant: 18),
            scroll.topAnchor.constraint(equalTo: heading.bottomAnchor, constant: 4),
            scroll.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 8),
            scroll.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -8),
            shelfHeight,
            tools.topAnchor.constraint(equalTo: scroll.bottomAnchor, constant: 12),
            tools.leadingAnchor.constraint(equalTo: scroll.leadingAnchor),
            settings.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 16),
            settings.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -12)
        ])
        tools.edgeInsets = .init(top: 0, left: 10, bottom: 8, right: 0)
        reload()
    }

    @objc private func invoke(_ sender: NSButton) {
        if let id = sender.identifier { command?(id.rawValue) }
    }

    func showTitle(_ title: String) {
        book.stringValue = title
        book.toolTip = title
    }

    func display(tree chapters: [Chapter]?, editing: Bool, current: String, newBook: Bool) {
        let changed = current != self.current
        self.current = current
        if newBook || self.editing != editing {
            self.editing = editing
            tools.isHidden = editing
            (editing ? shelfHeight : editorHeight).isActive = false
            (editing ? editorHeight : shelfHeight).isActive = true
            book.isHidden = !editing
            collapsed.removeAll()
            search.placeholderString = editing ? "查找卷或章节" : "搜索书名或作者"
            search.stringValue = editing ? "" : shelfQuery
        }
        if let chapters { tree = chapters }
        if newBook || chapters != nil { reload() }
        else if changed { sync() }
    }

    func clearSearch() {
        search.stringValue = ""
        searchChanged()
    }
    func controlTextDidChange(_ obj: Notification) { searchChanged() }
    func control(_ control: NSControl, textView: NSTextView, doCommandBy selector: Selector) -> Bool {
        guard !textView.hasMarkedText(), selector == #selector(NSResponder.insertNewline(_:)) else { return false }
        if editing {
            guard outline.numberOfRows > 0 else { return true }
            view.window?.makeFirstResponder(outline)
            outline.selectRowIndexes([0], byExtendingSelection: false)
        } else { focusResults?() }
        return true
    }
    private func searchChanged() {
        if editing { reload() }
        else {
            shelfQuery = search.stringValue
            filter?(shelfQuery)
        }
    }
    private func reload() {
        updating = true
        defer { updating = false }
        displayed = editing ? tree : sections
        if editing && !search.stringValue.isEmpty {
            displayed = tree.compactMap { $0.matching(search.stringValue) }
        }
        heading.stringValue = editing ? (displayed.isEmpty ? "没有匹配的卷章" : "卷与章节 · 拖动调整目录") : "资料库"
        outline.reloadData()
        func expand(_ nodes: [Chapter]) {
            for node in nodes where !node.children.isEmpty {
                if collapsed.contains(node.id) && search.stringValue.isEmpty { continue }
                outline.expandItem(node)
                expand(node.children)
            }
        }
        expand(displayed)
        sync()
    }
    func sync() {
        let previous = updating
        updating = true
        defer { updating = previous }
        if let row = (0..<outline.numberOfRows).first(where: { (outline.item(atRow: $0) as? Chapter)?.id == current }) {
            outline.selectRowIndexes([row], byExtendingSelection: false)
            outline.scrollRowToVisible(row)
        } else { outline.deselectAll(nil) }
    }
    @objc private func renameChapter() {
        if editing, let chapter = outline.item(atRow: outline.clickedRow) as? Chapter, chapter.id == current {
            rename?()
        }
    }

    func outlineView(_ outlineView: NSOutlineView, pasteboardWriterForItem item: Any) -> NSPasteboardWriting? {
        guard editing, search.stringValue.isEmpty, let chapter = item as? Chapter else { return nil }
        let writer = NSPasteboardItem()
        writer.setString(chapter.id, forType: chapterType)
        return writer
    }
    func outlineView(_ outlineView: NSOutlineView, validateDrop info: NSDraggingInfo,
                     proposedItem item: Any?, proposedChildIndex index: Int) -> NSDragOperation {
        guard editing, outline.isEnabled, search.stringValue.isEmpty,
              info.draggingSource as? NSOutlineView === outline,
              let id = info.draggingPasteboard.string(forType: chapterType) else { return [] }
        var parent = item as? Chapter
        while let node = parent {
            if node.id == id { return [] }
            parent = outline.parent(forItem: node) as? Chapter
        }
        return .move
    }
    func outlineView(_ outlineView: NSOutlineView, acceptDrop info: NSDraggingInfo,
                     item: Any?, childIndex index: Int) -> Bool {
        guard let id = info.draggingPasteboard.string(forType: chapterType) else { return false }
        let parent = item as? Chapter
        let siblings = parent?.children ?? displayed
        var target = index < 0 ? siblings.count : index
        // AppKit gives the index before removal. The project API uses the final index.
        if let old = siblings.firstIndex(where: { $0.id == id }), old < target { target -= 1 }
        move?(id, parent?.id ?? "", target)
        return true
    }
    func outlineViewItemDidCollapse(_ notification: Notification) {
        if !updating, let node = notification.userInfo?["NSObject"] as? Chapter { collapsed.insert(node.id) }
    }
    func outlineViewItemDidExpand(_ notification: Notification) {
        if !updating, let node = notification.userInfo?["NSObject"] as? Chapter { collapsed.remove(node.id) }
    }
    func outlineViewSelectionDidChange(_ notification: Notification) {
        guard !updating, let node = outline.item(atRow: outline.selectedRow) as? Chapter, node.id != current else { return }
        select?(node.id)
    }
    func outlineView(_ outlineView: NSOutlineView, numberOfChildrenOfItem item: Any?) -> Int {
        ((item as? Chapter)?.children ?? displayed).count
    }
    func outlineView(_ outlineView: NSOutlineView, child index: Int, ofItem item: Any?) -> Any {
        ((item as? Chapter)?.children ?? displayed)[index]
    }
    func outlineView(_ outlineView: NSOutlineView, isItemExpandable item: Any) -> Bool {
        !(item as! Chapter).children.isEmpty
    }
    func outlineView(_ outlineView: NSOutlineView, viewFor tableColumn: NSTableColumn?, item: Any) -> NSView? {
        let node = item as! Chapter
        let image = editing ? (node.children.isEmpty ? "doc.text" : "folder") : (node.id == "home" ? "books.vertical" : "trash")
        let icon = NSImageView(image: symbol(image, node.title)!)
        icon.contentTintColor = .secondaryLabelColor
        let field = NSTextField(labelWithString: node.enabled ? node.title : "已排除 · " + node.title)
        field.lineBreakMode = .byTruncatingTail
        field.textColor = node.enabled ? .labelColor : .secondaryLabelColor
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let cell = NSTableCellView()
        let stack = NSStackView(views: [icon, field])
        stack.spacing = 8
        stack.fill(cell)
        cell.textField = field
        cell.imageView = icon
        cell.toolTip = field.stringValue
        return cell
    }
}
