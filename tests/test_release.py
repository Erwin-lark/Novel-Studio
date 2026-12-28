import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from release import choose, digest, increment, publish


class VersionTests(unittest.TestCase):
    def test_incomplete_or_changed_draft_is_never_published(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = [Path(tmp) / name for name in ('app.dmg', 'app.sha256', 'mac-direct-arm64.xml')]
            for path in files:
                path.write_text(path.name)
            assets = [dict(name=p.name, digest='sha256:' + digest(p), state='uploaded') for p in files]
            for uploaded in (assets[:-1], assets + [assets[0]], [*assets[:-1], dict(assets[-1], digest='wrong')], assets):
                draft = dict(tag_name='v1.3.0', target_commitish='main-sha', draft=True, prerelease=False, assets=uploaded)
                with patch('release.remote_tags', return_value={}), patch('release.run') as run:
                    run.side_effect = ['', json.dumps(dict(databaseId=42)), json.dumps(draft), 'main-sha', '']
                    if uploaded == assets:
                        publish('v1.3.0', 'main-sha', files)
                        self.assertIn('draft=false', run.call_args.args)
                    else:
                        with self.assertRaisesRegex(SystemExit, 'Inspect the draft'):
                            publish('v1.3.0', 'main-sha', files)
                        self.assertFalse(any('PATCH' in call.args for call in run.call_args_list))

    def test_semantic_increments(self):
        self.assertEqual(increment('v1.2.3', 'patch'), 'v1.2.4')
        self.assertEqual(increment('v1.2.3', 'minor'), 'v1.3.0')
        self.assertEqual(increment('v1.2.3', 'major'), 'v2.0.0')
        self.assertEqual(choose([], {}, 'sha', 'major'), ('v1.0.0', False))

    def test_numeric_order_collision_and_retry(self):
        rows = [dict(tag_name=name, draft=False, prerelease=False) for name in ['v1.9.2', 'v1.10.1']]
        rows.append(dict(tag_name='v2.0.0', draft=True, prerelease=False))
        rows.append(dict(tag_name='v3.0.0', draft=False, prerelease=True))
        tags = {'v1.10.1': 'current'}
        self.assertEqual(choose(rows, tags, 'next', 'minor'), ('v1.11.0', False))
        self.assertEqual(choose(rows, tags, 'current', 'minor'), ('v1.10.1', True))
        with self.assertRaises(SystemExit):
            choose(rows, tags, 'next', 'major')
        with self.assertRaises(SystemExit):
            choose(rows, {'v1.10.2': 'foreign'}, 'next', 'patch')
