#!/usr/bin/env python3
"""Local EPUB Studio web app. Run: python3 app.py [--no-browser]."""
from __future__ import annotations

import argparse
import hmac
import html
import json
import re
import os
import secrets
import signal
import shutil
import sys
import threading
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

from books import BookError, MAX_ARCHIVE, atomic_json
from agent import Agent
from gateway import Gateway
from novel_jobs import NovelJobs
from projects import Projects
from migration import LIMIT as TRANSFER_LIMIT, Migrations

HERE = Path(__file__).resolve().parent


def data_home():
    if os.environ.get("EPUB_STUDIO_DATA"):
        return Path(os.environ["EPUB_STUDIO_DATA"]).expanduser()
    if sys.platform == "win32":
        return Path(os.getenv("LOCALAPPDATA", str(Path.home()))) / "Novel Studio"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Novel Studio"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "novel-studio"


class Studio(ThreadingHTTPServer):
    daemon_threads = True
    label = "Novel Studio"

    def __init__(self, address, root, *, base_path="", public_origin=None, proxy_token=None, handler_class=None):
        base_path = base_path.rstrip("/")
        if not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*", base_path):
            raise BookError("访问路径只能包含字母、数字、下划线和短横线，例如 /epub。")
        if bool(public_origin) != bool(proxy_token):
            raise BookError("公网模式必须同时提供 HTTPS 入口地址和代理验证文件。")
        if public_origin:
            parsed = urlsplit(public_origin)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                    or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                    or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", parsed.netloc)):
                raise BookError("公网入口必须是完整 HTTPS 源地址，例如 https://tools.example.com。")
            public_origin = "https://" + parsed.hostname.lower() + (":" + str(parsed.port) if parsed.port and parsed.port != 443 else "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", proxy_token):
                raise BookError("代理验证文件格式无效，需至少 32 个 URL 安全字符。")
        elif address[0] not in {"127.0.0.1", "localhost", "::1"}:
            raise BookError("本机模式仅允许回环监听；对外监听需要配置受保护的 HTTPS 代理入口。")
        self.base_path, self.public_origin, self.proxy_token = base_path, public_origin, proxy_token
        super().__init__(address, handler_class or Handler)
        self.root = Path(root).resolve()
        self.projects = Projects(self.root / "projects")
        self.migrations = Migrations(self.projects)
        self.web_token = secrets.token_urlsafe(32)
        self.base_url = "http://127.0.0.1:" + str(self.server_port) + base_path
        self.gateway = Gateway(self.root)
        self.assistant = Agent(self.projects, self.gateway)
        self.jobs = NovelJobs(self.root / 'collections')

    def server_close(self):
        self.migrations.close()
        self.jobs.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version = "EPUBStudio/1.0"

    def log_message(self, fmt, *args):
        # Request paths may contain the one-time browser bootstrap token.
        pass

    def reply(self, data, status=200, media="application/json; charset=utf-8", filename=None):
        if isinstance(data, (dict, list)):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        elif isinstance(data, str):
            data = data.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", media)
        streaming = hasattr(data, 'read')
        self.send_header("Content-Length", str(os.fstat(data.fileno()).st_size if streaming else len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        if media.startswith("text/html") and not self.path.startswith("/api/"):
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-src 'self' blob:; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
        if filename:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename, safe=""))
        self.end_headers()
        if streaming:
            shutil.copyfileobj(data, self.wfile)
        else:
            self.wfile.write(data)

    def local_request(self):
        return (self.client_address[0] in {"127.0.0.1", "::1"}
                and self.headers.get("Host", "") in {"127.0.0.1:" + str(self.server.server_port), "localhost:" + str(self.server.server_port)})

    def authorized(self):
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if self.server.public_origin:
            expected_host = urlsplit(self.server.public_origin).netloc
            allowed_hosts = {expected_host}
            if ":" not in expected_host:
                allowed_hosts.add(expected_host + ":443")
            if host not in allowed_hosts or (origin and origin != self.server.public_origin):
                return False
            return hmac.compare_digest(self.headers.get("X-Studio-Proxy", ""), self.server.proxy_token)
        if not self.local_request():
            return False
        if origin and origin not in {"http://127.0.0.1:" + str(self.server.server_port), "http://localhost:" + str(self.server.server_port)}:
            return False
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except Exception:
            return False
        token = cookies.get("epub_studio")
        return bool(token and hmac.compare_digest(token.value, self.server.web_token))

    def body(self, raw=False, limit=None):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise BookError("无效请求长度。")
        if limit is None:
            limit = MAX_ARCHIVE if raw else 3 * 1024 * 1024
        if not 0 <= length <= limit:
            raise BookError("上传内容过大。")
        data = self.rfile.read(length)
        if len(data) != length:
            raise BookError("上传未完成，请重试。")
        return data if raw else json.loads(data or b"{}")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method):
        try:
            self.route(method)
        except BookError as exc:
            self.reply({"error": str(exc)}, 400)
        except (ValueError, KeyError, TypeError) as exc:
            self.reply({"error": "请求格式不正确。"}, 400)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            print("请求失败：" + type(exc).__name__, file=sys.stderr)
            self.reply({"error": "处理失败，请检查输入和保存位置。"}, 500)

    def route(self, method):
        parsed = urlsplit(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        prefix = self.server.base_path
        if prefix and path == prefix:
            self.send_response(308)
            self.send_header("Location", prefix + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if prefix:
            if not path.startswith(prefix + "/"):
                self.reply({"error": "地址不存在。"}, 404)
                return
            path = path[len(prefix):]
        if method == "GET" and path == "/healthz":
            if not self.local_request():
                self.reply({"error": "仅供容器健康检查。"}, 403)
                return
            self.reply({"status": "ok"})
            return
        if method == "GET" and path == "/" and query.get("key") and not self.server.public_origin:
            if not self.local_request() or not hmac.compare_digest(query["key"][0], self.server.web_token):
                self.reply("启动链接已失效，请重新双击启动器。", 403, "text/plain; charset=utf-8")
                return
            self.send_response(303)
            self.send_header("Set-Cookie", "epub_studio=" + self.server.web_token + "; HttpOnly; SameSite=Strict; Path=" + prefix + "/")
            self.send_header("Location", prefix + "/")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            return
        if path.endswith("/agent/tool") or not self.authorized():
            message = "请从已登录的 HTTPS 入口访问。" if self.server.public_origin else "请通过本机启动器打开 EPUB Studio。"
            self.reply({"error": message}, 403)
            return
        if method == "POST" and self.headers.get("X-Studio-Request") != "1":
            self.reply({"error": "无效的请求来源。"}, 403)
            return
        if method == "GET" and path in {"/", "/app.js", "/transfer.js", "/binding.js", "/style.css", "/favicon.svg"}:
            name = "index.html" if path == "/" else path[1:]
            media = "text/javascript; charset=utf-8" if name.endswith('.js') else {
                "index.html": "text/html; charset=utf-8", "style.css": "text/css; charset=utf-8",
                "favicon.svg": "image/svg+xml"}[name]
            content = (HERE / "web" / "static" / name).read_bytes()
            if name == "index.html":
                content = content.replace(b"__STUDIO_BASE__", html.escape(prefix, quote=True).encode())
            self.reply(content, media=media)
            return
        if path == '/api/settings':
            self.reply(self.server.gateway.public() if method == 'GET' else self.server.gateway.save(self.body()))
            return
        if path == '/api/settings/test' and method == 'POST':
            self.reply(self.server.gateway.test())
            return
        if path.startswith('/api/migration/'):
            op = path.split('/')[-1]
            params = {k: v[0] for k, v in query.items()}
            if (op in {'preview', 'download', 'archive', 'cover'}) != (method == 'GET'):
                raise BookError('无效的迁移请求。')
            payload = None
            if method == 'POST':
                payload = self.body(True, TRANSFER_LIMIT) if 'name' in params else self.body()
            result = self.server.migrations.action(op, params, payload)
            if op == 'preview':
                self.reply(result, media='application/xhtml+xml; charset=utf-8')
            elif op == 'cover':
                self.reply(result[0], media=result[1])
            elif op == 'download':
                file, name = result
                with file.open('rb') as stream:
                    self.reply(stream, media='application/epub+zip', filename=name)
            elif op == 'archive':
                with result:
                    self.reply(result, media='application/zip', filename='合页-排版迁移.zip')
            else:
                self.reply(result)
            return
        if path == '/api/import' and method == 'POST':
            self.reply(self.server.projects.create_from_file(self.body(True), query.get('name', [''])[0]))
            return
        if path == '/api/collections' and method == 'GET':
            active = {book['id'] for book in self.server.projects.list()}
            self.reply([j for j in self.server.jobs.list() if not j.get('project_id') or j['project_id'] in active])
            return
        if path == '/api/trash' and method == 'GET':
            self.reply(self.server.projects.list(deleted=True))
            return
        if path == "/api/projects":
            if method == "GET":
                self.reply(self.server.projects.list())
            else:
                self.reply(self.server.projects.create(self.body().get("title", "未命名作品")))
            return
        if path == "/api/txt-book" and method == "POST":
            self.reply(self.server.projects.create_from_txt(self.body(True), query.get("name", [""])[0]))
            return
        if path == "/api/restore" and method == "POST":
            self.reply(self.server.projects.restore(self.body(True)))
            return
        parts = path.strip("/").split("/")
        if len(parts) < 3 or parts[:2] != ["api", "projects"]:
            self.reply({"error": "地址不存在。"}, 404)
            return
        project_id = parts[2]
        action = "/".join(parts[3:])
        projects = self.server.projects
        if action in {"remove", "restore"} and method == "POST":
            body = self.body()
            if action == "remove":
                self.reply(projects.remove_to_trash(project_id, body.get('revision')))
            else:
                self.reply(projects.restore_from_trash(project_id))
            return
        if method == "GET":
            if not action:
                self.reply(projects.get(project_id))
            elif action == "report":
                self.reply(projects.report(project_id))
            elif action == "preview":
                self.reply(projects.preview(project_id, query.get("node", [""])[0]), media="application/xhtml+xml; charset=utf-8")
            elif action == "bundle":
                self.reply(projects.bundle(project_id), media="application/zip", filename="合并项目.epubstudio")
            elif action == 'chapter':
                self.reply(projects.read_chapter(project_id, query['node'][0]))
            elif action == 'cover':
                data, media = projects.cover_image(project_id)
                self.reply(data, media=media)
            elif action == 'collections':
                projects.load(project_id)
                self.reply([j for j in self.server.jobs.list() if j.get('project_id') == project_id])
            elif action == 'collection':
                jobs = self.server.jobs
                job = jobs.get(query['job'][0])
                if job.get('project_id') != project_id:
                    raise BookError('采集记录不属于此项目。')
                self.reply(dict(job, plan=jobs.plan(job['id'])))
            else:
                self.reply({"error": "地址不存在。"}, 404)
            return
        if action == "upload":
            data = self.body(True)
            result = projects.upload(project_id, data, query.get("name", [""])[0], query.get("mode", ["source"])[0],
                                     int(query.get("revision", ["-1"])[0]), query.get("include", ["false"])[0] == "true")
            self.reply(result)
            return
        body = self.body()
        if action == "edit":
            self.reply(projects.edit(project_id, body.get("revision"), body.get("operations"), description=body.get("description", "手动调整"), guards=body.get("guards")))
        elif action in ('undo', 'redo'):
            self.reply(projects.undo(project_id, body['revision'], action == 'redo'))
        elif action == 'confirm':
            self.reply(projects.confirm(project_id, body['revision']))
        elif action in ('export', 'txt'):
            save = projects.export if action == 'export' else projects.export_text
            data, name = save(project_id, body['revision'])
            self.reply(data, media='application/epub+zip' if action == 'export' else 'text/plain; charset=utf-8', filename=name)
        elif action == 'agent/message':
            self.reply(self.server.assistant.propose(project_id, body))
        elif action == 'agent/decide':
            self.reply(self.server.assistant.decide(project_id, body))
        elif action == 'collection':
            jobs = self.server.jobs
            projects.load(project_id)
            task = body['task']
            if task == 'create':
                self.reply(jobs.create(body, project_id))
                return
            jid, revision = body['job'], body['job_revision']
            if jobs.get(jid).get('project_id') != project_id:
                raise BookError('采集记录不属于此项目。')
            if task == 'cancel':
                self.reply(jobs.cancel(jid, revision))
            elif task in ('download', 'review'):
                self.reply(jobs.start(jid, revision, task, body.get('plan')))
            elif task == 'apply':
                self.reply(projects.collect(project_id, body['revision'], jobs, jid, revision))
            else:
                raise BookError('未知的采集操作。')
        else:
            self.reply({'error': '地址不存在。'}, 404)


def main(server_class=Studio):
    parser = argparse.ArgumentParser(description="EPUB Studio 本地合并工具")
    parser.add_argument("--port", type=int, default=int(os.environ.get("EPUB_STUDIO_PORT", "0")))
    parser.add_argument("--listen", default=os.environ.get("EPUB_STUDIO_LISTEN", "127.0.0.1"))
    parser.add_argument("--base-path", default=os.environ.get("EPUB_STUDIO_BASE_PATH", ""))
    parser.add_argument("--public-origin", default=os.environ.get("EPUB_STUDIO_PUBLIC_ORIGIN"))
    parser.add_argument("--proxy-token-file", type=Path, default=os.environ.get("EPUB_STUDIO_PROXY_TOKEN_FILE"))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path, default=data_home())
    args = parser.parse_args()
    os.umask(0o077)
    args.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    # A second launch opens the same workspace instead of racing its writes.
    instance_lock = (args.data_dir / "instance.lock").open("a+")
    try:
        import fcntl
        fcntl.flock(instance_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        import time
        for _ in range(20):
            try:
                previous = json.loads((args.data_dir / "runtime.json").read_text("utf-8"))
                if not args.no_browser:
                    suffix = "/?key=" + previous["key"] if previous.get("key") else "/"
                    webbrowser.open(previous["url"] + suffix)
                print("EPUB Studio 已在运行：" + previous["url"], flush=True)
                return
            except (FileNotFoundError, ValueError):
                time.sleep(0.1)
        raise SystemExit("已有实例正在启动，请稍后重试。")
    except ImportError:
        import msvcrt
        try:
            msvcrt.locking(instance_lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit('此数据目录已有实例在运行。')
    proxy_token = args.proxy_token_file.read_text("utf-8").strip() if args.proxy_token_file else None
    server = server_class((args.listen, args.port), args.data_dir, base_path=args.base_path,
                    public_origin=args.public_origin, proxy_token=proxy_token)
    runtime = args.data_dir / "runtime.json"
    public_url = server.public_origin + server.base_path if server.public_origin else server.base_url
    runtime_info = {"url": public_url, "pid": os.getpid()}
    if not server.public_origin:
        runtime_info["key"] = server.web_token
    # Local bootstrap details never enter the synced code directory.
    atomic_json(runtime, runtime_info)
    runtime.chmod(0o600)
    url = public_url + ("/" if server.public_origin else "/?key=" + server.web_token)
    print(server.label + " 已启动：" + public_url, flush=True)
    print("数据保存位置：" + str(args.data_dir), flush=True)
    print("按 Ctrl+C 可停止服务。" if server.public_origin else "关闭此终端或按 Ctrl+C 可停止工具。", flush=True)
    if not args.no_browser and not server.public_origin:
        webbrowser.open(url)
    def stop(_signum, _frame):
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGTERM, stop)
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if runtime.exists():
            try:
                if json.loads(runtime.read_text())["pid"] == os.getpid():
                    runtime.unlink()
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    main()
