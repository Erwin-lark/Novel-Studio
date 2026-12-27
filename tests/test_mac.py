"""Release invariants shared by the command line packager and the native updater."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from macos.package import BUNDLE, FEED, NAMESPACE, Signing, build_number, dmg_name, feed, metadata, origin


class MacReleaseTests(unittest.TestCase):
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
        self.assertEqual(dmg_name('v1.2.0', preview=True), 'Novel-Studio-v1.2.0-Preview-arm64.dmg')

    def test_feed_and_build(self):
        tag = 'v1.10.0'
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
let mac = CommandLine.arguments.dropFirst().map { String($0) }
precondition(build(assets: mac) == 11000)
precondition(build(assets: ["web.zip"]) == nil)
precondition(build(assets: [mac[0]]) == nil)
precondition(build(assets: [mac[1]]) == nil)
precondition(build(assets: [mac[0], mac[2]]) == nil)
precondition(build(draft: true, assets: mac) == nil)
precondition(build(pre: true, assets: mac) == nil)
precondition(Release.build("1.10.0-rc") == nil)
precondition(Release.build("1.010.0") == nil)
''')
            binary = Path(tmp) / 'filter'
            source = Path(__file__).resolve().parents[1] / 'macos/Release.swift'
            subprocess.run(['swiftc', source, main, '-o', binary], check=True)
            subprocess.run([binary, FEED, dmg_name('v1.10.0'), dmg_name('v1.10.0', preview=True)], check=True)
