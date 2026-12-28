"""Tests for Default Export Location (Item 264) across macOS Swift and Web/Backend."""
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import uuid
import zipfile

from app import Studio
from books import BookError
from workspace import Workspace


class MacExportFolderTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift compiler required")
    def test_bookmark_persistence_restart_writes_collisions_and_degradation(self):
        repo_root = Path(__file__).resolve().parents[1]
        suite = f"com.github.erwin-lark.NovelStudio.test.{uuid.uuid4().hex}"
        with tempfile.TemporaryDirectory(prefix="novel-mac-export-") as tmp:
            tmp_path = Path(tmp).resolve()
            ws = Workspace(tmp_path / "profile")
            try:
                book1 = ws.projects.create_from_txt("第一章 晨光\n\n第一本书的正文内容。".encode(), "测试书籍.txt")
                epub1, name1 = ws.projects.export(book1["id"], book1["revision"])
                txt1, txt_name1 = ws.projects.export_text(book1["id"], book1["revision"])
                book2 = ws.projects.create_from_txt("第一章 夜色\n\n第二本书的正文内容。".encode(), "测试书籍.txt")
                epub2, name2 = ws.projects.export(book2["id"], book2["revision"])
            finally:
                ws.close()

            inputs = tmp_path / "inputs"
            inputs.mkdir()
            (inputs / "book1.epub").write_bytes(epub1)
            (inputs / "book1.txt").write_bytes(txt1)
            (inputs / "book2.epub").write_bytes(epub2)

            export_dir = tmp_path / "export-target"
            export_dir.mkdir()
            readonly_dir = tmp_path / "readonly-target"
            readonly_dir.mkdir()
            os.chmod(readonly_dir, 0o555)

            main_swift = tmp_path / "main.swift"
            main_swift.write_text("""import Foundation

let args = CommandLine.arguments
let suite = args[1]
let expectedExportPath = args[2]
let exportDir = URL(fileURLWithPath: args[2], isDirectory: true)
let readonlyDir = URL(fileURLWithPath: args[3], isDirectory: true)
let inputsDir = URL(fileURLWithPath: args[4], isDirectory: true)
let name1 = args[5]
let txtName1 = args[6]
let name2 = args[7]

func check(_ cond: Bool, _ message: String = "", line: Int = #line) {
    if !cond {
        fputs("Assertion failed at line \\(line): \\(message)\\n", stderr)
        exit(1)
    }
}

guard let defaults = UserDefaults(suiteName: suite) else {
    fatalError("Could not create test UserDefaults suite")
}
defaults.removePersistentDomain(forName: suite)
defer { defaults.removePersistentDomain(forName: suite) }

do {
    // 1. Initial state is unset
    let manager = ExportFolderManager(defaults: defaults)
    check(manager.status().state == .unset, "initial state: \\(manager.status())")
    check(!manager.hasConfiguration, "initial hasConfiguration")

    // 2. Saving a valid folder persists bookmark and status becomes valid
    let saved = try manager.saveFolder(exportDir)
    check(saved.state == .valid, "saved state: \\(saved)")
    check(saved.path == expectedExportPath, "saved path \\(saved.path) != \\(expectedExportPath)")
    check(manager.hasConfiguration, "hasConfiguration after save")

    // 3. Attempting to save an unwritable folder throws and preserves the existing valid configuration
    var rejectedReadOnly = false
    do {
        try manager.saveFolder(readonlyDir)
    } catch {
        rejectedReadOnly = ExportFolderManager.isAvailabilityError(error)
    }
    check(rejectedReadOnly, "rejectedReadOnly")
    check(manager.status().state == .valid, "state after readonly attempt: \\(manager.status())")
    check(manager.status().path == expectedExportPath, "path after readonly attempt")

    // 4. Simulate app restart with a fresh ExportFolderManager instance reading the same defaults
    let restarted = ExportFolderManager(defaults: defaults)
    let restoredStatus = restarted.status()
    check(restoredStatus.state == .valid, "restored state: \\(restoredStatus)")
    check(restoredStatus.path == expectedExportPath, "restored path")

    // 5. Write single EPUB, TXT, and second EPUB with same filename -> must not overwrite
    let epub1Data = try Data(contentsOf: inputsDir.appendingPathComponent("book1.epub"))
    let txt1Data = try Data(contentsOf: inputsDir.appendingPathComponent("book1.txt"))
    let epub2Data = try Data(contentsOf: inputsDir.appendingPathComponent("book2.epub"))

    let safeEpub = BatchExportFiles.safeExportName(name1)
    let safeTxt = BatchExportFiles.safeExportName(txtName1)
    let safeBatch2 = BatchExportFiles.safeName(name2, id: "book2-id")

    let firstWritten = try restarted.withAuthorizedFolder { folder in
        try BatchExportFiles.writeWithoutReplacing(epub1Data, named: safeEpub, into: folder)
    }
    let secondWritten = try restarted.withAuthorizedFolder { folder in
        try BatchExportFiles.writeWithoutReplacing(epub2Data, named: safeBatch2, into: folder)
    }
    let txtWritten1 = try restarted.withAuthorizedFolder { folder in
        try BatchExportFiles.writeWithoutReplacing(txt1Data, named: safeTxt, into: folder)
    }
    let txtWritten2 = try restarted.withAuthorizedFolder { folder in
        try BatchExportFiles.writeWithoutReplacing(txt1Data, named: safeTxt, into: folder)
    }

    let readFirst = try Data(contentsOf: firstWritten)
    let readSecond = try Data(contentsOf: secondWritten)
    check(firstWritten.lastPathComponent == "测试书籍.epub", firstWritten.lastPathComponent)
    check(secondWritten.lastPathComponent == "测试书籍 (2).epub", secondWritten.lastPathComponent)
    check(txtWritten1.lastPathComponent == "测试书籍.txt", txtWritten1.lastPathComponent)
    check(txtWritten2.lastPathComponent == "测试书籍 (2).txt", txtWritten2.lastPathComponent)
    check(readFirst == epub1Data, "first epub mismatch")
    check(readSecond == epub2Data, "second epub mismatch")

    // 6. Revoking write permission reports .unauthorized and throws availability error
    try FileManager.default.setAttributes([.posixPermissions: 0o555], ofItemAtPath: exportDir.path)
    check(restarted.status().state == .unauthorized, "unauthorized state: \\(restarted.status())")
    var caughtUnauthorized = false
    do {
        _ = try restarted.withAuthorizedFolder { _ in () }
    } catch {
        caughtUnauthorized = ExportFolderManager.isAvailabilityError(error)
    }
    check(caughtUnauthorized, "caughtUnauthorized")

    // Restore permissions -> recovers .valid
    try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: exportDir.path)
    check(restarted.status().state == .valid, "recovered state: \\(restarted.status())")

    // 7. Deleting the folder reports .missing while preserving path for user guidance
    try FileManager.default.removeItem(at: exportDir)
    let missingStatus = restarted.status()
    check(missingStatus.state == .missing, "missing state: \\(missingStatus)")
    check(missingStatus.path == expectedExportPath, "missing path")

    // 8. Clearing resets back to .unset
    restarted.clearFolder()
    check(restarted.status().state == .unset, "cleared state: \\(restarted.status())")
    check(!restarted.hasConfiguration, "hasConfiguration after clear")
    print("MAC_EXPORT_FOLDER_TESTS_OK")
} catch {
    fputs("Test failed: \\(error)\\n", stderr)
    exit(1)
}
""", encoding="utf-8")

            binary = tmp_path / "mac-export-tests"
            try:
                subprocess.run(
                    [
                        "swiftc",
                        str(repo_root / "macos/BatchExportFiles.swift"),
                        str(repo_root / "macos/ExportFolder.swift"),
                        str(main_swift),
                        "-o",
                        str(binary),
                    ],
                    check=True,
                )
                out = subprocess.check_output(
                    [
                        str(binary),
                        suite,
                        str(export_dir),
                        str(readonly_dir),
                        str(inputs),
                        name1,
                        txt_name1,
                        name2,
                    ],
                    text=True,
                )
                self.assertIn("MAC_EXPORT_FOLDER_TESTS_OK", out)
            finally:
                if readonly_dir.exists():
                    os.chmod(readonly_dir, 0o755)
                if export_dir.exists():
                    os.chmod(export_dir, 0o755)

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift compiler required")
    def test_mac_app_typechecks_with_export_folder_integration(self):
        repo_root = Path(__file__).resolve().parents[1]
        sources = sorted(str(p) for p in (repo_root / "macos").glob("*.swift"))
        subprocess.run(
            [
                "swiftc",
                "-parse-as-library",
                "-typecheck",
                "-D",
                "MANUAL_PREVIEW",
                "-target",
                "arm64-apple-macos13.0",
                *sources,
            ],
            check=True,
        )


class WebExportFolderTests(unittest.TestCase):
    def test_isolated_http_settings_ui_and_export_confirmation_protection(self):
        with tempfile.TemporaryDirectory(prefix="novel-web-export-http-") as tmp:
            server = Studio(("127.0.0.1", 0), Path(tmp))
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)

            conn = HTTPConnection("127.0.0.1", server.server_port)
            self.addCleanup(conn.close)

            conn.request("GET", "/?key=" + server.web_token)
            login = conn.getresponse()
            login.read()
            self.assertEqual(login.status, 303)
            cookie = login.getheader("Set-Cookie").split(";")[0]
            headers = {"Cookie": cookie, "X-Studio-Request": "1"}

            # Verify static JS/CSS/HTML expose the new Settings UI
            conn.request("GET", "/app.js", headers={"Cookie": cookie})
            app_js = conn.getresponse().read().decode("utf-8")
            self.assertIn("默认导出位置", app_js)
            self.assertIn("showDirectoryPicker", app_js)
            self.assertIn("novel-studio-preferences", app_js)

            conn.request("GET", "/style.css", headers={"Cookie": cookie})
            style_css = conn.getresponse().read().decode("utf-8")
            self.assertIn(".exportFolderCard", style_css)

            # Import book and verify EPUB & TXT export directly without prior confirmation
            conn.request(
                "POST",
                "/api/import?name=webtest.txt",
                body="第一章 起始\n\n无需确认即可直接导出。".encode("utf-8"),
                headers=headers,
            )
            imported = json.loads(conn.getresponse().read().decode("utf-8"))
            pid, rev = imported["id"], imported["revision"]

            conn.request("POST", f"/api/projects/{pid}/export", body=json.dumps({"revision": rev}), headers=headers)
            export_resp = conn.getresponse()
            epub_bytes = export_resp.read()
            self.assertEqual(export_resp.status, 200)
            with zipfile.ZipFile(io.BytesIO(epub_bytes)) as zf:
                self.assertIn("mimetype", zf.namelist())
                self.assertIsNone(zf.testzip())

            conn.request("POST", f"/api/projects/{pid}/txt", body=json.dumps({"revision": rev}), headers=headers)
            txt_resp = conn.getresponse()
            txt_bytes = txt_resp.read()
            self.assertEqual(txt_resp.status, 200)
            self.assertIn("无需确认即可直接导出", txt_bytes.decode("utf-8"))

            # Empty project still fails structural validation cleanly
            conn.request("POST", "/api/projects", body=json.dumps({"title": "空书"}).encode("utf-8"), headers=headers)
            empty = json.loads(conn.getresponse().read().decode("utf-8"))
            conn.request("POST", f"/api/projects/{empty['id']}/export",
                         body=json.dumps({"revision": empty["revision"]}), headers=headers)
            empty_resp = conn.getresponse()
            empty_resp.read()
            self.assertEqual(empty_resp.status, 400)

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_web_js_default_export_folder_end_to_end(self):
        repo_root = Path(__file__).resolve().parents[1]
        out = subprocess.check_output(
            ["node", str(repo_root / "tests/export_folder_web.cjs")],
            cwd=str(repo_root),
            text=True,
        )
        self.assertIn("passed", out)


if __name__ == "__main__":
    unittest.main()
