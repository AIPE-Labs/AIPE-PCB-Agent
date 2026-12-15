"""The `aipe-pcb` command line, the self-test and the packaged requirement template; host-side, no KiCad."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from automation import cli, selftest
from automation.dab_v1 import requirements as rq

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, cwd=None):
    return subprocess.run([sys.executable, '-m', 'automation.cli', *args], cwd=cwd or ROOT, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONPATH': str(ROOT)})


class TemplateTests(unittest.TestCase):
    def test_packaged_template_is_the_example_requirement_set_byte_for_byte(self):
        example = {p.name: p.read_bytes() for p in (ROOT / 'examples/dab-10kw/requirements').glob('*.yaml')}
        packaged = {p.name: p.read_bytes() for p in rq.TEMPLATE.glob('*.yaml')}
        self.assertEqual(sorted(packaged), sorted(example))
        self.assertEqual(packaged, example, 'automation/dab_v1/template must be a copy of examples/dab-10kw/requirements')
        self.assertEqual(sorted(p[:-5] for p in packaged), sorted(selftest.TEMPLATE_FILES))

    def test_wheel_configuration_ships_the_template_and_the_console_script(self):
        text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn('"automation.dab_v1" = ["template/*.yaml", "schema/*.json"]', text)
        self.assertIn('aipe-pcb = "automation.cli:main"', text)


class SelfTestTests(unittest.TestCase):
    def test_self_test_passes_states_its_limits_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as empty:
            done = run_cli('self-test', cwd=empty)
            self.assertEqual(os.listdir(empty), [])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('PASS:', done.stdout)
        self.assertNotIn('FAIL', done.stdout)
        self.assertIn('NOT shown: no KiCad file was generated, no ERC or DRC was run', done.stdout)
        self.assertGreaterEqual(done.stdout.count('[independent]'), 15)
        self.assertEqual(done.stdout.count('[regression]'), 3)

    def test_a_wrong_stored_value_makes_the_self_test_fail(self):
        saved = dict(selftest.FOOTPRINTS_ON_BOARD)
        selftest.FOOTPRINTS_ON_BOARD['control'] += 1
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                code = selftest.run()
        finally:
            selftest.FOOTPRINTS_ON_BOARD.update(saved)
        self.assertEqual(code, 1)
        self.assertIn('FAIL [independent] control: parts in the model', out.getvalue())
        self.assertIn('FAILED: 1 of', out.getvalue())
        self.assertNotIn('PASS:', out.getvalue())


class DescribeAndDoctorTests(unittest.TestCase):
    def test_describe_says_for_every_command_what_it_needs(self):
        done = run_cli('describe')
        self.assertEqual(done.returncode, 0, done.stderr)
        data = json.loads(done.stdout)
        self.assertEqual(data['import_name'], 'automation')
        self.assertGreaterEqual(len(data['commands']), 8)
        for command in data['commands']:
            self.assertEqual(sorted(command['needs']), ['checkout', 'kicad'], command['command'])
            self.assertTrue(command['exit_codes'], command['command'])
        standalone = [c['command'].split()[1] for c in data['commands'] if c['command'].startswith('aipe-pcb') and not c['needs']['checkout']]
        self.assertEqual(standalone, ['describe', 'doctor', 'self-test', 'new-project', 'build', 'verify', 'summary'])
        self.assertEqual([c['command'].split()[1] for c in data['commands'] if c['needs']['kicad'] and not c['needs']['checkout']], ['build', 'verify'])
        from automation.dab_v1 import contract
        build = next(c for c in data['commands'] if c['command'].startswith('aipe-pcb build'))
        self.assertEqual(build['default_time_budget_s'], contract.DEFAULT_TIME_BUDGET_S)
        self.assertNotIn('work-budget', json.dumps(data))  # not offered while it does not exist
        for name, path in data['schemas'].items():
            self.assertEqual(json.loads((ROOT / path).read_text(encoding='utf-8'))['properties']['schema']['const'], name)
        self.assertTrue(all(c['needs']['checkout'] for c in data['commands'] if c['command'].startswith('python -m')))

    def test_every_module_named_by_describe_exists(self):
        for command in cli.describe()['commands']:
            match = re.match(r'python -m (automation[\w.]*)', command['command'])
            if match:
                self.assertTrue((ROOT / (match.group(1).replace('.', '/') + '.py')).is_file(), match.group(1))

    def test_doctor_reports_and_gates_only_on_request(self):
        done = run_cli('doctor')
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual(report['checkout'], str(ROOT))
        self.assertEqual(report['can_generate_boards'], bool(report['kicad']['is_version_10'] and report['kicad'].get('pcbnew') and report['kicad'].get('numpy')
                                                             and all(report['host_packages'].values())))
        self.assertEqual(report['outcome'], 'ready' if report['can_generate_boards'] else 'not_executed')
        self.assertTrue(report['reason'])
        self.assertEqual(report['can_generate_boards'], report['missing_for_board_generation'] == [])
        strict = run_cli('doctor', '--require-kicad')
        self.assertEqual(strict.returncode, 0 if report["can_generate_boards"] else 3)

    def test_new_project_writes_a_valid_requirement_set_and_refuses_a_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = run_cli('new-project', '--project-dir', str(Path(tmp) / 'p'))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertEqual(len(list((Path(tmp) / 'p/requirements').glob('*.yaml'))), 10)
            rq.Requirements(Path(tmp) / 'p/requirements')
            bad = Path(tmp) / 'request.json'
            bad.write_text(json.dumps(dict(schema='aipe.pcb-agent/board-request/1', source=dict(kind='test'), switches=dict(primary=dict(
                mpn='X', maker='Y', package='power module', vds_rating_V=1200, dc_bus_V=800)))), encoding='utf-8')
            refused = run_cli('new-project', '--project-dir', str(Path(tmp) / 'q'), '--request', str(bad))
        self.assertEqual(refused.returncode, 2)
        self.assertEqual(json.loads(refused.stdout)['outcome'], 'refused')


class ManifestTests(unittest.TestCase):
    def test_quickstart_names_this_version_and_real_commands(self):
        try:
            import yaml
        except ImportError:
            self.skipTest('PyYAML unavailable')
        manifest = yaml.safe_load((ROOT / 'aipe.yaml').read_text(encoding='utf-8'))
        version = re.search(r'^version = "([^"]+)"', (ROOT / 'pyproject.toml').read_text(encoding='utf-8'), re.M).group(1)
        quick = manifest['quickstart']
        self.assertIn(f'AIPE-PCB-Agent@v{version}"', quick['install'])
        self.assertIn(f'/blob/v{version}/', quick['entry_points'][0]['url'])
        self.assertEqual((quick['self_test'], quick['first_command']), ('aipe-pcb self-test', 'aipe-pcb describe'))
        self.assertIn(f'## {version} ', (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8'))
        for task in manifest['tasks']:
            self.assertIn(task['capability'], manifest['capabilities'])
            self.assertTrue(8 <= len(task['task']) <= 160 and '|' not in task['task'] and '\n' not in task['task'])


if __name__ == '__main__':
    unittest.main()
