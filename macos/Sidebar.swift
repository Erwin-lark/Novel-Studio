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
    var filter: ((String) -> Void)?
    var focusResults: (() -> Void)?

    override func loadView() {
        view = NSView()
        search.delegate = self
        search.placeholderString = "搜索书名或作者"
        search.sendsSearchStringImmediately = true
        heading.font = .systemFont(ofSize: NSFont.smallSystemFontSize, weight: .semibold)
        heading.textColor = .secondaryLabelColor
        let column = NSTableColumn(identifier: .init("node"))
        outline.addTableColumn(column)
        outline.outlineTableColumn = column
        outline.headerView = nil
        outline.style = .sourceList
        outline.rowHeight = 32
        outline.allowsEmptySelection = false
        outline.indentationPerLevel = 13
        outline.delegate = self
        outline.dataSource = self
        let scroll = NSScrollView()
        scroll.drawsBackground = false
        scroll.documentView = outline
        scroll.hasVerticalScroller = true
        for control in [search, heading, scroll] {
            control.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(control)
        }
        NSLayoutConstraint.activate([
            search.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 14),
            search.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -14),
            search.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 12),
            heading.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 18),
            heading.topAnchor.constraint(equalTo: search.bottomAnchor, constant: 18),
            scroll.topAnchor.constraint(equalTo: heading.bottomAnchor, constant: 4),
            scroll.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            scroll.bottomAnchor.constraint(equalTo: view.bottomAnchor)
        ])
        reload()
    }

    func display(tree chapters: [Chapter]?, editing: Bool, current: String, newBook: Bool) {
        let changed = current != self.current
        self.current = current
        if newBook || self.editing != editing {
            self.editing = editing
            collapsed.removeAll()
            heading.stringValue = editing ? "卷与章节" : "资料库"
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
        icon.contentTintColor = editing ? .secondaryLabelColor : .controlAccentColor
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
