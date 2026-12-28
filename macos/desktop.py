"""Bundled engine. One private pair of inherited pipes, no network listener."""
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import os
from pathlib import Path
import struct
import sys
import threading
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from books import BookError, MAX_ARCHIVE
from workspace import Workspace


def serve(root, reader, writer):
    write_lock = threading.Lock()

    def send(sequence, data, status=200, media='application/json; charset=utf-8', filename=None):
        if hasattr(data, 'read'):
            data = data.read()
        elif isinstance(data, str):
            data = data.encode()
        elif not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        header = json.dumps(dict(id=sequence, status=status, media=media, name=filename, size=len(data))).encode()
        with write_lock:
            writer.write(struct.pack('>I', len(header)))
            writer.write(header)
            writer.write(data)
            writer.flush()

    def handle(request, data):
        def read_body(raw=False, limit=None):
            if limit is None:
                limit = MAX_ARCHIVE if raw else 3 * 1024 * 1024
            if len(data) > limit:
                raise BookError('导入内容过大。')
            return data if raw else json.loads(data or b'{}')

        def reply(*args, **kwargs):
            send(request['id'], *args, **kwargs)

        try:
            url = urlsplit(request['path'])
            method = request['method']
            if url.scheme or url.netloc or not url.path.startswith('/api/') or method not in ('GET', 'POST'):
                raise BookError('无效的本地操作。')
            workspace.perform(method, url.path, parse_qs(url.query), read_body, reply)
        except BookError as exc:
            reply({'error': str(exc)}, 400)
        except (ValueError, KeyError, TypeError):
            reply({'error': '请求格式不正确。'}, 400)
        except Exception:
            reply({'error': '处理失败，请检查输入和保存位置。'}, 500)

    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Keep the legacy lock name so old and new installs cannot write the same shelf.
    with (root / 'instance.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            owner = lock.read(32).strip()
            send(0, owner if owner.isdecimal() else '', 409)
            return
        lock.truncate(0)
        lock.write(str(os.getppid()))
        lock.flush()
        workspace = Workspace(root)
        try:
            send(0, 'ready')
            with ThreadPoolExecutor(max_workers=4) as tasks:
                while prefix := reader.read(4):
                    length, = struct.unpack('>I', prefix)
                    if not 0 < length <= 65536:
                        break
                    request = json.loads(reader.read(length))
                    size = request['size']
                    if not 0 <= size <= MAX_ARCHIVE:
                        break
                    data = reader.read(size)
                    if len(data) != size:
                        break
                    tasks.submit(handle, request, data)
        finally:
            workspace.close()
            lock.truncate(0)


if __name__ == '__main__':
    os.umask(0o077)
    output = sys.stdout.buffer
    sys.stdout = sys.stderr
    serve(Path(sys.argv[1]), sys.stdin.buffer, output)
