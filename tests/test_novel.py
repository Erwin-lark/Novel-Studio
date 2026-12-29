"""Original novel parsing + browser workflow and public-fetch boundaries."""
from __future__ import annotations
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import ssl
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
from novel_network import DNS_HOST, DNS_IP, DNS_LIMIT, normalize_public_url, public_target, PublicFetcher
from novel_worker import execute, load_core
from projects import Projects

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

    def test_single_post_without_chapter_label_preserves_paragraphs(self):
        url = 'https://reader.example.org/view?section=novels&mode=post&id=9'
        lines = ['河对岸的灯亮了。' * 8, '听，这是 回声。', '听，这是 回声。', '他沿着石阶回到桥上。' * 6]
        page = ('<h1>桥上的来信</h1><div class="post-content"><div><pre>' + '<br/>'.join(lines)
                + '</pre></div><aside>推广信息</aside></div><footer>其他评论</footer>')
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', return_value=page) as fetch:
            catalog = NovelJobs(Path(tmp) / 'jobs').catalog(url)
            chapter, = catalog['chapters']
            self.assertEqual(chapter['title'], '桥上的来信')
            atomic_json(Path(tmp) / 'request.json', dict(mode='download', url=url, selected=[chapter['id']]))
            execute(tmp)
            self.assertEqual([call.args[0] for call in fetch.call_args_list], [url, url])
            result = json.loads((Path(tmp) / 'result.json').read_bytes())
            self.assertEqual(result['chapters'], [['桥上的来信', '\n'.join(lines)]])

            for blocked in (page.replace('post-content', 'menu'), page.replace('河对岸', '请先登录'),
                            page.replace('</pre>', '</pre><pre>别人的回帖</pre>'),
                            page.replace('</pre>', '<a href="/login">登录</a></pre>')):
                fetch.return_value = blocked
                with self.assertRaisesRegex(BookError, '未发现可读章节'):
                    NovelJobs(Path(tmp) / 'jobs').catalog(url)
            fetch.return_value = page + INDEX
            self.assertEqual(len(NovelJobs(Path(tmp) / 'jobs').catalog(url)['chapters']), 2)

    def test_standalone_post_edit_history_is_reversible(self):
        url = 'https://forum.example.test/post?id=7'
        stamp = '贴主:小舟于2025_03_09 7:08:09编辑'
        other = '＊ 貼主：青山  於 ２０２５／３／９ ８：２：１ 編輯 ＊'
        prose = ['江面升起一层薄雾。' * 8, stamp, '一行旧记录留在信纸中间。', '回声。', '回声。']
        lines = prose + [stamp, '', stamp, other, '　']
        page = '<h1>渡口</h1><div class="post-content"><pre>' + '<br>'.join(lines) + '</pre></div>'
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(PublicFetcher, 'fetch', return_value=page), \
                contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            chapter, = NovelJobs(root / 'jobs').catalog(url)['chapters']
            atomic_json(root / 'request.json', dict(mode='download', url=url, selected=[chapter['id']]))
            execute(root)
            result = json.loads((root / 'result.json').read_bytes())
            self.assertEqual(result['chapters'], [['渡口', '\n'.join(prose)]])
            self.assertEqual({c['text']: c['occurrences'] for c in result['cleanup']}, {stamp: 2, other: 1})
            review = root / 'review'
            review.mkdir()
            plan = (root / 'plan.txt').read_text().replace('：删除>>>', '：保留>>>')
            (review / 'plan.txt').write_text(plan)
            atomic_json(review / 'request.json', dict(mode='review', previous_run=str(root)))
            execute(review)
            restored = json.loads((review / 'result.json').read_bytes())
            self.assertEqual(restored['chapters'], [['渡口', '\n'.join(prose + [stamp, stamp, other])]])

    def test_forum_edits_only_at_each_chapter_end(self):
        stamp = '帖主：轻舟 于 2025-4-6 01:02:03 编辑'
        middle = '贴主:水鸟于2025_04_05 9:08:07编辑'
        first = ['小路的尽头是一片树林。' * 4, middle, '树梢上挂着去年留下来的风铃']
        second = ['晨雾中，水鸟飞向对岸。' * 4, '“' + middle + '”', '后记：留给下一任编辑。',
                  '2025-04-05 09:08:07 编辑', '帖主：小船于2025-2-30 9:08:07编辑']
        lines = ['第1章 来信', *first, stamp, '第2章 回信', *second, stamp, '返回目录']
        page = '<article>' + ''.join('<p>' + line + '</p>' for line in lines) + '</article>'
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(PublicFetcher, 'fetch', return_value=page), \
                contextlib.redirect_stdout(io.StringIO()):
            root = Path(tmp)
            atomic_json(root / 'request.json', dict(mode='download', url='https://forum.example.test/chapters'))
            execute(root)
            result = json.loads((root / 'result.json').read_bytes())
            self.assertEqual([body.splitlines() for _, body in result['chapters']], [first, second])
            self.assertEqual({c['text']: c['occurrences'] for c in result['cleanup']}, {stamp: 2, '返回目录': 1})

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
            sock.return_value.getpeername.return_value = ('93.184.216.34', 80)
            with self.assertRaises(RuntimeError): PublicFetcher(core).fetch("http://example.test/",1,0)
            self.assertEqual(sock.return_value.connect.call_count,1)
            connection.getresponse.assert_called_once()


class CleanupHistoryTests(unittest.TestCase):
    stamp = '帖主：旅人于2025_03_01 9:00:00编辑'
    footer = '所有跟帖：海边的脚印'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        end = '<p>上一章</p><p>' + self.stamp + '</p><p>' + self.stamp + '</p>'
        with mock.patch(__name__ + '.ONE', ONE.replace('</article>', end + '</article>')), \
                mock.patch(__name__ + '.TWO', TWO.replace('</p>', self.footer + '</p>')):
            self.jobs, self.job = seeded_jobs(self.root / 'jobs')
        self.addCleanup(self.jobs.close)
        self.projects = Projects(self.root / 'projects')
        self.pid = self.projects.create()['id']
        self.job['project_id'] = self.pid
        self.jobs.save(self.job)
        self.book = self.projects.collect(self.pid, 0, self.jobs, self.job['id'], 1)
        self.assertEqual(self.book['tree'][0].get('role'), 'info')
        self.assertEqual(self.projects.list()[0]['chapters'], 2)
        self.first, self.second = [chapter['id'] for chapter in self.book['tree'][1:]]

    def history(self):
        return self.projects.cleanup_history(self.pid, self.jobs)['chapters']

    def text(self, chapter):
        return self.projects.read_chapter(self.pid, chapter)['text']

    def test_restore_in_source_order_retry_undo_and_project_isolation(self):
        a, b = self.history()
        nav, first, second = a['items']
        self.assertEqual([i['text'] for i in a['items']], ['上一章', self.stamp, self.stamp])
        self.assertNotEqual(first['id'], second['id'])
        other = self.projects.create(self.book['metadata']['title'])['id']
        with self.assertRaises(BookError):
            self.projects.restore_cleanup(other, 0, self.jobs, [second['id']])
        self.assertEqual(self.projects.cleanup_history(other, self.jobs)['chapters'], [])
        self.assertEqual(self.projects.collect(self.pid, 1, self.jobs, self.job['id'], 1)['appended'], 0)
        self.projects.undo(self.pid, 1)
        self.assertEqual(self.history(), [])
        self.projects.undo(self.pid, 2, redo=True)
        for _ in range(2):
            result = self.projects.restore_cleanup(self.pid, 3, self.jobs, [second['id']])
            self.assertEqual(result['book']['revision'], 4)
        self.projects.restore_cleanup(self.pid, 4, self.jobs, [nav['id']])
        self.projects.restore_cleanup(self.pid, 5, self.jobs, [first['id']])
        self.assertEqual(self.text(self.first).splitlines()[-3:], ['上一章', self.stamp, self.stamp])
        original = self.text(self.second)
        self.projects.restore_cleanup(self.pid, 6, self.jobs, [b['items'][0]['id']])
        self.assertEqual(self.text(self.second), original + self.footer)
        self.projects = Projects(self.root / 'projects')
        self.assertTrue(self.history()[1]['items'][0]['restored'])
        self.projects.undo(self.pid, 7)
        self.assertEqual(self.text(self.second), original)
        self.assertFalse(self.history()[1]['items'][0]['restored'])
        self.projects.undo(self.pid, 8, redo=True)
        self.assertEqual(self.text(self.second), original + self.footer)

    def test_only_new_chapters_from_successful_append_get_history(self):
        before = self.history()
        extra = dict(self.job, id='d' * 32, status='failed')
        path = self.jobs.directory(extra['id']) / extra['run']
        with mock.patch(__name__ + '.TWO', TWO.replace('傍晚', '昨夜').replace('</article>', '<p>返回目录</p></article>')):
            prepare_run(path)
        self.jobs.save(extra)
        with self.assertRaises(BookError):
            self.projects.collect(self.pid, 1, self.jobs, extra['id'], 1)
        self.assertEqual(self.history(), before)
        self.jobs.save(dict(extra, status='ready'))
        self.assertEqual(self.history(), before)
        added = self.projects.collect(self.pid, 1, self.jobs, extra['id'], 1)
        self.assertEqual(added['appended'], 1)
        after = self.history()
        self.assertEqual(after[:2], before)
        self.assertEqual([r['text'] for r in after[2]['items']], ['返回目录'])
        self.projects.undo(self.pid, 2)
        self.assertEqual(self.history(), before)
        self.projects.undo(self.pid, 3, redo=True)
        self.assertEqual(self.history(), after)

    def test_repeated_lines_and_inline_fragments_can_be_restored_out_of_order(self):
        pieces = [' 所有跟帖：甲', ' [广告服务]乙', ' 所有跟帖：甲']
        repeated = '雾中的回声。'
        page = TWO.replace('<p>', f'<p>{repeated}</p><p>{repeated}</p><p>')
        page = page.replace('</p></article>', ''.join(pieces) + '</p></article>')
        extra = dict(self.job, id='e' * 32)
        with mock.patch(__name__ + '.TWO', page):
            prepare_run(self.jobs.directory(extra['id']) / extra['run'])
        self.jobs.save(extra)
        self.projects.collect(self.pid, 1, self.jobs, extra['id'], 1)
        chapter = self.history()[-1]
        body = self.text(chapter['id'])
        self.assertEqual([r['text'] for r in chapter['items']], [repeated, *pieces])
        duplicate, first, middle, last = [r['id'] for r in chapter['items']]
        self.projects.restore_cleanup(self.pid, 2, self.jobs, [last, first])
        self.assertEqual(self.text(chapter['id']), body + pieces[0] + pieces[2])
        self.projects.restore_cleanup(self.pid, 3, self.jobs, [middle, duplicate])
        restored = body.replace(repeated, repeated + '\n' + repeated) + ''.join(pieces)
        self.assertEqual(self.text(chapter['id']), restored)
        self.projects.undo(self.pid, 4)
        self.assertEqual(self.text(chapter['id']), body + pieces[0] + pieces[2])
        self.projects.undo(self.pid, 5, redo=True)
        self.assertEqual(self.text(chapter['id']), restored)

    def test_bulk_restore_partial_success_and_atomic_undo(self):
        a, b = self.history()
        nav, first, second = [r['id'] for r in a['items']]
        footer = b['items'][0]['id']
        original = self.text(self.first)
        batch = [footer, second, nav, second]
        with mock.patch.object(self.projects, 'save', side_effect=OSError), self.assertRaises(OSError):
            self.projects.restore_cleanup(self.pid, 1, self.jobs, batch)
        self.assertEqual(self.text(self.first), original)
        for _ in range(2):
            result = self.projects.restore_cleanup(self.pid, 1, self.jobs, batch)
            self.assertEqual(result['book']['revision'], 2)
        self.assertTrue(self.text(self.second).endswith(self.footer))
        self.assertEqual(self.text(self.first).splitlines()[-2:], ['上一章', self.stamp])
        self.assertFalse(self.history()[0]['items'][1]['restored'])
        self.projects.undo(self.pid, 2)
        self.assertEqual(self.text(self.first), original)
        self.assertNotIn(self.footer, self.text(self.second))
        self.projects.undo(self.pid, 3, redo=True)
        self.assertTrue(self.text(self.second).endswith(self.footer))
        self.projects.undo(self.pid, 4)
        self.projects.edit(self.pid, 5, [dict(op='paragraphs', id=self.second,
                                          changes=[dict(line=1, text='用户修改。')])])
        for _ in range(2):
            result = self.projects.restore_cleanup(self.pid, 6, self.jobs, [second, footer, first])
            self.assertEqual(result['pending'], [footer])
            self.assertEqual(result['book']['revision'], 7)
        self.assertEqual(self.text(self.first).count(self.stamp), 2)
        self.assertTrue(self.text(self.second).endswith('用户修改。'))
        self.projects.restore_cleanup(self.pid, 7, self.jobs, [footer], dict(line=1, offset=2))
        self.assertTrue(self.text(self.second).endswith('用户' + self.footer + '修改。'))

    def test_place_pending_cleanup_before_matching_formatted_text(self):
        a, b = self.history()
        stamp, footer = a['items'][1]['id'], b['items'][0]['id']
        text = '原文所有跟帖新内容'
        edits = [dict(op='paragraphs', id=self.second, changes=[dict(line=1, text=text)]),
                 dict(op='format', id=self.second, first=1, last=1, start=0, end=len(text), mark='bold', value=True)]
        for _ in range(2):
            saved = self.projects.edit(self.pid, 1, edits, request_id='a' * 32)
            self.assertEqual(saved['revision'], 2)
        for _ in range(2):
            batch = self.projects.restore_cleanup(self.pid, 2, self.jobs, [stamp, footer])
            self.assertEqual(batch['pending'], [footer])
        self.projects.restore_cleanup(self.pid, 3, self.jobs, [footer], dict(line=1, offset=2))
        row = self.projects.read_chapter(self.pid, self.second)['rows'][1]
        self.assertEqual(row['text'], text[:2] + self.footer + text[2:])
        self.assertEqual(row['runs'], [[0, 2, ['bold']], [2 + len(self.footer), len(row['text']), ['bold']]])
        self.projects.undo(self.pid, 4)
        self.assertEqual(self.projects.read_chapter(self.pid, self.second)['rows'][1]['runs'], [[0, len(text), ['bold']]])
        self.projects.undo(self.pid, 5, redo=True)
        self.assertEqual(self.projects.read_chapter(self.pid, self.second)['rows'][1], row)
        self.projects.confirm(self.pid, 6)
        txt, _ = self.projects.export_text(self.pid, 6)
        epub, _ = self.projects.export(self.pid, 6)
        self.assertIn(row['text'].encode(), txt)
        with zipfile.ZipFile(io.BytesIO(epub)) as archive:
            content = b'\n'.join(archive.read(name) for name in archive.namelist())
        self.assertIn(b'font-weight: bold', content)
        self.assertIn(self.footer.encode(), content)
        for private in (stamp, footer, 'restored_cleanup', 'data-ns-'):
            self.assertNotIn(private.encode(), content)
            self.assertNotIn(private.encode(), txt)

    def test_uncertain_position_rechecks_revision_and_keeps_other_edits(self):
        record = self.history()[0]['items'][1]['id']
        self.projects.edit(self.pid, 1, [dict(op='paragraphs', id=self.first,
                                          changes=[dict(line=1, text='新段落。\n新段落。')])])
        choices = self.projects.restore_cleanup(self.pid, 2, self.jobs, [record])
        self.assertEqual([r['text'] for r in choices['placement']][1:], ['新段落。'] * 2)
        self.assertEqual(self.projects.get(self.pid)['revision'], 2)
        with self.assertRaises(BookError):
            self.projects.restore_cleanup(self.pid, 1, self.jobs, [record], dict(line=1))
        with mock.patch.object(self.projects, 'save', side_effect=OSError), self.assertRaises(OSError):
            self.projects.restore_cleanup(self.pid, 2, self.jobs, [record], dict(line=1))
        self.assertFalse(self.history()[0]['items'][1]['restored'])
        self.projects.restore_cleanup(self.pid, 2, self.jobs, [record], dict(line=1))
        self.assertEqual(self.text(self.first).splitlines()[1:], ['新段落。', self.stamp, '新段落。'])

    def test_default_exports_exclude_history_and_retain_restored_text(self):
        record = self.history()[0]['items'][1]['id']
        for revision in (1, 2):
            if revision == 2:
                self.projects.restore_cleanup(self.pid, 1, self.jobs, [record])
            self.projects.confirm(self.pid, revision)
            txt, _ = self.projects.export_text(self.pid, revision)
            epub, _ = self.projects.export(self.pid, revision)
            self.assertEqual(txt.count(self.stamp.encode()), revision - 1)
            for archive in (epub, self.projects.bundle(self.pid)):
                with zipfile.ZipFile(io.BytesIO(archive)) as z:
                    content = b'\n'.join(z.read(p) for p in z.namelist())
                    for private in (record, 'restored_cleanup', '章末论坛编辑记录', self.footer):
                        self.assertNotIn(private.encode(), content)
                    self.assertEqual(self.stamp.encode() in content, revision == 2)
            self.assertIn(self.footer, self.history()[1]['items'][0]['text'])

    def test_legacy_records_need_matching_source_and_project(self):
        path = self.jobs.directory(self.job['id']) / self.job['result_run']
        result = json.loads((path / 'result.json').read_bytes())
        result.pop('removed')
        atomic_json(path / 'result.json', result)
        next((self.projects.directory(self.pid) / 'cleanup').glob('*.json')).unlink()
        self.assertEqual([r['text'] for r in self.history()[0]['items']], ['上一章', self.stamp, self.stamp])
        (path / 'source.json').unlink()
        self.assertTrue(self.history()[0]['missing'])
        self.jobs.save(dict(self.job, project_id=self.projects.create()['id']))
        self.assertEqual(self.history(), [])


class VirtualAddressTests(unittest.TestCase):
    host = 'reader.example.org'
    url = 'https://reader.example.org/index?section=text&mode=read&id=9'
    virtual = (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('198.18.0.3', 443))
    public = (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('93.184.216.34', 443))

    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(mock.patch.dict(os.environ, {}, clear=True))
        self.resolve = stack.enter_context(mock.patch('novel_network.resolve_public', return_value=[self.virtual]))
        self.raw = stack.enter_context(mock.patch('novel_network.socket.socket')).return_value
        self.raw.getpeername.return_value = (DNS_IP, 443)
        self.tls = stack.enter_context(mock.patch('novel_network.ssl.create_default_context')).return_value
        self.conn = stack.enter_context(mock.patch('novel_network.http.client.HTTPConnection')).return_value

    def response(self, kind, *addresses):
        question = dict(name=self.host + '.', type=kind)
        response = mock.Mock(status=200)
        response.read.return_value = json.dumps(dict(Status=0, TC=False, Question=[question],
            Answer=[dict(question, data=ip) for ip in addresses])).encode()
        return response

    def test_verified_public_answer_pinned_without_disclosing_path(self):
        page = mock.Mock(status=200)
        page.getheader.side_effect = lambda name, default='': default
        page.read.side_effect = [ONE.encode(), b'']
        self.conn.getresponse.side_effect = [self.response(1, self.public[4][0]), self.response(28), page]
        self.raw.getpeername.side_effect = [(DNS_IP, 443), (DNS_IP, 443), self.public[4]]
        self.assertEqual(PublicFetcher(load_core()).fetch(self.url, 2, 0), ONE)
        self.resolve.assert_called_once_with(self.host, 443)
        self.assertEqual([c.args[0] for c in self.raw.connect.call_args_list],
                         [(DNS_IP, 443), (DNS_IP, 443), self.public[4]])
        self.assertEqual([c.kwargs['server_hostname'] for c in self.tls.wrap_socket.call_args_list],
                         [DNS_HOST, DNS_HOST, self.host])
        self.assertEqual([c.args[1] for c in self.conn.request.call_args_list], [
            '/dns-query?name=reader.example.org&type=A', '/dns-query?name=reader.example.org&type=AAAA',
            '/index?section=text&mode=read&id=9'])

    def test_virtual_http_upgrades_before_connecting_and_uses_https_redirect_base(self):
        url = 'http://reader.example.org:80/index?section=text&id=9&from=a%2Bb&id=8#top'
        redirect = mock.Mock(status=302)
        redirect.getheader.return_value = '//www.example.org/post?id=9'
        page = mock.Mock(status=200)
        page.getheader.side_effect = lambda name, default='': default
        page.read.side_effect = [ONE.encode(), b'']
        self.resolve.side_effect = [[self.virtual], [self.virtual], [self.public]]
        self.conn.getresponse.side_effect = [self.response(1, self.public[4][0]), self.response(28), redirect, page]
        self.raw.getpeername.side_effect = [(DNS_IP, 443), (DNS_IP, 443), self.public[4], self.public[4]]
        with mock.patch('novel_network.time.sleep'):
            self.assertEqual(PublicFetcher(load_core()).fetch(url, 2, 0), ONE)
        self.assertEqual(self.resolve.call_args_list, [mock.call(self.host, 80), mock.call(self.host, 443),
                                                      mock.call('www.example.org', 443)])
        self.assertEqual([c.args[0] for c in self.raw.connect.call_args_list],
                         [(DNS_IP, 443), (DNS_IP, 443), self.public[4], self.public[4]])
        self.assertEqual([c.kwargs['server_hostname'] for c in self.tls.wrap_socket.call_args_list],
                         [DNS_HOST, DNS_HOST, self.host, 'www.example.org'])
        requests = self.conn.request.call_args_list[-2:]
        self.assertEqual([(c.kwargs['headers']['Host'], c.args[1]) for c in requests], [
            (self.host, '/index?section=text&id=9&from=a%2Bb&id=8'), ('www.example.org', '/post?id=9')])

    def test_http_only_upgrades_for_exclusively_virtual_answers(self):
        url = self.url.replace('https:', 'http:')
        public_http = (*self.public[:4], (self.public[4][0], 80))
        self.resolve.return_value = [public_http]
        parts, host, port, addresses = public_target(url)
        self.assertEqual((parts.geturl(), host, port, addresses), (url, self.host, 80, [public_http]))
        self.resolve.side_effect = [[self.virtual], [self.public]]
        parts, host, port, addresses = public_target(url)
        self.assertEqual((parts.geturl(), host, port, addresses), (self.url, self.host, 443, [self.public]))

    def test_virtual_http_rechecks_https_and_never_retries_in_cleartext(self):
        url = self.url.replace('https:', 'http:')
        private = (*self.public[:4], ('10.0.0.1', 443))
        for answers in ([[self.virtual, self.public]], [[self.virtual, private]], [[self.virtual], [private]]):
            self.resolve.side_effect = answers
            with self.assertRaisesRegex(RuntimeError, '非公网'):
                public_target(url)
        self.raw.connect.assert_not_called()
        self.resolve.side_effect = [[self.virtual], [self.public]]
        self.raw.getpeername.return_value = self.public[4]
        self.tls.wrap_socket.side_effect = ssl.SSLCertVerificationError()
        with self.assertRaisesRegex(RuntimeError, '证书'):
            PublicFetcher(load_core()).fetch(url)
        self.conn.request.assert_not_called()
        self.tls.wrap_socket.side_effect = None
        self.resolve.side_effect = [[self.virtual], [self.public]]
        self.conn.getresponse.return_value = mock.Mock(status=301)
        self.conn.getresponse.return_value.getheader.return_value = 'http://www.example.org/post'
        with self.assertRaisesRegex(RuntimeError, 'HTTPS'):
            PublicFetcher(load_core()).fetch(url)
        self.conn.request.assert_called_once()

    def test_no_fallback_for_literals_mixed_private_local_nonstandard_ports_or_proxy(self):
        for url in ('https://198.18.0.3', 'https://printer.local', 'https://localhost',
                    'https://intranet', 'http://reader.example.org:443', 'https://reader.example.org:80',
                    'http://198.18.0.3', 'http://printer.local', 'http://intranet'):
            with self.assertRaises(RuntimeError):
                public_target(url)
        for ip in ('127.0.0.1', '192.168.1.1', '169.254.169.254', '100.64.0.1', '::1', 'fe80::1',
                   'fd00::1', '::ffff:93.184.216.34', '224.0.0.1', '2001:db8::1', '93.184.216.34'):
            self.resolve.return_value = [self.virtual, (*self.public[:4], (ip, 443))]
            with self.assertRaises(RuntimeError):
                public_target(self.url)
        self.resolve.return_value = [self.virtual]
        with mock.patch.dict(os.environ, {'NOVEL_HTTP_PROXY': 'http://proxy.example.org'}):
            with self.assertRaises(RuntimeError):
                public_target(self.url)
            with self.assertRaises(RuntimeError):
                public_target(self.url.replace('https:', 'http:'))
        self.raw.connect.assert_not_called()

    def test_ipv6_only_and_redirect_to_unverified_virtual_destination(self):
        ipv6 = '2606:4700:4700::1111'
        self.conn.getresponse.side_effect = [self.response(1), self.response(28, ipv6)]
        rows = public_target(self.url)[3]
        self.assertEqual([(row[0], row[4][0]) for row in rows], [(socket.AF_INET6, ipv6)])
        redirect = mock.Mock(status=307)
        redirect.getheader.return_value = self.url
        self.resolve.side_effect = [[self.public], [self.virtual]]
        self.raw.getpeername.side_effect = [self.public[4], (DNS_IP, 443), (DNS_IP, 443)]
        self.conn.getresponse.side_effect = [redirect, self.response(1, self.public[4][0]), self.response(28, '::1')]
        with self.assertRaisesRegex(RuntimeError, '非公网'):
            PublicFetcher(load_core()).fetch('https://books.example.org/')
        self.assertEqual([c.args[0] for c in self.raw.connect.call_args_list].count(self.public[4]), 1)

    def test_does_not_use_partial_dns_results(self):
        for failure in (socket.timeout(), mock.Mock(status=503)):
            self.conn.getresponse.side_effect = [self.response(1, self.public[4][0]), failure]
            with self.assertRaisesRegex(RuntimeError, '重试'):
                public_target(self.url)
        self.assertTrue(all(c.args[0] == (DNS_IP, 443) for c in self.raw.connect.call_args_list))

    def test_resolver_failure_or_mixed_answer_fails_before_page_request(self):
        for bad in ('fd00::1', '::1', '::ffff:127.0.0.1', 'fe80::1', '2001:db8::1'):
            self.conn.getresponse.side_effect = [self.response(1, self.public[4][0]), self.response(28, bad)]
            with self.assertRaisesRegex(RuntimeError, '非公网'):
                public_target(self.url)
        for bad in (self.response(1, '198.18.1.1'), self.response(1, '127.0.0.1'), mock.Mock(status=302),
                    self.response(28), mock.Mock(status=200, **{'read.return_value': b'x' * (DNS_LIMIT+1)}),
                    mock.Mock(status=200, **{'read.return_value': b'{}'}), socket.timeout()):
            self.conn.getresponse.side_effect = [bad]
            with self.assertRaises(RuntimeError):
                public_target(self.url)
        self.assertTrue(all(call.args[0] == (DNS_IP, 443) for call in self.raw.connect.call_args_list))

    def test_mismatched_peer_and_bad_certificate_fail_closed(self):
        self.resolve.return_value = [self.public]
        for peer in (('10.0.0.1', 443), ('93.184.216.35', 443), ('93.184.216.34', 80)):
            self.raw.getpeername.return_value = peer
            with self.assertRaises(RuntimeError):
                PublicFetcher(load_core()).fetch(self.url)
        self.tls.wrap_socket.assert_not_called()
        self.raw.getpeername.return_value = self.public[4]
        self.tls.wrap_socket.side_effect = ssl.SSLCertVerificationError()
        with self.assertRaisesRegex(RuntimeError, '证书'):
            PublicFetcher(load_core()).fetch(self.url)
        self.resolve.return_value = [self.virtual]
        self.raw.getpeername.return_value = (DNS_IP, 443)
        with self.assertRaisesRegex(RuntimeError, '重试'):
            public_target(self.url)
        self.conn.request.assert_not_called()


class UrlNormalizationTests(unittest.TestCase):
    def test_normalize_public_url_defaults_schemeless_and_rejects_invalid(self):
        cases = [
            ('cool18.com/bbs4/index.php?app=forum&act=threadview&tid=14536762',
             'https://cool18.com/bbs4/index.php?app=forum&act=threadview&tid=14536762'),
            ('  www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=14536762 \n',
             'https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=14536762'),
            ('网址：cool18.com/bbs4/index.php?tid=1',
             'https://cool18.com/bbs4/index.php?tid=1'),
            ('「https://cool18.com/bbs4/index.php?tid=1」',
             'https://cool18.com/bbs4/index.php?tid=1'),
            ('//cool18.com/bbs4/index.php?tid=1',
             'https://cool18.com/bbs4/index.php?tid=1'),
            ('http://cool18.com/bbs4/index.php?tid=1',
             'http://cool18.com/bbs4/index.php?tid=1'),
            ('HTTP://cool18.com/bbs4/index.php?tid=1',
             'http://cool18.com/bbs4/index.php?tid=1'),
            ('https://forum.example.test/thread?tid=17&author=甲&from=a%2Bb&x=2&x=1',
             'https://forum.example.test/thread?tid=17&author=甲&from=a%2Bb&x=2&x=1'),
        ]
        for raw, expected in cases:
            self.assertEqual(normalize_public_url(raw), expected)

        for invalid in ('', '   ', 'hello world', 'cool18', '12345', 'ftp://example.com/a',
                        'javascript:alert(1)', 'file:///etc/passwd', 'https://',
                        'http://user:pass@example.com/', 'https://example.com:8080/'):
            with self.assertRaises(RuntimeError):
                normalize_public_url(invalid)

        with tempfile.TemporaryDirectory() as tmp:
            jobs = NovelJobs(Path(tmp) / 'jobs')
            with self.assertRaises(BookError):
                jobs.catalog('not a valid url')
            with self.assertRaises(BookError):
                jobs.create({'url': 'not a valid url', 'selected': ['f' * 64]})
            with mock.patch.object(PublicFetcher, 'fetch', return_value=ONE) as fetch, \
                    mock.patch('novel_jobs.public_target') as check:
                raw = 'cool18.com/bbs4/index.php?app=forum&act=threadview&tid=14536762'
                expected = 'https://' + raw
                catalog = jobs.catalog(raw)
                self.assertEqual(len(catalog['chapters']), 1)
                self.assertEqual(fetch.call_args.args[0], expected)
                with mock.patch.object(jobs, 'start', side_effect=lambda jid, *_: jobs.get(jid)):
                    created = jobs.create({'url': raw, 'selected': ['f' * 64]})
                self.assertEqual(created['url'], expected)
                check.assert_called_once_with(expected)


class Cool18AdaptationTests(unittest.TestCase):
    root_url = 'https://cool18.com/bbs4/index.php?app=forum&act=threadview&tid=90001'
    reply_url = 'https://cool18.com/bbs4/index.php?act=threadview&app=forum&tid=90002'
    child_api = 'https://cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=90001'

    @staticmethod
    def _cool18_html(tid, subject, body_lines, *, parent_tid=None):
        thread_info = json.dumps({
            'tid': tid,
            'dbname': 'bbs4',
            'sitename': '禁忌书屋',
            'uid': '52600001',
            'username': '搬运账号',
            'subject': subject,
        }, ensure_ascii=False)
        reply_header = (
            f'<div class="subtitle-line"><span class="reply-info">回复: '
            f'<a href="index.php?app=forum&act=threadview&tid={parent_tid}">主帖</a></span></div>'
            if parent_tid else ''
        )
        pre_body = '<p></p>'.join(body_lines)
        return (
            f'<html><head><title>{subject} - 禁忌书屋 cool18 酷18</title>'
            f'<script>const threadInfo = {thread_info};</script></head>'
            f'<body><div class="main-content"><div class="title-section">'
            f'<h1 class="main-title">{subject}</h1>'
            f'<div class="subtitle-container"><div class="subtitle-line">'
            f'<span class="sender">送交者: 搬运账号 于 2026-02-06 8:55</span>'
            f'<span class="views">已读1000次 2赞</span>'
            f'</div>{reply_header}</div></div>'
            f'<div class="post-content"><div class="content-section" id="content-section">'
            f'<pre>{pre_body}</pre>'
            f'<div class="ai-detection-feedback"><p id="aivote">请标记您是否认为本帖内容由AI生成？</p></div>'
            f'<div class="vote-section"><p>所有跟帖：</p></div>'
            f'</div></div></div></body></html>'
        )

    def test_cool18_full_title_author_reply_chain_and_prose_preservation(self):
        short_subject = '【长夜尽头的星光与远方…】（1-2）作者：星辰旅人'
        reply_subject = '【长夜尽头的星光与远方…】（3-4 完）作者：星辰旅人'
        page1 = self._cool18_html(
            90001,
            short_subject,
            [
                '【长夜尽头的星光与远方归途】（1-2）',
                '作者：星辰旅人',
                '字数：12345',
                '标签：科幻,短篇,群像',
                '第一章：启程之夜',
                '夜风吹过长街，灯火在玻璃窗上投下细碎的影子。' * 2,
                '【虚拟线】',
                '“滴答。”',
                '“滴答。”',
                '两声几乎同步的信号音在控制室里回荡，没有任何杂音。' * 2,
                '第二章：主人的坐标（一）星图起点',
                '第一段星图数据在终端屏幕前展开，记录了完整的航线信息。' * 2,
                '第二章：主人的坐标（二）折跃节点',
                '第二段坐标穿过小行星带，继续向前方的星域延伸下去。' * 2,
                '贴主:搬运账号于2026_02_06 8:55:31编辑',
            ],
        )
        page2 = self._cool18_html(
            90002,
            reply_subject,
            [
                '【长夜尽头的星光与远方归途】（3-4 完）',
                '作者：星辰旅人',
                '字数：8800',
                '第三章：归航（一）',
                '她在心里默念：【快醒来！不要沉溺在虚假的信号里！】',
                '但是屏幕上的倒计时依然安静地向前推进着，没有停下。' * 2,
                '第三章：归航（二）',
                '主引擎重新点火，淡蓝色的尾焰照亮了整片寂静的太空。' * 2,
                '第四章：拂晓',
                '黎明终于降临，远处的空间站轮廓在晨光中渐渐清晰起来。' * 2,
                '（全文完）',
            ],
            parent_tid=90001,
        )
        children = json.dumps([
            {
                'tid': '90002',
                'rootid': '90001',
                'uptid': '90001',
                'uid': '52600001',
                'username': '搬运账号',
                'subject': reply_subject,
                'size': '12000',
            },
            {
                'tid': '90003',
                'rootid': '90001',
                'uptid': '90001',
                'uid': '99999999',
                'username': '路人甲',
                'subject': '【长夜尽头的星光与远方…】（3-4 完）作者：星辰旅人',
                'size': '12000',
            },
        ], ensure_ascii=False)
        pages = {
            self.root_url: page1,
            self.child_api: children,
            self.reply_url: page2,
        }
        with tempfile.TemporaryDirectory() as tmp, mock.patch('time.sleep'), \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: pages[url]):
            root = Path(tmp)
            catalog = NovelJobs(root / 'jobs').catalog('cool18.com/bbs4/index.php?app=forum&act=threadview&tid=90001')
            self.assertEqual(catalog['title'], '长夜尽头的星光与远方归途')
            self.assertEqual(catalog['author'], '星辰旅人')
            self.assertEqual(len(catalog['chapters']), 2)
            self.assertEqual([c['title'] for c in catalog['chapters']], [short_subject, reply_subject])

            atomic_json(root / 'request.json', {
                'mode': 'download',
                'url': self.root_url,
                'selected': [c['id'] for c in catalog['chapters']],
            })
            execute(root)
            result = json.loads((root / 'result.json').read_bytes())
            self.assertEqual(result['metadata']['title'], '长夜尽头的星光与远方归途')
            self.assertEqual(result['metadata']['author'], '星辰旅人')
            self.assertEqual(result['reports'], [])
            self.assertEqual(result['blockers'], [])
            self.assertEqual(
                [title for title, _ in result['chapters']],
                [
                    '第1章 启程之夜',
                    '第2章 主人的坐标（一）星图起点',
                    '第2章 主人的坐标（二）折跃节点',
                    '第3章 归航（一）',
                    '第3章 归航（二）',
                    '第4章 拂晓',
                ],
            )
            ch1_body = result['chapters'][0][1]
            self.assertIn('【虚拟线】', ch1_body)
            self.assertEqual(ch1_body.count('“滴答。”'), 2)
            self.assertNotIn('标签：', ch1_body)
            self.assertNotIn('送交者', ch1_body)
            self.assertNotIn('贴主:', ch1_body)

            ch3_lines = result['chapters'][3][1].splitlines()
            self.assertEqual(ch3_lines[0], '她在心里默念：【快醒来！不要沉溺在虚假的信号里！】')
            self.assertTrue(ch3_lines[1].startswith('但是屏幕上的倒计时依然安静地向前推进着'))

            cleanup_texts = {item['text'] for item in result['cleanup']}
            self.assertIn('标签：科幻,短篇,群像', cleanup_texts)
            self.assertIn('贴主:搬运账号于2026_02_06 8:55:31编辑', cleanup_texts)
            self.assertNotIn('“滴答。”', cleanup_texts)

    def test_installment_finish_variants_and_single_post_pre_with_p_tags(self):
        core = load_core()
        for label in ('【测试书】（11-17 完）', '【测试书】（11-17 完结）', '【测试书】（11-17 全）', '【测试书】（11-17 待续）'):
            meta = core.parse_installment_link(label)
            self.assertIsNotNone(meta, label)
            self.assertEqual((meta.numeric_start, meta.numeric_end), (11, 17))

        # True duplicate chapters without sequential subparts still trigger warning.
        warnings = core.chapter_gap_reports([
            ('第1章 甲', '正文' * 30),
            ('第2章 乙', '正文' * 30),
            ('第2章 丙', '正文' * 30),
        ])
        self.assertTrue(any('重复编号“第2章”' in w for w in warnings))

        # Single-post Cool18 thread using <p></p> inside <pre> is preserved.
        single_html = self._cool18_html(
            90009,
            '【孤篇短文】',
            ['第一段海风吹过灯塔。' * 8, '第二段灯光亮起。' * 8],
        )
        parser = core.PageParser()
        parser.feed(single_html)
        self.assertIn('第一段海风吹过灯塔', parser.standalone_post())
        self.assertIn('第二段灯光亮起', parser.standalone_post())


class Cool18SearchAdaptationTests(unittest.TestCase):
    @staticmethod
    def _search_html(items, *, page=1, total_pages=1, keyword='%E6%B5%8B%E8%AF%95'):
        lis = []
        for href, board, subject_html, posted_at in items:
            lis.append(
                f'<li><a href="{href}">'
                f'<p class="lf">【{board}                                】</p>'
                f'<p class="lf">{subject_html}</p>'
                f'<p class="lr">{posted_at}</p>'
                f'</a></li>'
            )
        next_page = min(page + 1, total_pages)
        page_links = ''.join(
            f'<a href="search.php?keyword={keyword}&p={p}"> {p} </a>'
            for p in range(1, min(total_pages, 9) + 1)
        )
        return (
            '<HTML><HEAD><TITLE>酷18 cool18.com</TITLE>'
            '<META http-equiv=Content-Type content="text/html; charset=utf-8"></HEAD>'
            '<BODY><div class="main"><div class="search-content"><ul>'
            + ''.join(lis)
            + '</ul><div class="search-page">'
            f'<span class="colora0">第{page}/{total_pages}页</span>'
            f'<a href="search.php?keyword={keyword}">首页</a>'
            f'<div class="inline">{page_links}</div>'
            f'<a href="search.php?keyword={keyword}&p={next_page}" class="page-icon right"> </a>'
            f'<a href="search.php?keyword={keyword}&p={total_pages}">尾页</a>'
            '</div></div></div></BODY></HTML>'
        )

    def test_single_page_schemeless_search_sorting_highlight_and_title_inference(self):
        search_html = self._search_html([
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=5004',
             '禁忌书屋', '【夏夜<b>星</b><b>海</b>】（22-24完） 作者：林风', '2026-12-26 22:06'),
            ('https://www.cool18.com/bbs/index.php?app=forum&act=threadview&tid=5099',
             '性趣贴图', '大型<b>星</b><b>海</b>活动图集', '2026-12-03 02:36'),
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=5003',
             '禁忌书屋', '【夏夜<b>星</b><b>海</b>】第19章 风起时', '2026-10-28 09:05'),
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=5002',
             '禁忌书屋', '【夏夜<b>星</b><b>海</b>】（3-5）作者：林风', '2026-06-25 02:40'),
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=5001',
             '禁忌书屋', '【夏夜<b>星</b><b>海</b>】（1-2）作者：林风', '2026-06-24 13:59'),
        ])
        pages = {
            'https://cool18.com/search.php?keyword=%E6%98%9F%E6%B5%B7&sa=%E5%85%A8%E6%88%90%E4%BA%BA%E5%8C%BA%E6%90%9C%E7%B4%A2': search_html,
            'https://www.cool18.com/search.php?keyword=%E6%98%9F%E6%B5%B7&sa=%E5%85%A8%E6%88%90%E4%BA%BA%E5%8C%BA%E6%90%9C%E7%B4%A2': search_html,
        }
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: pages[url]):
            jobs = NovelJobs(Path(tmp) / 'jobs')
            for raw in (
                'cool18.com/search.php?keyword=%E6%98%9F%E6%B5%B7&sa=%E5%85%A8%E6%88%90%E4%BA%BA%E5%8C%BA%E6%90%9C%E7%B4%A2',
                'https://www.cool18.com/search.php?keyword=%E6%98%9F%E6%B5%B7&sa=%E5%85%A8%E6%88%90%E4%BA%BA%E5%8C%BA%E6%90%9C%E7%B4%A2',
            ):
                catalog = jobs.catalog(raw)
                self.assertEqual(catalog['title'], '夏夜星海')
                self.assertEqual(catalog['author'], '林风')
                self.assertEqual(
                    [c['title'] for c in catalog['chapters']],
                    [
                        '【夏夜星海】（1-2）作者：林风 [禁忌书屋 · 2026-06-24 13:59]',
                        '【夏夜星海】（3-5）作者：林风 [禁忌书屋 · 2026-06-25 02:40]',
                        '【夏夜星海】第19章 风起时 [禁忌书屋 · 2026-10-28 09:05]',
                        '【夏夜星海】（22-24完） 作者：林风 [禁忌书屋 · 2026-12-26 22:06]',
                        '大型星海活动图集 [性趣贴图 · 2026-12-03 02:36]',
                    ],
                )

    def test_multipage_pagination_deduplication_cap_and_keyword_fallback(self):
        p1 = self._search_html(
            [
                ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=6002',
                 '禁忌书屋', '海风序曲（下）', '2026-05-02 10:00'),
                ('http://cool18.com/bbs4/index.php?act=threadview&app=forum&tid=6001',
                 '禁忌书屋', '海风序曲（上）', '2026-05-01 10:00'),
            ],
            page=1,
            total_pages=2,
            keyword='%E6%B5%B7%E9%A3%8E',
        )
        p2 = self._search_html(
            [
                # Duplicate tid=6002 with www. + https should be deduplicated.
                ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=6002',
                 '禁忌书屋', '海风序曲（下）', '2026-05-02 10:00'),
                ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=6003',
                 '禁忌书屋', '海风序曲（番外）', '2026-05-03 10:00'),
            ],
            page=2,
            total_pages=2,
            keyword='%E6%B5%B7%E9%A3%8E',
        )
        pages = {
            'https://www.cool18.com/search.php?keyword=%E6%B5%B7%E9%A3%8E': p1,
            'https://www.cool18.com/search.php?keyword=%E6%B5%B7%E9%A3%8E&p=2': p2,
        }
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: pages[url]):
            jobs = NovelJobs(Path(tmp) / 'jobs')
            catalog = jobs.catalog('https://www.cool18.com/search.php?keyword=%E6%B5%B7%E9%A3%8E')
            self.assertEqual(catalog['title'], '海风序曲')
            self.assertEqual(len(catalog['chapters']), 3)
            self.assertIn('已合并第 1-2 页', catalog['note'])

        # Unrelated items fall back to URL keyword instead of site title, and cap >10 pages.
        unrelated = ['狂飙夜行', '山海录', '白雾车站', '孤灯集', '长街旧事', '秋风辞', '雪夜归人', '青铜镜', '南山别院', '渡口渔火', '寒江雪', '春风词']
        big_pages = {}
        for p in range(1, 13):
            big_pages[
                'https://www.cool18.com/search.php?keyword=%E9%9B%B7%E9%9B%A8'
                + ('' if p == 1 else f'&p={p}')
            ] = self._search_html(
                [(f'https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid={7000 + p}',
                  '禁忌书屋', f'{unrelated[p - 1]}（{p}）', f'2026-04-{p:02d} 09:00')],
                page=p,
                total_pages=25,
                keyword='%E9%9B%B7%E9%9B%A8',
            )
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: big_pages[url]):
            jobs = NovelJobs(Path(tmp) / 'jobs')
            catalog = jobs.catalog('https://www.cool18.com/search.php?keyword=%E9%9B%B7%E9%9B%A8')
            self.assertEqual(catalog['title'], '雷雨')
            self.assertEqual(len(catalog['chapters']), 10)
            self.assertIn('搜索共 25 页，当前已抓取第 1-10 页', catalog['note'])

    def test_search_selection_integrates_bbs4_replies_without_duplicate_tids(self):
        search_url = 'https://www.cool18.com/search.php?keyword=%E6%98%9F%E5%85%89'
        tid1 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=91001'
        tid2 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=91002'
        tid3 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=91003'
        child_api_1 = 'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=91001'
        child_api_3 = 'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=91003'

        search_html = self._search_html([
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=91003',
             '禁忌书屋', '【长夜尽头的星光…】第3章 拂晓', '2026-12-27 01:03'),
            ('https://www.cool18.com/bbs4/index.php?app=forum&act=threadview&tid=91001',
             '禁忌书屋', '【长夜尽头的星光…】（1）作者：星辰旅人', '2026-12-25 01:03'),
        ], keyword='%E6%98%9F%E5%85%89')

        post1 = Cool18AdaptationTests._cool18_html(
            91001,
            '【长夜尽头的星光…】（1）作者：星辰旅人',
            [
                '【长夜尽头的星光与远方归途】（1）',
                '作者：星辰旅人',
                '标签：科幻,短篇',
                '第一章：启程',
                '“滴答。”',
                '“滴答。”',
                '夜风吹过长街，灯火在玻璃窗上投下细碎的影子。' * 2,
                '贴主:搬运账号于2026_12_25 1:05:00编辑',
            ],
        )
        # tid=91002 is ONLY in achildlist (not in search_html); tid=91003 is in BOTH and must not repeat.
        post2 = Cool18AdaptationTests._cool18_html(
            91002,
            '【长夜尽头的星光…】（2）作者：星辰旅人',
            [
                '【长夜尽头的星光与远方归途】（2）',
                '第二章：坐标',
                '星图数据在终端屏幕前展开，记录了完整的航线信息。' * 2,
            ],
            parent_tid=91001,
        )
        post3 = Cool18AdaptationTests._cool18_html(
            91003,
            '【长夜尽头的星光…】第3章 拂晓',
            [
                '远处的空间站轮廓在晨光中渐渐清晰起来，新的航程开始了。' * 3,
            ],
        )
        children_1 = json.dumps([
            {'tid': '91002', 'rootid': '91001', 'uptid': '91001', 'uid': '52600001',
             'username': '搬运账号', 'subject': '【长夜尽头的星光…】（2）作者：星辰旅人', 'size': '5000'},
            {'tid': '91003', 'rootid': '91001', 'uptid': '91001', 'uid': '52600001',
             'username': '搬运账号', 'subject': '【长夜尽头的星光…】第3章 拂晓', 'size': '5000'},
        ], ensure_ascii=False)
        pages = {
            search_url: search_html,
            tid1: post1,
            tid2: post2,
            tid3: post3,
            child_api_1: children_1,
            child_api_3: '[]',
        }
        fetch_calls = []

        def fake_fetch(_, url, *args):
            fetch_calls.append(url)
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp, mock.patch('time.sleep'), \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', fake_fetch):
            root = Path(tmp)
            catalog = NovelJobs(root / 'jobs').catalog(search_url)
            self.assertEqual(catalog['title'], '长夜尽头的星光…')
            atomic_json(root / 'request.json', {
                'mode': 'download',
                'url': search_url,
                'selected': [c['id'] for c in catalog['chapters']],
            })
            execute(root)
            result = json.loads((root / 'result.json').read_bytes())
            self.assertEqual(result['metadata']['title'], '长夜尽头的星光与远方归途')
            self.assertEqual(result['metadata']['author'], '星辰旅人')
            self.assertEqual(
                [title for title, _ in result['chapters']],
                ['第1章 启程', '第2章 坐标', '第3章 拂晓'],
            )
            self.assertEqual(fetch_calls.count(tid3), 1)
            self.assertEqual(result['chapters'][0][1].count('“滴答。”'), 2)
            cleanup_texts = {item['text'] for item in result['cleanup']}
            self.assertIn('标签：科幻,短篇', cleanup_texts)
            self.assertIn('贴主:搬运账号于2026_12_25 1:05:00编辑', cleanup_texts)


class TitlePageTests(unittest.TestCase):
    def _collect_url(self, root, url, pages, *, title=""):
        jobs = NovelJobs(root / 'jobs')
        self.addCleanup(jobs.close)
        projects = Projects(root / 'projects')
        created = projects.create()
        pid = created['id']
        with mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, target, *args: pages[target]):
            catalog = jobs.catalog(url)
            job_id, run_id = 'c' * 32, 'd' * 32
            run_dir = jobs.directory(job_id) / run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            req = {'mode': 'download', 'url': catalog.get('url', url), 'selected': [c['id'] for c in catalog['chapters']]}
            if title:
                req['title'] = title
            atomic_json(run_dir / 'request.json', req)
            execute(run_dir)
            result = json.loads((run_dir / 'result.json').read_bytes())
            job = {
                'id': job_id,
                'project_id': pid,
                'title': result['metadata']['title'],
                'url': url,
                'requested_title': title,
                'external': False,
                'revision': 1,
                'run': run_id,
                'result_run': run_id,
                'status': 'ready',
                'logs': [],
                'error': '',
                'exported': None,
                'metadata': result['metadata'],
                'reports': result['reports'],
                'blockers': result['blockers'],
                'cleanup': result['cleanup'],
                'chapters': [
                    {'index': i, 'title': t, 'path': result['paths'][i], 'chars': len(b)}
                    for i, (t, b) in enumerate(result['chapters'])
                ],
            }
            jobs.save(job)
            book = projects.collect(pid, created['revision'], jobs, job_id, 1)
            return projects, jobs, book

    def test_single_post_reply_chain_and_search_generate_titlepage_with_five_fields(self):
        # 1. Single post with missing author and unknown completion status.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            single_url = 'https://reader.example.org/view?mode=post&id=42'
            single_html = (
                '<html><head><title>海边短札</title></head>'
                '<body><h1>海边短札</h1><div class="post-content"><pre>'
                + '<br>'.join(['夜风从码头吹过来，灯塔的光扫过水面。' * 5, '黎明前渔船陆续靠岸。' * 5])
                + '</pre></div></body></html>'
            )
            projects, _, book = self._collect_url(root, single_url, {single_url: single_html})
            self.assertEqual(book['tree'][0]['title'], '书籍信息')
            self.assertEqual(book['tree'][0]['role'], 'info')
            self.assertEqual(projects.list()[0]['chapters'], 1)
            info_view = projects.read_chapter(book['id'], book['tree'][0]['id'])
            self.assertTrue(info_view['is_info'])
            self.assertEqual(info_view['info']['title'], '海边短札')
            self.assertEqual(info_view['info']['author'], '未知')
            self.assertEqual(info_view['info']['source_url'], single_url)
            self.assertEqual(info_view['info']['chapter_count'], 1)
            self.assertEqual(info_view['info']['status_label'], '未知')

        # 2. Reply thread where later installment marks completion (已完结).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root_url = 'https://cool18.com/bbs4/index.php?app=forum&act=threadview&tid=95001'
            reply_url = 'https://cool18.com/bbs4/index.php?act=threadview&app=forum&tid=95002'
            child_api = 'https://cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=95001'
            page1 = Cool18AdaptationTests._cool18_html(
                95001,
                '【长风万里破浪行…】（1-2 连载中）作者：山川',
                [
                    '【长风万里破浪行全本录】（1-2 连载中）',
                    '作者：山川',
                    '第1章 启航',
                    '海风吹拂着帆面，远处的港湾渐行渐远，灯火在水面上轻轻摇晃。' * 4,
                    '第2章 风起',
                    '夜色降临后海浪逐渐升高，水手们紧握着舵轮前行。' * 4,
                ],
            )
            page2 = Cool18AdaptationTests._cool18_html(
                95002,
                '【长风万里破浪行…】（3 完结）作者：山川',
                ['【长风万里破浪行全本录】（3 完结）', '第3章 归岸', '船队在暮色中驶回熟悉的港口，所有旅途画上句号，岸边站满了迎接的人。' * 4, '（全文完）'],
                parent_tid=95001,
            )
            children = json.dumps([
                {'tid': '95002', 'rootid': '95001', 'uptid': '95001', 'uid': '52600001',
                 'username': '搬运账号', 'subject': '【长风万里破浪行…】（3 完结）作者：山川', 'size': '5000'},
            ], ensure_ascii=False)
            projects, _, book = self._collect_url(root, root_url, {root_url: page1, child_api: children, reply_url: page2})
            self.assertEqual(book['tree'][0]['role'], 'info')
            info_view = projects.read_chapter(book['id'], book['tree'][0]['id'])
            self.assertEqual(info_view['info']['title'], '长风万里破浪行全本录')
            self.assertEqual(info_view['info']['author'], '山川')
            self.assertEqual(info_view['info']['source_url'], root_url)
            self.assertEqual(info_view['info']['chapter_count'], 3)
            self.assertEqual(info_view['info']['status'], 'completed')
            self.assertEqual(info_view['info']['status_label'], '已完结')

        # 3. Search page collection with ongoing marker (连载中).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            search_url = 'https://www.cool18.com/search.php?keyword=%E6%98%A5%E9%A3%8E'
            tid1 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=96001'
            search_html = Cool18SearchAdaptationTests._search_html([
                (tid1, '禁忌书屋', '【春风十里】（1-2 连载中）作者：晚舟', '2026-12-27 10:00'),
            ], keyword='%E6%98%A5%E9%A3%8E')
            post1 = Cool18AdaptationTests._cool18_html(
                96001,
                '【春风十里】（1-2 连载中）作者：晚舟',
                ['【春风十里】', '作者：晚舟', '第1章 初遇', '微风吹过庭院里的杏树枝头。' * 4, '（未完待续）'],
            )
            child_api = 'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=96001'
            projects, _, book = self._collect_url(root, search_url, {search_url: search_html, tid1: post1, child_api: '[]'})
            info_view = projects.read_chapter(book['id'], book['tree'][0]['id'])
            self.assertEqual(info_view['info']['title'], '春风十里')
            self.assertEqual(info_view['info']['author'], '晚舟')
            self.assertEqual(info_view['info']['source_url'], search_url)
            self.assertEqual(info_view['info']['chapter_count'], 1)
            self.assertEqual(info_view['info']['status'], 'ongoing')
            self.assertEqual(info_view['info']['status_label'], '连载中')

    def test_chapter_count_sync_and_status_editing_and_xss_blocking(self):
        from books import parse_xml, text_of
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs, job = seeded_jobs(root / 'jobs')
            self.addCleanup(jobs.close)
            projects = Projects(root / 'projects')
            created = projects.create()
            pid = created['id']
            jobs.save(dict(job, project_id=pid))
            book = projects.collect(pid, created['revision'], jobs, job['id'], 1)
            info_id, ch1_id, ch2_id = [n['id'] for n in book['tree']]

            # Info page cannot be split or merged.
            with self.assertRaises(BookError):
                projects.edit(pid, book['revision'], [{'op': 'split', 'id': info_id, 'line': 1, 'offset': 0}])
            with self.assertRaises(BookError):
                projects.edit(pid, book['revision'], [{'op': 'merge', 'id': info_id, 'next': ch1_id}])

            # Append another collected chapter -> chapter count updates to 3 without adding a second info page.
            extra = dict(job, id='e' * 32, project_id=pid)
            with mock.patch(__name__ + '.TWO', TWO.replace('傍晚', '深夜')):
                prepare_run(jobs.directory(extra['id']) / extra['run'])
            jobs.save(extra)
            book = projects.collect(pid, book['revision'], jobs, extra['id'], 1)
            self.assertEqual(sum(n.get('role') == 'info' for n in book['tree']), 1)
            self.assertEqual(projects.read_chapter(pid, info_id)['info']['chapter_count'], 3)
            self.assertEqual(projects.report(pid)['chapters'], 3)
            self.assertEqual(projects.list()[0]['chapters'], 3)

            # Split chapter 1 -> chapter count becomes 4.
            ch1_rows = projects.read_chapter(pid, ch1_id)['rows']
            book = projects.edit(pid, book['revision'], [{'op': 'split', 'id': ch1_id, 'line': 1, 'offset': 6}])
            self.assertEqual(projects.read_chapter(pid, info_id)['info']['chapter_count'], 4)
            split_id = book['created_ids'][0]

            # Merge split piece back -> chapter count becomes 3.
            book = projects.edit(pid, book['revision'], [{'op': 'merge', 'id': ch1_id, 'next': split_id}])
            self.assertEqual(projects.read_chapter(pid, info_id)['info']['chapter_count'], 3)

            # Exclude chapter 2 -> chapter count becomes 2.
            book = projects.edit(pid, book['revision'], [{'op': 'include', 'id': ch2_id, 'included': False}])
            self.assertEqual(projects.read_chapter(pid, info_id)['info']['chapter_count'], 2)

            # Edit completion status and reject unsafe XSS URLs.
            for bad_url in ('javascript:alert(1)', 'data:text/html,<script>alert(1)</script>', 'vbscript:msgbox(1)', 'file:///etc/passwd'):
                with self.assertRaises(BookError):
                    projects.edit(pid, book['revision'], [{'op': 'metadata', 'values': {'source_url': bad_url}}])

            book = projects.edit(pid, book['revision'], [{'op': 'metadata', 'values': {
                'status': '已完结',
                'source_url': 'https://books.example.test/novel?id=77&page=1',
            }}])
            info_view = projects.read_chapter(pid, info_id)
            self.assertEqual(info_view['info']['status_label'], '已完结')
            self.assertEqual(info_view['info']['chapter_count'], 2)

            # Preview includes target=_blank and all 5 fields with clickable <a href>.
            preview_html = projects.preview(pid, info_id).decode('utf-8')
            self.assertIn('原文标题：', preview_html)
            self.assertIn('原文作者：', preview_html)
            self.assertIn('原文链接：', preview_html)
            self.assertIn('总计 2 章', preview_html)
            self.assertIn('已完结', preview_html)
            self.assertIn('<a href="https://books.example.test/novel?id=77&amp;page=1" target="_blank" rel="noopener noreferrer">', preview_html)

            # Export EPUB and verify XHTML titlepage + OPF + round-trip re-import.
            epub_bytes, _ = projects.export(pid, book['revision'])
            with zipfile.ZipFile(io.BytesIO(epub_bytes)) as zf:
                self.assertIsNone(zf.testzip())
                info_xhtml = zf.read(f'EPUB/{info_id}.xhtml').decode('utf-8')
                self.assertIn('studio-titlepage', info_xhtml)
                self.assertIn('<a href="https://books.example.test/novel?id=77&amp;page=1">', info_xhtml)
                self.assertIn('总计 2 章', info_xhtml)
                self.assertIn('已完结', info_xhtml)
                opf_xml = zf.read('EPUB/package.opf').decode('utf-8')
                self.assertIn('<dc:source>https://books.example.test/novel?id=77&amp;page=1</dc:source>', opf_xml)

            reimported = projects.create_from_file(epub_bytes, 'roundtrip.epub')
            self.assertEqual(reimported['tree'][0]['role'], 'info')
            self.assertEqual(reimported['metadata']['source_url'], 'https://books.example.test/novel?id=77&page=1')
            self.assertEqual(reimported['metadata']['status'], 'completed')
            re_info = projects.read_chapter(reimported['id'], reimported['tree'][0]['id'])
            self.assertEqual(re_info['info']['chapter_count'], 3)  # Includes the appended volume divider page + 2 chapters.
            self.assertEqual(re_info['info']['source_url'], 'https://books.example.test/novel?id=77&page=1')
            re_preview = projects.preview(reimported['id'], reimported['tree'][0]['id']).decode('utf-8')
            self.assertIn('<a href="https://books.example.test/novel?id=77&amp;page=1"', re_preview)

            # Confirm novel_archiver.book_info_xhtml blocks unsafe schemes directly too.
            core = load_core()
            bad_xhtml = core.book_info_xhtml(core.BookMetadata(title='测试', source_url='javascript:alert(1)', status='unknown'), chapter_count=3)
            self.assertNotIn('javascript:', bad_xhtml)
            self.assertIn('未提供', bad_xhtml)
            self.assertIn('总计 3 章', bad_xhtml)
            self.assertIn('未知', bad_xhtml)
            parsed = parse_xml(bad_xhtml)
            self.assertIn('原文标题：测试', text_of(parsed))

            # Older TXT/EPUB projects without a titlepage still work cleanly.
            legacy = projects.create_from_txt('第一章 起点\n\n一段旧书正文。'.encode(), 'legacy.txt')
            self.assertEqual(legacy['metadata']['source_url'], '')
            self.assertEqual(legacy['metadata']['status'], 'unknown')
            self.assertEqual(projects.report(legacy['id'])['chapters'], 1)
            legacy_epub, _ = projects.export(legacy['id'], legacy['revision'])
            self.assertTrue(legacy_epub.startswith(b'PK'))


    def test_threadsearch_titlepage_and_completion_status_integration(self):
        # Verify act=threadsearch works end-to-end with completion status inference and titlepage generation.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ts_url = 'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=%E9%9D%92%E5%B1%B1&submit=%E6%9F%A5%E8%AF%A2'
            tid1 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=97001'
            tid2 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=97002'
            ts_html = Cool18ThreadSearchAdaptationTests._threadsearch_html([
                ('97002', '【青山远行】（2 完结）作者：云舒', '搬运员', '12/28/26'),
                ('97001', '【青山远行】（1 连载中）作者：云舒', '搬运员', '12/27/26'),
            ], keywords='%E9%9D%92%E5%B1%B1')
            empty_p2 = Cool18ThreadSearchAdaptationTests._threadsearch_html([], page=2, keywords='%E9%9D%92%E5%B1%B1')
            post1 = Cool18AdaptationTests._cool18_html(
                97001,
                '【青山远行】（1 连载中）作者：云舒',
                ['【青山远行】', '作者：云舒', '第1章 出发', '清晨的雾气缭绕在山脚下，石阶延伸向云海。' * 4],
            )
            post2 = Cool18AdaptationTests._cool18_html(
                97002,
                '【青山远行】（2 完结）作者：云舒',
                ['【青山远行】', '作者：云舒', '第2章 登顶', '夕阳染红了整片山脊，漫长的旅程圆满结束。' * 4, '（全文完）'],
            )
            pages = {
                ts_url: ts_html,
                f'{ts_url}&p=2': empty_p2,
                tid1: post1,
                tid2: post2,
                'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=97001': '[]',
                'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=97002': '[]',
            }
            projects, _, book = self._collect_url(root, ts_url, pages)
            info_view = projects.read_chapter(book['id'], book['tree'][0]['id'])
            self.assertEqual(info_view['info']['title'], '青山远行')
            self.assertEqual(info_view['info']['author'], '云舒')
            self.assertEqual(info_view['info']['source_url'], ts_url)
            self.assertEqual(info_view['info']['chapter_count'], 2)
            self.assertEqual(info_view['info']['status'], 'completed')
            self.assertEqual(info_view['info']['status_label'], '已完结')


class Cool18ThreadSearchAdaptationTests(unittest.TestCase):
    @staticmethod
    def _threadsearch_html(items, *, page=1, next_page=None, keywords='ecup', board='bbs4'):
        if next_page is None:
            next_page = page + 1
        rows = '\n'.join(
            f'<li class="l-m1"><a href="index.php?app=forum&act=threadview&tid={tid}">{title_html}</a>'
            f'- <font color="black">{poster}</font><i> {date_str} </i></li>'
            for tid, title_html, poster, date_str in items
        )
        return (
            '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">'
            '<title>禁忌书屋 酷18 cool18.com</title></head><body>'
            '<nav class="top-nav"><a href="https://www.cool18.com/bbs4/index.php">禁忌书屋</a></nav>'
            '<section class="section">'
            '<h2 class="section-title"><a href="index.php?app=forum&act=gold">精华热帖</a></h2>'
            '<ul class="post-list"><li class="post-item">'
            '<a href="index.php?app=forum&act=threadview&tid=999001">*辞旧*【无关热帖】完 路人[原创]</a>'
            '</li></ul></section>'
            '<div class="toolbar"><a href="index.php">[返回禁忌书屋首页]</a></div>'
            '<section class="section"><ul class="post-list thread-list">'
            f'{rows}</ul></section>'
            '<nav class="pagination-bar" aria-label="分页导航">'
            f'<a class="prev" href="index.php?action=search&bbsdr={board}&act=threadsearch&app=forum&keywords={keywords}&submit=%E6%9F%A5%E8%AF%A2&p={max(0, page - 1)}">上一页</a>'
            f'<span class="current" aria-current="page">第 {page} 页</span>'
            f'<a class="next" href="index.php?action=search&bbsdr={board}&act=threadsearch&app=forum&keywords={keywords}&submit=%E6%9F%A5%E8%AF%A2&p={next_page}">下一页</a>'
            '</nav></body></html>'
        )

    def test_single_page_schemeless_highlight_poster_date_and_revised_chapter_sorting(self):
        page1 = self._threadsearch_html([
            ('14617956', '<b>【清纯校花】（25）作者：<span class="keyword">ecup</span></b>', '红魔留名', '09/12/26'),
            ('14616298', '<b>【清纯校花】（24改-25）作者：<span class="keyword">ecup</span></b>', '留立', '09/08/26'),
            ('14616159', '【清纯校花】（24）作者：<span class="keyword">ecup</span>', '丫丫不正', '09/08/26'),
            ('14609292', '<b>【清纯校花】（1-3）作者：<span class="keyword">ecup</span></b>', '留立', '08/23/26'),
        ])
        empty_page2 = self._threadsearch_html([], page=2)
        pages = {
            'https://cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2': page1,
            'https://cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2&p=2': empty_page2,
            'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2': page1,
            'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2&p=2': empty_page2,
            'https://www.cool18.com/bbs3/index.php?act=threadsearch&keywords=ecup': self._threadsearch_html([
                ('14609292', '<b>【清纯校花】（1-3）作者：<span class="keyword">ecup</span></b>', '留立', '08/23/26'),
            ], board='bbs3'),
            'https://www.cool18.com/bbs3/index.php?action=search&bbsdr=bbs3&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2&p=2': empty_page2,
        }
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: pages[url]):
            jobs = NovelJobs(Path(tmp) / 'jobs')
            for raw in (
                'cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2',
                'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=ecup&submit=%E6%9F%A5%E8%AF%A2',
            ):
                catalog = jobs.catalog(raw)
                self.assertEqual(catalog['title'], '清纯校花')
                self.assertEqual(catalog['author'], 'ecup')
                self.assertNotIn('note', catalog)
                self.assertEqual(
                    [c['title'] for c in catalog['chapters']],
                    [
                        '【清纯校花】（1-3）作者：ecup [留立 · 2026-08-23]',
                        '【清纯校花】（24）作者：ecup [丫丫不正 · 2026-09-08]',
                        '【清纯校花】（24改-25）作者：ecup [留立 · 2026-09-08]',
                        '【清纯校花】（25）作者：ecup [红魔留名 · 2026-09-12]',
                    ],
                )
            other_board = jobs.catalog('https://www.cool18.com/bbs3/index.php?act=threadsearch&keywords=ecup')
            self.assertEqual(len(other_board['chapters']), 1)

    def test_threadsearch_without_index_php_and_div_pager_fallback(self):
        url = 'https://www.cool18.com/bbs4/?action=search&act=threadsearch&keywords=demo'
        p1 = (
            '<!DOCTYPE html><html><head><title>禁忌书屋 酷18 cool18.com</title></head><body>'
            '<ul class="post-list thread-list">'
            '<li class="l-m1"><a href="index.php?app=forum&act=threadview&tid=94001">【测试短篇】1 作者：甲</a><i> 09/01/26 </i></li>'
            '</ul>'
            '<div class="pagination-bar"><div><span>第 1 页</span></div>'
            '<a href="index.php?action=search&act=threadsearch&keywords=demo&P=2">下一页</a></div>'
            '</body></html>'
        )
        p2 = (
            '<!DOCTYPE html><html><head><title>禁忌书屋 酷18 cool18.com</title></head><body>'
            '<ul class="post-list thread-list">'
            '<li class="l-m1"><a href="index.php?app=forum&act=threadview&tid=94002">【测试短篇】2 作者：甲</a><i> 09/02/26 </i></li>'
            '</ul>'
            '<div class="pagination-bar"><span>第 2 页</span></div>'
            '</body></html>'
        )
        p3 = '<!DOCTYPE html><html><body><ul class="post-list thread-list"></ul></body></html>'
        pages = {
            url: p1,
            'https://www.cool18.com/bbs4/index.php?action=search&act=threadsearch&keywords=demo&P=2': p2,
            'https://www.cool18.com/bbs4/?action=search&act=threadsearch&keywords=demo&p=3': p3,
        }
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, target, *args: pages[target]):
            catalog = NovelJobs(Path(tmp) / 'jobs').catalog(url)
            self.assertEqual(catalog['title'], '测试短篇')
            self.assertEqual(catalog['author'], '甲')
            self.assertEqual(len(catalog['chapters']), 2)
            self.assertIn('已合并第 1-2 页共 2 条去重搜索结果', catalog['note'])

    def test_multipage_threadsearch_dedup_cap_and_multiwork_metadata(self):
        base = 'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=%E6%A0%A1%E8%8A%B1&submit=%E6%9F%A5%E8%AF%A2'
        p1 = self._threadsearch_html([
            ('8002', '【<span class="keyword">校花</span>甲】（2）作者：甲', '搬运1', '12/02/26'),
            ('8001', '【<span class="keyword">校花</span>甲】（1）作者：甲', '搬运1', '12/01/26'),
        ], page=1, keywords='%E6%A0%A1%E8%8A%B1')
        p2 = self._threadsearch_html([
            ('8002', '【<span class="keyword">校花</span>甲】（2）作者：甲', '搬运1', '12/02/26'),
            ('8003', '【<span class="keyword">校花</span>乙】（1）作者：乙', '搬运2', '12/03/26'),
            ('8004', '【<span class="keyword">校花</span>乙】（2）作者：乙', '搬运2', '12/04/26'),
        ], page=2, keywords='%E6%A0%A1%E8%8A%B1')
        p3 = self._threadsearch_html([], page=3, keywords='%E6%A0%A1%E8%8A%B1')
        pages = {base: p1, f'{base}&p=2': p2, f'{base}&p=3': p3}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: pages[url]):
            catalog = NovelJobs(Path(tmp) / 'jobs').catalog(base)
            self.assertEqual(catalog['title'], '校花')
            self.assertEqual(catalog['author'], '')
            self.assertEqual(len(catalog['chapters']), 4)
            self.assertIn('已合并第 1-2 页共 4 条去重搜索结果', catalog['note'])

        # Hit 10-page cap while page 10 still yields results.
        cap_base = 'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=%E5%AD%A6%E5%9B%AD&submit=%E6%9F%A5%E8%AF%A2'
        cap_pages = {}
        for p in range(1, 12):
            url = cap_base if p == 1 else f'{cap_base}&p={p}'
            cap_pages[url] = self._threadsearch_html([
                (str(8100 + p), f'《学园物语{p}》{p} 作者：作者{p}', '发帖员', f'11/{p:02d}/26'),
            ], page=p, keywords='%E5%AD%A6%E5%9B%AD')
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(PublicFetcher, 'fetch', lambda _, url, *args: cap_pages[url]):
            catalog = NovelJobs(Path(tmp) / 'jobs').catalog(cap_base)
            self.assertEqual(catalog['title'], '学园')
            self.assertEqual(catalog['author'], '')
            self.assertEqual(len(catalog['chapters']), 10)
            self.assertIn('已达单次 10 页上限', catalog['note'])

    def test_threadsearch_subset_selection_and_bbs4_achildlist_isolation(self):
        search_url = 'https://www.cool18.com/bbs4/index.php?action=search&bbsdr=bbs4&act=threadsearch&app=forum&keywords=%E9%81%93%E5%A3%AB&submit=%E6%9F%A5%E8%AF%A2'
        search_html = self._threadsearch_html([
            ('93010', '【冰山攻略之旅】（1-2）作者：道士下山', '丫丫不正', '12/26/26'),
            ('93002', '【网恋对象开始】（2）作者：道士下山', '红魔留名', '12/21/26'),
            ('93001', '【网恋对象开始】（1）作者：道士下山', '红魔留名', '12/20/26'),
        ], keywords='%E9%81%93%E5%A3%AB')
        empty_p2 = self._threadsearch_html([], page=2, keywords='%E9%81%93%E5%A3%AB')

        tid_a1 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=93001'
        tid_a3 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=93003'
        tid_b1 = 'https://www.cool18.com/bbs4/index.php?act=threadview&app=forum&tid=93010'
        child_a1 = 'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=93001'
        child_b1 = 'https://www.cool18.com/bbs4/index.php?app=forum&act=achildlist&tid=93010'

        post_a1 = Cool18AdaptationTests._cool18_html(
            93001,
            '【网恋对象开始】（1）作者：道士下山',
            [
                '【网恋对象开始】（1）',
                '作者：道士下山',
                '标签：校园',
                '第1章 相遇',
                '“你好。”',
                '“你好。”',
                '图书馆门口的银杏叶落了一地，风吹过安静的走廊。' * 2,
                '贴主:红魔留名于2026_12_20 10:00:00编辑',
            ],
        )
        post_a3 = Cool18AdaptationTests._cool18_html(
            93003,
            '【网恋对象开始】（3）作者：道士下山',
            [
                '第3章 约定',
                '操场跑道旁的灯光亮了起来，两人并肩走向校门。' * 2,
            ],
            parent_tid=93001,
        )
        post_b1 = Cool18AdaptationTests._cool18_html(
            93010,
            '【冰山攻略之旅】（1-2）作者：道士下山',
            [
                '第1章 面试',
                '会议室的长桌旁坐满了面试官，空气显得格外安静。' * 2,
                '第2章 入职',
                '清晨的写字楼大堂人来人往，她拿着工牌走向电梯。' * 2,
            ],
        )
        children_a1 = json.dumps([
            {'tid': '93002', 'rootid': '93001', 'uptid': '93001', 'uid': '52600001',
             'username': '红魔留名', 'subject': '【网恋对象开始】（2）作者：道士下山', 'size': '4000'},
            {'tid': '93003', 'rootid': '93001', 'uptid': '93001', 'uid': '52600001',
             'username': '红魔留名', 'subject': '【网恋对象开始】（3）作者：道士下山', 'size': '4000'},
        ], ensure_ascii=False)
        pages = {
            search_url: search_html,
            f'{search_url}&p=2': empty_p2,
            tid_a1: post_a1,
            tid_a3: post_a3,
            tid_b1: post_b1,
            child_a1: children_a1,
            child_b1: '[]',
        }
        fetch_calls = []

        def fake_fetch(_, url, *args):
            fetch_calls.append(url)
            return pages[url]

        with tempfile.TemporaryDirectory() as tmp, mock.patch('time.sleep'), \
                contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(PublicFetcher, 'fetch', fake_fetch):
            root = Path(tmp)
            catalog = NovelJobs(root / 'jobs').catalog(search_url)
            self.assertEqual(catalog['title'], '网恋对象开始')
            self.assertEqual(catalog['author'], '道士下山')

            # Selecting only Work B resolves Work B's title instead of Work A's.
            run_b = root / 'run_b'
            run_b.mkdir()
            work_b_id = next(c['id'] for c in catalog['chapters'] if '冰山攻略之旅' in c['title'])
            atomic_json(run_b / 'request.json', {
                'mode': 'download',
                'url': search_url,
                'selected': [work_b_id],
            })
            execute(run_b)
            res_b = json.loads((run_b / 'result.json').read_bytes())
            self.assertEqual(res_b['metadata']['title'], '冰山攻略之旅')
            self.assertEqual(res_b['metadata']['author'], '道士下山')
            self.assertEqual([t for t, _ in res_b['chapters']], ['第1章 面试', '第2章 入职'])

            # Selecting only 93001 excludes unchecked 93002 from achildlist while picking unlisted 93003.
            run_a = root / 'run_a'
            run_a.mkdir()
            work_a1_id = next(c['id'] for c in catalog['chapters'] if '（1）' in c['title'])
            atomic_json(run_a / 'request.json', {
                'mode': 'download',
                'url': search_url,
                'selected': [work_a1_id],
            })
            execute(run_a)
            res_a = json.loads((run_a / 'result.json').read_bytes())
            self.assertEqual(res_a['metadata']['title'], '网恋对象开始')
            self.assertEqual([t for t, _ in res_a['chapters']], ['第1章 相遇', '第3章 约定'])
            self.assertEqual(res_a['chapters'][0][1].count('“你好。”'), 2)
            self.assertNotIn('tid=93002', ''.join(fetch_calls))
            cleanup_texts = {item['text'] for item in res_a['cleanup']}
            self.assertIn('标签：校园', cleanup_texts)
            self.assertIn('贴主:红魔留名于2026_12_20 10:00:00编辑', cleanup_texts)


