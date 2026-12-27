import AppKit

struct Book: Decodable {
    let id, title, author, updated: String
    let chapters: Int
}

extension NSView {
    func fill(_ parent: NSView) {
        parent.addSubview(self)
        translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            leadingAnchor.constraint(equalTo: parent.leadingAnchor), trailingAnchor.constraint(equalTo: parent.trailingAnchor),
            topAnchor.constraint(equalTo: parent.topAnchor), bottomAnchor.constraint(equalTo: parent.bottomAnchor)
        ])
    }
}

func symbol(_ name: String, _ description: String) -> NSImage? {
    NSImage(systemSymbolName: name, accessibilityDescription: description)
}

// The menu acts on the clicked row, or on the entire selection when the clicked row belongs to it.
final class BookTable: NSTableView {
    override func menu(for event: NSEvent) -> NSMenu? {
        let index = row(at: convert(event.locationInWindow, from: nil))
        guard index >= 0 else { return nil }
        if !selectedRowIndexes.contains(index) { selectRowIndexes([index], byExtendingSelection: false) }
        return menu
    }

    override func keyDown(with event: NSEvent) {
        if let doubleAction, event.keyCode == 36 || event.keyCode == 76 {
            NSApp.sendAction(doubleAction, to: target, from: self)
        } else { super.keyDown(with: event) }
    }
}

private final class BookRow: NSTableCellView {
    private let name = NSTextField(labelWithString: "")
    private let author = NSTextField(labelWithString: "")
    private let chapters = NSTextField(labelWithString: "")
    private let date = NSTextField(labelWithString: "")
    private static let timestamp: ISO8601DateFormatter = {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return format
    }()

    override init(frame: NSRect) {
        super.init(frame: frame)
        let icon = NSImageView(image: symbol("book.closed", "书籍")!)
        icon.symbolConfiguration = .init(pointSize: 24, weight: .regular)
        icon.contentTintColor = .controlAccentColor
        name.font = .systemFont(ofSize: 15, weight: .medium)
        for field in [author, chapters, date] {
            field.font = .systemFont(ofSize: 12)
            field.textColor = .secondaryLabelColor
        }
        let labels = NSStackView(views: [name, author])
        labels.orientation = .vertical
        labels.alignment = .leading
        labels.spacing = 3
        for field in [name, author] {
            field.lineBreakMode = .byTruncatingTail
            field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        }
        labels.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let row = NSStackView(views: [icon, labels, chapters, date])
        row.distribution = .fill
        icon.widthAnchor.constraint(equalToConstant: 30).isActive = true
        row.spacing = 16
        row.edgeInsets = .init(top: 0, left: 10, bottom: 0, right: 12)
        row.fill(self)
        date.alignment = .right
        date.widthAnchor.constraint(equalToConstant: 142).isActive = true
        chapters.alignment = .right
        chapters.widthAnchor.constraint(equalToConstant: 68).isActive = true
    }
    required init?(coder: NSCoder) { fatalError() }

    func display(_ book: Book) {
        name.stringValue = book.title
        author.stringValue = book.author.isEmpty ? "未填写作者" : book.author
        chapters.stringValue = "\(book.chapters) 章"
        let updated = Self.timestamp.date(from: book.updated) ?? ISO8601DateFormatter().date(from: book.updated)
        date.stringValue = updated?.formatted(date: .numeric, time: .shortened) ?? String(book.updated.prefix(10))
        toolTip = book.title + " · " + author.stringValue
    }
}

@MainActor final class Library: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    let view = NSView()
    let table = BookTable()
    private let empty = NSTextField(labelWithString: "正在打开书架…")
    private let progress = NSProgressIndicator()
    private var books = [Book]()
    private var deleted = [Book]()
    private var rows = [Book]()
    var onFiles: (([URL]) -> Void)?
    var onSelection: (() -> Void)?
    var acceptsFiles = false
    var trash = false
    var search = ""
    var selection: [String] { table.selectedRowIndexes.filter { rows.indices.contains($0) }.map { rows[$0].id } }
    var count: Int { rows.count }

    override init() {
        super.init()
        table.style = .inset
        table.headerView = nil
        table.rowHeight = 62
        table.allowsMultipleSelection = true
        table.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        table.addTableColumn(NSTableColumn(identifier: .init("book")))
        table.delegate = self
        table.dataSource = self
        table.setAccessibilityLabel("书籍列表")
        table.registerForDraggedTypes([.fileURL])
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.documentView = table
        scroll.fill(view)
        progress.style = .spinning
        progress.isDisplayedWhenStopped = false
        empty.font = .preferredFont(forTextStyle: .title3)
        empty.textColor = .secondaryLabelColor
        empty.alignment = .center
        empty.maximumNumberOfLines = 3
        let center = NSStackView(views: [progress, empty])
        center.orientation = .vertical
        center.spacing = 14
        center.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(center)
        NSLayoutConstraint.activate([
            center.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            center.centerYAnchor.constraint(equalTo: view.centerYAnchor),
            center.widthAnchor.constraint(lessThanOrEqualTo: view.widthAnchor, constant: -36)
        ])
        progress.startAnimation(nil)
    }

    func importing(_ flag: Bool) {
        table.isEnabled = !flag
        if flag { progress.startAnimation(nil) } else { progress.stopAnimation(nil) }
    }

    func refresh(active: [Book]? = nil, removed: [Book]? = nil, select: [String]? = nil) {
        let selected = Set(select ?? selection)
        if let active { books = active }
        if let removed { deleted = removed }
        rows = (trash ? deleted : books).filter {
            search.isEmpty || ($0.title + " " + $0.author).localizedStandardContains(search)
        }
        table.reloadData()
        table.selectRowIndexes(IndexSet(rows.indices.filter { selected.contains(rows[$0].id) }), byExtendingSelection: false)
        if select != nil && table.selectedRow >= 0 { table.scrollRowToVisible(table.selectedRow) }
        empty.isHidden = !rows.isEmpty
        empty.stringValue = !search.isEmpty ? "没有匹配的书籍" : (trash ? "最近删除为空" : "拖入 TXT、EPUB 或项目备份\n也可以按 ⌘O 选择文件")
    }

    func numberOfRows(in tableView: NSTableView) -> Int { rows.count }
    func tableView(_ tableView: NSTableView, viewFor column: NSTableColumn?, row: Int) -> NSView? {
        let id = NSUserInterfaceItemIdentifier("BookRow")
        let cell = table.makeView(withIdentifier: id, owner: self) as? BookRow ?? BookRow(frame: .zero)
        cell.identifier = id
        cell.display(rows[row])
        return cell
    }
    func tableView(_ tableView: NSTableView, typeSelectStringFor column: NSTableColumn?, row: Int) -> String? {
        rows[row].title
    }
    func tableViewSelectionDidChange(_ notification: Notification) { onSelection?() }

    func tableView(_ tableView: NSTableView, validateDrop info: NSDraggingInfo, proposedRow row: Int,
                   proposedDropOperation operation: NSTableView.DropOperation) -> NSDragOperation {
        guard acceptsFiles, !trash else { return [] }
        table.setDropRow(-1, dropOperation: .on)
        return .copy
    }
    func tableView(_ tableView: NSTableView, acceptDrop info: NSDraggingInfo, row: Int,
                   dropOperation: NSTableView.DropOperation) -> Bool {
        guard acceptsFiles, !trash, let files = info.draggingPasteboard.readObjects(forClasses: [NSURL.self],
            options: [.urlReadingFileURLsOnly: true]) as? [URL], !files.isEmpty else { return false }
        onFiles?(files)
        return true
    }
}
