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
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

import layout
from books import (BUILTIN_TEMPLATE_NAME, BookError, Renderer, completion_status_label,
                   import_source, is_info_node, parse_xml, safe_external_url, safe_path, walk, x)
from full_template import Master, classify_matter_kind, extract_matter_blocks, role_for
from projects import Projects, display_title, epub_name, new_state, now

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
        self.full_sources = []
        self.plan = None
        self.full = None
        self.full_options = {}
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
        labels = []
        def original(source):
            if (directory / 'sources' / source['id'] / 'original.epub').is_file():
                self.full_sources.append((directory, source))
                labels.append('原始 EPUB · ' + source['filename'])
        if not template or cat['filename'] != BUILTIN_TEMPLATE_NAME:
            original(cat)
        if template:
            for src in state['sources']:
                if src['format'] == 'epub' and src['id'] != template['source_id']:
                    original(self.shelf.catalog(project, src['id']))
            # A full edition's original EPUB, if present, is the target text.
            # Default to its saved edition so it can be used as a master again.
            pos = 0 if template.get('full') else len(labels)
            self.full_sources.insert(pos, None)
            labels.insert(pos, '项目当前成书 · 含已保存的编辑')
        return {'title': title, 'choices': choices, 'fullSources': labels,
                'mobi': bool(converter()), 'limit': MAX_BOOKS}

    def inspect(self, index):
        if self.items or type(index) is not int or not 0 <= index < len(self.full_sources):
            raise BookError('请重新选择完整母版。')
        with self.shelf.lock:
            if self.master:
                state = self.shelf.load(self.master[0])['state']
                if state['revision'] != self.master[1]:
                    raise BookError('母版已更新，请重新选择。')
            if not self.full_sources[index]:
                data, issues = Renderer(self.shelf.directory(self.master[0]), state).build()
                if issues:
                    raise BookError('当前成书有未解决的引用，请先核对项目：' + '；'.join(issues[:3]))
                self.full_sources[index] = self.root, import_source(data, '当前成书.epub', self.root)
            self.plan = Master(*self.full_sources[index])
            self.plan_index = index
            return self.plan.review()

    def cover(self):
        if not self.plan:
            raise BookError('请先选择完整母版。')
        path = self.plan.source.get('cover')
        media = self.plan.source['resources'].get(path)
        if media not in {'image/jpeg', 'image/png', 'image/gif', 'image/webp'}:
            raise BookError('封面格式不支持缩略图，请预览封面页。')
        return (self.plan.root / 'assets' / safe_path(path)).read_bytes(), media

    def choose(self, key, decorations, mode='style', index=0, roles=None, options=None):
        if mode == 'full' and not self.items:
            if self.plan is None or self.plan_index != index:
                self.inspect(index)
            opts = dict(options or {})
            effective_roles = roles if roles is not None else [p['role'] for p in self.plan.pages]
            if opts.get('keep_front') is False:
                effective_roles = ['omit' if r == 'front' else r for r in effective_roles]
            if opts.get('keep_back') is False:
                effective_roles = ['omit' if r == 'back' else r for r in effective_roles]
            if opts.get('keep_cover') is False:
                effective_roles = ['omit' if r == 'cover' else r for r in effective_roles]
            warnings = self.plan.compile(effective_roles, matter_modes=opts.get('matter_modes'))
            self.full = self.plan
            self.full_options = opts
            self.profile = None
            return {'warnings': warnings, 'ornaments': 0}
        if mode != 'style':
            raise BookError('请重新选择迁移方式。')
        if self.items or key not in self.options:
            raise BookError('请返回并重新选择母版。')
        directory, cat, sid, style = self.options[key]
        if cat.get('layout'):
            if not self.full_sources[0]:
                self.inspect(0)
            directory, cat = self.full_sources[0]
            sid = cat['default_sample']
        css, assets = layout.extract(directory, cat, sid, decorations is True)
        if not re.search(r'\{\s*\w', css) and style == new_state()['style']:
            raise BookError('此样本没有可迁移的样式，请选择其他章节或母版。')
        self.profile = (css, assets, style)
        self.full = None
        return {'ornaments': len(assets)}

    def prepare(self, key, data, name, project):
        if not (self.profile or self.full) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}', key):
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
            if not self.full and state['cover']['kind'] == 'template':
                raw, media = self.stage.cover_image(pid)
                if media not in {'image/png', 'image/jpeg'}:
                    raise BookError('请先将目标项目的模板封面换成 PNG 或 JPEG，再重试。')
                state['cover'] = self.stage.upload(pid, raw, '封面', 'cover', state['revision'])['cover']
            if old and old['source_id'] not in {s['id'] for s in state['sources']}:
                shutil.rmtree(directory / 'sources' / old['source_id'])
            state.pop('edition', None)
            state.pop('target_title', None)
            state.pop('target_matter', None)
            if self.full:
                target_meta = copy.deepcopy(state['metadata'])
                target_cover = copy.deepcopy(state['cover'])
                state['target_title'] = target_meta['title']
                state['style'] = new_state()['style']
                self.full.install(directory, state)
                if self.full_options.get('title_from') == 'target':
                    state['metadata']['title'] = target_meta['title']
                    state.pop('target_title', None)
                if self.full_options.get('author_fallback') and not state['metadata'].get('author', '').strip():
                    if target_meta.get('author', '').strip():
                        state['metadata']['author'] = target_meta['author'].strip()
                if self.full_options.get('keep_cover') is False:
                    state['cover'] = target_cover if target_cover.get('kind') in {'source', 'custom'} else {'kind': 'none'}
                self.stage.apply_op(state, {'op': 'metadata', 'values': state['metadata'].copy()})
                excluded, target_matter = self.exclude_matter(state, directory, target_meta)
                state['target_matter'] = target_matter
            else:
                css, assets, style = self.profile
                state['template'] = layout.install(directory, css, assets)
                state['style'] = copy.deepcopy(style)
            for node, _ in walk(state['tree']):
                node.pop('style', None)
            state.update(revision=0, confirmed_revision=None, created=now(), updated=now())
            self.stage.validate(state)
            if self.full:
                renderer = Renderer(directory, state)
                _, issues = renderer.build()
                if issues:
                    raise BookError('无法完整套用，请核对母版和目标书的引用：' + '；'.join(issues[:3]))
                renderer.edition.prune()
                css_warnings = sorted(renderer.edition.css_warnings)
            else:
                css_warnings = []
            self.stage.save({'state': state, 'events': [], 'undo': [], 'redo': []})
            size = sum(f.stat().st_size for f in directory.rglob('*') if f.is_file())
            if size + sum(i['size'] for i in self.items.values()) > 1024**3:
                raise BookError('本批展开后超过 1 GiB，请移除部分书籍并分批迁移。')
            chapters = [{'id': n['id'], 'title': n['title'], 'body': bool(n['segments']),
                         'text': any(view['segment_counts'][cid]['chars'] for cid in n['segments'])}
                        for n, active in walk(state['tree']) if active and not n.get('alias')]
            if not any(ch['body'] for ch in chapters):
                raise BookError('目标书没有已纳入的正文。')
            total_chars = sum(view['segment_counts'][cid]['chars']
                              for n, active in walk(state['tree']) if active and not n.get('alias')
                              for cid in n['segments'])
            info = {'title': state['metadata']['title'], 'author': state['metadata']['author'],
                    'chapters': chapters, 'chars': total_chars, 'cover': state['cover']['kind'] != 'none'}
            if self.full:
                layout_pages = renderer.edition.aux
                assigned = renderer.edition.matter_assignments
                info.update(target=state.get('target_title', state['metadata']['title']), excluded=excluded,
                            warnings=css_warnings,
                            matter_report=renderer.edition.matter_report,
                            pages=[{'id': k, 'title': assigned[k]['title'] if k in assigned else p['title'], 'role': p['role']}
                                   for k, p in layout_pages.items()]
                                  + [{'id': 'nav', 'title': '目录', 'role': 'nav'}])
            self.items[key] = dict(pid=pid, guard=guard, source=project, digest=digest, size=size, summary=info, result=None)
            return info
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

    def exclude_matter(self, state, directory, target_meta=None):
        """Extract mappable target front/back content and replace standalone publication pages."""
        target_meta = target_meta or state.get('metadata', {})
        sources = {src['id']: self.stage.catalog(state['id'], src['id']) for src in state['sources']
                   if src['format'] == 'epub'}
        if any(src.get('mixed_nav') for src in sources.values()):
            raise BookError('目标书目录与正文或附文混排，请拆分后重新导入。')
        multiple = {sid: Counter(seg['path'] for seg in src['segments'].values()) for sid, src in sources.items()}
        layout_pages = (self.full.layout or {}).get('pages', []) if self.full else []
        replace_front = [p for p in layout_pages if p['role'] == 'front' and p.get('matter_mode') == 'replace']
        replace_back = [p for p in layout_pages if p['role'] == 'back' and p.get('matter_mode') == 'replace']
        has_front_intro = any(p.get('matter_kind') == 'intro' for p in replace_front) or len(replace_front) >= 2
        has_front_preface = bool(replace_front)
        has_back_slot = bool(replace_back)

        excluded = []
        has_info_page = False
        extracted_intro = None
        extracted_preface = None
        extracted_afterword = None

        for n, active in walk(state['tree']):
            if not active or n['children'] or len(n['segments']) != 1:
                continue
            cid = n['segments'][0]
            source = sources.get(n['source_id'])
            if not source:
                # TXT source: extract explicit 简介 / 后记 nodes only when master has a styled slot.
                txt_title = n['title'].strip()
                if txt_title in {'简介', '内容简介'} and has_front_intro and extracted_intro is None:
                    body = parse_xml((directory / 'sources' / n['source_id'] / 'segments' / (cid + '.xhtml')).read_bytes())
                    blocks = extract_matter_blocks(body, txt_title)
                    if blocks:
                        extracted_intro = {'title': txt_title, 'blocks': blocks}
                        n['included'] = False
                        excluded.append(n['title'])
                elif txt_title in {'后记', '完本感言', '完结感言', '作者感言'} and has_back_slot and extracted_afterword is None:
                    body = parse_xml((directory / 'sources' / n['source_id'] / 'segments' / (cid + '.xhtml')).read_bytes())
                    blocks = extract_matter_blocks(body, txt_title)
                    if blocks:
                        extracted_afterword = {'title': txt_title, 'blocks': blocks}
                        n['included'] = False
                        excluded.append(n['title'])
                continue
            seg = source['segments'].get(cid)
            if not seg:
                continue
            body = parse_xml((directory / 'sources' / source['id'] / 'segments' / (cid + '.xhtml')).read_bytes())
            if multiple[source['id']][seg['path']] > 1:
                continue
            role = role_for(body, seg['path'], n['title'], source.get('cover'), target=True)
            if role not in {'front', 'back', 'cover'}:
                continue
            if role == 'cover':
                n['included'] = False
                excluded.append(n['title'])
                if n['id'] in state.get('reading_order', []):
                    state['reading_order'].remove(n['id'])
                continue
            kind = classify_matter_kind(body, seg['path'], n['title'], n['title'], role)
            if is_info_node(n, {cid: seg}) or kind == 'titlepage':
                has_info_page = True
                n['included'] = False
                excluded.append(n['title'])
                if n['id'] in state.get('reading_order', []):
                    state['reading_order'].remove(n['id'])
                continue
            blocks = extract_matter_blocks(body, n['title'])
            if role == 'front' and kind == 'intro' and blocks and extracted_intro is None:
                if has_front_intro or replace_front:
                    extracted_intro = {'title': n['title'], 'blocks': blocks}
                    n['included'] = False
                    excluded.append(n['title'])
                    if n['id'] in state.get('reading_order', []):
                        state['reading_order'].remove(n['id'])
            elif role == 'front' and blocks and extracted_preface is None:
                if has_front_preface:
                    extracted_preface = {'title': n['title'], 'blocks': blocks}
                    n['included'] = False
                    excluded.append(n['title'])
                    if n['id'] in state.get('reading_order', []):
                        state['reading_order'].remove(n['id'])
            elif role == 'back' and blocks and extracted_afterword is None:
                if has_back_slot:
                    extracted_afterword = {'title': n['title'], 'blocks': blocks}
                    n['included'] = False
                    excluded.append(n['title'])
                    if n['id'] in state.get('reading_order', []):
                        state['reading_order'].remove(n['id'])

        if extracted_intro is None:
            desc = str(target_meta.get('description') or '').strip()
            if desc:
                extracted_intro = {
                    'title': '内容简介',
                    'blocks': [ET.tostring(x('p', text=line.strip()), encoding='unicode')
                               for line in desc.splitlines() if line.strip()],
                }

        active_chapters = sum(bool(n['segments']) and not is_info_node(n) for n, active in walk(state['tree']) if active)
        book_info = {
            'has_info_page': has_info_page,
            'title': str(target_meta.get('title') or state['metadata'].get('title') or '未命名').strip(),
            'author': str(target_meta.get('author') or '').strip() or '未知',
            'source_url': safe_external_url(target_meta.get('source_url', '')),
            'chapter_count': active_chapters,
            'status': completion_status_label(target_meta.get('status', '')),
            'extra_notes': [],
        }
        return excluded, {
            'book_info': book_info,
            'intro': extracted_intro,
            'preface': extracted_preface,
            'afterword': extracted_afterword,
        }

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
        name = epub_name(item['result']['title'], item['pid'])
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
            if operation in ('master', 'binding'):
                if len(self.batches) >= 4:
                    raise BookError('已打开 4 个制书任务，请先关闭其他合订或迁移窗口。')
                token = secrets.token_hex(16)
                if operation == 'binding':
                    from binding import Binding
                    self.batches[token] = Binding(self.projects, self.root / token)
                    return dict(batch=token, limit=MAX_BOOKS, mobi=bool(converter()))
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
            if not isinstance(batch, Batch):
                return batch.action(operation, params, payload)
            if operation == 'choose':
                return batch.choose(payload.get('sample'), payload.get('decorations'), payload.get('mode', 'style'),
                                    payload.get('index', 0), payload.get('roles'), payload.get('options'))
            if operation == 'inspect':
                return batch.inspect(payload.get('index', 0))
            if operation == 'cover':
                return batch.cover()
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
