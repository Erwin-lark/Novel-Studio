"""Prepare a deterministic download from HEAD. Publish only a verified main commit."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

REPO = 'Erwin-lark/Novel-Studio'
ROOT = Path(__file__).resolve().parent
VERSION = re.compile(r'v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)')
FILES = ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'README.md', 'Start.command', 'Start.bat', 'app.py', 'workspace.py', 'agent.py', 'books.py', 'full_template.py',
         'binding.py', 'editing.py', 'gateway.py', 'projects.py', 'layout.py', 'migration.py', 'novel_archiver.py', 'novel_network.py',
         'novel_jobs.py', 'novel_worker.py', 'web/static/index.html', 'web/static/app.js',
         'web/static/style.css', 'web/static/transfer.js', 'web/static/binding.js', 'web/static/format.js', 'web/static/favicon.svg')


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def numbers(version):
    match = VERSION.fullmatch(version)
    if not match:
        raise ValueError('Expected vMAJOR.MINOR.PATCH')
    return tuple(map(int, match.groups()))


def increment(version, level):
    parts = list(numbers(version))
    i = ('major', 'minor', 'patch').index(level)
    parts[i] += 1
    parts[i + 1:] = [0] * (2 - i)
    return 'v%d.%d.%d' % tuple(parts)


def build(version, directory, commit):
    numbers(version)
    directory.mkdir(parents=True, exist_ok=True)
    name = 'Novel-Studio-' + version
    target = directory / (name + '.zip')
    with zipfile.ZipFile(target, 'w') as z:
        for filename in FILES:
            data = subprocess.check_output(['git', 'show', commit + ':' + filename], cwd=ROOT)
            entry = zipfile.ZipInfo(name + '/' + filename, date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (0o100755 if filename == 'Start.command' else 0o100644) << 16
            z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
    return target


def remote_tags():
    lines = run('git', 'ls-remote', '--tags', 'https://github.com/' + REPO + '.git').splitlines()
    tags = {}
    for line in lines:
        sha, ref = line.split()
        tag = ref.removeprefix('refs/tags/')
        if tag.endswith('^{}'):
            tags[tag[:-3]] = sha
        else:
            tags.setdefault(tag, sha)
    return tags


def choose(releases, tags, commit, level):
    stable = [r['tag_name'] for r in releases if not r['draft'] and not r['prerelease']
              and VERSION.fullmatch(r['tag_name'])]
    already = [tag for tag in stable if tags.get(tag) == commit]
    if already:
        return max(already, key=numbers), True
    version = increment(max(stable, key=numbers, default='v0.0.0'), level)
    if version in tags or any(r['tag_name'] == version for r in releases):
        raise SystemExit('Existing tag or draft. Inspect it before retrying. No tag was changed.')
    return version, False


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(version, commit, assets):
    """Only expose a complete upload, including both signed artifacts for a Mac release."""
    expected = {asset.name: 'sha256:' + digest(asset) for asset in assets}
    run('gh', 'release', 'create', version, *(str(p.resolve()) for p in assets), '--repo', REPO,
        '--draft', '--target', commit, '--title', 'Novel-Studio ' + version, '--notes-file', 'RELEASE.md')
    draft = json.loads(run('gh', 'release', 'view', version, '--repo', REPO, '--json', 'databaseId'))
    endpoint = f'repos/{REPO}/releases/{draft["databaseId"]}'
    release = json.loads(run('gh', 'api', endpoint))
    uploaded = {a['name']: a.get('digest') for a in release['assets'] if a['state'] == 'uploaded'}
    if (not release['draft'] or release['prerelease'] or release['target_commitish'] != commit
            or release['tag_name'] != version or len(release['assets']) != len(expected) or uploaded != expected
            or version in remote_tags() or run('gh', 'api', f'repos/{REPO}/commits/main', '--jq', '.sha') != commit):
        raise SystemExit('Draft, files or source changed. Inspect the draft before publishing.')
    run('gh', 'api', '--method', 'PATCH', endpoint, '-F', 'draft=false', '-f', 'make_latest=true')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('level', choices=['patch', 'minor', 'major'])
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    parser.add_argument('--publish', metavar='VERIFIED_COMMIT')
    parser.add_argument('--sha256', help='SHA-256 of the tested ZIP, required for publishing')
    parser.add_argument('--version', help='Expected version, required for publishing')
    channel = parser.add_mutually_exclusive_group()
    channel.add_argument('--mac', type=Path, help='Verified Developer ID Mac asset directory')
    channel.add_argument('--mac-direct', type=Path, help='Verified direct Sparkle asset directory')
    channel.add_argument('--web-only', action='store_true', help='Explicitly publish without a Mac update')
    parser.add_argument('--mac-sha256', help='Verified Mac asset set SHA256 printed by macos.package')
    args = parser.parse_args()
    mac = args.mac or args.mac_direct
    if bool(mac) != bool(args.mac_sha256):
        parser.error('Pass a Mac asset directory and --mac-sha256 together')
    if args.publish and not (mac or args.web_only):
        parser.error('Choose --mac-direct, --mac or --web-only for publication')
    commit = run('git', 'rev-parse', 'HEAD')
    pages = json.loads(run('gh', 'api', '--paginate', '--slurp', 'repos/' + REPO + '/releases?per_page=100'))
    releases = [r for page in pages for r in page]
    version, released = choose(releases, remote_tags(), commit, args.level)
    if args.version and version != args.version:
        raise SystemExit('Remote version changed. Prepare and check the package again.')
    if args.publish:
        remote = run('git', 'ls-remote', '--heads', 'https://github.com/' + REPO + '.git', 'refs/heads/main')
        if (args.publish != commit or args.version != version or not args.sha256 or not remote
                or remote.split()[0] != commit or run('git', 'branch', '--show-current') != 'main'
                or run('git', 'status', '--porcelain')):
            raise SystemExit('Publish requires a clean, verified checkout at the current main commit, version and hash.')
    path = build(version, args.output, commit)
    checksum = digest(path)
    print(version, commit, checksum, path)
    assets = [path]
    sums = path.with_name('SHA256SUMS')
    sums.write_text(f'{checksum}  {path.name}\n', encoding='ascii')
    if not released or any(a['name'] == sums.name for r in releases if r['tag_name'] == version for a in r['assets']):
        assets.append(sums)
    if mac:
        from macos.package import verify_release
        assets.extend(verify_release(mac, version, commit, args.mac_sha256, direct=bool(args.mac_direct)))
    if not args.publish:
        return
    if args.sha256 != checksum:
        raise SystemExit('The archive differs from the verified download.')
    if not released:
        publish(version, commit, assets)
    result = json.loads(run('gh', 'release', 'view', version, '--repo', REPO, '--json', 'url,isDraft,isPrerelease'))
    if result['isDraft'] or result['isPrerelease'] or remote_tags().get(version) != commit:
        raise SystemExit('Unexpected release status or tag. Inspect the release.')
    with tempfile.TemporaryDirectory() as tmp:
        for asset in assets:
            run('gh', 'release', 'download', version, '--repo', REPO, '--pattern', asset.name, '--dir', tmp)
            if digest(Path(tmp) / asset.name) != digest(asset):
                raise SystemExit('Published checksum mismatch for ' + asset.name)
    print(result['url'])


if __name__ == '__main__':
    main()
