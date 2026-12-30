"""EPUB Studio: loss-aware import, immutable content and template rendering.

Python 3.9+, standard library only. Source files are immutable.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import html
import html.entities
import io
import json
import mimetypes
import os
import posixpath
import re
import tempfile
import uuid
import zipfile
import zlib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

XHTML = "http://www.w3.org/1999/xhtml"
EPUB = "http://www.idpf.org/2007/ops"
XML = "http://www.w3.org/XML/1998/namespace"
ET.register_namespace("", XHTML)
ET.register_namespace("epub", EPUB)
ET.register_namespace("svg", "http://www.w3.org/2000/svg")
ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
MAX_ARCHIVE = 350 * 1024 * 1024
MAX_ENTRY = 40 * 1024 * 1024
TEXT_TYPES = {"application/xhtml+xml", "text/html"}
EXTRA_DC = {'subject', 'publisher', 'rights', 'contributor', 'source', 'relation', 'coverage', 'identifier', 'date'}
BLOCKED = {"script", "iframe", "object", "embed", "form", "input", "button", "link", "meta", "base", "style"}
BASE_CSS = """body { margin: 1.5em; line-height: 1.8; overflow-wrap: anywhere; }
p { text-indent: 2em; margin: .45em 0; } h1,h2,h3 { text-indent: 0; line-height: 1.5; }
img,svg { max-width: 100%; height: auto; } pre { white-space: pre-wrap; }
blockquote { margin: 1em 1.5em; } .studio-group { text-align:center; margin-top:20%; }
.studio-caption { text-indent:0; text-align:center; } table { max-width:100%; }
"""
NAV_CSS = """body { margin: 1.5em 6%; font-family: "Songti SC", "STSong", "Noto Serif CJK SC", serif; line-height: 1.85; color: #222; }
nav h1 { font-size: 1.4em; text-align: center; margin: 1.2em 0 1.4em; }
nav ol { list-style: none; padding-left: 1.2em; margin: 0.3em 0; }
nav > ol { padding-left: 0; }
nav li { margin: 0.4em 0; }
nav a { color: inherit; text-decoration: none; border-bottom: 1px solid #ddd; }
"""
TITLEPAGE_CSS = """body.studio-titlepage-body { margin: 0 8%; font-family: system-ui, "PingFang SC", "Noto Sans SC", serif; line-height: 1.75; }
.studio-titlepage { max-width: 680px; margin: 0 auto; padding: 1.5em 0 2em; }
body .studio-titlepage .book-title { margin: 0.6em 0 1.2em; text-align: center; font-size: 1.55em; line-height: 1.45; text-indent: 0 !important; }
.book-meta-card { margin: 1.2em 0 1.8em; padding: 1em 1.25em; border: 1px solid #e6e5e2; border-radius: 8px; background: #fafaf9; }
body .studio-titlepage .book-meta-item { margin: 0.5em 0 !important; text-indent: 0 !important; text-align: left !important; line-height: 1.7; overflow-wrap: anywhere; }
.book-meta-label { color: #6b6b66; font-weight: 600; }
.book-meta-value { color: #262623; }
.book-meta-muted { color: #8a8a85; }
.book-source a { color: #2563eb; text-decoration: underline; text-underline-offset: 3px; overflow-wrap: anywhere; }
body .studio-titlepage .book-intro-title { margin: 1.6em 0 0.7em; font-size: 1.15em; text-indent: 0 !important; text-align: left !important; }
body .studio-titlepage .book-intro-p { text-indent: 2em; margin: 0.55em 0; line-height: 1.8; }
"""
COMPLETION_STATUS_LABELS = {
    "completed": "已完结",
    "ongoing": "连载中",
    "unknown": "未知",
}


def safe_external_url(url):
    """Return a clean http(s) URL, or an empty string if unsafe/invalid."""
    if not isinstance(url, str):
        return ""
    cleaned = url.strip()
    if not cleaned or any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        return ""
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return ""
    return cleaned


def normalize_completion_status(value):
    """Normalize completion status to completed, ongoing, or unknown."""
    if not isinstance(value, str):
        return "unknown"
    cleaned = re.sub(r"\s+", "", value).lower()
    if cleaned in {"completed", "已完结", "完结", "全本", "全文完", "完本", "大结局", "完"}:
        return "completed"
    if cleaned in {"ongoing", "连载中", "连载", "未完", "待续", "未完待续", "更新中"}:
        return "ongoing"
    return "unknown"


def completion_status_label(status):
    return COMPLETION_STATUS_LABELS[normalize_completion_status(status)]


def is_info_node(entry, segments_map=None):
    """Return True when a tree node represents the book title/info frontmatter."""
    if not isinstance(entry, dict):
        return False
    if entry.get("role") == "info":
        return True
    if segments_map is not None:
        for cid in entry.get("segments", ()):
            item = segments_map.get(cid)
            meta = item[1] if isinstance(item, tuple) else item
            if isinstance(meta, dict) and (meta.get("is_info") or meta.get("path", "").endswith("book-info.xhtml")):
                return True
    return False


def is_titlepage_fragment(path, fragment):
    if posixpath.basename(path) == "book-info.xhtml":
        return True
    for el in fragment.iter():
        if "studio-titlepage" in el.get("class", "").split():
            return True
        if el.get("{" + EPUB + "}type") == "titlepage" and any(
            "book-meta-card" in child.get("class", "").split() for child in el.iter()
        ):
            return True
    return False


class BookError(ValueError):
    pass


def uid(prefix=""):
    return prefix + uuid.uuid4().hex[:16]


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def elements(root, tag):
    return [el for el in root.iter() if local(el.tag) == tag]


def text_of(el):
    return "".join(el.itertext()) if el is not None else ""


def x(tag, attrs=None, text=None):
    el = ET.Element("{" + XHTML + "}" + tag, attrs or {})
    el.text = text
    return el


def parse_xml(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    if b"<!ENTITY" in data.upper():
        raise BookError("文件含自定义 XML 实体，无法安全读取。请先用电子书编辑器重新保存。")
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        # A number of EPUB 2 producers use HTML named entities without a DTD.
        try:
            s = data.decode("utf-8-sig")
            s = re.sub(r"&([A-Za-z][A-Za-z0-9]+);", lambda m: "&#%d;" % html.entities.name2codepoint[m[1]]
                       if m[1] in html.entities.name2codepoint else m[0], s)
            return ET.fromstring(s)
        except (ET.ParseError, UnicodeError) as exc:
            raise BookError("EPUB 内的 XML/XHTML 无法解析：" + str(exc)) from exc


def safe_path(name):
    if not isinstance(name, str) or "\\" in name or "\x00" in name:
        raise BookError("无效的资源路径。")
    normalized = posixpath.normpath(name)
    if normalized.startswith("/") or normalized in (".", "..") or normalized.startswith("../"):
        raise BookError("资源路径越出了电子书目录。")
    return normalized


def resolve(base, ref):
    parsed = urlsplit(ref)
    if parsed.scheme or parsed.netloc:
        return None, parsed.fragment
    path = safe_path(posixpath.join(posixpath.dirname(base), unquote(parsed.path))) if parsed.path else base
    return path, unquote(parsed.fragment)


def checked_zip(data):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if len(z.infolist()) > 20000 or sum(i.file_size for i in z.infolist()) > MAX_ARCHIVE:
            raise BookError("压缩包解压后过大（上限 350 MB / 20000 项）。")
        seen = set()
        for info in z.infolist():
            path = safe_path(info.filename.rstrip("/"))
            if path in seen:
                raise BookError("压缩包中存在重复路径。")
            seen.add(path)
            if info.file_size > MAX_ENTRY or info.flag_bits & 1:
                raise BookError("文件条目过大或压缩包受到密码保护。")
        return z
    except zipfile.BadZipFile as exc:
        raise BookError("不是有效的 EPUB/项目压缩包。") from exc


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the last committed file readable until its private replacement is complete.
    handle = tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False)
    try:
        with handle:
            handle.write(json.dumps(value, ensure_ascii=False, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, path)
    except BaseException:
        Path(handle.name).unlink(missing_ok=True)
        raise


def node(title, source_id=None, segments=None, children=None):
    return {"id": uid("n"), "title": title or "未命名", "source_id": source_id,
            "segments": segments or [], "children": children or [], "included": True, "body_title": None}


def walk(nodes, active=True):
    for item in nodes:
        included = active and item.get("included", True)
        yield item, included
        yield from walk(item["children"], included)


def sanitize(root):
    for parent in list(root.iter()):
        for child in list(parent):
            if local(child.tag).lower() in BLOCKED:
                # Script/style contents are never book text. Keep following text.
                idx = list(parent).index(child)
                tail = child.tail or ""
                parent.remove(child)
                if idx:
                    prev = parent[idx - 1]
                    prev.tail = (prev.tail or "") + tail
                else:
                    parent.text = (parent.text or "") + tail
        for key in list(parent.attrib):
            name = local(key).lower()
            value = parent.attrib[key].strip()
            if name.startswith("on") or name in {"srcdoc", "action", "formaction"}:
                del parent.attrib[key]
            elif name in {"href", "src", "poster", "data"} and re.match(r"(?i)\s*(javascript|vbscript|file):", value):
                del parent.attrib[key]
    return root


def partition_body(body, boundaries):
    """Slice XML at arbitrary element anchors, retaining nested wrappers and tails.

    Each text/tail token belongs to exactly one interval. Reopened ancestors lose
    their IDs so anchors stay unique. Boundaries are element identities.
    """
    spans, texts, tails = {}, {}, {}
    clock = 0

    def measure(el):
        nonlocal clock
        start = clock
        clock += 1
        texts[id(el)] = clock
        clock += 1
        for child in el:
            measure(child)
            tails[id(child)] = clock
            clock += 1
        spans[id(el)] = (start, clock)
        clock += 1

    measure(body)
    starts = {0: None}
    for element_id, key in boundaries.items():
        starts[spans[element_id][0]] = key
    points = sorted(starts)

    def slice_el(el, lo, hi):
        start, end = spans[id(el)]
        if end < lo or start >= hi:
            return None
        out = ET.Element(el.tag, dict(el.attrib))
        if start < lo:
            out.attrib.pop("id", None)
            out.attrib.pop("{" + XML + "}id", None)
        if lo <= texts[id(el)] < hi:
            out.text = el.text
        for child in el:
            part = slice_el(child, lo, hi)
            tail = child.tail if lo <= tails[id(child)] < hi else None
            if part is not None:
                part.tail = tail
                out.append(part)
            elif tail:
                if len(out):
                    out[-1].tail = (out[-1].tail or "") + tail
                else:
                    out.text = (out.text or "") + tail
        return out

    return [(starts[start], slice_el(body, start, points[i + 1] if i + 1 < len(points) else clock + 1))
            for i, start in enumerate(points)]


def has_content(body):
    return bool(text_of(body).strip() or any(local(el.tag) in {"img", "svg", "audio", "video", "hr"} for el in body.iter()))


def read_toc(root, base, source_id, ncx=False):
    def convert(container):
        result = []
        tag = "navPoint" if ncx else "li"
        for item in container:
            if local(item.tag) != tag:
                continue
            if ncx:
                labels = elements(item, "navLabel")
                label = text_of(labels[0]).strip() if labels else "未命名"
                target = next((el.get("src") for el in item if local(el.tag) == "content"), None)
                children = convert(item)
            else:
                label_el = next((el for el in item if local(el.tag) in {"a", "span"}), None)
                label = text_of(label_el).strip() or "未命名"
                target = label_el.get("href") if label_el is not None else None
                nested = next((el for el in item if local(el.tag) in {"ol", "ul"}), None)
                children = convert(nested) if nested is not None else []
            entry = node(label, source_id, children=children)
            if target:
                path, fragment = resolve(base, target)
                if path:
                    entry["target"] = [path, fragment]
            result.append(entry)
        return result

    if ncx:
        containers = elements(root, "navMap")
    else:
        navs = elements(root, "nav")
        containers = []
        for nav in navs:
            if "toc" in nav.get("{" + EPUB + "}type", "").split() or nav.get("role") == "doc-toc":
                containers.extend(el for el in nav if local(el.tag) in {"ol", "ul"})
    return convert(containers[0]) if containers else []


def nav_has_prose(body):
    """The importer replaces nav documents as a unit, so flag mixed documents."""
    if (body.text or '').strip() or any((el.tail or '').strip() for el in body):
        return True
    return any(nav_has_prose(el) for el in body if local(el.tag) not in {
        'nav', 'header', 'footer', 'svg', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'})


def import_epub(data, filename, directory, source_id):
    try:
        with checked_zip(data) as z:
            entries = {safe_path(i.filename): z.read(i) for i in z.infolist() if not i.is_dir()}
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as exc:
        raise BookError('EPUB 包损坏或压缩方式不受支持，请重新导出文件。') from exc
    if "META-INF/container.xml" not in entries:
        raise BookError("EPUB 缺少 META-INF/container.xml。")
    container = parse_xml(entries["META-INF/container.xml"])
    roots = elements(container, "rootfile")
    if not roots:
        raise BookError("EPUB 没有内容清单。")
    opf_path = safe_path(roots[0].get("full-path", ""))
    if opf_path not in entries:
        raise BookError("EPUB 的 OPF 文件不存在。")
    opf = parse_xml(entries[opf_path])
    if any(el.get("property") == "rendition:layout" and text_of(el).strip() == "pre-paginated" for el in opf.iter()):
        raise BookError("第一版支持可重排 EPUB；固定版式 EPUB 暂不支持。")
    manifest = {}
    for el in elements(opf, "item"):
        path, _ = resolve(opf_path, el.get("href", ""))
        if not path:
            continue
        manifest[el.get("id")] = {"path": path, "media": el.get("media-type", "application/octet-stream"),
                                   "properties": el.get("properties", "").split()}
    title = next((text_of(el).strip() for el in elements(opf, "title") if text_of(el).strip()), Path(filename).stem)
    author = "; ".join(text_of(el).strip() for el in elements(opf, "creator"))
    warnings = []
    if "META-INF/encryption.xml" in entries:
        raise BookError("此 EPUB 含加密资源，需使用不含加密资源的文件。")
    toc = []
    mixed_nav = False
    nav_paths = set()
    for item in manifest.values():
        if "nav" in item["properties"]:
            nav_paths.add(item["path"])
            if item["path"] in entries:
                document = parse_xml(entries[item['path']])
                mixed_nav = any(nav_has_prose(body) for body in elements(document, 'body'))
                toc = read_toc(document, item["path"], source_id)
                if toc:
                    break
    if not toc:
        for item in manifest.values():
            if item["media"] == "application/x-dtbncx+xml" and item["path"] in entries:
                toc = read_toc(parse_xml(entries[item["path"]]), item["path"], source_id, ncx=True)
                break
    documents = []
    for ref in elements(opf, "itemref"):
        item = manifest.get(ref.get("idref"))
        if item is None:
            raise BookError("阅读顺序引用了不存在的清单项目。")
        if item["media"] in TEXT_TYPES and item["path"] not in nav_paths:
            if item["path"] not in documents:
                documents.append(item["path"])
    # Keep non-spine notes and appendices too; they are otherwise easily lost.
    for item in manifest.values():
        if item["media"] in TEXT_TYPES and item["path"] not in nav_paths and item["path"] not in documents:
            documents.append(item["path"])
            warnings.append("保留了阅读顺序之外的页面：" + item["path"] + "，请核对其位置。")
    if not documents:
        raise BookError("EPUB 没有可导入的正文页面。")
    targets = {}
    ancestors = {}
    def remember_ancestors(nodes, parents=()):
        for entry in nodes:
            ancestors[entry["id"]] = parents
            remember_ancestors(entry["children"], parents + (entry["id"],))
    remember_ancestors(toc)
    for n, _ in walk(toc):
        if n.get("target"):
            targets.setdefault(tuple(n["target"]), []).append(n)
    segments, samples, additions, original_order = {}, [], [], []
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "segments").mkdir(exist_ok=True)
    cover_id = next((el.get("content") for el in elements(opf, "meta") if el.get("name") == "cover"), None)
    cover = next((it["path"] for key, it in manifest.items() if "cover-image" in it["properties"] or key == cover_id), None)
    resources = {}
    for item in manifest.values():
        path, media = item["path"], item["media"]
        if media in TEXT_TYPES or media == "application/x-dtbncx+xml":
            continue
        if path not in entries:
            warnings.append("清单中的资源缺失：" + path)
            continue
        if media.startswith(("image/", "font/", "audio/", "video/")) or media in {
            "text/css", "application/font-woff", "application/vnd.ms-opentype", "application/x-font-ttf", "application/octet-stream"}:
            target = directory / "assets" / safe_path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = entries[path]
            if media == "image/svg+xml":
                raw = ET.tostring(sanitize(parse_xml(raw)), encoding="utf-8")
            target.write_bytes(raw)
            resources[path] = media
    fallback_source_url = ""
    fallback_status = "unknown"
    for path in documents:
        if path not in entries:
            raise BookError("正文页面缺失：" + path)
        document = parse_xml(entries[path])
        body = next(iter(elements(document, "body")), None)
        if body is None:
            raise BookError("正文页面缺少 body：" + path)
        sheets = []
        for link in elements(document, "link"):
            if "stylesheet" in link.get("rel", "").split() and link.get("href"):
                sheet, _ = resolve(path, link.get("href"))
                if sheet and sheet in resources:
                    sheets.append(sheet)
        inline_css = "\n".join(text_of(el) for el in elements(document, "style"))
        headings = [el for el in body.iter() if local(el.tag) in {"h1", "h2", "h3"} and text_of(el).strip()]
        paras = elements(body, "p")
        paragraph = max(paras, key=lambda el: len(text_of(el)), default=None)
        heading = headings[0] if headings else next((el for el in paras if el.get("class") and len(text_of(el).strip()) < 100), None)
        divider = next((el for el in body.iter() if local(el.tag) == 'hr' or scene_break(el)), None)
        document_titles = elements(document, "title")
        fallback_title = text_of(document_titles[0]).strip() if document_titles else path
        sample = {"id": uid("s"), "label": text_of(heading).strip() if heading is not None else fallback_title,
                  "path": path, "css": sheets, "inline_css": inline_css, "body_class": body.get("class", ""),
                  "p_class": paragraph.get("class", "") if paragraph is not None else "",
                  "heading_class": heading.get("class", "") if heading is not None else "",
                  "heading_tag": local(heading.tag) if heading is not None else "h1",
                  "wrappers": [], "score": sum(len(text_of(p)) for p in paras),
                  "divider_class": divider.get('class', '') if divider is not None else '',
                  "divider_tag": local(divider.tag) if divider is not None else 'hr',
                  "inline": {k: el.get('style', '') for k, el in [('body', body), ('heading', heading),
                             ('paragraph', paragraph), ('divider', divider)] if el is not None}}
        if paragraph is not None:
            parents = {id(c): p for p in body.iter() for c in p}
            ancestor = parents.get(id(paragraph))
            while ancestor is not None and ancestor is not body:
                if local(ancestor.tag) in {"div", "section", "article", "main"}:
                    sample["wrappers"].insert(0, {"tag": local(ancestor.tag), "class": ancestor.get("class", "")})
                ancestor = parents.get(id(ancestor))
        samples.append(sample)
        sanitize(body)
        ids = {el.get("id"): el for el in body.iter() if el.get("id")}
        boundaries = {}
        if (path, "") in targets:
            # Body start = 0; the first actual element has its own start position.
            boundaries[id(body)] = (path, "")
        for (target_path, fragment), owners in targets.items():
            if target_path == path and fragment:
                if fragment in ids:
                    boundaries[id(ids[fragment])] = (path, fragment)
                else:
                    warnings.append("目录锚点缺失：" + path + "#" + fragment)
        for key, fragment in partition_body(body, boundaries):
            if not has_content(fragment):
                continue
            sid = uid("c")
            plain = text_of(fragment)
            anchors = [el.get("id") for el in fragment.iter() if el.get("id")]
            owners = targets.get(key, [])
            primary = max(owners, key=lambda entry: len(ancestors[entry["id"]])) if owners else None
            label = primary["title"] if primary else (sample["label"] or Path(path).stem)
            info_fragment = is_titlepage_fragment(path, fragment)
            if info_fragment:
                if not fallback_source_url:
                    for el in fragment.iter():
                        if local(el.tag) == "p" and "book-source" in el.get("class", "").split():
                            link = next((a for a in el.iter() if local(a.tag) == "a" and a.get("href")), None)
                            if link is not None:
                                fallback_source_url = safe_external_url(link.get("href", ""))
                                break
                if fallback_status == "unknown":
                    for el in fragment.iter():
                        if local(el.tag) == "p" and "book-status" in el.get("class", "").split():
                            raw_status = text_of(el).split("：", 1)[-1].split(":", 1)[-1].strip()
                            fallback_status = normalize_completion_status(raw_status)
                            break
            meta = {"id": sid, "path": path, "title": label, "chars": len(re.sub(r"\s", "", plain)),
                    "hash": hashlib.sha256(re.sub(r"\s", "", plain).encode()).hexdigest(),
                    "images": sum(local(el.tag) in {"img", "image"} for el in fragment.iter()), "anchors": anchors,
                    "preview": plain.strip()[:100]}
            if info_fragment:
                meta["is_info"] = True
            segments[sid] = meta
            (directory / "segments" / (sid + ".xhtml")).write_bytes(ET.tostring(fragment, encoding="utf-8"))
            original_order.append(sid)
            if owners:
                primary["segments"].append(sid)
                if info_fragment:
                    primary["role"] = "info"
                for alias in owners:
                    # A volume often links to its first chapter. Keep the volume
                    # as a group so moving the actual child moves its content.
                    if alias is primary or alias["id"] in ancestors[primary["id"]]:
                        continue
                    alias["alias"] = sid
                    warnings.append("同一正文有多个目录入口：" + alias["title"] + "；正文只收录一次。")
            else:
                extra_node = node(label, source_id, [sid])
                if info_fragment:
                    extra_node["role"] = "info"
                additions.append(extra_node)
    # Insert pages absent from TOC near the next TOC entry in spine order.
    positions = {sid: i for i, sid in enumerate(original_order)}
    def first_position(n):
        return min((positions[s] for child, _ in walk([n]) for s in child["segments"]), default=len(positions))
    for extra in additions:
        p = first_position(extra)
        index = next((i for i, n in enumerate(toc) if first_position(n) > p), len(toc))
        toc.insert(index, extra)
    for n, _ in walk(toc):
        n.pop("target", None)
    flattened = [s for n, _ in walk(toc) for s in n["segments"]]
    if flattened != original_order:
        warnings.append("原书目录层级与阅读顺序存在差异，请核对顺序。")
    best = max(samples, key=lambda s: s["score"])
    metadata = {key: next((text_of(el).strip() for el in elements(opf, key) if text_of(el).strip()), '')
                for key in ('language', 'description')}
    opf_source = next((safe_external_url(text_of(el)) for el in elements(opf, "source") if safe_external_url(text_of(el))), "")
    metadata["source_url"] = opf_source or fallback_source_url
    opf_status = next((normalize_completion_status(el.get("content", ""))
                       for el in elements(opf, "meta") if el.get("name") == "studio:status"), "unknown")
    metadata["status"] = opf_status if opf_status != "unknown" else fallback_status
    extra = [(local(el.tag), text_of(el).strip()) for el in opf.iter()
             if el.tag.startswith('{http://purl.org/dc/elements/1.1/}') and text_of(el).strip()
             and local(el.tag) in EXTRA_DC
             and not (local(el.tag) == "source" and metadata["source_url"])]
    return {"id": source_id, "filename": filename, "title": title, "author": author, "format": "epub",
            "metadata": metadata, "extra_dc": extra, "mixed_nav": mixed_nav, "nav_paths": sorted(nav_paths),
            "reading_order": original_order if flattened != original_order else [],
            "tree": [node(title, source_id, children=toc)], "segments": segments, "resources": resources,
            "samples": samples, "default_sample": best["id"], "cover": cover, "warnings": warnings}


CN_DIGITS = "零〇一二三四五六七八九十百千万两壹贰叁肆伍陆柒捌玖拾佰仟"
NUM = "[" + CN_DIGITS + r"\d]+"
# Rank decides nesting: a heading becomes a child of the nearest earlier heading with a smaller rank.
TXT_HEADINGS = [
    (1, re.compile(r"^第\s*" + NUM + r"\s*[卷部篇集]")),
    (1, re.compile(r"^(?:part|book|volume)\s+(?:\d+|[ivxlc]+)\b", re.I)),
    (1, re.compile(r"^(?:后记|后序|附录|致谢|作者的话|完结感言|作者感言)(?=$|[\s　:：、.．\-—·（(])")),
    (2, re.compile(r"^第\s*" + NUM + r"\s*[章回话]")),
    (2, re.compile(r"^(?:chapter|ch\.?)\s*(?:\d+|[ivxlc]+)\b", re.I)),
    (2, re.compile(r"^(?:prologue|epilogue)\b", re.I)),
    (2, re.compile(r"^(?:序章|序言|序幕|序|前言|引子|楔子|尾声|终章|大结局|番外篇?)(?=$|[\s　:：、.．\-—·（(\d一二三四五六七八九十上中下])")),
    (3, re.compile(r"^第\s*" + NUM + r"\s*节")),
]
TXT_DECOR = re.compile(r"^[\s　=\-_*#~★☆◆◇■□●○◎【\[「『<]+|[\s　=\-_*~★☆◆◇■□●○◎】\]」』>]+$")
TXT_CONTENTS = re.compile(r"^(?:目\s*录|目\s*錄|contents?|table of contents)$", re.I)
TXT_LEADER = re.compile(r"[\s　.·…\-]*\d*$")
TXT_NUMBERED = [re.compile(r"^([一二三四五六七八九十百千零〇两]+)\s*[、．.]\s*\S"), re.compile(r"^(\d{1,4})\s*[、．.]\s*\S")]
TXT_META_LINE = re.compile(r"^(?:书\s*名|作\s*者|整理|来源|出处|更新|版权|制作|校对|分类|状态|字数|文案|title|author)\s*[:：]|^《[^》]{1,60}》$|^[\s　=\-_*~#]+$", re.I)


def decode_txt(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16"), "UTF-16"
    for enc in ("utf-8-sig", "gb18030", "big5"):
        try:
            value = data.decode(enc)
            if "\x00" not in value:
                return value, enc
        except UnicodeError:
            pass
    raise BookError("无法识别 TXT 编码，请另存为 UTF-8 后导入。")


def cn_number(text):
    """Chinese or Arabic numeral to int; None when it is not a plain number."""
    if text.isdigit():
        return int(text)
    digits = {**dict(zip("零一二三四五六七八九", range(10))), "〇": 0, "两": 2,
              **dict(zip("壹贰叁肆伍陆柒捌玖", range(1, 10)))}
    units = {"十": 10, "拾": 10, "百": 100, "佰": 100, "千": 1000, "仟": 1000}
    total, current = 0, None
    for ch in text:
        if ch in digits:
            current = digits[ch]
        elif ch in units:
            total += (1 if current is None else current) * units[ch]
            current = None
        else:
            return None
    return total + (current or 0)


def txt_heading(line):
    """Return (rank, title) when a short line looks like a volume/chapter heading."""
    core = TXT_DECOR.sub("", line)
    if not core or len(core) > 60 or core[-1] in "。，；、,;":
        return None
    for rank, pattern in TXT_HEADINGS:
        match = pattern.match(core)
        if match:
            rest = core[match.end():]
            # "第三章的内容……" is a sentence, not a title.
            if "。" in rest or rest[:1] in {"的", "是"}:
                return None
            return rank, re.sub(r"[ \t\u3000]+", " ", core)
    return None


def txt_markdown_heading(line):
    match = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
    return (len(match[1]), match[2].strip()) if match and len(match[2]) <= 100 else None


def txt_numbered_headings(lines):
    """Fallback for books titled "一、…" / "1. …": accepted only as a mostly consecutive sequence."""
    found = []
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or len(line) > 40 or line[-1] in "。，；！？":
            continue
        for pattern in TXT_NUMBERED:
            match = pattern.match(line)
            if match and cn_number(match[1]) is not None:
                found.append((i, cn_number(match[1]), line))
                break
    steps = [b[1] - a[1] for a, b in zip(found, found[1:])]
    if len(found) >= 3 and sum(s == 1 for s in steps) >= 0.7 * len(steps):
        return [(i, 2, title) for i, _, title in found]
    return []


def txt_toc_lines(lines, headings):
    """Indexes of a leading contents list: a run of headings whose titles all show up again later."""
    def norm(title):
        return re.sub(r"\s", "", TXT_LEADER.sub("", title))
    drop, runs, run = set(), [], []
    for item in headings:
        # A title seen twice in a row of headings means the list ended and the real text began.
        if run and all(not lines[j].strip() for j in range(run[-1][0] + 1, item[0])) and norm(item[2]) not in {norm(t) for _, _, t in run}:
            run.append(item)
        else:
            if run:
                runs.append(run)
            run = [item]
    if run:
        runs.append(run)
    for run in runs:
        start, end = run[0][0], run[-1][0]
        before = next((j for j in range(start - 1, -1, -1) if lines[j].strip()), None)
        labelled = before is not None and bool(TXT_CONTENTS.match(lines[before].strip()))
        if len(run) < 3 and not (labelled and len(run) >= 2):
            continue
        later = {norm(t) for i, _, t in headings if i > end}
        if sum(norm(t) in later for _, _, t in run) * 2 >= len(run):
            drop.update(i for i, _, _ in run)
            if labelled:
                drop.add(before)
    return drop


def txt_metadata(lines, fallback):
    """Book title/author from the first lines ("书名：…", "作者：…", "《书名》 作者：…") and the line indexes they came from."""
    title = author = ""
    used, seen = [], 0
    for i, raw in enumerate(lines[:60]):
        if not raw.strip():
            continue
        seen += 1
        if seen > 12:
            break
        line = TXT_DECOR.sub("", raw.strip())
        match = re.match(r"^(?:书\s*名|标\s*题|title)\s*[:：]\s*(.+)$", line, re.I)
        if match and not title:
            title = match[1].strip(" 《》")
            used.append(i)
            continue
        match = re.match(r"^(?:作\s*者|author)\s*[:：]\s*(.+)$", line, re.I)
        if match and not author:
            author = match[1].strip()
            used.append(i)
            continue
        match = re.match(r"^《([^《》]{1,60})》\s*[-—_]*\s*(?:作者\s*[:：]\s*(.+))?$", line)
        if match and not title:
            title, author = match[1].strip(), author or (match[2] or "").strip()
            used.append(i)
    return (title or fallback).strip()[:200] or fallback, author[:200], used


def import_txt(data, filename, directory, source_id, *, preserve_text=False):
    content, encoding = decode_txt(data)
    lines = content.splitlines()
    marked = [(i, h[0], h[1]) for i, line in enumerate(lines) for h in [txt_markdown_heading(line.strip())] if h]
    markdown = len(marked) >= 2
    if markdown:
        headings = marked
    else:
        headings = [(i, h[0], h[1]) for i, line in enumerate(lines) for h in [txt_heading(line.strip())] if h]
        if not headings:
            headings = txt_numbered_headings(lines)
    skipped = txt_toc_lines(lines, headings)
    headings = [h for h in headings if h[0] not in skipped]
    if preserve_text:
        # Treat an existing printed contents list as front matter. Never infer
        # extra heading text or discard lines during a layout-only transfer.
        skipped = set()
        headings = [(i, rank, lines[i].strip().replace('\t', ' ')) for i, rank, _ in headings]

    # Only the opening, before the first heading, can carry the book's own title and author.
    title, author, meta_lines = txt_metadata(lines[:headings[0][0]] if headings else lines, Path(filename).stem)
    root = node(title, source_id)
    segments, warnings = {}, []
    (directory / "segments").mkdir(parents=True, exist_ok=True)

    def attach(target, name, body_lines, show_title=True):
        body = x("body")
        if show_title:
            body.append(x("h1", text=name))
        for text in body_lines:
            if text.strip():
                body.append(x("p", text=text if preserve_text else text.strip()))
        if not has_content(body) or (show_title and len(body) == 1):
            return False
        sid = uid("c")
        plain = text_of(body)
        squeezed = re.sub(r"\s", "", plain)
        segments[sid] = {"id": sid, "path": "text.txt", "title": name, "chars": len(squeezed),
                         "hash": hashlib.sha256(squeezed.encode()).hexdigest(), "images": 0, "anchors": [], "preview": plain[:100]}
        (directory / "segments" / (sid + ".xhtml")).write_bytes(ET.tostring(body, encoding="utf-8"))
        target["segments"].append(sid)
        return True

    if not headings:
        whole = node("正文", source_id)
        attach(whole, "正文", lines, show_title=False)
        root["children"].append(whole)
        warnings.append("未识别到章节标题，已将全文保留为一个正文节点。")
    else:
        stack = []
        first = headings[0][0]
        # Title/author lines already became book metadata; the rest of the opening stays as text.
        consumed = {j for j in meta_lines if j < first}
        front = [l for j, l in enumerate(lines[:first]) if j not in skipped and j not in consumed]
        front_text = [l.strip() for l in front if l.strip()]
        if front_text:
            blurb = any(re.match(r"^(?:内容)?(?:简介|文案)", l) for l in front_text)
            holder = node("简介" if blurb else "前置内容", source_id)
            attach(holder, holder["title"], front, show_title=not preserve_text)
            if holder["segments"]:
                if not preserve_text and all(TXT_META_LINE.match(l) for l in front_text):
                    holder["included"] = False
                    warnings.append("开头只有书名、作者等信息，已用于书籍信息并默认不纳入正文，可在目录中勾选恢复。")
                root["children"].append(holder)
        ordered = [h[0] for h in headings] + [len(lines)]
        for k, (i, rank, name) in enumerate(headings):
            while stack and stack[-1][0] >= rank:
                stack.pop()
            parent = stack[-1][1] if stack else root
            entry = node(name, source_id)
            parent["children"].append(entry)
            stack.append((rank, entry))
            attach(entry, name, [l for j, l in enumerate(lines[i + 1:ordered[k + 1]], i + 1) if j not in skipped])
        levels = len({rank for _, rank, _ in headings})
        warnings.append("识别到 %d 个%s标题（%d 种层级）。" % (len(headings), "Markdown " if markdown else "", levels))
    if skipped:
        warnings.append("已跳过开头的目录清单（%d 行），目录由正文标题重新生成。" % len(skipped))
    if not segments:
        raise BookError("TXT 没有正文内容。")
    warnings.insert(0, "TXT 编码：" + encoding + "；卷章由标题规则识别，请核对目录与段落。")
    return {"id": source_id, "filename": filename, "title": title, "author": author, "format": "txt",
            "tree": [root], "segments": segments, "resources": {}, "samples": [], "cover": None, "warnings": warnings}


BUILTIN_TEMPLATE_NAME = "合页简洁排版.epub"
BUILTIN_TEMPLATE_CSS = """body.book { margin: 0 1em; line-height: 1.85; font-family: serif; }
h2.chapter-title { text-align: center; font-weight: 600; font-size: 1.35em; margin: 2.2em 0 1.4em; line-height: 1.5; }
p.text { text-indent: 2em; margin: .5em 0; text-align: justify; }
"""


def builtin_template_epub():
    """Small plain-typography EPUB used as the template for one-click TXT conversion."""
    sample = "".join('<p class="text">%s</p>' % t for t in ("这是内置模板中的示例段落，用来说明正文的缩进、行距和对齐方式。",) * 3)
    page = ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>示例</title>'
            '<link rel="stylesheet" href="style.css"/></head><body class="book"><h2 class="chapter-title">第一章 示例</h2>' + sample + '</body></html>')
    nav = ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>目录</title></head>'
           '<body><nav epub:type="toc"><ol><li><a href="chapter.xhtml">第一章 示例</a></li></ol></nav></body></html>')
    opf = ('<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">studio-builtin-template</dc:identifier>'
           '<dc:title>合页简洁排版</dc:title><dc:language>zh-CN</dc:language><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata>'
           '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
           '<item id="chapter" href="chapter.xhtml" media-type="application/xhtml+xml"/>'
           '<item id="css" href="style.css" media-type="text/css"/></manifest><spine><itemref idref="chapter"/></spine></package>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("OEBPS/package.opf", opf)
        z.writestr("OEBPS/nav.xhtml", nav)
        z.writestr("OEBPS/chapter.xhtml", page)
        z.writestr("OEBPS/style.css", BUILTIN_TEMPLATE_CSS)
    return buffer.getvalue()


def import_source(data, filename, project_dir, *, preserve_text=False):
    filename = Path(filename.replace("\\", "/")).name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".epub", ".txt"}:
        raise BookError("只支持 EPUB 和 TXT 文件。")
    if len(data) > 100 * 1024 * 1024:
        raise BookError("单个输入文件不能超过 100 MB。")
    source_id = uid("b")
    directory = Path(project_dir) / "sources" / source_id
    directory.mkdir(parents=True)
    (directory / ("original" + suffix)).write_bytes(data)
    source = (import_epub(data, filename, directory, source_id) if suffix == '.epub' else
              import_txt(data, filename, directory, source_id, preserve_text=preserve_text))
    source["file_hash"] = hashlib.sha256(data).hexdigest()
    atomic_json(directory / "source.json", source)
    return source


def scene_break(el):
    return local(el.tag) == 'p' and re.fullmatch(r'[＊*·•◆◇❖✦✧※—~～⁂\s]{1,40}', text_of(el).strip())


MARKS = ('bold', 'italic', 'underline', 'strike')
ALIGNMENTS = ('left', 'center', 'right', 'justify')


def render_manual_styles(body):
    # Apply only known properties, after template and source styling. Internal
    # editing attributes do not belong in the publication.
    for el in body.iter():
        marks = el.attrib.pop('data-ns-marks', '').split()
        align = el.attrib.pop('data-ns-align', '')
        styles = []
        if local(el.tag) == 'span' and marks:
            if 'bold' in marks:
                styles.append('font-weight: bold')
            if 'italic' in marks:
                styles.append('font-style: italic')
            lines = [line for key, line in [('underline', 'underline'), ('strike', 'line-through')] if key in marks]
            if lines:
                styles.append('text-decoration: ' + ' '.join(lines))
        if align in ALIGNMENTS:
            styles.append('text-align: ' + align)
            if align in ('center', 'right'):
                styles.append('text-indent: 0')
        if styles:
            original = el.get('style', '').rstrip('; ')
            el.set('style', (original + '; ' if original else '') + '; '.join(s + ' !important' for s in styles))
    return body


def effective_segments(source, state):
    """Substitute the current revision's immutable XHTML pieces for edited originals."""
    parts = state.get("pieces", {})
    return {part["id"]: part for cid, meta in source["segments"].items() for part in parts.get(cid, [meta])}


class Renderer:
    def __init__(self, project_dir, state):
        self.directory, self.state = Path(project_dir), state
        ids = {s["id"] for s in state["sources"]}
        if state.get("template"):
            ids.add(state["template"]["source_id"])
        self.sources = {sid: json.loads((self.directory / "sources" / sid / "source.json").read_text("utf-8")) for sid in ids}
        for src in self.sources.values():
            src["segments"] = effective_segments(src, state)
        self.segments = {cid: (sid, meta) for sid, src in self.sources.items() for cid, meta in src["segments"].items()}
        self.active_nodes = [n for n, active in walk(state["tree"]) if active]
        self.info_nodes = {n["id"] for n in self.active_nodes if is_info_node(n, self.segments)}
        self.chapter_count = sum(bool(n["segments"]) and n["id"] not in self.info_nodes for n in self.active_nodes)
        self.owner = {cid: n["id"] for n in self.active_nodes for cid in n["segments"]}
        self.anchor_map, self.doc_map = {}, {}
        for n in self.active_nodes:
            for cid in n["segments"]:
                sid, meta = self.segments[cid]
                self.doc_map.setdefault((sid, meta["path"]), n["id"] + ".xhtml")
                for anchor in meta["anchors"]:
                    self.anchor_map[(sid, meta["path"], anchor)] = n["id"] + ".xhtml#" + quote(anchor, safe="")
        self.source_samples = {}
        if state.get('template') and state['template'].get('source_layout') and not state['template'].get('full'):
            self.source_samples = {(sid, sample['path']): sample for sid, src in self.sources.items()
                                   for sample in src.get('samples', [])}
        self.resources = {}
        self.loading_assets = set()
        self.nav_linked = False
        self.issues = []
        self.sample, self.template_id = None, None
        self.edition = None
        if state.get("template"):
            t = state["template"]
            self.template_id = t["source_id"]
            src = self.sources[self.template_id]
            self.sample = next((s for s in src["samples"] if s["id"] == t.get("sample_id")), None)
            if self.sample is None:
                raise BookError("模板样式样本不存在。")
            if t.get('full'):
                from full_template import Edition
                self.edition = Edition(self)

    def asset(self, sid, path, preview=False, visited=None):
        src = self.sources[sid]
        media = src["resources"].get(path)
        if not media:
            self.issues.append("资源缺失：" + src["filename"] + " / " + path)
            return ""
        visited = set(visited or ())
        key = (sid, path)
        if key in visited:
            return ""
        visited.add(key)
        raw = (self.directory / "sources" / sid / "assets" / safe_path(path)).read_bytes()
        target = "assets/" + sid + "/" + path
        if not preview and target in self.resources:
            return quote(target, safe='/')
        if self.edition and not re.fullmatch(r'(?:image/(?:png|jpeg|gif|webp|svg\+xml)|font/(?:ttf|otf|woff2?|sfnt)|application/(?:font-woff2?|font-sfnt|vnd\.ms-opentype|x-font-(?:ttf|otf|opentype|woff))|audio/(?:mpeg|mp4)|video/mp4)', media):
            raise BookError('无法安全嵌入资源：' + path)
        if media == "text/css":
            raw = self.css(raw.decode("utf-8-sig", errors="replace"), sid, path, preview, visited).encode("utf-8")
        elif media == "image/svg+xml":
            if key in self.loading_assets:
                self.issues.append("资源存在循环引用：" + path)
                return ""
            self.loading_assets.add(key)
            try:
                svg = sanitize(parse_xml(raw))
                if self.edition:
                    from full_template import clean
                    if local(svg.tag) != 'svg':
                        raise BookError('SVG 图片格式无效。')
                    clean(svg, target=sid != self.template_id)
                self.rewrite(svg, sid, path, preview)
                raw = ET.tostring(svg, encoding="utf-8")
            finally:
                self.loading_assets.discard(key)
        if preview:
            return "data:" + media + ";base64," + base64.b64encode(raw).decode("ascii")
        self.resources[target] = (media, raw)
        return quote(target, safe="/")

    def relative_ref(self, dest, sid, base, preview):
        if preview or not dest or (sid, base) not in self.loading_assets:
            return dest
        directory = posixpath.dirname('assets/' + sid + '/' + base)
        return posixpath.relpath(dest, quote(directory, safe='/'))

    def css(self, css, sid, base, preview=False, visited=None):
        if self.edition:
            from full_template import safe_css
            css = safe_css(css)
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        css = re.sub(r"(?is)expression\s*\([^;]*\)|-moz-binding\s*:[^;]*", "", css)
        # Inline local imports, so every stylesheet URL is relative to the chapter.
        def import_css(match):
            ref = match.group(1) or match.group(2) or ""
            path, _ = resolve(base, ref)
            if self.edition:
                if not path or self.sources[sid]['resources'].get(path) != 'text/css' or len(visited or ()) > 12:
                    raise BookError('母版引用的样式表缺失、嵌套过深或来自外部。')
                self.edition.import_count += 1
                if self.edition.import_count > 128:
                    raise BookError('母版样式表的导入次数过多。')
                self.edition.used.add(path)
            if not path or path not in self.sources[sid]["resources"] or (sid, path) in (visited or set()):
                return ""
            raw = (self.directory / "sources" / sid / "assets" / safe_path(path)).read_text("utf-8", errors="replace")
            if self.edition:
                self.edition.expanded_bytes += len(raw)
                if self.edition.expanded_bytes > 4 * 1024 * 1024:
                    raise BookError('母版样式表展开后过大。')
            rules = self.css(raw, sid, path, preview, set(visited or ()) | {(sid, path)})
            media = match.group(3).strip()
            if self.edition and media:
                if not re.fullmatch(r'[\w\s().,:-]+', media):
                    raise BookError('母版样式表含无法解析的媒体查询。')
                rules = '@media ' + media + ' {' + rules + '}'
            return rules
        imported_rules = []
        def hold_import(match):
            imported_rules.append(match)
            return "__STUDIO_CSS_IMPORT_%d__" % (len(imported_rules) - 1)
        css = re.sub(r'''@import\s+(?:url\(\s*["']?([^\s\)"']+)["']?\s*\)|["']([^"']+)["'])\s*([^;]*);''', hold_import, css, flags=re.I)
        def url(match):
            ref = match.group(1).strip().strip("\"'")
            if ref.startswith("#"):
                return "url(" + ref + ")"
            if re.match(r"^data:(?:image/(?:png|jpeg|gif|webp)|font/[a-z0-9.+-]+);base64,[a-zA-Z0-9+/=]+$", ref, re.I):
                return 'url("' + ref + '")'
            path, fragment = resolve(base, ref)
            if not path:
                if self.edition:
                    raise BookError('样式引用外部或缺失的资源，请修复后重试或仅迁移样式。')
                self.issues.append("样式引用的资源缺失或为外部资源：" + ref[:150] + "；使用阅读器的备用显示。")
                return "none"
            if path not in self.sources[sid]["resources"]:
                if self.edition:
                    if not path.lower().endswith(('.ttf', '.otf', '.woff', '.woff2')):
                        self.edition.css_warnings.add("母版样式引用的本地资源缺失（如 " + path + "），已自动跳过。")
                    return "none"
                self.issues.append("样式引用的资源缺失或为外部资源：" + ref[:150] + "；使用阅读器的备用显示。")
                return "none"
            dest = self.relative_ref(self.asset(sid, path, preview, visited), sid, base, preview)
            if fragment and dest:
                dest += "#" + quote(fragment)
            return 'url("' + dest + '")'
        if self.edition and re.search(r'@import\b', css, re.I):
            raise BookError('母版含无法解析的样式引用。')
        css = re.sub(r"url\(([^)]*)\)", url, css, flags=re.I)
        def clean_font_face(match):
            block = match.group(0)
            block = re.sub(r'(?:,\s*)?\bnone\b(?:\s+format\([^)]*\))?\s*(?:,\s*)?',
                           lambda m: ', ' if m.group(0).lstrip().startswith(',') and m.group(0).rstrip().endswith(',') else '',
                           block, flags=re.I)
            block = re.sub(r'(?i)(src\s*:\s*)[,\s]+', r'\1', block)
            block = re.sub(r',\s*;', ';', block)
            block = re.sub(r'(?i)src\s*:\s*;', '', block)
            return block
        css = re.sub(r'@font-face\s*\{[^}]*\}', clean_font_face, css, flags=re.I | re.S)
        for i, rule in enumerate(imported_rules):
            css = css.replace("__STUDIO_CSS_IMPORT_%d__" % i, import_css(rule))
        if not self.state["style"].get("use_fonts", True):
            css = re.sub(r"@font-face\s*\{[^}]*\}", "", css, flags=re.I)
            css = re.sub(r"font-family\s*:[^;}]*;?", "", css, flags=re.I)
        return css

    def stylesheet(self, preview=False, chapter=None):
        css = BASE_CSS
        samples = {}
        for cid in (chapter or {}).get('segments', []):
            sid, meta = self.segments[cid]
            key = (sid, meta['path'])
            if key in self.source_samples:
                samples[key] = self.source_samples[key]
        if not samples and self.sample:
            samples[self.template_id, self.sample['path']] = self.sample
        for (sid, base), sample in samples.items():
            for path in sample['css']:
                raw = (self.directory / 'sources' / sid / 'assets' / safe_path(path)).read_text('utf-8', errors='replace')
                css += '\n' + self.css(raw, sid, path, preview, {(sid, path)})
            css += '\n' + self.css(sample.get('inline_css', ''), sid, base, preview)
        if (chapter is not None and is_info_node(chapter, self.segments)) or (chapter is None and self.info_nodes):
            css += '\n' + TITLEPAGE_CSS
        return css + self.overrides(chapter)

    def overrides(self, chapter):
        css = ''
        style = {**self.state["style"], **(chapter or {}).get("style", {})}
        if style.get("indent") is not None:
            css += "\nbody p { text-indent: %sem !important; }" % style["indent"]
        if style.get("line_height") is not None:
            css += "\nbody, body p { line-height: %s !important; }" % style["line_height"]
        if style.get("paragraph_gap") is not None:
            css += "\nbody p { margin-top: %sem !important; margin-bottom: %sem !important; }" % (style["paragraph_gap"], style["paragraph_gap"])
        if not self.edition:
            css += "\nbody .studio-title { text-indent: 0 !important; }"
        if style.get("heading_align", "template") != "template":
            css += "\nbody .studio-title { text-align: %s !important; }" % style["heading_align"]
        return css

    def rewrite(self, body, sid, base, preview=False):
        local_anchors = {el.get("id") for el in body.iter() if el.get("id")}
        for el in body.iter():
            if local(el.tag) == "img" and "alt" not in el.attrib:
                el.set("alt", "")
            for attr in list(el.attrib):
                name = local(attr)
                if (self.edition or self.source_samples) and (name == 'style' or name in {'fill', 'filter', 'stroke', 'mask', 'clip-path',
                                                               'marker-start', 'marker-mid', 'marker-end', 'cursor'}):
                    el.set(attr, self.css(el.attrib[attr], sid, base, preview))
                elif name == "srcset":
                    del el.attrib[attr]
                elif name in {"src", "href", "poster"}:
                    ref = el.attrib[attr]
                    if ref.startswith("#") and unquote(ref[1:]) in local_anchors and (
                            el.tag.startswith("{http://www.w3.org/2000/svg}") or self.edition and sid == self.template_id):
                        continue
                    if name == "src" and re.match(r"^data:image/(?:png|jpeg|gif|webp);base64,[a-zA-Z0-9+/=]+$", ref, re.I):
                        continue
                    path, fragment = resolve(base, ref)
                    if path is None:
                        if name == "href" and local(el.tag) == "a" and urlsplit(ref).scheme.lower() in {"http", "https", "mailto"}:
                            if preview and urlsplit(ref).scheme.lower() in {"http", "https"}:
                                el.set("target", "_blank")
                                el.set("rel", "noopener noreferrer")
                            continue
                        el.attrib.pop(attr, None)
                        self.issues.append("已停用外部嵌入资源：" + ref[:150])
                        continue
                    # Older catalogs did not store the navigation manifest entry.
                    navigation = self.sources[sid].get('nav_paths')
                    legacy_nav = (navigation is None and posixpath.basename(path) == 'nav.xhtml'
                                  and (sid, path) not in self.doc_map)
                    if legacy_nav or path in (navigation or []):
                        dest = 'nav.xhtml' + ('#toc' if fragment else '')
                        if not preview and name == 'href':
                            self.nav_linked = True
                    elif (sid, path, fragment) in self.anchor_map:
                        dest = self.anchor_map[(sid, path, fragment)]
                    elif (sid, path) in self.doc_map:
                        dest = self.doc_map[(sid, path)]
                        if fragment:
                            if not self.edition or sid != self.template_id:
                                self.issues.append("内部链接锚点未收录：" + path + "#" + fragment)
                            dest += "#" + quote(fragment)
                    elif path in self.sources[sid]["resources"]:
                        dest = self.asset(sid, path, preview)
                        if fragment:
                            dest += "#" + quote(fragment)
                    else:
                        self.issues.append("内部链接目标未收录：" + path + ("#" + fragment if fragment else ""))
                        dest = ""
                    el.attrib[attr] = self.relative_ref(dest, sid, base, preview)

    def build_info_body(self, preview=False):
        meta = self.state["metadata"]
        title = str(meta.get("title") or "未命名").strip()
        author = str(meta.get("author") or "").strip() or "未知"
        safe_url = safe_external_url(meta.get("source_url", ""))
        status_label = completion_status_label(meta.get("status", ""))
        body = x("body", {"class": "studio-titlepage-body", "{" + EPUB + "}type": "frontmatter"})
        section = ET.SubElement(body, "{" + XHTML + "}section", {"{" + EPUB + "}type": "titlepage", "class": "studio-titlepage"})
        ET.SubElement(section, "{" + XHTML + "}h1", {"class": "book-title studio-title"}).text = f"《{title}》"
        card = ET.SubElement(section, "{" + XHTML + "}div", {"class": "book-meta-card"})

        def add_row(cls, label, value=None, link_url=""):
            p = ET.SubElement(card, "{" + XHTML + "}p", {"class": f"book-meta-item {cls}"})
            ET.SubElement(p, "{" + XHTML + "}span", {"class": "book-meta-label"}).text = label
            if link_url:
                attrs = {"href": link_url}
                if preview:
                    attrs["target"] = "_blank"
                    attrs["rel"] = "noopener noreferrer"
                ET.SubElement(p, "{" + XHTML + "}a", attrs).text = link_url
            elif value is None:
                ET.SubElement(p, "{" + XHTML + "}span", {"class": "book-meta-muted"}).text = "未提供"
            else:
                ET.SubElement(p, "{" + XHTML + "}span", {"class": "book-meta-value"}).text = value

        add_row("book-meta-title", "原文标题：", title)
        add_row("book-author", "原文作者：", author)
        add_row("book-source", "原文链接：", link_url=safe_url)
        add_row("book-chapters", "总计章节：", f"总计 {self.chapter_count} 章")
        add_row("book-status", "是否完结：", status_label)

        description = str(meta.get("description") or "").strip()
        if description:
            ET.SubElement(section, "{" + XHTML + "}h2", {"class": "book-intro-title"}).text = "简介"
            for line in description.splitlines():
                if line.strip():
                    ET.SubElement(section, "{" + XHTML + "}p", {"class": "book-intro-p"}).text = line.strip()
        return body

    def chapter(self, n, preview=False):
        if is_info_node(n, self.segments):
            return self.build_info_body(preview=preview)
        body = x("body")
        sample = self.sample or {"body_class": "", "p_class": "", "heading_class": "", "heading_tag": "h1", "wrappers": []}
        original_layout = False
        body.set("class", sample["body_class"])
        for cid in n["segments"]:
            sid, meta = self.segments[cid]
            part = sanitize(parse_xml((self.directory / "sources" / sid / "segments" / (cid + ".xhtml")).read_bytes()))
            if self.edition:
                from full_template import clean
                clean(part, target=True)
                for el in part.iter():
                    el.attrib.pop('style', None)
            self.rewrite(part, sid, meta["path"], preview)
            if part.get("id"):
                part.insert(0, x("span", {"id": part.get("id")}))
            original = self.source_samples.get((sid, meta['path']))
            if original:
                original_layout = True
                body.set('class', original['body_class'])
                if part.get('style'):
                    body.set('style', part.get('style'))
            first_heading = True
            for el in part.iter():
                # Semantic markup (em, strong, ruby, tables and epub:type) survives.
                original_tag = local(el.tag)
                is_heading = original_tag in {"h1", "h2", "h3", "h4", "h5", "h6"} or (
                    original_tag == "p" and text_of(el).strip() == meta["title"] and len(meta["title"]) < 180)
                if original:
                    if is_heading and 'studio-title' not in el.get('class', '').split():
                        el.set('class', (el.get('class', '') + ' studio-title').strip())
                    continue
                el.attrib.pop("style", None)
                el.attrib.pop("class", None)
                if is_heading:
                    if first_heading:
                        el.tag = "{" + XHTML + "}" + sample["heading_tag"]
                        first_heading = False
                    group = ' studio-group' if sample.get('semantic') and n['children'] else ''
                    el.set("class", (sample["heading_class"] + " studio-title" + group).strip())
                elif original_tag == 'hr' or scene_break(el):
                    divider = sample.get('divider_class')
                    if divider or sample.get('semantic'):
                        el.set('class', ((divider or '') + ' studio-divider').strip())
                    elif original_tag == 'p' and sample['p_class']:
                        el.set('class', sample['p_class'])
                elif original_tag == "p" and sample["p_class"]:
                    el.set("class", sample["p_class"])
            if part.text:
                if len(body):
                    body[-1].tail = (body[-1].tail or "") + part.text
                else:
                    body.text = (body.text or "") + part.text
            body.extend(list(part))
        if not n["segments"] and not n.get("alias"):
            h = x(sample["heading_tag"], {"class": sample["heading_class"] + " studio-title studio-group"}, n["title"])
            body.append(h)
        if n.get("body_title") is not None:
            heading = next((el for el in body.iter() if "studio-title" in el.get("class", "").split()), None)
            if heading is not None:
                for child in list(heading):
                    # Preserve nested anchors even when replacing visible heading text.
                    for anchored in child.iter():
                        if anchored.get("id"):
                            heading.append(x("span", {"id": anchored.get("id")}))
                    heading.remove(child)
                heading.text = n["body_title"]
            else:
                body.insert(0, x(sample["heading_tag"], {"class": sample["heading_class"] + " studio-title"}, n["body_title"]))
        for wrapper in reversed([] if original_layout else sample.get("wrappers", [])):
            outer = x(wrapper["tag"], {"class": wrapper["class"]})
            outer.text, body.text = body.text, None
            outer.extend(list(body))
            body[:] = [outer]
        if self.edition:
            body = self.edition.chapter(n, body, preview)
        return render_manual_styles(body)

    def document(self, title, body, css, preview=False, attributes=None):
        root = x("html", {"lang": self.state["metadata"].get("language", "zh-CN"), "{" + XML + "}lang": self.state["metadata"].get("language", "zh-CN")})
        if attributes:
            root.attrib.update({k: v for k, v in attributes.items() if k in {'class', 'dir'}})
        head = x("head")
        head.append(x("title", text=title))
        if preview:
            head.append(x("meta", {"http-equiv": "Content-Security-Policy", "content": "default-src 'none'; img-src data:; font-src data:; media-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"}))
        head.append(x("style", {"type": "text/css"}, css))
        root.extend([head, body])
        return b'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE html>\n' + ET.tostring(root, encoding="utf-8")

    def preview(self, node_id):
        if self.edition:
            if node_id in self.edition.aux:
                return self.edition.extra(node_id, True)
            if node_id == 'nav':
                return self.navigation(True)
        n = next((n for n, _ in walk(self.state["tree"]) if n["id"] == node_id), None)
        if n is None:
            raise BookError("章节不存在。")
        if n.get("alias") and not n["segments"]:
            original = next((entry for entry, _ in walk(self.state["tree"]) if n["alias"] in entry["segments"]), None)
            if original:
                n = original
        body = self.chapter(n, True)
        if self.edition:
            return self.edition.document(n['title'], self.edition.pages[n['id']], body, True, n)
        return self.document(n["title"], body, self.stylesheet(True, n), True)

    def target(self, n):
        return (self.owner.get(n.get("alias"), n["id"]) if not n["segments"] else n["id"]) + ".xhtml"

    def navigation(self, preview=False):
        nav_body = x("body")
        nav = x("nav", {"{" + EPUB + "}type": "toc", "id": "toc"})
        nav.append(x("h1", text="目录"))
        def nav_list(nodes):
            ol = x("ol")
            for n in nodes:
                if not n["included"]:
                    continue
                li = x("li")
                li.append(x("a", {"href": self.target(n)}, n["title"]))
                if any(c["included"] for c in n["children"]):
                    li.append(nav_list(n["children"]))
                ol.append(li)
            return ol
        listing = nav_list(self.state["tree"])
        if self.edition and self.edition.nav:
            return self.edition.navigation(listing, preview)
        nav.append(listing)
        nav_body.append(nav)
        return self.document("目录", nav_body, NAV_CSS, preview)

    def build(self):
        if not self.sample:
            raise BookError("请先选择模板。")
        if not self.owner:
            raise BookError("没有纳入任何正文。")
        css = self.stylesheet() if not self.edition else None
        files = {}
        spine = []
        manifest = []
        cover = self.state.get("cover")
        cover_path = None
        if cover and cover.get("kind") in {"template", "source"}:
            cover_id = self.template_id if cover['kind'] == 'template' else cover['source_id']
            cover_source = self.sources[cover_id]
            if cover_source.get("cover"):
                cover_path = unquote(self.asset(cover_id, cover_source["cover"]))
        elif cover and cover.get("kind") == "custom":
            path = safe_path(cover["path"])
            raw = (self.directory / path).read_bytes()
            cover_path = "cover" + Path(path).suffix.lower()
            self.resources[cover_path] = (cover["media"], raw)
        # A source cover keeps the original spine exactly as imported. Its
        # manifest image can also be used by readers without a separate page.
        has_cover_page = self.edition and any(p['role'] == 'cover' for p in self.edition.aux.values())
        if cover_path and cover['kind'] != 'source' and not has_cover_page:
            body = x("body")
            body.append(x("img", {"src": quote(cover_path, safe="/"), "alt": self.state["metadata"]["title"]}))
            files["cover.xhtml"] = self.document("封面", body, "body{margin:0;text-align:center}img{max-width:100%;max-height:100vh}")
            manifest.append(("cover-page", "cover.xhtml", "application/xhtml+xml", ""))
            spine.append("cover-page")
        for n in self.active_nodes:
            if n.get("alias") and not n["segments"]:
                continue
            body = self.chapter(n)
            path = n["id"] + ".xhtml"
            if self.edition:
                files[path] = self.edition.document(n['title'], self.edition.pages[n['id']], body, False, n)
            else:
                files[path] = self.document(n["title"], body, self.stylesheet(chapter=n) if self.source_samples or n.get("style") else css)
            properties = []
            if any(local(el.tag) == "svg" for el in body.iter()):
                properties.append("svg")
            if any(local(el.tag) == "math" for el in body.iter()):
                properties.append("mathml")
            if any(urlsplit(el.get("src", "")).scheme in {"http", "https"} for el in body.iter()):
                properties.append("remote-resources")
            manifest.append((n["id"], path, "application/xhtml+xml", " ".join(properties)))
            spine.append(n["id"])
        # A source EPUB can intentionally present a TOC in a different order
        # from the reading sequence. Preserve both until the outline is edited.
        order = self.state.get('reading_order')
        if order:
            original_ids = set(order)
            if len(original_ids) != len(order) or original_ids != set(self.owner.values()):
                raise BookError('阅读顺序与书稿内容不一致，请核对目录。')
            pages = iter(order)
            spine = [next(pages) if page in original_ids else page for page in spine]
        if self.edition:
            for key in self.edition.aux:
                path = key + '.xhtml'
                files[path] = self.edition.extra(key, False)
                flags = 'svg' if elements(parse_xml(files[path]), 'svg') else ''
                manifest.append((key, path, 'application/xhtml+xml', flags))
            spine = self.edition.front + spine + self.edition.back
        files["nav.xhtml"] = self.navigation()
        nav_flags = 'nav svg' if self.edition and elements(parse_xml(files['nav.xhtml']), 'svg') else 'nav'
        manifest.append(("nav", "nav.xhtml", "application/xhtml+xml", nav_flags))
        ncx_ns = "http://www.daisy.org/z3986/2005/ncx/"
        ncx = ET.Element("{" + ncx_ns + "}ncx", {"version": "2005-1"})
        book_id = "urn:uuid:" + self.state["id"]
        def ncx_sub(parent, tag, attrs=None):
            return ET.SubElement(parent, "{" + ncx_ns + "}" + tag, attrs or {})
        head = ncx_sub(ncx, "head")
        ncx_sub(head, "meta", {"name": "dtb:uid", "content": book_id})
        def tree_depth(nodes):
            return max((1 + tree_depth(n["children"]) for n in nodes if n["included"]), default=0)
        ncx_sub(head, "meta", {"name": "dtb:depth", "content": str(tree_depth(self.state["tree"]))})
        ncx_sub(head, "meta", {"name": "dtb:totalPageCount", "content": "0"})
        ncx_sub(head, "meta", {"name": "dtb:maxPageNumber", "content": "0"})
        ncx_sub(ncx_sub(ncx, "docTitle"), "text").text = self.state["metadata"]["title"]
        navmap = ncx_sub(ncx, "navMap")
        order = 0
        def ncx_nodes(parent, nodes):
            nonlocal order
            for n in nodes:
                if not n["included"]:
                    continue
                order += 1
                point = ncx_sub(parent, "navPoint", {"id": "toc-" + n["id"], "playOrder": str(order)})
                ncx_sub(ncx_sub(point, "navLabel"), "text").text = n["title"]
                ncx_sub(point, "content", {"src": self.target(n)})
                ncx_nodes(point, n["children"])
        ncx_nodes(navmap, self.state["tree"])
        files["toc.ncx"] = ET.tostring(ncx, encoding="utf-8", xml_declaration=True)
        manifest.append(("ncx", "toc.ncx", "application/x-dtbncx+xml", ""))
        cover_item_id = None
        for i, (path, (media, raw)) in enumerate(self.resources.items()):
            # CSS is inlined in chapter heads, so there is no unused CSS file.
            files[path] = raw
            item_id = "res" + str(i)
            is_cover = path == cover_path
            if is_cover:
                cover_item_id = item_id
            manifest.append((item_id, path, media, "cover-image" if is_cover else ""))
        esc = lambda value: html.escape(str(value), quote=True)
        meta = self.state["metadata"]
        modified = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        opf = ['<?xml version="1.0" encoding="utf-8"?>', '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id">',
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">', '<dc:identifier id="book-id">' + book_id + '</dc:identifier>',
               '<dc:title>' + esc(meta["title"]) + '</dc:title>', '<dc:language>' + esc(meta["language"]) + '</dc:language>']
        if meta.get("author", "").strip():
            opf.append('<dc:creator>' + esc(meta["author"]) + '</dc:creator>')
        if cover_item_id:
            opf.append('<meta name="cover" content="' + esc(cover_item_id) + '"/>')
        safe_url = safe_external_url(meta.get("source_url", ""))
        if safe_url:
            opf.append('<dc:source>' + esc(safe_url) + '</dc:source>')
        if meta.get("description", "").strip():
            opf.append('<dc:description>' + esc(meta["description"]) + '</dc:description>')
        status_value = normalize_completion_status(meta.get("status", ""))
        if status_value != "unknown":
            opf.append('<meta name="studio:status" content="' + esc(status_value) + '"/>')
        for key, value in self.state.get('extra_dc', []):
            if key in EXTRA_DC and not (key == "source" and safe_url):
                opf.append('<dc:%s>%s</dc:%s>' % (key, esc(value), key))
        opf.extend(['<meta property="dcterms:modified">' + modified + '</meta>', '</metadata><manifest>'])
        for item_id, path, media, props in manifest:
            opf.append('<item id="%s" href="%s" media-type="%s"%s />' % (esc(item_id), esc(quote(path, safe="/")), esc(media), ' properties="' + props + '"' if props else ""))
        direction = self.edition.direction if self.edition else None
        progression = f' page-progression-direction="{direction}"' if direction in ('rtl', 'ltr') else ''
        opf.append('</manifest><spine toc="ncx"' + progression + '>')
        opf.extend('<itemref idref="' + item_id + '"/>' for item_id in spine)
        # Linked content documents need a spine entry. Keep a generated TOC
        # outside the linear reading order unless the template placed it there.
        if self.nav_linked and 'nav' not in spine:
            opf.append('<itemref idref="nav" linear="no"/>')
        opf.append('</spine></package>')
        files["package.opf"] = "\n".join(opf).encode()
        self.validate_files(files)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
            for path, data in files.items():
                z.writestr("EPUB/" + path, data)
        return buffer.getvalue(), sorted(set(self.issues))

    def validate_files(self, files):
        ids = {}
        for path, raw in files.items():
            if path.endswith((".xhtml", ".svg")):
                doc = parse_xml(raw)
                anchors = [el.get("id") for el in doc.iter() if el.get("id")]
                duplicate = [key for key, count in Counter(anchors).items() if count > 1]
                if duplicate:
                    raise BookError("导出中存在重复锚点：" + path + " / " + ", ".join(duplicate[:5]))
                ids[path] = set(anchors)
        for path, raw in files.items():
            if not path.endswith((".xhtml", ".svg")):
                continue
            for el in parse_xml(raw).iter():
                for attr, ref in el.attrib.items():
                    if local(attr) not in {"src", "href", "poster"} or not ref:
                        continue
                    target, fragment = resolve(path, ref)
                    if target is None:
                        continue
                    if target not in files:
                        self.issues.append("目标文件不存在：" + target)
                    elif fragment and target in ids and fragment not in ids[target]:
                        self.issues.append("目标锚点不存在：" + target + "#" + fragment)
