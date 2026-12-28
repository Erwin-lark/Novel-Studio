"""Offline checks for Web and desktop workspace continuity."""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from unittest.mock import patch

from app import Studio, data_home
from books import BookError, atomic_json
from workspace import Workspace


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def reopen(self):
        workspace = Workspace(self.root)
        self.addCleanup(workspace.close)
        return workspace

    def test_data_directory_defaults_and_override(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, 'home', return_value=self.root):
            with patch('sys.platform', 'darwin'):
                self.assertEqual(data_home(), self.root / 'Library/Application Support/Novel Studio')
            with patch('sys.platform', 'linux'):
                self.assertEqual(data_home(), self.root / '.local/share/novel-studio')
                os.environ['XDG_DATA_HOME'] = str(self.root)
                self.assertEqual(data_home(), self.root / 'novel-studio')
            with patch('sys.platform', 'win32'):
                os.environ['LOCALAPPDATA'] = str(self.root)
                self.assertEqual(data_home(), self.root / 'Novel Studio')
                os.environ['EPUB_STUDIO_DATA'] = str(self.root / 'custom')
                self.assertEqual(data_home(), self.root / 'custom')

    def test_failed_replace_and_unknown_preferences(self):
        ws = self.reopen()
        book = ws.projects.create('原书')
        gateway = ws.gateway
        url = 'https://example.test/v1'
        key = secrets.token_hex(24)
        atomic_json(gateway.path, dict(url=url, model='old', key=key, extra={'count': 0, 'enabled': False}))
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch('books.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                gateway.save(dict(url=url, model='new'))
            with self.assertRaises(OSError):
                ws.projects.edit(book['id'], 0, [dict(op='metadata', values={'title': '待保存'})])
        self.assertTrue(before == {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        ws.close()
        again = self.reopen()
        self.assertEqual(again.projects.get(book['id'])['metadata']['title'], '原书')
        self.assertEqual(again.gateway.save(dict(url=url, model='new')), dict(url=url, model='new', has_key=True))
        config = json.loads(gateway.path.read_bytes())
        self.assertTrue(config['key'] == key)
        self.assertEqual(config['extra'], {'count': 0, 'enabled': False})
        self.assertFalse(again.gateway.save(dict(url=url + '/other', model='new'))['has_key'])

    def test_lost_save_reply_retry_and_progress_follow_only_the_original_project(self):
        ws = self.reopen()
        source = '第一章 风\n山顶。\n第二章 雨\n河边。'.encode()
        book, other = [ws.projects.create_from_txt(source, '同名.txt') for _ in range(2)]
        pid, node = book['id'], book['tree'][1]['id']
        order = ws.projects.list()
        ws.projects.bookmark(pid, node)
        self.assertEqual(ws.projects.list(), order)
        with self.assertRaises(BookError):
            ws.projects.bookmark(other['id'], node)
        ops = [dict(op='style', values={'use_fonts': False, 'indent': 0}),
               dict(op='chapter_style', id=node, values={'paragraph_gap': 0})]
        request = dict(project_id=pid, revision=book['revision'], operations=ops, request_id='a' * 32)
        saved = ws.projects.edit(**request)
        ws.close()  # Lose the response after the atomic replace.
        projects = self.reopen().projects
        self.assertEqual(projects.edit(**request), saved)
        with self.assertRaises(BookError):
            projects.edit(**dict(request, operations=ops[:1]))
        with self.assertRaises(BookError):
            projects.edit(**dict(request, request_id='b' * 32))
        projects.remove_to_trash(pid, saved['revision'])
        projects.restore_from_trash(pid)
        self.assertEqual(projects.get(pid)['bookmark'], node)
        self.assertEqual(projects.get(other['id']), other)
        self.assertEqual(projects.undo(pid, saved['revision'])['style'], book['style'])
        with self.assertRaises(BookError):
            projects.edit(**request)

    def test_interrupted_and_damaged_jobs_do_not_rewrite_or_block_other_records(self):
        jobs = self.reopen().jobs
        jid = 'a' * 32
        jobs.save(dict(id=jid, status='running', revision=3, run='d' * 32, title='原采集'))
        wrong = jobs.directory('b' * 32) / 'job.json'
        atomic_json(wrong, dict(id=jid, title='冲突', status='running'))
        damaged = jobs.directory('c' * 32) / 'job.json'
        damaged.parent.mkdir()
        damaged.write_bytes(b'{')
        files = {p: p.read_bytes() for p in self.root.rglob('job.json')}
        for _ in range(2):
            resumed = self.reopen().jobs
            self.assertEqual([j['id'] for j in resumed.list()], [jid])
            self.assertEqual(resumed.get(jid)['status'], 'interrupted')
            self.assertEqual(resumed.get(jid)['title'], '原采集')
            self.assertEqual(files, {p: p.read_bytes() for p in files})

    def test_web_shutdown_waits_for_accepted_save(self):
        server = Studio(('127.0.0.1', 0), self.root)
        threading.Thread(target=server.serve_forever, args=(0.01,)).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        pid = server.projects.create()['id']
        started, resume = threading.Event(), threading.Event()
        save = server.projects.save

        def delayed(doc):
            started.set()
            resume.wait(5)
            save(doc)

        server.projects.save = delayed
        client = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        self.addCleanup(client.close)
        body = dict(revision=0, operations=[dict(op='metadata', values={'title': '已保存'})])
        client.request('POST', '/api/projects/' + pid + '/edit', json.dumps(body),
                       {'X-Studio-Request': '1', 'Cookie': 'epub_studio=' + server.web_token})
        self.assertTrue(started.wait(5))
        server.shutdown()
        closer = threading.Thread(target=server.server_close)
        closer.start()
        try:
            closer.join(0.1)
            self.assertTrue(closer.is_alive())
        finally:
            resume.set()
            closer.join(5)
        self.assertFalse(closer.is_alive())
        self.assertEqual(client.getresponse().status, 200)
        self.assertEqual(self.reopen().projects.get(pid)['metadata']['title'], '已保存')
