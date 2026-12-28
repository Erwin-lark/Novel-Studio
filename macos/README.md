# Mac distribution · Mac 发行

Build on Apple silicon with current Xcode command line tools, Python 3.9+, Git and GitHub CLI. The script verifies the pinned SHA-256 for CPython 3.13.18 and, for builds with in-app updates, Sparkle 2.11.1 before extraction. The app targets macOS 13+ on arm64. Run commands from the repository root.

在 Apple 芯片 Mac 上使用新版本 Xcode 命令行工具、Python 3.9+、Git 和 GitHub CLI 构建。脚本从上游获取 CPython 3.13.18，支持应用内更新的构建还会获取 Sparkle 2.11.1，均核对固定的 SHA-256 后再解包。应用目标平台为 macOS 13+ arm64。以下命令在仓库根目录执行。

The packager scales the transparent artwork in `macos/Studio.png` directly to standard 1× and 2× icon sizes, then assembles `Studio.icns` using iconutil. Check Finder and the Dock before and after updating. Verify **Agent 对话** from the library with zero, one and multiple selections and from a narrow editor. With an isolated gateway check settings return, scope, retry, proposal review, undo and switching books.

打包工具将透明原稿 `macos/Studio.png` 直接缩放为标准 1× 和 2× 图标，用 iconutil 合成为 `Studio.icns`。升级前后在访达和程序坞检查图标。书架空选、单选、多选及窄窗编辑器都要测试 **Agent 对话**。用隔离网关验证设置返回、作用范围、重试、核对提案、撤销与切书。

AppKit owns the window, toolbar, menu commands, library table, chapter outline, search and file panels. WebKit hosts the manuscript, EPUB preview, inspector forms, Agent and task dialogs. The Mac build appends a small bridge and stylesheet only to its bundled copy. Commands and shortcuts use the editor’s existing save, validation and revision logic. The editor loads bundled resources from `studio://app/`. Private stdin/stdout pipes connect it to the packaged Python engine. The shelf lock also protects the same data from older clients.

AppKit 负责窗口、工具栏、菜单命令、书架列表、卷章树、搜索与系统文件面板。WebKit 承载正文、EPUB 预览、检查器表单、Agent 和任务对话框。只在 Mac 包内附加通信脚本和样式。菜单和快捷键复用编辑器的保存、核对与修订逻辑。编辑器通过 `studio://app/` 读取包内资源，使用应用专有的标准输入输出管道连接随包 Python 引擎。书架锁兼容旧客户端。

## Desktop contract for macOS, Windows and Linux · 桌面客户端规范与验收

Ship a local runtime, editor resources and a private data root outside the installation. Use in-process calls or inherited IPC, isolate each shelf with an exclusive lock, and reuse `workspace.py`. Opening the library and local production must work with no Web installation, server, browser, listener, authentication, external Python, NAS or network. Allow outbound connections only for requested features. Collection runs the bundled parser against public source pages with destination checks on every hop. Keep jobs, drafts, settings and backups local. Resume safely after interruption and verify each signed upgrade before replacement.

随客户端分发运行环境和编辑资源，数据独立保存在安装目录之外。通过进程内调用或继承的私有 IPC 复用 `workspace.py`，每个书架独占写锁。启动与本地制书须独立于 Web 安装、服务、浏览器、监听端口、登录、外置 Python、NAS 和网络。仅按需联网，内置解析器直接采集公开书源，逐跳核验目标。采集记录、草稿、配置和备份保存在本地。中断后可恢复，升级替换前核验签名。

Test a separately identified, isolated installation with synthetic data and a process-level network restriction. Check cold launch, second open, a competing lock, interrupted startup, interrupted edits and retry, alongside a separate Web instance. Record the executable, process ancestry, listeners and outbound destinations with personal data removed. With connectivity, preview and select authorized chapters, stop, retry, proofread and verify deduplication. Offline, combine the result with TXT and EPUB, change text and metadata, transfer layout, reopen and compare the outline, text, images, links and both exports. Run EPUBCheck. Test update cancellation, corrupt input, rollback protection, restart and shelf continuity. Use headless tests or offscreen views by default. Run interactive installation, failure and Sparkle dialog tests in a separate graphical login session. Background launch alone can still display modal alerts on an active desktop.

用独立标识、隔离安装目录、合成数据和进程级网络限制验收。检查冷启动、重复打开、书架锁冲突、启动及编辑中断后的重试、与独立 Web 并存。脱敏记录程序路径、进程关系、监听和请求目标。联网预览、选择并采集已获授权的章节，测试停止、重试、校对和去重。离线合并采集结果与 TXT、EPUB，修改正文和资料、迁移排版，重开比对目录、正文、图片、链接及两种导出，运行 EPUBCheck。验证升级取消、篡改、回退保护、重启和数据沿用。默认使用无头测试或离屏视图。安装、故障和 Sparkle 弹窗等交互验收须在独立图形登录会话进行。仅后台启动仍可能在使用中的桌面弹出模态框。

## Direct Sparkle updates · 现有书架的应用内更新

Use **--direct** for the Apple silicon edition that continues the manual v1.2.2 and v1.2.3 shelf. Users install this build once and choose **Novel-Studio → 检查更新…** thereafter. The identifier remains `com.github.erwin-lark.NovelStudio.Preview`. The app and DMG use ad hoc code signing and have no Apple notarization. Gatekeeper may block launch. Sparkle separately requires the same trusted Ed25519 key for the appcast and the DMG, including before extraction. The feed is bound to the bundle ID. Signature errors never expire and key rotation is disabled. [Sparkle security settings](https://sparkle-project.org/documentation/customization/#security-settings) · [Apple first launch](https://support.apple.com/en-us/102445)

选择 **--direct**，让 Apple 芯片版沿用 v1.2.2 和 v1.2.3 手动版书架。用户换装一次，此后选择 **Novel-Studio → 检查更新…**。应用标识保持 `com.github.erwin-lark.NovelStudio.Preview`。应用和镜像采用临时签名，未经 Apple 公证，Gatekeeper 可能阻止首次启动。Sparkle 另行要求用同一可信 Ed25519 密钥签署清单与镜像，解包前先验签。清单绑定应用标识，签名失败不会过期，禁止轮换密钥。[Sparkle 安全设置](https://sparkle-project.org/documentation/customization/#security-settings) · [Apple 首次打开说明](https://support.apple.com/zh-cn/102445)

**Owner setup, once.** Use the pinned Sparkle tools fetched by the local rehearsal. Verify the archive digest against `macos/package.py` before extracting. On the owner’s signing Mac, provision and securely back up a dedicated Keychain key with `bin/generate_keys --account Novel-Studio-direct`. Run the public lookup below. Keep its 64-character fingerprint as `NOVEL_DIRECT_KEY_SHA256` in the private build environment across releases. If lookup fails, stop and recover the original key. Loss of this key requires another trusted manual installation. [Sparkle signing guide](https://sparkle-project.org/documentation/#eddsa-ed25519-signatures)

**机主一次性准备。** 使用本地演练下载的固定版 Sparkle 工具，解压前对照 `macos/package.py` 核实压缩包摘要。由机主在签名机上用 `bin/generate_keys --account Novel-Studio-direct` 配置专用钥匙串密钥并安全备份。运行下方只读公钥查询，长期将 64 位指纹保存在私有构建环境变量 `NOVEL_DIRECT_KEY_SHA256`。若查询失败，先恢复原密钥。密钥遗失将需要重新手动安装可信版本。[Sparkle 签名指南](https://sparkle-project.org/documentation/#eddsa-ed25519-signatures)

```sh
bin/generate_keys --account Novel-Studio-direct -p | python3 -c 'import base64, hashlib, sys; k=base64.b64decode(sys.stdin.read().strip(), validate=True); assert len(k)==32; print(hashlib.sha256(k).hexdigest())'
```

On clean merged main, use the tag printed by the Web build. The commands below use an example version. The third command verifies the mounted app, commit, architecture, public key, URL, signatures and digests. Use the printed **Mac asset set SHA256**, which covers both DMG and XML. Verify the exact files and installation before publication.

在干净的已合并 main 上，以 Web 构建给出的版本号替换下例版本。第三条命令核实挂载后的应用、提交、架构、公钥、下载地址、签名及摘要。传入构建器输出的 **Mac asset set SHA256**，它同时覆盖 DMG 与 XML。发布前核验这些文件和实际安装。

```sh
python3 release.py minor
python3 -m macos.package v1.3.0 --direct
python3 release.py minor --version v1.3.0 --mac-direct dist/MacDirect/v1.3.0 --mac-sha256 MAC_SET_SHA256
```

When authorized, append `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256` to the last command. The draft must match the ZIP, `SHA256SUMS`, `Novel-Studio-v1.3.0-arm64.dmg`, its matching `.sha256` and `mac-direct-arm64.xml` before publication. The direct updater selects the highest stable numeric release with all three Mac files. It skips drafts, prereleases, manual downloads, Developer ID and Web-only releases. Publish with `--web-only` for an intentional Web-only update. Use a single Mac channel per tag.

获准后在最后一条命令追加 `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256`。发布前核对草稿中的 ZIP、`SHA256SUMS`、`Novel-Studio-v1.3.0-arm64.dmg`、同名 `.sha256` 及 `mac-direct-arm64.xml`。更新器按版本数字选择三项 Mac 文件齐全的最高稳定版本，跳过草稿、预发布、旧手动版、Developer ID 版和仅 Web 版。有意单独发布 Web 时指定 `--web-only`。每个标签仅使用一个 Mac 通道。

## Manual Mac downloads · Mac 手动更新版

For historical compatibility testing only, `--preview` builds the old manual dialog and two files in `dist/MacPreview/`. Its DMG shares the direct filename but lacks Sparkle. The release command rejects these pairs.

旧版兼容性测试可用 `--preview`，在 `dist/MacPreview/` 生成带手动更新对话框的历史版本及两份文件。镜像与新版同名，缺少 Sparkle，发布命令会拒绝这一组文件。

## Candidate rehearsal · 候选版演练

For every desktop release, including future Windows and Linux clients, run the two-profile check against the actual previous engine and the candidate. For Mac use `python3 tests/upgrade.py OLD.app NEW.app` on closed copies with matching bundle IDs. Use a separate run per channel. The pair builder below packages the same source twice. Include a released build or prepare candidates from distinct commits to cover version differences.

每次发布桌面端（包括后续 Windows 和 Linux 客户端），用真实前版引擎和候选版执行双用户验收。Mac 使用相同应用标识的已关闭副本，执行 `python3 tests/upgrade.py 旧版.app 新版.app`。各渠道单独验收。下方成对构建命令用同一份源码打包两次，跨版验收需纳入实际发行包或用不同提交分别构建候选版。

The rehearsal starts only the bundled engines. It uses synthetic books, a simulated collection site and two private homes. It checks ordered shelves, deleted projects, Agent settings, chapter edits and layout, history, sources, exports, merged and transferred books and reviewed plans. Compare the reported manifest hashes with each profile’s own baseline. Runtime tokens and locks expire. Check native preferences, unsaved edits, the installer and restart separately in the isolated session below.

脚本只运行包内引擎，使用合成书稿、模拟书源和两个独立临时用户目录，核对书架顺序、最近删除、Agent 设置、正文与排版、历史、来源、导出、合订本、迁移版和已校对方案。各用户分别与自身基准清单哈希比较。运行令牌和锁随进程失效。原生偏好、待保存编辑、安装器及重启还需在下文所述的隔离会话中单独验收。

Use a free high loopback port and a fresh output folder. Both ad hoc builds share a random candidate identifier, isolated Application Support directory and an ephemeral Ed25519 key pair. The private seed stays in memory and expires with this build process. The two apps trust only their pair's signed feed and images. Build a new pair to repeat from a clean shelf. Keep candidates local.

选择空闲的本机高位端口和新的输出目录。两个临时签名的版本共用随机候选标识、独立的 Application Support 目录和临时 Ed25519 密钥对。私钥种子只存在于本次构建进程的内存中。两个应用只信任该组签名的清单及镜像。重新构建一组即可从空书架开始。候选版仅供本机测试。

```sh
python3 -m macos.package v1.3.0 --direct --candidate-pair v1.3.1 --port 61787
python3 -m macos.smoke serve dist/MacDirectRehearsal/v1.3.1
```

1. In Finder open the first DMG, copy the app to a new `dist/Applications/` folder, eject and keep the copy closed. Run the command below on an empty test shelf. It exercises TXT and EPUB import, chapter editing, backup restore, trash recovery, full layout transfer, preview, EPUB export and a synthetic offline Agent configuration through the installed engine’s private pipes.

   用访达打开第一个 DMG，将应用复制到新建的 `dist/Applications/`，推出镜像，保持副本关闭。用另一终端执行以下命令，在空白测试书架上通过包内引擎私有管道验证 TXT 与 EPUB 导入、编辑、备份恢复、最近删除恢复、完整套用母版、预览、EPUB 导出及模拟离线 Agent 设置。

   ```sh
   python3 -m macos.smoke seed dist/Applications/Novel-Studio.app dist/evidence
   ```

2. Open the copy. Check **我的书架** for four books. Open **山海来信**, append **升级前的草稿** to the first paragraph and leave it unsaved. Choose **Novel-Studio → 检查更新…**. Close to defer or cancel during download and verify the draft survives. Check again, install, restart and confirm that the shelf reopens. Quit the updated app, run the verification command and check both exported EPUBs with EPUBCheck.

   打开副本，确认「我的书架」有四本书。打开《山海来信》，在正文第一段末尾追加「升级前的草稿」，保留待保存状态。选择「Novel-Studio → 检查更新…」。关窗延后或在下载中取消，确认草稿仍在。再次检查、安装、重启，确认回到书架。退出新版，执行验证命令，再用 EPUBCheck 校验两份成书。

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

## Developer ID channel · Developer ID 公证通道

Use an existing Developer ID Application signing identity, an authorized notarytool Keychain profile and a dedicated production Sparkle key stored under account `Novel-Studio-production`. Configure `NOVEL_DEVELOPER_ID` and `NOVEL_NOTARY_PROFILE` in the private build environment. The release script looks up the public key with `generate_keys -p` and signs through Keychain. Provision and back up that key separately before the first release. Keep the same key across releases. Feed signature expiration is disabled. [Sparkle signing guide](https://sparkle-project.org/documentation/)

使用已有的 Developer ID Application 身份、已授权的 notarytool 钥匙串配置和专用正式 Sparkle 密钥。密钥在钥匙串中的账户名为 `Novel-Studio-production`。在私有构建环境中设置 `NOVEL_DEVELOPER_ID` 和 `NOVEL_NOTARY_PROFILE`。脚本以 `generate_keys -p` 读取公钥，通过钥匙串签名。首次发行前单独配置并备份正式密钥，后续沿用同一把密钥。签名校验失败不会随时间自动放宽。[Sparkle 签名说明](https://sparkle-project.org/documentation/)

On clean merged main, update the bilingual notes through the PR, prepare the Web ZIP and use its exact tag for the Mac build. Build numbers are `major × 10000 + minor × 100 + patch` with minor and patch in 0–99. The packager signs nested code, notarizes and staples the app, repeats for the DMG, then signs the DMG enclosure and XML with Sparkle. Both signatures, the mounted app, architecture, commit and checksums are verified before publishing.

通过 PR 更新双语说明。在合并后的干净 main 上先准备 Web ZIP，取其准确版本号构建 Mac 版。构建号为 `主版本 × 10000 + 次版本 × 100 + 补丁号`，次版本及补丁号取 0–99。构建器签署嵌套代码，对应用和 DMG 依次签名、公证并装订票据，随后用 Sparkle 签署 DMG 和 XML。发布前复核两份签名、挂载后的应用、架构、提交及校验值。

```sh
python3 release.py minor
python3 -m macos.package v1.2.0
python3 release.py minor --version v1.2.0 --mac dist/Mac/v1.2.0 --mac-sha256 MAC_SET_SHA256
```

After authorizing the release and testing those exact assets, append `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256` to the last command. GitHub CLI stages the Web ZIP, DMG, `mac-arm64.sha256` and `mac-arm64.xml` together, then publishes and downloads them for comparison. Include --web-only for ZIP-only releases. A conflicting draft or tag requires inspection before retrying.

获准发布且实测这些文件后，在最后一条命令末尾追加 `--publish VERIFIED_COMMIT --sha256 WEB_ZIP_SHA256`。GitHub CLI 将 Web ZIP、DMG、`mac-arm64.sha256` 和 `mac-arm64.xml` 一起上传后发布，再逐个回下载比对。仅发行 ZIP 时指定 --web-only。标签或草稿冲突时先核查再重试。

The Sparkle updater selects the highest stable numeric tag with the exact DMG and `mac-arm64.xml`. It skips drafts, prereleases, Web-only releases and manual downloads with a versioned `.sha256` file. The app constructs URLs under `https://github.com/Erwin-lark/Novel-Studio/releases/download/<tag>/`. Sparkle checks the signed feed, app identifier, platform, build and signed archive before installation. GitHub rate limits and unavailable networks can delay checks. The candidate branch of this logic is compiled only into local builds.

Sparkle 更新检查按数字选择同时带有对应 DMG 和 `mac-arm64.xml` 的最高正式版本，跳过草稿、预发布、仅含 Web 的版本及附带同名 `.sha256` 的手动版。应用在 `https://github.com/Erwin-lark/Novel-Studio/releases/download/<tag>/` 下构造下载地址。安装前核对签名清单、应用标识、平台、构建号及镜像签名。GitHub 限流及断网会影响检查，可稍后重试。候选源逻辑仅编译进本地测试版。
