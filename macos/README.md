# Mac distribution · Mac 发行

Build on Apple silicon with current Xcode command line tools, Python 3.9+, Git and GitHub CLI. The script verifies the pinned SHA-256 for CPython 3.13.18 and, for builds with in-app updates, Sparkle 2.11.1 before extraction. The app targets macOS 13+ on arm64. Run commands from the repository root.

在 Apple 芯片 Mac 上使用新版本 Xcode 命令行工具、Python 3.9+、Git 和 GitHub CLI 构建。脚本从上游获取 CPython 3.13.18，支持应用内更新的构建还会获取 Sparkle 2.11.1，均核对固定的 SHA-256 后再解包。应用目标平台为 macOS 13+ arm64。以下命令在仓库根目录执行。

The packager scales the transparent artwork in `macos/Studio.png` directly to standard 1× and 2× icon sizes, then assembles `Studio.icns` using iconutil. Check Finder and the Dock before and after updating. Verify **Agent 对话** from the library with zero, one and multiple selections and from a narrow editor. With an isolated gateway check settings return, scope, retry, proposal review, undo and switching books.

打包工具将透明原稿 `macos/Studio.png` 直接缩放为标准 1× 和 2× 图标，用 iconutil 合成为 `Studio.icns`。升级前后在访达和程序坞检查图标。书架空选、单选、多选及窄窗编辑器都要测试 **Agent 对话**。用隔离网关验证设置返回、作用范围、重试、核对提案、撤销与切书。

AppKit owns the window, toolbar, menu commands, library table, chapter outline, search and file panels. WebKit hosts the manuscript, EPUB preview, inspector forms, Agent and task dialogs. The Mac build appends a small bridge and stylesheet only to its bundled copy. Commands and shortcuts use the editor’s existing save, validation and revision logic. A private service runs on an ephemeral loopback port and exits when the app closes its pipe.

AppKit 负责窗口、工具栏、菜单命令、书架列表、卷章树、搜索与系统文件面板。WebKit 承载正文、EPUB 预览、检查器表单、Agent 和任务对话框。只在 Mac 包内附加通信脚本和样式。菜单和快捷键复用编辑器的保存、核对与修订逻辑。本地服务使用随机回环端口，应用关闭管道时服务退出。

## Manual Mac downloads · Mac 手动更新版

Use a clean checkout. Select the release version explicitly. This mode packages the pinned Python runtime, uses a stable `.Preview` bundle identifier and signs locally with an ad hoc identity. The manual build contains the manual update dialog and a fixed link to this repository’s Releases page. Sparkle, update feeds and signing keys are excluded.

使用干净检出并明确指定版本。此模式打包固定版本的 Python 运行环境，使用以 `.Preview` 结尾的独立稳定标识和本地临时签名。手动更新版内置手动更新说明及指向本仓库发布页的固定链接，不包含 Sparkle、更新清单或签名密钥。

```sh
python3 -m macos.package v1.2.1 --preview
cd dist/MacPreview/v1.2.1
shasum -a 256 -c Novel-Studio-v1.2.1-arm64.sha256
hdiutil verify Novel-Studio-v1.2.1-arm64.dmg
```

Verify **Novel-Studio.app** and its embedded Python components on the mounted image. Copy the app to an isolated Applications folder, eject, and launch the copy. Verify the shelf, an anthology export, Agent and **手动更新…**. Test first launch with download quarantine and record Gatekeeper’s decision separately from code integrity. The app is unnotarized and Gatekeeper may block it. [Installation instructions](../README.md#mac-manual-updates--mac-手动更新版)

核对镜像内的 **Novel-Studio.app** 和内置 Python 组件，将应用复制到隔离的 Applications 目录，推出镜像后启动副本。验证书架、合订导出、Agent 和 **手动更新…**。使用带下载隔离标记的副本检查首次启动，分别记录 Gatekeeper 评估和签名完整性。此版未经公证，Gatekeeper 可能阻止打开。[安装说明](../README.md#mac-manual-updates--mac-手动更新版)

Both channels use the same DMG filename. Keep manual builds in `dist/MacPreview/<tag>/` and signed updates in `dist/Mac/<tag>/`. Publish one Mac channel per tag. The manual build prints the planned DMG and checksum links under `https://github.com/Erwin-lark/Novel-Studio/releases/download/<tag>/`. For older downloads, use the names listed on that release.

两个通道的 DMG 同名。手动版输出到 `dist/MacPreview/<标签>/`，签名更新版输出到 `dist/Mac/<标签>/`。每个标签只发布一种 Mac 版本。手动版构建完成后会输出发布时使用的镜像和校验文件链接。旧版以对应发布页所列文件为准。

For a public manual download, build again from the approved merged source. Record that exact commit and verify the new files. Check the current release, tag and existing assets before attaching just the manual DMG and its matching checksum with `gh release upload`. Publish the manual installation steps, source revision and signing status alongside the download. Preserve Web assets, existing tags and signed update channels. Download anonymously, check the digest and repeat the installation test.

公开手动版须从已批准合并的源码重新构建，记录准确提交并验证新产物。先核对目标发布、标签和已有资产，再使用 `gh release upload` 仅附加手动版 DMG 和对应校验文件。在下载处标明手动安装步骤、源码提交和签名状态。保留 Web 资产、现有标签和签名更新通道，匿名下载后复核哈希并重复安装测试。

## Candidate rehearsal · 候选版演练

Use a free high loopback port and a fresh output folder. Both ad hoc builds share a random candidate identifier, isolated Application Support directory and an ephemeral Ed25519 key pair. The private seed stays in memory and expires with this build process. The two apps trust only their pair's signed feed and images. Build a new pair to repeat from a clean shelf. Keep candidates local.

选择空闲的本机高位端口和新的输出目录。两个临时签名的版本共用随机候选标识、独立的 Application Support 目录和临时 Ed25519 密钥对。私钥种子只存在于本次构建进程的内存中。两个应用只信任该组签名的清单及镜像。重新构建一组即可从空书架开始。候选版仅供本机测试。

```sh
python3 -m macos.package v1.2.0 --candidate-pair v1.2.1 --port 61787 --output dist/rehearsal
python3 -m http.server 61787 --bind 127.0.0.1 --directory dist/rehearsal/v1.2.1
```

1. In Finder open the first DMG, copy the app to a new `dist/Applications/` folder, eject and open the copy. On an empty shelf run the command below in another terminal. It exercises TXT and EPUB import, chapter editing, backup restore, trash recovery, full layout transfer, preview, EPUB export and a synthetic offline Agent configuration via the installed server.

   用访达打开第一个 DMG，将应用复制到新建的 `dist/Applications/`，推出镜像并打开副本。在空书架上用另一终端执行以下命令，通过安装包内的服务验证 TXT 与 EPUB 导入、编辑、备份恢复、最近删除恢复、完整套用母版、预览、EPUB 导出及模拟离线 Agent 设置。

   ```sh
   python3 -m macos.smoke seed dist/Applications/Novel-Studio.app dist/evidence
   ```

2. Quit and reopen. Check **我的书架** for four books. Open **山海来信**, append **升级前的草稿** to the first paragraph and leave it unsaved. Choose **Novel-Studio → 检查更新…**. Close to defer or cancel during download and verify the draft survives. Check again, install, restart and confirm that the shelf reopens. Run the verification command and check both exported EPUBs with EPUBCheck.

   退出重开，确认「我的书架」有四本书。打开《山海来信》，在正文第一段末尾追加「升级前的草稿」，保留待保存状态。选择「Novel-Studio → 检查更新…」。关窗延后或在下载中取消，确认草稿仍在。再次检查、安装、重启，确认回到书架。执行验证命令，再用 EPUBCheck 校验两份成书。

   ```sh
   python3 -m macos.smoke verify dist/Applications/Novel-Studio.app dist/evidence
   codesign --verify --deep --strict dist/Applications/Novel-Studio.app
   ```

3. For failure cases stop the test server, or serve a disposable copy of the second directory with a byte changed in its XML or DMG. Check that retry works after restoring the original. Serve the first directory to the newer app to check downgrade refusal.

   测试失败路径时可停止测试服务器，或在第二版目录的副本中改动 XML 或 DMG 的一个字节。恢复原文件后重试。让新版读取第一版目录以检查拒绝降级。

For UI regression testing, import an additional synthetic TXT with Finder and an EPUB using ⌘O. Search, select multiple books and restore them after removal. Double-click to edit, switch chapters, exercise undo and redo before and after saving, change a layout value, compare preview and export, and reopen the saved book. Check wide, narrow, light and dark windows and repeat after the update. Use a temporary destination for all exports.

界面回归测试时，用访达另行导入模拟 TXT，再用 ⌘O 导入 EPUB。搜索、多选，删除后恢复。双击编辑，切换卷章，在保存前后分别撤销与重做。修改排版，比较预览和导出结果，重开已保存作品。检查宽窄窗口与深浅色，在更新后复查。所有导出均使用临时目录。

For anthology acceptance, select two saved books and choose **合页 · 合并书籍**. Add a local EPUB with the same filename, chapter headings, image names and note anchors as one saved input, but different prose. Check reorder, removal, a broken file and retry. Cancel a preview before generating a fresh copy. Reopen and edit the result. Export it through the system panel, compare every chapter, image and footnote target with the inputs, and run EPUBCheck. Include the new project in the upgrade comparison.

合订验收时，在书架多选两本书，点 **合页 · 合并书籍**。加入一份与其中一本原书文件名、章名、图片名及脚注锚点都相同而正文不同的本地 EPUB。核对调整顺序、移除、损坏文件和重试。先取消一次预览，再生成合订本。重开并编辑新书，通过系统面板导出，逐章核对正文、图片和脚注目标，运行 EPUBCheck。升级前后还需比对新项目。

## Production channel · 正式通道

Use an existing Developer ID Application signing identity, an authorized notarytool Keychain profile and a dedicated production Sparkle key stored under account `Novel-Studio-production`. Configure `NOVEL_DEVELOPER_ID` and `NOVEL_NOTARY_PROFILE` in the private build environment. The release script looks up the public key with `generate_keys -p` and signs through Keychain. Provision and back up that key separately before the first release. Keep the same key across releases. Feed signature expiration is disabled. [Sparkle signing guide](https://sparkle-project.org/documentation/)

使用已有的 Developer ID Application 身份、已授权的 notarytool 钥匙串配置和专用正式 Sparkle 密钥。密钥在钥匙串中的账户名为 `Novel-Studio-production`。在私有构建环境中设置 `NOVEL_DEVELOPER_ID` 和 `NOVEL_NOTARY_PROFILE`。脚本以 `generate_keys -p` 读取公钥，通过钥匙串签名。首次发行前单独配置并备份正式密钥，后续沿用同一把密钥。签名校验失败不会随时间自动放宽。[Sparkle 签名说明](https://sparkle-project.org/documentation/)

On clean merged main, update the bilingual notes through the PR, prepare the Web ZIP and use its exact tag for the Mac build. Build numbers are `major × 10000 + minor × 100 + patch` with minor and patch in 0–99. The packager signs nested code, notarizes and staples the app, repeats for the DMG, then signs the DMG enclosure and XML with Sparkle. Both signatures, the mounted app, architecture, commit and checksums are verified before publishing.

通过 PR 更新双语说明。在合并后的干净 main 上先准备 Web ZIP，取其准确版本号构建 Mac 版。构建号为 `主版本 × 10000 + 次版本 × 100 + 补丁号`，次版本及补丁号取 0–99。构建器签署嵌套代码，对应用和 DMG 依次签名、公证并装订票据，随后用 Sparkle 签署 DMG 和 XML。发布前复核两份签名、挂载后的应用、架构、提交及校验值。

```sh
python3 release.py minor
python3 -m macos.package v1.2.0
python3 release.py minor --version v1.2.0 --mac dist/Mac/v1.2.0 --mac-sha256 MAC_SET_SHA256
```

After authorizing the release and testing those exact assets, append `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256` to the last command. GitHub CLI stages the Web ZIP, DMG, `mac-arm64.sha256` and `mac-arm64.xml` together, then publishes and downloads them for comparison. Use the existing Web-only commands for ZIP releases. A conflicting draft or tag requires inspection before retrying.

获准发布且实测这些文件后，在最后一条命令末尾追加 `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256`。GitHub CLI 将 Web ZIP、DMG、`mac-arm64.sha256` 和 `mac-arm64.xml` 一起上传后发布，再逐个回下载比对。仅发行 ZIP 时沿用原网页命令。标签或草稿冲突时先核查再重试。

The Sparkle updater selects the highest stable numeric tag with the exact DMG and `mac-arm64.xml`. It skips drafts, prereleases, Web-only releases and manual downloads with a versioned `.sha256` file. The app constructs URLs under `https://github.com/Erwin-lark/Novel-Studio/releases/download/<tag>/`. Sparkle checks the signed feed, app identifier, platform, build and signed archive before installation. GitHub rate limits and unavailable networks can delay checks. The candidate branch of this logic is compiled only into local builds.

Sparkle 更新检查按数字选择同时带有对应 DMG 和 `mac-arm64.xml` 的最高正式版本，跳过草稿、预发布、仅含 Web 的版本及附带同名 `.sha256` 的手动版。应用在 `https://github.com/Erwin-lark/Novel-Studio/releases/download/<tag>/` 下构造下载地址。安装前核对签名清单、应用标识、平台、构建号及镜像签名。GitHub 限流及断网会影响检查，可稍后重试。候选源逻辑仅编译进本地测试版。
