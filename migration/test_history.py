"""History rewrite regression: annotated/light tags and test-only commits."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / 'tools/repo/prepare-test-history.py'


@unittest.skipUnless(shutil.which('git-filter-repo'), 'git-filter-repo required')
class HistoryRewriteTests(unittest.TestCase):
    def test_tags_and_all_branches_retain_mapped_commits(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = base/'source'
            source.mkdir()

            def git(*args):
                return subprocess.check_output(['git', '-C', str(source), *args],
                                               text=True, stderr=subprocess.PIPE).strip()

            git('init', '-b', 'main')
            git('config', 'user.name', 'History test')
            git('config', 'user.email', 'history@example.invalid')
            (source/'kernel').mkdir()
            (source/'kernel/main.c').write_text('production\n')
            (source/'tools/tests').mkdir(parents=True)
            (source/'tools/tests/probe.py').write_text('test v1\n')
            git('add', '.')
            git('commit', '-m', 'production and test')
            git('tag', '-a', 'v1', '-m', 'annotated release')
            git('tag', 'light')
            git('branch', 'feature')
            (source/'tools/tests/probe.py').write_text('test v2\n')
            git('add', '.')
            git('commit', '-m', 'only a test changed')
            git('tag', '-a', 'test-only', '-m', 'keep this tagged commit')
            # Local app captures may point directly to a tree. They must not
            # cause old test data to survive in the publishable mirror.
            tree = git('rev-parse', 'HEAD^{tree}')
            git('update-ref', 'refs/codex/example', tree)
            before = git('rev-parse', 'HEAD')
            manifest = base/'paths.json'
            manifest.write_text(json.dumps({'paths': ['tools/tests/probe.py'],
                                            'directory_prefixes': ['tools/tests']}))
            output = base/'result'
            result = subprocess.run(['python3', str(SCRIPT), '--source', str(source),
                                     '--manifest', str(manifest), '--output', str(output)],
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads((output/'report.json').read_text())
            self.assertEqual(report['tags_verified'], 3)
            self.assertTrue(report['source_refs_unchanged'])
            self.assertEqual(git('rev-parse', 'HEAD'), before)
            self.assertEqual(git('rev-parse', 'refs/codex/example'), tree)
            tags = {t['tag']: t for t in json.loads((output/'tags.json').read_text())}
            self.assertEqual(tags['light']['type'], 'commit')
            self.assertEqual(tags['v1']['type'], 'tag')
            self.assertNotEqual(tags['v1']['new_commit'], tags['test-only']['new_commit'])
            core = output/'A20OS.git'
            history = subprocess.check_output(['git', '-C', str(core), 'log', '--all',
                                               '--name-only', '--format='], text=True)
            self.assertNotIn('tools/tests', history)
            self.assertIn('kernel/main.c', history)
            subprocess.run(['git', '-C', str(core), 'fsck', '--full', '--no-reflogs'], check=True)


if __name__ == '__main__':
    unittest.main()
