"""Edit immutable XHTML by writing new pieces referenced by a specific revision."""
import hashlib
import re
from xml.etree import ElementTree as ET

from books import (BookError, has_content, local, node, parse_xml, partition_body,
                   text_of, txt_heading, uid, walk, x)


# Only isolated, short site notices can be proposed for automatic deletion.
NOTICE = re.compile(
    r"(?:[【\[]?(?:本站(?:网址|地址|域名)|请记住本站(?:网址|域名)?|本书首发于|采集自|来源网站|站点广告|广告|水印)"
    r"[：: ]*\s*(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,12}(?:/[\w./%-]*)?[】\]]?[！!。]?"
    r"|(?:请收藏本站|请记住本站网址|请支持正版阅读|手机用户请访问本站)[！!。]?)", re.I)


def blocks(body):
    for el in body.iter():
        if local(el.tag) in {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre'}:
            yield el


def read_piece(renderer, cid):
    sid, meta = renderer.segments[cid]
    path = renderer.directory / 'sources' / sid / 'segments' / (cid + '.xhtml')
    return parse_xml(path.read_bytes())


def rows(renderer, entry):
    result = []
    for cid in entry['segments']:
        body = read_piece(renderer, cid)
        for index, el in enumerate(blocks(body)):
            value = text_of(el)
            simple = len(el) == 0
            result.append(dict(cid=cid, index=index, text=value, editable=simple,
                               heading=local(el.tag).startswith('h'),
                               detected=bool(txt_heading(value.strip())),
                               noise=bool(simple and local(el.tag) == 'p' and len(value) <= 160
                                          and NOTICE.fullmatch(value.strip()))))
    return result


def plain_text(body):
    # Include free text outside paragraphs, ruby, footnotes and link labels too.
    for el in blocks(body):
        el.tail = '\n' + (el.tail or '')
    return text_of(body).strip()


def store_pieces(renderer, state, entry, cid, bodies):
    sid, old = renderer.segments[cid]
    origin = old.get('origin', cid)
    parts = state.setdefault('pieces', {}).setdefault(origin, [old])
    position = next(i for i, part in enumerate(parts) if part['id'] == cid)
    replacements = []
    for body in bodies:
        data = ET.tostring(body, encoding='utf-8')
        key = uid('c')
        target = renderer.directory / 'sources' / sid / 'segments' / (key + '.xhtml')
        target.write_bytes(data)
        text = text_of(body)
        packed = re.sub(r'\s', '', text)
        replacements.append(dict(old, id=key, origin=origin, chars=len(packed), preview=text[:100],
                                 hash=hashlib.sha256(packed.encode()).hexdigest(),
                                 images=sum(local(e.tag) in ('img', 'image') for e in body.iter()),
                                 anchors=[e.get('id') for e in body.iter() if e.get('id')]))
    parts[position:position + 1] = replacements
    at = entry['segments'].index(cid)
    ids = [p['id'] for p in replacements]
    entry['segments'][at:at + 1] = ids
    for item, _ in walk(state['tree']):
        if item.get('alias') == cid:
            item['alias'] = ids[0]
    return ids


def edit_blocks(renderer, state, entry, edits, *, noise=False):
    current = rows(renderer, entry)
    if not isinstance(edits, list) or not edits or len(edits) > 10000:
        raise BookError('请选择需修改的段落。')
    grouped, seen = {}, set()
    for edit in edits:
        line = edit['line']
        if type(line) != int or not 0 <= line < len(current) or line in seen:
            raise BookError('段落位置无效。')
        seen.add(line)
        row = current[line]
        if not row['editable']:
            raise BookError('段落含有链接、插图或格式标记，请保留原文。')
        if noise:
            if not row['noise'] or edit['original'] != row['text']:
                raise BookError('该段不是可确认的站点提示或原文已变化。')
            value = ''
        else:
            value = edit['text']
            if not isinstance(value, str) or re.search(r'[\x00-\x08\x0b-\x1f]', value):
                raise BookError('段落含无效字符。')
        grouped.setdefault(row['cid'], []).append((row['index'], value))
    for cid, changes in grouped.items():
        body = read_piece(renderer, cid)
        elements = list(blocks(body))
        parents = {child: parent for parent in body.iter() for child in parent}
        for index, value in changes:
            el = elements[index]
            first, *more = value.split('\n')
            el.text = first
            last, parent = el, parents[el]
            for line in more:
                sibling = x('p', text=line)
                sibling.tail, last.tail = last.tail, None
                parent.insert(list(parent).index(last) + 1, sibling)
                last = sibling
        store_pieces(renderer, state, entry, cid, [body])


def split(renderer, state, siblings, index, line, offset=0):
    entry = siblings[index]
    values = rows(renderer, entry)
    if type(line) != int or not 0 <= line < len(values) or entry['children']:
        raise BookError('请选择末级章节中的分章位置。')
    row = values[line]
    if type(offset) != int or not 0 <= offset < len(row['text']) or (offset and not row['editable']):
        raise BookError('请在普通段落内或完整段落前拆分。')
    cid = row['cid']
    at = entry['segments'].index(cid)
    body = read_piece(renderer, cid)
    original = text_of(body)
    el = list(blocks(body))[row['index']]
    if offset:
        parent = next(p for p in body.iter() if el in p)
        suffix = x('p', text=el.text[offset:])
        el.text, suffix.tail, el.tail = el.text[:offset], el.tail, None
        parent.insert(list(parent).index(el) + 1, suffix)
        el = suffix
    (_, before), (_, after) = partition_body(body, {id(el): 'boundary'})
    if text_of(before) + text_of(after) != original or not has_content(after):
        raise BookError('无法完整保留原文，请选择其他分章位置。')
    if has_content(before):
        store_pieces(renderer, state, entry, cid, [before, after])
        at += 1
    if at == 0:
        raise BookError('该处已是章节开头。')
    title = row['text'][offset:].strip()[:60]
    result = node(title, entry['source_id'], entry['segments'][at:])
    result['included'] = entry['included']
    if 'style' in entry:
        result['style'] = entry['style'].copy()
    entry['segments'] = entry['segments'][:at]
    siblings.insert(index + 1, result)
    return result['id']


def merge(siblings, index, following):
    left = siblings[index]
    right = siblings[index + 1] if index + 1 < len(siblings) else None
    if (not right or right['id'] != following or left['included'] != right['included']
            or left['source_id'] != right['source_id'] or right.get('body_title') is not None
            or any(n['children'] or not n['segments'] for n in (left, right))):
        raise BookError('只能合并同一来源、相同纳入状态的相邻末级章节，后一章不能含同步标题改动。')
    left['segments'].extend(right['segments'])
    siblings.pop(index + 1)


def volume(siblings, index, last_id, title):
    end = next((i for i, n in enumerate(siblings) if n['id'] == last_id), -1)
    if end < index:
        raise BookError('分卷需要按顺序选取同级目录。')
    group = node(title, children=siblings[index:end + 1])
    siblings[index:end + 1] = [group]
    return group['id']
