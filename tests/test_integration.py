"""Integration tests using tiny, self-contained EPUBs (no private book content)."""
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from books import BookError, Renderer, import_source, local, parse_xml, text_of, walk
from projects import Projects

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")


def fixture(title="样本书", marker="SOURCE", ncx=False, dangling=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("mimetype","application/epub+zip",compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml",'<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/book.opf"/></rootfiles></container>')
        z.writestr("OEBPS/book.opf",f'''<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">test-{marker}</dc:identifier><dc:title>{title}</dc:title><dc:creator>测试作者</dc:creator></metadata><manifest><item id="chap" href="chapter.xhtml" media-type="application/xhtml+xml"/><item id="notes" href="notes.xhtml" media-type="application/xhtml+xml"/><item id="img" href="pic.png" media-type="image/png" properties="cover-image"/><item id="css" href="style.css" media-type="text/css"/><item id="ornament" href="ornament.png" media-type="image/png"/><item id="{'ncx' if ncx else 'nav'}" href="{'toc.ncx' if ncx else 'nav.xhtml'}" media-type="{'application/x-dtbncx+xml' if ncx else 'application/xhtml+xml'}" properties="{'' if ncx else 'nav'}"/></manifest><spine toc="ncx"><itemref idref="chap"/></spine></package>''')
        if ncx:
            z.writestr("OEBPS/toc.ncx",'''<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap><navPoint id="v"><navLabel><text>第一卷</text></navLabel><content src="chapter.xhtml"/><navPoint id="a"><navLabel><text>第1章 起点</text></navLabel><content src="chapter.xhtml#a"/></navPoint><navPoint id="b"><navLabel><text>第2章 归途</text></navLabel><content src="chapter.xhtml#b"/></navPoint></navPoint></navMap></ncx>''')
        else:
            z.writestr("OEBPS/nav.xhtml",'''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>目录</title></head><body><nav epub:type="toc"><ol><li><a href="chapter.xhtml">第一卷</a><ol><li><a href="chapter.xhtml#a">第1章 起点</a></li><li><a href="chapter.xhtml#b">第2章 归途</a></li></ol></li></ol></nav></body></html>''')
        z.writestr("OEBPS/chapter.xhtml",f'''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>卷一</title><link rel="stylesheet" href="style.css"/></head><body class="book"><div class="page"><p>卷前文字 {marker}</p><section><h1 id="a" class="title">第1章 起点</h1><p class="text">第一段正文 {marker}。<em>强调</em>与<strong>加粗</strong>都要保留。</p><p>注释<a id="ref" epub:type="noteref" href="notes.xhtml#note">1</a></p><img src="pic.png" alt="插图"/><h1 id="b" class="title">第2章 归途</h1><p class="text">第二段正文 {marker}。足够长的内容用于验证源文本完整保留，没有重复，没有遗漏。</p></section><p>卷末文字 {marker}</p>{'<img src="lost.png"/>' if dangling else ''}</div></body></html>''')
        z.writestr("OEBPS/notes.xhtml",f'''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>注释</title></head><body><aside id="note" epub:type="footnote"><p>注释正文 {marker}<a href="chapter.xhtml#ref">返回</a></p></aside></body></html>''')
        z.writestr("OEBPS/style.css",'body.book {line-height:1.9;} .page {max-width:40em;} p.text{text-indent:2em;color:#345634} .title{text-align:center;background-image:url("ornament.png");}')
        z.writestr("OEBPS/pic.png",PNG)
        z.writestr("OEBPS/ornament.png",PNG)
    return buf.getvalue()


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Projects(Path(self.temp.name)/"projects")
        self.state=self.store.create("测试合集")
        self.pid=self.state["id"]

    def tearDown(self):
        self.temp.cleanup()

    def upload(self,data,name,mode="source",include=False):
        self.state=self.store.upload(self.pid,data,name,mode,self.state["revision"],include)
        return self.state

    def edit(self,operations):
        self.state=self.store.edit(self.pid,self.state["revision"],operations)
        return self.state

    def setup_books(self):
        self.upload(fixture("模板原书","TEMPLATE_ONLY"),"模板.epub","template")
        self.upload(fixture("作品甲","ALPHA"),"甲.epub")
        self.upload(fixture("作品乙","BETA",ncx=True),"乙.epub")

    def test_nested_anchor_partition_and_resource_rewrite(self):
        self.setup_books()
        renderer=Renderer(self.store.directory(self.pid),self.state)
        # Every text token in chapter.xhtml is preserved once across all slices.
        for src in self.state["sources"]:
            cat=self.store.catalog(self.pid,src["id"])
            original=fixture("作品", "ALPHA" if src["title"]=="作品甲" else "BETA",ncx=src["title"]=="作品乙")
            with zipfile.ZipFile(io.BytesIO(original)) as z:
                doc=parse_xml(z.read("OEBPS/chapter.xhtml"))
            body=next(el for el in doc.iter() if local(el.tag)=="body")
            reconstructed="".join(text_of(parse_xml((self.store.directory(self.pid)/"sources"/src["id"]/"segments"/(cid+".xhtml")).read_bytes())) for n,_ in walk(cat["tree"]) for cid in n["segments"] if cat["segments"][cid]["path"]=="OEBPS/chapter.xhtml")
            self.assertEqual(text_of(body),reconstructed)
        data,issues=renderer.build()
        self.assertFalse(issues,issues)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(z.infolist()[0].filename,"mimetype")
            self.assertEqual(z.infolist()[0].compress_type,zipfile.ZIP_STORED)
            package = parse_xml(z.read("EPUB/package.opf"))
            self.assertFalse([el for el in package.iter() if local(el.tag) in {"creator", "description"}])
            text="\n".join(z.read(name).decode("utf-8",errors="ignore") for name in z.namelist() if name.endswith(".xhtml"))
            self.assertNotIn("TEMPLATE_ONLY",text)
            self.assertIn("ALPHA",text)
            self.assertIn("BETA",text)
            self.assertIn("epub:type=\"footnote\"",text)
            self.assertIn("<em>",text)
            self.assertIn("text-indent:2em",text)
            self.assertEqual(sum(name.endswith("pic.png") for name in z.namelist()),2)
            self.assertEqual(sum(name.endswith("ornament.png") for name in z.namelist()),1)
            ncx = parse_xml(z.read("EPUB/toc.ncx"))
            self.assertTrue(all(el.tag.startswith("{http://www.daisy.org/z3986/2005/ncx/}") for el in ncx.iter()))
            # Re-import exported EPUB to prove nav+spine+links survive packaging.
            reimport=import_source(data,"roundtrip.epub",Path(self.temp.name)/"roundtrip")
            self.assertTrue(reimport["segments"])

    def test_order_sync_undo_and_direct_export(self):
        self.setup_books()
        a,b=self.state["tree"][:2]
        original_revision=self.state["revision"]
        self.edit([{"op":"move","id":b["id"],"parent_id":None,"index":0},{"op":"rename","id":b["id"],"title":"新名称"}])
        data,_=self.store.export(self.pid,self.state["revision"])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            package=parse_xml(z.read("EPUB/package.opf"))
            refs=[el.get("idref") for el in package.iter() if local(el.tag)=="itemref"]
            self.assertEqual(refs[0],b["id"])
        self.edit([{"op":"metadata","values":{"title":"再次调整"}}])
        edited_data,_=self.store.export(self.pid,self.state["revision"])
        with zipfile.ZipFile(io.BytesIO(edited_data)) as z:
            self.assertIn("再次调整",parse_xml(z.read("EPUB/package.opf")).find(".//{http://purl.org/dc/elements/1.1/}title").text)
        self.state=self.store.undo(self.pid,self.state["revision"])
        self.assertIsNone(self.state["confirmed_revision"])
        undone_data,_=self.store.export(self.pid,self.state["revision"])
        with zipfile.ZipFile(io.BytesIO(undone_data)) as z:
            self.assertEqual(parse_xml(z.read("EPUB/package.opf")).find(".//{http://purl.org/dc/elements/1.1/}title").text,"测试合集")
        with self.assertRaises(BookError): self.store.edit(self.pid,original_revision,[{"op":"metadata","values":{"title":"旧版本"}}])
        self.state=self.store.undo(self.pid,self.state["revision"])
        self.assertEqual(self.state["tree"][0]["id"],a["id"])

    def test_txt_volume_detection_and_portable_project(self):
        self.upload(fixture(),"模板.epub","template")
        raw="序言\n写在前面。\n第一卷 初春\n第1章 出发\n你好，世界。\n第2章 远方\n正文第二段。\n第二卷 盛夏\n番外一\n番外的文字。".encode("gb18030")
        self.upload(raw,"旅行.txt")
        names=[n["title"] for n,_ in walk(self.state["tree"])]
        self.assertIn("第一卷 初春",names)
        self.assertIn("第二卷 盛夏",names)
        report=self.store.report(self.pid)
        self.assertFalse(report["errors"],report["errors"])
        restored=self.store.restore(self.store.bundle(self.pid))
        self.assertNotEqual(restored["id"],self.pid)
        self.assertEqual(restored["tree"],self.state["tree"])
        self.assertFalse(self.store.report(restored["id"])["errors"])

    def test_atomic_edits(self):
        self.setup_books()
        root=self.state["tree"][1]
        old=self.state["metadata"]["title"]
        with self.assertRaises(BookError):
            self.store.edit(self.pid,self.state["revision"],[{"op":"metadata","values":{"title":"不应该保留"}},{"op":"move","id":root["id"],"parent_id":root["id"],"index":0}])
        self.assertEqual(self.store.get(self.pid)["metadata"]["title"],old)

    def test_template_as_content_exactly_once_and_missing_resource_blocks(self):
        self.upload(fixture(marker="INCLUDED"),"模板.epub","template",include=True)
        self.assertEqual(len(self.state["sources"]),1)
        with self.assertRaises(BookError): self.upload(fixture(marker="INCLUDED"),"重复.epub")
        self.upload(fixture(marker="BAD",dangling=True),"坏链接.epub")
        report=self.store.report(self.pid)
        self.assertTrue(report["errors"])
        with self.assertRaises(BookError): self.store.confirm(self.pid,self.state["revision"])
        with self.assertRaises(BookError): self.store.export(self.pid,self.state["revision"])

    def test_missing_css_decoration_warns_without_blocking_and_imports_work(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(fixture(marker="CSS"))) as source, zipfile.ZipFile(buf,"w") as dest:
            for name in source.namelist():
                raw = source.read(name)
                if name == "OEBPS/book.opf":
                    raw = raw.replace(b"</manifest>", b'<item id="extra-css" href="extra.css" media-type="text/css"/></manifest>')
                if name == "OEBPS/style.css":
                    raw = b'@import "extra.css"; h1{background-image:url("missing-decoration.png")}'
                dest.writestr(name,raw)
            dest.writestr("OEBPS/extra.css",'p{background-image:url("ornament.png");line-height:1.7;}')
        self.upload(buf.getvalue(),"模板.epub","template",include=True)
        report = self.store.report(self.pid)
        self.assertFalse(report["errors"],report["errors"])
        self.assertTrue(any("样式引用" in w for w in report["warnings"]))
        renderer = Renderer(self.store.directory(self.pid),self.state)
        css = renderer.stylesheet()
        self.assertIn("assets/",css)
        self.assertIn("line-height:1.7",css)
        preview_css = renderer.stylesheet(True)
        self.assertIn("data:image/png;base64,",preview_css)

    def test_body_id_and_sync_title_preserve_anchors(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(fixture())) as source, zipfile.ZipFile(buf,"w") as dest:
            for name in source.namelist():
                raw = source.read(name)
                if name == "OEBPS/chapter.xhtml":
                    raw = raw.replace(b'<body class="book">',b'<body id="body-anchor" class="book">')
                if name == "OEBPS/notes.xhtml":
                    raw = raw.replace(b"chapter.xhtml#ref",b"chapter.xhtml#body-anchor")
                dest.writestr(name,raw)
        self.upload(buf.getvalue(),"模板.epub","template",include=True)
        chapter = next(n for n,_ in walk(self.state["tree"]) if n["title"]=="第1章 起点")
        self.edit([{"op":"rename","id":chapter["id"],"title":"新的章名","sync_body":True}])
        self.assertFalse(self.store.report(self.pid)["errors"])
        self.assertIn("新的章名",self.store.preview(self.pid,chapter["id"]).decode())
        # A source already included can also be selected as the style template.
        self.upload(buf.getvalue(),"模板.epub","template",include=True)
        self.assertEqual(len(self.state["sources"]),1)

    def test_volume_and_first_chapter_sharing_target_remain_movable(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(fixture())) as source, zipfile.ZipFile(buf,"w") as dest:
            for name in source.namelist():
                raw = source.read(name)
                if name == "OEBPS/nav.xhtml":
                    raw = raw.replace(b'href="chapter.xhtml"',b'href="chapter.xhtml#a"')
                dest.writestr(name,raw)
        self.upload(buf.getvalue(),"模板.epub","template",include=True)
        volume = next(n for n,_ in walk(self.state["tree"]) if n["title"]=="第一卷")
        chapter = next(n for n,_ in walk(self.state["tree"]) if n["title"]=="第1章 起点")
        self.assertFalse(volume["segments"])
        self.assertTrue(chapter["segments"])
        self.assertNotIn("alias",chapter)
        self.edit([{"op":"move","id":chapter["id"],"parent_id":volume["id"],"index":1}])
        self.assertFalse(self.store.report(self.pid)["errors"])

    def test_http_import_preview_and_access_boundaries(self):
        import threading
        import urllib.request
        import urllib.error
        from app import Studio
        server = Studio(("127.0.0.1",0),Path(self.temp.name)/"http")
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        def call(path, data=None, headers=None):
            req = urllib.request.Request(server.base_url+path,data=data,headers=headers or {})
            return urllib.request.urlopen(req,timeout=5)
        headers = {"Cookie":"epub_studio="+server.web_token,"X-Studio-Request":"1","Content-Type":"application/json"}
        try:
            with self.assertRaises(urllib.error.HTTPError) as failure:call("/api/projects")
            self.assertEqual(failure.exception.code,403)
            with call("/api/projects",json.dumps({"title":"HTTP 合集"}).encode(),headers) as response:
                state=json.load(response)
            prefix="/api/projects/"+state["id"]
            with call(prefix+"/upload?mode=template&name=test.epub&revision=0&include=true",fixture(),headers) as response:
                state=json.load(response)
            first=next(n for n,_ in walk(state["tree"]) if n["segments"])
            with call(prefix+"/preview?node="+first["id"],headers=headers) as response:
                self.assertIn(b"Content-Security-Policy",response.read())
            bad_headers={**headers,"Origin":"https://unrelated.example"}
            with self.assertRaises(urllib.error.HTTPError) as failure:call(prefix+"/edit",b'{}',bad_headers)
            self.assertEqual(failure.exception.code,403)
            with self.assertRaises(urllib.error.HTTPError) as failure:call(prefix+"/agent/tool",b'{}',headers)
            self.assertEqual(failure.exception.code,403)
            with call(prefix+"/report",headers=headers) as response:self.assertFalse(json.load(response)["errors"])
        finally:
            server.shutdown();server.server_close();thread.join(timeout=3)

    def test_zip_slip_rejected(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:z.writestr("../escape","bad")
        with self.assertRaises(BookError): self.store.restore(buf.getvalue())


if __name__=="__main__":unittest.main()
