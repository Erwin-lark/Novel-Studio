"""Exercise the same private pipes and lock used by the packaged client."""
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


@unittest.skipUnless(os.name == 'posix', 'Mac engine uses flock')
class DesktopEngineTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def launch(self):
        engine = Path(__file__).resolve().parents[1] / 'macos/desktop.py'
        # Fail immediately if the local book workflow tries to make a network request.
        script = '''
import runpy, sys
from pathlib import Path
def offline(event, args):
    if event in {'socket.bind', 'socket.connect', 'socket.getaddrinfo'}:
        raise AssertionError(event)
sys.addaudithook(offline)
sys.argv.pop(0)
sys.path.insert(0, str(Path(sys.argv[0]).parents[1]))
runpy.run_path(sys.argv[0], run_name='__main__')
'''
        proc = subprocess.Popen([sys.executable, '-I', '-B', '-S', '-c', script, engine, self.root],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(proc.__exit__, None, None, None)
        return proc

    def receive(self, proc):
        length, = struct.unpack('>I', proc.stdout.read(4))
        header = json.loads(proc.stdout.read(length))
        data = proc.stdout.read(header['size'])
        self.assertEqual(len(data), header['size'])
        return header, data

    def request(self, proc, path, payload=None, status=200):
        method = 'GET' if payload is None else 'POST'
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        if payload is None:
            body = b''
        meta = json.dumps(dict(id=3, method=method, path=path, size=len(body))).encode()
        proc.stdin.write(struct.pack('>I', len(meta)) + meta + body)
        proc.stdin.flush()
        header, data = self.receive(proc)
        self.assertEqual((header['id'], header['status']), (3, status))
        return json.loads(data) if header['media'].startswith('application/json') else data

    def test_offline_import_export_restart_and_duplicate(self):
        proc = self.launch()
        self.assertEqual(self.receive(proc)[1], b'ready')
        self.assertFalse((self.root / 'runtime.json').exists())
        item = self.request(proc, '/api/import?name=letter.txt', '第一章 来信\n晨光照进窗子。'.encode())
        duplicate = self.launch()
        header, owner = self.receive(duplicate)
        self.assertEqual(header['status'], 409)
        self.assertEqual(int(owner), os.getpid())
        self.assertEqual(duplicate.wait(5), 0)
        self.request(proc, 'https://example.org/api/projects', status=400)
        self.request(proc, '/api/projects', b'not-json', 400)
        base = '/api/projects/' + item['id'] + '/'
        revision = {'revision': item['revision']}
        self.request(proc, base + 'confirm', revision)
        self.assertTrue(self.request(proc, base + 'export', revision).startswith(b'PK'))
        self.assertIn('晨光', self.request(proc, base + 'txt', revision).decode())
        proc.stdin.close()
        self.assertEqual(proc.wait(5), 0)
        again = self.launch()
        self.assertEqual(self.receive(again)[1], b'ready')
        self.assertEqual(self.request(again, '/api/projects')[0]['id'], item['id'])

    def test_interrupted_engine_releases_lock_and_legacy_lock_is_respected(self):
        import fcntl
        with (self.root / 'instance.lock').open('a+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            blocked = self.launch()
            header, owner = self.receive(blocked)
            self.assertEqual((header['status'], owner), (409, b''))
            self.assertEqual(blocked.wait(5), 0)
            self.assertFalse((self.root / 'projects').exists())
        engine = self.launch()
        self.assertEqual(self.receive(engine)[1], b'ready')
        engine.terminate()
        engine.wait(5)
        self.assertEqual(self.receive(self.launch())[1], b'ready')
