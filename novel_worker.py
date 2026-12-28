#!/usr/bin/env python3
"""Run the existing novel parser in an isolated process, stopping at review."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from dataclasses import asdict
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from books import atomic_json
from novel_network import PublicFetcher


def load_core():
    here = Path(__file__).resolve().parent
    source = here / "novel_archiver.py"
    spec = importlib.util.spec_from_file_location("novel_archiver_core", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def capture_review(core, run_dir, metadata, chapters, **kwargs):
    candidates = list(kwargs.get("cleanup_candidates", []))
    decisions = kwargs.get("cleanup_decisions") or {}
    source = kwargs.get("source_chapters") or chapters
    resolved = core.position_author_notes(core.apply_cleanup_decisions(chapters, candidates, decisions))
    resolved, merge_reports = core.apply_merge_operations(resolved, kwargs.get("merge_operations", []))
    split_sources = {r.source_hint for r in kwargs.get("manual_requests") or []
                     if r.source_hint is not None and r.source_subindex is not None}
    self_reports = kwargs.pop("fetch_failures", [])
    reports = list(dict.fromkeys([*(kwargs.get("location_reports") or []), *self_reports, *merge_reports,
        *core.range_split_suggestion_reports(source, split_sources), *core.chapter_gap_reports(resolved)]))
    if len(resolved) > 15000 or not resolved:
        raise RuntimeError("章节数量超出范围，请分批处理。")
    if not metadata.title.strip() or len(metadata.title) > 200:
        raise RuntimeError("书名不能为空，且不能超过 200 字。")
    if not kwargs.get("imported_plan"):
        core.write_chapter_source_cache(run_dir / "source.json", metadata, source, candidates)
        core.write_chapter_plan(run_dir / "plan.txt", metadata, run_dir / "source.json",
            [title for title, _ in chapters], candidates, decisions, source_chapters=source, review_reports=reports)
    core.write_chapter_preview(run_dir / "preview.txt", metadata, resolved, reports, candidates, decisions)
    payload = {"metadata": asdict(metadata), "chapters": resolved, "paths": core.chapter_toc_paths(resolved),
               "reports": reports, "blockers": [r for r in reports if r.startswith("⛔")],
               "cleanup": [{**asdict(c), "action": decisions.get(c.key, "删除")} for c in candidates]}
    atomic_json(run_dir / "result.json", payload)
    print("下载和分章已完成，请核对后确认加入书稿。", flush=True)
    return None


def execute(run_dir):
    run_dir = Path(run_dir).resolve()
    request = json.loads((run_dir / "request.json").read_text("utf-8"))
    core = load_core()
    fetcher = PublicFetcher(core)
    failures = []
    def fetch(url, timeout, retries):
        try:
            return fetcher.fetch(url, timeout, retries)
        except Exception as exc:
            failures.append("未能读取网页 " + url + "：" + str(exc)[:300])
            raise
    core.fetch = fetch
    core.review_before_export = lambda destination, metadata, chapters, **kwargs: capture_review(core, run_dir, metadata, chapters, fetch_failures=failures, **kwargs)
    sys.argv = ["novel_archiver", "--out-dir", str(run_dir), "--timeout", "30", "--retries", "2", "--delay", "0.8"]
    if request["mode"] == "download":
        sys.argv += [request["url"]]
        if request.get("title"):
            sys.argv += ["--title", request["title"]]
        if request.get("external"):
            sys.argv += ["--allow-external-links"]
    else:
        source = Path(request["previous_run"])
        # Only generated caches are copied; user input cannot select filesystem paths.
        for path in source.glob("*.json"):
            if path.name not in {"request.json", "result.json", "error.json"}:
                shutil.copyfile(path, run_dir / path.name)
        metadata, cache, _, _, _ = core.read_chapter_plan(run_dir / "plan.txt")
        if cache != "source.json":
            raise RuntimeError("请保留正文缓存字段为 source.json。")
        sys.argv += ["--import-plan", str(run_dir / "plan.txt")]
    result = core.main(selected=request.get("selected"))
    if result != 3 or not (run_dir / "result.json").is_file():
        raise RuntimeError("任务没有生成可校对结果。")


if __name__ == "__main__":
    run_dir = Path(sys.argv[1])
    try:
        execute(run_dir)
    except Exception as exc:
        message = str(exc)[:1800]
        atomic_json(run_dir / "error.json", {"error": message})
        print("处理失败：" + message, flush=True)
        raise SystemExit(1)
