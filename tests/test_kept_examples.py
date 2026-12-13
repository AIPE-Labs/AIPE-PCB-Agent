"""The files kept from the two older buck examples match their stored manifest; the V3 scripts explain the archive."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from automation.sic_v3 import archived
from automation.verification import kept_examples

ROOT = Path(__file__).resolve().parents[1]


class KeptExamplesTests(unittest.TestCase):
    def test_committed_files_of_the_older_examples_match_the_manifest(self):
        # committed content when this is a git checkout (other tests may re-export a netlist into the working tree)
        now = kept_examples.committed()
        result = kept_examples.compare(now if now else None)
        self.assertGreater(result['files'], 300)
        self.assertEqual((result['missing'], result['added'], result['changed']), ([], [], []),
                         'a file of the older examples changed without examples/kept-buck-files.sha256.json; if the change is '
                         'deliberate run python -m automation.verification.kept_examples --write and say so in the changelog')

    def test_the_comparison_notices_a_change_an_addition_and_a_removal(self):
        # start from the manifest itself, not from the working tree, so that the result depends on nothing but the three edits
        files = json.loads(kept_examples.MANIFEST.read_text(encoding='utf-8'))['files']
        first, second = sorted(files)[:2]
        altered = dict(files)
        altered[first] = dict(bytes=files[first]['bytes'] + 1, sha256='0' * 64)
        del altered[second]
        altered['examples/buck-48v-24v-1kw/new-file.txt'] = dict(bytes=1, sha256='1' * 64)
        result = kept_examples.compare(altered)
        self.assertEqual((result['changed'], result['missing'], result['added']), ([first], [second], ['examples/buck-48v-24v-1kw/new-file.txt']))

    def test_manifest_covers_both_directories(self):
        files = kept_examples.current()
        for base in kept_examples.HISTORICAL:
            self.assertTrue(any(path.startswith(base + '/') for path in files), base)


class ArchivedV3Tests(unittest.TestCase):
    def test_v3_scripts_explain_the_archive_and_exit_3_when_the_example_is_absent(self):
        if (ROOT / archived.V3_DIRECTORY).is_dir():
            self.skipTest('the V3 example has been restored into this checkout')
        for module, stage in (('verify_package', 'evidence'), ('verify_package', 'netlists'), ('review_package', 'freeze')):
            with self.subTest(module=module, stage=stage):
                done = subprocess.run([sys.executable, '-m', f'automation.sic_v3.{module}', stage], cwd=ROOT, capture_output=True, text=True,
                                      env={**os.environ, 'PYTHONPATH': str(ROOT)})
                self.assertEqual(done.returncode, archived.EXIT_ARCHIVED, done.stdout + done.stderr)
                self.assertIn('archived in version 0.2.1', done.stderr)
                self.assertIn(f'git checkout {archived.ARCHIVE_COMMIT} -- {archived.V3_DIRECTORY}', done.stderr)
                self.assertNotIn('Traceback', done.stderr)

    def test_the_archive_commit_is_the_one_the_history_note_names(self):
        note = (ROOT / 'docs/history/README.md').read_text(encoding='utf-8')
        self.assertIn(archived.ARCHIVE_COMMIT, note)
        self.assertIn(f'git checkout {archived.ARCHIVE_COMMIT} -- {archived.V3_DIRECTORY}', note)


if __name__ == '__main__':
    unittest.main()
