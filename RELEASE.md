## Novel-Studio · 合页

Upgrade by replacing the program and keeping each user’s existing shelf, Agent settings, drafts and collection history in the same private data directory.

升级时替换程序，沿用每位用户原有的私有数据目录，保留书架、Agent 设置、草稿和采集记录。

On Mac, the sidebar keeps your chosen width when you reopen the app or show the sidebar again.

在 Mac 上，重新打开应用或再次显示侧栏时，侧栏会保留你设置的宽度。

Mac and Web save the last selected chapter with each project. Earlier versions kept this position in the open tab. If a save loses its reply, retry the same edit in the open editor. The shelf can still open when a collection record is damaged. For a Web upgrade, save in every tab, stop the instance and open the new program with the same private data directory for each user.

Mac 与 Web 会在各项目下保存上次选择的章节。旧版仅在当前标签页记住位置。保存响应丢失时，请在原编辑器中重试同一修改。个别采集记录损坏时仍可打开书架。Web 换版前请保存各标签页的修改，停止实例，再用新版程序分别打开每位用户原来的私有数据目录。

The Mac toolbar uses evenly spaced controls. Look for **Agent** with the sparkle icon on Mac and Web. Collection cleanup history stays local when exporting EPUB, TXT or a project backup.

Mac 工具栏按钮等距排列，Mac 和网页版均可通过星芒图标旁的 **Agent** 打开对话。采集去噪明细仅保存在本地，导出 EPUB、TXT 或项目备份时会排除明细。

Open **噪声处理** in the editor to see the text removed during collection, grouped by chapter with counts and reasons. Restore a passage with **恢复原文** or select multiple items across chapters and choose **恢复所选**. If a location is unclear, select a paragraph and optionally a character position. Undo and redo apply to the batch and its status together. Older books show when a record is missing.

在编辑器中点 **噪声处理**，可按章节查看采集时移除的原文、数量和原因。点 **恢复原文** 可逐条放回书稿，也可按章或跨章勾选后点 **恢复所选**。位置不明确时可选择段落和段内位置。撤销和重做同时更新整批正文和恢复状态。旧书缺少可核对的记录时会显示提示。

The Mac and Web collection previews show character counts in smaller, lighter text beside chapter titles. Standalone forum edit notices at chapter ends now appear in the cleanup plan. Change **删除** to **保留** and choose **重新校对** to restore a notice. In an existing book, review the Agent’s proposed removals before applying them.

Mac 和网页版的采集预览在章名旁用较小、较浅的文字显示字数。章末独立的论坛编辑记录会列入去噪方案，默认删除。如需保留，将对应项改为 **保留**，再点 **重新校对**。已有书稿可通过 Agent 查看去噪提案，勾选后再应用。

The Mac client opens its local shelf directly. **采页 · 采集小说** reads a public index from its source, lets you select pages and preview the text, and saves an editable project after review. Merging, editing, layout and export work offline. If the engine is interrupted, keep the manuscript open, choose **重试** and save after checking your latest change.

Mac 客户端直接打开本地书架。**采页 · 采集小说** 直连原站读取公开目录，可选择页面、预览正文，核对后加入本地书稿。合书、编辑、排版和导出可离线使用。引擎中断时保留书稿窗口，点 **重试**，核对最后一次修改后保存。

When appending a URL, the editor keeps the target book and full address, including query parameters. After an interruption, open **采集记录** or retry progress for the existing task. Review the chapters before appending them at the end of the book. Use Undo to revert the addition.

向当前书追加网址时，编辑器保留目标书和含查询参数的完整地址。中断后可打开 **采集记录** 或重读现有任务的进度。核对章节后追加到书末，可撤销本次追加。

### In-app updates for the original Mac shelf · 原书架支持应用内升级

On Apple silicon with macOS 13+, look for the DMG, matching .sha256 and mac-direct-arm64.xml together. The app uses an ad hoc code signature and has no Apple notarization. Sparkle verifies the signed release notes and disk image with a separate pinned key.

Apple 芯片 Mac 需 macOS 13 或更高版本。请认准同时提供 DMG、同名 .sha256 和 mac-direct-arm64.xml 的版本。应用采用临时签名，未经 Apple 公证。Sparkle 使用独立的内置公钥验证更新说明与镜像签名。

For v1.2.2, v1.2.3 or another manual build, save your work and quit. Verify the downloaded DMG against the matching SHA-256, drag Novel-Studio.app into Applications, replace the old copy, eject and open the installed app. Check your shelf, drafts and settings. If the old name remains in the Dock, replace that shortcut. If macOS blocks first launch, follow Apple’s guidance for a trusted download.

从 v1.2.2、v1.2.3 等手动版升级，先保存并退出，核对下载镜像的 SHA-256，将 Novel-Studio.app 拖入「应用程序」替换旧版。推出镜像，从安装位置打开，核对书架、草稿和设置。若程序坞仍指向旧名称，请更新快捷方式。首次打开受阻时，请按 Apple 的可信下载指引操作。

From v1.3.0 or v1.3.1, save your work and use Novel-Studio → 检查更新… to compare versions and read the notes. Confirm the download, then install and restart. You can cancel or retry. A pending save or an open task can delay restart. Finish it and check again.

使用 v1.3.0 或 v1.3.1 时，请先保存，再从 Novel-Studio → 检查更新… 查看版本和说明，确认下载后点「安装并重启应用」。可取消或重试。若保存失败或操作尚未完成，请先处理，再检查更新。

### Bookshelf and editor · 书架与编辑器

Select text across editable paragraphs and right-click or Control-click on Mac. Apply bold, italic, underline or strikethrough, clear text formatting, align paragraphs or open chapter settings. Shift+F10 opens the same menu. You can undo and redo formatting, check it in preview and keep it in EPUB. TXT exports plain text.

在正文中选中文字，可跨段右键或在 Mac 上按住 Control 点按。可以加粗、倾斜、加下划线或删除线、清除文字格式、调整段落对齐，或打开本章排版。Shift+F10 也能打开菜单。格式可撤销、重做，预览与 EPUB 保留排版，TXT 导出纯文本。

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

[Apple’s first launch guide](https://support.apple.com/en-us/102445) · [Apple 首次启动指引](https://support.apple.com/zh-cn/102445)

### Web edition · 网页版

Save and stop the previous instance. Back up the data directory, extract the new ZIP to a separate folder and keep the same account and data path (including --data-dir or EPUB_STUDIO_DATA if configured). Install Python 3.9 or newer. Run `python3 app.py` on macOS or Linux, or `py -3 app.py` on Windows. The default browser opens automatically. The ZIP also includes `Start.command` and `Start.bat`. See the [README](https://github.com/Erwin-lark/Novel-Studio#readme) for data locations, authenticated HTTPS deployment, API configuration and limitations.

保存并停止旧实例。备份数据目录，将新版 ZIP 完整解压到新文件夹，沿用原账号和数据路径（包括已配置的 --data-dir 或 EPUB_STUDIO_DATA）。安装 Python 3.9 或更高版本。在 macOS 或 Linux 运行 `python3 app.py`，在 Windows 运行 `py -3 app.py`，程序自动打开默认浏览器。压缩包另附 `Start.command` 和 `Start.bat`。数据目录、HTTPS 身份认证部署、API 配置和限制详见 [README](https://github.com/Erwin-lark/Novel-Studio#readme)。

Verified on macOS with Chrome at desktop, tablet and mobile widths, synthetic books, a simulated website, a mock model gateway and an isolated HTTPS reverse proxy. Native Windows and Linux runs and live model behavior remain unverified.

已在 macOS 上使用 Chrome 桌面、平板及窄屏视口、合成书籍、模拟网站、本机模拟模型网关和隔离 HTTPS 反向代理验证。Windows 和 Linux 实机运行及真实模型表现尚未验证。
