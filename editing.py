"""Edit immutable XHTML by writing new pieces referenced by a specific revision."""
import hashlib
import re
from collections import Counter
from xml.etree import ElementTree as ET

from books import ALIGNMENTS, MARKS, XHTML
from books import (BookError, has_content, is_info_node, local, node, parse_xml, partition_body,
                   text_of, txt_heading, uid, walk, x)
from novel_archiver import is_forum_edit


# Only isolated, short site notices can be proposed for automatic deletion.
NOTICE = re.compile(
    r"(?:[【\[]?(?:本站(?:网址|地址|域名)|请记住本站(?:网址|域名)?|本书首发于|采集自|来源网站|站点广告|广告|水印)"
    r"[：: ]*\s*(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,12}(?:/[\w./%-]*)?[】\]]?[！!。]?"
    r"|(?:请收藏本站|请记住本站网址|请支持正版阅读|手机用户请访问本站)[！!。]?)", re.I)


def blocks(body):
    for el in body.iter():
        if local(el.tag) in {'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre'}:
            yield el


# The editing view presents a single text field to all paragraph operations,
# including insertions. A non-XML key cannot come from the imported book and
# follows ElementTree's attribute copies when partition_body splits a piece.
_RUNS = object()


def read_piece(renderer, cid):
    sid, meta = renderer.segments[cid]
    path = renderer.directory / 'sources' / sid / 'segments' / (cid + '.xhtml')
    body = parse_xml(path.read_bytes())
    for el in blocks(body):
        runs = manual_runs(el)
        if runs:
            el.text = text_of(el)
            el.attrib[_RUNS] = (el.text, runs)
            del el[:]
    return body


def manual_runs(el):
    # Only spans created by this editor are safe to reconstruct. All other
    # inline markup (including anchors and IDs) stays protected.
    runs = []
    offset = len(el.text or '')
    for child in el:
        if (child.tag != '{' + XHTML + '}span' or len(child) or set(child.attrib) != {'data-ns-marks'}
                or not child.text or not set(child.get('data-ns-marks').split()) <= set(MARKS)):
            return None
        end = offset + len(child.text)
        runs.append([offset, end, child.get('data-ns-marks').split()])
        offset = end + len(child.tail or '')
    return runs


def write_runs(el, text, runs, offset=0):
    """Slice chapter edits at paragraph boundaries without duplicating spans."""
    el.attrib.pop(_RUNS, None)
    del el[:]
    el.text = None
    pos = 0
    for start, end, marks in runs:
        lo, hi = max(0, start - offset), min(len(text), end - offset)
        if lo >= hi:
            continue
        attrs = {'data-ns-marks': ' '.join(k for k in MARKS if k in marks)}
        if len(el) and pos == lo and el[-1].attrib == attrs:
            el[-1].text += text[lo:hi]
        else:
            if len(el):
                el[-1].tail = text[pos:lo]
            else:
                el.text = text[:lo]
            el.append(x('span', attrs, text[lo:hi]))
        pos = hi
    if len(el):
        el[-1].tail = text[pos:]
    else:
        el.text = text


def manual_style(el):
    style = {}
    if _RUNS in el.attrib:
        style['runs'] = el.attrib[_RUNS][1]
    if el.get('data-ns-align') in ALIGNMENTS:
        style['align'] = el.get('data-ns-align')
    return style


def rows(renderer, entry):
    if is_info_node(entry, renderer.segments):
        body = renderer.build_info_body(preview=False)
        return [
            dict(
                cid=entry['segments'][0] if entry['segments'] else '',
                index=index,
                text=text_of(el),
                editable=False,
                heading=local(el.tag).startswith('h'),
                detected=False,
                noise=False,
            )
            for index, el in enumerate(blocks(body))
        ]
    result = []
    trailing_edits = []
    for cid in entry['segments']:
        body = read_piece(renderer, cid)
        for index, el in enumerate(blocks(body)):
            value = text_of(el)
            simple = len(el) == 0
            paragraph = simple and local(el.tag) == 'p' and len(value) <= 160
            result.append(dict(cid=cid, index=index, text=value, editable=simple,
                               heading=local(el.tag).startswith('h'),
                               **manual_style(el),
                               detected=bool(txt_heading(value.strip())),
                               noise=bool(paragraph and NOTICE.fullmatch(value.strip()))))
            if paragraph and is_forum_edit(value):
                trailing_edits.append(result[-1])
            elif value.strip() or not simple:
                trailing_edits.clear()
    # An imported chapter may span several XHTML pieces.
    for row in trailing_edits:
        row['noise'] = True
    return result


def plain_text(body):
    # Include free text outside paragraphs, ruby, footnotes and link labels too.
    for el in blocks(body):
        el.tail = '\n' + (el.tail or '')
    return text_of(body).strip()


def runs_after_insertion(runs, at, size):
    before = [(lo, min(hi, at), marks) for lo, hi, marks in runs if lo < at]
    after = [(max(lo, at) + size, hi + size, marks) for lo, hi, marks in runs if hi > at]
    return before + after


def restore_runs(body):
    for el in blocks(body):
        if _RUNS not in el.attrib:
            continue
        original, runs = el.attrib[_RUNS]
        text = el.text or ''
        if text != original:
            # A plain insertion may append to an already formatted paragraph.
            # Shift the old intervals and leave the inserted text unstyled.
            at = next((i for i, (a, b) in enumerate(zip(original, text)) if a != b), len(original))
            size = len(text) - len(original)
            if size <= 0 or text[at + size:] != original[at:]:
                raise BookError('无法确认格式位置，请重新选择段落。')
            runs = runs_after_insertion(runs, at, size)
        write_runs(el, text, runs)


def store_pieces(renderer, state, entry, cid, bodies):
    sid, old = renderer.segments[cid]
    origin = old.get('origin', cid)
    parts = state.setdefault('pieces', {}).setdefault(origin, [old])
    position = next(i for i, part in enumerate(parts) if part['id'] == cid)
    replacements = []
    for body in bodies:
        restore_runs(body)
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


def changed_runs(row, start, end, mark, enabled):
    # Offsets are Unicode code points, as in split() and Agent selections.
    runs = row.get('runs', [])
    edges = {start, end}
    for lo, hi, _ in runs:
        edges.update((lo, hi))
    points = sorted(edges)
    i, result = 0, []
    for lo, hi in zip(points, points[1:]):
        while i < len(runs) and runs[i][1] <= lo:
            i += 1
        marks = set(runs[i][2]) if i < len(runs) and runs[i][0] <= lo else set()
        if start <= lo < end:
            if mark == 'clear':
                marks.clear()
            elif enabled:
                marks.add(mark)
            else:
                marks.discard(mark)
        if marks:
            result.append((lo, hi, marks))
    return result


def format_blocks(renderer, state, entry, op):
    current = rows(renderer, entry)
    first, last, start, end = (op.get(k) for k in ('first', 'last', 'start', 'end'))
    mark, value = op.get('mark'), op.get('value')
    if (not all(type(v) is int for v in (first, last, start, end)) or not 0 <= first <= last < len(current)
            or not 0 <= start < len(current[first]['text']) or not 0 < end <= len(current[last]['text'])
            or (first == last and start >= end)):
        raise BookError('选区已变化，请重新选择文字。')
    if mark == 'align':
        if value not in (*ALIGNMENTS, 'default'):
            raise BookError('段落对齐方式无效。')
    elif mark not in (*MARKS, 'clear') or type(value) is not bool:
        raise BookError('文字格式无效。')
    grouped = {}
    for line in range(first, last + 1):
        row = current[line]
        if not row['editable']:
            raise BookError('选区包含受保护的段落，请重新选择。')
        grouped.setdefault(row['cid'], []).append((line, row))
    for cid, changes in grouped.items():
        body = read_piece(renderer, cid)
        elements = list(blocks(body))
        for line, row in changes:
            el = elements[row['index']]
            if mark == 'align':
                if value == 'default':
                    el.attrib.pop('data-ns-align', None)
                else:
                    el.set('data-ns-align', value)
            else:
                lo = start if line == first else 0
                hi = end if line == last else len(row['text'])
                write_runs(el, row['text'], changed_runs(row, lo, hi, mark, value))
        store_pieces(renderer, state, entry, cid, [body])


def edited_runs(edit, row, text):
    if 'runs' not in row:
        return []
    runs = edit.get('runs')
    cursor = 0
    if not isinstance(runs, list):
        raise BookError('请重新打开书稿后编辑已排版的段落。')
    for run in runs:
        if not isinstance(run, list) or len(run) != 3:
            raise BookError('段落格式无效。')
        start, end, marks = run
        if (type(start) is not int or type(end) is not int or not cursor <= start < end <= len(text)
                or not isinstance(marks, list) or not marks or any(key not in MARKS for key in marks)):
            raise BookError('段落格式范围无效。')
        cursor = end
    return runs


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
        runs = [] if noise else edited_runs(edit, row, value)
        grouped.setdefault(row['cid'], []).append((row['index'], value, runs))
    for cid, changes in grouped.items():
        body = read_piece(renderer, cid)
        elements = list(blocks(body))
        parents = {child: parent for parent in body.iter() for child in parent}
        for index, value, runs in changes:
            el = elements[index]
            first, *more = value.split('\n')
            write_runs(el, first, runs)
            offset = len(first) + 1
            last, parent = el, parents[el]
            for line in more:
                sibling = x('p')
                if el.get('data-ns-align') in ALIGNMENTS:
                    sibling.set('data-ns-align', el.get('data-ns-align'))
                write_runs(sibling, line, runs, offset)
                offset += len(line) + 1
                sibling.tail, last.tail = last.tail, None
                parent.insert(list(parent).index(last) + 1, sibling)
                last = sibling
        store_pieces(renderer, state, entry, cid, [body])


def restoration_points(original, current, records):
    """Match each gap in the imported paragraphs, accounting for previous restorations."""
    expected = list(original)
    offset = 0
    restored_chars = Counter()
    anchors = {}
    for item in records:
        if item['after'] is None:
            continue
        # The generated chapter heading is block 0, followed by the retained paragraphs.
        index = item['after'] + offset
        if index >= len(expected) or (item['inline'] and index == 0):
            continue
        position = None
        if item['inline']:
            position = item.get('offset', len(original[item['after']])) + restored_chars[index]
            if position > len(expected[index]):
                continue
        if not item['restored']:
            anchors[item['id']] = (index, position)
        elif item['inline']:
            value = expected[index]
            expected[index] = value[:position] + item['text'] + value[position:]
            restored_chars[index] += len(item['text'])
        else:
            expected.insert(index + 1, item['text'])
            offset += 1
    if expected == current:
        return anchors

    # Never trust an old offset after edits. Both sides must still identify a unique gap.
    def gaps(lines):
        return list(zip(lines, [*lines[1:], None]))

    old, live = gaps(expected), gaps(current)
    unique = {}
    for index, pair in enumerate(live):
        unique[pair] = None if pair in unique else index
    counts = Counter(old)
    return {key: (unique[old[at]], position) for key, (at, position) in anchors.items()
            if counts[old[at]] == 1 and unique.get(old[at]) is not None}


def restore_text(renderer, state, entry, cid, changes):
    """Write one piece per batch. Insert in reverse so adjacent lines keep their source order."""
    body = read_piece(renderer, cid)
    elements = list(blocks(body))
    parents = {child: parent for parent in body.iter() for child in parent}
    for index, text, offset in reversed(changes):
        anchor = elements[index]
        if offset is not None:
            value = anchor.text or ''
            if (type(offset) != int or not 0 <= offset <= len(value) or len(anchor)
                    or local(anchor.tag) != 'p'):
                raise BookError('请选择普通正文段落内的插入位置。')
            anchor.text = value[:offset] + text + value[offset:]
            if _RUNS in anchor.attrib:
                # A repeated prefix makes the insertion point ambiguous after the edit.
                runs = runs_after_insertion(anchor.attrib[_RUNS][1], offset, len(text))
                anchor.attrib[_RUNS] = (anchor.text, runs)
            continue
        parent = parents[anchor]
        sample = next((el for el in parent if el.get('class') == 'body-text'), None)
        attrs = {k: sample.get(k) for k in ('class', 'style') if sample is not None and sample.get(k)}
        for line in text.splitlines():
            paragraph = x('p', attrs, line)
            paragraph.tail, anchor.tail = anchor.tail, None
            parent.insert(list(parent).index(anchor) + 1, paragraph)
            anchor = paragraph
    store_pieces(renderer, state, entry, cid, [body])


def split(renderer, state, siblings, index, line, offset=0):
    entry = siblings[index]
    if is_info_node(entry, renderer.segments):
        raise BookError('书籍信息扉页不支持分章。')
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
        suffix = x('p')
        if row.get('align'):
            suffix.set('data-ns-align', row['align'])
        write_runs(suffix, row['text'][offset:], row.get('runs', []), offset)
        write_runs(el, row['text'][:offset], row.get('runs', []))
        suffix.tail, el.tail = el.tail, None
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
    if is_info_node(left) or is_info_node(right):
        raise BookError('书籍信息扉页不能与正文章节合并。')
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
