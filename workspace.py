"""Shared bookmaking operations for native clients and the self-hosted Web adapter."""
from pathlib import Path
import io
import re
import zipfile

from books import BookError
from agent import Agent
from gateway import Gateway
from novel_jobs import NovelJobs
from projects import Projects
from migration import LIMIT as TRANSFER_LIMIT, Migrations


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.projects = Projects(self.root / "projects")
        self.migrations = Migrations(self.projects)
        self.gateway = Gateway(self.root)
        self.assistant = Agent(self.projects, self.gateway)
        self.jobs = NovelJobs(self.root / 'collections')

    def close(self):
        self.migrations.close()
        self.jobs.close()

    def perform(self, method, path, query, read_body, reply):
        """Consume input lazily and return binary streams before their context closes."""
        if path == '/api/settings':
            reply(self.gateway.public() if method == 'GET' else self.gateway.save(read_body()))
            return
        if path == '/api/settings/test' and method == 'POST':
            reply(self.gateway.test())
            return
        if path.startswith('/api/migration/'):
            op = path.split('/')[-1]
            params = {k: v[0] for k, v in query.items()}
            if (op in {'preview', 'download', 'archive', 'cover'}) != (method == 'GET'):
                raise BookError('无效的迁移请求。')
            payload = None
            if method == 'POST':
                payload = read_body(True, TRANSFER_LIMIT) if 'name' in params else read_body()
            result = self.migrations.action(op, params, payload)
            if op == 'preview':
                reply(result, media='application/xhtml+xml; charset=utf-8')
            elif op == 'cover':
                reply(result[0], media=result[1])
            elif op == 'download':
                file, name = result
                with file.open('rb') as stream:
                    reply(stream, media='application/epub+zip', filename=name)
            elif op == 'archive':
                with result:
                    reply(result, media='application/zip', filename='合页-排版迁移.zip')
            else:
                reply(result)
            return
        if path == '/api/import' and method == 'POST':
            reply(self.projects.create_from_file(read_body(True), query.get('name', [''])[0]))
            return
        if path == '/api/catalog' and method == 'POST':
            reply(self.jobs.catalog(str(read_body().get('url', '')).strip()))
            return
        if path == '/api/collections' and method == 'GET':
            active = {book['id'] for book in self.projects.list()}
            reply([j for j in self.jobs.list() if not j.get('project_id') or j['project_id'] in active])
            return
        if path == '/api/trash' and method == 'GET':
            reply(self.projects.list(deleted=True))
            return
        if path == "/api/projects":
            if method == "GET":
                reply(self.projects.list())
            else:
                reply(self.projects.create(read_body().get("title", "未命名作品")))
            return
        if path == "/api/projects/export-status" and method == "POST":
            reply(self.projects.export_statuses(read_body().get('ids')))
            return
        if path == "/api/projects/export-batch" and method == "POST":
            body = read_body()
            results = self.projects.render_exports(body.get('ids'), body.get('revisions'))
            successes = [item for item in results if not item['error']]
            if not successes:
                reply(dict(results=[dict(id=item['id'], error=item['error']) for item in results], error="所选书籍均未能导出，请查看各书的失败原因。"), 400)
                return
            output = io.BytesIO()
            used = set()
            with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
                for item in successes:
                    base = item['name']
                    stem = base[:-5] if base.lower().endswith('.epub') else base
                    candidate, index = base, 2
                    while candidate.casefold() in used:
                        candidate = f"{stem} ({index}).epub"
                        index += 1
                    used.add(candidate.casefold())
                    item['name'] = candidate
                    archive.writestr(candidate, item['data'])
            errors = [dict(id=item['id'], error=item['error']) for item in results if item['error']]
            reply(dict(data=output.getvalue().hex(), results=[dict(id=item['id'], name=item['name'], error=item['error']) for item in results], failures=errors))
            return
        if path == "/api/txt-book" and method == "POST":
            reply(self.projects.create_from_txt(read_body(True), query.get("name", [""])[0]))
            return
        if path == "/api/restore" and method == "POST":
            reply(self.projects.restore(read_body(True)))
            return
        parts = path.strip("/").split("/")
        if len(parts) < 3 or parts[:2] != ["api", "projects"]:
            reply({"error": "地址不存在。"}, 404)
            return
        project_id = parts[2]
        action = "/".join(parts[3:])
        projects = self.projects
        if action in {"remove", "restore"} and method == "POST":
            body = read_body()
            if action == "remove":
                reply(projects.remove_to_trash(project_id, body.get('revision')))
            else:
                reply(projects.restore_from_trash(project_id))
            return
        if method == "GET":
            if not action:
                reply(projects.get(project_id))
            elif action == "report":
                reply(projects.report(project_id))
            elif action == "preview":
                reply(projects.preview(project_id, query.get("node", [""])[0]), media="application/xhtml+xml; charset=utf-8")
            elif action == "bundle":
                reply(projects.bundle(project_id), media="application/zip", filename="合并项目.epubstudio")
            elif action == 'chapter':
                reply(projects.read_chapter(project_id, query['node'][0]))
            elif action == 'cover':
                data, media = projects.cover_image(project_id)
                reply(data, media=media)
            elif action == 'collections':
                projects.load(project_id)
                reply([j for j in self.jobs.list() if j.get('project_id') == project_id])
            elif action == 'cleanup':
                reply(projects.cleanup_history(project_id, self.jobs))
            elif action == 'collection':
                jobs = self.jobs
                job = jobs.get(query['job'][0])
                if job.get('project_id') != project_id:
                    raise BookError('采集记录不属于此项目。')
                if 'chapter' in query:
                    reply(jobs.chapter(job['id'], int(query['chapter'][0])))
                else:
                    reply(dict(job, plan=jobs.plan(job['id'])))
            else:
                reply({"error": "地址不存在。"}, 404)
            return
        if action == "upload":
            data = read_body(True)
            result = projects.upload(project_id, data, query.get("name", [""])[0], query.get("mode", ["source"])[0],
                                     int(query.get("revision", ["-1"])[0]), query.get("include", ["false"])[0] == "true")
            reply(result)
            return
        body = read_body()
        if action == "edit":
            reply(projects.edit(project_id, body.get("revision"), body.get("operations"),
                                description=body.get("description", "手动调整"), guards=body.get("guards"),
                                request_id=body.get('request_id')))
        elif action == 'bookmark':
            reply(projects.bookmark(project_id, body.get('node')))
        elif action in ('undo', 'redo'):
            reply(projects.undo(project_id, body['revision'], action == 'redo'))
        elif action == 'confirm':
            reply(projects.confirm(project_id, body['revision']))
        elif action in ('export', 'txt'):
            save = projects.export if action == 'export' else projects.export_text
            data, name = save(project_id, body['revision'])
            reply(data, media='application/epub+zip' if action == 'export' else 'text/plain; charset=utf-8', filename=name)
        elif action == 'agent/message':
            reply(self.assistant.propose(project_id, body))
        elif action == 'agent/decide':
            reply(self.assistant.decide(project_id, body))
        elif action == 'cleanup':
            reply(projects.restore_cleanup(project_id, body.get('revision'), self.jobs,
                                           body.get('records'), body.get('placement')))
        elif action == 'collection':
            jobs = self.jobs
            projects.load(project_id)
            task = body['task']
            if task == 'create':
                reply(jobs.create(body, project_id))
                return
            jid, revision = body['job'], body['job_revision']
            if jobs.get(jid).get('project_id') != project_id:
                raise BookError('采集记录不属于此项目。')
            if task == 'cancel':
                reply(jobs.cancel(jid, revision))
            elif task in ('download', 'review'):
                reply(jobs.start(jid, revision, task, body.get('plan')))
            elif task == 'apply':
                reply(projects.collect(project_id, body['revision'], jobs, jid, revision))
            else:
                raise BookError('未知的采集操作。')
        else:
            reply({'error': '地址不存在。'}, 404)
