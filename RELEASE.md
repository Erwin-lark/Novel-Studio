## Novel Studio · 合页

EPUB export now includes the linked table of contents in the spine for single books and anthologies. Its entry is non-linear unless a full template already places it in reading order. This resolves EPUBCheck RSC-011 for links from pages such as the title page.

单本和合订本导出时，若扉页等内容链接到目录，程序会将目录列为非线性阅读项，解决 EPUBCheck 的 RSC-011 报错。完整母版已指定目录位置时沿用原阅读顺序。

For manual updates on Apple silicon (macOS 13+), download `Novel-Studio-v<version>-arm64.dmg` and its matching `.sha256` file from the same release. Python is bundled. Verify the SHA-256 digest, open the disk image, drag **Novel-Studio.app** to Applications, eject and launch the installed copy. This ad hoc signed build is unnotarized. If macOS cannot verify it and you trust the checked download, look for **Open Anyway** in **System Settings → Privacy & Security** after attempting to open it. Use **Novel-Studio → 手动更新…** for future downloads. When upgrading from v1.2.1, save and quit the old app, open the new copy in Finder and verify your shelf before removing the old application. [Apple’s instructions](https://support.apple.com/en-us/102445)

手动更新版适用于 Apple 芯片和 macOS 13 及以上，内置 Python。请从同一发布页下载 `Novel-Studio-v<版本>-arm64.dmg` 和同名 `.sha256` 文件。核对 SHA-256 后，打开镜像，将 **Novel-Studio.app** 拖入「应用程序」，推出镜像后打开已安装的副本。手动更新版采用临时签名，未经 Apple 公证。如 macOS 无法验证应用，且你已确认下载来源和校验值可信，请在首次尝试打开后查看 **系统设置 → 隐私与安全性 → 仍要打开**。通过 **Novel-Studio → 手动更新…** 查找新版本。从 v1.2.1 升级时，先保存书稿并退出旧版，从访达打开新版，核对书架后再移除旧应用。[Apple 操作说明](https://support.apple.com/zh-cn/102445)

### Mac edition with signed updates · 支持签名更新的 Mac 正式版

The Mac edition for Apple silicon now bundles the editor and Python in a standalone window. Use **Novel-Studio → 检查更新…** to review and install signed releases. Closing the update window defers installation. Pending book edits save before restart and the updated app returns to your shelf.

Apple 芯片 Mac 版内置编辑器与 Python，使用独立窗口。选择 **Novel-Studio → 检查更新…** 查看并安装签名版本。关闭更新窗口可稍后处理。重启前会保存待处理的书稿修改，更新后返回书架。

Look for the turning-page icon in Finder and the Dock. Choose **Agent 对话** from the shelf or editor, including narrow windows. Pick a target, configure the model and review the proposed changes before applying them.

在访达和程序坞认准翻页图标。书架和编辑器均可直接打开 **Agent 对话**，窄窗保留入口。选定目标书、配置模型，核对差异后再应用。

The native Mac shelf supports Finder import, search, multiple selection and recovery. Double-click to open a book, resize the chapter sidebar, then use the toolbar to preview, adjust typography and export. Press ⌘O to import, ⌘F to search, ⌘S to save and ⇧⌘E to review and export.

Mac 原生书架支持访达导入、搜索、多选和恢复。双击打开作品，拖动调整卷章侧栏宽度，通过工具栏预览、排版和导出。按 ⌘O 导入，⌘F 查找，⌘S 保存，⇧⌘E 核对与导出。

### Bookshelf and editor · 书架与编辑器

Choose **合页 · 合并书籍** on the Mac shelf or **合并书籍** on the Web. Mix local files and saved books, reorder them, keep their individual styles or borrow one template, then preview the outline and create a single editable anthology. Review the included sources before saving your EPUB.

在 Mac 书架点 **合页 · 合并书籍**，网页版点 **合并书籍**。混合添加本地文件与书架作品，调整顺序，保留各书样式或借用一本书的排版。预览目录后生成一本可编辑的合订本，导出前可逐项核对来源。

Mac toolbar actions now show text. Use **更多操作** in narrow windows. Drag chapters to reorganize the outline or open **整理章节** for keyboard controls. The inspector keeps its save actions visible while you scroll.

Mac 工具栏常显动作文字，窄窗可从 **更多操作** 找到其余工具。可拖动卷章整理目录，或在 **整理章节** 使用键盘操作。滚动检查器时保存按钮始终可见。

Collect a public serial or drop in TXT and reflowable EPUB files. Review chapter order, edit paragraphs, combine sources, apply a template and export EPUB or TXT from a single project.

采集公开连载，或拖入 TXT 和可重排 EPUB。在同一项目内核对章节顺序、手动编辑段落、合并来源、套用模板，再导出 EPUB 或 TXT。

Choose **排版迁移** on the shelf to apply one layout to multiple books. Preview chapters, confirm once, and download individual EPUBs or a ZIP of all successful editions. TXT and EPUB work out of the box. For unprotected MOBI files install Calibre separately on the server.

在书架选择 **排版迁移**，可将一份母版的版式套用到多本书。逐章预览后一次确认，可单独下载 EPUB 或打包下载成功生成的全部新书。TXT 和 EPUB 可直接使用，无 DRM 的 MOBI 需要在服务器单独安装 Calibre。

The optional Agent connects to your own Chat Completions endpoint. Review proposed chapter boundaries, outline changes, typography and site notice removal before applying. You can undo changes and reopen saved projects.

可选 Agent 支持自定义 Chat Completions 接口。分章、调整目录、排版及删除站点提示前可逐项核对提案。支持撤销操作和重开已保存的项目。

The bookshelf now separates importing from web collection. The editor keeps the chapter in view, saves drafts when switching tools and lets you check a specific revision before export. Agent requests show their scope, source and actual differences.

书架分别提供文件导入与网页采集。编辑器标明当前卷章，切换工具时保存草稿，可在导出前核对修订版。Agent 展示作用范围、排版来源与实际差异。

## Run · 运行

For macOS 13 or newer on Apple silicon, when the release includes the signed `mac-arm64.xml` appcast and its DMG, drag **Novel-Studio.app** to Applications and launch it there. Transfer books from the Web shelf with **.epubstudio** backups. The Mac and Web editions keep separate shelves and Agent settings.

在运行 macOS 13 或更高版本的 Apple 芯片 Mac 上，如本次发布提供签名更新清单 `mac-arm64.xml` 和配套镜像，请把 **Novel-Studio.app** 拖入「应用程序」后从那里打开。使用 **.epubstudio** 备份迁入网页书架中的书籍。Mac 和网页版各自保存书架及 Agent 设置。

### Web edition · 网页版

Download the versioned Novel-Studio ZIP below and extract the whole folder. Install Python 3.9 or newer. Run `python3 app.py` on macOS or Linux, or `py -3 app.py` on Windows. The default browser opens automatically. The ZIP also includes `Start.command` and `Start.bat`. See the [README](https://github.com/Erwin-lark/Novel-Studio#readme) for data locations, authenticated HTTPS deployment, API configuration and limitations.

下载下方带版本号的 Novel-Studio ZIP 并完整解压。安装 Python 3.9 或更高版本。在 macOS 或 Linux 运行 `python3 app.py`，在 Windows 运行 `py -3 app.py`，程序自动打开默认浏览器。压缩包另附 `Start.command` 和 `Start.bat`。数据目录、HTTPS 身份认证部署、API 配置和限制详见 [README](https://github.com/Erwin-lark/Novel-Studio#readme)。

Verified on macOS with Chrome at desktop, tablet and mobile widths, synthetic books, a simulated website, a mock model gateway and an isolated HTTPS reverse proxy. Native Windows and Linux runs and live model behavior remain unverified.

已在 macOS 上使用 Chrome 桌面、平板及窄屏视口、合成书籍、模拟网站、本机模拟模型网关和隔离 HTTPS 反向代理验证。Windows 和 Linux 实机运行及真实模型表现尚未验证。
