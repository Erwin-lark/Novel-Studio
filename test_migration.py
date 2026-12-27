"""Transfers use only synthetic books and never require a converter or model."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from books import BookError
from migration import Migrations, convert_mobi
from projects import Projects
from test_agent import documents
from test_integration import fixture


def replace_files(data, files):
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(output, 'w') as target:
        for name in source.namelist():
            target.writestr(name, files.get(name, source.read(name)))
    return output.getvalue()


def fingerprint(root):
    return {file.relative_to(root): hashlib.sha256(file.read_bytes()).digest()
            for file in root.rglob('*') if file.is_file()}


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.shelf = Projects(Path(temp.name) / 'projects')
        self.migrations = Migrations(self.shelf)
        self.addCleanup(self.migrations.close)
        self.master = replace_files(fixture('样书私有标题', 'ONLY_MASTER'), {
            'OEBPS/style.css': '''/* OWNER_ONLY */ p.text {text-indent:1.5em; line-height:2.1; display:none;
                font-family:"OWNER_ONLY";content:"ONLY_MASTER";background:url(https://example.test/tracker)}
                .title {text-align:right;background-image:url(pic.png); color:#345678}
                .title:before{content:"ONLY_MASTER"} hr{border-top:2px solid #456;}'''})
        self.start(self.master)

    def start(self, data=None, project=None):
        info = self.migrations.action('master', {'name': 'private-name.epub'} if data else {}, data or {'project': project})
        self.params = {'batch': info['batch']}
        self.action('choose', body={'sample': '0', 'decorations': True})
        return info

    def action(self, op, key='a', body=None, **params):
        return self.migrations.action(op, dict(self.params, key=key, **params), body)

    def test_mixed_batch_idempotent_commit_collision_retry_zip(self):
        a = '书名：同名书\n第一卷 远方\n第一章 风声\n只有甲。'.encode()
        b = a.replace('甲'.encode(), '乙'.encode())
        with self.assertRaises(BookError):
            self.action('stage', 'bad', b'broken', name='bad.epub')
        self.assertEqual(self.shelf.list(), [])
        info = self.action('stage', 'a', a, name='同名.txt')
        self.assertEqual(info, self.action('stage', 'a', a, name='同名.txt'))
        with self.assertRaisesRegex(BookError, '相同文件'):
            self.action('stage', 'duplicate', a, name='同名.txt')
        self.action('stage', 'bad', b, name='同名.txt')
        self.assertEqual(self.shelf.list(), [])
        preview = self.action('preview', chapter=info['chapters'][-1]['id']).decode()
        self.assertIn('只有甲', preview)
        self.assertIn('text-indent: 1.5em', preview)
        self.assertNotIn('只有乙', preview)
        with ThreadPoolExecutor(3) as pool:
            ids = {f['id'] for f in pool.map(lambda _: self.action('confirm'), range(3))}
        self.assertEqual(len(ids), 1)
        self.action('confirm', 'bad')
        self.assertEqual(len(set(b['title'] for b in self.shelf.list())), 2)
        with self.action('archive') as stream, zipfile.ZipFile(stream) as batch:
            self.assertEqual(len(set(batch.namelist())), 2)
            for name, key, character in zip(batch.namelist(), ('a', 'bad'), '甲乙'):
                raw = batch.read(name)
                self.assertEqual(raw, self.action('download', key)[0].read_bytes())
                self.assertEqual(documents(raw), ['第一卷 远方', '第一章 风声只有' + character + '。'])
        self.action('close')
        self.assertEqual(len(self.shelf.list()), 2)

    def test_safe_anonymous_profile_keeps_target_rich_content_and_backup(self):
        raw = fixture('目的地', 'TARGET_ONLY')
        info = self.action('stage', body=raw, name='target.epub')
        self.assertTrue(info['cover'])
        pid = self.action('confirm')['id']
        book = self.shelf.get(pid)
        self.assertEqual(book['metadata']['title'], '目的地')
        self.assertEqual(self.shelf.cover_image(pid)[1], 'image/png')
        backup = self.shelf.bundle(pid)
        restored = self.shelf.restore(backup)
        self.shelf.confirm(restored['id'], 0)
        result = self.shelf.export(restored['id'], 0)[0]
        self.assertEqual(documents(result), documents(self.action('download')[0].read_bytes()))
        for data in (result, backup):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                all_data = b''.join(z.read(n) for n in z.namelist()).decode(errors='ignore')
                for private in ['ONLY_MASTER', '样书私有标题', 'private-name', 'OWNER_ONLY', 'example.test/tracker']:
                    self.assertNotIn(private, all_data)
                self.assertIn('TARGET_ONLY', all_data)
                self.assertIn('line-height: 2.1', all_data)
                self.assertIn('text-align: right', all_data)
                self.assertIn('footnote', all_data)
                self.assertEqual(sum(n.endswith('pic.png') for n in z.namelist()), 1)

    def test_shelf_templates_edits_and_revision_guards(self):
        master = self.shelf.create_from_txt('样本'.encode(), '母版.txt')
        target = self.shelf.create_from_txt('第一章 出发\n初稿。'.encode(), '旧书.txt')
        master = self.shelf.edit(master['id'], master['revision'], [{'op': 'style', 'values': {'indent': 3}}])
        cid = target['tree'][0]['id']
        target = self.shelf.edit(target['id'], target['revision'], [
            {'op': 'chapter_style', 'id': cid, 'values': {'indent': 7}},
            {'op': 'metadata', 'values': {'description': '原简介', 'language': 'zh-Hans'}},
        ])
        self.start(project=master['id'])
        saved = [fingerprint(self.shelf.directory(b['id'])) for b in (master, target)]
        self.action('stage', body={'project': target['id']})
        copy = self.shelf.get(self.action('confirm')['id'])
        self.assertEqual(copy['metadata'], target['metadata'])
        self.assertEqual(copy['style']['indent'], 3)
        self.assertNotIn('style', copy['tree'][0])
        self.assertEqual(saved, [fingerprint(self.shelf.directory(b['id'])) for b in (master, target)])
        self.start(project=master['id'])
        self.action('stage', body={'project': target['id']})
        self.shelf.edit(target['id'], target['revision'], [{'op': 'style', 'values': {'line_height': 3}}])
        with self.assertRaisesRegex(BookError, '更新'):
            self.action('confirm')
        self.assertEqual(len(self.shelf.list()), 3)

    def test_cancel_remove_and_invalid_output_leave_no_projects(self):
        self.action('stage', body=fixture(dangling=True), name='dangling.epub')
        with self.assertRaises(BookError):
            self.action('confirm')
        self.action('remove')
        self.action('stage', body='无标题正文。'.encode(), name='书.txt')
        self.action('close')
        self.assertFalse(self.shelf.list())
        self.assertFalse(list(self.migrations.root.iterdir()))

    def test_converter_missing_and_protected_or_malformed(self):
        raw = bytearray(130)
        raw[60:68] = b'BOOKMOBI'
        raw[76:78] = (1).to_bytes(2, 'big')
        raw[78:82] = (88).to_bytes(4, 'big')
        raw[104:108] = b'MOBI'
        with patch('migration.converter', return_value=None):
            with self.assertRaisesRegex(BookError, 'Calibre'):
                convert_mobi(raw, self.migrations.root)
            raw[101] = 1
            with self.assertRaisesRegex(BookError, '保护'):
                convert_mobi(raw, self.migrations.root)
            with self.assertRaisesRegex(BookError, '损坏'):
                convert_mobi(raw[:95], self.migrations.root)

    def test_no_added_front_matter_and_unchanged_text(self):
        raw = '我的原始序言。\n## 第一章 云\n  第一段。\n***\n## 第二章 海\n原文。'
        self.action('stage', body=raw.encode(), name='原文.txt')
        self.action('confirm')
        self.assertEqual(''.join(documents(self.action('download')[0].read_bytes())), raw.replace('\n', ''))

    def test_keep_distinct_nav_and_reading_orders(self):
        from xml.etree import ElementTree as ET
        raw = fixture()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            toc = ET.fromstring(z.read('OEBPS/nav.xhtml'))
        sub = toc.findall('.//{*}ol')[-1]
        sub[:] = list(reversed(list(sub)))
        target = replace_files(raw, {'OEBPS/nav.xhtml': ET.tostring(toc)})
        self.action('stage', body=target, name='不同顺序.epub')
        result = self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            opf = ET.fromstring(z.read('EPUB/package.opf'))
            nav = ET.fromstring(z.read('EPUB/nav.xhtml'))
            order = [n.get('idref') for n in opf.findall('.//{*}itemref')]
            links = [n.get('href')[:-6] for n in nav.findall('.//{*}a')]
            self.assertEqual(set(order), set(links))
            self.assertLess(links.index(order[2]), links.index(order[1]))
            self.assertIn('第1章 起点', z.read('EPUB/' + order[1] + '.xhtml').decode())
        pid = result['id']
        self.assertIn('reading_order', self.shelf.get(pid))
        edited = self.shelf.edit(pid, 0, [{'op': 'include', 'id': order[1], 'included': False}])
        self.assertNotIn('reading_order', edited)
        self.assertIn('reading_order', self.shelf.undo(pid, edited['revision']))

    def test_interrupted_publish_is_retryable(self):
        self.action('stage', body='只有一份。'.encode(), name='书.txt')
        with patch.object(Path, 'rename', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.action('confirm')
        self.assertFalse(self.shelf.list())
        self.action('confirm')
        self.assertEqual(len(self.shelf.list()), 1)

    def test_reject_oversize_batch_before_import(self):
        with patch('migration.MAX_BOOKS', 1):
            self.action('stage', body='第一本'.encode(), name='一.txt')
            with self.assertRaisesRegex(BookError, '最多'):
                self.action('stage', 'b', b'broken', name='two.mobi')
            self.action('remove')
            self.action('stage', 'b', '第二本'.encode(), name='二.txt')
        self.assertEqual(self.shelf.list(), [])

    def test_template_and_migrated_preview_both_apply_divider(self):
        from books import builtin_template_epub
        raw = builtin_template_epub()
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            raw = replace_files(raw, {
                'OEBPS/chapter.xhtml': z.read('OEBPS/chapter.xhtml').replace(b'</body>', b'<hr class="rule"/></body>'),
                'OEBPS/style.css': z.read('OEBPS/style.css') + b' hr.rule {width:35%;border-top:1px solid #805631}'})
        master = self.shelf.create_from_file(raw, 'master.epub')
        master = self.shelf.upload(master['id'], raw, 'master.epub', 'template', master['revision'])
        page = self.shelf.preview(master['id'], master['tree'][0]['id']).decode()
        self.assertIn('class="rule studio-divider"', page)
        self.start(project=master['id'])
        info = self.action('stage', body='第一章 云\n多云。\n***\n放晴。'.encode(), name='test.txt')
        page = self.action('preview', chapter=info['chapters'][0]['id']).decode()
        self.assertIn('body hr, body .studio-divider { width: 35%', page)
        self.assertIn('class="studio-divider">***', page)

    def test_shelf_removal_is_identity_scoped_persistent_and_reversible(self):
        one = self.shelf.create_from_txt('正文甲'.encode(), 'same.txt')
        two = self.shelf.create_from_txt('正文乙'.encode(), 'same.txt')
        source_files = fingerprint(self.shelf.directory(one['id']))
        removed = self.shelf.remove_to_trash(one['id'])
        self.assertEqual(removed['id'], one['id'])
        self.assertEqual([item['id'] for item in self.shelf.list()], [two['id']])
        self.assertEqual(source_files, fingerprint(self.shelf.root / '.trash' / one['id']))
        with self.assertRaisesRegex(BookError, '不存在'):
            self.shelf.remove_to_trash(one['id'])
        restored = self.shelf.restore_from_trash(one['id'])
        self.assertEqual(restored['id'], one['id'])
        self.assertEqual({item['id'] for item in self.shelf.list()}, {one['id'], two['id']})
