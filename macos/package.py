"""Build direct Sparkle updates, Developer ID releases or isolated rehearsals."""
import argparse
import base64
import hashlib
import html
import os
from pathlib import Path
import plistlib
import secrets
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from release import FILES, REPO, ROOT, digest, numbers, run

CACHE = ROOT / '.mac-build' / 'cache'
BUNDLE = 'com.github.erwin-lark.NovelStudio'
APP_NAME = 'Novel-Studio'
MINIMUM = '13.0'
FEED = 'mac-arm64.xml'
DIRECT_FEED = 'mac-direct-arm64.xml'
CHECKSUMS = 'mac-arm64.sha256'
SPARKLE = 'https://github.com/sparkle-project/Sparkle/releases/download/2.11.1/Sparkle-2.11.1.tar.xz'
PYTHON = ('https://github.com/astral-sh/python-build-standalone/releases/download/20261215/'
          'cpython-3.13.18%2B20261215-aarch64-apple-darwin-pgo%2Blto-full.tar.zst')
NAMESPACE = 'http://www.andymatuschak.org/xml-namespaces/sparkle'
ET.register_namespace('sparkle', NAMESPACE)


def command(*args, stdin=None):
    result = subprocess.run(args, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        # Signing programs can echo account data. Only expose diagnostics from build tools.
        if Path(args[0]).name in ('swiftc', 'hdiutil', 'tar', 'curl', 'iconutil', 'sips'):
            print(result.stderr.decode(errors='replace'))
        raise SystemExit(f'{Path(args[0]).name} failed ({result.returncode})')
    return result.stdout.decode().strip()


def unpack(directory, filename, url, sha, *members):
    CACHE.mkdir(exist_ok=True, parents=True)
    path = CACHE / filename
    if not path.exists() or digest(path) != sha:
        temporary = directory / filename
        command('curl', '-fsSL', '--retry', '3', '--proto', '=https', '-o', temporary, url)
        if digest(temporary) != sha:
            raise SystemExit('Dependency checksum mismatch: ' + filename)
        os.replace(temporary, path)
    command('tar', '-xf', path, '-C', directory, *members)


def sparkle(directory):
    unpack(directory, 'Sparkle.tar.xz', SPARKLE,
           'd1ab0b72bb04127d1bc3c530a65521a69399149c772d18937e4b5a18a73ade98',
           './Sparkle.framework', './bin', './LICENSE')


def build_number(tag):
    major, minor, patch = numbers(tag)
    if major > 9999 or minor > 99 or patch > 99 or not any((major, minor, patch)):
        raise ValueError('Mac version outside the build number range')
    return str(major * 10000 + minor * 100 + patch)


def dmg_name(tag):
    return f'{APP_NAME}-{tag}-arm64.dmg'


def origin(tag):
    return f'https://github.com/{REPO}/releases/download/{tag}'


def feed(tag, base, identifier, signature, size):
    xml = ET.Element('rss', version='2.0')
    channel = ET.SubElement(xml, 'channel')
    ns = '{' + NAMESPACE + '}'
    ET.SubElement(channel, 'title').text = APP_NAME
    ET.SubElement(channel, ns + 'bundleIdentifier').text = identifier
    item = ET.SubElement(channel, 'item')
    ET.SubElement(item, 'title').text = f'{APP_NAME} {tag}'
    ET.SubElement(item, ns + 'version').text = build_number(tag)
    ET.SubElement(item, ns + 'shortVersionString').text = tag[1:]
    ET.SubElement(item, ns + 'minimumSystemVersion').text = MINIMUM
    ET.SubElement(item, ns + 'hardwareRequirements').text = 'arm64'
    notes = (ROOT / 'RELEASE.md').read_text(encoding='utf-8').split('## Run')[0].strip().replace('**', '')
    ET.SubElement(item, 'description').text = ''.join(
        '<p>' + html.escape(p.strip('# ')) + '</p>' for p in notes.split('\n\n'))
    ET.SubElement(item, 'enclosure', {'url': base + '/' + dmg_name(tag), 'type': 'application/octet-stream',
                                      'length': str(size), ns + 'edSignature': signature})
    return xml


class Signing:
    def __init__(self, directory, candidate=False, preview=False, direct=False):
        if preview and (candidate or direct):
            raise ValueError('A manual preview cannot use an update channel')
        self.preview = preview
        self.direct = direct
        self.bin = directory / 'bin'
        self.seed = None
        self.identifier = BUNDLE + '.Preview' if preview or (direct and not candidate) else BUNDLE
        if preview:
            self.identity = '-'
            return
        if candidate:
            self.seed = base64.b64encode(secrets.token_bytes(32))
            self.args = ['--ed-key-file', '-']
            self.public = command('swift', '-e', '''
                import CryptoKit
                import Foundation
                let key = try Curve25519.Signing.PrivateKey(rawRepresentation: Data(base64Encoded: readLine()!)!)
                print(key.publicKey.rawRepresentation.base64EncodedString())
            ''', stdin=self.seed)
            self.identifier += '.candidate.' + hashlib.sha256(self.public.encode()).hexdigest()[:12]
            self.identity = '-'
        elif direct:
            self.identity = '-'
            self.args = ['--account', 'Novel-Studio-direct']
            pin = os.environ.get('NOVEL_DIRECT_KEY_SHA256')
            if not pin:
                raise SystemExit('Pin the owner’s Sparkle public key with NOVEL_DIRECT_KEY_SHA256')
            self.public = command(self.bin / 'generate_keys', *self.args, '-p')
            if hashlib.sha256(base64.b64decode(self.public, validate=True)).hexdigest() != pin:
                raise SystemExit('Novel-Studio-direct does not match the pinned Sparkle key')
        else:
            self.args = ['--account', 'Novel-Studio-production']
            self.public = command(self.bin / 'generate_keys', *self.args, '-p')
            self.identity = os.environ.get('NOVEL_DEVELOPER_ID')
            if not self.identity or self.identity == '-' or not os.environ.get('NOVEL_NOTARY_PROFILE'):
                raise SystemExit('Configure Developer ID, notary profile and production Sparkle account')
        if len(base64.b64decode(self.public, validate=True)) != 32:
            raise SystemExit('Invalid Sparkle public key')

    def sign(self, path, *extra):
        options = [] if self.identity == '-' else ['--options', 'runtime', '--timestamp']
        command('codesign', '--force', '--sign', self.identity, *options, *extra, path)

    def notarize(self, path, directory):
        if self.identity == '-':
            return
        submit = path
        if path.suffix == '.app':
            submit = directory / 'notarize.zip'
            command('ditto', '-c', '-k', '--keepParent', path, submit)
        command('xcrun', 'notarytool', 'submit', submit, '--keychain-profile',
                os.environ['NOVEL_NOTARY_PROFILE'], '--wait')
        command('xcrun', 'stapler', 'staple', path)
        command('xcrun', 'stapler', 'validate', path)

    def update(self, *args):
        return command(self.bin / 'sign_update', *self.args, *args, stdin=self.seed)


def make_icon(directory, resources):
    iconset = directory / 'Studio.iconset'
    iconset.mkdir()
    for points in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            size = str(points * scale)
            suffix = '@2x' if scale == 2 else ''
            command('sips', '-s', 'format', 'png', '-z', size, size, ROOT / 'macos/Studio.png',
                    '--out', iconset / f'icon_{points}x{points}{suffix}.png')
    command('iconutil', '-c', 'icns', iconset, '-o', resources / 'Studio.icns')


def install_sparkle(directory, contents, signing):
    shutil.copyfile(directory / 'LICENSE', contents / 'Resources/licenses/Sparkle.txt')
    framework = contents / 'Frameworks/Sparkle.framework'
    shutil.copytree(directory / 'Sparkle.framework', framework, symlinks=True)
    if signing.identity != '-':
        version = framework / 'Versions/B'
        for service in (version / 'XPCServices').glob('*.xpc'):
            signing.sign(service, '--preserve-metadata=entitlements')
        signing.sign(version / 'Autoupdate')
        signing.sign(version / 'Updater.app')
        signing.sign(framework)
    flags = ['-D', 'CANDIDATE'] if signing.seed else []
    if signing.direct:
        flags.extend(['-D', 'DIRECT_UPDATES'])
    return ['-F', directory, '-framework', 'Sparkle', '-Xlinker', '-rpath', '-Xlinker',
            '@executable_path/../Frameworks', *flags]


def prepare(directory, signing):
    contents = directory / 'image' / f'{APP_NAME}.app' / 'Contents'
    resources = contents / 'Resources'
    (contents / 'MacOS').mkdir(parents=True)
    studio = resources / 'studio'
    (studio / 'web/static').mkdir(parents=True)
    for name in FILES:
        if name == 'app.py':
            continue
        if name.endswith('.py') or name.startswith('web/') or name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
            shutil.copyfile(ROOT / name, studio / name)
    index = studio / 'web/static/index.html'
    index.write_bytes(index.read_bytes().replace(b'__STUDIO_BASE__', b'').replace(b'__STUDIO_SCOPE__', b''))
    shutil.copyfile(ROOT / 'macos/desktop.py', studio / 'desktop.py')
    for suffix, target in [('js', 'app.js'), ('css', 'style.css')]:
        with (studio / 'web/static' / target).open('ab') as output:
            output.write(b'\n' + (ROOT / 'macos' / ('studio.' + suffix)).read_bytes())
    make_icon(directory, resources)
    unpack(directory, 'CPython.tar.zst', PYTHON,
           '6ad47cac88184b0b23167ac7554c3a11f73f455c0df8420f4c32ec18a992759a',
           'python/install/bin/python3.13', 'python/install/lib/python3.13', 'python/licenses')
    python = resources / 'runtime'
    shutil.copytree(directory / 'python/install', python,
                    ignore=shutil.ignore_patterns('site-packages', 'test', 'tests', 'ensurepip', 'idlelib',
                                                  'tkinter', '_tkinter*', 'turtledemo', '__pycache__', 'config-*'))
    shutil.copytree(directory / 'python/licenses', resources / 'licenses')
    for binary in [python / 'bin/python3.13', *python.rglob('*.so')]:
        signing.sign(binary)
    flags = ['-D', 'MANUAL_PREVIEW'] if signing.preview else install_sparkle(directory, contents, signing)
    command('swiftc', '-parse-as-library', '-O', '-target', 'arm64-apple-macos' + MINIMUM,
            *flags, *sorted((ROOT / 'macos').glob('*.swift')),
            '-o', contents / 'MacOS/Novel-Studio')
    (directory / 'image/Applications').symlink_to('/Applications')
    return contents.parent


def metadata(tag, commit, signing, local):
    info = dict(CFBundleIdentifier=signing.identifier, CFBundleName=APP_NAME,
                CFBundleExecutable=APP_NAME, CFBundleIconFile='Studio', CFBundlePackageType='APPL',
                CFBundleVersion=build_number(tag), CFBundleShortVersionString=tag[1:],
                CFBundleDevelopmentRegion='zh_CN', CFBundleLocalizations=['zh-Hans', 'en'],
                NSHighResolutionCapable=True, LSMinimumSystemVersion=MINIMUM,
                StudioCommit=commit)
    if signing.identifier == BUNDLE + '.Preview':
        info['CFBundleDisplayName'] = APP_NAME
    if not signing.preview:
        info.update(SUPublicEDKey=signing.public, SUEnableAutomaticChecks=False, SUAllowsAutomaticUpdates=False,
                    SUVerifyUpdateBeforeExtraction=True, SURequireSignedFeed=True, SURequireFeedBundleIdentifier=True,
                    SUSignedFeedFailureExpirationInterval=0, SUAllowsKeyRotationBeforeExtraction=False)
    info['CFBundleDocumentTypes'] = [dict(CFBundleTypeName='Novel Studio import', CFBundleTypeRole='Viewer',
                                          LSHandlerRank='Alternate', LSItemContentTypes=[
                                              'public.plain-text', 'org.idpf.epub-container', BUNDLE + '.project'])]
    info['UTImportedTypeDeclarations'] = [dict(UTTypeIdentifier=BUNDLE + '.project',
                                              UTTypeConformsTo=['public.data'],
                                              UTTypeTagSpecification={'public.filename-extension': ['epubstudio']})]
    if local and not signing.preview:
        info['NSAppTransportSecurity'] = {'NSAllowsLocalNetworking': True}
        info['CandidateOrigin'] = local
        if not signing.direct:
            info['CFBundleName'] = 'Novel Studio Candidate'
    return info


def checksums(*paths):
    return ''.join(f'{digest(path)}  {path.name}\n' for path in paths)


def asset_paths(folder, tag, direct):
    dmg = folder / dmg_name(tag)
    if direct:
        return dmg, dmg.with_suffix('.sha256'), folder / DIRECT_FEED
    return dmg, folder / CHECKSUMS, folder / FEED


def set_digest(dmg, xml):
    # Bind approval to both signed artifacts. The direct sidecar still works with just the DMG.
    return hashlib.sha256(checksums(dmg, xml).encode('ascii')).hexdigest()


def build(directory, app, signing, tag, commit, dest, local=None):
    dest.mkdir(parents=True, exist_ok=False)
    info = metadata(tag, commit, signing, local)
    (app / 'Contents/Info.plist').write_bytes(plistlib.dumps(info))
    signing.sign(app)
    command('codesign', '--verify', '--deep', '--strict', app)
    signing.notarize(app, directory)
    dmg, hashes, xml = asset_paths(dest, tag, signing.direct)
    command('hdiutil', 'create', '-fs', 'HFS+', '-volname', f'{APP_NAME} {tag}',
            '-srcfolder', app.parent, '-format', 'UDZO', '-quiet', dmg)
    signing.sign(dmg)
    signing.notarize(dmg, directory)
    command('hdiutil', 'verify', dmg)
    if signing.preview:
        command('codesign', '--verify', '--strict', dmg)
        verify_image(directory, dmg, app.name, info, preview=True)
        checksum = digest(dmg)
        checksum_file = dmg.with_suffix('.sha256')
        checksum_file.write_text(f'{checksum}  {dmg.name}\n', encoding='ascii')
        print(tag, 'manual preview, build', build_number(tag), 'SHA256', checksum, dmg)
        for asset in (dmg, checksum_file):
            print('URL after publication:', origin(tag) + '/' + asset.name)
        return
    signature = signing.update('-p', dmg)
    base = local or origin(tag)
    if local and signing.direct:
        base += '/releases/download/' + tag
    tree = feed(tag, base, signing.identifier, signature, dmg.stat().st_size)
    xml.write_bytes(ET.tostring(tree, encoding='utf-8', xml_declaration=True))
    signing.update(xml)
    signing.update('--verify', xml)
    signing.update('--verify', dmg, signature)
    hashes.write_text(checksums(dmg) if signing.direct else checksums(dmg, xml), encoding='ascii')
    print(tag, 'build', build_number(tag), 'SHA256', digest(dmg), dmg)


def verify_image(directory, dmg, name, expected, preview=False, direct=False):
    mount = directory / 'mount'
    mount.mkdir()
    command('hdiutil', 'attach', '-readonly', '-nobrowse', '-noautoopen', '-mountpoint', mount, dmg)
    try:
        app = mount / name
        command('codesign', '--verify', '--deep', '--strict', app)
        if os.readlink(mount / 'Applications') != '/Applications':
            raise SystemExit('Unexpected Applications link')
        frameworks = app / 'Contents/Frameworks'
        if preview:
            if frameworks.exists():
                raise SystemExit('Unexpected preview framework')
        elif not (frameworks / 'Sparkle.framework/Sparkle').is_file():
            raise SystemExit('Sparkle is missing from this update')
        if not preview and not direct:
            command('xcrun', 'stapler', 'validate', app)
            command('spctl', '--assess', '--type', 'execute', app)
        info = plistlib.loads((app / 'Contents/Info.plist').read_bytes())
        if info != expected:
            raise SystemExit('Unexpected app version, signing key, commit or channel')
        if command('lipo', '-archs', app / 'Contents/MacOS/Novel-Studio') != 'arm64':
            raise SystemExit('Unexpected macOS architecture')
    finally:
        command('hdiutil', 'detach', mount)


def verify_release(folder, tag, commit, checksum, direct=False):
    """Bind the tested DMG, signed feed and sealed app to the precise Web release."""
    dmg, hashes, xml = asset_paths(folder, tag, direct)
    if set(folder.iterdir()) != {dmg, hashes, xml} or any(p.is_symlink() for p in (dmg, hashes, xml)):
        raise SystemExit('Manual Mac downloads, mixed or incomplete update sets cannot be published')
    expected_hashes = checksums(dmg) if direct else checksums(dmg, xml)
    if set_digest(dmg, xml) != checksum or hashes.read_bytes() != expected_hashes.encode('ascii'):
        raise SystemExit('Mac release checksums do not match the verified set')
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE.parent) as tmp:
        directory = Path(tmp)
        sparkle(directory)
        signing = Signing(directory, direct=direct)
        signing.update('--verify', xml)
        actual = ET.parse(xml).getroot()
        signature = actual.find('./channel/item/enclosure').attrib['{' + NAMESPACE + '}edSignature']
        signing.update('--verify', dmg, signature)
        expected = feed(tag, origin(tag), signing.identifier, signature, dmg.stat().st_size)
        if ET.tostring(expected) != ET.tostring(actual):
            raise SystemExit('Unexpected Mac release metadata or asset URL')
        command('codesign', '--verify', '--strict', dmg)
        if not direct:
            command('xcrun', 'stapler', 'validate', dmg)
        verify_image(directory, dmg, 'Novel-Studio.app', metadata(tag, commit, signing, None), direct=direct)
    return [dmg, hashes, xml]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--candidate-pair', metavar='SECOND_TAG')
    mode.add_argument('--preview', action='store_true', help='Ad hoc arm64 preview with manual updates only')
    parser.add_argument('--direct', action='store_true', help='Signed Sparkle updates for the original manual shelf')
    parser.add_argument('--port', type=int)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.direct and args.preview:
        parser.error('Choose either direct updates or a legacy manual preview')
    if args.output is None:
        target = 'MacPreview' if args.preview else 'Mac'
        if args.direct:
            target = 'MacDirectRehearsal' if args.candidate_pair else 'MacDirect'
        args.output = ROOT / 'dist' / target
    commit = run('git', 'rev-parse', 'HEAD')
    tags = [args.tag]
    local = None
    if args.candidate_pair:
        if not args.port or not 1024 <= args.port <= 65535 or numbers(args.candidate_pair) <= numbers(args.tag):
            parser.error('Provide a loopback port and an increasing pair of versions')
        local = f'http://127.0.0.1:{args.port}'
        tags.append(args.candidate_pair)
    elif args.port is not None or run('git', 'status', '--porcelain'):
        parser.error('Preview and release builds require a clean checkout and no loopback port')
    for tag in tags:
        build_number(tag)
        if (args.output / tag).exists():
            parser.error('Choose a fresh output folder')
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE.parent) as tmp:
        directory = Path(tmp)
        if not args.preview:
            sparkle(directory)
        signing = Signing(directory, candidate=bool(local), preview=args.preview, direct=args.direct)
        app = prepare(directory, signing)
        for tag in tags:
            build(directory, app, signing, tag, commit, args.output / tag, local)
            if not local and not args.preview:
                dmg, _, xml = asset_paths(args.output / tag, tag, args.direct)
                checksum = set_digest(dmg, xml)
                verify_release(args.output / tag, tag, commit, checksum, direct=args.direct)
                print('Verified Mac asset set SHA256', checksum)


if __name__ == '__main__':
    main()
