"""Transactional project editing; revisions, review, export and backup."""
from __future__ import annotations

import copy
import hashlib
import editing
import io
import json
import re
import shutil
import threading
import uuid
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from books import (BUILTIN_TEMPLATE_NAME, BookError, Renderer, atomic_json, builtin_template_epub,
                   checked_zip, completion_status_label, effective_segments, import_source, is_info_node, node,
                   normalize_completion_status, parse_xml, safe_external_url, safe_path, text_of, uid, walk)


def now():
    return datetime.now(timezone.utc).isoformat()


def new_state(title="未命名作品"):
    return {"schema": 1, "id": str(uuid.uuid4()), "revision": 0, "confirmed_revision": None,
            "created": now(), "updated": now(),
            "metadata": {"title": title, "author": "", "description": "", "language": "zh-CN",
                         "source_url": "", "status": "unknown"},
            "template": None, "sources": [], "tree": [], "cover": {"kind": "none"},
            "style": {"indent": None, "line_height": None, "paragraph_gap": None, "heading_align": "template", "use_fonts": True}}


def is_confirmed(state):
    revision = state.get('confirmed_revision')
    return type(revision) is int and revision == state['revision']


def export_status(doc):
    if is_confirmed(doc['state']):
        return 'ready'
    # History can explain an invalidation on older shelves, never authorize export.
    if doc.get('previously_confirmed') or doc['state'].get('confirmed_revision') is not None:
        return 'changed'
    for stack in ('undo', 'redo'):
        if any(is_confirmed(previous) for previous in doc[stack]):
            return 'changed'
    return 'pending'


def advance_revision(doc, state):
    # Undo can remove the last evidence of confirmation from the bounded history.
    if export_status(doc) != 'pending':
        doc['previously_confirmed'] = True
    state['revision'] = doc['state']['revision'] + 1
    state['confirmed_revision'] = None
    state['updated'] = now()


def display_title(state):
    target = ' · ' + state['target_title'] if state.get('target_title') else ''
    return state['metadata']['title'] + target + state.get('edition', '')


def epub_name(title, pid):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', title)
    if len(name.encode('utf-8')) > 220:
        name = name.encode('utf-8')[:206].decode('utf-8', 'ignore') + '-' + pid[:8]
    return name + '.epub'


def source_cover(source):
    return {'kind': 'source', 'source_id': source['id']}


def summary(source):
    return {key: source[key] for key in ("id", "filename", "title", "author", "format", "file_hash", "warnings")}


def locate(nodes, node_id):
    for i, n in enumerate(nodes):
        if n["id"] == node_id:
            return nodes, i, n
        found = locate(n["children"], node_id)
        if found:
            return found
    return None


def title_value(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500 or any(ord(c) < 32 for c in value):
        raise BookError("标题不能为空，不能含控制字符，且不能超过 500 字。")
    return value.strip()


class Projects:
    BLOCKING_EXPORT_ISSUES = (
        "资源缺失：",
        "目标文件不存在：",
        "目标锚点不存在：",
        "内部链接目标未收录：",
        "内部链接锚点未收录：",
    )

    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock = threading.RLock()
        self.report_cache = {}

    def directory(self, project_id):
        if not re.fullmatch(r"[a-f0-9-]{36}", project_id):
            raise BookError("无效的项目编号。")
        return self.root / project_id

    def load(self, project_id):
        path = self.directory(project_id) / "project.json"
        if not path.exists():
            raise BookError("项目不存在。")
        doc = json.loads(path.read_text("utf-8"))
        if doc['state']['id'] != project_id:
            raise BookError('项目编号与所在目录不符。')
        return doc

    def save(self, doc):
        atomic_json(self.directory(doc["state"]["id"]) / "project.json", doc)

    def create(self, title="未命名作品"):
        with self.lock:
            doc = {"state": new_state(title_value(title)), "undo": [], "redo": [], "events": []}
            self.save(doc)
            return self.view(doc)

    def create_from_txt(self, data, filename):
        if Path(filename).suffix.lower() != '.txt':
            raise BookError('请选择 TXT 文件。')
        return self.create_from_file(data, filename)

    def create_from_file(self, data, filename, *, preserve_text=False):
        """Create a project using the built-in template and imported outline."""
        name = Path(str(filename).replace("\\", "/")).name
        if Path(name).suffix.lower() not in {".txt", ".epub"}:
            raise BookError("请选择 TXT 或 EPUB 文件。")
        with self.lock:
            state = self.create(title_value(Path(name).stem[:200] or "未命名"))
            pid = state["id"]
            try:
                state = self.upload(pid, builtin_template_epub(), BUILTIN_TEMPLATE_NAME, "template", state["revision"])
                state = self.upload(pid, data, name, "source", state["revision"], preserve_text=preserve_text)
                source = self.catalog(pid, state["sources"][0]["id"])
                values = {"title": source["title"]}
                info = source.get('metadata', {})
                if re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', info.get('language', '')):
                    values['language'] = info['language']
                if info.get('description'):
                    values['description'] = info['description'].replace('\r', '')
                if safe_external_url(info.get('source_url', '')):
                    values['source_url'] = safe_external_url(info['source_url'])
                if normalize_completion_status(info.get('status', '')) != 'unknown':
                    values['status'] = normalize_completion_status(info['status'])
                if source["author"]:
                    values["author"] = source["author"]
                operations = [{"op": "metadata", "values": values}]
                root = state["tree"][0]
                if not root["segments"]:
                    # The file name layer duplicates the book title, so chapters go straight to the top level.
                    operations.insert(0, {"op": "ungroup", "id": root["id"]})
                self.edit(pid, state["revision"], operations, description="从文件创建作品")
                doc = self.load(pid)
                if preserve_text and source.get('reading_order'):
                    owners = {cid: n['id'] for n, _ in walk(doc['state']['tree']) for cid in n['segments']}
                    doc['state']['reading_order'] = list(dict.fromkeys(owners[c] for c in source['reading_order']))
                if source.get('extra_dc'):
                    doc['state']['extra_dc'] = source['extra_dc']
                if source.get('cover') in source['resources']:
                    doc['state']['cover'] = source_cover(source)
                # Setup steps are not meant to be undone one by one.
                doc["undo"], doc["redo"] = [], []
                self.save(doc)
            except Exception:
                shutil.rmtree(self.directory(pid), ignore_errors=True)
                raise
            return self.get(pid)

    def list(self, *, deleted=False):
        with self.lock:
            result = []
            root = self.root / '.trash' if deleted else self.root
            for path in root.glob("*/project.json"):
                try:
                    s = json.loads(path.read_text("utf-8"))["state"]
                    if s['id'] != path.parent.name:
                        continue
                    result.append({"id": s["id"], "title": display_title(s), "updated": s["updated"], "revision": s["revision"],
                                   "author": s["metadata"]["author"], "cover": s["cover"]["kind"] != "none",
                                   "chapters": sum(bool(n["segments"]) and not is_info_node(n) for n, ok in walk(s["tree"]) if ok)})
                except (ValueError, KeyError, OSError):
                    continue
            return sorted(result, key=lambda s: s["updated"], reverse=True)

    def remove_to_trash(self, project_id, revision):
        """Hide one project by its opaque identity; keep it recoverable on disk."""
        with self.lock:
            source = self.directory(project_id)
            if not (source / "project.json").is_file():
                raise BookError("项目不存在或已删除。")
            self.require_revision(self.load(project_id)['state'], revision)
            trash = self.root / ".trash"
            trash.mkdir(mode=0o700, exist_ok=True)
            target = trash / project_id
            if target.exists():
                raise BookError("此项目已有待恢复的删除记录，请先恢复后重试。")
            source.rename(target)
            self.report_cache.pop(project_id, None)
            return {"id": project_id}

    def restore_from_trash(self, project_id):
        with self.lock:
            trash = self.root / ".trash" / project_id
            target = self.directory(project_id)
            if not (trash / "project.json").is_file():
                raise BookError("恢复记录不存在或已恢复。")
            if target.exists():
                raise BookError("书架上已有此项目，无法覆盖。")
            trash.rename(target)
            return {"id": project_id}

    def catalog(self, project_id, source_id):
        if not re.fullmatch(r"b[a-f0-9]{16}", source_id):
            raise BookError("无效来源编号。")
        return json.loads((self.directory(project_id) / "sources" / source_id / "source.json").read_text("utf-8"))

    def change_token(self, project_id):
        path = self.directory(project_id) / "project.json"
        try:
            info = path.stat()
        except FileNotFoundError as exc:
            raise BookError("项目不存在。") from exc
        return f"{info.st_mtime_ns:x}-{info.st_size:x}"

    def view(self, doc):
        state = copy.deepcopy(doc["state"])
        state["metadata"].setdefault("source_url", "")
        state["metadata"]["status"] = normalize_completion_status(state["metadata"].get("status", ""))
        state["change_token"] = self.change_token(state["id"])
        state["can_undo"], state["can_redo"] = bool(doc["undo"]), bool(doc["redo"])
        state["events"] = doc["events"][-30:]
        state.pop("collection_hashes", None)
        state.pop("restored_cleanup", None)
        state["template_details"] = None
        counts = {}
        for source in state["sources"]:
            cat = self.catalog(state["id"], source["id"])
            counts.update({cid: {"chars": s["chars"], "images": s["images"]} for cid, s in effective_segments(cat, state).items()})
        if state["template"]:
            cat = self.catalog(state["id"], state["template"]["source_id"])
            state["template_details"] = {"filename": cat["filename"], "samples": [{"id": s["id"], "label": s["label"]} for s in cat["samples"]],
                                         "cover_available": bool(cat["cover"]), "warnings": cat["warnings"]}
        state.pop("pieces", None)
        state["segment_counts"] = counts
        return state

    def get(self, project_id):
        with self.lock:
            view = self.view(self.load(project_id))
            try:
                bookmark = json.loads((self.directory(project_id) / 'bookmark.json').read_bytes())
                if isinstance(bookmark, str):
                    view['bookmark'] = bookmark
            except (OSError, ValueError):
                pass  # Older shelves and unreadable bookmarks still open normally.
            return view

    def bookmark(self, project_id, node_id):
        # Progress follows trash/restore without changing revisions, undo or shelf order.
        with self.lock:
            tree = self.load(project_id)['state']['tree']
            if not any(enabled and n['segments'] and n['id'] == node_id for n, enabled in walk(tree)):
                raise BookError('请选择当前项目中已纳入的章节。')
            atomic_json(self.directory(project_id) / 'bookmark.json', node_id)
            return {'bookmark': node_id}

    def require_revision(self, state, revision):
        if type(revision) is not int or revision != state["revision"]:
            raise BookError("项目已发生变化。请刷新后基于最新目录重新操作。")

    def commit(self, doc, state, description, actor="user"):
        previous = doc["state"]
        if 'reading_order' in state:
            def outline(book):
                return [(n['id'], enabled) for n, enabled in walk(book['tree'])]
            if outline(previous) != outline(state):
                state.pop('reading_order')
        self.validate(state)
        advance_revision(doc, state)
        doc["undo"] = (doc["undo"] + [previous])[-40:]
        doc["redo"] = []
        doc["state"] = state
        event = {"revision": state["revision"], "description": description, "actor": actor, "time": now()}
        doc["events"].append(event)
        doc["events"] = doc["events"][-100:]
        self.save(doc)
        self.report_cache.pop(state["id"], None)
        return self.view(doc)

    def validate(self, state):
        title_value(state["metadata"]["title"])
        if 'target_title' in state:
            title_value(state['target_title'])
        all_ids, all_segments = set(), set()
        valid_segments = {}
        for src in state["sources"]:
            cat = self.catalog(state["id"], src["id"])
            for original in cat["segments"]:
                parts = state.get("pieces", {}).get(original, [cat["segments"][original]])
                if not parts:
                    raise BookError("章节缺少正文。")
                for piece in parts:
                    cid = piece["id"]
                    if (not re.fullmatch(r"c[a-f0-9]{16}", cid) or cid in valid_segments
                            or piece.get("origin", cid) != original):
                        raise BookError("章节来源无效。")
                    valid_segments[cid] = src["id"]
        def visit(nodes, depth=0):
            if depth > 30 or not isinstance(nodes, list):
                raise BookError("目录层级不能超过 30 层。")
            for n in nodes:
                nid = n["id"]
                if not re.fullmatch(r"n[a-f0-9]{16}", nid) or nid in all_ids:
                    raise BookError("目录包含无效或重复节点。")
                all_ids.add(nid)
                title_value(n["title"])
                if "style" in n:
                    self.apply_op({"style": {}}, {"op": "style", "values": n["style"]})
                if n.get("body_title") is not None:
                    title_value(n["body_title"])
                if type(n["included"]) is not bool:
                    raise BookError("无效的纳入状态。")
                for cid in n["segments"]:
                    if cid not in valid_segments or cid in all_segments:
                        raise BookError("存在重复正文或无法定位的正文。")
                    all_segments.add(cid)
                if n.get("alias") and n["alias"] not in valid_segments:
                    raise BookError("目录别名引用了不存在的正文。")
                visit(n["children"], depth + 1)
        visit(state["tree"])
        if set(valid_segments) != all_segments:
            raise BookError("有源内容未在目录中登记。应使用“排除”保留记录，不能直接删除正文。")
        if len(all_ids) > 15000:
            raise BookError("单项目目录节点不能超过 15000 个。")

    def upload(self, project_id, data, filename, mode, revision, include=False, *, preserve_text=False):
        with self.lock:
            doc = self.load(project_id)
            self.require_revision(doc["state"], revision)
            state = copy.deepcopy(doc["state"])
            if mode in {"cover", "cover_asset"}:
                if data.startswith(b"\x89PNG\r\n\x1a\n"):
                    suffix, media = ".png", "image/png"
                elif data.startswith(b"\xff\xd8\xff"):
                    suffix, media = ".jpg", "image/jpeg"
                else:
                    raise BookError("封面请选择 PNG 或 JPEG 图片。")
                if len(data) > 15 * 1024 * 1024:
                    raise BookError("封面大小不能超过 15 MB。")
                path = "covers/" + uid() + suffix
                target = self.directory(project_id) / path
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(data)
                state["uploaded_cover"] = {"kind": "custom", "path": path, "media": media, "filename": filename}
                if mode == 'cover_asset':
                    return self.commit(doc, state, '上传备用封面')
                state['cover'] = state['uploaded_cover'].copy()
                return self.commit(doc, state, "设置自定义封面")
            if mode not in {"template", "source"}:
                raise BookError("未知导入方式。")
            if mode == "template" and Path(filename).suffix.lower() != ".epub":
                raise BookError("模板必须是 EPUB 文件。")
            if mode == "source" and not state["template"]:
                template = import_source(builtin_template_epub(), BUILTIN_TEMPLATE_NAME, self.directory(project_id))
                state['template'] = dict(source_id=template['id'], sample_id=template['default_sample'], include_content=False)
            digest = hashlib.sha256(data).hexdigest()
            existing = next((s for s in state["sources"] if s["file_hash"] == digest), None)
            if existing and mode == "source":
                raise BookError("该文件的正文已经在项目中，无需重复导入。")
            source = self.catalog(project_id, existing["id"]) if existing else import_source(
                data, filename, self.directory(project_id), preserve_text=preserve_text)
            if mode == "template":
                state["template"] = {"source_id": source["id"], "sample_id": source["default_sample"], "include_content": include or bool(existing)}
                if state["cover"].get("kind") == "template" and not source.get("cover"):
                    state["cover"] = {"kind": "none"}
            if (mode == "source" or include) and not existing:
                state["sources"].append(summary(source))
                state["tree"].extend(copy.deepcopy(source["tree"]))
            return self.commit(doc, state, ("选择模板：" if mode == "template" else "导入：") + filename)

    def apply_op(self, state, op):
        kind = op.get("op")
        if kind in {"rename", "move", "include", "ungroup", "paragraphs", "format", "split", "merge", "volume", "chapter_style"}:
            found = locate(state["tree"], op.get("id"))
            if not found:
                raise BookError("目标目录节点不存在。")
            siblings, index, n = found
        if kind == "paragraphs":
            editing.edit_blocks(Renderer(self.directory(state['id']), state), state, n, op['changes'])
        elif kind == "format":
            editing.format_blocks(Renderer(self.directory(state['id']), state), state, n, op)
        elif kind == "split":
            return editing.split(Renderer(self.directory(state['id']), state), state, siblings, index,
                                 op['line'], op.get('offset', 0))
        elif kind == "merge":
            editing.merge(siblings, index, op['next'])
        elif kind == "volume":
            return editing.volume(siblings, index, op['last'], title_value(op['title']))
        elif kind == "chapter_style":
            local_style = n.setdefault('style', {})
            self.apply_op({'style': local_style}, {'op': 'style', 'values': op['values']})
        elif kind == "rename":
            n["title"] = title_value(op.get("title"))
            if op.get("sync_body", False):
                n["body_title"] = n["title"]
        elif kind == "move":
            parent_id = op.get("parent_id")
            descendants = {item["id"] for item, _ in walk([n])}
            if parent_id in descendants:
                raise BookError("不能把节点移动到自身或子节点下面。")
            siblings.pop(index)
            if parent_id:
                parent = locate(state["tree"], parent_id)
                if not parent:
                    raise BookError("目标分组不存在。")
                destination = parent[2]["children"]
            else:
                destination = state["tree"]
            position = op.get("index", len(destination))
            if type(position) is not int or position < 0 or position > len(destination):
                raise BookError("目标位置超出范围；index 是移除节点后的零起始位置。")
            destination.insert(position, n)
        elif kind == "include":
            if type(op.get("included")) is not bool:
                raise BookError("纳入状态必须是 true/false。")
            n["included"] = op["included"]
        elif kind == "group":
            new_node = node(title_value(op.get("title")))
            parent_id = op.get("parent_id")
            parent = locate(state["tree"], parent_id) if parent_id else None
            if parent_id and not parent:
                raise BookError("父节点不存在。")
            destination = parent[2]["children"] if parent else state["tree"]
            destination.insert(min(max(int(op.get("index", len(destination))), 0), len(destination)), new_node)
            return new_node["id"]
        elif kind == "ungroup":
            if n["segments"] or n.get("alias"):
                raise BookError("该节点包含正文，不能移除分组层级。")
            if not n["included"]:
                for child in n["children"]:
                    child["included"] = False
            siblings[index:index + 1] = n["children"]
        elif kind == "metadata":
            values = op.get("values", {})
            for key, value in values.items():
                if key not in {"title", "author", "description", "language", "source_url", "status"} or not isinstance(value, str):
                    raise BookError("无效的书籍信息字段。")
                limit = 15000 if key == "description" else 2000 if key == "source_url" else 500
                if len(value) > limit or any(ord(c) < 32 and c not in "\n\t" for c in value):
                    raise BookError("书籍信息过长或包含无效字符。")
                if key == "title":
                    value = title_value(value)
                elif key == "language" and not re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", value):
                    raise BookError("语言格式应为 zh-CN、en 等。")
                elif key == "source_url":
                    cleaned = value.strip()
                    if cleaned:
                        safe = safe_external_url(cleaned)
                        if not safe:
                            raise BookError("原文链接仅支持 http:// 或 https:// 公开网址。")
                        value = safe
                    else:
                        value = ""
                elif key == "status":
                    value = normalize_completion_status(value)
                state["metadata"][key] = value
        elif kind == "style":
            for key, value in op.get("values", {}).items():
                if key in {"indent", "line_height", "paragraph_gap"}:
                    lower, upper = {"indent": (0, 8), "line_height": (1, 4), "paragraph_gap": (0, 5)}[key]
                    if value is not None and (type(value) not in {int, float} or not lower <= value <= upper):
                        raise BookError("样式数值超出范围：" + key)
                elif key == "heading_align":
                    if value not in {"template", "left", "center", "right"}:
                        raise BookError("标题对齐方式无效。")
                elif key == "use_fonts":
                    if type(value) is not bool:
                        raise BookError("字体开关无效。")
                else:
                    raise BookError("不支持的样式字段：" + key)
                state["style"][key] = value
        elif kind == "sample":
            if not state["template"]:
                raise BookError("尚未选择模板。")
            cat = self.catalog(state["id"], state["template"]["source_id"])
            if op.get("sample_id") not in {s["id"] for s in cat["samples"]}:
                raise BookError("模板样式样本不存在。")
            state["template"]["sample_id"] = op["sample_id"]
        elif kind == "cover":
            if op.get('kind') == 'uploaded' and state.get('uploaded_cover'):
                state['cover'] = state['uploaded_cover'].copy()
                return
            if op.get("kind") not in {"none", "template"}:
                raise BookError("无效的封面设置。")
            if op["kind"] == "template":
                if not state["template"] or not self.catalog(state["id"], state["template"]["source_id"]).get("cover"):
                    raise BookError("模板没有可识别的封面图片。")
            state["cover"] = {"kind": op["kind"]}
        else:
            raise BookError("不支持的操作：" + str(kind))

    def edit(self, project_id, revision, operations, description="调整项目", guards=None, request_id=None):
        if not isinstance(operations, list) or not 1 <= len(operations) <= 500:
            raise BookError("每次需提交 1–500 项操作。")
        with self.lock:
            doc = self.load(project_id)
            if request_id is not None:
                if not isinstance(request_id, str) or not re.fullmatch('[0-9a-f]{32}', request_id):
                    raise BookError('无效的保存请求编号。')
                payload = json.dumps([request_id, revision, operations, description, guards], sort_keys=True)
                fingerprint = hashlib.sha256(payload.encode()).hexdigest()
                receipt = doc.get('last_edit', {})
                if (receipt.get('fingerprint') == fingerprint
                        and receipt['revision'] == doc['state']['revision']):
                    return dict(self.view(doc), created_ids=receipt['created_ids'])
            self.require_revision(doc["state"], revision)
            if guards is not None:
                if not isinstance(guards, dict):
                    raise BookError("无效的草稿字段检查。")
                for section, fields in guards.items():
                    if section not in {"metadata", "style"} or not isinstance(fields, dict):
                        raise BookError("无效的草稿字段检查。")
                    for field, original in fields.items():
                        if field not in doc["state"][section] or doc["state"][section][field] != original:
                            raise BookError("草稿中的字段已被其他操作修改，请核对当前值后再保存。")
            state = copy.deepcopy(doc["state"])
            created = []
            for op in operations:
                new_id = self.apply_op(state, op)
                if new_id:
                    created.append(new_id)
            if request_id is not None:
                # One atomic commit covers the draft and its reply, even across engine restarts.
                doc['last_edit'] = dict(fingerprint=fingerprint, revision=revision + 1, created_ids=created)
            result = self.commit(doc, state, description[:500])
            result["created_ids"] = created
            return result

    def undo(self, project_id, revision, redo=False):
        with self.lock:
            doc = self.load(project_id)
            self.require_revision(doc["state"], revision)
            source, dest = ("redo", "undo") if redo else ("undo", "redo")
            if not doc[source]:
                raise BookError("没有可" + ("重做" if redo else "撤销") + "的操作。")
            current = doc["state"]
            replacement = doc[source][-1]
            if replacement['id'] != project_id:
                raise BookError('历史记录与当前项目编号不符。')
            advance_revision(doc, replacement)
            doc[source].pop()
            doc[dest].append(current)
            doc["state"] = replacement
            doc["events"].append({"revision": replacement["revision"], "description": "重做" if redo else "撤销", "actor": "user", "time": now()})
            self.save(doc)
            self.report_cache.pop(project_id, None)
            return self.view(doc)

    def report(self, project_id):
        with self.lock:
            state = self.load(project_id)["state"]
            cached = self.report_cache.get(project_id)
            if cached and cached["revision"] == state["revision"]:
                return copy.deepcopy(cached)
            renderer = Renderer(self.directory(project_id), state)
            nodes = list(walk(state["tree"]))
            active = {cid for n, enabled in nodes if enabled for cid in n["segments"]}
            per_source = []
            warnings, errors, duplicate_groups = [], [], []
            hashes = {}
            source_order = list(dict.fromkeys(n["source_id"] for n, _ in nodes if n["source_id"]))
            ordered_sources = sorted(state["sources"], key=lambda src: source_order.index(src["id"]) if src["id"] in source_order else len(source_order))
            for source in ordered_sources:
                cat = renderer.sources[source["id"]]
                segments = list(cat["segments"].values())
                kept = [s for s in segments if s["id"] in active]
                per_source.append({"id": source["id"], "filename": source["filename"], "total": len(segments), "included": len(kept),
                                   "excluded": len(segments) - len(kept), "chars": sum(s["chars"] for s in kept), "images": sum(s["images"] for s in kept)})
                warnings.extend(cat["warnings"])
                for seg in kept:
                    if seg["chars"] > 30:
                        hashes.setdefault(seg["hash"], []).append({"title": seg["title"], "source": source["filename"], "preview": seg["preview"], "node_id": renderer.owner[seg["id"]]})
            duplicate_groups = [group for group in hashes.values() if len(group) > 1]
            # Numbering checks are scoped to siblings, never across books/volumes.
            def check_numbering(siblings):
                seen = {}
                previous = None
                for n in siblings:
                    if not n["included"]:
                        continue
                    match = re.search(r"第\s*(\d+)\s*[章回话]", n["title"])
                    if match:
                        number = int(match[1])
                        if number in seen:
                            warnings.append("同组章节重号：" + seen[number] + " / " + n["title"])
                        if previous is not None and number > previous + 1:
                            warnings.append("可能缺章：" + str(previous) + " → " + str(number) + "（" + n["title"] + "）")
                        if previous is not None and number < previous:
                            warnings.append("同组章节可能倒序：" + n["title"])
                        previous, seen[number] = number, n["title"]
                    check_numbering(n["children"])
            check_numbering(state["tree"])
            if not state["template"]:
                errors.append("尚未选择模板。")
            if not active:
                errors.append("尚未纳入正文。")
            if not errors:
                try:
                    _, issues = renderer.build()
                    warnings.extend(issues)
                    # Broken local links are blocking, because output would be incomplete.
                    errors.extend(i for i in issues if i.startswith(self.BLOCKING_EXPORT_ISSUES))
                except (BookError, OSError) as exc:
                    errors.append(str(exc))
            result = {"revision": state["revision"], "sources": per_source, "warnings": sorted(set(warnings)), "errors": sorted(set(errors)),
                      "duplicates": duplicate_groups, "excluded": [{"id": n["id"], "title": n["title"]} for n, _ in nodes if not n["included"]],
                      "chapters": renderer.chapter_count, "chars": sum(s["chars"] for s in per_source), "images": sum(s["images"] for s in per_source)}
            self.report_cache[project_id] = copy.deepcopy(result)
            return result

    def confirm(self, project_id, revision):
        with self.lock:
            doc = self.load(project_id)
            self.require_revision(doc["state"], revision)
            report = self.report(project_id)
            if report["errors"]:
                raise BookError("请先处理核对报告中的错误：" + "；".join(report["errors"][:5]))
            doc["state"]["confirmed_revision"] = revision
            self.save(doc)
            return self.view(doc)

    def export_statuses(self, project_ids):
        """Read just the selected projects without building or confirming any book."""
        if not isinstance(project_ids, list) or not all(isinstance(pid, str) for pid in project_ids):
            raise BookError("请选择要导出的书籍。")
        results = []
        for pid in dict.fromkeys(project_ids):
            try:
                with self.lock:
                    doc = self.load(pid)
                state = doc['state']
                results.append(dict(id=pid, title=display_title(state), author=state['metadata']['author'],
                                    revision=state['revision'], export_status="ready"))
            except BookError as exc:
                results.append(dict(id=pid, error=str(exc)))
            except (OSError, ValueError, TypeError, KeyError):
                results.append(dict(id=pid, error="无法读取书稿，请检查项目文件。"))
        return results

    def render_export(self, project_id, revision):
        with self.lock:
            state = self.load(project_id)["state"]
            self.require_revision(state, revision)
            data, issues = Renderer(self.directory(project_id), state).build()
            blocking = sorted({i for i in issues if i.startswith(self.BLOCKING_EXPORT_ISSUES)})
            if blocking:
                raise BookError("书稿存在阻止导出的结构或资源错误：" + "；".join(blocking[:5]))
            return data, epub_name(display_title(state), project_id)

    def render_exports(self, project_ids, revisions=None):
        """Render a bounded batch from stable shelf IDs, isolating each book's failure."""
        if not isinstance(project_ids, list) or not project_ids or len(project_ids) > 100:
            raise BookError("请选择 1 至 100 本书进行导出。")
        if revisions is not None and not isinstance(revisions, dict):
            raise BookError("导出版本无效，请重新选择书籍。")
        results = []
        seen = set()
        for project_id in project_ids:
            if not isinstance(project_id, str) or project_id in seen:
                continue
            seen.add(project_id)
            try:
                revision = (self.load(project_id)['state']['revision'] if revisions is None
                            else revisions.get(project_id))
                data, name = self.render_export(project_id, revision)
                results.append(dict(id=project_id, name=name, data=data, error=""))
            except Exception as exc:
                results.append(dict(id=project_id, name="", data=b"", error=str(exc) or "导出失败。"))
        return results

    def export(self, project_id, revision):
        with self.lock:
            data, name = self.render_export(project_id, revision)
            target = self.directory(project_id) / "exports" / ("r" + str(revision) + "-" + name)
            target.parent.mkdir(exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
            return data, name

    def preview(self, project_id, node_id):
        with self.lock:
            state = self.load(project_id)["state"]
            return Renderer(self.directory(project_id), state).preview(node_id)

    def bundle(self, project_id):
        with self.lock:
            doc = self.load(project_id)
            output = io.BytesIO()
            # A portable project contains current source data, never API settings or chat requests.
            source_ids = {s["id"] for s in doc["state"]["sources"]}
            if doc["state"]["template"]:
                source_ids.add(doc["state"]["template"]["source_id"])
            with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
                portable = dict(doc['state'])
                portable.pop('restored_cleanup', None)
                z.writestr("state.json", json.dumps(portable, ensure_ascii=False))
                for sid in source_ids:
                    root = self.directory(project_id) / "sources" / sid
                    catalog = self.catalog(project_id, sid)
                    current = effective_segments(catalog, doc['state'])
                    # Old edits live alongside the source for local undo. Never include
                    # superseded pieces or arbitrary files in a portable backup.
                    segments = set(catalog['segments']) | set(current)
                    for path in root.rglob("*"):
                        relative = path.relative_to(root)
                        if path.is_file() and (relative.as_posix() == 'source.json'
                                or relative.parts[0] == 'assets'
                                or (relative.parent.as_posix() == 'segments' and path.stem in segments
                                    and path.suffix == '.xhtml')):
                            z.write(path, path.relative_to(self.directory(project_id)).as_posix())
                for name in {c["path"] for c in (doc['state']['cover'], doc['state'].get('uploaded_cover', {}))
                             if c.get('kind') == 'custom'}:
                    z.write(self.directory(project_id) / safe_path(name), name)
            return output.getvalue()

    def restore(self, data):
        with self.lock:
            z = checked_zip(data)
            try:
                state = json.loads(z.read("state.json"))
                if state.get("schema") != 1:
                    raise BookError("不支持的项目文件版本。")
                if 'edition' in state and not re.fullmatch(r' · 迁移版(?: [1-9][0-9]*)?', state['edition']):
                    raise BookError('无效的版本名称。')
                state["id"] = str(uuid.uuid4())
                state["revision"], state["confirmed_revision"], state["updated"] = 0, None, now()
                directory = self.directory(state["id"])
                directory.mkdir()
                for info in z.infolist():
                    if info.is_dir() or info.filename == "state.json":
                        continue
                    path = safe_path(info.filename)
                    if not re.match(r"^(sources/b[a-f0-9]{16}/|covers/[a-f0-9]{16}\.(png|jpg)$)", path):
                        raise BookError("项目文件包含不支持的路径。")
                    target = directory / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(z.read(info))
                # Validate all resource and content paths before any preview or rendering.
                source_ids = {s["id"] for s in state["sources"]}
                if state["template"]:
                    source_ids.add(state["template"]["source_id"])
                for sid in source_ids:
                    cat = self.catalog(state["id"], sid)
                    if cat['id'] != sid:
                        raise BookError('来源编号不一致。')
                    for path in cat["resources"]:
                        safe_path(path)
                    for cid in cat["segments"]:
                        if not re.fullmatch(r"c[a-f0-9]{16}", cid):
                            raise BookError("无效正文编号。")
                    for sample in cat.get("samples", []):
                        safe_path(sample["path"])
                        for path in sample["css"]:
                            safe_path(path)
                        if sample["heading_tag"] not in {"p", "h1", "h2", "h3", "h4", "h5", "h6"}:
                            raise BookError("无效的模板标题标签。")
                        if any(w["tag"] not in {"div", "section", "article", "main"} for w in sample.get("wrappers", [])):
                            raise BookError("无效的模板容器。")
                if state['cover'].get('kind') == 'source' and state['cover'].get('source_id') not in {s['id'] for s in state['sources']}:
                    raise BookError('封面来源不在项目中。')
                if state['cover'].get('kind') not in ('custom', 'template', 'none', 'source') or (
                        'uploaded_cover' in state and state['uploaded_cover'].get('kind') != 'custom'):
                    raise BookError('无效的封面设置。')
                for cover in [state['cover'], state.get('uploaded_cover', {})]:
                    if cover.get('kind') == 'custom' and (cover.get('media') not in ('image/png', 'image/jpeg')
                            or not re.fullmatch(r"covers/[a-f0-9]{16}\.(png|jpg)", cover.get('path', ''))):
                        raise BookError("无效封面路径。")
                self.validate(state)
                state["metadata"].setdefault("source_url", "")
                state["metadata"].setdefault("status", "unknown")
                self.apply_op(state, {"op": "metadata", "values": state["metadata"].copy()})
                self.apply_op(state, {"op": "style", "values": state["style"].copy()})
                doc = {"state": state, "undo": [], "redo": [], "events": []}
                self.save(doc)
                return self.view(doc)
            except (KeyError, TypeError, ValueError, OSError) as exc:
                if isinstance(exc, BookError):
                    raise
                raise BookError("项目文件不完整或格式错误：" + str(exc)) from exc

    def read_chapter(self, project_id, node_id):
        with self.lock:
            state = self.load(project_id)['state']
            found = locate(state['tree'], node_id)
            if not found:
                raise BookError('章节不存在。')
            view = Renderer(self.directory(project_id), state)
            rows = editing.rows(view, found[2])
            payload = {'id': node_id, 'revision': state['revision'], 'title': found[2]['title'],
                       'rows': rows, 'text': '\n'.join(row['text'] for row in rows)}
            if is_info_node(found[2], view.segments):
                meta = state['metadata']
                status_val = normalize_completion_status(meta.get('status', ''))
                payload['is_info'] = True
                payload['info'] = {
                    'title': str(meta.get('title') or '').strip(),
                    'author': str(meta.get('author') or '').strip() or '未知',
                    'raw_author': str(meta.get('author') or '').strip(),
                    'source_url': safe_external_url(meta.get('source_url', '')),
                    'chapter_count': view.chapter_count,
                    'status': status_val,
                    'status_label': completion_status_label(status_val),
                    'description': str(meta.get('description') or '').strip(),
                }
            return payload

    def export_text(self, project_id, revision):
        with self.lock:
            state = self.load(project_id)['state']
            self.require_revision(state, revision)
            view = Renderer(self.directory(project_id), state)
            if not view.owner:
                raise BookError('没有纳入任何正文。')
            meta = state['metadata']
            output = ['书名：' + meta['title']]
            if meta['author']:
                output.append('作者：' + meta['author'])
            for entry in view.active_nodes:
                if entry.get('alias') and not entry['segments']:
                    continue
                text = editing.plain_text(view.chapter(entry))
                if not text.startswith(entry['title']):
                    text = entry['title'] + '\n' + text
                output.append(text)
            return ('\n\n'.join(output) + '\n').encode(), re.sub(r'[\\/:*?"<>|]', '_', meta['title']) + '.txt'

    def cover_image(self, project_id):
        state = self.load(project_id)['state']
        root = self.directory(project_id)
        cover = state['cover']
        if cover['kind'] == 'custom':
            return (root / safe_path(cover['path'])).read_bytes(), cover['media']
        if cover['kind'] in {'template', 'source'}:
            sid = state['template']['source_id'] if cover['kind'] == 'template' else cover['source_id']
            src = self.catalog(project_id, sid)
            path = safe_path(src['cover'])
            media = src['resources'][path]
            if media in {'image/png', 'image/jpeg', 'image/webp', 'image/gif'}:
                return (root / 'sources' / sid / 'assets' / path).read_bytes(), media
        raise BookError('未设置可显示的封面。')

    def legacy_cleanup(self, project_id, jobs, known):
        """Match old jobs to adopted bodies and immutable source fingerprints, never to titles alone."""
        matches = {}
        for job in jobs.list():
            if job['project_id'] != project_id:
                continue
            for path in jobs.directory(job['id']).glob('*/result.json'):
                try:
                    result = json.loads(path.read_text('utf-8'))
                    # Current runs have source-specific records. An unapplied retry
                    # must never supply missing history for a pre-upgrade book.
                    if result.get('blockers') or 'removed' in result:
                        continue
                    removed = jobs.removed_text(path.parent, result)
                    rows = zip(result['chapters'], result['paths'], removed)
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                for (_, body), toc, items in rows:
                    if hashlib.sha256(body.strip().encode()).hexdigest() not in known:
                        continue
                    # The source importer fingerprint includes the displayed heading and omits whitespace.
                    page = jobs.core.epub_xhtml(jobs.core.epub_display_title(toc), body)
                    text = text_of(parse_xml(page).find('{*}body'))
                    digest = hashlib.sha256(re.sub(r'\s', '', text).encode()).hexdigest()
                    if matches.setdefault(digest, items) != items:
                        matches[digest] = None
        return matches

    def cleanup_records(self, state, jobs):
        project_id = state['id']
        known = set(state.get('collection_hashes', []))
        records, older = {}, []
        for source in state['sources']:
            sid = source['id']
            path = self.directory(project_id) / 'cleanup' / (sid + '.json')
            if path.is_file():
                records.update(json.loads(path.read_text('utf-8')))
            elif source['format'] == 'epub':
                older.append(sid)
        if older and len(records) < len(known):
            matches = self.legacy_cleanup(project_id, jobs, known)
            for sid in older:
                for cid, segment in self.catalog(project_id, sid)['segments'].items():
                    if segment['path'].startswith('OEBPS/chapter-') and segment['hash'] in matches:
                        records[cid] = copy.deepcopy(matches[segment['hash']])
        restored = set(state.get('restored_cleanup', []))
        for cid, items in records.items():
            for index, item in enumerate(items or []):
                item['id'] = f"{cid}-{index}-{item['key']}"
                item['restored'] = item['id'] in restored
        return records

    def cleanup_history(self, project_id, jobs):
        with self.lock:
            state = self.load(project_id)['state']
            records = self.cleanup_records(state, jobs)
            # Edits replace pieces, but their original segment IDs survive rename, move and merge.
            origins = {part['id']: cid for cid, parts in state.get('pieces', {}).items() for part in parts}
            missing = max(0, len(state.get('collection_hashes', [])) - len(records))
            chapters = []
            for node, _ in walk(state['tree']):
                groups = []
                for cid in node['segments']:
                    original = origins.get(cid, cid)
                    if original in records:
                        groups.append(records.pop(original))
                if groups:
                    chapters.append(dict(id=node['id'], title=node['title'], missing=None in groups,
                                         items=[item for group in groups if group for item in group]))
            return dict(revision=state['revision'], chapters=chapters, missing=missing)

    def restore_cleanup(self, project_id, revision, jobs, records, placement=None):
        """Commit one or more removals and their statuses in a single undoable revision."""
        if not isinstance(records, list) or not records or not all(isinstance(k, str) for k in records):
            raise BookError('请选择要恢复的原文。')
        if placement is not None and (len(records) != 1 or not isinstance(placement, dict)):
            raise BookError('请逐条选择插入位置。')
        with self.lock:
            doc = self.load(project_id)
            state = copy.deepcopy(doc['state'])
            restored_ids = set(state.get('restored_cleanup', []))
            requested = set(records) - restored_ids
            if not requested:
                return dict(book=self.view(doc), pending=[])
            history = self.cleanup_records(state, jobs)
            if not requested.issubset(r['id'] for group in history.values() for r in group or []):
                raise BookError('本书缺少所选采集记录，请重新打开噪声处理。')
            # A reply can be lost after committing the unambiguous part of a batch.
            # A retry of that revision may read the outcome, never apply stale positions.
            if doc['undo'] and doc['undo'][-1]['revision'] == revision:
                added = restored_ids - set(doc['undo'][-1].get('restored_cleanup', []))
                if added and added.issubset(records):
                    return dict(book=self.view(doc), pending=sorted(requested))
            self.require_revision(state, revision)
            renderer = Renderer(self.directory(project_id), state)
            owners = {cid: node for node, _ in walk(state['tree']) for cid in node['segments']}
            pending, restored = [], []
            for origin, items in history.items():
                selected = [r for r in items or [] if r['id'] in requested]
                if not selected:
                    continue
                pieces = [part['id'] for part in state.get('pieces', {}).get(origin, [])] or [origin]
                rows = editing.rows(renderer, {'segments': pieces})
                if not rows:
                    raise BookError('原章节已不可用，请核对当前书稿。')
                sid = renderer.segments[pieces[0]][0]
                path = renderer.directory / 'sources' / sid / 'segments' / (origin + '.xhtml')
                original = [text_of(el) for el in editing.blocks(parse_xml(path.read_bytes()))]
                current = [row['text'] for row in rows]
                anchors = editing.restoration_points(original, current, items) if len(pieces) == 1 else {}
                changes = []
                for item in selected:
                    if placement is not None:
                        at = placement.get('line')
                        if type(at) != int or not 0 <= at < len(rows):
                            raise BookError('请选择本章的插入位置。')
                        offset = placement.get('offset')
                    elif item['id'] in anchors:
                        at, offset = anchors[item['id']]
                    elif len(records) > 1:
                        pending.append(item['id'])
                        continue
                    else:
                        after = item['after']
                        return dict(placement=[dict(title=owners[row['cid']]['title'], text=row['text'],
                                                    inline=row['editable'] and not row['heading']) for row in rows],
                                    context=original[after:after + 2] if after is not None else [])
                    changes.append((rows[at]['index'], item['text'], offset))
                    restored.append(item['id'])
                # A split requires an explicit, single insertion. Automatic batches stay in one piece.
                if changes:
                    cid = rows[placement['line']]['cid'] if placement else pieces[0]
                    editing.restore_text(renderer, state, owners[cid], cid, changes)
            if not restored:
                return dict(book=self.view(doc), pending=pending)
            state.setdefault('restored_cleanup', []).extend(restored)
            return dict(book=self.commit(doc, state, '恢复采集原文'), pending=pending)

    def collect(self, project_id, revision, jobs, job_id, job_revision):
        """Adopt a reviewed plan atomically and remember previously imported bodies."""
        with self.lock, jobs.lock:
            doc = self.load(project_id)
            self.require_revision(doc['state'], revision)
            state = copy.deepcopy(doc['state'])
            job = jobs.get(job_id)
            if (job.get('project_id') != project_id or job['revision'] != job_revision
                    or job['status'] != 'ready' or job['blockers']):
                raise BookError('请先完成当前采集版本的校对，并处理阻止导入的问题。')
            path = jobs.directory(job_id) / job['result_run'] / 'result.json'
            result = json.loads(path.read_text('utf-8'))
            known = set(state.get('collection_hashes', []))
            chapters, adopted = [], []
            for index, (title, body) in enumerate(result['chapters']):
                digest = hashlib.sha256(body.strip().encode()).hexdigest()
                if digest not in known:
                    chapters.append((title, body))
                    adopted.append(index)
                    known.add(digest)
            if not chapters:
                return dict(self.view(doc), appended=0)
            state['collection_hashes'] = sorted(known)
            if not state['template']:
                template = import_source(builtin_template_epub(), BUILTIN_TEMPLATE_NAME, self.directory(project_id))
                state['template'] = dict(source_id=template['id'], sample_id=template['default_sample'], include_content=False)
            data = io.BytesIO()
            raw_meta = result.get('metadata', {})
            metadata = jobs.core.BookMetadata(
                title=str(raw_meta.get('title', '')).strip() or '未命名作品',
                author=str(raw_meta.get('author', '')).strip(),
                description=str(raw_meta.get('description', '')).strip(),
                source_url=safe_external_url(str(raw_meta.get('source_url') or job.get('url') or '')),
                status=normalize_completion_status(str(raw_meta.get('status', ''))),
            )
            is_new_book = not state['sources']
            has_info = any(is_info_node(n) for n, _ in walk(state['tree']))
            include_info = is_new_book and not has_info
            jobs.core.write_epub(data, metadata, chapters, include_info=include_info)
            source = import_source(data.getvalue(), metadata.title + '.epub', self.directory(project_id))
            # Generated EPUBs have one original segment per spine item. Skip the info
            # page so cleanup records stay aligned to actual chapters.
            removed = jobs.removed_text(path.parent, result)
            chapter_segments = [
                cid for cid, seg in source['segments'].items()
                if not seg.get('is_info') and not seg.get('path', '').endswith('book-info.xhtml')
            ]
            records = {cid: removed[index] for cid, index in zip(chapter_segments, adopted)}
            atomic_json(self.directory(project_id) / 'cleanup' / (source['id'] + '.json'), records)
            if is_new_book:
                updates = {}
                for key in ('title', 'author', 'description', 'source_url'):
                    val = getattr(metadata, key, '')
                    if val and not state['metadata'].get(key):
                        updates[key] = val
                if metadata.status != 'unknown' and normalize_completion_status(state['metadata'].get('status', '')) == 'unknown':
                    updates['status'] = metadata.status
                if updates:
                    self.apply_op(state, dict(op='metadata', values=updates))
                if state['metadata']['title'] == '未命名作品':
                    state['metadata']['title'] = title_value(metadata.title)
                state['tree'] = source['tree'][0]['children']
            else:
                updates = {}
                if metadata.source_url and not state['metadata'].get('source_url'):
                    updates['source_url'] = metadata.source_url
                current_status = normalize_completion_status(state['metadata'].get('status', ''))
                if metadata.status != 'unknown' and (current_status == 'unknown' or (current_status == 'ongoing' and metadata.status == 'completed')):
                    updates['status'] = metadata.status
                if updates:
                    self.apply_op(state, dict(op='metadata', values=updates))
                state['tree'].extend(source['tree'])
            state['sources'].append(summary(source))
            return dict(self.commit(doc, state, '采集网页 · ' + metadata.title), appended=len(chapters))
