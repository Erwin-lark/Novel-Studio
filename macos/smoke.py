"""Exercise the installed engine while the isolated candidate app is closed."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import urllib.parse
import struct
from xml.etree import ElementTree
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_migration import illustrated_master
from macos.package import BUNDLE, NAMESPACE, asset_paths


def serve(folder):
    """Expose one local candidate as a GitHub-shaped release, never an entire directory."""
    tag = folder.name
    dmg, hashes, xml = asset_paths(folder, tag, direct=True)
    channel = ElementTree.parse(xml).find('channel')
    identifier = channel.findtext('{' + NAMESPACE + '}bundleIdentifier', '')
    url = urllib.parse.urlsplit(channel.find('item/enclosure').attrib['url'])
    if not identifier.startswith(BUNDLE + '.candidate.') or url.hostname != '127.0.0.1' or not url.port:
        raise SystemExit('Expected a direct candidate pair with a loopback appcast')
    files = {f'/releases/download/{tag}/{p.name}': p for p in (dmg, hashes, xml)}
    catalog = json.dumps([dict(tag_name=tag, draft=False, prerelease=False,
                               assets=[dict(name=p.name, state='uploaded') for p in files.values()])]).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path == '/releases':
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(catalog)
            elif path in files:
                asset = files[path]
                self.send_response(200)
                self.send_header('Content-Length', str(asset.stat().st_size))
                self.end_headers()
                with asset.open('rb') as data:
                    shutil.copyfileobj(data, self.wfile)
            else:
                self.send_error(404)

    with ThreadingHTTPServer(('127.0.0.1', url.port), Handler) as server:
        server.serve_forever()


def run(app, output, phase):
    info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
    identifier = info['CFBundleIdentifier']
    if not identifier.startswith(BUNDLE + '.candidate.') or '/' in identifier or 'CandidateOrigin' not in info:
        raise SystemExit('Only disposable candidate builds are supported')
    data = Path.home() / 'Library/Application Support' / identifier
    resources = app.resolve() / 'Contents/Resources'
    engine = resources / 'runtime/bin/python3.13'
    with subprocess.Popen([engine, '-I', '-B', '-S', resources / 'studio/desktop.py', data],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            smoke(process, data, info, output, phase)
        finally:
            process.stdin.close()


def engine_api(process):
    def receive():
        length, = struct.unpack('>I', process.stdout.read(4))
        header = json.loads(process.stdout.read(length))
        result = process.stdout.read(header['size'])
        if header['status'] == 409:
            raise SystemExit('Quit the candidate before running the offline check')
        if header['status'] != 200:
            raise SystemExit(json.loads(result)['error'])
        return result

    if receive() != b'ready':
        raise SystemExit('Expected an exclusive engine on the test shelf')

    def api(path, payload=None, binary=False, **params):
        if params:
            path += '?' + urllib.parse.urlencode(params)
        method = 'GET' if payload is None else 'POST'
        if payload is not None and not isinstance(payload, bytes):
            payload = json.dumps(payload).encode()
        body = payload or b''
        header = json.dumps(dict(id=1, method=method, path='/api/' + path, size=len(body))).encode()
        process.stdin.write(struct.pack('>I', len(header)) + header + body)
        process.stdin.flush()
        result = receive()
        return result if binary else json.loads(result)

    return api


def smoke(process, data, info, output, phase):
    identifier = info['CFBundleIdentifier']
    api = engine_api(process)
    output.mkdir(parents=True, exist_ok=True)
    record = output / 'seed.json'
    if phase == 'seed':
        if record.exists() or api('projects') or api('trash') or (data / 'settings.json').exists():
            raise SystemExit('Use a fresh candidate pair and evidence folder')
        text = '第一章 远山\n晨光照进窗子。\n古城还未醒来。\n第二章 海风\n潮落。\n第三章 明月\n松林。'.encode()
        cover = output / 'fixture-cover.png'
        subprocess.run(['sips', '-s', 'format', 'png', '-z', '320', '320',
                        ROOT / 'web/static/favicon.svg', '--out', cover], check=True, stdout=subprocess.DEVNULL)
        master = api('import', illustrated_master(cover=cover.read_bytes()), name='山海母版.epub')
        txt = api('import', text, name='山海来信.txt')
        path = 'projects/' + txt['id'] + '/'
        node = txt['tree'][0]['id']
        chapter = api(path + 'chapter', node=node)
        line = next(i for i, row in enumerate(chapter['rows']) if '晨光' in row['text'])
        saved = api(path + 'edit', {'revision': txt['revision'], 'operations': [{
            'op': 'paragraphs', 'id': node, 'changes': [{'line': line, 'text': '晨光照过城楼，第一封信抵达了。'}]}]})
        assert '城楼' in api(path + 'preview', binary=True, node=node).decode()
        backup = api(path + 'bundle', binary=True)
        restored = api('restore', backup)
        assert restored['id'] != txt['id']
        recovered = 'projects/' + restored['id'] + '/'
        assert '城楼' in api(recovered + 'chapter', node=node)['text']
        api(recovered + 'remove', {'revision': restored['revision']})
        assert api('trash')[0]['id'] == restored['id']
        api(recovered + 'restore', {})
        api(recovered + 'edit', {'revision': restored['revision'], 'operations': [
            {'op': 'metadata', 'values': {'title': '归档副本'}}]})
        batch = api('migration/master', {'project': master['id']})['batch']
        api('migration/inspect', {}, batch=batch)
        api('migration/choose', {'mode': 'full'}, batch=batch)
        params = dict(batch=batch, key='letter')
        api('migration/stage', {'project': txt['id']}, **params)
        assert '明月' in api('migration/preview', binary=True, chapter='nav', **params).decode()
        result = api('migration/confirm', {}, **params)
        (output / 'full.epub').write_bytes(api('migration/download', binary=True, **params))
        api('migration/close', {}, batch=batch)
        with zipfile.ZipFile(output / 'full.epub') as archive:
            pages = [archive.read(n) for n in archive.namelist() if n.endswith('.xhtml')]
            text = ''.join(''.join(ElementTree.fromstring(page).itertext()) for page in pages)
            assert '松林' in text and '母版原文' not in text and b'chapter-list' in b''.join(pages)
        assert not api(path + 'report')['errors']
        api(path + 'confirm', {'revision': saved['revision']})
        (output / 'edited.epub').write_bytes(api(path + 'export', {'revision': saved['revision']}, True))
        api('settings', {'url': 'http://127.0.0.1:1/v1', 'model': 'synthetic-offline'})
        seed = dict(identifier=identifier, build=info['CFBundleVersion'],
                    text=txt['id'], node=node, full=result['id'],
                    revisions={book['id']: book['revision'] for book in api('projects')},
                    settings=hashlib.sha256((data / 'settings.json').read_bytes()).hexdigest())
        record.write_text(json.dumps(seed, indent=2))
    else:
        seed = json.loads(record.read_bytes())
        assert seed['identifier'] == identifier
        assert int(info['CFBundleVersion']) > int(seed['build'])
        for project, revision in seed['revisions'].items():
            current = api('projects/' + project)['revision']
            assert current >= revision
        assert hashlib.sha256((data / 'settings.json').read_bytes()).hexdigest() == seed['settings']
        assert not api('projects/' + seed['full'] + '/report')['errors']
        chapter = api('projects/' + seed['text'] + '/chapter', node=seed['node'])
        assert '城楼' in chapter['text'] and '升级前的草稿' in chapter['text']
        print('Recovered draft at revision', chapter['revision'])
    print(phase, info['CFBundleShortVersionString'], info['CFBundleVersion'],
          'shelf', len(api('projects')), 'settings', api('settings')['model'], 'OK')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['seed', 'verify', 'serve'])
    parser.add_argument('app', type=Path)
    parser.add_argument('output', type=Path, nargs='?')
    args = parser.parse_args()
    if args.phase == 'serve':
        serve(args.app)
    elif args.output is None:
        parser.error('Supply the evidence directory for seed or verify')
    else:
        run(args.app, args.output, args.phase)
