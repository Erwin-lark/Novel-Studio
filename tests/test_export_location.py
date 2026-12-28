"""Isolated tests for Mac persistent export folder authorization and Web scope isolation."""
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

from app import Studio


class ExportLocationTests(unittest.TestCase):
    def test_web_scope_is_opaque_deterministic_and_isolated_per_data_dir(self):
        with tempfile.TemporaryDirectory(prefix="novel-scope-") as tmp:
            root = Path(tmp)
            dir_a = root / "user-alpha"
            dir_b = root / "user-beta"
            dir_a.mkdir()
            dir_b.mkdir()

            def fetch_scope(data_dir):
                server = Studio(("127.0.0.1", 0), data_dir)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    conn.request("GET", "/?key=" + server.web_token)
                    first = conn.getresponse()
                    first.read()
                    cookie = first.getheader("Set-Cookie").split(";", 1)[0]
                    conn.request("GET", "/", headers={"Cookie": cookie})
                    page = conn.getresponse()
                    html_text = page.read().decode("utf-8")
                    self.assertEqual(page.status, 200)
                    match = re.search(r'<meta\s+name="studio-scope"\s+content="([0-9a-f]{16})"\s*/?>', html_text)
                    self.assertIsNotNone(match, html_text[:400])
                    self.assertNotIn(str(data_dir), html_text)
                    self.assertNotIn("user-alpha", html_text)
                    self.assertNotIn("user-beta", html_text)
                    return match.group(1)
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join(timeout=5)

            scope_a1 = fetch_scope(dir_a)
            scope_a2 = fetch_scope(dir_a)
            scope_b = fetch_scope(dir_b)
            self.assertEqual(scope_a1, scope_a2)
            self.assertNotEqual(scope_a1, scope_b)
            self.assertFalse((dir_a / "settings.json").exists())

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "macOS Swift compiler required")
    def test_mac_export_location_persistence_restart_collision_and_invalidation(self):
        repo = Path(__file__).resolve().parents[1]
        sources = [repo / "macos/ExportLocation.swift", repo / "macos/BatchExportFiles.swift"]
        with tempfile.TemporaryDirectory(prefix="novel-export-loc-") as tmp:
            root = Path(tmp)
            suite = f"local.novel.exportloc.{os.getpid()}.{root.name}"
            main = root / "main.swift"
            main.write_text("""import Foundation

let args = CommandLine.arguments
let suite = args[1]
let action = args[2]
guard let defaults = UserDefaults(suiteName: suite) else { fatalError("suite") }
let loc = ExportLocation(defaults: defaults)

func emit(_ obj: Any) {
    let data = try! JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])
    print(String(decoding: data, as: UTF8.self))
}

switch action {
case "status":
    emit(loc.status().dictionary())
case "save":
    let folder = URL(fileURLWithPath: args[3], isDirectory: true)
    do {
        let state = try loc.save(folder: folder)
        emit(["ok": true, "state": state.dictionary()])
    } catch {
        emit(["ok": false, "error": error.localizedDescription, "state": loc.status().dictionary()])
    }
case "write":
    let filename = args[3]
    let payload = Data(args[4].utf8)
    do {
        let saved: String = try loc.withAuthorizedFolder { folder in
            try BatchExportFiles.writeWithoutReplacing(payload, named: filename, into: folder)
        }
        emit(["ok": true, "name": saved])
    } catch {
        emit(["ok": false, "error": error.localizedDescription])
    }
case "clear":
    let state = loc.clear()
    defaults.removePersistentDomain(forName: suite)
    emit(state.dictionary())
default:
    fatalError("unknown action")
}
""", encoding="utf-8")
            binary = root / "export-loc-test"
            subprocess.run(["swiftc", *sources, main, "-o", binary], check=True)
            subprocess.run(["codesign", "--force", "--sign", "-", binary], check=True)

            def run_step(*step_args):
                proc = subprocess.run([binary, suite, *map(str, step_args)], capture_output=True, text=True, check=True)
                return json.loads(proc.stdout)

            folder1 = root / "ExportsOne"
            folder2 = root / "ExportsTwo"
            readonly = root / "ReadOnlyDir"
            for d in (folder1, folder2, readonly):
                d.mkdir()
            os.chmod(readonly, 0o500)
            try:
                # 1. Initially unset.
                self.assertEqual(run_step("status")["status"], "unset")

                # 2. Choosing a read-only folder fails without setting preference.
                bad = run_step("save", readonly)
                self.assertFalse(bad["ok"])
                self.assertEqual(bad["state"]["status"], "unset")

                # 3. Save valid folder1, then verify persistence in a fresh process invocation.
                ok1 = run_step("save", folder1)
                self.assertTrue(ok1["ok"])
                self.assertEqual(ok1["state"]["status"], "ready")
                self.assertEqual(ok1["state"]["name"], "ExportsOne")

                # 4. Attempt to switch to read-only folder -> fails AND keeps folder1 intact!
                keep = run_step("save", readonly)
                self.assertFalse(keep["ok"])
                self.assertEqual(keep["state"]["status"], "ready")
                self.assertEqual(keep["state"]["name"], "ExportsOne")

                # 5. Restart (fresh process) resolves bookmark & writes without overwriting existing file.
                (folder1 / "星光.epub").write_bytes(b"existing-original")
                wrote = run_step("write", "星光.epub", "NEW_EPUB_BYTES")
                self.assertTrue(wrote["ok"], wrote)
                self.assertEqual(wrote["name"], "星光 (2).epub")
                self.assertEqual((folder1 / "星光.epub").read_bytes(), b"existing-original")
                self.assertEqual((folder1 / "星光 (2).epub").read_bytes(), b"NEW_EPUB_BYTES")
                self.assertEqual(list(folder1.glob("*.tmp")), [])

                # 6. Revoke write permission (0o500) -> status invalid, write fails cleanly, existing files safe.
                os.chmod(folder1, 0o500)
                inv = run_step("status")
                self.assertEqual(inv["status"], "invalid")
                self.assertEqual(inv["name"], "ExportsOne")
                fail_write = run_step("write", "第二本.epub", "DATA")
                self.assertFalse(fail_write["ok"])
                self.assertEqual((folder1 / "星光.epub").read_bytes(), b"existing-original")

                # 7. Delete folder1 -> missing folder detected as invalid.
                os.chmod(folder1, 0o700)
                shutil.rmtree(folder1)
                missing = run_step("status")
                self.assertEqual(missing["status"], "invalid")
                self.assertIn("不存在", missing["reason"])

                # 8. Re-select folder2 -> works again in a fresh process.
                ok2 = run_step("save", folder2)
                self.assertTrue(ok2["ok"])
                self.assertEqual(ok2["state"]["name"], "ExportsTwo")
                wrote2 = run_step("write", "续集.epub", "BOOK_TWO")
                self.assertTrue(wrote2["ok"])
                self.assertEqual((folder2 / "续集.epub").read_bytes(), b"BOOK_TWO")

                # 9. Clear -> unset again.
                cleared = run_step("clear")
                self.assertEqual(cleared["status"], "unset")
                self.assertEqual(run_step("status")["status"], "unset")
            finally:
                if readonly.exists():
                    os.chmod(readonly, 0o700)
                if folder1.exists():
                    os.chmod(folder1, 0o700)
                run_step("clear")


if __name__ == "__main__":
    unittest.main()
