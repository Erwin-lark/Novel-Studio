"""Retain approved EPUB pages and compile chapter layouts without master prose."""
from __future__ import annotations

import copy
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

from books import (EPUB, NUM, TEXT_TYPES, BookError, atomic_json, checked_zip, elements,
                   local, nav_has_prose, parse_xml, resolve, safe_path, sanitize, scene_break, text_of, uid, x)

TYPE = '{' + EPUB + '}type'
HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
CONTAINERS = {'article', 'section', 'div', 'main', 'header'}
ROLES = {'cover', 'front', 'back', 'chapter', 'volume', 'omit'}
SLOT = 'data-studio-slot'
ORNAMENT = re.compile(r'ornament|decor|flourish|vignette|filigree|adorn|fleur|花饰|装饰|纹样', re.I)
DIVIDER = re.compile(r'divider|separator|scene[-_ ]?break|分隔', re.I)
VOLUME = re.compile(r'^(?:第\s*' + NUM + r'\s*[卷部篇集]|[卷部]\s*' + NUM + r'|volume\b|part\b)', re.I)


def role_for(body, path, title, cover, *, target=False):
    types = set(body.get(TYPE, '').split())
    if len(body) == 1:
        types.update(body[0].get(TYPE, '').split())
    name = Path(path).stem.lower().strip('0123456789_-')
    if types & {'part', 'volume'}:
        return 'volume'
    if types & {'chapter', 'prologue', 'epilogue', 'bodymatter'} or sum(local(el.tag) in HEADINGS for el in body.iter()) > 1:
        return 'chapter'
    if VOLUME.match(title):
        return 'volume'
    if 'cover' in types or (not text_of(body).strip() and name in {'cover', 'coverpage'}) or title == '封面':
        return 'cover'
    if not text_of(body).strip() and cover and any(resolve(path, el.get('src', ''))[0] == cover for el in elements(body, 'img')):
        return 'cover'
    if types & {'footnotes', 'endnotes', 'rearnotes'} or name in {'notes', 'footnotes', 'endnotes'}:
        return 'omit'
    # A file called “back” or “title” can still be a story chapter. Only
    # exclude unambiguous publication pages from a target's reading order.
    if target:
        if types & {'titlepage', 'halftitlepage', 'copyright-page', 'dedication', 'imprint'} or (
                name in {'titlepage', 'copyright', 'halftitle'} or title in {'版权页', '扉页', '书名页'}):
            return 'front'
        if types & {'colophon', 'acknowledgments', 'about-the-author'} or title in {'封底', '作者简介', '致谢'}:
            return 'back'
        return 'chapter'
    if (types & {'frontmatter', 'titlepage', 'halftitlepage', 'copyright-page', 'dedication', 'imprint'}
            or name in {'titlepage', 'title', 'copyright', 'front', 'dedication', 'halftitle'}
            or title in {'版权', '版权页', '扉页', '献词', '书名页'}):
        return 'front'
    if (types & {'backmatter', 'colophon', 'acknowledgments', 'about-the-author'}
            or name in {'back', 'colophon', 'afterword', 'acknowledgments', 'backmatter', 'about'}
            or title in {'封底', '后记', '作者简介', '致谢'}):
        return 'back'
    return 'chapter'


def clean(body, *, target=False):
    sanitize(body)
    for el in body.iter():
        for child in list(el):
            if local(child.tag).lower() in {'foreignobject', 'animate', 'animatetransform', 'animatemotion',
                                           'set', 'discard', 'audio', 'video', 'source', 'track'}:
                if target:
                    raise BookError('目标章页含动态图片或音视频，无法完整保留，请先转为静态内容。')
                i = list(el).index(child)
                if child.tail:
                    if i:
                        el[i-1].tail = (el[i-1].tail or '') + child.tail
                    else:
                        el.text = (el.text or '') + child.tail
                el.remove(child)
        for attr in list(el.attrib):
            if local(attr).lower() in {'base', 'ping', 'srcset', 'target', 'download', 'background', 'data'}:
                del el.attrib[attr]
    return body


def styles(document, path):
    sheets = []
    for el in document.iter():
        if local(el.tag) == 'link' and 'stylesheet' in el.get('rel', '').split():
            sheet, _ = resolve(path, el.get('href', ''))
            if not sheet:
                raise BookError('母版依赖外部样式表，请改用本地样式表或仅迁移样式。')
            sheets.append({'path': sheet, 'media': el.get('media', '')})
        elif local(el.tag) == 'style':
            sheets.append({'css': text_of(el), 'media': el.get('media', '')})
    return sheets


class Master:
    """Unclassified pages default to replacement slots. Review roles before retaining any page."""
    def __init__(self, directory, source):
        self.root = directory / 'sources' / source['id']
        self.source = source
        self.pages = []
        self.warnings = set()
        self.nav = None
        with checked_zip((self.root / 'original.epub').read_bytes()) as archive:
            entries = {safe_path(i.filename): i for i in archive.infolist() if not i.is_dir()}
            def read(path):
                if path not in entries:
                    raise BookError('母版页面缺失，请先修复原书。')
                return parse_xml(archive.read(entries[path]))
            opf_path = elements(read('META-INF/container.xml'), 'rootfile')[0].get('full-path')
            opf = read(safe_path(opf_path))
            manifest = {n.get('id'): n for n in elements(opf, 'item')}
            self.direction = elements(opf, 'spine')[0].get('page-progression-direction')
            spine = [n.get('idref') for n in elements(opf, 'itemref')]
            nav_id = next((k for k, el in manifest.items() if 'nav' in el.get('properties', '').split()), None)
            seen = set()
            for key in spine + ([nav_id] if nav_id and nav_id not in spine else []):
                item = manifest[key]
                path, _ = resolve(opf_path, item.get('href'))
                if item.get('media-type') not in TEXT_TYPES or path in seen:
                    raise BookError('母版含非 XHTML 章页或重复的阅读顺序，请整理后重试或仅迁移样式。')
                seen.add(path)
                doc = read(path)
                if any(local(el.tag).lower() in {'script', 'iframe', 'object', 'embed', 'form', 'video', 'audio'}
                       or any(local(k).lower().startswith('on') for k in el.attrib) for el in doc.iter()):
                    self.warnings.add('活动内容和音视频将移除。')
                body = next(iter(elements(doc, 'body')), None)
                if body is None:
                    raise BookError('母版页面缺少正文容器。')
                title = text_of(next(iter(elements(doc, 'title')), None)).strip() or Path(path).stem
                page = dict(path=path, title=title, sheets=styles(doc, path), body=clean(body),
                            html={k: v for k, v in doc.attrib.items() if k in {'class', 'dir'}})
                for el in body.iter():
                    el.attrib.pop(SLOT, None)
                    el.attrib.pop('data-studio-heading', None)
                if key == nav_id:
                    self.nav = dict(page, position=len(self.pages) if key in spine else None)
                else:
                    page['role'] = role_for(body, path, title, source.get('cover'))
                    self.pages.append(page)
        if not self.nav:
            self.warnings.add('母版没有可复用的 EPUB 3 目录页，将按目标目录生成导航。')
        elif nav_has_prose(self.nav['body']):
            raise BookError('目录与正文或附文混排，请拆分为独立目录页或选择仅迁移样式。')
        if source.get('cover') and source['cover'] not in source['resources']:
            raise BookError('母版封面缺失，请修复后重试或仅迁移样式。')
        if any(p['role'] in {'front', 'back'} for p in self.pages):
            self.warnings.add('前后页将连同文字整页保留，请核对这些页面的用途。')
        self.initial_warnings = self.warnings.copy()

    def review(self):
        cover = self.source.get('cover')
        return dict(title=self.source['title'], author=self.source['author'], cover=bool(cover),
                    thumbnail=self.source['resources'].get(cover) in {'image/jpeg', 'image/png', 'image/gif', 'image/webp'},
                    warnings=sorted(self.warnings), pages=[dict(label=p['title'][:100], path=p['path'], role=p['role'])
                                                          for p in self.pages])

    def compile(self, roles):
        self.warnings = self.initial_warnings.copy()
        if roles is None:
            roles = [p['role'] for p in self.pages]
        if not isinstance(roles, list) or len(roles) != len(self.pages) or any(r not in ROLES for r in roles):
            raise BookError('请重新核对母版页面。')
        if 'chapter' not in roles or roles.count('cover') > 1:
            raise BookError('请至少选择一个章页版型，并只保留一张封面页。')
        pages = []
        if self.source.get('cover') and 'cover' not in roles:
            self.warnings.add('母版只有封面图，将为它生成独立封面页。')
        if 'volume' not in roles:
            self.warnings.add('分卷将使用章标题版式。')
        for i, (original, role) in enumerate(zip(self.pages, roles)):
            if role == 'omit':
                continue
            page = copy.deepcopy(original)
            page.update(role=role, index=i)
            if role in {'chapter', 'volume'}:
                skeleton(page, self.warnings)
                page.pop('title')
            page['body'] = ET.tostring(page['body'], encoding='unicode')
            pages.append(page)
        nav = None
        if self.nav:
            nav = copy.deepcopy(self.nav)
            navigation_layout(nav, self.warnings)
            nav['body'] = ET.tostring(nav['body'], encoding='unicode')
        self.layout = dict(pages=pages, nav=nav, direction=self.direction)
        return sorted(self.warnings)

    def install(self, directory, state):
        source = self.source
        sid, sample = uid('b'), uid('s')
        root = directory / 'sources' / sid
        meta = source.get('metadata', {})
        state['metadata'] = dict(title=source['title'], author=source['author'],
                                 language=meta.get('language') or 'zh-CN', description=meta.get('description', '').replace('\r', ''))
        state['extra_dc'] = [[k, v] for k, v in source.get('extra_dc', []) if k != 'identifier']
        state.pop('uploaded_cover', None)
        state['cover'] = {'kind': 'template' if source.get('cover') else 'none'}
        state['template'] = dict(source_id=sid, sample_id=sample, include_content=False, full=True)
        # Only store the compiled layout. The staged render determines which resources to keep.
        catalog = dict(id=sid, filename='完整母版', title=source['title'], author=source['author'], format='epub',
                       cover=source.get('cover'), resources=source['resources'], segments={}, warnings=sorted(self.warnings),
                       default_sample=sample, layout=self.layout, file_hash=source['file_hash'],
                       samples=[dict(id=sample, label='按母版卷章顺序套用', path='layout.xhtml', css=[], inline_css='',
                                     heading_tag='h2', heading_class='', p_class='', body_class='')])
        atomic_json(root / 'source.json', catalog)
        if (self.root / 'assets').is_dir():
            shutil.copytree(self.root / 'assets', root / 'assets')


def attributes(el):
    return {key: value for key, value in el.attrib.items() if key in {'class', 'style', 'dir', 'align'}}


def skeleton(page, warnings):
    body = page['body']
    parents = {child: el for el in body.iter() for child in el}
    heading = next((el for el in body.iter() if local(el.tag) in HEADINGS or
                    (local(el.tag) == 'p' and re.search('title|heading|章名', el.get('class', ''), re.I))), None)
    order = list(body.iter())
    start = order.index(heading) + 1 if heading is not None else 0
    paragraphs = [el for el in order[start:] if local(el.tag) == 'p' and not scene_break(el)
                  and text_of(el).strip() and local(parents[el].tag) in CONTAINERS | {'body'}]
    if not paragraphs and page['role'] == 'chapter':
        raise BookError('章页「' + page['title'][:60] + '」缺少可替换的 p 段落。请调整页面用途或改选仅迁移样式。')
    if heading is None:
        warnings.add('部分章页没有独立标题，将保留目标书的标题结构。')
    if sum(local(el.tag) in HEADINGS for el in body.iter()) > 1:
        warnings.add('同页含多个标题，将按首个标题和段落版式拆分目标章页。')
    first = paragraphs[0] if paragraphs else None
    if first is not None:
        parent = parents[first]
        normal = next((p for p in paragraphs[1:] if parents[p] is parent), first)
        page['first'], page['normal'] = attributes(first), attributes(normal)
        if len(first) and local(first[0].tag) == 'span' and len(text_of(first[0])) == 1 and not (first.text or '').strip():
            page['initial'] = attributes(first[0])
        if any(parents[p] is not parent for p in paragraphs):
            warnings.add('跨多个容器的段落将集中放入首段所在容器。')
        if any(attributes(p) != page['normal'] for p in paragraphs[2:]):
            warnings.add('章页含多种正文段落，将按首段和常规段落两种样式套用。')
    divider = next((el for el in body.iter() if local(el.tag) == 'hr' or scene_break(el)
                    or (not text_of(el).strip() and DIVIDER.search(el.get('class', '')))), None)
    if divider is not None:
        divider.set(SLOT, 'divider')
    keep = {body}
    for el in (heading, first, divider):
        while el is not None:
            keep.add(el)
            el = parents.get(el)
    if heading is not None:
        dest = next((child for child in heading.iter() if (child.text or '').strip()
                     and local(child.tag) in {'span', 'strong', 'em'}), heading)
        for child in heading.iter():
            child.text = child.tail = None
            for attr in ('title', 'aria-label', 'alt'):
                child.attrib.pop(attr, None)
        dest.set(SLOT, 'label')
        heading.set('data-studio-heading', '1')
    if first is not None:
        first[:] = []
        first.text = None
        first.set(SLOT, 'flow')

    def trim(parent):
        parent.text = None
        for attr in ('title', 'aria-label'):
            parent.attrib.pop(attr, None)
        for el in list(parent):
            el.tail = None
            if el is heading or el is first:
                continue
            if el is divider:
                for child in el.iter():
                    child.text = child.tail = None
                continue
            if el in keep:
                trim(el)
                continue
            hint = ' '.join(child.get('class', '') + ' ' + child.get('src', '') for child in el.iter())
            if not text_of(el).strip() and (ORNAMENT.search(hint) or (local(parent.tag) == 'header' and elements(el, 'img'))):
                continue
            if any(local(c.tag) in {'img', 'svg'} for c in el.iter()):
                warnings.add('未标为装饰的母版正文插图将移除。')
            parent.remove(el)
    trim(body)
    if first is None:
        body.append(x('p', {SLOT: 'flow'}))


def navigation_layout(nav, warnings):
    body = nav['body']
    toc = next((el for el in elements(body, 'nav') if 'toc' in el.get(TYPE, '').split()
                or el.get('role') == 'doc-toc'), None)
    if toc is None:
        raise BookError('无法识别母版目录，请检查 epub:type="toc" 或选择仅迁移样式。')
    for el in body.iter():
        for child in list(el):
            if local(child.tag) == 'nav' and child is not toc:
                el.remove(child)
                warnings.add('页码表和地标将移除，目录按新书重建。')
    listing = next((el for el in toc if local(el.tag) in {'ol', 'ul'}), None)
    if listing is None:
        raise BookError('母版目录缺少列表结构，请选择仅迁移样式。')
    nav['levels'] = []
    level = listing
    while level is not None:
        li = next(iter(elements(level, 'li')), None)
        if li is None:
            break
        link = next((el for el in li if local(el.tag) in {'span', 'a'}), None)
        level_style = {'ol': attributes(level), 'li': attributes(li), 'a': attributes(link) if link is not None else {}}
        if link is not None and len(link) and local(link[0].tag) == 'span':
            level_style['span'] = attributes(link[0])
        nav['levels'].append(level_style)
        level = next((el for entry in level for el in entry if local(el.tag) in {'ol', 'ul'}), None)
    listing[:] = []
    listing.text = None
    listing.set(SLOT, 'toc')


def safe_css(css):
    """Allow local styles, rejecting CSS that can evade URL rewriting or inject prose."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    if len(css) > 1024 * 1024 or re.search(
            r'(?i)\\|[\x00-\x08\x0b\x0e-\x1f]|expression\s*\(|behavior\s*:|-moz-binding|'
            r'@(?!(?:import|media|supports|page|font-face|charset|namespace|keyframes|layer)\b)|'
            r'image-set\s*\(|(?:^|[\s:(])(?:image|src|paint|element)\s*\(|javascript:|file:', css):
        raise BookError('母版样式包含无法安全解析的规则，请简化样式或仅迁移样式。')
    if re.search(r'''(?i)(?:^|[;{])\s*content\s*:(?!\s*(?:["']\s*["']\s*(?:[;}]|$)|none\b|normal\b|url\())''', css):
        raise BookError('样式含自动生成的文字，请移除后重试或仅迁移样式。')
    if re.search(r'(?i)(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0*)?\s*[;}])', css):
        raise BookError('母版含隐藏内容的样式，请核对并移除后重试或仅迁移样式。')
    return css


def flatten(container):
    """Unwrap plain target layout containers, retaining semantic sections and anchor IDs."""
    result = []
    for el in container:
        if (local(el.tag) in CONTAINERS and set(el.attrib) <= {'id', TYPE} and el.get(TYPE, '') in {'', 'bodymatter', 'chapter'}
                and not (el.text or '').strip()
                and not (el.tail or '').strip()):
            if el.get('id'):
                result.append(x('span', {'id': el.get('id')}))
            result.extend(flatten(el))
        else:
            result.append(el)
    return result


def replace(parent, old, children):
    i = list(parent).index(old)
    parent[i:i+1] = children


def style_attrs(node, attrs):
    node.attrib.update({key: value for key, value in attrs.items() if key in {'class', 'dir', 'align', 'style'}})


class Edition:
    def __init__(self, renderer):
        self.r = renderer
        self.sid = renderer.template_id
        self.catalog = renderer.sources[self.sid]
        layout = self.catalog['layout']
        self.direction = layout.get('direction')
        self.nav = layout['nav']
        self.pages = {}
        self.aux = {}
        self.front, self.back = [], []
        self.sheets = {}
        self.used = set()
        self.import_count = 0
        self.expanded_bytes = 0
        groups = {'chapter': [], 'volume': []}
        for page in layout['pages']:
            role = page['role']
            if role in groups:
                groups[role].append(page)
                continue
            if role == 'cover' and renderer.state['cover']['kind'] != 'template' and self.catalog.get('cover'):
                continue
            key = 'page-' + str(int(page['index']))
            self.aux[key] = page
            (self.back if role == 'back' else self.front).append(key)
            renderer.doc_map[self.sid, page['path']] = key + '.xhtml'
        if not groups['chapter']:
            raise BookError('完整母版缺少章页版型。')
        if self.nav:
            renderer.doc_map[self.sid, self.nav['path']] = 'nav.xhtml'
            position = self.nav['position']
            if position is not None:
                side = self.back if position > groups['chapter'][-1]['index'] else self.front
                side.insert(sum(self.aux[k]['index'] < position for k in side), 'nav')
        counters = dict(volume=0, chapter=0)
        order = renderer.state.get('reading_order', [])
        sequence = iter(order)
        nodes = {n['id']: n for n in renderer.active_nodes if not n.get('alias') or n['segments']}
        original = set(order)
        if order and (len(original) != len(order) or original != set(renderer.owner.values())):
            raise BookError('阅读顺序与书稿内容不一致，请核对目录。')
        for key in nodes:
            nid = next(sequence) if key in original else key
            n = nodes[nid]
            role = 'volume' if groups['volume'] and (not n['segments'] or VOLUME.match(n['title'])) else 'chapter'
            choices = groups[role]
            page = choices[counters[role] % len(choices)]
            counters[role] += 1
            self.pages[nid] = page
            renderer.doc_map.setdefault((self.sid, page['path']), nid + '.xhtml')

    def prepare(self, page, preview):
        body = clean(parse_xml(page['body']))
        if local(body.tag) != 'body':
            raise BookError('母版页面结构无效。')
        self.r.rewrite(body, self.sid, page['path'], preview)
        return body

    def inline(self, el, page, preview):
        if 'style' in el.attrib:
            el.set('style', self.r.css(el.get('style'), self.sid, page['path'], preview))

    def document(self, title, page, body, preview, node=None):
        key = (page['path'], preview)
        if key not in self.sheets:
            css = []
            for item in page['sheets']:
                path = item.get('path', page['path'])
                if 'path' in item:
                    if self.catalog['resources'].get(path) != 'text/css':
                        raise BookError('母版样式表缺失，请修复后重试或仅迁移样式。')
                    self.used.add(path)
                    raw = (self.r.directory / 'sources' / self.sid / 'assets' / safe_path(path)).read_text('utf-8-sig')
                else:
                    raw = item['css']
                self.import_count = 0
                self.expanded_bytes = 0
                rules = self.r.css(raw, self.sid, path, preview, {(self.sid, path)})
                media = item['media']
                if media:
                    if not re.fullmatch(r'[\w\s().,:-]+', media):
                        raise BookError('母版媒体查询无法映射。')
                    rules = '@media ' + media + ' {' + rules + '}'
                css.append(rules)
            self.sheets[key] = '\n'.join(css)
        css = self.sheets[key]
        if node:
            css += self.r.overrides(node)
        return self.r.document(title, body, css, preview, page['html'])

    def chapter(self, n, target, preview):
        page = self.pages.get(n['id'])
        if page is None:
            raise BookError('请先将此章纳入成书再预览。')
        body = self.prepare(page, preview)
        parents = {child: parent for parent in body.iter() for child in parent}
        slots = {el.attrib.pop(SLOT): el for el in body.iter() if SLOT in el.attrib}
        heading = next((el for el in body.iter() if el.attrib.pop('data-studio-heading', None)), None)
        flow = slots['flow']
        divider = slots.get('divider')
        if divider is not None:
            parents[divider].remove(divider)
        blocks = flatten(target)
        expected = text_of(target).strip()
        if (target.text or '').strip():
            blocks.insert(0, x('p', text=target.text))
        # Move the actual target heading, including inline links and nested IDs.
        # A leading illustration or prose must remain before the heading.
        anchors = []
        while blocks and local(blocks[0].tag) == 'span' and blocks[0].get('id') and not len(blocks[0]) and not (
                (blocks[0].text or '').strip() or (blocks[0].tail or '').strip()):
            anchors.append(blocks.pop(0))
        title = blocks[0] if blocks and local(blocks[0].tag) in HEADINGS else None
        if heading is not None:
            if title is None:
                parents[heading].remove(heading)
            else:
                blocks.pop(0)
                for anchor in anchors:
                    heading.append(anchor)
                anchors.clear()
                dest = slots['label']
                dest.text = title.text
                dest.extend(list(title))
                for key, val in title.attrib.items():
                    if key != 'class':
                        heading.set(key, val)
                heading.tail = title.tail
                if {**self.r.state['style'], **n.get('style', {})}.get('heading_align', 'template') != 'template':
                    heading.set('class', (heading.get('class', '') + ' studio-title').strip())
        first = True
        for parent in (el for block in blocks for el in block.iter()):
            if local(parent.tag) not in {'p', 'hr'}:
                continue
            if local(parent.tag) == 'hr' or scene_break(parent):
                if divider is not None:
                    style_attrs(parent, attributes(divider))
                    if local(parent.tag) == 'hr' and local(divider.tag) != 'hr':
                        parent.tag = divider.tag
                    if local(parent.tag) != 'hr':
                        parent.extend(copy.deepcopy(list(divider)))
                continue
            if not text_of(parent).strip():
                continue
            style_attrs(parent, page.get('first' if first else 'normal', {}))
            self.inline(parent, page, preview)
            if first and 'initial' in page:
                start = next((el for el in parent.iter() if (el.text or '').strip()), None)
                if start is None or local(start.tag) not in {'p', 'span', 'em', 'strong', 'b', 'i', 'a'}:
                    first = False
                    continue
                match = re.match(r'(\s*)(\S)(.*)', start.text, re.S)
                cap = x('span', text=match[2])
                style_attrs(cap, page['initial'])
                self.inline(cap, page, preview)
                start.text, cap.tail = match[1], match[3]
                start.insert(0, cap)
            first = False
        replace(parents[flow], flow, anchors + blocks)
        if text_of(body).strip() != expected:
            raise BookError('章页结构会改变原文顺序，请调整母版页面用途或仅迁移样式。')
        return body

    def navigation(self, listing, preview):
        page = self.nav
        body = self.prepare(page, preview)
        slot = next(el for el in body.iter() if el.get(SLOT) == 'toc')
        slot.attrib.pop(SLOT)
        slot.extend(list(listing))
        def decorate(ol, depth):
            if not page['levels']:
                return
            level = page['levels'][min(depth, len(page['levels'])-1)]
            for el in [ol, *ol]:
                style_attrs(el, level[local(el.tag)])
                self.inline(el, page, preview)
            for li in ol:
                a = li[0]
                style_attrs(a, level['a'])
                self.inline(a, page, preview)
                if 'span' in level:
                    span = x('span', text=a.text)
                    style_attrs(span, level['span'])
                    self.inline(span, page, preview)
                    a.text = None
                    a.append(span)
                if len(li) > 1:
                    decorate(li[1], depth+1)
        decorate(slot, 0)
        return self.document(page['title'], page, body, preview)

    def extra(self, key, preview):
        page = self.aux[key]
        body = self.prepare(page, preview)
        return self.document(page['title'], page, body, preview)

    def prune(self):
        """Keep dependencies of every reusable variant, including unused volume/last pages."""
        for page in self.catalog['layout']['pages']:
            if page['role'] in {'chapter', 'volume'}:
                self.document('', page, self.prepare(page, False), False)
                for field in ('first', 'normal', 'initial'):
                    self.inline(x('span', page.get(field, {}).copy()), page, False)
        if self.r.issues:
            raise BookError('母版有无法映射的引用：' + '；'.join(self.r.issues[:3]))
        root = self.r.directory / 'sources' / self.sid
        self.used.update(path for path in self.catalog['resources'] if 'assets/' + self.sid + '/' + path in self.r.resources)
        for path in set(self.catalog['resources']) - self.used:
            (root / 'assets' / safe_path(path)).unlink()
            del self.catalog['resources'][path]
        atomic_json(root / 'source.json', self.catalog)
