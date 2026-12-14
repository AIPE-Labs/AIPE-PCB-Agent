"""The board request applied to the DAB-V1 requirement set (automation/dab_v1/board_request.py); host-side, no KiCad."""
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from automation.dab_v1 import board_request as br, model, requirements as rq

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'examples/dab-10kw/requirements'
RUN = ROOT / 'tests/fixtures/workflows-run'
REQUEST = {
    'schema': br.SCHEMA_ID,
    'source': {'kind': 'manual'},
    'switches': {
        'primary': {'mpn': 'C4MS047120K', 'maker': 'Wolfspeed', 'package': 'TO-247-4', 'integration': 'discrete',
                    'vds_rating_V': 1200, 'id_rating_A': 37.0, 'dc_bus_V': 800, 'device_id': 'wolfspeed_c4ms047120k'},
        'secondary': {'mpn': 'C3M0025065K', 'maker': 'Wolfspeed', 'package': 'TO-247-4', 'integration': 'discrete',
                      'vds_rating_V': 650.0, 'id_rating_A': 70.0, 'dc_bus_V': 400, 'device_id': 'wolfspeed_c3m0025065k'}},
    'informative': {'simulated_dc_bus_V': {'primary': 799.394, 'secondary': 392.08}, 'currents': {'primary_rms_A': 14.2}},
}


def constraints():
    return rq.load_yaml(TEMPLATE / 'design_constraints.yaml')


def changed(**edits):
    """REQUEST with dotted-path edits, e.g. changed(**{'switches.primary.vds_rating_V': 650}); None deletes the key."""
    request = copy.deepcopy(REQUEST)
    for path, value in edits.items():
        node, keys = request, path.split('.')
        for key in keys[:-1]:
            node = node[key]
        if value is None:
            node.pop(keys[-1], None)
        else:
            node[keys[-1]] = value
    return request


def cli(*args, cwd=ROOT):
    return subprocess.run([sys.executable, '-m', 'automation.cli', *args], cwd=cwd, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONPATH': str(ROOT)})


class RequestChecks(unittest.TestCase):
    def test_the_bus_voltages_come_from_the_requirement_files(self):
        self.assertEqual(br.bus_voltages(constraints()), {'primary': ('primary-power', 800), 'secondary': ('secondary-power', 400)})

    def test_a_complete_request_is_accepted_and_changes_nothing_when_checked(self):
        before = copy.deepcopy(REQUEST)
        checked = br.check(REQUEST, constraints())
        self.assertEqual(REQUEST, before)
        self.assertEqual(checked['secondary'], dict(board='secondary-power', package='TO-247-4', requirement_bus_V=400))

    def test_a_rating_below_the_bus_is_refused_with_both_numbers(self):
        # the case the check exists for: a 650 V device asked for on the 800 V primary bridge
        with self.assertRaises(br.RequestError) as caught:
            br.check(changed(**{'switches.primary.vds_rating_V': 650}), constraints())
        self.assertIn('650', str(caught.exception)); self.assertIn('800', str(caught.exception))
        with self.assertRaises(br.RequestError):
            br.check(changed(**{'switches.secondary.vds_rating_V': 399.9}), constraints())

    def test_a_rating_equal_to_the_bus_is_accepted_without_a_margin(self):
        # plain comparison, no tolerance and no derating margin: equal is not below
        br.check(changed(**{'switches.primary.vds_rating_V': 800, 'switches.secondary.vds_rating_V': 400.0}), constraints())

    def test_a_run_bus_above_the_requirement_bus_is_refused_and_a_lower_one_is_accepted(self):
        with self.assertRaises(br.RequestError) as caught:
            br.check(changed(**{'switches.primary.dc_bus_V': 800.5}), constraints())
        self.assertIn('800.5', str(caught.exception))
        with self.assertRaises(br.RequestError):
            br.check(changed(**{'switches.secondary.dc_bus_V': 450}), constraints())  # 450 V is the envelope, 400 V the bus of the file
        br.check(changed(**{'switches.primary.dc_bus_V': 700, 'switches.secondary.dc_bus_V': 350}), constraints())

    def test_integers_and_floats_are_the_same_number(self):
        a = br.apply(rq.Requirements(TEMPLATE).components, changed(**{'switches.secondary.vds_rating_V': 650}), constraints())
        b = br.apply(rq.Requirements(TEMPLATE).components, changed(**{'switches.secondary.vds_rating_V': 650.0}), constraints())
        self.assertEqual(a, b)

    def test_package_spellings_are_normalised(self):
        for text in ('TO-247-4', 'to247-4', 'TO-247-4L', 'TO247 4 lead'):
            self.assertEqual(br.normalise_package(text), 'TO-247-4')
            br.check(changed(**{'switches.primary.package': text}), constraints())

    def test_a_module_or_another_package_is_refused_with_the_reason(self):
        components = rq.Requirements(TEMPLATE).components
        for edits in ({'switches.primary.package': 'WolfPACK FM (62.8 x 33.8 mm, press-fit, NTC, optional pre-applied TIM)'},
                      {'switches.primary.package': 'TO-247-3'}, {'switches.secondary.package': 'TO-263-7'},
                      {'switches.primary.integration': 'module'}):
            with self.subTest(edits=edits), self.assertRaises(br.RequestError) as caught:
                br.apply(components, changed(**edits), constraints())
            self.assertIn('different floorplan', str(caught.exception))
        self.assertEqual(components['switches']['primary']['mpn'], 'C3M0075120K')  # a refused request changes nothing

    def test_malformed_requests_are_refused(self):
        bad = [[], {}, changed(schema='aipe.pcb-agent/board-request/2'), changed(source=None), changed(**{'source.kind': ''}),
               changed(switches={}), changed(switches={'tertiary': REQUEST['switches']['primary']}),
               changed(**{'switches.primary.mpn': None}), changed(**{'switches.primary.maker': ''}),
               changed(**{'switches.primary.vds_rating_V': None}), changed(**{'switches.primary.dc_bus_V': None}),
               changed(**{'switches.primary.vds_rating_V': '1200'}), changed(**{'switches.primary.dc_bus_V': True}),
               changed(**{'switches.primary.vds_rating_V': 0}), changed(**{'switches.primary.id_rating_A': 'many'}),
               changed(informative=[])]
        for request in bad:
            with self.subTest(request=json.dumps(request)[:120]), self.assertRaises(br.RequestError):
                br.check(request, constraints())

    def test_the_removed_selection_format_is_refused_with_what_to_use_instead(self):
        with self.assertRaises(br.RequestError) as caught:
            br.check(dict(schema=1, switches=dict(primary=dict(mpn='X', maker='Y', package='TO-247-4'))), constraints())
        self.assertIn('Use this instead', str(caught.exception))
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(TEMPLATE, Path(tmp) / 'requirements', ignore=shutil.ignore_patterns('*.json', '*.md'))
            (Path(tmp) / 'requirements/selection.json').write_text('{"schema": 1}', encoding='utf-8')
            with self.assertRaises(br.RequestError) as caught:
                rq.Requirements(Path(tmp) / 'requirements')
            self.assertIn('--request', str(caught.exception))

    def test_used_and_ignored_fields_are_listed(self):
        used, ignored = br.fields(changed(note='hello', **{'switches.primary.rds_on_mOhm': 47}))
        self.assertIn('switches.primary.vds_rating_V', used); self.assertIn('switches.secondary.dc_bus_V', used); self.assertIn('source.kind', used)
        self.assertEqual(ignored, ['switches.primary.rds_on_mOhm', 'informative.currents', 'informative.simulated_dc_bus_V', 'note'])

    def test_the_published_schema_states_the_same_required_fields(self):
        schema = json.loads(br.SCHEMA_FILE.read_text(encoding='utf-8'))
        self.assertEqual(schema['properties']['schema']['const'], br.SCHEMA_ID)
        self.assertEqual(tuple(schema['$defs']['switch']['required']), br.REQUIRED)
        self.assertEqual(set(schema['properties']['switches']['properties']), set(br.SIDES))
        self.assertEqual(set(schema['properties']['source']['properties']), set(br.SOURCE_KEYS))
        try:
            import jsonschema
        except ImportError:
            return
        jsonschema.validate(REQUEST, schema)
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(changed(**{'switches.primary.dc_bus_V': None}), schema)


class AppliedRequest(unittest.TestCase):
    def test_requested_devices_reach_the_board_model_and_nothing_else_moves(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = (json.dumps(REQUEST, indent=1) + '\n').encode('utf-8')
            done = br.prepare_project(Path(tmp), raw, TEMPLATE)
            self.assertEqual((done['requirements'] / br.FILE_NAME).read_bytes(), raw)  # stored unchanged
            self.assertEqual(done['request_sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(len(done['rule_set']), 10)
            chosen, baseline = rq.Requirements(done['requirements']), rq.Requirements(TEMPLATE)
        self.assertIsNone(baseline.selection)
        record = chosen.selection
        self.assertEqual(record['switches']['primary']['replaced'], baseline.components['switches']['primary']['mpn'])
        self.assertEqual(record['switches']['secondary']['requirement_bus_V'], 400)
        self.assertIs(record['switches']['primary']['derating_margin_checked'], False)
        self.assertEqual(record['sides_not_requested'], [])
        for board, mpn in (('primary-power', 'C4MS047120K'), ('secondary-power', 'C3M0025065K')):
            with self.subTest(board=board):
                new, old = model.build(chosen, board).parts, model.build(baseline, board).parts
                fets = [p for p in new if p['kind'] == 'Q']
                self.assertEqual(len(fets), 4)
                self.assertEqual({p['mpn'] for p in fets}, {mpn})
                self.assertEqual({p['value'] for p in fets}, {mpn})
                # same parts, same footprints, same nets: the request changes which device is fitted, not the copper
                self.assertEqual([(p['ref'], p['footprint'], p['nets']) for p in new], [(p['ref'], p['footprint'], p['nets']) for p in old])
        self.assertEqual(model.build(chosen, 'control').parts, model.build(baseline, 'control').parts)

    def test_a_side_that_is_absent_keeps_the_device_of_the_requirement_file(self):
        request = changed()
        del request['switches']['secondary']
        components = rq.Requirements(TEMPLATE).components
        kept = components['switches']['secondary']['mpn']
        record = br.apply(components, request, constraints())
        self.assertEqual(record['sides_not_requested'], ['secondary'])
        self.assertEqual(components['switches']['secondary']['mpn'], kept)
        self.assertEqual(components['switches']['primary']['mpn'], 'C4MS047120K')


class WorkflowsRun(unittest.TestCase):
    def test_a_run_directory_becomes_a_board_request_with_nominal_voltages(self):
        request = br.from_workflows_run(RUN)
        self.assertEqual(request['schema'], br.SCHEMA_ID)
        self.assertEqual(request['source']['kind'], 'aipe-workflows')
        self.assertEqual(request['source']['run_id'], 'dab-10kw-linux')
        self.assertEqual(request['source']['task_id'], 'semiconductor-screening')
        self.assertEqual(len(request['source']['dataset_sha256']), 64)
        primary, secondary = request['switches']['primary'], request['switches']['secondary']
        self.assertEqual((primary['mpn'], primary['vds_rating_V'], primary['dc_bus_V'], primary['device_id']), ('C4MS047120K', 1200.0, 800, 'wolfspeed_c4ms047120k'))
        self.assertEqual((secondary['mpn'], secondary['vds_rating_V'], secondary['dc_bus_V']), ('C3M0025065K', 650.0, 400))
        # the module that ranks first overall is never taken; the simulated bus is informative only
        self.assertNotIn('CBB021M12FM3', json.dumps(request))
        self.assertEqual(request['informative']['simulated_dc_bus_V'], {'primary': 799.394, 'secondary': 392.08})
        br.check(request, constraints())

    def run_copy(self, tmp):
        target = Path(tmp) / 'run'
        shutil.copytree(RUN, target)
        return target

    def test_a_missing_nominal_voltage_refuses_and_never_falls_back_to_the_simulated_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.run_copy(tmp)
            record = run / 'tasks/requirements/envelope.json'
            data = json.loads(record.read_text(encoding='utf-8'))
            del data['outputs']['requirements']['output_voltage_V']
            record.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(br.RequestError) as caught:
                br.from_workflows_run(run)
            self.assertIn('nominal bus voltage', str(caught.exception)); self.assertIn('--request', str(caught.exception))
            record.unlink()
            with self.assertRaises(br.RequestError) as caught:
                br.from_workflows_run(run)
            self.assertIn('nominal bus voltage', str(caught.exception))

    def test_an_envelope_file_instead_of_a_run_directory_says_what_to_use_instead(self):
        with self.assertRaises(br.RequestError) as caught:
            br.from_workflows_run(RUN / 'tasks/semiconductor-screening/envelope.json')
        self.assertIn('Use this instead', str(caught.exception))


class NewProjectCommand(unittest.TestCase):
    def one_json(self, done):
        payload = json.loads(done.stdout)  # stdout is exactly one JSON object
        self.assertIn('outcome', payload); self.assertIn('reason', payload)
        self.assertIn(payload['outcome'], done.stderr)  # the readable line is on stderr
        return payload

    def test_request_is_stored_unchanged_and_reported_with_its_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'my request.json'
            raw = json.dumps(REQUEST, indent=3).encode('utf-8')
            source.write_bytes(raw)
            project = Path(tmp) / 'project'
            done = cli('new-project', '--project-dir', str(project), '--request', str(source))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            payload = self.one_json(done)
            self.assertEqual(payload['outcome'], 'written')
            self.assertEqual((project / 'requirements' / br.FILE_NAME).read_bytes(), raw)
            self.assertEqual(payload['request']['sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(payload['selection_applied'], {'primary': True, 'secondary': True})
            self.assertEqual(payload['bridge_devices']['primary']['mpn'], 'C4MS047120K')
            self.assertIn('informative.currents', payload['request']['fields_ignored'])
            hashes = payload['rule_set']['requirement_sha256']  # the same keys and values as rule_set.requirement_sha256 of a summary
            self.assertEqual(hashes['components'], hashlib.sha256((project / 'requirements/components.yaml').read_bytes()).hexdigest())
            # the generators find the request through the project directory
            probe = ('from automation.dab_v1 import requirements as rq; r = rq.load(); '
                     'print(rq.EXAMPLE); print(r.components["switches"]["primary"]["mpn"]); print(sorted(rq.requirement_files()))')
            out = subprocess.run([sys.executable, '-c', probe], cwd=ROOT, capture_output=True, text=True, env={**os.environ, rq.PROJECT_DIR_ENV: str(project)})
            self.assertEqual(out.returncode, 0, out.stderr)
            lines = out.stdout.splitlines()
            self.assertEqual(Path(lines[0]), project.resolve())
            self.assertEqual(lines[1], 'C4MS047120K')
            self.assertIn('board-request', lines[2])

    def test_from_workflows_takes_the_run_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'project'
            done = cli('new-project', '--project-dir', str(project), '--from-workflows', str(RUN))
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            payload = self.one_json(done)
            stored = json.loads((project / 'requirements' / br.FILE_NAME).read_text(encoding='utf-8'))
            self.assertEqual(stored, br.from_workflows_run(RUN))
            self.assertEqual(payload['request']['sha256'], hashlib.sha256((project / 'requirements' / br.FILE_NAME).read_bytes()).hexdigest())
            self.assertEqual(payload['bridge_devices']['secondary']['dc_bus_V'], 400)

    def test_without_a_request_nothing_is_marked_as_driven_by_a_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = cli('new-project', '--project-dir', str(Path(tmp) / 'p'))
            payload = self.one_json(done)
            self.assertEqual(done.returncode, 0)
            self.assertIsNone(payload['request'])
            self.assertEqual(payload['selection_applied'], {'primary': False, 'secondary': False})
            self.assertFalse((Path(tmp) / 'p/requirements' / br.FILE_NAME).exists())

    def test_a_refusal_exits_2_and_writes_nothing(self):
        cases = {'rating below bus': changed(**{'switches.primary.vds_rating_V': 650}),
                 'bus above requirement': changed(**{'switches.secondary.dc_bus_V': 500}),
                 'module': changed(**{'switches.primary.package': 'WolfPACK FM', 'switches.primary.integration': 'module'}),
                 'malformed': {'schema': br.SCHEMA_ID}}
        for name, request in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / 'request.json'
                source.write_text(json.dumps(request), encoding='utf-8')
                project = Path(tmp) / 'project'
                done = cli('new-project', '--project-dir', str(project), '--request', str(source))
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                payload = self.one_json(done)
                self.assertEqual(payload['outcome'], 'refused')
                self.assertFalse(project.exists())  # no requirement directory, no board directory
        with tempfile.TemporaryDirectory() as tmp:
            done = cli('new-project', '--project-dir', str(Path(tmp) / 'p'), '--request', str(Path(tmp) / 'absent.json'))
            self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'))
            done = cli('new-project', '--project-dir', str(Path(tmp) / 'p'), '--from-workflows', str(RUN / 'run.json'))
            self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'))
            self.assertFalse((Path(tmp) / 'p').exists())

    def test_the_removed_option_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            done = cli('new-project', '--project-dir', str(Path(tmp) / 'p'), '--selection', 'x.json')
            self.assertEqual(done.returncode, 2)
            self.assertFalse((Path(tmp) / 'p').exists())


if __name__ == '__main__':
    unittest.main()
