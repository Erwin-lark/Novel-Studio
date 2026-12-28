import AppKit

struct Book: Decodable {
    let id, title, author, updated: String
    let chapters, revision: Int
    let cover: Bool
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

final class StudioSurface: NSView {
    private let sidebar: Bool
    init(sidebar: Bool) {
        self.sidebar = sidebar
        super.init(frame: .zero)
    }
    required init?(coder: NSCoder) { fatalError() }
    override func draw(_ dirtyRect: NSRect) {
        let dark = effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        let color = sidebar ? (dark ? NSColor(white: 0.115, alpha: 1) :
            NSColor(srgbRed: 0.971, green: 0.969, blue: 0.961, alpha: 1)) :
            (dark ? NSColor(white: 0.14, alpha: 1) : .white)
        color.setFill()
        dirtyRect.fill()
    }
}

private final class BookRow: NSTableCellView {
    private let icon = NSImageView()
    private var thumbnail: Task<Void, Never>?
    private var timestampParts: (day: String, time: String)?
    private let name = NSTextField(labelWithString: "")
    private let author = NSTextField(labelWithString: "")
    private let chapters = NSTextField(labelWithString: "")
    private let date = NSTextField(labelWithString: "")
    private static let timestamp: ISO8601DateFormatter = {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return format
    }()

    init(heading: Bool = false) {
        super.init(frame: .zero)
        icon.imageScaling = .scaleProportionallyUpOrDown
        icon.contentTintColor = .secondaryLabelColor
        icon.symbolConfiguration = .init(pointSize: 22, weight: .light)
        if !heading { addSubview(icon) }
        for field in [name, author, chapters, date] {
            field.alignment = .center
            field.lineBreakMode = .byTruncatingTail
            field.font = .systemFont(ofSize: heading ? 12 : 13, weight: heading ? .medium : .regular)
            field.textColor = .secondaryLabelColor
            addSubview(field)
        }
        if heading {
            name.stringValue = "书名"
            author.stringValue = "作者"
            chapters.stringValue = "章节"
            date.stringValue = "上次编辑"
        } else {
            date.maximumNumberOfLines = 2
            name.font = .systemFont(ofSize: 15, weight: .semibold)
            name.textColor = .labelColor
            textField = name
            imageView = icon
        }
    }
    required init?(coder: NSCoder) { fatalError() }

    override func layout() {
        super.layout()
        let width = bounds.width
        let compact = width < 500
        let coverWidth: CGFloat = width < 380 ? 0 : (compact ? 36 : 50)
        let dateWidth: CGFloat = compact ? 92 : 156
        let chaptersWidth: CGFloat = compact ? 64 : 72
        let textWidth = max(0, width - coverWidth - dateWidth - chaptersWidth)
        let titleWidth = floor(textWidth * 0.6)
        icon.frame = NSRect(x: 0, y: bounds.midY - 24, width: max(0, coverWidth - 6), height: 48)
        if let (day, time) = timestampParts {
            let value = day + (compact ? "\n" : " ") + time
            if date.stringValue != value { date.stringValue = value }
        }
        var x = coverWidth
        for (field, span) in [(name, titleWidth), (author, textWidth - titleWidth),
                              (chapters, chaptersWidth), (date, dateWidth)] {
            let height = field.fittingSize.height
            field.frame = NSRect(x: x + 3, y: floor(bounds.midY - height / 2), width: max(0, span - 6), height: height)
            x += span
        }
    }

    func display(_ book: Book, browser: Browser?) {
        thumbnail?.cancel()
        icon.image = symbol("book.closed", "未显示封面")
        icon.setAccessibilityLabel("未显示封面")
        if book.cover, let browser {
            thumbnail = Task { [weak self] in
                guard let cover = await browser.thumbnail(book), !Task.isCancelled else { return }
                self?.icon.image = cover
                self?.icon.setAccessibilityLabel(book.title + "封面")
            }
        }
        name.stringValue = book.title
        author.stringValue = book.author.isEmpty ? "未填写作者" : book.author
        chapters.stringValue = "\(book.chapters) 章"
        let updated = Self.timestamp.date(from: book.updated) ?? ISO8601DateFormatter().date(from: book.updated)
        timestampParts = updated.map { ($0.formatted(date: .numeric, time: .omitted),
                                        $0.formatted(date: .omitted, time: .shortened)) }
        if updated == nil { date.stringValue = String(book.updated.prefix(10)) }
        needsLayout = true
        toolTip = book.title + " · " + author.stringValue
    }
}

// The inset table and its scroller determine the cell edges, including on resize.
private final class BookHeader: NSTableHeaderView {
    private let labels = BookRow(heading: true)

    override init(frame: NSRect) {
        super.init(frame: frame)
        addSubview(labels)
    }
    required init?(coder: NSCoder) { fatalError() }

    override func layout() {
        super.layout()
        guard let table = tableView, table.numberOfColumns > 0 else { return }
        let cell = table.numberOfRows > 0 ? table.frameOfCell(atColumn: 0, row: 0) : table.rect(ofColumn: 0)
        labels.frame = NSRect(x: cell.minX, y: 0, width: cell.width, height: bounds.height)
    }

    override func draw(_ dirtyRect: NSRect) {}
}

@MainActor final class Library: NSObject, NSTableViewDataSource, NSTableViewDelegate {
    let view = StudioSurface(sidebar: false)
    weak var browser: Browser?
    private let title = NSTextField(labelWithString: "我的书架")
    let table = BookTable()
    private let empty = NSTextField(wrappingLabelWithString: "正在打开书架…")
    private let progress = NSProgressIndicator()
    private var books = [Book]()
    private var deleted = [Book]()
    private var rows = [Book]()
    var onFiles: (([URL]) -> Void)?
    var onSelection: (() -> Void)?
    var acceptsFiles = false
    private let restoreHint = NSTextField(labelWithString: "双击恢复一本，或多选后点「恢复所选」。")
    var trash = false
    var search = ""
    var selection: [String] { table.selectedRowIndexes.filter { rows.indices.contains($0) }.map { rows[$0].id } }
    var count: Int { rows.count }
    var agentTargets: [Book] {
        let selected = table.selectedRowIndexes
        return selected.isEmpty ? rows : rows.indices.filter(selected.contains).map { rows[$0] }
    }

    override init() {
        super.init()
        table.style = .inset
        table.headerView = BookHeader(frame: NSRect(x: 0, y: 0, width: 0, height: 26))
        table.rowHeight = 68
        table.backgroundColor = .clear
        table.gridStyleMask = .solidHorizontalGridLineMask
        table.gridColor = .quaternaryLabelColor
        table.allowsMultipleSelection = true
        table.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        let column = NSTableColumn(identifier: .init("book"))
        column.minWidth = 290
        table.addTableColumn(column)
        table.delegate = self
        table.dataSource = self
        table.setAccessibilityLabel("书籍列表")
        table.registerForDraggedTypes([.fileURL])
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = true
        scroll.autohidesScrollers = true
        scroll.drawsBackground = false
        scroll.documentView = table
        restoreHint.textColor = .secondaryLabelColor
        restoreHint.font = .systemFont(ofSize: 12)
        restoreHint.isHidden = true
        title.font = .systemFont(ofSize: 30, weight: .bold)
        let header = NSStackView(views: [title, restoreHint])
        header.orientation = .vertical
        header.spacing = 14
        header.alignment = .leading
        for subview in [header, scroll] {
            subview.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(subview)
        }
        NSLayoutConstraint.activate([
            header.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 24),
            header.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 34),
            header.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -34),
            scroll.topAnchor.constraint(equalTo: header.bottomAnchor, constant: 8),
            scroll.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 24),
            scroll.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -24),
            scroll.bottomAnchor.constraint(equalTo: view.bottomAnchor)
        ])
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
            center.centerYAnchor.constraint(equalTo: scroll.centerYAnchor),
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
        table.headerView?.needsLayout = true
        table.selectRowIndexes(IndexSet(rows.indices.filter { selected.contains(rows[$0].id) }), byExtendingSelection: false)
        if select != nil && table.selectedRow >= 0 { table.scrollRowToVisible(table.selectedRow) }
        restoreHint.isHidden = !trash
        title.stringValue = trash ? "最近删除" : (search.isEmpty ? "我的书架" : "搜索结果")
        empty.isHidden = !rows.isEmpty
        empty.stringValue = !search.isEmpty ? "没有匹配的书籍，试试其他书名或作者" : (trash ? "最近删除为空" : "拖入 TXT、EPUB 或项目备份\n也可以按 ⌘O 选择文件")
    }

    func numberOfRows(in tableView: NSTableView) -> Int { rows.count }
    func tableView(_ tableView: NSTableView, viewFor column: NSTableColumn?, row: Int) -> NSView? {
        let id = NSUserInterfaceItemIdentifier("BookRow")
        let cell = table.makeView(withIdentifier: id, owner: self) as? BookRow ?? BookRow()
        cell.identifier = id
        cell.display(rows[row], browser: trash ? nil : browser)
        return cell
    }
    func tableView(_ tableView: NSTableView, typeSelectStringFor column: NSTableColumn?, row: Int) -> String? {
        rows[row].title
    }
    func tableViewSelectionDidChange(_ notification: Notification) {
        onSelection?()
    }
    func selectVisibleResults() { table.selectRowIndexes(IndexSet(rows.indices), byExtendingSelection: false) }
    func clearSelectionNow() { table.deselectAll(nil) }
    func titleForBook(_ id: String) -> String { books.first { $0.id == id }?.title ?? id }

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
