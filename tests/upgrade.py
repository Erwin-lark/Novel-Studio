"""Headless upgrade rehearsal against unpacked Web releases or closed Mac bundles."""
import argparse
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from macos.smoke import engine_api
from test_integration import PNG, fixture
from test_migration import illustrated_master


def web_api(process, root):
    for _ in range(200):
        if process.poll() is not None:
            raise RuntimeError('Web engine exited during startup')
        try:
            runtime = json.loads((root / 'runtime.json').read_bytes())
            if runtime['pid'] == process.pid:
                break
        except FileNotFoundError:
            pass
        time.sleep(0.05)
    else:
        raise TimeoutError('Expected a new runtime in the temporary profile')
    url = urlsplit(runtime['url'])
    assert url.hostname == '127.0.0.1'
    headers = {'Cookie': 'epub_studio=' + runtime['key'], 'X-Studio-Request': '1'}

    def api(path, payload=None, binary=False, **params):
        if params:
            path += '?' + urlencode(params)
        if payload is not None and not isinstance(payload, bytes):
            payload = json.dumps(payload).encode()
        client = HTTPConnection('127.0.0.1', url.port, timeout=15)
        try:
            client.request('GET' if payload is None else 'POST', url.path + '/api/' + path, payload, headers)
            response = client.getresponse()
            if response.status != 200:
                raise RuntimeError(f'{path}: HTTP {response.status}')
            data = response.read()
            return data if binary else json.loads(data)
        finally:
            client.close()
    return api


def runtime(build):
    if build.suffix == '.app':
        resources = build / 'Contents/Resources'
        return resources / 'runtime/bin/python3.13', resources / 'studio'
    return sys.executable, build


def environment(home):
    env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'LANG') if k in os.environ}
    for name in ('HOME', 'USERPROFILE', 'CFFIXED_USER_HOME', 'LOCALAPPDATA', 'TMP', 'TEMP', 'TMPDIR'):
        env[name] = str(home)
    return env


@contextmanager
def launch(build, home, root, *, cli=False, interrupt=False):
    python, studio = runtime(build)
    env = environment(home)
    if (studio / 'desktop.py').exists():
        args = [python, '-I', '-B', '-S', studio / 'desktop.py', root]
        connect = engine_api
    else:
        args = [python, '-B', studio / 'app.py', '--no-browser', '--port', '0']
        if build.suffix == '.app':  # v1.2.3 uses a parent pipe and authenticated loopback HTTP.
            args = [python, '-I', '-B', '-S', studio / 'serve.py', '--no-browser', '--data-dir', root]
        elif home.name == 'B':
            if cli:
                args.extend(['--data-dir', root])
            else:
                env['EPUB_STUDIO_DATA'] = str(root)
        def connect(process):
            return web_api(process, root)

    with subprocess.Popen(args, env=env, cwd=studio, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            yield connect(proc)
        finally:
            expected = 0
            if proc.poll() is None:
                if interrupt:
                    proc.kill()
                elif build.suffix == '.app':
                    proc.stdin.close()
                else:
                    proc.terminate()
                    if os.name == 'nt':
                        expected = 1  # TerminateProcess has no graceful SIGTERM handler.
            try:
                proc.wait(15)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
            if not interrupt and proc.returncode != expected:
                raise RuntimeError(f'{build.name} exited with {proc.returncode}')


def collection(build, home, root, pid):
    # Run the old parser and store with a local source. The real client then reviews the plan.
    python, studio = runtime(build)
    script = """
import sys
from pathlib import Path
sys.path[:0] = sys.argv[1:3]
from test_handoff import CHAPTERS, NovelJobs, atomic_json, execute
import novel_worker
root, pid, owner = sys.argv[3:]
jobs = NovelJobs(Path(root) / 'collections')
jid, run = 'a' * 32, 'b' * 32
folder = jobs.directory(jid) / run
url = 'https://fixture.example.test/index'
atomic_json(folder / 'request.json', dict(mode='download', url=url, title='Harbor Letters'))
novel_worker.PublicFetcher.fetch = lambda self, url, *args: CHAPTERS[url].replace('harbor', 'harbor ' + owner)
execute(folder)
jobs.save(dict(id=jid, project_id=pid, revision=1, title='Harbor Letters', requested_title='', external=False,
               url=url, status='ready', run=run, result_run=run, logs=[], chapters=[], reports=[], blockers=[]))
jobs.close()
"""
    subprocess.run([python, '-I', '-B', '-S', '-c', script, studio, HERE, root, pid, home.name],
                   check=True, env=environment(home), stdout=subprocess.DEVNULL, timeout=30)


def seed(api, owner):
    config = dict(url=f'https://{owner.lower()}.example.test/v1', model='offline-' + owner)
    public = api('settings', dict(config, key=secrets.token_hex(24)))
    assert public == dict(config, has_key=True)
    text = f'第一章 开篇\n原稿 {owner}。\n第二章 结尾\n来信 {owner}。'.encode()
    book = api('import', text, name='同名书.txt')
    path = 'projects/' + book['id'] + '/'
    node = book['tree'][0]['id']
    line = next(i for i, r in enumerate(api(path + 'chapter', node=node)['rows']) if '原稿' in r['text'])
    book = api(path + 'upload', PNG, name='封面.png', mode='cover', revision=book['revision'])
    operations = [dict(op='paragraphs', id=node, changes=[dict(line=line, text='草稿 ' + owner)]),
                  dict(op='metadata', values=dict(author=owner, description='个人简介 ' + owner)),
                  dict(op='style', values=dict(indent=0 if owner == 'A' else 2, use_fonts=owner == 'B')),
                  dict(op='chapter_style', id=node, values=dict(heading_align='left' if owner == 'A' else 'right'))]
    book = api(path + 'edit', dict(revision=book['revision'], operations=operations))
    assert '草稿 ' + owner in api(path + 'chapter', node=node)['text']
    copy = api('restore', api(path + 'bundle', binary=True))
    api('projects/' + copy['id'] + '/remove', dict(revision=copy['revision']))
    epub = api('import', fixture('同名书', owner), name='同名书.epub')
    master = api('import', illustrated_master(), name='母版.epub')
    batch = api('migration/master', {'project': master['id']})['batch']
    api('migration/inspect', {}, batch=batch)
    api('migration/choose', {'mode': 'full'}, batch=batch)
    api('migration/stage', {'project': book['id']}, batch=batch, key='txt')
    api('migration/confirm', {}, batch=batch, key='txt')
    api('migration/close', {}, batch=batch)
    batch = api('migration/binding', {})['batch']
    for key, item in [('a', book), ('b', epub)]:
        api('migration/stage', {'project': item['id']}, batch=batch, key=key)
    order = ['a', 'b'] if owner == 'A' else ['b', 'a']
    review = api('migration/review', dict(order=order, title='合订本'), batch=batch)
    api('migration/confirm', review, batch=batch)
    api('migration/close', {}, batch=batch)
    return book['id']


def review(api, pid, owner):
    path = 'projects/' + pid + '/'
    job = 'a' * 32
    initial = api(path + 'collection', job=job)
    plan = initial['plan'].replace('Harbor Letters', 'Harbor Letters ' + owner)
    assert plan != initial['plan']
    api(path + 'collection', dict(task='review', job=job, job_revision=1, plan=plan))
    for _ in range(200):
        result = api(path + 'collection', job=job)
        if result['status'] != 'running':
            break
        time.sleep(0.05)
    assert result['status'] == 'ready' and result['plan'] == plan
    book = api(path + 'collection', dict(task='apply', job=job, job_revision=2, revision=api(path[:-1])['revision']))
    assert book['appended'] == 2
    revision = dict(revision=book['revision'])
    api(path + 'confirm', revision)
    assert api(path + 'export', revision, binary=True).startswith(b'PK')
    # Leave one unconfirmed manuscript with both undo and redo history.
    changed = api(path + 'edit', dict(revision=book['revision'], operations=[dict(op='metadata', values={'author': 'temp'})]))
    api(path + 'undo', dict(revision=changed['revision']))


def snapshot(api, pid, root, build):
    path = 'projects/' + pid + '/'
    values = {name: api(name) for name in ('projects', 'trash', 'collections', 'settings')}
    for item in values['projects']:
        book = api('projects/' + item['id'])
        values[item['id']] = book
    values['draft'] = api(path + 'chapter', node=values[pid]['tree'][0]['id'])
    values['plan'] = api(path + 'collection', job='a' * 32)
    # v1.2.3 returns the job for this query. Later clients also expose the saved chapter.
    job = values['plan']
    run = root / 'collections' / job['id'] / job['result_run']
    title, body = json.loads((run / 'result.json').read_bytes())['chapters'][0]
    values['source'] = dict(title=title, body=body)
    preview = api(path + 'collection', job=job['id'], chapter=0)
    if (runtime(build)[1] / 'workspace.py').exists():
        assert preview == values['source']
    else:
        assert preview == job
    return values


def manifest(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file() and path.relative_to(root).as_posix()
            not in ('instance.lock', 'runtime.json')}


def rehearse(builds, folder):
    mac = builds[0].suffix == '.app'
    if any((build.suffix == '.app') != mac for build in builds):
        raise ValueError('Supply builds from one client and channel')
    if mac:
        identifiers = {plistlib.loads((b / 'Contents/Info.plist').read_bytes())['CFBundleIdentifier'] for b in builds}
        assert len(identifiers) == 1, 'Mac channel or candidate identity changed'
        identifier = identifiers.pop()
        if not re.fullmatch(r'[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+', identifier):
            raise ValueError('Invalid bundle identifier')
        default = Path('Library/Application Support') / identifier
    elif sys.platform == 'darwin':
        default = Path('Library/Application Support/Novel Studio')
    elif sys.platform == 'win32':
        default = Path('Novel Studio')
    else:
        default = Path('.local/share/novel-studio')
    profiles = []
    old = builds[0]
    for owner in ('A', 'B'):
        home = folder / owner
        home.mkdir()
        root = home / (default if mac or owner == 'A' else '自选 书架')
        with launch(old, home, root) as api:
            pid = seed(api, owner)
        collection(old, home, root, pid)
        with launch(old, home, root) as api:
            review(api, pid, owner)
            baseline = snapshot(api, pid, root, old)
            assert 'harbor ' + owner in baseline['source']['body']
            assert baseline[pid]['can_undo'] and baseline[pid]['can_redo']
            assert baseline[pid]['metadata']['author'] == owner
            assert len(baseline['projects']) == 5 and len(baseline['trash']) == 1
        files = manifest(root)
        profiles.append((home, root, pid, baseline, files))
        digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
        print(old.name, owner, len(files), 'files', digest)
        print('  settings', files['settings.json'], 'manuscript', files[f'projects/{pid}/project.json'])
        print('  collection', files['collections/' + 'a' * 32 + '/job.json'])
    assert profiles[0][2] != profiles[1][2]
    for new in builds[1:]:
        for phase, build in [('upgrade', new), ('restart', new), ('interrupt', new), ('fallback', old), ('retry', new)]:
            for home, root, pid, baseline, files in profiles:
                with launch(build, home, root, cli=phase in ('restart', 'retry'), interrupt=phase == 'interrupt') as api:
                    actual = snapshot(api, pid, root, build)
                    assert baseline == actual, [k for k in baseline if actual.get(k) != baseline[k]]
                current = manifest(root)
                assert files == current, [k for k in files.keys() | current.keys() if files.get(k) != current.get(k)]
            print(build.name, phase, 'A+B OK')
        old = new


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('builds', nargs='+', type=Path)
    args = parser.parse_args()
    if len(args.builds) < 2 or not __debug__:
        parser.error('Supply old and new builds with Python assertions enabled')
    with tempfile.TemporaryDirectory() as tmp:
        rehearse([p.resolve() for p in args.builds], Path(tmp))
