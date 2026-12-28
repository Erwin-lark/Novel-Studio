"""Small isolated acceptance checks for shelf batch export."""
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from books import BookError
from projects import Projects
from workspace import Workspace


class BatchExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="novel-bulk-export-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = Workspace(self.root / "profile")
        self.addCleanup(self.workspace.close)
        self.projects = self.workspace.projects

    def book(self, title, marker):
        state = self.projects.create_from_txt(
            f"第一章 开始\n\n{marker} 正文保留。\n第二章 结束\n\n{marker} 结尾。".encode(),
            title + ".txt")
        report = self.projects.report(state["id"])
        self.assertFalse(report["errors"], report["errors"])
        return state

    def perform(self, body, route="export-batch"):
        answers = []
        self.workspace.perform("POST", "/api/projects/" + route, {},
                               lambda raw=False: body, lambda *args, **kwargs: answers.append((args, kwargs)))
        return answers[0]

    def test_zip_contains_independent_matching_epubs_and_disambiguates_names(self):
        first = self.book("同名书", "BATCH_ALPHA")
        second = self.book("同名书", "BATCH_BETA")
        args, kwargs = self.perform({"ids": [first["id"], second["id"]]})
        self.assertEqual(kwargs.get("status", 200), 200)
        response = args[0]
        with zipfile.ZipFile(io.BytesIO(bytes.fromhex(response["data"]))) as outer:
            self.assertEqual(outer.namelist(), ["同名书.epub", "同名书 (2).epub"])
            for name, marker in zip(outer.namelist(), ("BATCH_ALPHA", "BATCH_BETA")):
                data = outer.read(name)
                with zipfile.ZipFile(io.BytesIO(data)) as epub:
                    body = "\n".join(epub.read(path).decode("utf-8", "ignore")
                                     for path in epub.namelist() if path.endswith(".xhtml"))
                    self.assertIn(marker, body)
                target = first if marker.endswith("ALPHA") else second
                expected, _ = self.projects.render_export(target["id"], target["revision"])
                self.assertEqual(data, expected)

    def test_partial_failure_retains_successful_epub_and_all_failure_is_actionable(self):
        good = self.book("有效书", "BATCH_GOOD")
        empty = self.projects.create("空书")
        args, kwargs = self.perform({"ids": [good["id"], empty["id"], "00000000-0000-0000-0000-000000000000"]})
        result = args[0]
        self.assertEqual(len(result["failures"]), 2)
        with zipfile.ZipFile(io.BytesIO(bytes.fromhex(result["data"]))) as outer:
            self.assertEqual(outer.namelist(), ["有效书.epub"])
        args, kwargs = self.perform({"ids": [empty["id"]]})
        self.assertEqual(args[1], 400)
        self.assertIn("所选书籍均未能导出", args[0]["error"])

    def test_preflight_is_read_only_and_exports_unconfirmed_edit_undo_and_legacy_books(self):
        fresh = self.book("甲", "FRESH")
        edited = self.book("乙", "EDITED")
        pending = self.projects.create_from_txt("第一章 开始\n正文。".encode(), "丙.txt")
        legacy = self.book("丁", "LEGACY")
        ids = [b["id"] for b in (fresh, edited, pending, legacy)]
        saved = self.projects.edit(ids[1], edited["revision"],
                                   [dict(op="metadata", values={"author": "修改后"})])
        # Simulate an upgraded v1.6.0 book with previously_confirmed=True and confirmed_revision=None.
        legacy_doc = self.projects.load(ids[3])
        legacy_doc["previously_confirmed"] = True
        legacy_doc["state"]["confirmed_revision"] = None
        self.projects.save(legacy_doc)
        self.projects.report(ids[2])
        reopened = Projects(self.projects.root)
        args, _ = self.perform({"ids": ids}, "export-status")
        self.assertEqual([row["export_status"] for row in args[0]], ["ready", "ready", "ready", "ready"])
        self.assertEqual(args[0], reopened.export_statuses(ids))
        self.assertIsNone(reopened.get(ids[2])["confirmed_revision"])
        undone = reopened.undo(ids[1], saved["revision"])
        self.assertEqual(reopened.export_statuses([ids[1]])[0]["export_status"], "ready")
        epub_bytes, _ = reopened.render_export(ids[1], undone["revision"])
        with zipfile.ZipFile(io.BytesIO(epub_bytes)) as zf:
            self.assertIsNone(zf.testzip())
            self.assertIn("mimetype", zf.namelist())
        batch_args, batch_kwargs = self.perform({"ids": ids})
        self.assertEqual(batch_kwargs.get("status", 200), 200)
        self.assertEqual(batch_args[0]["failures"], [])
        with zipfile.ZipFile(io.BytesIO(bytes.fromhex(batch_args[0]["data"]))) as outer:
            self.assertEqual(outer.namelist(), ["甲.epub", "乙.epub", "丙.epub", "丁.epub"])
            for member in outer.namelist():
                with zipfile.ZipFile(io.BytesIO(outer.read(member))) as epub:
                    self.assertIsNone(epub.testzip())

    def test_batch_pins_reviewed_revision_even_when_newer_revision_confirmed_elsewhere(self):
        first = self.book("甲", "OLD")
        second = self.book("乙", "GOOD")
        ids = [first["id"], second["id"]]
        revisions = {item["id"]: item["revision"] for item in (first, second)}
        newer = self.projects.edit(ids[0], first["revision"],
                                   [dict(op="metadata", values={"title": "新书名"})])
        with self.assertRaises(BookError):
            self.projects.confirm(ids[0], first["revision"])
        self.projects.confirm(ids[0], newer["revision"])
        args, _ = self.perform({"ids": ids, "revisions": revisions})
        self.assertEqual([f["id"] for f in args[0]["failures"]], [ids[0]])
        with zipfile.ZipFile(io.BytesIO(bytes.fromhex(args[0]["data"]))) as z:
            self.assertEqual(z.namelist(), ["乙.epub"])
        args, _ = self.perform({"ids": ids[:1], "revisions": {}})
        self.assertEqual(args[1], 400)
        self.assertNotIn("确认版本", args[0]["error"])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift compiler required")
    def test_mac_export_uses_revision_from_full_project(self):
        saved = self.book("星光", "MAC_EXPORT")
        project = self.projects.get(saved["id"])
        source = Path(__file__).resolve().parents[1] / "macos/BatchExportFiles.swift"
        main = self.root / "main.swift"
        main.write_text("""import Foundation
let project = FileHandle.standardInput.readDataToEndOfFile()
let item = try JSONDecoder().decode(BatchExportFiles.Item.self, from: project)
FileHandle.standardOutput.write(try item.exportBody())
""")
        binary = self.root / "export-request"
        subprocess.run(["swiftc", source, main, "-o", binary], check=True)
        request = subprocess.check_output([binary], input=json.dumps(project).encode())
        self.assertEqual(json.loads(request), {"revision": saved["revision"]})

    def test_empty_and_oversized_selection_are_rejected(self):
        with self.assertRaises(BookError):
            self.projects.render_exports([])
        with self.assertRaises(BookError):
            self.projects.render_exports([str(i) for i in range(101)])


if __name__ == "__main__":
    unittest.main()
