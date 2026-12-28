"""Synthetic, offline regression cases for book production and Agent scope."""
import io
import json
import os
import secrets
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock

from agent import Agent
from books import BookError, Renderer, local, parse_xml, text_of
from gateway import Gateway
from projects import Projects
from test_integration import fixture

BOOK = '''书名：测试合集
序章 起点
夜空中有一颗星。
本站网址：books.example.test
请收藏本站！
第一章 回声
山间传来回声。
番外 余音
一只飞鸟穿过峡谷。'''


def documents(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        opf = parse_xml(z.read('EPUB/package.opf'))
        items = {e.get('id'): e.get('href') for e in opf.iter() if local(e.tag) == 'item'}
        order = [items[e.get('idref')] for e in opf.iter() if local(e.tag) == 'itemref']
        nav = parse_xml(z.read('EPUB/nav.xhtml'))
        links = [a.get('href') for a in nav.iter() if local(a.tag) == 'a']
        assert order == links
        bodies = [next(e for e in parse_xml(z.read('EPUB/' + href)).iter() if local(e.tag) == 'body') for href in order]
        return [text_of(e) for e in bodies]


class AgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Projects(self.root / 'projects')
        self.book = self.store.create_from_txt(BOOK.encode(), 'sample.txt')
        self.pid = self.book['id']
        self.ids = [n['id'] for n in self.book['tree']]
        self.gateway = Mock()
        self.agent = Agent(self.store, self.gateway)

    def ask(self, op, scope='book', message='请制作电子书', **extra):
        self.gateway.complete.return_value = json.dumps({'operations': [op]})
        return self.agent.propose(self.pid, dict(revision=self.book['revision'], scope=scope,
                                                id=self.ids[0], message=message, **extra))

    def apply(self, proposal, chosen=None):
        if chosen is None:
            chosen = list(range(len(proposal['items'])))
        self.book = self.agent.decide(self.pid, dict(id=proposal['id'], revision=self.book['revision'], selected=chosen))

    def render(self):
        state = self.store.load(self.pid)['state']
        return Renderer(self.store.directory(self.pid), state).build()[0]

    def test_read_only_reply_follow_up_and_strict_message_shapes(self):
        self.gateway.session = 'gateway-session'
        request = dict(scope='chapter', id=self.ids[0], revision=self.book['revision'], message='当前章名？')
        self.gateway.complete.return_value = json.dumps({'reply': '序章 起点'})
        result = self.agent.propose(self.pid, request)
        self.assertEqual(result, dict(items=[], reply='序章 起点', session='gateway-session'))
        history = [dict(question=request['message'], reply=result['reply'])]
        self.gateway.complete.return_value = json.dumps({'reply': '起点'})
        follow = dict(request, history=history, session=result['session'], message='去掉序号呢？')
        self.assertEqual(self.agent.propose(self.pid, follow)['reply'], '起点')
        messages = self.gateway.complete.call_args.args[0]
        self.assertEqual([m['role'] for m in messages], ['system', 'user', 'assistant', 'user'])
        self.assertEqual(messages[1]['content'], request['message'])
        self.assertEqual(json.loads(messages[2]['content']), {'reply': result['reply']})
        self.assertEqual(json.loads(messages[-1]['content'])['request'], follow['message'])
        self.assertNotIn('夜空中有一颗星', str(messages))
        for invalid in [history * 4, [{'role': 'system', 'content': 'unsafe'}], [dict(question='', reply='')]]:
            with self.assertRaises(BookError):
                self.agent.propose(self.pid, dict(follow, history=invalid))
        self.assertEqual(self.gateway.complete.call_count, 2)
        for payload in [{'reply': ' '}, {'reply': 1}, {'reply': 'x' * 3001},
                        {'reply': 'ok', 'operations': [{'op': 'clean'}]}]:
            self.gateway.complete.return_value = json.dumps(payload)
            with self.assertRaises(BookError):
                self.agent.propose(self.pid, request)
        self.assertFalse(self.agent.pending)
        self.assertEqual(self.store.load(self.pid)['state']['revision'], request['revision'])

    def test_agent_merge_split_undo_reopen_export(self):
        before = documents(self.render())
        self.apply(self.ask(dict(op='merge', id=self.ids[0], next=self.ids[1])))
        self.assertEqual(documents(self.render()), [before[0] + before[1], before[2]])
        proposal = self.ask(dict(op='detect'), 'chapter')
        self.assertIn('第一章', proposal['items'][0]['after'])
        self.apply(proposal)
        self.assertEqual(before, documents(self.render()))
        self.book = self.store.undo(self.pid, self.book['revision'])
        self.assertEqual(len(self.book['tree']), 2)
        self.book = self.store.undo(self.pid, self.book['revision'], redo=True)
        reopened = Projects(self.store.root)
        reopened.confirm(self.pid, self.book['revision'])
        self.assertEqual(before, documents(reopened.export(self.pid, self.book['revision'])[0]))

    def test_selection_split_retains_every_character_and_anchors(self):
        before = ''.join(documents(self.render()))
        sel = dict(line=1, start=3, end=5)
        with self.assertRaises(BookError):
            self.ask(dict(op='split', id=self.ids[0], line=1, offset=2), 'selection', selection=sel)
        self.apply(self.ask(dict(op='split', id=self.ids[0], line=1, offset=3), 'selection', selection=sel))
        self.assertEqual(len(self.book['tree']), 4)
        self.assertEqual(before, ''.join(documents(self.render())))
        restored = self.store.restore(self.store.bundle(self.pid))
        self.assertEqual(restored['tree'], self.book['tree'])
        self.assertFalse(self.store.report(restored['id'])['errors'])

    def test_split_existing_epub_with_links_image_and_note(self):
        self.book = self.store.create_from_file(fixture(), 'sample.epub')
        self.pid = self.book['id']
        n = self.book['tree'][0]['children'][0]
        self.ids = [n['id']]
        before = ''.join(documents(self.render()))
        self.apply(self.ask(dict(op='split', id=n['id'], line=2, offset=0), 'chapter', '从第3段分章'))
        self.assertEqual(before, ''.join(documents(self.render())))
        report = self.store.report(self.pid)
        self.assertFalse(report['errors'])
        self.assertEqual(report['images'], 1)
        with zipfile.ZipFile(io.BytesIO(self.render())) as z:
            xml = ''.join(z.read(p).decode() for p in z.namelist() if p.endswith('.xhtml'))
            for marker in ['epub:type="noteref"', 'epub:type="footnote"', 'id="ref"', 'id="note"', '<img']:
                self.assertEqual(xml.count(marker), 1)

    def test_backup_excludes_undone_edits_and_private_configuration(self):
        secret = secrets.token_urlsafe(32)
        Gateway(self.root).save(dict(url='https://api.example.test/v1', model='demo', key=secret))
        changed = self.store.edit(self.pid, self.book['revision'], [dict(op='paragraphs', id=self.ids[0],
                                  changes=[dict(line=1, text='Discarded private draft')])])
        self.book = self.store.undo(self.pid, changed['revision'])
        self.apply(self.ask(dict(op='style', values=dict(indent=2))))
        for data in [self.store.bundle(self.pid), self.render()]:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for name in z.namelist():
                    self.assertNotIn(secret.encode(), z.read(name))
                    self.assertNotIn(b'Discarded private draft', z.read(name))
        restored = self.store.restore(self.store.bundle(self.pid))
        self.assertEqual(self.store.read_chapter(restored['id'], self.ids[0])['text'],
                         self.store.read_chapter(self.pid, self.ids[0])['text'])

    def test_confirm_individual_notices_only(self):
        before = documents(self.render())
        proposal = self.ask(dict(op='clean'), 'chapter')
        self.assertEqual(len(proposal['items']), 2)
        sent = str(self.gateway.complete.call_args)
        self.assertNotIn('山间传来回声', sent)
        self.assertNotIn('第一章 回声', sent)
        self.apply(proposal, [0])
        expected = before.copy()
        expected[0] = expected[0].replace('本站网址：books.example.test', '')
        self.assertEqual(documents(self.render()), expected)
        self.assertEqual(self.store.report(self.pid)['chars'], sum(len(''.join(x.split())) for x in expected))
        self.store.undo(self.pid, self.book['revision'])
        self.assertEqual(documents(self.render()), before)

    def test_existing_book_proposes_only_trailing_edit_notices(self):
        stamp = '帖主：小船于2025年3月9日 2:03:41编辑'
        other = '貼主:海風於2025/3/10 1:2:3編輯'
        text = '\n'.join(['第一章 岸边', stamp, '请编辑保留信中的原话。', '「' + stamp + '」',
                          stamp, other, '第二章 海上', '风停了。'])
        self.book = self.store.create_from_txt(text.encode(), 'letters.txt')
        self.pid = self.book['id']
        self.ids = [n['id'] for n in self.book['tree']]
        before = documents(self.render())
        proposal = self.ask(dict(op='clean'), 'chapter')
        self.assertEqual([item['before'] for item in proposal['items']], [stamp, other])
        self.assertEqual(documents(self.render()), before)
        self.apply(proposal)
        self.assertEqual(documents(self.render()), [before[0].removesuffix(stamp + other), before[1]])
        self.store.undo(self.pid, self.book['revision'])
        self.assertEqual(documents(self.render()), before)

    def test_copy_style_without_copying_text(self):
        before = documents(self.render())
        self.apply(self.ask(dict(op='style', values=dict(indent=3, line_height=2.1)), 'chapter'))
        self.apply(self.ask(dict(op='copy', source=self.ids[0]), source=self.ids[0]))
        self.assertEqual(self.book['style']['indent'], 3)
        self.assertIn(b'line-height: 2.1', self.store.preview(self.pid, self.ids[1]))
        self.apply(self.ask(dict(op='copy', source='template'), source='template'))
        self.assertEqual(self.book['style']['line_height'], 1.85)
        self.assertEqual(before, documents(self.render()))

    def test_narrow_style_request_cannot_change_other_fields(self):
        original = documents(self.render())
        op = dict(op='style', values=dict(line_height=2.2, indent=5, paragraph_gap=4, heading_align='right'))
        proposal = self.ask(op, 'chapter', '只把行间距设为 2.2，缩进和段距保持不变')
        self.assertEqual(proposal['items'][0]['after'], '行距 2.2')
        self.apply(proposal)
        self.assertEqual(self.book['tree'][0]['style'], {'line_height': 2.2})
        for message in ['调整行距', 'Change line spacing only', '行高改成 2.2，别动缩进', '调整行距其他不变']:
            self.assertEqual(self.ask(op, 'chapter', message)['items'], [])
        with self.assertRaises(BookError):
            self.ask(dict(op='style', values=dict(indent=1)), message='请调整行距')
        self.gateway.complete.return_value = json.dumps({'operations': [op, dict(op='clean')]})
        with self.assertRaises(BookError):
            self.agent.propose(self.pid, dict(revision=self.book['revision'], scope='book', message='仅调整行距'))
        self.assertEqual(documents(self.render()), original)

    def test_chapter_name_alignment_and_indent_are_both_requested(self):
        op = dict(op='style', values=dict(indent=2, heading_align='center', line_height=2.5))
        self.apply(self.ask(op, 'chapter', '仅调整当前章节的排版，正文首行缩进两字，章名居中。'))
        self.assertEqual(self.book['tree'][0]['style'], {'indent': 2, 'heading_align': 'center'})
        self.assertNotIn('style', self.book['tree'][1])

    def test_style_noop_inheritance_mixed_changes_and_reopen(self):
        self.apply(self.ask(dict(op='style', values=dict(line_height=2.1, indent=2))))
        initial = self.store.load(self.pid)
        same = self.ask(dict(op='style', values=dict(line_height=2.1, indent=2)), 'chapter')
        self.assertEqual(same['items'], [])
        self.assertNotIn('id', same)
        self.assertIn('已符合要求', same['notice'])
        self.assertEqual(self.store.load(self.pid), initial)
        proposal = self.ask(dict(op='style', values=dict(line_height=2.4, indent=2)), 'chapter')
        change = proposal['items'][0]
        self.assertEqual(change['before'], '行距 2.1（继承全书）')
        self.assertEqual(change['after'], '行距 2.4')
        self.apply(proposal)
        self.assertEqual(self.book['tree'][0]['style'], {'line_height': 2.4})
        self.assertEqual(self.ask(dict(op='style', values=dict(line_height=2.4)), 'chapter')['items'], [])
        self.assertEqual(Projects(self.store.root).get(self.pid)['tree'][0]['style'], {'line_height': 2.4})
        whole = self.ask(dict(op='style', values=dict(line_height=2.1)))
        self.assertIn('2.4（1 章单独设置）', whole['items'][0]['before'])
        self.apply(whole)
        self.assertNotIn('line_height', self.book['tree'][0]['style'])
        self.book = self.store.undo(self.pid, self.book['revision'])
        self.assertEqual(self.book['tree'][0]['style']['line_height'], 2.4)
        self.gateway.complete.return_value = json.dumps({'operations': [
            dict(op='style', values=dict(line_height=2.4)), dict(op='clean')]})
        mixed = self.agent.propose(self.pid, dict(revision=self.book['revision'], scope='chapter',
                                                  id=self.ids[0], message='行距 2.4 并去噪'))
        self.assertEqual(len(mixed['items']), 2)
        self.assertTrue(all('删除' in change['after'] for change in mixed['items']))

    def test_named_reference_and_explicit_selection_take_priority(self):
        source = self.ids[1]
        self.book = self.store.edit(self.pid, self.book['revision'], [
            dict(op='chapter_style', id=source, values={'line_height': 2.3, 'heading_align': 'center'})])
        before = documents(self.render())
        proposal = self.ask(dict(op='copy', source=source), message='把第1章的排版套用到全书')
        context = json.loads(self.gateway.complete.call_args.args[0][-1]['content'])
        self.assertEqual(context['selected_source'], source)
        self.assertIn('第一章 回声', proposal['items'][0]['label'])
        self.assertIn('标题对齐 跟随模板', proposal['items'][0]['before'])
        self.assertIn('标题对齐 居中', proposal['items'][0]['after'])
        self.apply(proposal)
        self.assertEqual(documents(self.render()), before)
        self.assertEqual(self.book['style']['line_height'], 2.3)
        self.assertEqual(self.ask(dict(op='copy', source=source), source=source)['items'], [])
        with self.assertRaises(BookError):
            self.ask(dict(op='copy', source=source), source=self.ids[0], message='复制第一章 回声的样式')

    def test_user_supplied_metadata_cover_and_volume(self):
        self.apply(self.ask(dict(op='metadata', values=dict(title='新星')), message='书名为新星'))
        self.assertEqual(self.book['metadata']['title'], '新星')
        self.book = self.store.upload(self.pid, b'\x89PNG\r\n\x1a\n' + bytes(12), 'cover.png',
                                      'cover_asset', self.book['revision'])
        self.apply(self.ask(dict(op='cover', kind='uploaded'), message='使用已上传的封面'))
        self.assertEqual(self.book['cover']['kind'], 'custom')
        self.apply(self.ask(dict(op='volume', id=self.ids[0], last=self.ids[1], title='第一卷'), message='前两章为第一卷'))
        self.assertEqual(len(self.book['tree'][0]['children']), 2)
        self.apply(self.ask(dict(op='move', id=self.ids[2], parent_id=self.book['tree'][0]['id'], index=1)))
        self.assertEqual(self.book['tree'][0]['children'][1]['id'], self.ids[2])
        self.apply(self.ask(dict(op='export')))
        self.assertTrue(self.book['review'])
        exported, _ = self.store.export(self.pid, self.book['revision'])
        self.assertTrue(exported.startswith(b'PK'))

    def test_rejects_untrusted_operations_and_stale_confirmations(self):
        before = documents(self.render())
        for op in [dict(op='rewrite', text='替换'), dict(op='paragraphs', changes=[]),
                   dict(op='clean', replacement='替换'), dict(op='clean', line=1),
                   dict(op='style', values={'display': 'none'}), dict(op='style', values={'line_height': 0}),
                   dict(op='style', values={'indent': '0;display:none'}), dict(op='metadata', values={'author':'不存在'}),
                   dict(op='include', id=self.ids[0], included=False), dict(op='copy', source=self.ids[1])]:
            with self.subTest(op=op), self.assertRaises(BookError):
                self.ask(op)
        self.assertEqual(before, documents(self.render()))
        proposal = self.ask(dict(op='clean'))
        self.book = self.store.edit(self.pid, self.book['revision'], [dict(op='rename', id=self.ids[0], title='开篇')])
        with self.assertRaises(BookError):
            self.apply(proposal)
        self.apply(proposal, [])
        self.assertEqual(before, documents(self.render()))


class GatewayTests(unittest.TestCase):
    def test_http_is_limited_to_loopback(self):
        for host in ['127.0.0.1', 'localhost', '[::1]']:
            Gateway.validate('http://' + host + '/v1', 'sample', '')
        for host in ['192.168.1.11', 'localhost.example.test', '127.0.0.1@example.test']:
            with self.assertRaises(BookError):
                Gateway.validate('http://' + host + '/v1', 'sample', '')

    def test_history_cannot_cross_a_change_of_endpoint_model_key_or_instance(self):
        with tempfile.TemporaryDirectory() as tmp:
            gateway = Gateway(tmp)
            config = dict(url='https://example.test/v1', model='one', key='fake-placeholder')
            gateway.save(config)
            session = gateway.session
            gateway.save(dict(config, key=''))
            self.assertEqual(gateway.session, session)
            self.assertNotEqual(Gateway(tmp).session, session)
            for change in [dict(model='two'), dict(key='another-placeholder'),
                           dict(url='https://example.test/other'), dict(clear=True)]:
                config.update(change)
                gateway.save(config)
                with self.assertRaisesRegex(BookError, '新对话'):
                    gateway.complete([], session=session)
                session = gateway.session

    def test_mock_endpoint_credentials_and_private_storage(self):
        calls = []
        key = secrets.token_urlsafe(24)
        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                calls.append((self.path, body['model'], self.headers.get('Authorization') == 'Bearer ' + key))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"OK"}}]}')
        server = ThreadingHTTPServer(('127.0.0.1', 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as tmp:
            gateway = Gateway(tmp)
            url = 'http://127.0.0.1:%s/custom/v1' % server.server_port
            config = gateway.save(dict(url=url, key=key, model='example'))
            self.assertEqual(config, dict(url=url, model='example', has_key=True))
            if os.name == 'posix':
                self.assertEqual(gateway.path.stat().st_mode & 0o777, 0o600)
            Gateway(tmp).test()
            gateway.save(dict(url=url, model='changed'))
            gateway.test()
            self.assertFalse(gateway.save(dict(url=url + '/new', model='new'))['has_key'])
            gateway.test()
            self.assertEqual(calls, [('/custom/v1/chat/completions', 'example', True),
                                     ('/custom/v1/chat/completions', 'changed', True),
                                     ('/custom/v1/new/chat/completions', 'new', False)])
            self.assertFalse(gateway.save(dict(clear=True))['has_key'])
            self.assertFalse(gateway.path.exists())
            with self.assertRaises(BookError):
                gateway.save(dict(url='http://insecure.example.test/v1', model='none'))
