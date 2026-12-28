"""Original novel parsing + browser workflow and public-fetch boundaries."""
from __future__ import annotations
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.request
import urllib.error
import zipfile

from books import BookError, atomic_json
from novel_jobs import NovelJobs
from novel_network import public_target, PublicFetcher
from novel_worker import execute, load_core

INDEX = '<html><head><title>山间来信</title></head><body><a href="/one">第1章 初见</a><a href="/two">第2章 归途</a></body></html>'
ONE = '<html><head><title>第1章 初见</title></head><body><article><h1>第1章 初见</h1><p>清晨的山路上，邮递员带来一封远方的来信。树叶映着阳光，每一段文字都值得完整保留。这是第一章的独有正文。</p></article></body></html>'
TWO = '<html><head><title>第2章 归途</title></head><body><article><h1>第2章 归途</h1><p>傍晚的河岸边，旅人循着灯光走回小镇。桥下的水缓缓流过，这封信终于送到了等待它的人手中。这是第二章的独有正文。</p></article></body></html>'


def prepare_run(path):
    path.mkdir(parents=True, exist_ok=True)
    atomic_json(path / "request.json", {"mode": "download", "url": "https://books.example.test/index", "title": "山间来信"})
    def fetch(_self, url, *_args):
        return {"https://books.example.test/index": INDEX, "https://books.example.test/one": ONE,
                "https://books.example.test/two": TWO}[url]
    with mock.patch("novel_worker.PublicFetcher.fetch", fetch), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
        execute(path)
    return json.loads((path / "result.json").read_text())


def seeded_jobs(root):
    jobs = NovelJobs(root)
    job_id, run_id = "a" * 32, "b" * 32
    result = prepare_run(jobs.directory(job_id) / run_id)
    job = {"id": job_id, "title": result["metadata"]["title"], "url": "https://books.example.test/index",
           "requested_title": "", "external": False, "revision": 1, "run": run_id, "result_run": run_id,
           "status": "ready", "logs": [], "error": "", "exported": None, "metadata": result["metadata"],
           "reports": result["reports"], "blockers": result["blockers"], "cleanup": result["cleanup"],
           "chapters": [{"index": i, "title": title, "path": result["paths"][i], "chars": len(body)}
                        for i, (title, body) in enumerate(result["chapters"])]}
    jobs.save(job)
    return jobs, job


class NovelTests(unittest.TestCase):
    def test_lost_creation_reply_reuses_only_the_original_project_and_selection(self):
        url = 'https://forum.example.test/thread?tid=17&author=甲&from=a%2Bb&x=2&x=1'
        request = dict(url=url, selected=['f' * 64], request_id='c' * 32)
        with tempfile.TemporaryDirectory() as tmp, mock.patch('novel_jobs.public_target') as check:
            jobs = NovelJobs(tmp)
            with mock.patch.object(jobs, 'start', side_effect=lambda jid, *_: jobs.get(jid)) as start:
                created = jobs.create(request, 'original')
                check.side_effect = OSError('offline')
                self.assertEqual(jobs.create(request, 'original'), created)
                self.assertEqual(created['url'], url)
                for changes, target in [({}, 'other'), ({'selected': ['e' * 64]}, 'original'),
                                        ({'url': url + '&page=2'}, 'original'), ({'request_id': '../'}, 'original')]:
                    with self.assertRaises(BookError):
                        jobs.create(dict(request, **changes), target)
                self.assertEqual(len(jobs.list()), 1)
                check.assert_called_once_with(url)
                start.assert_called_once()

    def test_single_chapter_and_forum_preserve_exact_fetch_url(self):
        query = '?tid=17&author=甲&from=a%2Bb&x=2&x=1'
        for url in ('https://www.gushiwen.cn/guwen/bookv_abcd.aspx', 'https://forum.example.test/thread'):
            with self.subTest(url=url), tempfile.TemporaryDirectory() as tmp, mock.patch('time.sleep'), \
                    contextlib.redirect_stdout(io.StringIO()), mock.patch.object(PublicFetcher, 'fetch', return_value=ONE) as fetch:
                original = url + query
                catalog = NovelJobs(Path(tmp) / 'jobs').catalog(original)
                self.assertEqual(len(catalog['chapters']), 1)
                atomic_json(Path(tmp) / 'request.json', dict(mode='download', url=original,
                                                           selected=[catalog['chapters'][0]['id']]))
                execute(tmp)
                self.assertTrue(all(call.args[0] == original for call in fetch.call_args_list))
                result = json.loads((Path(tmp) / 'result.json').read_bytes())
                self.assertIn('第一章的独有正文', result['chapters'][0][1])

    def test_catalog_selection_is_revalidated_against_current_source(self):
        url = 'https://www.gushiwen.cn/guwen/book_1234.aspx'
        index = ('<h1>山间来信</h1><div class="book-tag"><span>测试作者</span></div>'
                 '<a href="/guwen/bookv_01.aspx">山路第一</a><a href="/other">推荐阅读</a>'
                 '<a href="/guwen/bookv_02.aspx">归途第二</a>')
        chapter = '<aside>推荐阅读</aside><div class="contson">' + '溪边的灯火。' * 12 + '</div>'
        pages = {url: index, 'https://www.gushiwen.cn/guwen/bookv_02.aspx': chapter}
        with tempfile.TemporaryDirectory() as tmp, mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, link, *args: pages[link]):
            jobs = NovelJobs(Path(tmp) / 'jobs')
            info = jobs.catalog(url)
            self.assertEqual((info['title'], info['author']), ('山间来信', '测试作者'))
            self.assertEqual([entry['title'] for entry in info['chapters']], ['山路第一', '归途第二'])
            key = info['chapters'][1]['id']
            with self.assertRaises(BookError):
                jobs.create(dict(url=url, selected=['https://example.org']))
            request = dict(mode='download', url=url, selected=[key, key])
            atomic_json(Path(tmp) / 'request.json', request)
            execute(tmp)
            result = json.loads((Path(tmp) / 'result.json').read_bytes())
            self.assertEqual(len(result['chapters']), 1)
            self.assertIn('溪边的灯火', result['chapters'][0][1])
            self.assertNotIn('推荐阅读', result['chapters'][0][1])
            pages[url] = index.replace('bookv_02', 'bookv_03')
            with self.assertRaisesRegex(RuntimeError, '目录已变化'):
                execute(tmp)

    def test_original_parser_preserves_text_and_edited_plan_changes_reading_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = prepare_run(root / "first")
            self.assertEqual(len(result["chapters"]), 2)
            self.assertIn("第一章的独有正文", result["chapters"][0][1])
            plan = (root / "first/plan.txt").read_text()
            lines = plan.splitlines()
            positions = [i for i, line in enumerate(lines) if line.startswith(("001 |", "002 |"))]
            self.assertEqual(len(positions), 2)
            lines[positions[0]], lines[positions[1]] = lines[positions[1]], lines[positions[0]]
            (root / "second").mkdir()
            (root / "second/plan.txt").write_text("\n".join(lines).replace("<<<书名：山间来信>>>", "<<<书名：校对后的来信>>>"))
            atomic_json(root / "second/request.json", {"mode": "review", "previous_run": str(root / "first")})
            with contextlib.redirect_stdout(io.StringIO()): execute(root / "second")
            edited = json.loads((root / "second/result.json").read_text())
            self.assertEqual(edited["metadata"]["title"], "校对后的来信")
            self.assertIn("第二章的独有正文", edited["chapters"][0][1])
            self.assertIn("第一章的独有正文", edited["chapters"][1][1])
            self.assertEqual(edited["blockers"], [])
            core = load_core()
            txt, epub = core.write_final_outputs(root / "exports", core.BookMetadata(**edited["metadata"]), edited["chapters"])
            self.assertLess(txt.read_text().find("第二章的独有正文"), txt.read_text().find("第一章的独有正文"))
            with zipfile.ZipFile(epub) as archive:
                content = "\n".join(archive.read(n).decode() for n in archive.namelist() if n.endswith(".xhtml"))
                self.assertIn("第二章的独有正文", content)
                self.assertIn("第一章的独有正文", content)

    def test_omitted_source_blocks_export_and_revision_change_invalidates_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs, job = seeded_jobs(Path(tmp))
            jobs.export(job["id"], 1, True)
            self.assertTrue(jobs.download(job["id"], "epub", 1)[0].startswith(b"PK"))
            plan = "\n".join(line for line in jobs.plan(job["id"]).splitlines() if not line.startswith("002 |"))
            running = jobs.start(job["id"], 1, "review", plan)
            self.assertEqual(running["revision"], 2)
            with self.assertRaises(BookError): jobs.download(job["id"], "epub", 1)
            for _ in range(100):
                current = jobs.get(job["id"])
                if current["status"] != "running": break
                time.sleep(.05)
            try:
                self.assertEqual(current["status"], "ready", current["error"])
                self.assertTrue(current["blockers"])
                with self.assertRaises(BookError): jobs.export(job["id"], 2, True)
            finally:
                jobs.close()

    def test_private_destinations_and_mixed_dns_answers_rejected(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            for address in ("127.0.0.1", "192.168.0.1", "169.254.169.254", "::1", "198.18.1.1", "::ffff:127.0.0.1"):
                with mock.patch("novel_network.resolve_public", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 80))]):
                    with self.assertRaises(RuntimeError): public_target("https://books.example.test/")
            rows=[(socket.AF_INET,socket.SOCK_STREAM,0,"",(ip,443)) for ip in ("93.184.216.34","10.0.0.1")]
            with mock.patch("novel_network.resolve_public",return_value=rows):
                with self.assertRaises(RuntimeError): public_target("https://books.example.test/")
            for url in ("file:///etc/passwd", "http://reader@example.test/", "http://example.test:8080/"):
                with self.assertRaises(RuntimeError): public_target(url)

    def test_redirect_to_private_host_is_revalidated_before_second_connection(self):
        core = load_core()
        response = mock.Mock(status=302)
        response.getheader.side_effect=lambda name,*args: "http://127.0.0.1/private" if name=="Location" else ""
        connection = mock.Mock(); connection.getresponse.return_value=response
        rows=[(socket.AF_INET,socket.SOCK_STREAM,0,"",("93.184.216.34",80))]
        with mock.patch.dict(os.environ,{},clear=True), mock.patch("novel_network.resolve_public",side_effect=[rows,[(socket.AF_INET,socket.SOCK_STREAM,0,"",("127.0.0.1",80))]]), \
                mock.patch("novel_network.socket.socket") as sock, mock.patch("novel_network.http.client.HTTPConnection",return_value=connection):
            with self.assertRaises(RuntimeError): PublicFetcher(core).fetch("http://example.test/",1,0)
            self.assertEqual(sock.return_value.connect.call_count,1)
