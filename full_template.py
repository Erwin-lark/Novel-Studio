"""Retain approved EPUB pages and compile chapter layouts without master prose."""
from __future__ import annotations

import copy
import re
import shutil
from pathlib import Path
from xml.etree import ElementTree as ET

from books import (EPUB, NUM, TEXT_TYPES, XHTML, BookError, atomic_json, checked_zip, completion_status_label,
                   elements, local, nav_has_prose, normalize_completion_status, parse_xml, read_toc,
                   resolve, safe_external_url, safe_path, sanitize, scene_break, text_of, uid, walk, x)

TYPE = '{' + EPUB + '}type'
HEADINGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
CONTAINERS = {'article', 'section', 'div', 'main', 'header'}
ROLES = {'cover', 'front', 'back', 'chapter', 'volume', 'omit'}
MATTER_MODES = {'replace', 'keep_source', 'omit'}
MATTER_KIND_LABELS = {
    'titlepage': '扉页 / 说明卡',
    'intro': '内容简介',
    'preface': '前言 / 序',
    'reader_guide': '阅读器设置说明',
    'afterword': '后记 / 感言',
    'front_other': '前置附页',
    'back_other': '后置附页',
}
SLOT = 'data-studio-slot'
ORNAMENT = re.compile(r'ornament|decor|flourish|vignette|filigree|adorn|fleur|top[-_]?img|header[-_]?img|banner|花饰|装饰|纹样', re.I)
DIVIDER = re.compile(r'divider|separator|scene[-_ ]?break|分隔', re.I)
VOLUME = re.compile(r'^(?:第\s*' + NUM + r'\s*[卷部篇集]|[卷部]\s*' + NUM + r'|volume\b|part\b)', re.I)
CHAPTER_SEQ = re.compile(
    r'^(第\s*' + NUM + r'\s*[卷部篇集章回话节]|(?:chapter|ch\.?|volume|vol\.?|part|prologue|epilogue)\s*[A-Za-z0-9.\-]+|'
    r'序章|序言|序幕|楔子|引子|尾声|终章|大结局|番外(?:\s*' + NUM + r')?)'
    r'(\s*[:：、.\-]?\s*)(.+)$',
    re.I,
)
FRONT_STEMS = {'titlepage', 'title', 'copyright', 'front', 'dedication', 'halftitle', 'pretxt', 'ins', 'instruction', 'info', 'bookinfo', 'book-info', 'preface'}
FRONT_TITLES = {'版权', '版权页', '扉页', '献词', '书名页', '制作说明', '简版制作说明', '阅读说明', '排版说明', '内容简介', '作品简介', '书籍信息'}
BACK_STEMS = {'back', 'colophon', 'afterword', 'acknowledgments', 'backmatter', 'about', 'post'}
BACK_TITLES = {'封底', '后记', '作者简介', '致谢', '完本感言', '完结感言', '作者感言', '全书完'}
READER_GUIDE_RE = re.compile(r'多看阅读|多看设置|微信读书|掌阅|预设背景|调整字体大小|排版设为|最佳阅读效果|font[- ]?size|阅读设置', re.I)
TITLEPAGE_KIND_RE = re.compile(r'titlepage|book[-_]?info|copyright|halftitle|imprint|instruction|制作说明|简版制作说明|排版说明|出版说明|版权|扉页|书名页|书籍信息', re.I)
INTRO_KIND_RE = re.compile(r'pretxt|synopsis|blurb|intro(?:duction)?|内容简介|作品简介|内容提要|故事梗概|^简介$', re.I)
PREFACE_KIND_RE = re.compile(r'preface|foreword|dedication|序言|自序|前言|导读|引语|献词|^序$', re.I)
AFTERWORD_KIND_RE = re.compile(r'post(?:script)?|afterword|colophon|acknowledgments|about|后记|完本感言|完结感言|作者感言|全书完|致谢|封底|作者简介', re.I)
SAFE_INLINE_TAGS = {'a', 'em', 'strong', 'b', 'i', 'u', 's', 'sub', 'sup', 'br', 'span', 'code', 'small'}
BLOCKED_MATTER_TAGS = {'table', 'form', 'input', 'button', 'select', 'textarea', 'audio', 'video'}


def role_for(body, path, title, cover, *, target=False, heading='', toc_label='', toc_has_children=False):
    types = set(body.get(TYPE, '').split())
    if len(body) == 1:
        types.update(body[0].get(TYPE, '').split())
    name = Path(path).stem.lower().strip('0123456789_- ')
    labels = [lbl.strip() for lbl in (title, heading, toc_label) if lbl and lbl.strip()]
    if types & {'part', 'volume'}:
        return 'volume'
    if any(VOLUME.match(lbl) for lbl in labels):
        return 'volume'
    if toc_has_children and sum(len(text_of(p).strip()) for p in elements(body, 'p')) < 80:
        return 'volume'
    if types & {'chapter', 'prologue', 'epilogue', 'bodymatter'}:
        return 'chapter'
    # A file called “back” or “title” can still be a story chapter. Only
    # exclude unambiguous publication pages from a target's reading order.
    if target:
        if types & {'titlepage', 'halftitlepage', 'copyright-page', 'dedication', 'imprint', 'preface', 'foreword', 'abstract'} or (
                name in {'titlepage', 'copyright', 'halftitle', 'bookinfo', 'book-info', 'preface', 'foreword'}
                or any(lbl in {'版权页', '扉页', '书名页', '书籍信息', '内容简介', '作品简介', '前言', '序言', '自序', '出版说明'} for lbl in labels)):
            return 'front'
        if types & {'colophon', 'acknowledgments', 'about-the-author', 'afterword', 'postscript'} or (
                name in {'afterword', 'postscript', 'colophon', 'acknowledgments'}
                or any(lbl in {'封底', '作者简介', '致谢', '后记', '完本感言', '完结感言', '作者感言'} for lbl in labels)):
            return 'back'
        return 'chapter'
    if sum(local(el.tag) in HEADINGS for el in body.iter()) > 1:
        return 'chapter'
    if 'cover' in types or (not text_of(body).strip() and name in {'cover', 'coverpage'}) or any(lbl == '封面' for lbl in labels):
        return 'cover'
    if not text_of(body).strip() and cover and any(resolve(path, el.get('src', ''))[0] == cover for el in elements(body, 'img')):
        return 'cover'
    if types & {'footnotes', 'endnotes', 'rearnotes'} or name in {'notes', 'footnotes', 'endnotes'}:
        return 'omit'
    if (types & {'frontmatter', 'titlepage', 'halftitlepage', 'copyright-page', 'dedication', 'imprint'}
            or name in FRONT_STEMS
            or name.startswith(('instruction', 'pretxt'))
            or any(lbl in FRONT_TITLES or lbl.startswith(('制作说明', '阅读说明', '内容简介')) for lbl in labels)):
        return 'front'
    if (types & {'backmatter', 'colophon', 'acknowledgments', 'about-the-author'}
            or name in BACK_STEMS
            or any(lbl in BACK_TITLES for lbl in labels)):
        return 'back'
    return 'chapter'


def classify_matter_kind(body, path, title, label, role):
    """Classify a front/back page into a generic semantic slot kind."""
    types = set(body.get(TYPE, '').split())
    if len(body) == 1:
        types.update(body[0].get(TYPE, '').split())
    stem = Path(path).stem.lower()
    heading = next((text_of(el).strip() for el in body.iter() if local(el.tag) in HEADINGS and text_of(el).strip()), '')
    cues = [c for c in (stem, title, label, heading) if c]
    if any(READER_GUIDE_RE.search(c) for c in cues):
        return 'reader_guide'
    if role == 'back' or (types & {'afterword', 'postscript', 'colophon', 'acknowledgments', 'about-the-author'}) or any(
            AFTERWORD_KIND_RE.search(c) for c in cues):
        return 'afterword'
    if (types & {'abstract', 'synopsis'}) or any(INTRO_KIND_RE.search(c) for c in cues):
        return 'intro'
    if (types & {'titlepage', 'halftitlepage', 'copyright-page', 'imprint'}) or any(TITLEPAGE_KIND_RE.search(c) for c in cues):
        return 'titlepage'
    if (types & {'preface', 'foreword', 'introduction', 'dedication'}) or any(PREFACE_KIND_RE.search(c) for c in cues):
        return 'preface'
    joined_text = text_of(body)[:1200]
    if READER_GUIDE_RE.search(joined_text):
        return 'reader_guide'
    return 'front_other' if role == 'front' else 'back_other'


def _parse_css_rgb(token):
    token = token.strip().lower()
    if token.startswith('#'):
        hx = token[1:]
        if len(hx) == 3 and re.fullmatch(r'[0-9a-f]{3}', hx):
            return tuple(int(c * 2, 16) for c in hx) + (1.0,)
        if len(hx) == 6 and re.fullmatch(r'[0-9a-f]{6}', hx):
            return tuple(int(hx[i:i + 2], 16) for i in (0, 2, 4)) + (1.0,)
        return None
    m = re.match(r'rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)', token)
    if m:
        alpha = float(m.group(4)) if m.group(4) is not None else 1.0
        return int(m.group(1)), int(m.group(2)), int(m.group(3)), alpha
    return None


def _luminance(rgb):
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0


def detect_link_tone(css_text, body, primary_attrs, heading_attrs):
    """Detect whether a replaced matter card sits on a dark or light surface."""
    classes = set()
    for el in body.iter():
        classes.update(el.get('class', '').split())
    for attrs in (primary_attrs, heading_attrs):
        if attrs and attrs.get('class'):
            classes.update(attrs['class'].split())
    # Collect inline styles plus relevant CSS blocks.
    chunks = [el.get('style', '') for el in body.iter() if el.get('style')]
    for block in re.finditer(r'([^{}]+)\{([^}]*)\}', css_text):
        sel, decls = block.group(1), block.group(2)
        if 'body' in sel.lower() or any(('.' + c) in sel for c in classes):
            chunks.append(decls)
    combined = ';'.join(chunks)
    dark_bg = False
    light_fg = False
    for m in re.finditer(r'(?:^|[;\s])(background(?:-color)?|color)\s*:\s*([^;]+)', combined, re.I):
        prop, val = m.group(1).lower(), m.group(2)
        for col in re.findall(r'#[0-9a-fA-F]{3,6}\b|rgba?\([^)]+\)', val):
            parsed = _parse_css_rgb(col)
            if not parsed or parsed[3] < 0.25:
                continue
            lum = _luminance(parsed)
            if prop.startswith('background') and lum < 0.42:
                dark_bg = True
            elif prop == 'color' and lum > 0.58:
                light_fg = True
    return 'dark' if (dark_bg or light_fg) else 'light'


def matter_skeleton(page, css_text=''):
    """Extract a style-preserving replaceable skeleton for a front/back page."""
    body = copy.deepcopy(page['body'])
    for el in body.iter():
        if local(el.tag).lower() in BLOCKED_MATTER_TAGS and text_of(el).strip():
            return {'replaceable': False, 'reason': '此页包含表格或表单排版，暂不支持安全替换文字。'}
        if local(el.tag).lower() == 'svg' and any(local(c.tag).lower() in {'text', 'tspan'} and text_of(c).strip() for c in el.iter()):
            return {'replaceable': False, 'reason': '此页包含矢量内嵌文字，暂不支持安全替换文字。'}
    inline_and_matched = [el.get('style', '') for el in body.iter() if el.get('style')]
    page_classes = {c for el in body.iter() for c in el.get('class', '').split()}
    for block in re.finditer(r'([^{}]+)\{([^}]*)\}', css_text):
        sel, decls = block.group(1), block.group(2)
        if 'body' in sel.lower() or any(('.' + c) in sel for c in page_classes):
            inline_and_matched.append(decls)
    if re.search(r'(?i)position\s*:\s*(?:absolute|fixed)', ';'.join(inline_and_matched)):
        return {'replaceable': False, 'reason': '此页使用绝对定位排版，暂不支持安全替换文字。'}
    nonempty_lis = [el for el in elements(body, 'li') if text_of(el).strip()]
    parents = {child: el for el in body.iter() for child in el}
    heading = next((el for el in body.iter()
                    if (local(el.tag) in HEADINGS and (text_of(el).strip() or el.get('title', '').strip()))
                    or (local(el.tag) == 'p' and re.search(r'title|heading|post|head|ovaltitle', el.get('class', ''), re.I)
                        and 0 < len(text_of(el).strip()) < 80)), None)
    all_ps = [el for el in body.iter() if local(el.tag) == 'p' and el is not heading
              and not scene_break(el) and text_of(el).strip()
              and local(parents.get(el, body).tag) not in {'li', 'td', 'th', 'dt', 'dd'}]
    if len(nonempty_lis) >= 3 and len(nonempty_lis) > len(all_ps):
        return {'replaceable': False, 'reason': '此页以多级列表或阅读器校准格式为主，仅支持保留原文或跳过。'}
    if not all_ps and heading is None:
        return {'replaceable': False, 'reason': '此页不含可替换的标题或正文段落结构，仅支持保留原文或跳过。'}
    # Group candidate paragraphs by immediate container to find the primary prose container.
    groups = {}
    for p in all_ps:
        parent = parents.get(p, body)
        groups.setdefault(parent, []).append(p)
    container = body
    if groups:
        def container_score(item):
            parent, ps = item
            # Prefer containers whose paragraphs carry non-link prose over short promo/footnote links.
            non_link_chars = sum(len(text_of(p).strip()) for p in ps if not (len(p) == 1 and local(p[0].tag) == 'a'))
            bonus = 200 if local(parent.tag) == 'blockquote' or re.search(r'oval|card|foot|intro|content|info|note', parent.get('class', ''), re.I) else 0
            return (non_link_chars + bonus, len(ps))
        container = max(groups.items(), key=container_score)[0]
    container_ps = groups.get(container, [])
    primary_p = container_ps[0] if container_ps else None
    order = list(body.iter())
    first_pos = order.index(primary_p) if primary_p is not None else len(order)
    divider = next((el for el in container if local(el.tag) == 'hr' or scene_break(el)
                    or (not text_of(el).strip() and DIVIDER.search(el.get('class', '')))), None)
    secondary_p = None
    if container_ps:
        after_div = [p for p in container_ps[1:] if divider is not None and order.index(p) > order.index(divider)]
        secondary_p = after_div[0] if after_div else next(
            (p for p in container_ps[1:] if attributes(p) != attributes(primary_p)), None)
    primary_attrs = attributes(primary_p) if primary_p is not None else {}
    secondary_attrs = attributes(secondary_p) if secondary_p is not None else {}
    divider_spec = {'tag': local(divider.tag), 'attrs': attributes(divider)} if divider is not None else None
    heading_attrs = attributes(heading) if heading is not None else {}

    keep = {body, container}
    for el in (heading, primary_p):
        cur = el
        while cur is not None:
            keep.add(cur)
            cur = parents.get(cur)

    if heading is not None:
        dest = next((c for c in heading.iter() if (c.text or '').strip() and local(c.tag) in {'span', 'strong', 'em'}), heading)
        for child in heading.iter():
            child.text = child.tail = None
            for attr in ('title', 'aria-label', 'alt'):
                child.attrib.pop(attr, None)
        dest.set(SLOT, 'matter_title')
    if primary_p is not None:
        primary_p[:] = []
        primary_p.text = None
        primary_p.set(SLOT, 'matter_flow')
    else:
        container.append(x('p', {SLOT: 'matter_flow'}))

    def trim_matter(parent):
        parent.text = None
        for attr in ('title', 'aria-label'):
            parent.attrib.pop(attr, None)
        for el in list(parent):
            el.tail = None
            if el is heading or el is primary_p:
                continue
            if el in keep:
                trim_matter(el)
                continue
            # Preserve pure decorative images/ornaments inside wrappers (e.g. logo.jpg),
            # while stripping all source prose text, footnotes, promos, and links.
            has_graphic = bool(elements(el, 'img') or elements(el, 'svg'))
            if has_graphic and not text_of(el).strip():
                continue
            parent.remove(el)

    trim_matter(body)
    return {
        'replaceable': True,
        'reason': '',
        'skeleton': ET.tostring(body, encoding='unicode'),
        'primary_attrs': primary_attrs,
        'secondary_attrs': secondary_attrs,
        'divider': divider_spec,
        'heading_attrs': heading_attrs,
        'link_tone': detect_link_tone(css_text, page['body'], primary_attrs, heading_attrs),
    }


def extract_matter_blocks(body, title=''):
    """Extract sanitized text/inline blocks from a target front/back page."""
    clean_body = copy.deepcopy(body)
    sanitize(clean_body)

    def sanitize_inline(node_el):
        out = ET.Element('{' + XHTML + '}' + local(node_el.tag))
        if local(node_el.tag) == 'a':
            href = safe_external_url(node_el.get('href', ''))
            if href:
                out.set('href', href)
                out.set('data-studio-link', '1')
            else:
                out.tag = '{' + XHTML + '}span'
        out.text = node_el.text
        for ch in node_el:
            tag = local(ch.tag).lower()
            if tag in SAFE_INLINE_TAGS:
                sub = sanitize_inline(ch)
                sub.tail = ch.tail
                out.append(sub)
            else:
                flat = ET.Element('{' + XHTML + '}span')
                flat.text = text_of(ch)
                flat.tail = ch.tail
                out.append(flat)
        return out

    blocks = []
    skipped_first_title = False
    norm_title = re.sub(r'\s+', '', title or '')
    for el in clean_body.iter():
        tag = local(el.tag).lower()
        if tag in HEADINGS or tag == 'p':
            txt = text_of(el).strip()
            if not txt:
                continue
            if not skipped_first_title and tag in HEADINGS and norm_title and re.sub(r'\s+', '', txt) == norm_title:
                skipped_first_title = True
                continue
            skipped_first_title = True
            p = x('p')
            p.text = el.text
            for ch in el:
                ctag = local(ch.tag).lower()
                if ctag in SAFE_INLINE_TAGS:
                    sub = sanitize_inline(ch)
                    sub.tail = ch.tail
                    p.append(sub)
                else:
                    span = x('span', text=text_of(ch))
                    span.tail = ch.tail
                    p.append(span)
            blocks.append(ET.tostring(p, encoding='unicode'))
    return blocks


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
    # Remove/unwrap empty hidden anchor nodes (e.g. Sigil display:none TOC targets)
    # without allowing hidden prose text.
    for parent in list(body.iter()):
        for el in list(parent):
            st = el.get('style', '')
            if st and re.search(r'(?i)(?:display\s*:\s*none|visibility\s*:\s*hidden)', st):
                if not text_of(el).strip() and not elements(el, 'img') and not elements(el, 'svg'):
                    el_id = el.get('id')
                    if el_id:
                        anchor = x('span', {'id': el_id})
                        anchor.tail = el.tail
                        idx = list(parent).index(el)
                        parent[idx:idx + 1] = [anchor]
                    else:
                        idx = list(parent).index(el)
                        if el.tail:
                            if idx:
                                parent[idx - 1].tail = (parent[idx - 1].tail or '') + el.tail
                            else:
                                parent.text = (parent.text or '') + el.tail
                        parent.remove(el)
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
            toc_map = {}
            toc_nodes = []
            if nav_id:
                nav_item = manifest[nav_id]
                nav_p, _ = resolve(opf_path, nav_item.get('href'))
                if nav_p in entries:
                    toc_nodes = read_toc(read(nav_p), nav_p, source['id'])
            if not toc_nodes:
                ncx_item = next((el for el in manifest.values() if el.get('media-type') == 'application/x-dtbncx+xml'), None)
                if ncx_item is not None:
                    ncx_p, _ = resolve(opf_path, ncx_item.get('href'))
                    if ncx_p in entries:
                        toc_nodes = read_toc(read(ncx_p), ncx_p, source['id'], ncx=True)
            for node_item, _ in walk(toc_nodes):
                tgt = node_item.get('target')
                if tgt and tgt[0] not in toc_map:
                    toc_map[tgt[0]] = (node_item['title'], bool(node_item['children']))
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
                doc_title = text_of(next(iter(elements(doc, 'title')), None)).strip()
                heading_el = next((el for el in body.iter() if local(el.tag) in HEADINGS and (text_of(el).strip() or el.get('title', '').strip())), None)
                heading_text = (text_of(heading_el).strip() or heading_el.get('title', '').strip()) if heading_el is not None else ''
                toc_label, toc_has_children = toc_map.get(path, ('', False))
                generic_doc_title = not doc_title or bool(re.fullmatch(r'(?:chapter|page|section|part)\s*\d+(?:\s*-\s*\d+)?', doc_title, re.I))
                label = toc_label or (heading_text if generic_doc_title and heading_text else doc_title) or heading_text or Path(path).stem
                title = doc_title or toc_label or heading_text or Path(path).stem
                page = dict(path=path, title=title, label=label, sheets=styles(doc, path), body=clean(body),
                            html={k: v for k, v in doc.attrib.items() if k in {'class', 'dir'}})
                for el in body.iter():
                    el.attrib.pop(SLOT, None)
                    el.attrib.pop('data-studio-heading', None)
                if key == nav_id:
                    self.nav = dict(page, position=len(self.pages) if key in spine else None)
                else:
                    role = role_for(body, path, title, source.get('cover'),
                                    heading=heading_text, toc_label=toc_label, toc_has_children=toc_has_children)
                    p_count = sum(1 for el in elements(body, 'p') if text_of(el).strip())
                    body_types = set(body.get(TYPE, '').split())
                    if len(body) == 1:
                        body_types.update(body[0].get(TYPE, '').split())
                    page['role'] = role
                    page['_numbered'] = bool(CHAPTER_SEQ.match(label) or CHAPTER_SEQ.match(heading_text))
                    page['_explicit_chapter'] = bool(body_types & {'chapter', 'prologue', 'epilogue', 'bodymatter'})
                    page['_p_count'] = p_count
                    self.pages.append(page)
        # Context pass: pages before the first numbered story chapter/volume that lack
        # chapter cues are front matter rather than chapter templates.
        story_indices = [i for i, p in enumerate(self.pages)
                         if p['role'] in {'chapter', 'volume'} and (p['_numbered'] or p['_explicit_chapter'] or p['role'] == 'volume')]
        if story_indices:
            first_story, last_story = story_indices[0], story_indices[-1]
            for i, p in enumerate(self.pages):
                if p['role'] != 'chapter' or p['_numbered'] or p['_explicit_chapter']:
                    continue
                if i < first_story and not re.search(r'序章|序言|序幕|楔子|引子|prologue', p['title'], re.I):
                    p['role'] = 'front'
                elif i > last_story and p['_p_count'] == 0:
                    p['role'] = 'back'
        for p in self.pages:
            p.pop('_numbered', None)
            p.pop('_explicit_chapter', None)
            p.pop('_p_count', None)
        if not self.nav:
            self.warnings.add('源本为 EPUB 2（无 nav.xhtml），将按正文书目录自动生成导航页。')
        elif nav_has_prose(self.nav['body']):
            raise BookError('目录与正文或附文混排，请拆分为独立目录页或选择仅迁移样式。')
        if source.get('cover') and source['cover'] not in source['resources']:
            raise BookError('母版封面缺失，请修复后重试或仅迁移样式。')
        if any(p['role'] in {'front', 'back'} for p in self.pages):
            self.warnings.add('源本前后附页将默认保留视觉样式并替换为正文书对应内容（无对应内容将自动跳过，可在高级微调中调整）。')
        self._css_cache = {}
        for p in self.pages:
            self._prepare_matter_meta(p)
        self.initial_warnings = self.warnings.copy()

    def _page_css_text(self, page):
        parts = []
        for s in page['sheets']:
            if 'css' in s:
                parts.append(s['css'])
            elif 'path' in s:
                key = s['path']
                if key not in self._css_cache:
                    asset_file = self.root / 'assets' / safe_path(key)
                    self._css_cache[key] = asset_file.read_text('utf-8-sig', errors='replace') if asset_file.is_file() else ''
                parts.append(self._css_cache[key])
        return '\n'.join(parts)

    def _prepare_matter_meta(self, page):
        role = page['role'] if page['role'] in {'front', 'back'} else 'front'
        kind = classify_matter_kind(page['body'], page['path'], page['title'], page['label'], role)
        skel = matter_skeleton(page, self._page_css_text(page))
        page['_matter_kind'] = kind
        page['_matter_skel'] = skel
        page['_default_matter_mode'] = 'omit' if (kind == 'reader_guide' or not skel['replaceable']) else 'replace'

    def review(self):
        cover = self.source.get('cover')
        counts = {r: sum(1 for p in self.pages if p['role'] == r) for r in ('cover', 'front', 'volume', 'chapter', 'back', 'omit')}
        return dict(title=self.source['title'], author=self.source['author'], cover=bool(cover),
                    thumbnail=self.source['resources'].get(cover) in {'image/jpeg', 'image/png', 'image/gif', 'image/webp'},
                    warnings=sorted(self.warnings),
                    summary=counts,
                    extra_dc=self.source.get('extra_dc', []),
                    metadata=self.source.get('metadata', {}),
                    pages=[dict(
                        index=i,
                        label=p['label'][:100],
                        path=p['path'],
                        role=p['role'],
                        matter_kind=p['_matter_kind'],
                        matter_kind_label=MATTER_KIND_LABELS[p['_matter_kind']],
                        replaceable=p['_matter_skel']['replaceable'],
                        fallback_reason=p['_matter_skel']['reason'],
                        default_matter_mode=p['_default_matter_mode'],
                    ) for i, p in enumerate(self.pages)])

    def compile(self, roles, matter_modes=None):
        self.warnings = self.initial_warnings.copy()
        if roles is None:
            roles = [p['role'] for p in self.pages]
        if not isinstance(roles, list) or len(roles) != len(self.pages) or any(r not in ROLES for r in roles):
            raise BookError('请重新核对母版页面。')
        if 'chapter' not in roles or roles.count('cover') > 1:
            raise BookError('请至少选择一个章页版型，并只保留一张封面页。')
        modes_in = matter_modes if isinstance(matter_modes, dict) else {}
        pages = []
        omitted_matter = []
        seen_templates = set()
        if self.source.get('cover') and 'cover' not in roles:
            self.warnings.add('母版只有封面图，将为它生成独立封面页。')
        if 'volume' not in roles:
            self.warnings.add('分卷将使用章标题版式。')
        for i, (original, role) in enumerate(zip(self.pages, roles)):
            if role == 'omit':
                if original['role'] in {'front', 'back'}:
                    omitted_matter.append({
                        'index': i, 'label': original['label'], 'path': original['path'],
                        'role': original['role'], 'matter_kind': original['_matter_kind'],
                        'reason': '已跳过',
                    })
                continue
            page = copy.deepcopy(original)
            page.pop('_matter_kind', None)
            page.pop('_matter_skel', None)
            page.pop('_default_matter_mode', None)
            page.update(role=role, index=i)
            if role in {'chapter', 'volume'}:
                skeleton(page, self.warnings)
                page.pop('title')
                page.pop('label', None)
                page['body'] = ET.tostring(page['body'], encoding='unicode')
                sig = (
                    role,
                    tuple(sorted(page['html'].items())),
                    tuple((s.get('path'), s.get('css'), s.get('media')) for s in page['sheets']),
                    tuple(sorted(page.get('first', {}).items())),
                    tuple(sorted(page.get('normal', {}).items())),
                    tuple(sorted(page.get('initial', {}).items())),
                    page['body'],
                )
                if sig in seen_templates:
                    continue
                seen_templates.add(sig)
            elif role in {'front', 'back'}:
                kind = classify_matter_kind(original['body'], original['path'], original['title'], original['label'], role)
                skel = matter_skeleton(original, self._page_css_text(original))
                raw_mode = modes_in.get(str(i), modes_in.get(i))
                if raw_mode is None:
                    mode = 'omit' if (kind == 'reader_guide' or not skel['replaceable']) else 'replace'
                else:
                    if raw_mode not in MATTER_MODES:
                        raise BookError('无效的附页处理方式。')
                    mode = raw_mode
                if mode == 'omit':
                    reason = ('已跳过（阅读器设置说明，目标书无对应内容）' if kind == 'reader_guide'
                              else ('已跳过（' + skel['reason'] + '）' if not skel['replaceable'] else '已跳过（用户选择跳过）'))
                    omitted_matter.append({
                        'index': i, 'label': original['label'], 'path': original['path'],
                        'role': role, 'matter_kind': kind, 'reason': reason,
                    })
                    continue
                if mode == 'replace' and not skel['replaceable']:
                    raise BookError('页面「' + original['label'][:40] + '」结构特殊，仅支持保留源本原文或跳过：' + skel['reason'])
                page['matter_kind'] = kind
                page['matter_mode'] = mode
                if mode == 'replace':
                    page['matter_skel'] = skel
                page['body'] = ET.tostring(page['body'], encoding='unicode')
            else:
                page['body'] = ET.tostring(page['body'], encoding='unicode')
            pages.append(page)
        nav = None
        if self.nav:
            nav = copy.deepcopy(self.nav)
            navigation_layout(nav, self.warnings)
            nav['body'] = ET.tostring(nav['body'], encoding='unicode')
        self.layout = dict(pages=pages, omitted_matter=omitted_matter, nav=nav, direction=self.direction)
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
    first_pos = order.index(first) if first is not None else len(order)
    last_pos = order.index(paragraphs[-1]) if paragraphs else first_pos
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
    if divider is None and len(paragraphs) >= 2:
        # Also detect image-only scene break blocks sitting between body paragraphs.
        divider = next((
            el for el in order[first_pos + 1:last_pos]
            if local(el.tag) in {'div', 'p'} and el not in paragraphs
            and not text_of(el).strip() and (elements(el, 'img') or elements(el, 'svg'))
            and parents[el] in {body, parents[first]}
        ), None)
    if divider is not None:
        divider.set(SLOT, 'divider')
    keep = {body}
    for el in (heading, first, divider):
        while el is not None:
            keep.add(el)
            el = parents.get(el)
    if heading is not None:
        seq_child = next((child for child in heading if local(child.tag) in {'span', 'strong', 'em'}
                          and (child.text or '').strip()), None)
        tail_after_seq = ''
        if seq_child is not None:
            idx = list(heading).index(seq_child)
            tail_after_seq = (seq_child.tail or '') + ''.join(
                (c.text or '') + (c.tail or '') for c in list(heading)[idx + 1:]
            )
        if seq_child is not None and tail_after_seq.strip():
            br = next((c for c in list(heading)[list(heading).index(seq_child) + 1:] if local(c.tag) == 'br'), None)
            for child in heading.iter():
                child.text = child.tail = None
                for attr in ('title', 'aria-label', 'alt'):
                    child.attrib.pop(attr, None)
            heading.attrib.pop('title', None)
            for c in list(heading):
                if c is not seq_child and c is not br:
                    heading.remove(c)
            seq_child.set(SLOT, 'seq')
            if br is not None:
                br.set(SLOT, 'sep')
            heading.set('data-studio-heading', '1')
        else:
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

    divider_srcs = {el.get('src', '') for el in elements(divider, 'img')} if divider is not None else set()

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
            has_graphic = bool(elements(el, 'img') or elements(el, 'svg'))
            before_prose = order.index(el) < first_pos
            if not text_of(el).strip() and has_graphic and (
                    ORNAMENT.search(hint) or (local(parent.tag) == 'header') or before_prose):
                continue
            if any(local(c.tag) in {'img', 'svg'} for c in el.iter()):
                el_srcs = {c.get('src', '') for c in elements(el, 'img')}
                if not (divider_srcs and el_srcs and el_srcs <= divider_srcs):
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


def strip_legacy_font_urls(css):
    """Drop reader-local legacy font URLs (res:, file:) inside @font-face blocks."""
    def clean_block(match):
        block = match.group(0)
        return re.sub(
            r'''(?:,\s*)?url\(\s*["']?(?:res:|res%3a|file:)[^)]*\)\s*(?:,\s*)?''',
            lambda m: ', ' if m.group(0).lstrip().startswith(',') and m.group(0).rstrip().endswith(',') else '',
            block,
            flags=re.I,
        )
    css = re.sub(r'@font-face\s*\{[^}]*\}', clean_block, css, flags=re.I | re.S)
    return re.sub(r'(?i)(src\s*:\s*)[,\s]+', r'\1', css)


def safe_css(css):
    """Allow local styles, rejecting CSS that can evade URL rewriting or inject prose."""
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    css = strip_legacy_font_urls(css)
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
        self.css_warnings = set()
        self.import_count = 0
        self.expanded_bytes = 0
        self.matter_assignments = {}
        self.matter_report = []
        groups = {'chapter': [], 'volume': []}
        raw_aux = []
        for page in layout['pages']:
            role = page['role']
            if role in groups:
                groups[role].append(page)
                continue
            if role == 'cover' and renderer.state['cover']['kind'] != 'template' and self.catalog.get('cover'):
                continue
            key = 'page-' + str(int(page['index']))
            raw_aux.append((key, page))
        if not groups['chapter']:
            raise BookError('完整母版缺少章页版型。')

        self._resolve_matter(raw_aux, layout.get('omitted_matter', []))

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

    def _default_target_matter(self):
        meta = self.r.state.get('metadata', {})
        desc = str(meta.get('description') or '').strip()
        intro = None
        if desc:
            intro = {
                'title': '内容简介',
                'blocks': [ET.tostring(x('p', text=line.strip()), encoding='unicode')
                           for line in desc.splitlines() if line.strip()],
            }
        return {
            'book_info': {
                'has_info_page': False,
                'title': str(meta.get('title') or '未命名').strip(),
                'author': str(meta.get('author') or '').strip() or '未知',
                'source_url': safe_external_url(meta.get('source_url', '')),
                'chapter_count': self.r.chapter_count,
                'status': completion_status_label(meta.get('status', '')),
                'extra_notes': [],
            },
            'intro': intro,
            'preface': None,
            'afterword': None,
        }

    def _resolve_matter(self, raw_aux, omitted_matter):
        target_matter = self.r.state.get('target_matter') or self._default_target_matter()
        book_info = target_matter.get('book_info')
        intro = target_matter.get('intro')
        preface = target_matter.get('preface')
        afterword = target_matter.get('afterword')

        replace_front = [(k, p) for k, p in raw_aux if p['role'] == 'front' and p.get('matter_mode', 'keep_source') == 'replace']
        replace_back = [(k, p) for k, p in raw_aux if p['role'] == 'back' and p.get('matter_mode', 'keep_source') == 'replace']
        assigned = {}

        if book_info:
            slot = next(((k, p) for k, p in replace_front if p.get('matter_kind') == 'titlepage'), None)
            if slot is None and (book_info.get('has_info_page') or not (intro and intro.get('blocks'))):
                slot = next(((k, p) for k, p in replace_front if p.get('matter_kind') in {'intro', 'front_other'}), None)
            if slot is not None:
                assigned[slot[0]] = {
                    'slot': 'book_info',
                    'title': '书籍信息',
                    'book_info': book_info,
                    'intro': None,
                    'status_text': '已保留源本样式，替换为正文书书籍信息（5 项）',
                }

        if intro and intro.get('blocks'):
            slot = next(((k, p) for k, p in replace_front if k not in assigned and p.get('matter_kind') == 'intro'), None)
            if slot is not None:
                assigned[slot[0]] = {
                    'slot': 'intro',
                    'title': intro.get('title') or '内容简介',
                    'blocks': intro['blocks'],
                    'status_text': '已保留源本样式，替换为正文书内容简介',
                }
            else:
                info_key = next((k for k, a in assigned.items() if a['slot'] == 'book_info'), None)
                if info_key is not None:
                    assigned[info_key]['intro'] = intro
                    assigned[info_key]['status_text'] = '已保留源本样式，替换为正文书书籍信息与简介'
                else:
                    fallback = next(((k, p) for k, p in replace_front if k not in assigned), None)
                    if fallback is not None:
                        assigned[fallback[0]] = {
                            'slot': 'intro',
                            'title': intro.get('title') or '内容简介',
                            'blocks': intro['blocks'],
                            'status_text': '已保留源本样式，替换为正文书内容简介',
                        }

        if preface and preface.get('blocks'):
            slot = next(((k, p) for k, p in replace_front
                         if k not in assigned and p.get('matter_kind') in {'preface', 'front_other'}), None)
            if slot is None:
                slot = next(((k, p) for k, p in replace_front if k not in assigned), None)
            if slot is not None:
                assigned[slot[0]] = {
                    'slot': 'preface',
                    'title': preface.get('title') or '前言',
                    'blocks': preface['blocks'],
                    'status_text': '已保留源本样式，替换为正文书「' + (preface.get('title') or '前言') + '」',
                }

        if afterword and afterword.get('blocks'):
            slot = next(((k, p) for k, p in replace_back if k not in assigned), None)
            if slot is not None:
                assigned[slot[0]] = {
                    'slot': 'afterword',
                    'title': afterword.get('title') or '后记',
                    'blocks': afterword['blocks'],
                    'status_text': '已保留源本样式，替换为正文书「' + (afterword.get('title') or '后记') + '」',
                }

        report = []
        for key, page in raw_aux:
            role = page['role']
            if role == 'cover':
                self.aux[key] = page
                self.front.append(key)
                self.r.doc_map[self.sid, page['path']] = key + '.xhtml'
                continue
            mode = page.get('matter_mode', 'keep_source')
            kind = page.get('matter_kind', 'front_other' if role == 'front' else 'back_other')
            if mode == 'keep_source':
                self.aux[key] = page
                (self.back if role == 'back' else self.front).append(key)
                self.r.doc_map[self.sid, page['path']] = key + '.xhtml'
                report.append({
                    'index': page['index'], 'id': key, 'label': page.get('label') or page.get('title') or key,
                    'path': page['path'], 'role': role, 'action': 'kept',
                    'status_text': '已保留源本原文字与样式',
                })
            elif key in assigned:
                info = assigned[key]
                self.aux[key] = page
                (self.back if role == 'back' else self.front).append(key)
                self.matter_assignments[key] = info
                self.r.doc_map[self.sid, page['path']] = key + '.xhtml'
                report.append({
                    'index': page['index'], 'id': key, 'label': page.get('label') or page.get('title') or key,
                    'display_title': info['title'], 'path': page['path'], 'role': role, 'action': 'replaced',
                    'status_text': info['status_text'],
                })
            else:
                reason = {
                    'intro': '已跳过（目标书无内容简介）',
                    'preface': '已跳过（目标书无对应前言或说明）',
                    'afterword': '已跳过（目标书无后记 / 完本感言）',
                    'reader_guide': '已跳过（阅读器设置说明，目标书无对应内容）',
                }.get(kind, '已跳过（目标书无对应附页内容）')
                report.append({
                    'index': page['index'], 'id': None, 'label': page.get('label') or page.get('title') or key,
                    'path': page['path'], 'role': role, 'action': 'omitted',
                    'status_text': reason,
                })

        for item in omitted_matter:
            report.append({
                'index': item['index'], 'id': None, 'label': item['label'],
                'path': item['path'], 'role': item['role'], 'action': 'omitted',
                'status_text': item['reason'],
            })
        self.matter_report = sorted(report, key=lambda r: r['index'])

    def prepare(self, page, preview):
        body = clean(parse_xml(page['body']))
        if local(body.tag) != 'body':
            raise BookError('母版页面结构无效。')
        self.r.rewrite(body, self.sid, page['path'], preview)
        return body

    def inline(self, el, page, preview):
        if 'style' in el.attrib:
            el.set('style', self.r.css(el.get('style'), self.sid, page['path'], preview))

    def document(self, title, page, body, preview, node=None, extra_css=''):
        key = (tuple((item.get('path'), item.get('css'), item.get('media')) for item in page['sheets']), preview)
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
        if extra_css:
            css += '\n' + extra_css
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
                if 'seq' in slots:
                    seq_el = slots['seq']
                    sep_el = slots.get('sep')
                    plain_title = text_of(title)
                    matched = CHAPTER_SEQ.match(plain_title) if not list(title) else None
                    if matched:
                        seq_el.text = matched.group(1)
                        if sep_el is not None:
                            sep_el.tail = matched.group(2) + matched.group(3)
                        else:
                            seq_el.tail = matched.group(2) + matched.group(3)
                    else:
                        if sep_el is not None and sep_el in list(heading):
                            heading.remove(sep_el)
                        if seq_el in list(heading):
                            heading.remove(seq_el)
                        heading.text = title.text
                        for ch in list(title):
                            heading.append(ch)
                else:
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
        assignment = self.matter_assignments.get(key)
        if not assignment:
            body = self.prepare(page, preview)
            return self.document(page['title'], page, body, preview)
        skel = page['matter_skel']
        body = clean(parse_xml(skel['skeleton']))
        if local(body.tag) != 'body':
            raise BookError('母版附页结构无效。')
        self.r.rewrite(body, self.sid, page['path'], preview)
        parents = {child: parent for parent in body.iter() for child in parent}
        slots = {el.attrib.pop(SLOT): el for el in body.iter() if SLOT in el.attrib}
        title_slot = slots.get('matter_title')
        flow = slots['matter_flow']
        primary_attrs = skel.get('primary_attrs', {})
        secondary_attrs = skel.get('secondary_attrs') or primary_attrs
        divider_spec = skel.get('divider')

        if title_slot is not None:
            title_slot.text = assignment['title']

        generated = []
        if title_slot is None:
            heading_p = x('p', text=assignment['title'])
            style_attrs(heading_p, skel.get('heading_attrs') or primary_attrs)
            if not skel.get('heading_attrs'):
                heading_p.set('style', (heading_p.get('style', '') + '; font-weight: bold; text-align: center; text-indent: 0;').lstrip('; '))
            self.inline(heading_p, page, preview)
            generated.append(heading_p)

        def styled_p(text='', attrs=None):
            p = x('p', text=text)
            style_attrs(p, attrs or primary_attrs)
            self.inline(p, page, preview)
            return p

        if assignment['slot'] == 'book_info':
            bi = assignment['book_info']
            rows = [
                ('原文标题：', bi['title'], ''),
                ('原文作者：', bi['author'], ''),
                ('原文链接：', None, safe_external_url(bi.get('source_url', ''))),
                ('总计章节：', f"总计 {bi['chapter_count']} 章", ''),
                ('是否完结：', bi['status'], ''),
            ]
            for label, val, url in rows:
                p = styled_p('', primary_attrs)
                p.text = label
                if url:
                    a_attrs = {'href': url, 'data-studio-link': '1'}
                    if preview:
                        a_attrs['target'] = '_blank'
                        a_attrs['rel'] = 'noopener noreferrer'
                    ET.SubElement(p, '{' + XHTML + '}a', a_attrs).text = url
                elif val is None:
                    p.text = label + '未提供'
                else:
                    p.text = label + val
                generated.append(p)

            secondary_blocks = []
            if assignment.get('intro') and assignment['intro'].get('blocks'):
                intro_title = styled_p(assignment['intro'].get('title') or '内容简介', secondary_attrs)
                secondary_blocks.append(intro_title)
                for raw_block in assignment['intro']['blocks']:
                    blk = parse_xml(raw_block)
                    style_attrs(blk, secondary_attrs)
                    self.inline(blk, page, preview)
                    for a in elements(blk, 'a'):
                        safe_href = safe_external_url(a.get('href', ''))
                        if safe_href:
                            a.set('href', safe_href)
                            a.set('data-studio-link', '1')
                            if preview:
                                a.set('target', '_blank')
                                a.set('rel', 'noopener noreferrer')
                        else:
                            a.attrib.pop('href', None)
                    secondary_blocks.append(blk)
            elif bi.get('extra_notes'):
                for note_line in bi['extra_notes']:
                    secondary_blocks.append(styled_p(note_line, secondary_attrs))

            if secondary_blocks:
                if divider_spec:
                    div_el = x(divider_spec['tag'])
                    style_attrs(div_el, divider_spec.get('attrs', {}))
                    self.inline(div_el, page, preview)
                    generated.append(div_el)
                generated.extend(secondary_blocks)
        else:
            for raw_block in assignment.get('blocks', []):
                blk = parse_xml(raw_block)
                style_attrs(blk, primary_attrs)
                self.inline(blk, page, preview)
                for a in elements(blk, 'a'):
                    safe_href = safe_external_url(a.get('href', ''))
                    if safe_href:
                        a.set('href', safe_href)
                        a.set('data-studio-link', '1')
                        if preview:
                            a.set('target', '_blank')
                            a.set('rel', 'noopener noreferrer')
                    else:
                        a.attrib.pop('href', None)
                generated.append(blk)

        replace(parents[flow], flow, generated)
        link_color = '#ffd97d' if skel.get('link_tone') == 'dark' else '#1d4ed8'
        extra_css = (
            f'a[data-studio-link], a[data-studio-link]:visited {{ color: {link_color}; '
            f'text-decoration: underline; text-underline-offset: 3px; overflow-wrap: anywhere; word-break: break-word; }}\n'
            f'p {{ overflow-wrap: anywhere; }}'
        )
        return self.document(assignment['title'], page, body, preview, extra_css=extra_css)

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
