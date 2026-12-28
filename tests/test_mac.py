"""Release invariants shared by the command line packager and the native updater."""
from contextlib import redirect_stdout
import base64
import hashlib
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from macos.package import (BUNDLE, CHECKSUMS, DIRECT_FEED, FEED, NAMESPACE, Signing, asset_paths,
                           build, build_number, checksums, dmg_name, feed, metadata, origin,
                           set_digest, verify_release)
from release import digest


class MacReleaseTests(unittest.TestCase):
    def test_direct_update_requires_pinned_owner_key_and_continues_manual_shelf(self):
        with patch.dict(os.environ, clear=True), patch('macos.package.command') as lookup:
            with self.assertRaisesRegex(SystemExit, 'NOVEL_DIRECT_KEY_SHA256'):
                Signing(Path('.'), direct=True)
            lookup.assert_not_called()
            public = os.urandom(32)
            lookup.return_value = base64.b64encode(public).decode()
            os.environ['NOVEL_DIRECT_KEY_SHA256'] = '0' * 64
            with self.assertRaisesRegex(SystemExit, 'pinned'):
                Signing(Path('.'), direct=True)
            os.environ['NOVEL_DIRECT_KEY_SHA256'] = hashlib.sha256(public).hexdigest()
            signing = Signing(Path('.'), direct=True)
            lookup.assert_called_with(Path('bin/generate_keys'), '--account', 'Novel-Studio-direct', '-p')
            info = metadata('v1.3.0', 'a' * 40, signing, None)
            self.assertEqual(info['CFBundleIdentifier'], Signing(Path('.'), preview=True).identifier)
            self.assertEqual(info['CFBundleDisplayName'], 'Novel-Studio')
            self.assertEqual(info['SUPublicEDKey'], lookup.return_value)
            self.assertNotIn('CandidateOrigin', info)
            for key in ('SURequireSignedFeed', 'SUVerifyUpdateBeforeExtraction', 'SURequireFeedBundleIdentifier'):
                self.assertTrue(info[key])
            self.assertEqual(info['SUSignedFeedFailureExpirationInterval'], 0)
            self.assertFalse(info['SUAllowsKeyRotationBeforeExtraction'])

    def test_direct_publication_binds_both_signatures_and_checksum_to_approved_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tag = 'v1.3.0'
            dmg, sidecar, xml = asset_paths(folder, tag, True)
            dmg.write_bytes(b'image')
            sidecar.write_text(checksums(dmg))
            with self.assertRaisesRegex(SystemExit, 'incomplete'):
                verify_release(folder, tag, 'a' * 40, digest(sidecar), direct=True)
            xml.write_bytes(b'first signed feed')
            approved = set_digest(dmg, xml)
            with self.assertRaisesRegex(SystemExit, 'mixed'):
                verify_release(folder, tag, 'a' * 40, approved)
            xml.write_bytes(b'other feed')
            with self.assertRaisesRegex(SystemExit, 'checksums'):
                verify_release(folder, tag, 'a' * 40, approved, direct=True)
            sidecar.write_text('wrong name')
            with self.assertRaisesRegex(SystemExit, 'checksums'):
                verify_release(folder, tag, 'a' * 40, set_digest(dmg, xml), direct=True)

    def test_manual_preview_has_no_update_channel(self):
        with self.assertRaises(ValueError):
            Signing(Path('.'), candidate=True, preview=True)
        signing = Signing(Path('.'), preview=True)
        info = metadata('v1.2.0', 'a' * 40, signing, None)
        self.assertEqual(info['CFBundleIdentifier'], BUNDLE + '.Preview')
        self.assertEqual(info['CFBundleVersion'], '10200')
        self.assertEqual(info['CFBundleShortVersionString'], '1.2.0')
        self.assertEqual(signing.identity, '-')
        self.assertNotIn('CandidateOrigin', info)
        self.assertFalse(any(key.startswith('SU') for key in info))
        self.assertEqual(info['CFBundleName'], 'Novel-Studio')
        self.assertEqual(info['CFBundleDisplayName'], 'Novel-Studio')
        self.assertEqual(info['CFBundleExecutable'], 'Novel-Studio')

    def test_manual_assets_match_and_are_excluded_from_signed_publication(self):
        def create_image(*args):
            if args[:2] == ('hdiutil', 'create'):
                args[-1].write_bytes(b'test image')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'Novel-Studio.app'
            (app / 'Contents').mkdir(parents=True)
            dest = root / 'MacPreview' / 'v1.2.1'
            with patch('macos.package.command', side_effect=create_image), patch('macos.package.verify_image'):
                with redirect_stdout(StringIO()) as output:
                    build(root, app, Signing(root, preview=True), 'v1.2.1', 'a' * 40, dest)
            dmg = dest / 'Novel-Studio-v1.2.1-arm64.dmg'
            checksum = dest / 'Novel-Studio-v1.2.1-arm64.sha256'
            self.assertEqual(set(dest.iterdir()), {dmg, checksum})
            for asset in (dmg, checksum):
                self.assertIn(origin('v1.2.1') + '/' + asset.name, output.getvalue())
            self.assertEqual(checksum.read_text(), f'{digest(dmg)}  {dmg.name}\n')
            with self.assertRaisesRegex(SystemExit, 'Manual Mac'):
                verify_release(dest, 'v1.2.1', 'a' * 40, digest(checksum))

    def test_feed_and_build(self):
        tag = 'v1.10.0'
        signing = SimpleNamespace(identifier=BUNDLE, preview=False, public='test')
        info = metadata(tag, 'a' * 40, signing, None)
        self.assertEqual(info['CFBundleIdentifier'], BUNDLE)
        self.assertTrue(info['SURequireSignedFeed'])
        self.assertTrue(info['SURequireFeedBundleIdentifier'])
        self.assertTrue(info['SUVerifyUpdateBeforeExtraction'])
        self.assertEqual(info['SUSignedFeedFailureExpirationInterval'], 0)
        self.assertGreater(int(build_number(tag)), int(build_number('v1.9.99')))
        for invalid in ['v0.0.0', 'v1.2.100', 'v1.100.0', 'v10000.0.0', 'v1.0.0-rc1']:
            with self.assertRaises(ValueError):
                build_number(invalid)
        channel = feed(tag, origin(tag), BUNDLE, 'test', 42).find('channel')
        ns = '{' + NAMESPACE + '}'
        self.assertEqual(channel.findtext(ns + 'bundleIdentifier'), BUNDLE)
        item = channel.find('item')
        self.assertEqual(item.findtext(ns + 'version'), '11000')
        self.assertEqual(item.findtext(ns + 'hardwareRequirements'), 'arm64')
        self.assertEqual(item.findtext(ns + 'minimumSystemVersion'), '13.0')
        self.assertEqual(item.find('enclosure').attrib['url'],
                         'https://github.com/Erwin-lark/Novel-Studio/releases/download/v1.10.0/' + dmg_name(tag))

    @unittest.skipUnless(sys.platform == 'darwin' and shutil.which('swiftc'), 'macOS Swift compiler required')
    def test_native_release_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / 'main.swift'
            main.write_text('''
func build(draft: Bool = false, pre: Bool = false, assets: [String]) -> Int? {
    Release(tag_name: "v1.10.0", prerelease: pre, draft: draft,
            assets: assets.map { Release.Asset(name: $0, state: "uploaded") }).eligibleBuild
}
let feed = CommandLine.arguments[1]
let dmg = CommandLine.arguments[2]
let production = [feed, dmg, CommandLine.arguments[3]]
let manual = [dmg, "Novel-Studio-v1.10.0-arm64.sha256"]
let legacy = ["Novel-Studio-v1.10.0-Preview-arm64.dmg", "Novel-Studio-v1.10.0-Preview-arm64.sha256"]
let direct = manual + [CommandLine.arguments[4]]
#if DIRECT_UPDATES
precondition(build(assets: direct) == 11000)
precondition(build(assets: production) == nil)
precondition(build(assets: [feed, dmg]) == nil)
precondition(build(assets: [CommandLine.arguments[4], dmg]) == nil)
#else
precondition(build(assets: direct) == nil)
precondition(build(assets: production) == 11000)
precondition(build(assets: [feed, dmg]) == 11000)
#endif
precondition(build(assets: direct + [feed]) == nil)
precondition(build(draft: true, assets: direct) == nil)
precondition(build(pre: true, assets: direct) == nil)
precondition(build(assets: ["Novel-Studio-v1.10.0.zip", "SHA256SUMS"]) == nil)
precondition(build(assets: [feed]) == nil)
precondition(build(assets: [dmg]) == nil)
precondition(build(assets: manual) == nil)
precondition(build(assets: manual + [feed]) == nil)
precondition(build(assets: legacy) == nil)
precondition(build(assets: legacy + [feed]) == nil)
precondition(build(draft: true, assets: production) == nil)
precondition(build(pre: true, assets: production) == nil)
precondition(Release.build("1.10.0-rc") == nil)
precondition(Release.build("1.010.0") == nil)
''')
            binary = Path(tmp) / 'filter'
            source = Path(__file__).resolve().parents[1] / 'macos/Release.swift'
            for flags in ([], ['-D', 'DIRECT_UPDATES']):
                subprocess.run(['swiftc', *flags, source, main, '-o', binary], check=True)
                subprocess.run([binary, FEED, dmg_name('v1.10.0'), CHECKSUMS, DIRECT_FEED], check=True)
