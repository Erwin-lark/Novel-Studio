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
        return self.projects.confirm(state["id"], state["revision"])

    def perform(self, body):
        answers = []
        self.workspace.perform("POST", "/api/projects/export-batch", {},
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
        args, kwargs = self.perform({"ids": [good["id"], "00000000-0000-0000-0000-000000000000"]})
        result = args[0]
        self.assertEqual(len(result["failures"]), 1)
        with zipfile.ZipFile(io.BytesIO(bytes.fromhex(result["data"]))) as outer:
            self.assertEqual(outer.namelist(), ["有效书.epub"])
        args, kwargs = self.perform({"ids": ["00000000-0000-0000-0000-000000000000"]})
        self.assertEqual(args[1], 400)
        self.assertIn("所选书籍均未能导出", args[0]["error"])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift compiler required")
    def test_mac_export_uses_revision_from_full_project(self):
        saved = self.book("星光", "MAC_EXPORT")
        project = self.projects.get(saved["id"])
        source = Path(__file__).resolve().parents[1] / "macos/BatchExportFiles.swift"
        main = self.root / "main.swift"
        main.write_text("""import Foundation
let project = FileHandle.standardInput.readDataToEndOfFile()
FileHandle.standardOutput.write(try BatchExportFiles.exportBody(for: project))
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
