import unittest

from release import choose, increment


class VersionTests(unittest.TestCase):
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
