"""Single-TXT quick conversion: heading extraction, contents-list handling and EPUB export."""
import http.cookiejar
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from app import Studio
from books import BookError, parse_xml, text_of, walk
from projects import Projects

NOVEL = """书名：山间来信
作者：林深

内容简介：
一个关于信件和远行的故事。

目录
第一卷 初春
第1章 出发
第2章 远方
第二卷 盛夏
第3章 归来
后记

第一卷 初春
第1章 出发
他说：第一章已经结束了。
你好，世界。
第2章 远方
正文第二段。
第一节 车站
站台很长。
第二卷 盛夏
第3章 归来
第三章的内容很多，但这是普通句子。
后记
谢谢阅读。
"""


def outline(nodes):
    return [(n["title"], outline(n["children"])) for n in nodes]


class TxtBookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Projects(Path(self.temp.name) / "projects")

    def make(self, text, name="书.txt", encoding="utf-8"):
        return self.store.create_from_txt(text.encode(encoding), name)

    def test_outline_levels_contents_list_and_metadata(self):
        state = self.make(NOVEL, "山间来信.txt")
        self.assertEqual(outline(state["tree"]), [
            ("简介", []),
            ("第一卷 初春", [("第1章 出发", []), ("第2章 远方", [("第一节 车站", [])])]),
            ("第二卷 盛夏", [("第3章 归来", [])]),
            ("后记", [])])
        self.assertEqual((state["metadata"]["title"], state["metadata"]["author"]), ("山间来信", "林深"))
        self.assertEqual(state["template"]["include_content"], False)
        blurb = self.store.read_chapter(state["id"], state["tree"][0]["id"])["text"]
        self.assertNotIn("书名：", blurb)  # already in the book information
        self.assertIn("内容简介：", blurb)
        self.assertFalse(state["can_undo"])
        notes = "".join(state["sources"][0]["warnings"])
        self.assertIn("跳过开头的目录清单", notes)

    def test_sentences_starting_with_chapter_words_stay_in_body(self):
        state = self.make(NOVEL)
        texts = " ".join(self.store.read_chapter(state["id"], n["id"])["text"] for n, _ in walk(state["tree"]))
        self.assertIn("他说：第一章已经结束了。", texts)
        self.assertIn("第三章的内容很多，但这是普通句子。", texts)
        self.assertNotIn("目录", texts)

    def test_export_has_nested_toc_and_all_text(self):
        state = self.make(NOVEL)
        report = self.store.report(state["id"])
        self.assertEqual(report["errors"], [])
        state = self.store.confirm(state["id"], state["revision"])
        data, name = self.store.export(state["id"], state["revision"])
        self.assertEqual(name, "山间来信.epub")
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(z.namelist()[0], "mimetype")
        nav = parse_xml(z.read("EPUB/nav.xhtml"))
        self.assertEqual(text_of(nav).count("第1章 出发"), 1)
        ol = [el for el in nav.iter() if el.tag.endswith("}ol")]
        self.assertGreaterEqual(len(ol), 3)  # root list + two levels under 卷
        body = " ".join(text_of(parse_xml(z.read(p))) for p in z.namelist() if p.endswith(".xhtml") and "nav" not in p)
        for fragment in ("你好，世界。", "站台很长。", "谢谢阅读。", "一个关于信件和远行的故事。"):
            self.assertEqual(body.count(fragment), 1, fragment)
        self.assertIn("山间来信", z.read("EPUB/package.opf").decode())
        self.assertIn("林深", z.read("EPUB/package.opf").decode())

    def test_without_headings_keeps_whole_text(self):
        state = self.make("很长的一段文字。\n\n另一段文字。", "散文.txt")
        self.assertEqual(outline(state["tree"]), [("正文", [])])
        self.assertIn("未识别到章节标题", "".join(state["sources"][0]["warnings"]))

    def test_markdown_headings_define_levels(self):
        state = self.make("# 上篇\n## 开始\n文字一。\n## 继续\n文字二。\n# 下篇\n文字三。")
        self.assertEqual(outline(state["tree"]), [("上篇", [("开始", []), ("继续", [])]), ("下篇", [])])

    def test_numbered_headings_need_a_consecutive_sequence(self):
        state = self.make("一、缘起\n甲。\n二、经过\n乙。\n三、结果\n丙。")
        self.assertEqual([t for t, _ in outline(state["tree"])], ["一、缘起", "二、经过", "三、结果"])
        # Isolated numbers in body text are not headings.
        state = self.make("1. 苹果\n2. 一些别的东西\n7. 其他\n普通文字。")
        self.assertEqual(outline(state["tree"]), [("正文", [])])

    def test_metadata_only_front_matter_is_excluded_not_lost(self):
        state = self.make("《无名》\n作者：某人\n整理：某站\n\n第一章 开始\n正文。")
        self.assertEqual((state["metadata"]["title"], state["metadata"]["author"]), ("无名", "某人"))
        front = state["tree"][0]
        self.assertEqual((front["title"], front["included"]), ("前置内容", False))
        self.assertEqual(state["tree"][1]["title"], "第一章 开始")

    def test_title_and_author_lines_inside_chapters_are_not_touched(self):
        state = self.make("第一章 开始\n作者：剧中人物的署名\n正文。")
        text = self.store.read_chapter(state["id"], state["tree"][0]["id"])["text"]
        self.assertIn("作者：剧中人物的署名", text)
        self.assertEqual(state["metadata"]["author"], "")

    def test_gb18030_and_english_chapters(self):
        state = self.make("Chapter 1 Start\nHello.\nChapter 2 Next\n你好。", encoding="gb18030")
        self.assertEqual([t for t, _ in outline(state["tree"])], ["Chapter 1 Start", "Chapter 2 Next"])

    def test_bad_input_leaves_no_project_behind(self):
        with self.assertRaises(BookError):
            self.store.create_from_txt("x".encode(), "书.epub")
        with self.assertRaises(BookError):
            self.store.create_from_txt(b"\n\n  \n", "空.txt")
        self.assertEqual(self.store.list(), [])

    def test_http_endpoint_creates_openable_project(self):
        server = Studio(("127.0.0.1", 0), Path(self.temp.name) / "data", base_path="/epub")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        opener.open(server.base_url + "/?key=" + server.web_token).read()
        url = server.base_url + "/api/txt-book?name=" + urllib.parse.quote("山间来信.txt")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            opener.open(urllib.request.Request(url, data=NOVEL.encode()))
        self.assertEqual(ctx.exception.code, 403)  # needs the same-origin marker header
        request = urllib.request.Request(url, data=NOVEL.encode(), headers={"X-Studio-Request": "1"})
        with opener.open(request) as response:
            state = json.load(response)
        self.assertEqual(state["metadata"]["title"], "山间来信")
        self.assertEqual(len(server.projects.list()), 1)


if __name__ == "__main__":
    unittest.main()
