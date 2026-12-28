"""Anthology regression fixtures use only local synthetic documents."""
import io
import tempfile
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from books import BookError, atomic_json, parse_xml, text_of
from migration import Migrations
from projects import Projects
from test_integration import fixture
from test_migration import fingerprint, illustrated_master


class BindingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.shelf = Projects(Path(tmp.name) / 'projects')
        self.manager = Migrations(self.shelf)
        self.addCleanup(self.manager.close)
        self.batch = self.manager.action('binding', {}, {})['batch']

    def action(self, operation, key='', body=None, **params):
        return self.manager.action(operation, dict(params, batch=self.batch, key=key), body)

    def test_order_notes_styles_same_names_and_saved_backup(self):
        project = self.shelf.create_from_file(fixture('同名', '山'), '同名.epub')
        pid = project['id']
        snapshot = fingerprint(self.shelf.directory(pid))
        self.action('stage', 'a', {'project': pid})
        self.action('stage', 'b', fixture('同名', '海'), name='同名.epub')
        self.action('stage', 'c', self.shelf.bundle(pid), name='原书.epubstudio')
        review = self.action('review', body=dict(order=['b', 'a', 'c'], title='山海合订'))
        self.assertEqual([n['title'] for n in review['tree'] if n['depth'] == 0], ['同名'] * 3)
        self.assertEqual(review['images'], 3)
        chapter = next(n for n in review['tree'] if n['title'] == '第1章 起点')
        preview = self.action('preview', review=review['review'], chapter=chapter['id'])
        self.assertIn('第一段正文 海', text_of(parse_xml(preview)))
        self.assertEqual(len(self.shelf.list()), 1)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.action('confirm', body=review), range(2)))
        self.assertEqual(results[0], results[1])
        self.action('close')
        self.assertEqual(len(self.shelf.list()), 2)
        result = results[0]['id']
        self.assertEqual(fingerprint(self.shelf.directory(pid)), snapshot)
        for book in (result, self.shelf.restore(self.shelf.bundle(result))['id']):
            self.shelf.confirm(book, 0)
            data, _ = self.shelf.render_export(book, 0)
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                self.assertEqual(sum(p.endswith('/pic.png') for p in archive.namelist()), 3)
                pages = {Path(p).name: parse_xml(archive.read(p)) for p in archive.namelist() if p.endswith('.xhtml')}
                for filename, page in pages.items():
                    note = page.find('.//{*}a[@id="ref"]')
                    if note is None:
                        continue
                    target = pages[note.get('href').split('#')[0]]
                    self.assertEqual(target.find('.//{*}a').get('href'), filename + '#ref')
                    self.assertIn('color:#345634', text_of(page))
                    self.assertIn('注释正文 ' + ('山' if '正文 山' in text_of(page) else '海'), text_of(target))

    def test_legacy_shelf_navigation_and_current_chapter_edits(self):
        book = self.shelf.create_from_file(illustrated_master(), 'older.epub')
        original = self.shelf.catalog(book['id'], book['sources'][0]['id'])
        original.pop('nav_paths')
        source = self.shelf.directory(book['id']) / 'sources' / original['id'] / 'source.json'
        atomic_json(source, original)
        txt = self.shelf.create_from_txt(b'prose', 'notes.txt')
        self.shelf.edit(txt['id'], txt['revision'], [{'op': 'paragraphs', 'id': txt['tree'][0]['id'],
                                                    'changes': [{'line': 0, 'text': '编辑后的正文'}]}])
        self.action('stage', 'a', {'project': book['id']})
        self.action('stage', 'b', {'project': txt['id']})
        review = self.action('review', body=dict(order=['a', 'b'], title='旧项目'))
        page = self.action('preview', review=review['review'], chapter=review['tree'][-1]['id'])
        self.assertIn('编辑后的正文', text_of(parse_xml(page)))
        self.assertEqual(self.shelf.load(book['id'])['state']['revision'], book['revision'])
        bound = self.action('confirm', body=review)
        self.assert_linked_navigation(bound['id'], 0)

    def test_title_page_link_requires_navigation_in_spine(self):
        book = self.shelf.create_from_file(illustrated_master(), 'title-link.epub')
        self.assert_linked_navigation(book['id'], book['revision'])

    def assert_linked_navigation(self, book, revision):
        self.shelf.confirm(book, revision)
        data, _ = self.shelf.render_export(book, revision)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            package = parse_xml(archive.read('EPUB/package.opf'))
            refs = package.findall('.//{*}itemref[@idref="nav"]')
            self.assertEqual([ref.get('linear') for ref in refs], ['no'])
            self.assertTrue(any(parse_xml(archive.read(path)).find('.//{*}a[@href="nav.xhtml"]') is not None
                                for path in archive.namelist() if path.endswith('.xhtml')))

    def test_missing_file_duplicate_retry_and_cancel(self):
        with self.assertRaises(BookError):
            self.action('stage', 'a', b'bad', name='同名.epub')
        first = self.action('stage', 'a', b'first', name='同名.txt')
        self.assertEqual(first, self.action('stage', 'a', b'first', name='同名.txt'))
        with self.assertRaises(BookError):
            self.action('stage', 'b', b'first', name='copy.txt')
        self.action('stage', 'b', b'second', name='同名.txt')
        review = self.action('review', body=dict(order=['a', 'b'], title='合订'))
        self.action('remove', 'a')
        with self.assertRaises(BookError):
            self.action('confirm', body=review)
        self.action('close')
        self.assertFalse(self.shelf.list())
        self.assertFalse((self.manager.root / self.batch).exists())

    def test_guard_current_revision_and_publish_retry(self):
        p = self.shelf.create_from_txt(b'one', 'one.txt')
        self.action('stage', 'a', {'project': p['id']})
        self.action('stage', 'b', b'two', name='two.txt')
        plan = dict(order=['a', 'b'], title='合订')
        review = self.action('review', body=plan)
        self.shelf.edit(p['id'], p['revision'], [{'op': 'metadata', 'values': {'title': '更名'}}])
        with self.assertRaises(BookError):
            self.action('confirm', body=review)
        self.action('remove', 'a')
        self.action('stage', 'a', {'project': p['id']})
        current = self.action('review', body=plan)
        with patch.object(Path, 'rename', side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.action('confirm', body=current)
        self.assertEqual(len(self.shelf.list()), 1)
        result = self.action('confirm', body=current)
        self.assertEqual(self.shelf.get(result['id'])['tree'][0]['title'], '更名')

    def test_template_can_be_borrowed_or_included(self):
        self.action('stage', 'a', b'one', name='one.txt')
        self.action('stage', 'b', b'two', name='two.txt')
        self.action('stage', 'c', fixture('母版'), name='sample.epub')
        request = dict(order=['c', 'b', 'a'], title='合订', template='c', include=True)
        included = self.action('review', body=request)
        self.assertEqual(included['tree'][0]['title'], '母版')
        review = self.action('review', body=dict(request, include=False))
        self.assertEqual([n['title'] for n in review['tree'] if not n['depth']], ['two', 'one'])
        with self.assertRaises(BookError):
            self.action('confirm', body=included)
        project = self.action('confirm', body=review)
        state = self.shelf.get(project['id'])
        self.assertEqual(len(state['sources']), 2)
        self.assertEqual(state['template_details']['filename'], 'sample.epub')
