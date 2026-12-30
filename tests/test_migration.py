"""Transfers use only synthetic books and never require a converter or model."""
import hashlib
import io
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from books import BookError, parse_xml, text_of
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
        self.shelf.confirm(one['id'], one['revision'])
        self.shelf.export(one['id'], one['revision'])
        source_files = fingerprint(self.shelf.directory(one['id']))
        with self.assertRaises(BookError):
            self.shelf.remove_to_trash(one['id'], one['revision'] - 1)
        self.assertEqual(len(self.shelf.list()), 2)
        removed = self.shelf.remove_to_trash(one['id'], one['revision'])
        self.assertEqual(removed['id'], one['id'])
        self.assertEqual([item['id'] for item in self.shelf.list()], [two['id']])
        self.assertEqual(source_files, fingerprint(self.shelf.root / '.trash' / one['id']))
        with self.assertRaisesRegex(BookError, '不存在'):
            self.shelf.remove_to_trash(one['id'], one['revision'])
        self.shelf = Projects(self.shelf.root)
        self.assertEqual([b['id'] for b in self.shelf.list(deleted=True)], [one['id']])
        restored = self.shelf.restore_from_trash(one['id'])
        self.assertEqual(restored['id'], one['id'])
        self.assertEqual({item['id'] for item in self.shelf.list()}, {one['id'], two['id']})


    def test_whole_master_repeats_layouts_and_roundtrips_edits(self):
        master = illustrated_master()
        q = self.migrations.action('master', {'name': 'master.epub'}, master)
        self.params = {'batch': q['batch']}
        review = self.action('inspect', body={})
        self.assertEqual([p['role'] for p in review['pages']], ['cover', 'front', 'volume', 'chapter', 'chapter', 'back'])
        self.assertEqual(review['author'], '云汀')
        self.action('choose', body={'mode': 'full'})
        raw = '第一卷 暮色\n第一章 远山\n晨光。\n***\n古城。\n第二章 海风\n潮落。\n第三章 明月\n松林。'.encode()
        info = self.action('stage', body=raw, name='同名.txt')
        self.action('stage', 'b', raw.replace('松林'.encode(), '溪流'.encode()), name='同名.txt')
        self.assertEqual(info['target'], '同名')
        self.assertIn('书籍信息', self.action('preview', chapter='page-1').decode())
        self.assertIn('明月', self.action('preview', chapter='nav').decode())
        first = self.action('confirm')
        second = self.action('confirm', 'b')
        self.assertNotEqual(first['title'], second['title'])
        self.assertNotEqual(first['id'], second['id'])
        with self.action('archive') as stream, zipfile.ZipFile(stream) as batch:
            self.assertEqual(len(batch.namelist()), 2)
            self.assertEqual(batch.read(batch.namelist()[0]), self.action('download')[0].read_bytes())
        with zipfile.ZipFile(self.action('download')[0]) as z:
            package = parse_xml(z.read('EPUB/package.opf'))
            refs = package.findall('.//{*}itemref[@idref="nav"]')
            self.assertEqual([ref.get('linear', 'yes') for ref in refs], ['yes'])
            book = b''.join(z.read(path) for path in z.namelist()).decode(errors='ignore')
            book += ''.join(text_of(parse_xml(z.read(path))) for path in z.namelist() if path.endswith('.xhtml'))
            for missing in ['母版原文', '溪流', 'data-studio-slot', 'scripted()', '旧章名', '印记']:
                self.assertNotIn(missing, book)
            for expected in ['晨', '松林', '云汀', '山水出版社', '原文标题：同名', '总计章节：总计 3 章',
                             'class="titlepage"', 'class="chapter-list"', 'ornament.png', 'cover-image']:
                self.assertIn(expected, book)
            self.assertEqual(book.count('class="night"'), 2)
            self.assertEqual(book.count('class="day"'), 1)
            self.assertEqual(book.count('class="part"'), 1)
        backup = self.shelf.bundle(first['id'])
        with zipfile.ZipFile(io.BytesIO(backup)) as z:
            for path in z.namelist():
                self.assertNotIn('母版原文'.encode(), z.read(path))
        restored = self.shelf.restore(backup)
        pid = restored['id']
        chapter = info['chapters'][1]['id']
        changed = self.shelf.edit(pid, 0, [{'op': 'rename', 'id': chapter, 'title': '第一章 新标题', 'sync_body': True},
                                           {'op': 'style', 'values': {'line_height': 2.5}}])
        self.shelf.confirm(pid, changed['revision'])
        data, _ = self.shelf.export(pid, changed['revision'])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            html = z.read('EPUB/' + chapter + '.xhtml').decode()
            self.assertIn('第一章 新标题', html)
            self.assertIn('line-height: 2.5', html)
            self.assertIn('class="night"', html)

    def test_whole_master_from_shelf_keeps_notes_and_anchors(self):
        master = self.shelf.create_from_file(illustrated_master(), '母版.epub')
        target = self.shelf.create_from_file(fixture('目标', '独有文字'), '正文.epub')
        saved = [fingerprint(self.shelf.directory(b['id'])) for b in (master, target)]
        q = self.migrations.action('master', {}, {'project': master['id']})
        self.params = {'batch': q['batch']}
        self.action('choose', body={'mode': 'full'})
        self.action('stage', body={'project': target['id']})
        self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            html = ''.join(z.read(path).decode() for path in z.namelist() if path.endswith('.xhtml'))
            html += ''.join(text_of(parse_xml(z.read(path))) for path in z.namelist() if path.endswith('.xhtml'))
            for expected in ['#note', '#ref', '独有文字', 'epub:type="footnote"', 'src="assets/', '第一段正文', '<em>强调</em>']:
                self.assertIn(expected, html)
            self.assertNotIn('母版原文', html)
        self.assertEqual(saved, [fingerprint(self.shelf.directory(b['id'])) for b in (master, target)])

    def test_saved_full_project_can_be_reused_in_both_modes(self):
        self.params = {'batch': self.migrations.action('master', {'name': 'a.epub'}, illustrated_master())['batch']}
        self.action('choose', body={'mode': 'full'})
        self.action('stage', body='第一章 书架\n旧稿。'.encode(), name='书稿.txt')
        pid = self.action('confirm')['id']
        self.action('close')
        self.shelf.edit(pid, 0, [{'op': 'metadata', 'values': {'author': '修订作者'}}])
        self.start(project=pid)
        self.assertEqual(self.action('inspect', body={})['author'], '修订作者')
        self.action('choose', body={'mode': 'full'})
        info = self.action('stage', body='第一章 新书\n独立新稿。'.encode(), name='第二本.txt')
        html = self.action('preview', chapter=info['chapters'][0]['id']).decode()
        self.assertIn('class="night"', html)
        self.assertIn('独立新稿', text_of(parse_xml(html)))
        self.assertNotIn('旧稿', text_of(parse_xml(html)))

    def test_whole_master_short_target_rewrites_svg_and_strips_active_content(self):
        original = illustrated_master()
        with zipfile.ZipFile(io.BytesIO(original)) as z:
            chapter = z.read('OPS/one.xhtml').decode().replace('ornament.png', 'icons/branch.svg')
            opf = z.read('OPS/book.opf').decode().replace('</manifest>',
                '<item id="branch" href="icons/branch.svg" media-type="image/svg+xml"/></manifest>')
        raw = replace_files(original, {'OPS/book.opf': opf,
            'OPS/one.xhtml': chapter.replace('<header>', '<header onclick="scripted()"><script>scripted()</script>'),
            'OPS/styles/book.css': '''@import "base.css" screen; p::before {content: "";}'''})
        data = io.BytesIO(raw)
        with zipfile.ZipFile(data, 'a') as z:
            z.writestr('OPS/icons/branch.svg', '''<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
                <script>scripted()</script><image onload="scripted()" xlink:href="../ornament.png"/></svg>''')
        self.params = {'batch': self.migrations.action('master', {'name': 'a.epub'}, data.getvalue())['batch']}
        self.assertTrue(self.action('inspect', body={})['warnings'])
        self.action('choose', body={'mode': 'full'})
        self.action('stage', body='第一章 短篇\n唯一正文'.encode(), name='短篇.txt')
        self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            book = b''.join(z.read(path) for path in z.namelist())
            self.assertNotIn(b'scripted()', book)
            self.assertNotIn(b'class="day"', book)
            self.assertIn(b'@media screen', book)
            self.assertIn(b'xlink:href="../ornament.png"', book)

    def test_whole_master_blocks_mixed_nav_and_keeps_separate_reading_order(self):
        self.params = {'batch': self.migrations.action('master', {'name': 'a.epub'}, illustrated_master())['batch']}
        self.action('choose', body={'mode': 'full'})
        original = fixture()
        with zipfile.ZipFile(io.BytesIO(original)) as z:
            toc = z.read('OEBPS/nav.xhtml').decode()
        mixed = replace_files(original, {'OEBPS/nav.xhtml': toc.replace('</body>', '<p>第一章 原文</p></body>')})
        with self.assertRaisesRegex(BookError, '混排'):
            self.action('stage', body=mixed, name='正文.epub')
        from xml.etree import ElementTree as ET
        nav = parse_xml(toc)
        sub = nav.findall('.//{*}ol')[-1]
        sub[:] = list(reversed(list(sub)))
        target = replace_files(original, {'OEBPS/nav.xhtml': ET.tostring(nav)})
        self.action('stage', body=target, name='正文.epub')
        self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            opf = parse_xml(z.read('EPUB/package.opf'))
            order = [n.get('idref') for n in opf.findall('.//{*}itemref') if n.get('idref').startswith('n') and n.get('idref') != 'nav']
            navigation = parse_xml(z.read('EPUB/nav.xhtml'))
            links = [n.get('href')[:-6] for n in navigation.findall('.//{*}a')]
            self.assertLess(links.index(order[2]), links.index(order[1]))
            self.assertIn('第1章 起点', z.read('EPUB/' + order[1] + '.xhtml').decode())
            self.assertIn('class="night"', z.read('EPUB/' + order[1] + '.xhtml').decode())

    def test_whole_master_rejects_unmapped_and_external_styles(self):
        for css in ['p {background:url(https://example.test/a)}', '@import "../../escape.css";',
                    'body{ background:u\\72l(https://example.test/a)}', 'p:before{content:"母版原文"}']:
            self.action('close')
            raw = replace_files(illustrated_master(), {'OPS/styles/base.css': css})
            self.params = {'batch': self.migrations.action('master', {'name': 'a.epub'}, raw)['batch']}
            with self.assertRaises(BookError):
                self.action('choose', body={'mode': 'full', 'roles': ['omit'] * 6})
            self.action('choose', body={'mode': 'full'})
            with self.assertRaises(BookError):
                self.action('stage', body='正文'.encode(), name='原文.txt')
            self.assertFalse(self.shelf.list())

    def test_epub2_master_front_back_header_img_seq_title_and_legacy_fonts(self):
        from test_integration import PNG
        master = epub2_duokan_master(PNG)
        q = self.migrations.action('master', {'name': 'epub2-master.epub'}, master)
        self.params = {'batch': q['batch']}
        review = self.action('inspect', body={})
        roles = [p['role'] for p in review['pages']]
        self.assertEqual(roles, ['cover', 'front', 'front', 'volume', 'chapter', 'chapter', 'back'])
        self.assertEqual(review['summary'], {'cover': 1, 'front': 2, 'volume': 1, 'chapter': 2, 'back': 1, 'omit': 0})

        self.action('choose', body={'mode': 'full'})
        target_raw = fixture('新编正文', '加料独有段落')
        # Add an extra prologue chapter with subheading and a *** scene break to target.
        with zipfile.ZipFile(io.BytesIO(target_raw)) as z:
            ch = z.read('OEBPS/chapter.xhtml').decode()
            target = replace_files(target_raw, {
                'OEBPS/chapter.xhtml': ch.replace('第1章 起点', '第1章 晨曦初露').replace('第一段正文', '第一段正文</p><p>***</p><p>分隔后正文')
            })
        info = self.action('stage', body=target, name='target.epub')
        self.assertTrue(info['cover'])
        self.assertGreater(info['chars'], 0)
        res = self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            self.assertIsNone(z.testzip())
            opf = parse_xml(z.read('EPUB/package.opf'))
            self.assertEqual(opf.findtext('.//{http://purl.org/dc/elements/1.1/}title'), '源本精排')
            self.assertTrue(opf.findall('.//{*}meta[@name="cover"]'))
            xhtmls = {p: z.read(p).decode() for p in z.namelist() if p.endswith('.xhtml')}
            all_html = '\n'.join(xhtmls.values())
            for expected in ['class="speci"', 'class="oval"', 'class="ovaltitle"', 'class="ovaltxt"',
                             '原文标题：新编正文', 'top-img-box', 'topimg.png',
                             '<span class="chapter-sequence-number">第1章</span><br />', '晨曦初露',
                             'class="cc"', 'cc.png', '加料独有段落', '分隔后正文', 'local("宋体")']:
                self.assertIn(expected, all_html)
            for leaked in ['源本旧正文', '排版说明文字', '内容简介引用段', '完本感言', '感谢阅读']:
                self.assertNotIn(leaked, all_html)
            self.assertNotIn('res:///', all_html)
            self.assertNotIn('file:///', all_html)
            self.assertNotIn(', ;', all_html)
            # Confirm normalized target prose is preserved without loss.
            chapter_texts = ''.join(text_of(parse_xml(html)) for path, html in xhtmls.items() if path.startswith('EPUB/n'))
            self.assertIn('第1章晨曦初露', chapter_texts.replace(' ', '').replace('\n', ''))
            self.assertIn('分隔后正文', chapter_texts)

    def test_full_master_options_override_title_author_and_matter(self):
        from test_integration import PNG
        master = epub2_duokan_master(PNG)
        q = self.migrations.action('master', {'name': 'epub2-master.epub'}, master)
        self.params = {'batch': q['batch']}
        self.action('inspect', body={})
        self.action('choose', body={
            'mode': 'full',
            'options': {
                'title_from': 'target',
                'author_fallback': True,
                'keep_front': False,
                'keep_back': False,
            },
        })
        self.action('stage', body=fixture('目标书名', '目标独有正文'), name='target.epub')
        res = self.action('confirm')
        self.assertEqual(res['title'], '目标书名 · 迁移版')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            opf = parse_xml(z.read('EPUB/package.opf'))
            self.assertEqual(opf.findtext('.//{http://purl.org/dc/elements/1.1/}title'), '目标书名')
            self.assertEqual(opf.findtext('.//{http://purl.org/dc/elements/1.1/}creator'), '测试作者')
            all_html = ''.join(z.read(p).decode() for p in z.namelist() if p.endswith('.xhtml'))
            self.assertNotIn('制作说明', all_html)
            self.assertNotIn('完本感言', all_html)
            self.assertIn('目标独有正文', all_html)
            self.assertIn('topimg.png', all_html)

    def test_styled_front_back_replaces_target_info_intro_afterword_and_links(self):
        from test_integration import PNG
        master = epub2_duokan_master(PNG)
        with zipfile.ZipFile(io.BytesIO(master)) as z:
            inst = z.read('OEBPS/Text/instruction.html').decode()
            inst = inst.replace(
                '</head>',
                '<style>.oval{background:rgba(0,0,0,0.6);border:3px solid #ac6d27}.ovaltitle{color:#F9CC3A}.ovaltxt{color:#A5C036}.ovalnote{color:#E2DA9A}.line{border:dotted #A2906A}</style></head>'
            ).replace(
                '<body class="speci">',
                '<body class="speci"><div class="shadow">'
            ).replace(
                '</div></body>',
                '<hr class="line"/><p class="ovalnote">旧注</p></div></div></body>'
            )
            ins2 = '<html xmlns="http://www.w3.org/1999/xhtml"><head><title></title></head><body><p>为了获得最佳阅读效果，请使用多看阅读设置：</p><ol><li>排版设为无</li><li>背景为预设</li><li>字体大小</li></ol></body></html>'
            opf = z.read('OEBPS/content.opf').decode()
            opf = opf.replace('<item id="p1" href="Text/instruction.html" media-type="application/xhtml+xml"/>',
                              '<item id="p1" href="Text/instruction.html" media-type="application/xhtml+xml"/><item id="p_ins2" href="Text/ins2.html" media-type="application/xhtml+xml"/>')
            opf = opf.replace('<itemref idref="p1"/>', '<itemref idref="p1"/><itemref idref="p_ins2"/>')
            master = replace_files(master, {'OEBPS/Text/instruction.html': inst, 'OEBPS/content.opf': opf})
        buf = io.BytesIO(master)
        with zipfile.ZipFile(buf, 'a') as z:
            z.writestr('OEBPS/Text/ins2.html', ins2.encode())
        master = buf.getvalue()

        # Build a synthetic target book with book-info, dc:description, safe & unsafe links, and an afterword.
        target = fixture('目标佳作', '正文首段内容')
        with zipfile.ZipFile(io.BytesIO(target)) as z:
            t_opf = z.read('OEBPS/book.opf').decode()
            t_nav = z.read('OEBPS/nav.xhtml').decode()
        book_info_html = '''<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>书籍信息</title></head><body epub:type="frontmatter"><section epub:type="titlepage"><h1 class="book-title"><a href="https://example.com/book/42">《目标佳作》</a></h1><p class="book-author">作者：目标作者</p><p class="book-source">来源：<a href="https://example.com/book/42">https://example.com/book/42</a></p><p class="book-status">状态：已完结</p></section></body></html>'''
        afterword_html = '''<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>后记</title></head><body epub:type="backmatter"><section epub:type="afterword"><h1>后记</h1><p>感谢支持，详见 <a href="https://example.com/after">官方说明</a> 与 <a href="javascript:alert(1)">恶意脚本</a>。</p></section></body></html>'''
        t_opf = t_opf.replace('<dc:creator>测试作者</dc:creator>', '<dc:creator>目标作者</dc:creator>').replace(
            '</metadata>', '<dc:description>这是目标书的简介第一段。\n简介第二段。</dc:description></metadata>')
        t_opf = t_opf.replace('</manifest>', '<item id="binfo" href="book-info.xhtml" media-type="application/xhtml+xml"/><item id="aw" href="afterword.xhtml" media-type="application/xhtml+xml"/></manifest>')
        t_opf = t_opf.replace('<itemref idref="chap"/>', '<itemref idref="binfo"/><itemref idref="chap"/>').replace('</spine>', '<itemref idref="aw"/></spine>')
        t_nav = t_nav.replace('<ol>', '<ol><li><a href="book-info.xhtml">书籍信息</a></li>', 1).replace('</ol>', '<li><a href="afterword.xhtml">后记</a></li></ol>', 1)
        target_buf = io.BytesIO(replace_files(target, {'OEBPS/book.opf': t_opf, 'OEBPS/nav.xhtml': t_nav}))
        with zipfile.ZipFile(target_buf, 'a') as z:
            z.writestr('OEBPS/book-info.xhtml', book_info_html)
            z.writestr('OEBPS/afterword.xhtml', afterword_html)

        q = self.migrations.action('master', {'name': 'styled-master.epub'}, master)
        self.params = {'batch': q['batch']}
        review = self.action('inspect', body={})
        ins2_page = next(p for p in review['pages'] if p['path'].endswith('ins2.html'))
        self.assertEqual(ins2_page['matter_kind'], 'reader_guide')
        self.assertFalse(ins2_page['replaceable'])
        self.assertEqual(ins2_page['default_matter_mode'], 'omit')

        self.action('choose', body={'mode': 'full'})
        info = self.action('stage', body=target_buf.getvalue(), name='target.epub')
        reports = {r['label']: r for r in info['matter_report']}
        self.assertEqual(reports['制作说明']['action'], 'replaced')
        self.assertEqual(reports['ins2']['action'], 'omitted')
        self.assertEqual(reports['内容简介']['action'], 'replaced')
        self.assertEqual(reports['完本感言']['action'], 'replaced')

        self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            self.assertIsNone(z.testzip())
            xhtmls = {p: z.read(p).decode() for p in z.namelist() if p.endswith('.xhtml')}
            all_html = '\n'.join(xhtmls.values())
            # Styled cards & dark-surface high-contrast link color preserved, target info & afterword injected.
            self.assertIn('class="shadow"', all_html)
            self.assertIn('class="oval"', all_html)
            self.assertIn('原文标题：目标佳作', all_html)
            self.assertIn('原文作者：目标作者', all_html)
            self.assertIn('href="https://example.com/book/42"', all_html)
            self.assertIn('是否完结：已完结', all_html)
            self.assertIn('#ffd97d', all_html)
            self.assertIn('这是目标书的简介第一段。', all_html)
            self.assertIn('class="post"', all_html)
            self.assertIn('class="ps"', all_html)
            self.assertIn('href="https://example.com/after"', all_html)
            self.assertNotIn('javascript:alert', all_html)
            # Reader guide and unrelated source text must not leak.
            for leaked in ['多看阅读设置', '排版说明文字', '旧注', '内容简介引用段', '感谢阅读']:
                self.assertNotIn(leaked, all_html)

    def test_matter_per_page_keep_source_omit_and_unreplaceable_guard(self):
        from test_integration import PNG
        master = epub2_duokan_master(PNG)
        with zipfile.ZipFile(io.BytesIO(master)) as z:
            pre = z.read('OEBPS/Text/pretxt.html').decode()
            # Turn pretxt into a table-only unreplaceable front page.
            master = replace_files(master, {
                'OEBPS/Text/pretxt.html': pre.replace('<div class="foot"><blockquote><p>内容简介引用段。</p></blockquote></div>',
                                                      '<table><tr><td>表格内容</td></tr></table>')
            })
        q = self.migrations.action('master', {'name': 'master.epub'}, master)
        self.params = {'batch': q['batch']}
        review = self.action('inspect', body={})
        pre_page = next(p for p in review['pages'] if p['path'].endswith('pretxt.html'))
        post_page = next(p for p in review['pages'] if p['path'].endswith('post.html'))
        self.assertFalse(pre_page['replaceable'])
        self.assertEqual(pre_page['default_matter_mode'], 'omit')
        # Trying to force 'replace' on an unreplaceable page raises a clear BookError instead of crashing.
        with self.assertRaisesRegex(BookError, '结构特殊'):
            self.action('choose', body={'mode': 'full', 'options': {'matter_modes': {str(pre_page['index']): 'replace'}}})

        # User explicitly keeps source text on pretxt and post, while omitting instruction.
        inst_page = next(p for p in review['pages'] if p['path'].endswith('instruction.html'))
        self.action('choose', body={
            'mode': 'full',
            'options': {
                'matter_modes': {
                    str(inst_page['index']): 'omit',
                    str(pre_page['index']): 'keep_source',
                    str(post_page['index']): 'keep_source',
                }
            },
        })
        info = self.action('stage', body=fixture('目标', '正文'), name='target.epub')
        reports = {r['label']: r for r in info['matter_report']}
        self.assertEqual(reports['制作说明']['action'], 'omitted')
        self.assertEqual(reports['内容简介']['action'], 'kept')
        self.assertEqual(reports['完本感言']['action'], 'kept')
        self.action('confirm')
        with zipfile.ZipFile(self.action('download')[0]) as z:
            all_html = '\n'.join(z.read(p).decode() for p in z.namelist() if p.endswith('.xhtml'))
            self.assertIn('表格内容', all_html)
            self.assertIn('感谢阅读', all_html)
            self.assertNotIn('排版说明文字', all_html)


def epub2_duokan_master(png_bytes):
    pages = {
        'Text/cover.html': ('Cover', '<body><div class="cover"><img class="cover" src="../Images/cover.jpg" alt=""/></div></body>'),
        'Text/instruction.html': ('简版制作说明', '<body class="speci"><div class="oval"><h3 class="ovaltitle">制作说明</h3><p class="ovaltxt">排版说明文字。</p></div></body>'),
        'Text/pretxt.html': ('', '<body><h3 title="内容简介" style="display: none;" id="sigil_toc_id_1"></h3><div class="foot"><blockquote><p>内容简介引用段。</p></blockquote></div></body>'),
        'Text/chapter1.html': ('chapter 1 - 0', '<body class="head"><h1 class="vol-title"><span>第一卷</span><br/> 卷名示例</h1></body>'),
        'Text/chapter2.html': ('chapter 2 - 0', '<body><div class="top-img-box"><img class="top-img" src="../Images/topimg.png" alt="top"/></div><h2 class="chapter-title"><span class="chapter-sequence-number">第一章</span><br/> 源本旧标题</h2><p>源本旧正文首段。</p><div class="cc"><img class="cc" src="../Images/cc.png" alt="cc"/></div><p>源本旧正文次段。</p></body>'),
        'Text/chapter3.html': ('chapter 3 - 0', '<body><div class="top-img-box"><img class="top-img" src="../Images/topimg.png" alt="top"/></div><h2 class="chapter-title"><span class="chapter-sequence-number">第二章</span><br/> 源本第二章</h2><p>源本旧正文三段。</p><div class="cc"><img class="cc" src="../Images/cc.png" alt="cc"/></div><p>源本旧正文四段。</p></body>'),
        'Text/post.html': ('', '<body><h1 class="post">完本感言</h1><p class="ps">感谢阅读。</p></body>'),
    }
    css_fonts = '''@font-face {
        font-family: "zw";
        src: local("宋体"), local("Songti SC"), url(../Fonts/zw.ttf), url(res:///opt/sony/ebook/FONT/zw.ttf), url(file:///mnt/us/DK_System/system/fonts/zw.ttf);
    }'''
    css_main = '''@import url("../Styles/fonts.css");
    body { font-family: "zw", serif; }
    .speci { background: #c10e2f url(../Images/missing-bg.png) no-repeat top; }
    h2.chapter-title { text-align: center; }
    span.chapter-sequence-number { font-size: 0.7em; }
    .top-img-box, .cc { text-align: center; }'''
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        manifest = ['<item id="ncxtoc" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                    '<item id="fonts_css" href="Styles/fonts.css" media-type="text/css"/>',
                    '<item id="main_css" href="Styles/main.css" media-type="text/css"/>',
                    '<item id="cover.jpg" href="Images/cover.jpg" media-type="image/jpeg"/>',
                    '<item id="topimg.png" href="Images/topimg.png" media-type="image/png"/>',
                    '<item id="cc.png" href="Images/cc.png" media-type="image/png"/>']
        z.writestr('OEBPS/Styles/fonts.css', css_fonts)
        z.writestr('OEBPS/Styles/main.css', css_main)
        z.writestr('OEBPS/Images/cover.jpg', png_bytes)
        z.writestr('OEBPS/Images/topimg.png', png_bytes)
        z.writestr('OEBPS/Images/cc.png', png_bytes)
        spine = []
        for idx, (path, (title, body)) in enumerate(pages.items()):
            iid = f'p{idx}'
            manifest.append(f'<item id="{iid}" href="{path}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="{iid}"/>')
            z.writestr('OEBPS/' + path, f'<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title><link rel="stylesheet" href="../Styles/fonts.css" type="text/css"/><link rel="stylesheet" href="../Styles/main.css" type="text/css"/></head>{body}</html>')
        z.writestr('OEBPS/toc.ncx', '''<?xml version="1.0" encoding="utf-8"?>
        <ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
          <head><meta name="dtb:uid" content="epub2-test"/></head><docTitle><text>源本精排</text></docTitle>
          <navMap>
            <navPoint id="np1" playOrder="1"><navLabel><text>制作说明</text></navLabel><content src="Text/instruction.html"/></navPoint>
            <navPoint id="np2" playOrder="2"><navLabel><text>内容简介</text></navLabel><content src="Text/pretxt.html#sigil_toc_id_1"/></navPoint>
            <navPoint id="np3" playOrder="3"><navLabel><text>第一卷 卷名示例</text></navLabel><content src="Text/chapter1.html"/>
              <navPoint id="np4" playOrder="4"><navLabel><text>第一章 源本旧标题</text></navLabel><content src="Text/chapter2.html"/></navPoint>
              <navPoint id="np5" playOrder="5"><navLabel><text>第二章 源本第二章</text></navLabel><content src="Text/chapter3.html"/></navPoint>
            </navPoint>
            <navPoint id="np6" playOrder="6"><navLabel><text>完本感言</text></navLabel><content src="Text/post.html"/></navPoint>
          </navMap>
        </ncx>''')
        z.writestr('OEBPS/content.opf', '''<?xml version="1.0" encoding="utf-8"?>
        <package version="2.0" unique-identifier="uid" xmlns="http://www.idpf.org/2007/opf">
          <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
            <dc:identifier id="uid">epub2-test</dc:identifier>
            <dc:title>源本精排</dc:title>
            <dc:language>zh-CN</dc:language>
            <dc:rights>EasyPub Synthetic</dc:rights>
            <meta name="cover" content="cover.jpg"/>
          </metadata>
          <manifest>''' + ''.join(manifest) + '</manifest><spine toc="ncxtoc">' + ''.join(spine) + '</spine></package>')
    return out.getvalue()


def illustrated_master(cover=None, ornament=None, font=None):
    from test_integration import PNG
    pages = {
        'cover': ('封面', 'cover', '<img src="cover.png" alt="溪山集"/>'),
        'title': ('扉页', 'titlepage', '<h1>溪山集</h1><p>云汀</p><a href="nav.xhtml">目录</a>'),
        'nav': ('目录', 'contents', '<nav epub:type="toc"><h1>目录</h1><ol class="chapter-list"><li><a href="part.xhtml">旧卷名</a><ol><li><a href="one.xhtml">旧章名</a></li><li><a href="two.xhtml">旧章名</a></li></ol></li></ol></nav>'),
        'part': ('第一卷', 'part', '<section epub:type="part"><h1>旧卷名</h1></section>'),
        'back': ('后记', 'backmatter', '<h2>印记</h2><p>山水出版社</p>'),
    }
    for key, style in [('one', 'night'), ('two', 'day')]:
        pages[key] = ('旧章名', style, '<section class="folio" epub:type="chapter"><header><img class="ornament" src="ornament.png" alt=""/><h2 class="caption"><span>旧章名</span></h2></header><div class="prose"><p class="lead"><span class="initial">母</span>版原文，山影倒映在湖面上。</p><p class="line">天光渐亮，远处的渡船正向岸边驶来。</p><p class="divider">***</p><p class="line">青石小路上，风吹过长长的树影。</p></div></section>')
    files = {'cover.png': ('image/png', cover or PNG), 'ornament.png': ('image/png', ornament or PNG),
             'styles/book.css': ('text/css', '@import "base.css"; .day .caption{color:#904129}.night .caption{color:#16605b}'),
             'styles/base.css': ('text/css', '''body{margin:2em;color:#273d42;background:#fcf9f1;font-family:Leaf,serif}
                 .folio>header{text-align:center}.ornament{width:74px}.caption{font-size:1.55em;letter-spacing:.12em;margin:.45em 0 1.35em}
                 .prose p{line-height:1.9;font-size:1.04em}.line{text-indent:2em}.lead{color:#325350}.initial{float:left;font-size:2.5em;line-height:1.2;margin-right:.16em;color:#904129}
                 .divider{color:#904129;letter-spacing:1em;text-align:center}.part,.titlepage,.backmatter{text-align:center;padding-top:20%}.cover{margin:0;text-align:center}.cover img{max-width:100%;max-height:98vh}
                 .chapter-list a{color:#165c59;text-decoration:none;line-height:2.4}.chapter-list{border-block:1px solid #bdb99e}''')}
    if font:
        files['fonts/leaf.woff2'] = ('font/woff2', font)
        files['styles/base.css'] = ('text/css', '@font-face{font-family:Leaf;src:url(../fonts/leaf.woff2)}' + files['styles/base.css'][1])
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('mimetype', 'application/epub+zip')
        z.writestr('META-INF/container.xml', '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="OPS/book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        manifest = []
        for key, (title, cls, markup) in pages.items():
            prop = ' properties="nav"' if key == 'nav' else ''
            manifest.append(f'<item id="{key}" href="{key}.xhtml" media-type="application/xhtml+xml"{prop}/>')
            z.writestr('OPS/' + key + '.xhtml', f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" lang="zh-CN"><head><title>{title}</title><link rel="stylesheet" href="styles/book.css"/></head><body class="{cls}">{markup}</body></html>')
        for i, (path, (media, data)) in enumerate(files.items()):
            prop = ' properties="cover-image"' if path == 'cover.png' else ''
            manifest.append(f'<item id="res{i}" href="{path}" media-type="{media}"{prop}/>')
            z.writestr('OPS/' + path, data)
        spine = ''.join(f'<itemref idref="{key}"/>' for key in ('cover', 'title', 'nav', 'part', 'one', 'two', 'back'))
        z.writestr('OPS/book.opf', '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:6734ec63-ea24-47fa-8959-65a325e29214</dc:identifier><dc:title>溪山集</dc:title><dc:language>zh-CN</dc:language><dc:creator>云汀</dc:creator><dc:publisher>山水出版社</dc:publisher><meta property="dcterms:modified">2026-01-01T00:00:00Z</meta></metadata><manifest>' + ''.join(manifest) + '</manifest><spine>' + spine + '</spine></package>')
    return out.getvalue()
