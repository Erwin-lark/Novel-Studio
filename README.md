# Novel Studio · 合页

Turn a web serial, TXT file or reflowable EPUB into a finished book in one browser workspace. Review the chapters, edit prose by hand, apply typography, then export EPUB or TXT. The interface is in Chinese.

在同一个网页工作台中采集连载或导入 TXT、可重排 EPUB，核对章节，手动编辑正文，调整排版，再导出 EPUB 或 TXT。界面使用中文。

## Start locally · 本地启动

**Download and start:** [Releases](https://github.com/Erwin-lark/Novel-Studio/releases) · [Quick start](#start-locally--本地启动)  
**Develop:** [Development and releases](#development-and-releases--开发与发布) · [Source map](#repository-map--仓库目录)  
**下载与启动：**[版本下载](https://github.com/Erwin-lark/Novel-Studio/releases) · [快速启动](#start-locally--本地启动)  
**参与开发：**[开发与发布](#development-and-releases--开发与发布) · [仓库目录](#repository-map--仓库目录)

### Standalone Mac client · 独立 Mac 客户端

Open the installed app to work directly on your Mac. It includes its own book engine and local editor. Import files, merge, edit and export offline. In **采集小说**, paste an authorized public HTML index, choose **读取目录**, select chapters and start collection. Each selected page may contain multiple chapters. Expand titles for a text preview, adjust the plan, then choose **加入当前项目**. On the shelf this creates a local book. Within a book, **添加内容** appends to it. Use **采集记录** to stop or retry. Repeating the same import skips previously collected text. Collection contacts the source directly. Agent requests and updates use their own network connections when invoked.

双击安装好的应用即可在本机工作。应用内置制书引擎和编辑器，离线可导入、合并、编辑及导出。书架点 **采集小说**，粘贴获授权的公开 HTML 目录网址，点 **读取目录**，勾选要采集的页面。每页可能包含多章。展开章名预览正文，调整分章方案，核对后点 **加入当前项目**。从书架发起会新建本地书稿，在现有书内用 **添加内容** 可追加。通过 **采集记录** 停止或重试，再次加入时跳过已采集的相同正文。采集由本机直连原站，Agent 和检查更新仅在调用时访问各自的服务。

For **添加内容 → 公开章节或目录网址**, verify the target title, read the index and select chapters. A lost progress response can be retried with **重新读取进度**. Check **采集记录** before submitting again. The current window keeps each book’s draft URL separately. Recent tasks retain their own link for retry. Chapter detection needs readable public HTML. A login, challenge or a site rendered entirely by JavaScript can prevent collection.

在 **添加内容 → 公开章节或目录网址** 中，核对目标书名，读取目录并选章。进度暂时不可用时点 **重新读取进度**。重新提交前先查 **采集记录**。当前窗口按书保留待提交网址，已建立的任务可沿用原网址重试。采集需要可直接读取的公开 HTML；登录限制、验证码或完全依赖脚本加载的页面可能无法采集。

If the engine stops, keep the editor open, click **重试**, verify the last edit and save. If another copy owns the shelf, return to that copy, save and quit before retrying. Keep the data directory and its lock intact.

若本地引擎中断，请保留编辑窗口，点 **重试**，核对最后一次修改并保存。若书架被另一副本占用，请回到原窗口保存并退出后再试，保留数据目录和锁文件。

### In-app updates on Mac · Mac 应用内更新

On Apple silicon with macOS 13+, choose a release containing **mac-direct-arm64.xml**. Download the matching `Novel-Studio-v<version>-arm64.dmg` and `.sha256`, then compare the SHA-256 digest. This edition bundles Python, uses ad hoc code signing and has no Apple notarization. Sparkle independently validates the signed feed and download with the app’s pinned public key. [Apple’s first launch guide](https://support.apple.com/en-us/102445)

Apple 芯片 Mac 需 macOS 13 或更高版本。选择带有 **mac-direct-arm64.xml** 的版本，下载同版 `Novel-Studio-v<版本>-arm64.dmg` 和同名 `.sha256`，核对 SHA-256。应用内置 Python，采用临时签名，未经 Apple 公证。Sparkle 使用应用内固定的公钥独立验证清单和下载签名。[Apple 首次启动指引](https://support.apple.com/zh-cn/102445)

**One-time installation for manual builds including v1.2.2 and v1.2.3.** Save, back up and quit. Drag **Novel-Studio.app** into Applications, replace the manual copy, eject and open the installed app. The bundle ID and storage under `~/Library/Application Support/com.github.erwin-lark.NovelStudio.Preview/` carry over. Check the shelf, drafts, settings and Dock shortcut. Older builds only know how to open the release page.

**v1.2.2 和 v1.2.3 等手动版需要手动换装一次。** 保存、备份并退出，拖动 **Novel-Studio.app** 到「应用程序」替换手动版，推出镜像并打开安装好的应用。沿用原标识和 `~/Library/Application Support/com.github.erwin-lark.NovelStudio.Preview/` 目录。核对书架、草稿、设置与程序坞快捷方式。旧版更新菜单只能打开发行页。

For later releases choose **Novel-Studio → 检查更新…**. Review the version and notes, confirm the download, then install and restart. Cancel to defer. If saving fails, finish the edit first. After a network or verification error, keep working and check again later. [Signing and release instructions](https://github.com/Erwin-lark/Novel-Studio/blob/main/macos/README.md)

此后选择 **Novel-Studio → 检查更新…**，查看版本与说明，确认下载后点「安装并重启应用」。取消可稍后安装。保存失败时先处理书稿。遇到网络或签名错误可继续使用当前版本，稍后重试。[签名和发布说明](https://github.com/Erwin-lark/Novel-Studio/blob/main/macos/README.md)

### Mac manual updates · Mac 手动更新版

For Apple silicon and macOS 13 or later, choose a release marked for manual updates. Download `Novel-Studio-v<version>-arm64.dmg` and `Novel-Studio-v<version>-arm64.sha256` from the same release. Compare the SHA-256 digest, open the disk image, drag **Novel-Studio.app** into Applications, eject the disk and double-click the installed copy. Python is bundled.

在运行 macOS 13 或更高版本的 Apple 芯片 Mac 上，选择标明手动更新的发布版本，下载同一版本的 `Novel-Studio-v<版本>-arm64.dmg` 和 `Novel-Studio-v<版本>-arm64.sha256`。核对 SHA-256 后打开镜像，将 **Novel-Studio.app** 拖入「应用程序」，推出镜像，双击已安装的副本。应用内置 Python。

The manual build is ad hoc signed and has no Apple notarization. If macOS cannot verify the developer, first check that you trust the download and its checksum. Where your Mac allows it, choose **System Settings → Privacy & Security → Open Anyway** after the first launch attempt, then confirm. [Apple’s instructions](https://support.apple.com/en-us/102445)

手动更新版采用临时签名，未经 Apple 公证。如果 macOS 提示无法验证开发者，请先确认下载来源可信且校验值一致。首次尝试打开后，若系统允许，请在 **系统设置 → 隐私与安全性** 中选择 **仍要打开**，再确认打开。[Apple 操作说明](https://support.apple.com/zh-cn/102445)

Use **Novel-Studio → 手动更新…** to visit Releases. Follow the current download links even if an older dialog shows a previous filename. Save and back up your books, quit the app and replace the installed manual copy. Its shelf and settings live in `~/Library/Application Support/com.github.erwin-lark.NovelStudio.Preview/`. Use `.epubstudio` backups to move books between the Web, manual and signed-update editions.

通过 **Novel-Studio → 手动更新…** 打开发布页。旧版提示可能沿用原文件名，请按新版发布页的链接下载并核对镜像。保存并备份书稿，退出应用，再替换已安装的手动更新版。书架和设置保存在 `~/Library/Application Support/com.github.erwin-lark.NovelStudio.Preview/`。在 Web、手动更新版和签名更新版之间迁移作品，请使用 `.epubstudio` 项目备份。

**Upgrading from v1.2.1.** Finder may keep both apps because the name changed. Quit **Novel-Studio Preview.app**, install **Novel-Studio.app** and open the new copy directly in Finder. Check the version, shelf and settings before removing just the old app and replacing its Dock shortcut. If the signed-update edition already occupies that name, use a separate subfolder for the manual copy.

**从 v1.2.1 升级。** 改名后访达可能保留两个应用。退出 **Novel-Studio Preview.app**，安装 **Novel-Studio.app**，在访达中直接打开新副本。确认版本、书架和设置后，仅移除旧应用并重新固定程序坞图标。若已有同名的签名更新版，请将手动更新版放入独立子文件夹。

### Developer ID edition · Developer ID 公证版

On Apple silicon with macOS 13 or later, choose the signed-update edition with `mac-arm64.xml` and `mac-arm64.sha256` alongside the DMG. Drag **Novel-Studio.app** into Applications, eject the disk and double-click the installed copy. The app includes Python and opens the same editor in its own window. Use **导入** or drop a TXT, EPUB or `.epubstudio` file onto the shelf. Choose a destination when exporting. Layout transfer detects the optional Calibre converter for MOBI.

在运行 macOS 13 或更高版本的 Apple 芯片 Mac 上，选择同时提供 DMG、`mac-arm64.xml` 和 `mac-arm64.sha256` 的签名更新版本。将 **Novel-Studio.app** 拖入「应用程序」，推出磁盘后双击已安装的应用。应用内置 Python，在独立窗口打开同一编辑器。点「导入」或将 TXT、EPUB、`.epubstudio` 拖到书架。导出时选择保存位置。排版迁移会检测可选的 Calibre 转换器以读取 MOBI。

Use ⌘O or Finder’s **Open With** to import. Double-click a book to edit it. Use ⌘-click or Shift-click to select several, or use **选择** to select all search results or clear the selection. Choose **导出** to save a separate EPUB for each confirmed book in one folder. Control-click for more actions. Restore removed books from **最近删除**. Use ⌘F to search the shelf by title or author, or the open book by chapter. Drag the sidebar divider to resize it. Toggle the sidebar with ⌃⌘S. Use the toolbar for typography, book details and the Agent. Press ⌘, for Agent settings.

按 ⌘O 或在访达选择「打开方式」导入。双击书籍进入编辑。按住 ⌘ 或 Shift 点选多本，或通过「选择」全选当前结果、取消选择。点「导出」选择文件夹，每本已确认的书会保存为独立 EPUB。右键打开操作菜单。从「最近删除」恢复书籍。按 ⌘F 在书架查找书名或作者，进入书稿后查找卷章。拖动分隔条调整侧栏宽度，按 ⌃⌘S 切换侧栏。通过工具栏查看排版、书籍信息，按 ⌘, 打开 Agent 设置。

Select one book and click **Agent** on the shelf, or open it from the editor toolbar at any window width. With several books selected, choose one target. Use **配置模型…** to set the API address, optional key and model name. Saving returns to the input. Check the book and scope above it, send a request and compare each change before applying it. Use **撤销** to reverse it. Closing the panel returns to the manuscript. Opening another book clears the previous proposal.

在书架选中一本书，点工具栏 **Agent**。也可在编辑器直接点，窄窗同样可见。多选时先选定一本目标书。在「配置模型…」填写 API 地址、按需填写密钥及模型名，保存后回到对话输入框。核对上方的书名和作用范围，发送指令，比较每一项差异后再应用。点击「撤销」可还原，「收起」回到正文。切换书籍时会清除上本书的提案。

Save with ⌘S. Use ⌘Z and ⇧⌘Z to undo and redo, ⇧⌘P to preview, ⇧⌘E to review and export and ⌘L to return to the shelf. Closing the window keeps the session open. Click the Dock icon to return. Choose **Novel-Studio → 检查更新…** to see versions and release notes. Close that window to defer, or confirm the download and choose **安装并重启应用**. Quit and restart save pending book edits. Finish open dialogs and retry if saving fails. If a check or download fails, continue editing and check again later.

按 ⌘S 保存，⌘Z 撤销，⇧⌘Z 重做，⇧⌘P 预览，⇧⌘E 核对与导出，⌘L 返回书架。关窗后会话继续保留，点程序坞图标即可返回。选择 **Novel-Studio → 检查更新…** 查看版本和发行说明。关闭更新窗口可稍后处理，也可确认下载，再点「安装并重启应用」。退出或重启前会保存书稿。若有未完成的对话框或保存失败，请先处理再重试。检查或下载失败时可以继续编辑，稍后重新检查。

The Mac shelf and Agent settings live in `~/Library/Application Support/com.github.erwin-lark.NovelStudio/`. Each running service locks its own data directory. To move a book between the Web and Mac editions, export a project backup from **核对与导出** and import it on the other shelf. Configure the Agent separately on each device. [Mac build and update rehearsal](https://github.com/Erwin-lark/Novel-Studio/blob/main/macos/README.md)

Mac 书架和 Agent 设置保存在 `~/Library/Application Support/com.github.erwin-lark.NovelStudio/`。服务运行期间独占自己的数据目录。要在网页和 Mac 之间迁移作品，请在「核对与导出」中导出项目备份，随后在另一端的书架导入。在各端分别配置 Agent。[Mac 构建与升级演练](https://github.com/Erwin-lark/Novel-Studio/blob/main/macos/README.md)

### Web edition · 网页版

Use Python 3.9 or newer with its standard library and a current browser. The web interface and icons are bundled. Editing local books works offline, without an account or model service.

安装 Python 3.9 或更高版本，使用现代浏览器即可。程序内置网页和图标，使用 Python 标准库。离线编辑本地书籍无需账号或模型服务。

Download the versioned ZIP from [Releases](https://github.com/Erwin-lark/Novel-Studio/releases) and extract the whole folder. You can also [clone the repository](https://github.com/Erwin-lark/Novel-Studio.git). Run one of these commands from the extracted folder or checkout.

从 [Releases](https://github.com/Erwin-lark/Novel-Studio/releases) 下载带版本号的 ZIP 并完整解压，也可以[克隆源码](https://github.com/Erwin-lark/Novel-Studio.git)。在解压目录或仓库根目录任选对应方式启动。

| Platform / 平台 | Start / 启动 |
| --- | --- |
| macOS | `python3 app.py` or / 或 `sh Start.command` |
| Windows | `py -3 app.py` or / 或 `Start.bat` |
| Linux | `python3 app.py` |

The launcher opens a private session in the default browser on a random loopback port. Keep the terminal running. The printed address alone does not sign you in. If the browser did not open, stop with Ctrl+C and restart in a desktop session with a default browser configured. Reuse the same data folder to reopen your projects.

启动器在本机回环地址的随机端口启动服务，并自动为默认浏览器建立会话。请保持终端运行。仅访问终端中的地址无法登录。如果浏览器没有打开，请用 Ctrl+C 停止服务，配置桌面环境的默认浏览器后重新启动。沿用相同的数据目录即可继续编辑。

## Make a book · 制作书籍

1. **Start or resume.** On 我的书架, choose 导入 or drag in one TXT, EPUB or project backup. Double-click or press Enter to open a book. Select multiple books with ⌘/Ctrl-click, Shift-click or taps. Use 选择 to select all current results or clear the selection. 导出 downloads the selected confirmed books as a ZIP of individual EPUBs. Find sorting, cover view and deletion under 更多. Check the names, IDs and count before deleting. Undo immediately or restore later via 更多 → 最近删除, even after restarting. This removes only the selected project identities and keeps imported source files and downloaded exports. For an authorized public chapter or contents URL, choose 采集小说 in the sidebar. Search by book or author. Reopening a book restores this tab’s last included chapter, then falls back to the position saved with this project. Use 合并书籍 on the shelf for a new anthology. To append to the open project, choose 目录 → 添加内容.

   **开始或继续。** 在「我的书架」点「导入」，或拖入一个 TXT、EPUB 或项目备份。双击或按回车打开书籍。按住 ⌘、Ctrl 或 Shift 点选多本，触屏可逐本轻点。「选择」可全选当前结果或取消选择。「导出」将所选已确认的书分别制成 EPUB，打包下载 ZIP。「更多」可排序、切换封面视图，或核对书名、编号和数量后移入「最近删除」。可立即撤销，也可重启后从「更多 → 最近删除」恢复。删除只按所选项目身份处理，保留导入源文件和已下载文件。侧栏「采集小说」接收获授权的公开章节页或目录页地址。可搜索书名或作者。重开书籍时优先回到当前标签页上次查看且仍纳入成书的章节，其次使用项目保存的阅读位置。要另建合订本，点书架的「合并书籍」。要向当前项目追加内容，点「目录 → 添加内容」。

2. **Review the collection.** Downloads run in the background. Reopen 采集记录 to check progress or retry a failed job. In the plan, preserve the numbered references, edit titles, move complete rows and review cleanup decisions. Run 重新校对, then 加入当前项目. The editor receives the chapters directly. Reapplying skips previously collected bodies with the same trimmed text, preserving your edits. A changed body can become a new chapter, so inspect possible duplicates before export.

   **核对采集。** 网页在后台下载。从「采集记录」查看进度或重试。校对方案中保留段落编号，修改标题、整行调整顺序，核对删除或保留的清理项。点「重新校对」再点「加入当前项目」，章节直接进入编辑区。再次加入时会跳过首尾去空白后正文完全相同的采集内容，保留人工修改。网页正文变化可能形成新章，导出前请检查疑似重复项。

3. **Edit and arrange.** TXT import detects headings such as 第一卷, 序章 and 番外. Use 整理章节 (章节 on phones) to split, merge, move, group or exclude entries. Progress counts included chapters with content. Edit plain paragraphs directly and press Ctrl/Cmd+S or click 待保存. The editor protects formatted text, images, links and footnotes. Switch between 书稿 and 预览 to see the rendered chapter.

   **编辑与编排。** TXT 导入会识别「第一卷」「序章」「番外」等标题。点「整理章节」（窄屏下为「章节」）分章、合并、移动、分卷或排除。进度只统计已纳入且有正文的章。直接编辑普通段落，按 Ctrl/Cmd+S 或点「待保存」。富文本、插图、链接和脚注受保护。在「书稿」和「预览」之间切换可核对成书效果。

   **Format a selection.** Select text in one or more editable paragraphs. Right-click inside the selection, Control-click on Mac or press Shift+F10. Use the arrow keys and Enter to choose an action, or Escape to return. Shift+right-click opens the system menu. A check means the entire selection has that style. A dash means part of it does. Use ⌘ (Ctrl on Windows/Linux) with B, I, U, Shift+X or backslash for bold, italic, underline, strikethrough or clear. Alignment affects the selected paragraphs. 本章排版 opens settings for this chapter. Formatting saves a revision you can undo and redo. EPUB keeps the formatting and TXT contains plain text.

   **选区排版。** 在一个或多个可编辑段落中选字，在选区内右键、Mac 上按住 Control 点按，或按 Shift+F10。用方向键和回车选择，Esc 返回，Shift + 右键打开系统菜单。勾号表示全部选中文字已应用该样式，短横表示部分已应用。按 ⌘（Windows/Linux 用 Ctrl）配合 B、I、U、Shift+X 或反斜杠，可加粗、倾斜、加下划线、加删除线或清除文字格式。对齐作用于所选段落，「本章排版」打开当前章的设置。格式保存为可撤销、重做的修订版。EPUB 保留格式，TXT 只含纯文本。

4. **Set the design.** Use 排版 to choose an EPUB template and sample, set book defaults or override individual chapter styles. Use 书籍 for metadata and a PNG or JPEG cover. Shelf illustrations are placeholders. Switching tools, chapters or returning to the shelf saves changed fields. If saving fails, your draft stays open. Retry or download the draft text in the editor before reloading. Escape closes a dialog or tool.

   **设置版式。** 在「排版」选择模板 EPUB 与样本，修改全书默认值或单章样式。在「书籍」填写资料或上传 PNG、JPEG 封面。书架占位图案不写入书中。切换工具、换章或返回书架时会保存已改动的字段。保存失败时保留草稿，可修正重试，在书稿中还可下载草稿文字。按 Escape 关闭弹窗或工具。

5. **Review and export.** Open 核对与导出 to review counts, excluded entries, possible duplicates and resource errors. Fix blocking errors, then confirm and download EPUB or TXT. Changes invalidate confirmation. A `.epubstudio` backup restores as a separate project and includes the source material, template, covers and current edits. Keep it private. Undo history, collection jobs and Agent settings stay on the server.

   **核对与导出。** 在「核对与导出」查看统计、排除项、疑似重复内容与资源错误。处理阻止导出的错误后，确认并下载 EPUB 或 TXT。修改后需重新确认。`.epubstudio` 备份会恢复为独立项目，含原始素材、模板、封面与当前修改，请妥善保管。撤销历史、采集任务与 Agent 设置留在服务器端。

**Batch export on Mac and Web.** Select books on the shelf and choose **导出**. For each pending book, choose **核对**, inspect the report and chapters, then confirm that revision. Collection review covers the import plan. A saved change requires fresh confirmation. Export all confirmed books together or start with those already confirmed. Keep the list open to retry only unfinished books. Mac saves individual EPUBs and numbers duplicate filenames. Web downloads a ZIP for each export.

**Mac 和网页批量导出。** 在书架选书，点 **导出**。点待确认书籍旁的 **核对**，检查报告和章节后逐本确认。采集时核对的是导入方案，保存修改后也需重新确认书稿。可全部确认后一起导出，也可先导出已确认的书。在当前清单中重试只处理未完成的书。Mac 逐本保存 EPUB，遇到同名文件自动编号。网页每次导出下载一个 ZIP。

**Default export location.** Open **设置** to choose a **默认导出位置**. On Mac, the system folder panel authorizes read and write access only to the chosen folder and persists per local user across restarts; single-book and batch EPUB exports write there without overwriting existing files, while **另选位置导出** / **另选文件夹导出** and clearing the setting restore the save panel. On Web, browsers that support directory read/write authorization store the handle locally per browser profile and workspace for single-book EPUB and batch ZIP exports, and fall back to normal browser downloads when unsupported or cleared. Cancelling or denying permission keeps the previous setting, and folder access stays independent of manuscript confirmation.

**默认导出位置。** 在 **设置** 中可配置 **默认导出位置**。Mac 通过系统文件夹选择器仅授予所选目录的读写权限，按本机用户跨重启保存；单本和批量导出 EPUB 优先写入该位置并对同名文件自动编号，不覆盖已有文件，也可随时 **另选位置导出**、**另选文件夹导出** 或清除设置恢复逐次选择。网页版在支持目录读写授权的浏览器中按浏览器配置与工作区隔离保存授权，兼容单本 EPUB 与批量 ZIP，不支持或清除时沿用浏览器默认下载。取消或拒绝授权会保留原设置，目录授权与书稿核对确认相互独立。

## Combine books · 合页合订

1. On the Mac shelf choose **合并书籍**. The File and context menus use the same selection. Start empty or select books with ⌘ or Shift. On the Web shelf choose **合并书籍**. Use **添加书籍** to mix shelf projects, local TXT, reflowable EPUB, project backups and unprotected MOBI files. MOBI requires Calibre. Each upload is limited to 100 MiB and a session to 30 inputs and 1 GiB of staged data.

   在 Mac 书架点 **合并书籍**，也可从「文件」或右键菜单进入。可直接开始，也可先用 ⌘ 或 Shift 多选。网页版点书架上的 **合并书籍**。用「添加书籍」混合选择书架项目、本地 TXT、可重排 EPUB、项目备份和无 DRM 的 MOBI 文件。MOBI 需要 Calibre。单次上传最多 100 MiB，书单最多 30 份来源，展开后上限 1 GiB。

2. Enter the new title and author. Drag rows or tab to **上移** or **下移** and press Space. Remove or retry failed sources. Repeated filenames are distinguished by an identifier. The default keeps each source’s styles and uses the built-in layout for TXT. To unify the layout, choose a book as the template. Clear **同时收录模板正文** to borrow only its layout. Include at least two books. The first available source cover is used. Change it later in **书籍信息**.

   填写新书书名和作者。拖动书名，或用 Tab 选中「上移」「下移」后按空格。读取失败可移除、重选或重试。同名来源可按标识区分。默认保留各书样式，TXT 使用简洁排版。需要统一排版时，选一本书作为模板。取消勾选「同时收录模板正文」即可只借用排版。至少收录两本书。优先取首个可用来源封面，可在「书籍信息」更换。

3. Choose **预览目录与正文**. Inspect the order, chapter preview and warnings. Return to adjust, cancel to discard the temporary copy or choose **生成合订本** to create one editable shelf project. A shelf input uses its saved edition, including edits and included content. Each book has a top-level group. Original projects and files stay independent. An unresolved link blocks generation. If a shelf input changed, remove and add it again. Sessions expire after one idle hour. Retry an interrupted save in the same window, or check the shelf if the service restarted.

   点 **预览目录与正文**，逐章核对顺序、预览和来源提示。可返回调整或取消并丢弃临时稿。点 **生成合订本** 会在书架新建一个可编辑项目。书架来源使用已保存成书，带入修改和已收录内容。每本书保留一层书名目录。原项目和源文件独立保存。引用缺失需修复后再试，原书发生修改时请移除后重选。会话闲置一小时后到期。保存中断可在原窗口重试，服务重启后先到书架核对。

4. Open the result. On Mac drag chapters between or onto entries, or use **整理章节** to move, split, merge adjacent chapters from one source, group or exclude. Use **添加内容** to append TXT or EPUB to this project. In **排版** choose **借用 EPUB 排版** to replace the template. Choose **核对与导出** to inspect the sources and full outline, then confirm the current revision and save the EPUB. In compact Mac windows, find additional tools under **更多操作**.

   打开合订本。在 Mac 上可把卷章拖到其他目录项之间或其中，也可点 **整理章节** 移动层级、分章、合并同一来源的相邻章节、建立分组或排除。用 **添加内容** 向本项目追加 TXT 或 EPUB。可在「排版」中选「借用 EPUB 排版」更换模板。点 **核对与导出** 检查来源和完整目录，确认当前修订后保存 EPUB。Mac 窄窗下，其他工具在 **更多操作** 中。

## Transfer a layout · 排版迁移

1. Choose **我的书架 → 排版迁移**. Pick a shelf project or a local EPUB. Choose **仅迁移样式** to apply a style sample and keep each target’s cover and metadata. Choose **完整套用母版** to use the master’s cover, publication pages and book details for the whole batch. Review the source, title, author and page roles before continuing. Both modes run locally without an Agent.

   在 **我的书架 → 排版迁移** 选书架项目或本地 EPUB。选 **仅迁移样式**，可使用项目版式、单章设置或样式样本，保留目标书封面与资料。选 **完整套用母版**，整批沿用母版封面、附页和书籍资料。请先核对来源、书名、作者和每页用途。两种模式均在本机处理，无需配置 Agent。

2. Select shelf books or local TXT, reflowable EPUB and unprotected MOBI files. Use **添加书籍** to mix sources. Select a title to preview its chapters. Remove entries or replace files. Check detected TXT headings. Text without headings stays in one section. Use **章节** in the new project to split or merge sections.

   勾选书架项目或多选本地 TXT、可重排 EPUB 和无 DRM 的 MOBI，可用 **添加书籍** 混合来源。点书名逐章预览，移除或重选文件。TXT 按标题识别卷章，未识别出标题时保留为一个正文节点。可在新书的 **章节** 工具中校对、分章和合并。

3. Confirm once to create separate **迁移版** projects. Each has a unique project and publication ID. Full editions include the target title on the shelf. Repeated titles receive numbered labels. Select **编辑**, **下载** or **下载全部 ZIP**. The ZIP contains a numbered EPUB per successful item. Download before closing the batch. For later changes, reopen the new project and export from **核对与导出**.

   一次确认逐本生成独立 **迁移版**，保留原书。项目和出版物均有独立标识。完整套用的新书在书架上附带目标书名，同名版本自动编号。可逐本 **编辑** 或 **下载**，也可在关闭清单前 **下载全部 ZIP**。压缩包中每本成功的新书各有一个带编号的 EPUB。后续修改请在书架重开新书，从 **核对与导出** 重新导出。

Stop after the current book, resume later items in the same window or select the failure count to retry a specific item. If a source project changed during preview, start a fresh batch. Closing the dialog discards pending previews and keeps completed projects. Sessions expire after an hour of inactivity. Each batch allows 30 books, 100 MiB per upload and 1 GiB of staged project data. Books run sequentially. Allow extra disk space for conversion and ZIP downloads.

可在当前书处理完后停止，在同一窗口继续后续项目。点击失败数量定位原因，逐本重试。预览期间原项目发生变化时，请重新选择最新版本。关闭清单会放弃待处理的预览，已完成的项目保留在书架。闲置一小时后会话过期。每批最多 30 本，每个上传文件上限 100 MiB，暂存项目总量上限 1 GiB。程序逐本处理，转换和打包还需预留磁盘空间。

### Full master · 完整套用母版

For reflowable EPUBs, use the original file when available or the project’s current saved rendering. A restored backup may offer only the saved rendering. **保留封面、保留前页、保留后页** copy the selected pages, including their text. Mark story pages as **卷页版型** or **章页版型**, or skip them. Volume and chapter layouts repeat independently in reading order. Preview the retained pages, new contents and chapters before confirming. Recognized standalone target publication pages are listed as excluded. They can be re-enabled in the new project.

可重排 EPUB 可选原始文件或项目当前保存的成书。恢复的项目备份可能只有当前成书可用。**保留封面、保留前页、保留后页** 会复制对应页面及其文字。母版正文页请选择 **卷页版型**、**章页版型** 或 **跳过**。卷、章分别按阅读顺序循环套用。确认前可预览保留页、新目录和章节。已识别的目标书独立出版附页会列为排除项，可在新项目中重新勾选。

The renderer reuses XHTML containers, classes, local CSS, fonts, ornaments and common paragraph and divider structures. It rebuilds links and navigation from the target. Best results use one heading and a flow of p paragraphs per chapter. Multi-column flows, several headings per page, unusual drop caps, complex navigation, page lists, private metadata and reader overrides can change the result. Verify the preview. MOBI chapter boundaries depend on Calibre’s conversion. If a mapping fails, adjust page roles, simplify the source or select **仅迁移样式**. Active content is removed. Missing or remote dependencies, unsafe CSS and mixed prose and navigation can block full transfer.

沿用母版 XHTML 容器、类、本地 CSS、字体、装饰和常见段落与分隔符结构，按目标书重建链接和目录。每章一个标题、正文使用 p 段落的效果最好。多栏、同页多标题、特殊首字、复杂目录、页码表、专有资料和阅读器自定义设置可能产生差异，请核对预览。MOBI 分章取决于 Calibre 转换结果。无法套用时可修改页面用途、简化母版或改选 **仅迁移样式**。程序会移除活动内容，遇到缺失或外部依赖、不安全样式或目录与正文混排时可能阻止完整套用。

### Style sample · 仅迁移样式

The profile maps common CSS tags, classes and inline styles to volume headings, chapter headings, paragraphs and existing dividers. It replaces chapter overrides and transfers supported spacing, indentation, alignment, size, weight, generic font families, colors and borders. Small local PNG ornaments are optional. Inspect them before enabling. Master text, metadata, cover, remote assets, scripts and embedded fonts stay out of the profile. Complex selectors, fixed layouts and proprietary metadata may not transfer.

根据常见标签、类选择器和行内样式，分别提取卷标题、章标题、段落和已有分隔符的排版，替代目标书原有的单章设置。支持常用行段距、缩进、对齐、字号、字重、通用字体族、颜色及边框。可选用本地非交错 RGB 或 RGBA 小型 PNG 装饰，限 512 × 96 像素和 256 KiB 以内，请检查图案。版式不含母版正文、书籍信息、封面、远程素材、脚本或嵌入字体。复杂选择器、固定版式及专有元数据不在映射范围内。

### Optional MOBI converter · 可选 MOBI 转换器

Install [Calibre](https://calibre-ebook.com/download) on the server. Its separately installed [GPL converter](https://github.com/kovidgoyal/calibre/blob/master/LICENSE) runs locally with a temporary profile. The server checks the system command path and standard macOS and Windows locations. For a custom location set `NOVEL_EBOOK_CONVERT` to the absolute executable path in the server environment and restart. Run `ebook-convert --version` as the service account to check access. Tested with Calibre 9.21.0 and synthetic MOBI 6 and KF8 files. Each conversion has a 120 second timeout. If unavailable, convert to EPUB locally first. TXT and EPUB work without Calibre.

请在运行服务的电脑上单独安装 [Calibre](https://calibre-ebook.com/download)。程序以临时配置在本机调用其 [GPL 许可转换器](https://github.com/kovidgoyal/calibre/blob/master/LICENSE)，发布包不包含 Calibre 代码。服务会检查系统命令搜索路径和 macOS、Windows 常见安装位置。自定义位置请在服务环境中把 `NOVEL_EBOOK_CONVERT` 设为转换器可执行文件的绝对路径后重启。可用服务账号运行 `ebook-convert --version` 检查。实测为 Calibre 9.21.0 和合成 MOBI 6、KF8 文件。单本转换限时 120 秒。未安装时可先在本机转换为 EPUB。TXT 和 EPUB 无需 Calibre。

## Optional Agent · 可选助手

Open **Agent → 设置**. Enter a compatible HTTPS API base address such as `https://api.example.org/v1` or its full `/chat/completions` endpoint, the model name and, if required, a key. HTTP is accepted only for a loopback gateway on the server. 保存并测试 saves the settings and sends a small connection check. Enter a new key to replace it, or use 移除密钥 or 清空设置. Changing the endpoint drops the old key.

打开 **Agent → 设置**，输入兼容 OpenAI Chat Completions 的 HTTPS API 地址，例如 `https://api.example.org/v1` 或完整的 `/chat/completions` 端点，填写模型名及服务所需的密钥。仅服务器的本机回环网关允许 HTTP。「保存并测试」会保存设置并发送简短连接测试。可填写新密钥替换，也可选择「移除密钥」或「清空设置」。更换地址不会沿用旧密钥。

**保存并测试** keeps the result in the settings dialog until you close it or change an input. If the connection fails after saving, check the message, correct the settings and retry. Close the dialog to return to your book or shelf.

**保存并测试** 会在设置窗口内显示结果，直到关闭窗口或修改输入。保存成功但连接失败时，可按提示调整设置后重试。关闭窗口即可回到原来的书稿或书架。

Ask a question about the current scope or request an edit. Replies are read-only. For follow-ups the editor keeps up to three question-and-answer pairs in memory and sends them with the next message. **新对话**, switching books or chapters, changing scope or editing the manuscript clears that context. Edit proposals still require your review.

可以针对当前范围提问，也可以发送修改指令。问答只读。编辑器在内存中保留最近三轮问答，随下一条消息一起发送。点击 **新对话**、切换书籍或章节、更改范围或编辑书稿都会清除上下文。修改提案仍需核对并确认。

The gateway receives your request, the scoped outline, style settings, candidate headings and site notices, and any explicitly selected passage. Review its data policy before sending. Keys are held in a private plaintext `settings.json` on the server. The UI reads only the address, model and whether a key exists. Use one private instance and data directory per user.

网关会收到指令、范围内的目录、排版设置、候选标题和站点提示，以及明确选中的文字。发送前请了解服务商的数据处理方式。密钥以明文保存在服务器私有的 `settings.json` 中，页面读取设置时只能获得地址、模型和密钥是否存在。请为每位用户分配独立实例与数据目录。

| Scope / 范围 | Example / 指令示例 |
| --- | --- |
| Book / 全书 | 按正文中的卷章标题分章；合并前两章；把第一章到第三章分为“第一卷”；把第三章的排版套用到全书 |
| Chapter / 当前章节 | 把行距调整为 2.4；找出并删除本章的站点广告 |
| Selection / 选中文字 | 从选中文字的开头分章 |

Send one instruction at a time. Use **+** to select a chapter, sample or template as the formatting source, or supply a cover. The Agent can also arrange the outline, use book details you type, and open the export review. Press Enter to send, Shift+Enter for a line break. Inspect the before and after values and check individual changes before applying. You can discard or undo them. Proposals expire after 30 minutes or a project change. A request for line spacing alone filters out other formatting fields. Cancel a pending request or switch chapters to ignore a late reply.

每次发送一条指令。用 **+** 选择章节、样本或模板作为排版来源，或上传备用封面。Agent 还可安排目录层级和顺序、使用你提供的书籍资料、打开导出核对。按 Enter 发送，Shift+Enter 换行。核对修改前后差异，逐项勾选后应用，也可放弃或撤销。提案在 30 分钟后或项目修改后失效。单独要求调整行距时会过滤其他排版字段。取消请求或切换章节后，迟到的回复会被忽略。

The server accepts only supported production operations. It checks source positions and the saved revision. Automatic removal is limited to recognizable standalone site notices. Adjacent leaf chapters from the same source can be merged. The Agent cannot write new prose or supply replacement text, custom CSS, executable commands or arbitrary deletions. Manual editing is always available.

服务器仅接受支持的制书操作，核对原文位置和修订版。自动去噪限于可识别的独立站点提示。合并限于同一来源的相邻末级章节。Agent 无法撰写新正文、提供替换文案、提交自定义 CSS、执行命令或任意删除内容。可随时手动编辑。

## Private web deployment · 私有网页部署

Run the same app behind an authenticated HTTPS reverse proxy on the same machine. Use a dedicated service account and a persistent, user-only data directory. The example assumes an existing TLS virtual host for `books.example.org` and an existing password file. Generate the proxy token and a matching Nginx include in a private directory accessible only to the service and proxy administrators. Keep both files outside the checkout.

在同一台机器上用带身份认证的 HTTPS 反向代理运行同一个程序。使用专用服务账号和仅该用户可访问的持久数据目录。示例假设已有 `books.example.org` 的 TLS 虚拟主机和密码文件。在仅服务和代理管理员可访问的私有目录生成代理令牌和匹配的 Nginx 配置片段，两份文件均放在仓库以外。

```sh
python3 - <<'PY'
import os, secrets
from pathlib import Path
os.umask(0o077)
private = Path('/etc/novel-studio')
private.mkdir(mode=0o700, exist_ok=True)
token = secrets.token_urlsafe(32)
with (private / 'proxy-token').open('x') as f:
    f.write(token)
with (private / 'studio-header.conf').open('x') as f:
    f.write('proxy_set_header X-Studio-Proxy ' + token + ';\n')
PY
```

Run the server from the app folder. The account must have read access to the token and write access to the data directory. Set the origin to the exact public scheme, host and optional port. The path prefix goes in `--base-path`.

从程序目录运行服务。运行账号需要读取令牌和写入数据目录的权限。公网源地址填写准确的协议、域名和可选端口，路径前缀单独用 `--base-path` 指定。

```sh
python3 app.py --no-browser --listen 127.0.0.1 --port 8780 \
  --public-origin https://books.example.org --base-path /studio \
  --proxy-token-file /etc/novel-studio/proxy-token \
  --data-dir /var/lib/novel-studio
```

Place this location inside the HTTPS server block. The proxy authenticates the browser, replaces the proxy header and keeps the path prefix. Visit `https://books.example.org/studio/`. All authenticated requests to this instance share one workspace and gateway configuration.

把以下配置放入 HTTPS 虚拟主机。代理负责验证浏览器身份、覆盖代理请求头，并保留路径前缀。访问 `https://books.example.org/studio/`。同一实例中通过身份验证的访问者共享工作区与网关配置。

```nginx
location /studio/ {
    auth_basic "Novel Studio";
    auth_basic_user_file /etc/novel-studio/users;
    client_max_body_size 350m;
    proxy_read_timeout 180s;
    proxy_set_header Host $http_host;
    proxy_set_header Authorization "";
    include /etc/novel-studio/studio-header.conf;
    proxy_pass http://127.0.0.1:8780;
}
```

## Storage and limits · 存储与限制

**Upgrading the Web edition.** Save edits in every tab, finish reviewing any collection plan and stop the old instance. Back up each user’s whole private data directory. Unpack the new ZIP separately and launch it with the same OS user and data directory. Use absolute paths for custom directories. Check the shelf, trash and Agent settings before retiring the old code. If startup fails, stop the new instance and reopen the old program on that directory.

**Web 换版。** 保存各标签页的修改，完成分章方案校对并停止旧实例。分别备份每位用户的完整私有数据目录。把新版 ZIP 解压到另一目录，使用原系统用户和原数据目录启动。自选位置请用绝对路径。核对书架、最近删除和 Agent 设置后再移除旧程序。若启动失败，停止新版，用旧程序重开原目录。

| Platform / 平台 | Default directory / 默认目录 |
| --- | --- |
| macOS | `~/Library/Application Support/Novel Studio` |
| Windows | `%LOCALAPPDATA%\Novel Studio` |
| Linux | `$XDG_DATA_HOME/novel-studio` or / 或 `~/.local/share/novel-studio` |

Use `--data-dir` or `EPUB_STUDIO_DATA` to select a different private location. Stop the app before copying the full directory. It includes `projects/`, `collections/`, optional gateway settings and private runtime files. Keep these outside any public web root and version control. Projects retain up to 40 undo steps. The collector keeps its downloaded sources and jobs locally.

可通过 `--data-dir` 或 `EPUB_STUDIO_DATA` 指定其他私有目录。复制整个目录前请停止服务。目录内含 `projects/`、`collections/`、可选网关设置和私有运行文件，请放在公开网站目录和版本管理范围之外。项目最多保留 40 步撤销记录，采集任务与来源也保存在数据目录中。

The web collector handles public HTML on ports 80 and 443. Login, browser cookies and arbitrary JavaScript rendering are unsupported. For an optional HTTP CONNECT proxy, set `NOVEL_HTTP_PROXY` to a proxy address without credentials before startup. The collector requires public DNS answers and checks redirect destinations. Site layouts vary, so inspect the result. Use only material you are entitled to process and redistribute, including templates, fonts and artwork.

网页采集支持 80 和 443 端口公开的 HTML，无法使用登录状态、浏览器 Cookie 或执行任意网页脚本。需要 HTTP CONNECT 代理时，在启动前将 `NOVEL_HTTP_PROXY` 设为不含凭据的代理地址。采集器要求 DNS 解析为公网地址，并检查重定向目标。站点结构各异，请核对结果。请确保有权处理和分发相应内容，包括模板、字体和插画。

For a direct HTTPS request on port 443, if the system returns only benchmarking addresses (198.18.0.0/15) for a public hostname, the Mac and Web collectors query Cloudflare DNS over HTTPS for that hostname alone. Both IPv4 and IPv6 answers must pass the public address checks. The collector connects to a verified public IP, checks the peer and validates the original hostname’s TLS certificate. If verification fails, check the URL and retry. A single post with a heading and a dedicated plain-text block can appear as one selectable page.

Mac 与 Web 直接读取 443 端口的 HTTPS 网页时，如果系统仅为公开域名返回基准测试网段（198.18.0.0/15）的地址，采集器会只将域名发给 Cloudflare 的加密 DNS 服务核实。IPv4 与 IPv6 结果都须通过公网地址检查。采集器直连核实后的公网 IP，核对连接对端并验证原域名的 HTTPS 证书。核实失败时请检查网址后重试。带标题和独立纯文本正文区的单篇帖子可作为一页勾选采集。

Use reflowable, unencrypted EPUB files. ZIP imports allow up to 350 MiB expanded, 40 MiB per entry and 20,000 entries. Complex styles may render differently in other readers. The built-in checks cover content, navigation and references. For distribution, also check the final book with [EPUBCheck](https://www.w3.org/publishing/epubcheck/).

请使用未加密的可重排 EPUB。压缩包解压后总量上限为 350 MiB，单个文件上限为 40 MiB，最多 20,000 个文件。复杂样式在不同阅读器中可能有显示差异。内置核对涵盖正文、导航和引用。分发前也可用 [EPUBCheck](https://www.w3.org/publishing/epubcheck/) 校验成书。

## Development and releases · 开发与发布

### Repository map · 仓库目录

```text
app.py, agent.py, books.py, ...   Python application modules (kept at root for direct launch)
workspace.py                      Shared book operations for desktop and Web
web/static/                       Shared editor resources packaged locally on Mac
macos/                            Native window, Sparkle updater, DMG build and rehearsal
tests/                            Offline unittest suite
release.py                        Deterministic ZIP preparation and publishing
README.md                         Download, usage and deployment guide
RELEASE.md                        Current release notes
LICENSE                           MIT license
THIRD_PARTY_NOTICES.md            Icon credits and third-party terms
Start.command / Start.bat         Desktop launchers
```

The app modules stay at the repository root so `python3 app.py`, both launchers and the self-hosted command remain unchanged. Tests use `tests/` and are discovered with the command below.

From a source checkout, run the offline tests below. With Node.js, Playwright and Chromium available, run `node tests/collection.cjs` for the headless append and retry regression. Tests use synthetic books and a loopback mock gateway.

从源码仓库执行以下离线测试。如已安装 Node.js、Playwright 和 Chromium，可用 `node tests/collection.cjs` 无头复测追加采集和重试。测试使用合成书籍和本机模拟网关。

Run `node tests/format.cjs` with Playwright Chromium or `node tests/format.cjs webkit` with Playwright WebKit to test selection and formatting.

安装 Playwright 的 Chromium 或 WebKit 后，分别运行 `node tests/format.cjs` 或 `node tests/format.cjs webkit` 复测选区与排版。

```sh
python3 -m unittest discover -s tests -v
node --check web/static/app.js
node --check web/static/format.js
node --check web/static/transfer.js
```

Before each release, run `python3 tests/upgrade.py OLD_DIR NEW_DIR` on the unpacked Web downloads. Supply more directories in version order to test multiple upgrades. Run the [desktop checks](macos/README.md) for each client too. The rehearsal uses two disposable homes, different private settings and same-title books. It compares API results and SHA-256 for each saved file across restart, forced exit, fallback and retry.

每次发布前，对已解压的 Web 发行包执行 `python3 tests/upgrade.py 旧版目录 新版目录`。可按版本顺序追加目录验证连续换版。各客户端还要执行[桌面验收](macos/README.md)。演练使用两个临时用户目录、不同的个人设置和同名书，逐项比对重启、强制退出、回退及重试前后的接口结果和所有持久文件的 SHA-256。

Submit changes through a pull request. For each verified change, update `RELEASE.md` in the PR, then build a release from the merged main commit with Git and an authenticated GitHub CLI. Choose `patch`, `minor` or `major` based on the size of the change. From v1.2.3 these produce v1.2.4, v1.3.0 and v2.0.0 respectively. The initial major release is v1.0.0.

通过拉取请求提交修改，在 PR 中更新 `RELEASE.md`。每完成并验证一项修改后，使用 Git 和已登录的 GitHub CLI，从合并后的 main 提交制作正式版。小补丁、中型修改和大型修改分别使用 `patch`、`minor` 和 `major`。以 v1.2.3 为例，依次得到 v1.2.4、v1.3.0 和 v2.0.0。首个大版本为 v1.0.0。

```sh
python3 release.py major
```

For a Mac release, follow the direct or Developer ID commands in [the Mac guide](macos/README.md). The command below publishes Web only.

发布 Mac 版时，按 [Mac 指南](macos/README.md) 选择独立签名更新或 Developer ID 流程。下例仅发布 Web 版。

Preparation reads the highest numeric stable release and builds a ZIP from a fixed list of committed files. It prints the version, commit, SHA-256 and path. Extract the ZIP into a clean directory and verify launch, save, reopen and export. Once authorized to publish, supply those exact values with the same increment level.

准备命令按数字读取最高正式版本，从已提交的指定文件生成 ZIP，输出版本、提交、SHA-256 和路径。在干净目录中解压，验证启动、保存、重开与导出。获准发布后，沿用相同的增量类型并传入刚验证的三个值。

```sh
python3 release.py major --web-only --publish VERIFIED_COMMIT --version VERIFIED_VERSION --sha256 VERIFIED_SHA256
```

Publishing checks for a clean checkout at the current remote main commit, rebuilds the package and compares the checksum. It stops on a conflicting tag or draft. A retry of the same published commit rechecks the existing release and downloaded ZIP. The launch package omits developer tools and tests.

发布时检查本地工作区干净且与远端 main 提交一致，重新生成安装包并比较校验值。遇到冲突标签或草稿时停止。对同一已发布提交重试会复核现有版本与下载文件。运行包只含运行所需文件和说明，开发工具与测试在源码仓库中。

[MIT license](LICENSE) · [MIT 许可证](LICENSE) · [Lucide and Feather notices / 图标许可与署名](THIRD_PARTY_NOTICES.md)
