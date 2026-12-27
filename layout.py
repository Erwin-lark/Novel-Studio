"""Portable typography. Compile simple EPUB rules into anonymous semantic roles."""
import hashlib
import re
import struct
import zlib

from books import BookError, atomic_json, resolve, safe_path, uid


# Values are reconstructed from a small vocabulary. Never copy selectors, at-rules,
# strings, generated content, CSS variables, arbitrary URLs or embedded fonts.
ENUMS = {
    'font-family': {'serif', 'sans-serif', 'monospace', 'cursive'},
    'font-style': {'italic', 'normal', 'oblique'},
    'font-weight': {'normal', 'bold', 'bolder', 'lighter'} | {str(i * 100) for i in range(1, 10)},
    'text-align': {'left', 'right', 'center', 'start', 'end', 'justify'},
    'background-position': {'center', 'center bottom', 'center top', 'top', 'bottom'},
    'background-repeat': {'no-repeat', 'repeat-x'},
}
LENGTH = re.compile(r'(\d{1,3}(?:\.\d{1,4})?|\.\d{1,4})(em|rem|px|pt|%)?')
SPACE = {'margin', 'padding'} | {a + '-' + b for a in ('margin', 'padding') for b in ('left', 'right', 'top', 'bottom')}
COLOR = re.compile(r'#[0-9a-f]{3}(?:[0-9a-f]{3})?|black|navy|gray|maroon|teal|silver|brown|purple|red|blue|green')


def allowed(key, value, role):
    if key in ENUMS:
        if key == 'font-family':
            value = value.split(',')[-1].strip()
        return value if value in ENUMS[key] else None
    if key == 'color' and COLOR.fullmatch(value):
        if value.startswith('#'):
            code = value[1:] if len(value) == 7 else ''.join(c * 2 for c in value[1:])
            rgb = bytes.fromhex(code)
            linear = [(v / 255 / 12.92 if v <= 10 else ((v / 255 + .055) / 1.055) ** 2.4) for v in rgb]
            luminance = sum(v * w for v, w in zip(linear, (.2126, .7152, .0722)))
            if 1.05 / (.05 + luminance) < 4.5:
                return None
        return None if value in {'silver', 'gray', 'red'} else value
    if key in {'border', 'border-bottom', 'border-top'} and re.fullmatch(
            r'(?:[1-8]px|\.\d{1,2}em) (?:solid|dashed|dotted|double)(?: (?:' + COLOR.pattern + '))?', value):
        return value
    if key not in SPACE | {'font-size', 'line-height', 'text-indent', 'letter-spacing'} and not (
            role == 'divider' and key in {'width', 'height'}):
        return None
    parts = value.split()
    if not 1 <= len(parts) <= (4 if key in {'margin', 'padding'} else 1):
        return None
    for part in parts:
        if part == 'auto' and key.startswith('margin'):
            continue
        match = LENGTH.fullmatch(part)
        if not match:
            return None
        number, unit = float(match[1]), match[2]
        if not unit and number and key != 'line-height':
            return None
        em = number / {'px': 16, 'pt': 12, '%': 100}.get(unit, 1)
        minimum, maximum = {'font-size': (.7, 4), 'line-height': (1, 4), 'letter-spacing': (0, .6)}.get(key, (0, 10))
        if not minimum <= em <= maximum:
            return None
    return value


def ornament(data):
    """Only small, non-interlaced RGB(A) PNGs. Decode and re-pack without metadata."""
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) > 262144:
        return None
    at, header, pixels = 8, None, bytearray()
    while at + 12 <= len(data):
        size, kind = struct.unpack_from('>I4s', data, at)
        chunk = data[at+8:at+8+size]
        at += size + 12
        if at > len(data) or data[at-4:at] != struct.pack('>I', zlib.crc32(kind + chunk)):
            return None
        if kind == b'IHDR' and size == 13:
            header = chunk
        elif kind == b'IDAT':
            pixels.extend(chunk)
        elif kind == b'IEND':
            break
    if not header or header[8:] not in {b'\x08\x02\0\0\0', b'\x08\x06\0\0\0'}:
        return None
    w, h = struct.unpack('>II', header[:8])
    if not 0 < w <= 512 or not 0 < h <= 96:
        return None
    size = h * (1 + w * (4 if header[9] == 6 else 3))
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(pixels, size + 1)
        if len(raw) != size or not decoder.eof:
            return None
    except zlib.error:
        return None

    def encode(tag, body):
        return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))
    return data[:8] + encode(b'IHDR', header) + encode(b'IDAT', zlib.compress(raw)) + encode(b'IEND', b'')


def matches(selector, ancestry):
    # Limit selectors to tag/classes and descendant combinators, including wrappers.
    tokens = selector.strip().split()
    if not tokens or len(tokens) > len(ancestry):
        return False
    index = len(ancestry) - 1
    for offset, token in enumerate(reversed(tokens)):
        tag, *classes = token.split('.')
        while index >= 0:
            actual, names = ancestry[index]
            index -= 1
            if tag in {'', '*', actual} and set(classes) <= set(names.split()):
                break
            if offset == 0:
                return False
        else:
            return False
    return True


def extract(directory, source, sample_id, decorations=False):
    """Build one stylesheet for the entire batch, independent of chapter count."""
    sample = next((s for s in source['samples'] if s['id'] == sample_id), None)
    if not sample:
        raise BookError('请重新选择母版样式。')
    volume = next((s for s in source['samples'] if re.match(r'^(第.{1,12}[卷部篇]|[卷部]|volume\b)', s['label'], re.I)), sample)
    assets = directory / 'sources' / source['id'] / 'assets'
    resources, cache = {}, {}
    cover = source.get('cover')
    if decorations and source['resources'].get(cover) == 'image/png':
        path = assets / safe_path(cover)
        if path.stat().st_size <= 262144:
            cache[cover] = ornament(path.read_bytes())

    def declaration(role, base, key, raw):
        if key in {'background-image', 'background'} and decorations and role in {'heading', 'divider', 'volume'}:
            match = re.fullmatch(r'''url\(\s*["']?([^"'()]+?)["']?\s*\)(?:\s+(?:no-repeat|center|bottom|top))*''', raw, re.I)
            if not match:
                return None
            path, _ = resolve(base, match[1])
            if not path or path == source.get('cover') or source['resources'].get(path) != 'image/png':
                return None
            if path not in cache and len(cache) < 12:
                file = assets / safe_path(path)
                cache[path] = ornament(file.read_bytes()) if file.stat().st_size <= 262144 else None
            if cache.get(path) and cache[path] != cache.get(cover):
                name = role + '.png'
                resources[name] = cache[path]
                return 'url("%s") no-repeat center bottom' % name if key == 'background' else 'url("%s")' % name
            return None
        return allowed(key, raw.lower(), role)

    def rules(s):
        seen = set()

        def load(sheet, css=None):
            if css is None:
                if sheet in seen or source['resources'].get(sheet) != 'text/css':
                    return
                seen.add(sheet)
                file = assets / safe_path(sheet)
                if len(seen) > 40 or file.stat().st_size > 1024 * 1024:
                    raise BookError('母版样式表过大，请先简化样式。')
                css = file.read_text('utf-8-sig', errors='replace')
            if len(css) > 1024 * 1024:
                raise BookError('母版内嵌样式过大，请先简化样式。')
            css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
            for ref in re.findall(r'''@import\s+(?:url\(\s*)?["']?([^\s"'();]+)["']?\s*\)?\s*;''', css, re.I):
                path, _ = resolve(sheet, ref)
                if path:
                    yield from load(path)
            yield sheet, re.sub(r'@(?:charset|import)[^;]*;', '', css, flags=re.I)

        for sheet in s['css']:
            yield from load(sheet)
        yield from load(s['path'], s.get('inline_css', ''))

    def compile_role(s, role, tag, classes):
        tree = [('body', s['body_class'])]
        if role != 'body':
            tree.extend((item['tag'], item['class']) for item in s.get('wrappers', []))
            tree.append((tag, classes))
        values = {}

        def apply(base, attrs, weight):
            for pair in attrs.split(';'):
                key, _, raw = pair.partition(':')
                key = key.strip().lower()
                raw = raw.strip()
                important = raw.lower().endswith('!important')
                priority = (important, weight)
                if len(raw) > 512 or (key in values and values[key][0] > priority):
                    continue
                value = declaration(role, base, key, raw[:-10].strip() if important else raw)
                if value:
                    values.pop(key, None)
                    values[key] = (priority, value)
        for base, sheet in rules(s):
            for block in sheet.split('}'):
                selectors, _, props = block.rpartition('{')
                for selector in selectors.split(','):
                    if matches(selector, tree):
                        apply(base, props, selector.count('.') * 100 + len(selector.split()))
        apply(s['path'], s.get('inline', {}).get('heading' if role == 'volume' else role, ''), 10000)
        return ' '.join('%s: %s;' % (key, item[1]) for key, item in values.items())

    roles = [('body', sample, 'body', '', ''),
             ('body p', sample, 'paragraph', 'p', sample['p_class']),
             ('body .studio-title', sample, 'heading', sample['heading_tag'], sample['heading_class'] + ' studio-title'),
             ('body .studio-title.studio-group', volume, 'volume', volume['heading_tag'], volume['heading_class'] + ' studio-title studio-group'),
             ('body hr, body .studio-divider', sample, 'divider', sample.get('divider_tag', 'hr'), sample.get('divider_class', '') + ' studio-divider')]
    css = '\n'.join('%s { %s }' % (selector, compile_role(*args)) for selector, *args in roles)
    return css, {name: raw for name, raw in resources.items() if '"' + name + '"' in css}


def install(directory, css, resources):
    sid, sample = uid('b'), uid('s')
    root = directory / 'sources' / sid
    for path, data in resources.items():
        (root / 'assets').mkdir(parents=True, exist_ok=True)
        (root / 'assets' / path).write_bytes(data)
    atomic_json(root / 'source.json', {
        'id': sid, 'filename': '迁移版式', 'title': '迁移版式', 'author': '', 'format': 'epub',
        'file_hash': hashlib.sha256(css.encode()).hexdigest(), 'cover': None, 'warnings': [],
        'resources': {key: 'image/png' for key in resources}, 'segments': {}, 'default_sample': sample,
        'samples': [{'id': sample, 'label': '卷章与正文', 'path': 'layout.css', 'css': [], 'inline_css': css,
                     'semantic': True, 'heading_tag': 'h2', 'p_class': '', 'heading_class': '', 'body_class': ''}]})
    return {'source_id': sid, 'sample_id': sample, 'include_content': False}
