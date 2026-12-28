"""Selection formatting uses the same immutable XHTML and history as text edits."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import editing
from books import BookError, Renderer, local, parse_xml, text_of, walk
from projects import Projects
from test_integration import fixture


class FormatTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Projects(Path(tmp.name))
        book = '第一章 春\n甲🌱乙丙丁\n春风拂面。\n路旁。\n第二章 秋\n明月。'
        self.state = self.store.create_from_txt(book.encode(), '四季.txt')
        self.pid = self.state['id']
        self.chapter = self.state['tree'][0]['id']

    def edit(self, **op):
        self.state = self.store.edit(self.pid, self.state['revision'], [dict(op, id=self.chapter)])

    def apply(self, **values):
        op = dict(op='format', first=1, last=2, start=2, end=2, mark='bold', value=True)
        self.edit(**{**op, **values})

    def rows(self):
        return self.store.read_chapter(self.pid, self.chapter)['rows']

    def exports(self):
        revision = self.state['revision']
        self.store.confirm(self.pid, revision)
        epub, _ = self.store.render_export(self.pid, revision)
        text, _ = self.store.export_text(self.pid, revision)
        with zipfile.ZipFile(io.BytesIO(epub)) as archive:
            return {name: archive.read(name) for name in archive.namelist()}, text

    def test_scope_overlaps_history_and_publication(self):
        doc = self.store.load(self.pid)
        doc['state']['extra'] = {'draft': [7, '测试草稿']}
        doc['state']['tree'][0]['style'] = {'line_height': 1.8}
        doc['state']['noise_records'] = ['private-test-record']
        self.store.save(doc)
        original, txt = self.exports()
        self.apply()
        self.apply(first=1, last=1, start=1, end=4, mark='italic')
        self.apply(mark='underline')
        self.apply(mark='strike')
        self.apply(mark='align', value='center')
        rows = self.rows()
        self.assertEqual(rows[1]['runs'], [[1, 2, ['italic']], [2, 4, ['bold', 'italic', 'underline', 'strike']],
                                           [4, 5, ['bold', 'underline', 'strike']]])
        self.assertEqual(rows[2]['runs'], [[0, 2, ['bold', 'underline', 'strike']]])
        self.assertEqual([row.get('align') for row in rows], [None, 'center', 'center', None])
        self.assertNotIn('runs', rows[3])
        self.apply(mark='clear', last=1, end=3)
        self.assertEqual(self.rows()[1]['runs'][1][:2], [3, 4])
        self.assertEqual(self.rows()[1]['align'], 'center')
        self.state = self.store.undo(self.pid, self.state['revision'])
        self.assertEqual(self.rows(), rows)
        self.state = self.store.undo(self.pid, self.state['revision'], redo=True)
        self.assertEqual(self.rows()[1]['runs'][1][:2], [3, 4])
        restored = self.store.restore(self.store.bundle(self.pid))
        self.assertEqual(self.store.read_chapter(restored['id'], self.chapter)['rows'], self.rows())
        self.assertEqual(self.state['extra'], doc['state']['extra'])
        self.assertEqual(self.state['tree'][1], doc['state']['tree'][1])
        preview = self.store.preview(self.pid, self.chapter)
        self.assertIn(b'line-height: 1.8', preview)
        self.assertIn(b'text-align: center', preview)
        files, edited_txt = self.exports()
        self.assertEqual(txt, edited_txt)
        self.assertEqual(original['EPUB/nav.xhtml'], files['EPUB/nav.xhtml'])
        content = b''.join(files.values())
        self.assertNotIn(b'private-test-record', content)
        self.assertNotIn(b'data-ns-', content)
        self.assertIn(b'text-decoration: underline line-through', content)
        self.assertIn(b'font-weight: bold', content)
        self.assertIn(b'font-style: italic', content)

    def test_edit_split_and_toggle_formatted_paragraph(self):
        self.apply()
        self.apply(last=1, start=3, end=4, value=False)
        self.assertEqual(self.rows()[1]['runs'], [[2, 3, ['bold']], [4, 5, ['bold']]])
        self.apply(last=1, start=3, end=4)
        self.assertEqual(self.rows()[1]['runs'], [[2, 5, ['bold']]])
        self.edit(op='paragraphs', changes=[dict(line=1, text='甲🌱新乙丙丁', runs=[[3, 6, ['bold']]])])
        self.edit(op='split', line=1, offset=4)
        self.assertEqual(self.rows()[1]['runs'], [[3, 4, ['bold']]])
        self.chapter = self.state['created_ids'][0]
        self.assertEqual(self.rows()[0]['text'], '丙丁')
        self.assertEqual(self.rows()[0]['runs'], [[0, 2, ['bold']]])

    def test_plain_insertion_into_formatted_text_keeps_both_sides(self):
        self.apply()
        doc = self.store.load(self.pid)
        state = doc['state']
        entry = state['tree'][0]
        cid = entry['segments'][0]
        renderer = Renderer(self.store.directory(self.pid), state)
        body = editing.read_piece(renderer, cid)
        paragraph = list(editing.blocks(body))[1]
        self.assertEqual(paragraph.text, '甲🌱乙丙丁')
        paragraph.text = '甲🌱乙补入丙丁'
        editing.store_pieces(renderer, state, entry, cid, [body])
        self.store.save(doc)
        self.assertEqual(self.rows()[1]['runs'], [[2, 3, ['bold']], [5, 7, ['bold']]])
        self.assertEqual(self.rows()[2]['runs'], [[0, 2, ['bold']]])

    def test_invalid_selection_and_rich_epub_are_atomic(self):
        for bad in [dict(start=True), dict(end=-1), dict(first=4), dict(last=1, end=2),
                    dict(value='url()'), dict(mark='style'), dict(mark='align', value='left;color:red')]:
            with self.assertRaises(BookError):
                self.apply(**bad)
        self.assertEqual(self.store.get(self.pid)['revision'], self.state['revision'])
        self.state = self.store.create_from_file(fixture(), '样本.epub')
        self.pid = self.state['id']
        chapters = {n['title']: n['id'] for n, _ in walk(self.state['tree'])}
        self.chapter = chapters['第1章 起点']
        original, txt = self.exports()
        with self.assertRaises(BookError):
            self.apply(end=1)
        self.chapter = chapters['第2章 归途']
        self.apply(last=1, end=5)
        files, edited_txt = self.exports()
        self.assertEqual(txt, edited_txt)
        for name, content in original.items():
            if name.endswith('.png') or b'noteref' in content or b'footnote' in content:
                self.assertEqual(content, files[name])
        spans = [e for name, data in files.items() if name.endswith('.xhtml') for e in parse_xml(data).iter()
                 if local(e.tag) == 'span' and 'font-weight: bold' in e.get('style', '')]
        self.assertEqual([text_of(e) for e in spans], ['段正文'])
