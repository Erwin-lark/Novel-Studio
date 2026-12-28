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
    private let heading: Bool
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
        self.heading = heading
        super.init(frame: .zero)
        icon.imageScaling = .scaleProportionallyUpOrDown
        icon.contentTintColor = .secondaryLabelColor
        icon.symbolConfiguration = .init(pointSize: 22, weight: .light)
        if !heading { addSubview(icon) }
        for field in [name, author, chapters, date] {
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
            name.font = .systemFont(ofSize: 15, weight: .semibold)
            name.textColor = .labelColor
            textField = name
            imageView = icon
        }
    }
    required init?(coder: NSCoder) { fatalError() }

    // Use the same columns for the header and virtualized rows. In a narrow
    // split view stack the author below the title before dropping the date.
    override func layout() {
        super.layout()
        let width = bounds.width
        let compact = width < 690
        let x: CGFloat = heading ? 8 : 58
        let center = floor(bounds.midY) - 10
        let dateX = width - 156
        let chapterX = (width < 500 ? width : dateX) - 82
        let authorX = floor(chapterX * 0.64)
        icon.frame = NSRect(x: 6, y: bounds.midY - 24, width: 38, height: 48)
        name.frame = NSRect(x: x, y: center + (compact && !heading ? 10 : 0),
                            width: max(0, (compact ? chapterX : authorX) - x - 12), height: 20)
        author.isHidden = compact && heading
        author.frame = compact ? NSRect(x: x, y: center - 11, width: name.frame.width, height: 20) :
            NSRect(x: authorX, y: center, width: max(0, chapterX - authorX - 10), height: 20)
        date.isHidden = width < 500
        date.frame = NSRect(x: dateX, y: center, width: 156, height: 20)
        chapters.frame = NSRect(x: chapterX, y: center, width: 80, height: 20)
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
        date.stringValue = updated?.formatted(date: .numeric, time: .shortened) ?? String(book.updated.prefix(10))
        toolTip = book.title + " · " + author.stringValue
    }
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
    let bind = NSButton(title: "合页 · 合并书籍", target: nil, action: nil)
    let transfer = NSButton(title: "排版迁移", target: nil, action: nil)
    let export = NSButton(title: "批量导出", target: nil, action: nil)
    let selectAll = NSButton(title: "全选当前结果", target: nil, action: nil)
    let clearSelection = NSButton(title: "取消选择", target: nil, action: nil)
    private let actions = NSStackView()
    private let guidance = NSTextField(wrappingLabelWithString: "")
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
        table.headerView = nil
        table.rowHeight = 68
        table.backgroundColor = .clear
        table.gridStyleMask = .solidHorizontalGridLineMask
        table.gridColor = .quaternaryLabelColor
        table.allowsMultipleSelection = true
        table.columnAutoresizingStyle = .uniformColumnAutoresizingStyle
        table.addTableColumn(NSTableColumn(identifier: .init("book")))
        table.delegate = self
        table.dataSource = self
        table.setAccessibilityLabel("书籍列表")
        table.registerForDraggedTypes([.fileURL])
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.drawsBackground = false
        scroll.documentView = table
        actions.orientation = .vertical
        actions.distribution = .fill
        actions.spacing = 4
        let controls: [(NSButton, String, String)] = [
            (bind, "books.vertical", "将多本书按顺序合成一本新 EPUB"),
            (transfer, "doc.on.doc", "用一本母版为每本目标书分别排版"),
            (export, "square.and.arrow.down", "将所选书籍分别导出为 EPUB 到同一文件夹"),
            (selectAll, "checkmark.circle", "选择当前搜索结果中的全部书籍"),
            (clearSelection, "xmark.circle", "取消当前选择")
        ]
        for start in stride(from: 0, to: controls.count, by: 3) {
            let row = NSStackView()
            row.distribution = .fillEqually
            row.spacing = 8
            for (button, icon, hint) in controls[start..<min(start + 3, controls.count)] {
                button.bezelStyle = .rounded
                button.font = .systemFont(ofSize: 14, weight: .medium)
                button.image = symbol(icon, button.title)
                button.imagePosition = .imageLeading
                button.imageHugsTitle = true
                button.toolTip = hint
                button.setAccessibilityHelp(hint)
                button.controlSize = .large
                let caption = NSTextField(wrappingLabelWithString: hint)
                caption.font = .systemFont(ofSize: 12)
                caption.textColor = .secondaryLabelColor
                caption.alignment = .center
                let column = NSStackView(views: [button, caption])
                column.orientation = .vertical
                column.spacing = 5
                button.widthAnchor.constraint(greaterThanOrEqualToConstant: 115).isActive = true
                caption.widthAnchor.constraint(lessThanOrEqualTo: column.widthAnchor).isActive = true
                row.addArrangedSubview(column)
            }
            actions.addArrangedSubview(row)
        }
        guidance.textColor = .secondaryLabelColor
        guidance.font = .systemFont(ofSize: 12)
        title.font = .systemFont(ofSize: 30, weight: .bold)
        let columns = BookRow(heading: true)
        let header = NSStackView(views: [title, actions, guidance, columns])
        header.orientation = .vertical
        header.spacing = 14
        header.alignment = .leading
        for subview in [header, scroll] {
            subview.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(subview)
        }
        NSLayoutConstraint.activate([
            columns.heightAnchor.constraint(equalToConstant: 22),
            columns.widthAnchor.constraint(equalTo: header.widthAnchor),
            header.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 24),
            header.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 34),
            header.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -34),
            actions.widthAnchor.constraint(equalTo: header.widthAnchor),
            guidance.widthAnchor.constraint(equalTo: header.widthAnchor),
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
        table.selectRowIndexes(IndexSet(rows.indices.filter { selected.contains(rows[$0].id) }), byExtendingSelection: false)
        if select != nil && table.selectedRow >= 0 { table.scrollRowToVisible(table.selectedRow) }
        actions.isHidden = trash
        title.stringValue = trash ? "最近删除" : (search.isEmpty ? "我的书架" : "搜索结果")
        updateGuidance()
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
    private func updateGuidance() {
        let count = selection.count
        if trash { guidance.stringValue = "双击恢复一本，或多选后点「恢复所选」。" }
        else if count > 0 { guidance.stringValue = "已选 \(count) 本 · 批量导出会逐本保存独立 EPUB；全选只作用于当前搜索结果。" }
        else if !search.isEmpty { guidance.stringValue = "搜索结果 · \(rows.count) 本，清空搜索可返回全部书籍。" }
        else { guidance.stringValue = "双击打开 · 按住 ⌘ 或 Shift 多选 · 可从访达拖入文件" }
    }
    func tableViewSelectionDidChange(_ notification: Notification) {
        updateGuidance()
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
