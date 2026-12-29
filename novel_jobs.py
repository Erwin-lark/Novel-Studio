"""Persistent, local collection jobs shared by desktop and Web."""
from __future__ import annotations
import copy
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid
from books import BookError, atomic_json
from novel_worker import load_core
from novel_network import PublicFetcher, normalize_public_url, public_target

HERE = Path(__file__).resolve().parent


class NovelJobs:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.processes = {}
        self.monitors = set()
        self.core = load_core()
        self.reading = threading.Lock()

    def directory(self, job_id):
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise BookError("任务不存在。")
        return self.root / job_id

    def load(self, job_id):
        path = self.directory(job_id) / "job.json"
        if not path.is_file():
            raise BookError("任务不存在。")
        job = json.loads(path.read_text("utf-8"))
        if not isinstance(job, dict) or job.get('id') != job_id or not isinstance(job.get('status'), str):
            raise BookError('采集记录与任务编号不符。')
        # Derive interruption from the current engine. Opening a shelf must not
        # rewrite old records, change their order or require a successful migration.
        if job['status'] == 'running' and job_id not in self.processes:
            job.update(status='interrupted', error='上一次采集已中断，可以重新下载或重新校对。')
        return job

    def save(self, job):
        job["updated"] = time.time()
        atomic_json(self.directory(job["id"]) / "job.json", job)

    def list(self):
        with self.lock:
            rows = []
            for path in self.root.glob("*/job.json"):
                try:
                    job = self.load(path.parent.name)
                except (ValueError, OSError):
                    continue  # Keep a damaged record on disk without blocking the shelf.
                if not isinstance(job.get('updated'), (int, float)):
                    continue
                rows.append({key: job.get(key) for key in ("id", "title", "status", "updated", "revision", "project_id")})
            return sorted(rows, key=lambda j: j["updated"], reverse=True)

    def get(self, job_id):
        with self.lock:
            return self.load(job_id)

    def catalog(self, url):
        try:
            url = normalize_public_url(url)
        except (RuntimeError, ValueError, UnicodeError) as exc:
            raise BookError(str(exc)) from exc
        if not self.reading.acquire(blocking=False):
            raise BookError('正在读取另一份目录，请稍后重试。')
        try:
            core = load_core()
            core.fetch = PublicFetcher(core).fetch
            index_html, metadata, links, _ = core.read_directory(url, 12, 0)
            if not links:
                raise BookError('未发现可读章节，请检查网址或改用公开目录页。')
            payload = dict(title=metadata.title, author=metadata.author,
                           chapters=[dict(id=core.link_id(link), title=link.text) for link in links])
            note = core.cool18_search_catalog_note(index_html, url, len(links), links=links)
            if note:
                payload['note'] = note
            return payload
        except (RuntimeError, OSError, ValueError, UnicodeError) as exc:
            raise BookError(str(exc)) from exc
        finally:
            self.reading.release()

    def create(self, body, project_id=None):
        try:
            url = normalize_public_url(str(body.get("url", "")))
        except (RuntimeError, ValueError, UnicodeError) as exc:
            raise BookError(str(exc)) from exc
        title = str(body.get("title", "")).strip()
        selected = body.get('selected')
        request_id = body.get('request_id')
        if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch('[0-9a-f]{32}', request_id)):
            raise BookError('采集请求编号无效，请重新选择章节。')
        if selected is not None and (not isinstance(selected, list) or not 1 <= len(selected) <= 15000
                                     or not all(isinstance(key, str) and re.fullmatch('[0-9a-f]{64}', key)
                                                for key in selected)):
            raise BookError('请选择要采集的目录章节。')
        if len(title) > 200:
            raise BookError("书名不能超过 200 字。")
        request = dict(project_id=project_id, url=url, selected=selected, requested_title=title,
                       external=body.get('external') is True)
        # Resolve a replay before doing DNS again, including when the first reply was lost offline.
        def replay():
            if request_id and (self.directory(request_id) / 'job.json').is_file():
                job = self.load(request_id)
                if job.get('request_id') != request_id or any(job.get(k) != v for k, v in request.items()):
                    raise BookError('采集请求与原任务不符，请重新选择章节。')
                return job

        with self.lock:
            existing = replay()
            if existing:
                return existing
        try:
            public_target(url)
        except (RuntimeError, OSError, ValueError, UnicodeError) as exc:
            raise BookError(str(exc)) from exc
        with self.lock:
            existing = replay()
            if existing:
                return existing
            if len(self.processes) >= 2:
                raise BookError("已有两个任务在运行，请等待完成后再添加。")
            if len(self.list()) >= 200:
                raise BookError("已达到 200 个任务上限，请先备份并整理任务目录。")
            job = {**request, "id": request_id or uuid.uuid4().hex, "request_id": request_id, "title": title or "正在识别书名…",
                   "status": "new", "revision": 0, "run": None, "result_run": None,
                   "logs": [], "error": "", "chapters": [], "reports": [], "blockers": [], "exported": None}
            self.directory(job["id"]).mkdir(mode=0o700)
            self.save(job)
            return self.start(job["id"], 0, "download")

    def start(self, job_id, revision, mode, plan=None):
        with self.lock:
            job = self.load(job_id)
            if revision != job["revision"]:
                raise BookError("任务已发生变化，请刷新后重试。")
            if job["status"] == "running" or len(self.processes) >= 2:
                raise BookError("任务正在运行，或已有两个后台任务。")
            if mode == "review" and not job["result_run"]:
                raise BookError("请先完成网页下载。")
            if mode == "review" and (not isinstance(plan, str) or len(plan.encode()) > 2 * 1024 * 1024):
                raise BookError("分章方案格式不正确或过大。")
            run_id = uuid.uuid4().hex
            run_dir = self.directory(job_id) / run_id
            run_dir.mkdir(mode=0o700)
            request = {"mode": mode, "url": job["url"], "title": job["requested_title"], "external": job["external"],
                       "selected": job.get("selected")}
            if mode == "review":
                request["previous_run"] = str(self.directory(job_id) / job["result_run"])
                (run_dir / "plan.txt").write_text(plan, "utf-8")
            atomic_json(run_dir / "request.json", request)
            job.update(run=run_id, revision=revision + 1, status="running", error="", exported=None, logs=[])
            self.save(job)
            try:
                proc = subprocess.Popen([sys.executable, "-I", "-S", "-B", "-u", str(HERE / "novel_worker.py"), str(run_dir)],
                    cwd=run_dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
            except OSError as exc:
                job.update(status="failed", error="无法启动下载进程。")
                self.save(job)
                raise BookError(job["error"]) from exc
            self.processes[job_id] = proc
            monitor = threading.Thread(target=self.monitor, args=(job_id, run_id, proc), daemon=True)
            self.monitors.add(monitor)
            monitor.start()
            return copy.deepcopy(job)

    def monitor(self, job_id, run_id, proc):
        timer = threading.Timer(3600, lambda: self.stop_process(proc))
        timer.daemon = True; timer.start()
        try:
            for raw in iter(lambda: proc.stdout.readline(8192), b""):
                line = raw.decode("utf-8", errors="replace").strip()[:1800]
                if not line:
                    continue
                with self.lock:
                    job = self.load(job_id)
                    if job["run"] != run_id:
                        break
                    job["logs"] = (job["logs"] + [line])[-120:]
                    self.save(job)
            proc.wait()
            with self.lock:
                job = self.load(job_id)
                if job["run"] != run_id or job["status"] != "running":
                    return
                run_dir = self.directory(job_id) / run_id
                result_path = run_dir / "result.json"
                if proc.returncode == 0 and result_path.is_file():
                    result = json.loads(result_path.read_text("utf-8"))
                    job.update(status="ready", result_run=run_id, title=result["metadata"]["title"],
                        metadata=result["metadata"], reports=result["reports"], blockers=result["blockers"],
                        cleanup=result["cleanup"], chapters=[{"index": i, "title": title, "path": result["paths"][i],
                        "chars": self.core.visible_body_character_count(body)} for i, (title, body) in enumerate(result["chapters"])])
                else:
                    error_path = run_dir / "error.json"
                    error = json.loads(error_path.read_text("utf-8"))["error"] if error_path.exists() else "任务未完成或运行超过一小时，请重试。"
                    job.update(status="failed", error=error)
                self.save(job)
        finally:
            timer.cancel()
            proc.stdout.close()
            with self.lock:
                if self.processes.get(job_id) is proc:
                    self.processes.pop(job_id, None)
                self.monitors.discard(threading.current_thread())

    @staticmethod
    def stop_process(proc):
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=3)

    def cancel(self, job_id, revision):
        with self.lock:
            job = self.load(job_id)
            if revision != job["revision"]:
                raise BookError("任务版本已变化，请刷新。")
            proc = self.processes.get(job_id)
            if job["status"] == "running":
                job.update(status="cancelled", error="任务已停止。已完成的校对版本仍保留。")
                self.save(job)
        if proc:
            self.stop_process(proc)
        return self.get(job_id)

    def close(self):
        with self.lock:
            processes = list(self.processes.values())
            monitors = list(self.monitors)
        for proc in processes:
            self.stop_process(proc)
        for monitor in monitors:
            monitor.join()

    def plan(self, job_id):
        with self.lock:
            job = self.load(job_id)
            for run in (job["run"], job["result_run"]):
                if run and (self.directory(job_id) / run / "plan.txt").is_file():
                    return (self.directory(job_id) / run / "plan.txt").read_text("utf-8")
            return ""

    def chapter(self, job_id, index):
        with self.lock:
            job = self.load(job_id)
            if not job["result_run"]:
                raise BookError("正文尚未就绪。")
            data = json.loads((self.directory(job_id) / job["result_run"] / "result.json").read_text("utf-8"))
            if not 0 <= index < len(data["chapters"]):
                raise BookError("章节不存在。")
            title, body = data["chapters"][index]
            return {"title": title, "body": body}

    def removed_text(self, run, result):
        """Resolve marker occurrences, not the list of possible cleanup choices."""
        unknown = [None] * len(result['chapters'])
        entries = result.get('cleanup')
        if entries is None:
            return unknown
        deleted = {item['key']: dict(text=item['text'], reason=item['reason'])
                   for item in entries if item['action'] == '删除'}
        if not deleted:
            return [[] for _ in result['chapters']]
        removed = result.get('removed')
        if removed is None:
            # v1.3.1 stored the actual markers and decisions separately. Only accept
            # a reconstruction that reproduces the reviewed chapters exactly.
            try:
                _, chapters, candidates = self.core.read_chapter_source_cache(run / 'source.json')
                if (run / 'plan.txt').is_file():
                    _, _, requests, _, _ = self.core.read_chapter_plan(run / 'plan.txt')
                    if self.core.read_merge_operations(run / 'plan.txt') or any(
                            r.source_hint is None or r.source_subindex is not None for r in requests):
                        return unknown
                    chapters = [(r.title, chapters[r.source_hint][1]) for r in requests]
                removed = []
                choices = {item['key']: item['action'] for item in entries}
                cleaned = self.core.apply_cleanup_decisions(chapters, candidates, choices, removed=removed)
                resolved = self.core.position_author_notes(cleaned)
                if resolved != [tuple(chapter) for chapter in result['chapters']]:
                    return unknown
                for before, after, items in zip(cleaned, resolved, removed):
                    for item in items:
                        if before != after or deleted[item['key']]['reason'] == '论坛页尾或站务区域':
                            item['after'] = None
            except (OSError, ValueError, RuntimeError, IndexError, KeyError):
                return unknown
        return [[dict(item, **deleted[item['key']]) for item in items] for items in removed]

    def export(self, job_id, revision, confirmed):
        with self.lock:
            job = self.load(job_id)
            if revision != job["revision"] or job["status"] != "ready" or confirmed is not True:
                raise BookError("请先完成校对并确认当前版本。")
            if job["blockers"]:
                raise BookError("正文覆盖检查未通过，请先修正分章方案。")
            run_dir = self.directory(job_id) / job["result_run"]
            result = json.loads((run_dir / "result.json").read_text("utf-8"))
            metadata = self.core.BookMetadata(**result["metadata"])
            txt, epub = self.core.write_final_outputs(run_dir / "exports", metadata, result["chapters"])
            job["exported"] = {"revision": revision, "txt": txt.name, "epub": epub.name}
            self.save(job)
            return job

    def download(self, job_id, kind, revision):
        with self.lock:
            job = self.load(job_id)
            if kind not in {"txt", "epub"} or not job["exported"] or revision != job["revision"] or job["exported"]["revision"] != revision:
                raise BookError("请重新确认生成当前版本。")
            name = job["exported"][kind]
            path = self.directory(job_id) / job["result_run"] / "exports" / name
            return path.read_bytes(), name
