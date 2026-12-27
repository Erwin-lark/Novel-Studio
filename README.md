# Novel Studio · 合页

Turn a web serial, TXT file or reflowable EPUB into a finished book in one browser workspace. Review the chapters, edit prose by hand, apply typography, then export EPUB or TXT. The interface is in Chinese.

在同一个网页工作台中采集连载或导入 TXT、可重排 EPUB，核对章节，手动编辑正文，调整排版，再导出 EPUB 或 TXT。界面使用中文。

## Start locally · 本地启动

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

1. **Start or resume.** On 我的书架, choose 导入书籍 or drag in one TXT, EPUB or project backup. For an authorized public chapter or contents URL, choose 网页采集. Search by book or author. Reopening a book restores the last included chapter visited in this tab. To combine books, open its 目录 and choose 添加内容.

   **开始或继续。** 在「我的书架」点「导入书籍」，或拖入一个 TXT、EPUB 或项目备份。「网页采集」接收获授权的公开章节页或目录页地址。可搜索书名或作者。在同一标签页重新打开书籍时，回到上次查看且仍纳入成书的章节。合书时从「目录」点「添加内容」。

2. **Review the collection.** Downloads run in the background. Reopen 采集记录 to check progress or retry a failed job. In the plan, preserve the numbered references, edit titles, move complete rows and review cleanup decisions. Run 重新校对, then 加入当前项目. The editor receives the chapters directly. Reapplying skips previously collected bodies with the same trimmed text, preserving your edits. A changed body can become a new chapter, so inspect possible duplicates before export.

   **核对采集。** 网页在后台下载。从「采集记录」查看进度或重试。校对方案中保留段落编号，修改标题、整行调整顺序，核对删除或保留的清理项。点「重新校对」再点「加入当前项目」，章节直接进入编辑区。再次加入时会跳过首尾去空白后正文完全相同的采集内容，保留人工修改。网页正文变化可能形成新章，导出前请检查疑似重复项。

3. **Edit and arrange.** TXT import detects headings such as 第一卷, 序章 and 番外. Use 整理章节 (章节 on phones) to split, merge, move, group or exclude entries. Progress counts included chapters with content. Edit plain paragraphs directly and press Ctrl/Cmd+S or click 待保存. The editor protects formatted text, images, links and footnotes. Switch between 书稿 and 预览 to see the rendered chapter.

   **编辑与编排。** TXT 导入会识别「第一卷」「序章」「番外」等标题。点「整理章节」（窄屏下为「章节」）分章、合并、移动、分卷或排除。进度只统计已纳入且有正文的章。直接编辑普通段落，按 Ctrl/Cmd+S 或点「待保存」。富文本、插图、链接和脚注受保护。在「书稿」和「预览」之间切换可核对成书效果。

4. **Set the design.** Use 排版 to choose an EPUB template and sample, set book defaults or override individual chapter styles. Use 书籍 for metadata and a PNG or JPEG cover. Shelf illustrations are placeholders. Switching tools, chapters or returning to the shelf saves changed fields. If saving fails, your draft stays open. Retry or download the draft text in the editor before reloading. Escape closes a dialog or tool.

   **设置版式。** 在「排版」选择模板 EPUB 与样本，修改全书默认值或单章样式。在「书籍」填写资料或上传 PNG、JPEG 封面。书架占位图案不写入书中。切换工具、换章或返回书架时会保存已改动的字段。保存失败时保留草稿，可修正重试，在书稿中还可下载草稿文字。按 Escape 关闭弹窗或工具。

5. **Review and export.** Open 核对与导出 to review counts, excluded entries, possible duplicates and resource errors. Fix blocking errors, then confirm and download EPUB or TXT. Changes invalidate confirmation. A `.epubstudio` backup restores as a separate project and includes the source material, template, covers and current edits. Keep it private. Undo history, collection jobs and Agent settings stay on the server.

   **核对与导出。** 在「核对与导出」查看统计、排除项、疑似重复内容与资源错误。处理阻止导出的错误后，确认并下载 EPUB 或 TXT。修改后需重新确认。`.epubstudio` 备份会恢复为独立项目，含原始素材、模板、封面与当前修改，请妥善保管。撤销历史、采集任务与 Agent 设置留在服务器端。

## Optional Agent · 可选助手

Open **Agent → 设置**. Enter a compatible HTTPS API base address such as `https://api.example.org/v1` or its full `/chat/completions` endpoint, the model name and, if required, a key. HTTP is accepted only for a loopback gateway on the server. 保存并测试 saves the settings and sends a small connection check. Enter a new key to replace it, or use 移除密钥 or 清空设置. Changing the endpoint drops the old key.

打开 **Agent → 设置**，输入兼容 OpenAI Chat Completions 的 HTTPS API 地址，例如 `https://api.example.org/v1` 或完整的 `/chat/completions` 端点，填写模型名及服务所需的密钥。仅服务器的本机回环网关允许 HTTP。「保存并测试」会保存设置并发送简短连接测试。可填写新密钥替换，也可选择「移除密钥」或「清空设置」。更换地址不会沿用旧密钥。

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
    proxy_read_timeout 90s;
    proxy_set_header Host $http_host;
    proxy_set_header Authorization "";
    include /etc/novel-studio/studio-header.conf;
    proxy_pass http://127.0.0.1:8780;
}
```

## Storage and limits · 存储与限制

| Platform / 平台 | Default directory / 默认目录 |
| --- | --- |
| macOS | `~/Library/Application Support/Novel Studio` |
| Windows | `%LOCALAPPDATA%\Novel Studio` |
| Linux | `$XDG_DATA_HOME/novel-studio` or / 或 `~/.local/share/novel-studio` |

Use `--data-dir` or `EPUB_STUDIO_DATA` to select a different private location. Stop the app before copying the full directory. It includes `projects/`, `collections/`, optional gateway settings and private runtime files. Keep these outside any public web root and version control. Projects retain up to 40 undo steps. The collector keeps its downloaded sources and jobs locally.

可通过 `--data-dir` 或 `EPUB_STUDIO_DATA` 指定其他私有目录。复制整个目录前请停止服务。目录内含 `projects/`、`collections/`、可选网关设置和私有运行文件，请放在公开网站目录和版本管理范围之外。项目最多保留 40 步撤销记录，采集任务与来源也保存在数据目录中。

The web collector handles public HTML on ports 80 and 443. Login, browser cookies and arbitrary JavaScript rendering are unsupported. For an optional HTTP CONNECT proxy, set `NOVEL_HTTP_PROXY` to a proxy address without credentials before startup. The collector requires public DNS answers and checks redirect destinations. Site layouts vary, so inspect the result. Use only material you are entitled to process and redistribute, including templates, fonts and artwork.

网页采集支持 80 和 443 端口公开的 HTML，无法使用登录状态、浏览器 Cookie 或执行任意网页脚本。需要 HTTP CONNECT 代理时，在启动前将 `NOVEL_HTTP_PROXY` 设为不含凭据的代理地址。采集器要求 DNS 解析为公网地址，并检查重定向目标。站点结构各异，请核对结果。请确保有权处理和分发相应内容，包括模板、字体和插画。

Use reflowable, unencrypted EPUB files. ZIP imports allow up to 350 MiB expanded, 40 MiB per entry and 20,000 entries. Complex styles may render differently in other readers. The built-in checks cover content, navigation and references. For distribution, also check the final book with [EPUBCheck](https://www.w3.org/publishing/epubcheck/).

请使用未加密的可重排 EPUB。压缩包解压后总量上限为 350 MiB，单个文件上限为 40 MiB，最多 20,000 个文件。复杂样式在不同阅读器中可能有显示差异。内置核对涵盖正文、导航和引用。分发前也可用 [EPUBCheck](https://www.w3.org/publishing/epubcheck/) 校验成书。

## Development and releases · 开发与发布

From a source checkout, run the offline tests below. Node.js is optional for checking JavaScript syntax. Tests use synthetic books and a loopback mock gateway.

从源码仓库执行以下离线测试。Node.js 仅用于检查 JavaScript 语法。测试使用合成书籍和本机模拟网关。

```sh
python3 -m unittest discover -v
node --check static/app.js
```

Submit changes through a pull request. For each verified change, update `RELEASE.md` in the PR, then build a release from the merged main commit with Git and an authenticated GitHub CLI. Choose `patch`, `minor` or `major` based on the size of the change. From v1.2.3 these produce v1.2.4, v1.3.0 and v2.0.0 respectively. The initial major release is v1.0.0.

通过拉取请求提交修改，在 PR 中更新 `RELEASE.md`。每完成并验证一项修改后，使用 Git 和已登录的 GitHub CLI，从合并后的 main 提交制作正式版。小补丁、中型修改和大型修改分别使用 `patch`、`minor` 和 `major`。以 v1.2.3 为例，依次得到 v1.2.4、v1.3.0 和 v2.0.0。首个大版本为 v1.0.0。

```sh
python3 release.py major
```

Preparation reads the highest numeric stable release and builds a ZIP from a fixed list of committed files. It prints the version, commit, SHA-256 and path. Extract the ZIP into a clean directory and verify launch, save, reopen and export. Once authorized to publish, supply those exact values with the same increment level.

准备命令按数字读取最高正式版本，从已提交的指定文件生成 ZIP，输出版本、提交、SHA-256 和路径。在干净目录中解压，验证启动、保存、重开与导出。获准发布后，沿用相同的增量类型并传入刚验证的三个值。

```sh
python3 release.py major --publish VERIFIED_COMMIT --version VERIFIED_VERSION --sha256 VERIFIED_SHA256
```

Publishing checks for a clean checkout at the current remote main commit, rebuilds the package and compares the checksum. It stops on a conflicting tag or draft. A retry of the same published commit rechecks the existing release and downloaded ZIP. The launch package omits developer tools and tests.

发布时检查本地工作区干净且与远端 main 提交一致，重新生成安装包并比较校验值。遇到冲突标签或草稿时停止。对同一已发布提交重试会复核现有版本与下载文件。运行包只含运行所需文件和说明，开发工具与测试在源码仓库中。

[MIT license](LICENSE) · [MIT 许可证](LICENSE) · [Lucide and Feather notices / 图标许可与署名](THIRD_PARTY_NOTICES.md)
