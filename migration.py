"""Offline layout transfer. Nothing on the shelf changes until a reviewed copy is ready."""
from __future__ import annotations

import copy
import hashlib
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path

import layout
from books import BookError, import_source, walk
from projects import Projects, display_title, new_state, now

LIMIT = 100 * 1024 * 1024
MAX_BOOKS = 30


def converter():
    override = os.environ.get('NOVEL_EBOOK_CONVERT')
    candidates = [override] if override else [shutil.which('ebook-convert'),
        '/Applications/calibre.app/Contents/MacOS/ebook-convert',
        os.path.join(os.environ.get('ProgramFiles', ''), 'Calibre2', 'ebook-convert.exe')]
    return next((p for p in candidates if p and os.path.isabs(p) and os.path.isfile(p) and os.access(p, os.X_OK)), None)


def convert_mobi(data, parent):
    if len(data) < 86 or data[60:68] != b'BOOKMOBI':
        raise BookError('无法识别 MOBI 文件头，请使用完整的无 DRM MOBI 或导入 EPUB。')
    count = int.from_bytes(data[76:78], 'big')
    offset = int.from_bytes(data[78:82], 'big')
    if not count or not 78 + count * 8 <= offset <= len(data) - 24 or data[offset+16:offset+20] != b'MOBI':
        raise BookError('MOBI 记录损坏或版本不受支持。')
    if data[offset+12:offset+14] != b'\0\0':
        raise BookError('此 MOBI 受到保护，请选择无 DRM 的文件。')
    tool = converter()
    if not tool:
        raise BookError('请在运行合页的电脑上安装 Calibre，或设置 NOVEL_EBOOK_CONVERT 为 ebook-convert 的绝对路径后重启。')
    with tempfile.TemporaryDirectory(dir=parent) as work:
        # Use a private profile with no plugins, library, inherited credentials or model settings.
        env = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'WINDIR', 'LANG', 'LC_ALL') if k in os.environ}
        env.update(HOME=work, USERPROFILE=work, TMPDIR=work, TEMP=work, TMP=work, CALIBRE_NO_DEFAULT_PROGRAMS='1',
                   CALIBRE_CONFIG_DIRECTORY=str(Path(work) / 'config'), CALIBRE_TEMP_DIR=work)
        (Path(work) / 'input.mobi').write_bytes(data)
        out = Path(work) / 'output.epub'
        try:
            subprocess.run([tool, 'input.mobi', 'output.epub', '--no-default-epub-cover', '--no-svg-cover',
                            '--chapter-mark', 'none', '--disable-font-rescaling', '--epub-version', '3'],
                           cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=120, check=True)
            if out.stat().st_size > LIMIT:
                raise BookError('转换后的 EPUB 超过 100 MiB。')
            return out.read_bytes()
        except subprocess.TimeoutExpired as exc:
            raise BookError('MOBI 转换超过 120 秒，请尝试较小的书或先在本地转为 EPUB。') from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            raise BookError('Calibre 无法转换此 MOBI，请检查文件完整性、保护状态及转换器版本。') from exc


def input_book(data, filename, parent):
    if not data or len(data) > LIMIT:
        raise BookError('文件为空或超过 100 MiB。')
    name = Path(filename.replace('\\', '/')).name
    kind = Path(name).suffix.lower()
    if kind == '.mobi':
        return convert_mobi(data, parent), Path(name).stem + '.epub'
    if kind == '.txt' and (data.startswith(b'PK\x03\x04') or data[60:68] == b'BOOKMOBI'):
        raise BookError('文件内容不是 TXT，请使用原始扩展名。')
    if kind not in {'.txt', '.epub'}:
        raise BookError('请选择 TXT、EPUB 或 MOBI。')
    return data, name


class Batch:
    def __init__(self, projects, root):
        self.shelf = projects
        self.root = root
        self.stage = Projects(root / 'drafts')
        self.master = None
        self.options = {}
        self.profile = None
        self.items = {}
        self.touched = time.monotonic()

    def start(self, data, name, project):
        if name:
            if Path(name).suffix.lower() != '.epub':
                raise BookError('母版请选择有排版的 EPUB。')
            cat = import_source(data, name, self.root)
            directory, title, style, template = self.root, cat['title'], new_state()['style'], None
            default = cat['default_sample']
        else:
            state = self.shelf.load(project)['state']
            template = state.get('template')
            if not template:
                raise BookError('这本书尚未设置模板，请选择有排版的项目。')
            self.master = (project, state['revision'])
            directory = self.shelf.directory(project)
            cat = self.shelf.catalog(project, template['source_id'])
            title, style, default = display_title(state), state['style'], template['sample_id']
        choices = []

        def add(source, sid, label, overrides):
            key = str(len(choices))
            self.options[key] = directory, source, sid, overrides
            choices.append({'id': key, 'label': label[:150]})

        if template:
            add(cat, default, '项目当前版式 · 全书默认', style)
            for node, active in walk(state['tree']):
                if active and node.get('style'):
                    add(cat, default, '章节设置 · ' + node['title'], {**style, **node['style']})
        for sample in sorted(cat['samples'], key=lambda s: s['id'] != default):
            if not template or sample['id'] != default:
                add(cat, sample['id'], '模板样本 · ' + sample['label'], style)
        if template:
            for src in state['sources']:
                if src['format'] == 'epub' and src['id'] != template['source_id']:
                    raw = self.shelf.catalog(project, src['id'])
                    for s in sorted(raw['samples'], key=lambda s: s['id'] != raw['default_sample']):
                        add(raw, s['id'], '原书 · ' + s['label'], new_state()['style'])
        return {'title': title, 'choices': choices, 'mobi': bool(converter()), 'limit': MAX_BOOKS}

    def choose(self, key, decorations):
        if self.items or key not in self.options:
            raise BookError('请返回并重新选择母版。')
        directory, cat, sid, style = self.options[key]
        css, assets = layout.extract(directory, cat, sid, decorations is True)
        if not re.search(r'\{\s*\w', css) and style == new_state()['style']:
            raise BookError('此样本没有可迁移的样式，请选择其他章节或母版。')
        self.profile = (css, assets, style)
        return {'ornaments': len(assets)}

    def prepare(self, key, data, name, project):
        if not self.profile or not re.fullmatch('[a-zA-Z0-9_-]{1,64}', key):
            raise BookError('请先确定母版样式。')
        if key in self.items:
            return self.items[key]['summary']
        if len(self.items) >= MAX_BOOKS:
            raise BookError('每批最多 30 本，请分批迁移。')
        guard = digest = None
        if name:
            digest = (name, hashlib.sha256(data).digest())
            if any(i['digest'] == digest for i in self.items.values()):
                raise BookError('本批已有相同文件，无需重复添加。')
            raw, filename = input_book(data, name, self.root)
            view = self.stage.create_from_file(raw, filename, preserve_text=True)
        else:
            if (self.master and project == self.master[0]) or any(i['source'] == project for i in self.items.values()):
                raise BookError('这本书已作为母版或目标，请选择其他项目。')
            with self.shelf.lock:
                guard = (project, self.shelf.load(project)['state']['revision'])
                view = self.stage.restore(self.shelf.bundle(project))
        pid = view['id']
        directory = self.stage.directory(pid)
        try:
            doc = self.stage.load(pid)
            state = doc['state']
            old = state['template']
            if state['cover']['kind'] == 'template':
                raw, media = self.stage.cover_image(pid)
                if media not in {'image/png', 'image/jpeg'}:
                    raise BookError('请先将目标项目的模板封面换成 PNG 或 JPEG，再重试。')
                state['cover'] = self.stage.upload(pid, raw, '封面', 'cover', state['revision'])['cover']
            if old and old['source_id'] not in {s['id'] for s in state['sources']}:
                shutil.rmtree(directory / 'sources' / old['source_id'])
            css, assets, style = self.profile
            state['template'] = layout.install(directory, css, assets)
            state['style'] = copy.deepcopy(style)
            for node, _ in walk(state['tree']):
                node.pop('style', None)
            state.update(revision=0, confirmed_revision=None, created=now(), updated=now())
            self.stage.validate(state)
            self.stage.save({'state': state, 'events': [], 'undo': [], 'redo': []})
            size = sum(f.stat().st_size for f in directory.rglob('*') if f.is_file())
            if size + sum(i['size'] for i in self.items.values()) > 1024**3:
                raise BookError('本批展开后超过 1 GiB，请移除部分书籍并分批迁移。')
            chapters = [{'id': n['id'], 'title': n['title'], 'body': bool(n['segments']),
                         'text': any(view['segment_counts'][cid]['chars'] for cid in n['segments'])}
                        for n, active in walk(state['tree']) if active and not n.get('alias')]
            if not any(ch['body'] for ch in chapters):
                raise BookError('目标书没有已纳入的正文。')
            info = {'title': state['metadata']['title'], 'author': state['metadata']['author'],
                    'chapters': chapters, 'cover': state['cover']['kind'] != 'none'}
            self.items[key] = dict(pid=pid, guard=guard, source=project, digest=digest, size=size, summary=info, result=None)
            return info
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def item(self, key):
        if key not in self.items:
            raise BookError('请重新选择目标书。')
        return self.items[key]

    def remove(self, key):
        if key not in self.items:
            return {}
        item = self.item(key)
        if item['result']:
            raise BookError('已生成的新书保存在书架中。')
        shutil.rmtree(self.stage.directory(item['pid']), ignore_errors=True)
        self.stage.report_cache.pop(item['pid'], None)
        del self.items[key]
        return {}

    def confirm(self, key):
        item = self.item(key)
        if item['result']:
            return item['result']
        pid = item['pid']
        self.stage.confirm(pid, 0)
        data, _ = self.stage.render_export(pid, 0)
        directory = self.stage.directory(pid)
        # Keep an immutable download even if the editor later exports another revision.
        output = directory / 'exports' / 'migration.epub'
        output.parent.mkdir(exist_ok=True)
        output.write_bytes(data)
        with self.shelf.lock:
            for guard in [self.master, item['guard']]:
                if guard and self.shelf.load(guard[0])['state']['revision'] != guard[1]:
                    raise BookError('母版或目标书已更新，请重新选择并预览。')
            doc = self.stage.load(pid)
            state = doc['state']
            used = {book['title'] for book in self.shelf.list()}
            number = 1
            while True:
                state['edition'] = ' · 迁移版' + (f' {number}' if number > 1 else '')
                if display_title(state) not in used:
                    break
                number += 1
            state['updated'] = now()
            self.stage.save(doc)
            # Both directories live under the same data root. The rename publishes
            # a complete, validated edition or leaves the draft available for retry.
            directory.rename(self.shelf.directory(pid))
            item['result'] = {'id': pid, 'title': display_title(state)}
            self.stage.report_cache.pop(pid, None)
            return item['result']

    def download(self, key):
        item = self.item(key)
        if not item['result']:
            raise BookError('请先确认生成新书。')
        title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', item['result']['title'])
        name = title.encode('utf-8')[:220].decode('utf-8', 'ignore') + '.epub'
        return self.shelf.directory(item['pid']) / 'exports' / 'migration.epub', name

    def archive(self):
        if not any(item['result'] for item in self.items.values()):
            raise BookError('本批尚无成功生成的书。')
        handle = tempfile.TemporaryFile(dir=self.root)
        try:
            with zipfile.ZipFile(handle, 'w', zipfile.ZIP_STORED) as archive:
                for index, (key, item) in enumerate(self.items.items(), 1):
                    if item['result']:
                        path, name = self.download(key)
                        archive.write(path, f'{index:02d} {name}')
            handle.seek(0)
            return handle
        except Exception:
            handle.close()
            raise


class Migrations:
    """Serialize conversion and packaging so a batch never loads all books at once."""
    def __init__(self, projects):
        self.projects = projects
        self.root = projects.root.parent / 'migration'
        self.root.mkdir(mode=0o700, exist_ok=True)
        self.batches = {}
        self.lock = threading.Lock()
        for path in self.root.iterdir():
            if re.fullmatch('[a-f0-9]{32}', path.name):
                shutil.rmtree(path, ignore_errors=True)

    def discard(self, token):
        batch = self.batches.pop(token, None)
        if batch:
            shutil.rmtree(batch.root, ignore_errors=True)
        return {}

    def close(self):
        with self.lock:
            for token in list(self.batches):
                self.discard(token)

    def action(self, operation, params, payload=None):
        with self.lock:
            for token, batch in list(self.batches.items()):
                if time.monotonic() - batch.touched > 3600:
                    self.discard(token)
            name = params.get('name', '')
            project = payload.get('project') if isinstance(payload, dict) else None
            if operation == 'master':
                if len(self.batches) >= 4:
                    raise BookError('已打开 4 个迁移任务，请先关闭其他迁移窗口。')
                token = secrets.token_hex(16)
                batch = Batch(self.projects, self.root / token)
                self.batches[token] = batch
                try:
                    return dict(batch.start(payload, name, project), batch=token)
                except Exception:
                    self.discard(token)
                    raise
            token, key = params.get('batch'), params.get('key', '')
            batch = self.batches.get(token)
            if not batch:
                raise BookError('此批次已结束或过期。已生成的新书可从书架打开，请重新选择其余书籍。')
            batch.touched = time.monotonic()
            if operation == 'close':
                return self.discard(token)
            if operation == 'choose':
                return batch.choose(payload['sample'], payload.get('decorations'))
            if operation == 'stage':
                return batch.prepare(key, payload, name, project)
            if operation == 'remove':
                return batch.remove(key)
            if operation == 'preview':
                item = batch.item(key)
                store = self.projects if item['result'] else batch.stage
                return store.preview(item['pid'], params['chapter'])
            if operation == 'confirm':
                return batch.confirm(key)
            if operation == 'download':
                return batch.download(key)
            if operation == 'archive':
                return batch.archive()
            raise BookError('无效的迁移操作。')
