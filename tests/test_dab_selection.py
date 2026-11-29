"""Device selection applied to the DAB-V1 requirement set (automation/dab_v1/selection.py); host-side, no KiCad."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from automation.dab_v1 import model, requirements as rq, selection

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'examples/dab-10kw/requirements'
ENVELOPE = dict(task_id='semiconductor-screening', source_state_id='state-1', source_state_sha256='ab' * 32, outputs=dict(
    dataset_sha256='cd' * 32, primary_rth_jc_K_per_W=0.634779, secondary_rth_jc_K_per_W=0.45758,
    primary_selected=dict(part_number='C4MS047120K', manufacturer='Wolfspeed', package='TO-247-4', canonical_id='wolfspeed_c4ms047120k', id_rating_A=37.0),
    secondary_selected=dict(part_number='C3M0025065K', manufacturer='Wolfspeed', package='TO-247-4', canonical_id='wolfspeed_c3m0025065k', id_rating_A=70.0)))


class SelectionTests(unittest.TestCase):
    def test_workflows_envelope_becomes_a_selection(self):
        sel = selection.from_workflows(ENVELOPE)
        self.assertEqual(sel['schema'], 1)
        self.assertEqual(sel['switches']['primary']['mpn'], 'C4MS047120K')
        self.assertEqual(sel['switches']['secondary']['rth_jc_K_per_W'], 0.45758)
        self.assertEqual(sel['source']['state_sha256'], 'ab' * 32)

    def test_selected_devices_reach_the_board_model_and_nothing_else_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = selection.prepare_project(Path(tmp), selection.from_workflows(ENVELOPE), TEMPLATE)
            chosen, baseline = rq.Requirements(target), rq.Requirements(TEMPLATE)
        self.assertIsNone(baseline.selection)
        self.assertEqual(chosen.selection['switches']['primary']['replaced'], baseline.components['switches']['primary']['mpn'])
        for board, mpn in (('primary-power', 'C4MS047120K'), ('secondary-power', 'C3M0025065K')):
            with self.subTest(board=board):
                new, old = model.build(chosen, board).parts, model.build(baseline, board).parts
                fets = [p for p in new if p['kind'] == 'Q']
                self.assertEqual(len(fets), 4)
                self.assertEqual({p['mpn'] for p in fets}, {mpn})
                self.assertEqual({p['value'] for p in fets}, {mpn})
                # same parts, same footprints, same nets: the selection changes which device is fitted, not the copper
                self.assertEqual([(p['ref'], p['footprint'], p['nets']) for p in new], [(p['ref'], p['footprint'], p['nets']) for p in old])
        self.assertEqual(model.build(chosen, 'control').parts, model.build(baseline, 'control').parts)

    def test_package_spellings_are_normalised(self):
        for text in ('TO-247-4', 'to247-4', 'TO-247-4L', 'TO247 4 lead'):
            self.assertEqual(selection.normalise_package(text), 'TO-247-4')

    def test_a_module_or_another_package_is_refused_with_the_reason(self):
        components = rq.Requirements(TEMPLATE).components
        for package in ('WolfPACK FM (62.8 x 33.8 mm, press-fit, NTC, optional pre-applied TIM)', 'TO-247-3', 'TO-263-7'):
            with self.subTest(package=package), self.assertRaises(selection.SelectionError) as caught:
                selection.apply(components, dict(schema=1, switches=dict(primary=dict(mpn='X', maker='Y', package=package))))
            self.assertIn('different floorplan', str(caught.exception))
        self.assertEqual(components['switches']['primary']['mpn'], 'C3M0075120K')  # a refused selection changes nothing

    def test_malformed_selections_are_refused(self):
        components = rq.Requirements(TEMPLATE).components
        for bad in ({}, dict(schema=1), dict(schema=1, switches={}), dict(schema=1, switches=dict(tertiary={})),
                    dict(schema=1, switches=dict(primary=dict(mpn='X', package='TO-247-4')))):
            with self.subTest(bad=bad), self.assertRaises(selection.SelectionError):
                selection.apply(components, bad)

    def test_project_directory_override_moves_inputs_and_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            envelope = Path(tmp) / 'envelope.json'
            envelope.write_text(json.dumps(ENVELOPE), encoding='utf-8')
            project = Path(tmp) / 'project'
            done = subprocess.run([sys.executable, '-m', 'automation.dab_v1.selection', '--from-workflows', str(envelope), '--project-dir', str(project)],
                                  cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            probe = ('from automation.dab_v1 import requirements as rq; r = rq.load(); '
                     'print(rq.EXAMPLE); print(rq.VERIFICATION); print(r.components["switches"]["primary"]["mpn"]); print(sorted(rq.requirement_files()))')
            out = subprocess.run([sys.executable, '-c', probe], cwd=ROOT, capture_output=True, text=True,
                                 env={**os.environ, rq.PROJECT_DIR_ENV: str(project)})
            self.assertEqual(out.returncode, 0, out.stderr)
            lines = out.stdout.splitlines()
            self.assertEqual(Path(lines[0]), project.resolve())
            self.assertEqual(Path(lines[1]), project.resolve() / 'verification')
            self.assertEqual(lines[2], 'C4MS047120K')
            self.assertIn('selection', lines[3])

    def test_cli_refuses_a_module_selection(self):
        envelope = json.loads(json.dumps(ENVELOPE))
        envelope['outputs']['primary_selected']['package'] = 'WolfPACK FM'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'envelope.json'
            path.write_text(json.dumps(envelope), encoding='utf-8')
            done = subprocess.run([sys.executable, '-m', 'automation.dab_v1.selection', '--from-workflows', str(path), '--project-dir', str(Path(tmp) / 'p')],
                                  cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn('selection refused', done.stdout)


if __name__ == '__main__':
    unittest.main()
