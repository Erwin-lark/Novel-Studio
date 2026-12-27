"""One temporary, ordered anthology. Publish only the reviewed directory."""
from __future__ import annotations

import hashlib
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path

from books import (BUILTIN_TEMPLATE_NAME, BookError, Renderer, atomic_json, builtin_template_epub,
                   import_source, walk)
from migration import MAX_BOOKS, input_book
from projects import Projects, display_title, new_state, now, source_cover, summary, title_value


def outline(nodes, depth=0):
    for entry in nodes:
        if entry['included']:
            yield dict(id=entry['id'], title=entry['title'], depth=depth, body=bool(entry['segments']))
            yield from outline(entry['children'], depth + 1)


def from_project(store, project, directory):
    # Render a private snapshot of the current revision. Importing this EPUB
    # allocates fresh IDs even for two copies of the same restored backup.
    with store.lock:
        state = store.load(project)['state']
        template = state.get('template')
        if template and store.catalog(project, template['source_id'])['filename'] == BUILTIN_TEMPLATE_NAME:
            template['source_layout'] = True
        data, issues = Renderer(store.directory(project), state).build()
    if issues:
        raise BookError('请先核对原书引用：' + '；'.join(issues[:3]))
    title = display_title(state)
    source = import_source(data, '书架成书.epub', directory)
    source['filename'] = title + '.epub'
    source['title'] = source['tree'][0]['title'] = title
    # Ordinary exports synthesize title pages for empty grouping nodes. Turn
    # those pages back into editable groups instead of counting them as prose.
    if not template.get('full'):
        groups = {n['id'] + '.xhtml' for n, on in walk(state['tree']) if on and not n['segments']}
        for entry, _ in walk(source['tree']):
            for cid in entry['segments'][:]:
                if Path(source['segments'][cid]['path']).name in groups:
                    entry['segments'].remove(cid)
                    del source['segments'][cid]
                    (directory / 'sources' / source['id'] / 'segments' / (cid + '.xhtml')).unlink()
                    if cid in source['reading_order']:
                        source['reading_order'].remove(cid)
    atomic_json(directory / 'sources' / source['id'] / 'source.json', source)
    return source, state['revision']


class Binding:
    def __init__(self, projects, root):
        self.shelf = projects
        self.root = root
        self.stage = Projects(root / 'draft')
        self.items = {}
        self.pid = new_state()['id']
        self.directory = self.stage.directory(self.pid)
        self.builtin = import_source(builtin_template_epub(), BUILTIN_TEMPLATE_NAME, self.directory)
        self.touched = time.monotonic()
        self.review = self.result = None

    def add(self, key, data, name, project):
        if not re.fullmatch('[a-zA-Z0-9_-]{1,64}', key):
            raise BookError('请重新选择书籍。')
        identity = ('file', hashlib.sha256(data).digest()) if name else ('project', project)
        if key in self.items:
            if self.items[key]['identity'] != identity:
                raise BookError('来源已变化，请移除后重选。')
            return self.items[key]['info']
        if any(i['identity'] == identity for i in self.items.values()):
            raise BookError('已经选过这本书，请移除重复项。')
        if len(self.items) >= MAX_BOOKS:
            raise BookError(f'一次最多添加 {MAX_BOOKS} 本书。')
        guard = None
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            temp = Path(folder)
            if not name:
                source, revision = from_project(self.shelf, project, temp)
                guard = (project, revision)
            elif name.lower().endswith('.epubstudio'):
                restored = Projects(temp / 'backup')
                source, _ = from_project(restored, restored.restore(data)['id'], temp)
            else:
                raw, filename = input_book(data, name, temp)
                source = import_source(raw, filename, temp, preserve_text=True)
            if source.get('mixed_nav'):
                raise BookError('目录页混有正文，请先将正文拆为独立页面后再试。')
            path = temp / 'sources' / source['id']
            size = sum(p.stat().st_size for p in path.rglob('*') if p.is_file())
            if size + sum(i['size'] for i in self.items.values()) > 1024**3:
                raise BookError('合订来源展开后超过 1 GiB，请移除部分书籍。')
            chapters = sum(row['body'] for row in outline(source['tree']))
            if not chapters:
                raise BookError('没有可收录的正文。')
            info = dict(title=source['title'], author=source['author'], chapters=chapters,
                        template=bool(source['samples']), fingerprint=source['file_hash'][:8])
            path.rename(self.directory / 'sources' / source['id'])
        self.items[key] = dict(identity=identity, guard=guard, size=size, source=source, info=info)
        self.review = None
        return info

    def prepare(self, request):
        self.review = None
        order = request['order']
        if not isinstance(order, list) or len(set(order)) != len(order) or set(order) != self.items.keys():
            raise BookError('书单有变化，请重新添加或移除异常来源。')
        template_key = request.get('template')
        template = self.items[template_key]['source'] if template_key else self.builtin
        if not template['samples']:
            raise BookError('请选择有排版的 EPUB 作为模板。')
        included = [key for key in order if key != template_key or request.get('include') is True]
        if len(included) < 2:
            raise BookError('请至少收录两本书，仅借用排版的模板不计入正文。')
        state = new_state(title_value(request['title']))
        state['id'] = self.pid
        self.stage.apply_op(state, {'op': 'metadata', 'values': {'author': request.get('author', '')}})
        state['template'] = dict(source_id=template['id'], sample_id=template['default_sample'],
                                 include_content=template_key in included, source_layout=not template_key)
        reading_order = []
        for key in included:
            src = self.items[key]['source']
            state['sources'].append(summary(src))
            state['tree'].extend(src['tree'])
            owners = {cid: n['id'] for n, active in walk(src['tree']) if active for cid in n['segments']}
            reading_order.extend(dict.fromkeys(owners[cid] for cid in src.get('reading_order') or owners))
            if src['cover'] and state['cover']['kind'] == 'none':
                state['cover'] = source_cover(src)
        if any(self.items[key]['source'].get('reading_order') for key in included):
            state['reading_order'] = reading_order
        self.stage.validate(state)
        self.stage.save(dict(state=state, events=[], undo=[], redo=[]))
        self.stage.report_cache.clear()
        report = self.stage.report(self.pid)
        if report['errors']:
            raise BookError('请修复或替换来源后重试：' + '；'.join(report['errors'][:3]))
        self.review = secrets.token_hex(16)
        return dict(review=self.review, tree=list(outline(state['tree'])), chapters=report['chapters'],
                    images=report['images'], warnings=report['warnings'], duplicates=len(report['duplicates']))

    def confirm(self, review):
        if not self.review or self.review != review:
            raise BookError('书单已变化，请重新预览。')
        if self.result:
            return self.result
        with self.shelf.lock:
            for item in self.items.values():
                if item['guard']:
                    project, revision = item['guard']
                    if self.shelf.load(project)['state']['revision'] != revision:
                        raise BookError('书架原书已更改，请返回书单移除并重新选择该书。')
            doc = self.stage.load(self.pid)
            doc['state']['updated'] = now()
            self.stage.save(doc)
            self.directory.rename(self.shelf.directory(self.pid))
            self.result = dict(id=self.pid, title=display_title(doc['state']))
            return self.result

    def action(self, operation, params, payload):
        if operation == 'confirm':
            return self.confirm(payload['review'])
        if self.result:
            raise BookError('合订本已生成，请从书架打开。')
        key = params.get('key', '')
        if operation == 'stage':
            name = params.get('name')
            return self.add(key, payload, name, None if name else payload['project'])
        if operation == 'remove':
            if key in self.items:
                shutil.rmtree(self.directory / 'sources' / self.items[key]['source']['id'])
                del self.items[key]
                self.review = None
            return {}
        if operation == 'review':
            return self.prepare(payload)
        if operation == 'preview' and self.review and params.get('review') == self.review:
            return self.stage.preview(self.pid, params['chapter'])
        raise BookError('请返回书单重新预览。')
