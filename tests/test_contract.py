"""build / verify / summary (automation/dab_v1/contract.py): outcomes, exit codes, summaries, resume records. No KiCad:
the records a real build writes are fabricated here; the end-to-end run is a CI job on a runner with KiCad."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'tests/fixtures/workflows-run'
TOOLS = dict(aipe_pcb_agent='test', kicad='10.0.8', python='3.12.3', pcbnew='10.0.8', numpy='1.26.4', host_python='3.x')


def cli(*args, env=None):
    return subprocess.run([sys.executable, '-m', 'automation.cli', *args], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONPATH': str(ROOT), **(env or {})})


def in_project(project: Path, code: str):
    """Run ``code`` in a fresh interpreter whose generators are bound to ``project``; returns the parsed last line."""
    done = subprocess.run([sys.executable, '-c', textwrap.dedent(code)], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, 'PYTHONPATH': str(ROOT), 'AIPE_DAB_PROJECT_DIR': str(project)})
    if done.returncode:
        raise AssertionError(done.stdout + done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


FABRICATE = '''
import json, sys
from pathlib import Path
from automation.dab_v1 import contract, requirements as rq
TOOLS = %(tools)r
def fabricate(board, erc=(0, 0), drc_by_type=None, unconnected=0, parity=0, netlist=True, export='passed', stopped_by='completed'):
    """The files and records of a finished build, as verify writes them."""
    req = rq.load(); name = req.board(board)['name']; d = rq.EXAMPLE / board
    d.mkdir(parents=True, exist_ok=True)
    for suffix in ('kicad_sch', 'kicad_pcb', 'kicad_pro', 'kicad_dru'):
        (d / f'{name}.{suffix}').write_text(f'({suffix} {board})', encoding='utf-8')
    for folder in (rq.DESIGN, rq.EXAMPLE / 'pcb', rq.VERIFICATION / 'erc' / 'stamp', rq.VERIFICATION / 'drc' / 'stamp', rq.MANUFACTURING / board):
        folder.mkdir(parents=True, exist_ok=True)
    (rq.DESIGN / f'circuit_{board}.json').write_text(json.dumps([
        dict(ref='Q1', nets={'1': 'A', '2': 'B'}), dict(ref='Q2', nets={'1': 'A', '2': 'B'}), dict(ref='R1', nets={'1': 'A', '2': ''}),
        dict(ref='X1', nets={'1': 'A'}, on_board=False)]), encoding='utf-8')
    (rq.EXAMPLE / 'pcb' / f'floorplan_{board}.json').write_text('{}', encoding='utf-8')
    (rq.EXAMPLE / 'pcb' / f'routing_report_{board}.json').write_text('{}', encoding='utf-8')
    for kind in ('erc', 'drc'):
        (rq.VERIFICATION / kind / 'stamp' / f'{kind}.json').write_text('{}', encoding='utf-8')
    (rq.MANUFACTURING / board / 'export-manifest.json').write_text('{}', encoding='utf-8')
    by_type = dict(drc_by_type or {})
    if unconnected:
        by_type['unconnected_items:unconnected_items:error'] = unconnected
    records = dict(
        erc=dict(exit_code=0, status='passed', finding_count=sum(erc), by_severity={k: v for k, v in (('error', erc[0]), ('warning', erc[1])) if v},
                 by_type={}, report='verification/erc/stamp/erc.json', latest=None, report_sha256='0' * 64),
        drc=dict(exit_code=5 if by_type else 0, finding_counts=dict(violations=sum(v for k, v in by_type.items() if k.startswith('violations')),
                                                                unconnected_items=unconnected, schematic_parity=parity),
                 by_type=by_type, report='verification/drc/stamp/drc.json', latest=None, report_sha256='1' * 64,
                 unconnected_nets={'A': unconnected} if unconnected else {}),
        netlist=dict(passed=netlist, schematic_mismatches=0 if netlist else 3, board_mismatches=0),
        export=dict(status=export, artifacts=36, manifest=f'manufacturing/{board}/export-manifest.json', manifest_sha256='2' * 64),
        routing=dict(tracks=10, vias=2, zones=1, unresolved=unconnected, expansions=12345, stopped_by=stopped_by, time_budget_s=2700.0))
    (rq.VERIFICATION / f'summary_{board}.json').write_text(json.dumps(records), encoding='utf-8')
def log(board, stages=contract.STAGES, crash=None):
    entries = []
    for stage in stages:
        if stage == crash:
            entries.append(dict(stage=stage, ok=False, finished=False, crashed=True, seconds=1.0, result=dict(error='RuntimeError: boom')))
            break
        entries.append(dict(stage=stage, ok=True, finished=True, seconds=2.0, result={}))
    return dict(board=board, stages=entries, stages_requested=list(stages), started_utc='t0', finished_utc='t1')
''' % dict(tools=TOOLS)


class Project:
    """A project directory with the board request of the recorded run, shared by the tests of one class."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.project = Path(cls.tmp.name) / 'project'
        done = cli('new-project', '--project-dir', str(cls.project), '--from-workflows', str(RUN))
        assert done.returncode == 0, done.stdout + done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class Outcomes(Project, unittest.TestCase):
    def summary(self, call: str, board='primary-power'):
        return in_project(self.project, FABRICATE + f'''
fabricate({board!r}, {call})
print(json.dumps(contract.board_summary({board!r}, log({board!r}), TOOLS)))
''' if not call.startswith('RAW:') else FABRICATE + call[4:])

    def test_a_clean_board_is_the_only_pass(self):
        s = self.summary('')
        self.assertEqual((s['outcome'], s['outcome_exit_code'], s['not_clean_reasons']), ('generated_clean', 0, []))
        self.assertEqual(s['schema'], 'aipe.pcb-agent/board-summary/1')
        self.assertEqual(s['stages_completed'], ['schematic', 'floorplan', 'copper', 'route', 'verify'])
        self.assertEqual(s['routing']['connections_total'], 3)  # net A: three pads on the board, net B: two
        self.assertEqual((s['routing']['expansions'], s['routing']['stopped_by']), (12345, 'completed'))
        self.assertIs(s['routing']['counts_depend_on_machine_speed'], False)
        self.assertEqual(s['routing']['budget'], {'time_budget_s': 2700.0, 'work_budget_expansions': None})
        self.assertEqual(s['tools'], TOOLS)
        self.assertEqual(s['wall_time_s']['total'], 10.0)
        self.assertEqual(set(s['timestamps']), {'started_utc', 'finished_utc'})
        paths = [f['path'] for f in s['files']]
        for expected in ('primary-power/dab-primary.kicad_sch', 'primary-power/dab-primary.kicad_pcb', 'primary-power/dab-primary.kicad_pro',
                         'primary-power/dab-primary.kicad_dru', 'verification/erc/stamp/erc.json', 'verification/drc/stamp/drc.json',
                         'manufacturing/primary-power/export-manifest.json'):
            self.assertIn(expected, paths)

    def test_the_request_and_the_device_are_echoed_per_board(self):
        s = self.summary('')
        self.assertIs(s['selection_applied'], True)
        self.assertEqual((s['bridge_devices']['mpn'], s['bridge_devices']['from'], s['bridge_devices']['replaced']), ('C4MS047120K', 'board request', 'C3M0075120K'))
        self.assertIs(s['bridge_devices']['derating_margin_checked'], False)
        self.assertEqual(s['request']['path'], 'requirements/board-request.json')
        self.assertIn('switches.primary.vds_rating_V', s['request']['fields_used'])
        self.assertIn('switches.secondary.mpn', s['request']['fields_ignored'])  # the other board's side is not this board's input
        self.assertIn('informative.simulated_dc_bus_V', s['request']['fields_ignored'])
        self.assertNotIn('board-request', s['rule_set']['requirement_sha256'])
        self.assertEqual(len(s['rule_set']['requirement_sha256']), 10)
        written = json.loads(cli('new-project', '--project-dir', str(self.project), '--from-workflows', str(RUN)).stdout)
        self.assertEqual(written['rule_set'], {k: s['rule_set'][k] for k in ('id', 'requirement_sha256')})  # known before any build
        self.assertEqual(written['request']['sha256'], s['request']['sha256'])
        self.assertTrue(s['not_driven_by_the_run'])
        control = self.summary('', board='control')
        self.assertIs(control['selection_applied'], False)
        self.assertIsNone(control['bridge_devices'])
        self.assertEqual(control['request']['fields_used'], [])

    def test_any_finding_of_any_severity_keeps_a_board_out_of_clean(self):
        cases = {"unconnected=26": ['open_connections'], "erc=(1, 0)": ['erc_errors'], "erc=(0, 2)": ['erc_warnings'],
                 "drc_by_type={'violations:clearance:error': 1}": ['drc_errors'],
                 "drc_by_type={'violations:track_dangling:warning': 18}": ['drc_warnings'],
                 "parity=1, drc_by_type={'schematic_parity:net_conflict:error': 1}": ['schematic_parity'],
                 "unconnected=26, drc_by_type={'violations:track_dangling:warning': 18}, stopped_by='wall_time_limit'": ['open_connections', 'drc_warnings']}
        for call, reasons in cases.items():
            with self.subTest(call=call):
                s = self.summary(call)
                self.assertEqual((s['outcome'], s['outcome_exit_code'], s['not_clean_reasons']), ('generated_not_clean', 4, reasons))
        self.assertEqual(s['routing']['connections_open'], 26)
        self.assertEqual(s['routing']['stopped_by'], 'wall_time_limit')
        self.assertIs(s['routing']['counts_depend_on_machine_speed'], True)
        self.assertIn('depend on the speed of the machine', s['reason'])
        self.assertIn('26 connections are not routed', s['reason'])
        self.assertEqual(s['drc']['by_type'], {'track_dangling': 18})

    def test_inconsistent_records_are_failed_not_unclean(self):
        for call in ('netlist=False', "export='failed: boom'"):
            with self.subTest(call=call):
                s = self.summary(call)
                self.assertEqual((s['outcome'], s['outcome_exit_code'], s['failed_stage']), ('failed', 1, 'verify'))

    def test_a_crashed_stage_is_failed_and_gives_no_counts_for_what_did_not_run(self):
        s = self.summary('''RAW:
fabricate('primary-power')
(rq.VERIFICATION / 'summary_primary-power.json').unlink()
print(json.dumps(contract.board_summary('primary-power', log('primary-power', crash='route'), TOOLS)))
''')
        self.assertEqual((s['outcome'], s['outcome_exit_code'], s['failed_stage']), ('failed', 1, 'route'))
        self.assertEqual(s['stages_completed'], ['schematic', 'floorplan', 'copper'])
        self.assertEqual(s['drc'], {'executed': False})
        self.assertNotIn('routing', s)
        self.assertIn('boom', s['reason'])

    def test_a_short_build_is_partial_with_the_erc_result_and_nothing_else(self):
        s = self.summary('''RAW:
fabricate('primary-power')
(rq.VERIFICATION / 'summary_primary-power.json').unlink()
l = log('primary-power', stages=('schematic', 'floorplan'))
l['stages'][0]['result'] = dict(erc=dict(status='passed', by_severity={'warning': 2}, by_type={'x:warning': 2}, report='verification/erc/stamp/erc.json', report_sha256='0' * 64))
print(json.dumps(contract.board_summary('primary-power', l, TOOLS)))
''')
        self.assertEqual((s['outcome'], s['outcome_exit_code'], s['not_clean_reasons']), ('partial', 5, []))
        self.assertEqual(s['stages_completed'], ['schematic', 'floorplan'])
        self.assertEqual((s['erc']['executed'], s['erc']['errors'], s['erc']['warnings']), (True, 0, 2))
        self.assertEqual((s['drc'], s['netlist_equality'], s['exports']), ({'executed': False}, {'executed': False}, {'executed': False}))
        self.assertNotIn('routing', s)
        self.assertIn('nothing was routed and no DRC was run', s['reason'])
        self.assertIs(s['selection_applied'], True)

    def test_the_set_summary_takes_the_worst_board_and_adds_the_totals(self):
        result = in_project(self.project, FABRICATE + '''
fabricate('primary-power', unconnected=26, drc_by_type={'violations:track_dangling:warning': 18})
fabricate('secondary-power')
fabricate('control', erc=(0, 1))
s = {b: contract.board_summary(b, log(b), TOOLS) for b in rq.BOARDS}
combined = contract.write_summaries(s)
payload, code = contract.call_result(list(rq.BOARDS), s)
one, one_code = contract.call_result(['secondary-power'], s)
stored, stored_code = contract.stored(rq.EXAMPLE, None)
print(json.dumps(dict(combined=combined, payload=payload, code=code, one=one['board'], one_code=one_code, stored=stored == combined,
                      files=sorted(p.name for p in rq.EXAMPLE.glob('summary*.json')))))
''')
        combined = result['combined']
        self.assertEqual((combined['schema'], combined['outcome'], result['code']), ('aipe.pcb-agent/set-summary/1', 'generated_not_clean', 4))
        self.assertEqual({b: v['outcome'] for b, v in combined['boards'].items()},
                         {'primary-power': 'generated_not_clean', 'secondary-power': 'generated_clean', 'control': 'generated_not_clean'})
        self.assertEqual(combined['totals']['open_connections'], 26)
        self.assertEqual((combined['totals']['drc_warnings'], combined['totals']['erc_warnings'], combined['totals']['erc_errors']), (18, 1, 0))
        self.assertEqual(combined['totals']['wall_time_s'], 30.0)
        self.assertEqual((result['one'], result['one_code']), ('secondary-power', 0))
        self.assertTrue(result['stored'])
        self.assertEqual(result['files'], ['summary.json', 'summary_control.json', 'summary_primary-power.json', 'summary_secondary-power.json'])
        self.assertEqual(result['payload']['boards']['primary-power']['summary'], 'summary_primary-power.json')
        done = cli('summary', '--project-dir', str(self.project), '--board', 'primary-power')
        self.assertEqual(done.returncode, 4)
        self.assertEqual(json.loads(done.stdout)['board'], 'primary-power')
        done = cli('summary', '--project-dir', str(self.project))
        self.assertEqual((done.returncode, json.loads(done.stdout)['schema']), (4, 'aipe.pcb-agent/set-summary/1'))


class PublishedSchemas(Project, unittest.TestCase):
    """The summaries the code writes satisfy the JSON Schemas shipped in the package."""

    def test_summaries_of_every_outcome_validate(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest('jsonschema not installed')
        folder = ROOT / 'automation/dab_v1/schema'
        board = json.loads((folder / 'board-summary-1.schema.json').read_text(encoding='utf-8'))
        combined = json.loads((folder / 'set-summary-1.schema.json').read_text(encoding='utf-8'))
        result = in_project(self.project, FABRICATE + """
fabricate('primary-power', unconnected=26, drc_by_type={'violations:track_dangling:warning': 18})
fabricate('secondary-power')
fabricate('control', netlist=False)
s = {b: contract.board_summary(b, log(b), TOOLS) for b in rq.BOARDS}
s['crashed'] = contract.board_summary('control', log('control', crash='floorplan'), TOOLS)
s['partial'] = contract.board_summary('primary-power', log('primary-power', stages=('schematic',)), TOOLS)
combined = contract.write_summaries({b: s[b] for b in rq.BOARDS})
payload, _ = contract.call_result(list(rq.BOARDS), s)
print(json.dumps(dict(boards=s, combined=combined, payload=payload)))
""")
        self.assertEqual({k: v['outcome'] for k, v in result['boards'].items()},
                         {'primary-power': 'generated_not_clean', 'secondary-power': 'generated_clean', 'control': 'failed', 'crashed': 'failed', 'partial': 'partial'})
        for name, summary in result['boards'].items():
            with self.subTest(summary=name):
                jsonschema.validate(summary, board)
        jsonschema.validate(result['combined'], combined)
        jsonschema.validate(result['payload'], combined)
        self.assertEqual(result['combined']['outcome'], 'failed')


class ResumeRecords(unittest.TestCase):
    def test_a_stage_is_reused_only_while_its_record_still_describes_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'p'
            self.assertEqual(cli('new-project', '--project-dir', str(project), '--from-workflows', str(RUN)).returncode, 0)
            result = in_project(project, FABRICATE + '''
board = 'primary-power'
fabricate(board)
req = rq.load(); name = req.board(board)['name']
budget = dict(time_budget_s=2700.0, work_budget_expansions=None)
out = {}
out['no records'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
pcb = rq.EXAMPLE / board / f'{name}.kicad_pcb'
for stage in contract.STAGES:          # each stage leaves its files as a real build does: route rewrites the board in place
    if stage == 'route':
        pcb.write_text('(routed)', encoding='utf-8')
    contract.write_record(rq, req, board, stage, TOOLS, budget)
out['all'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
out['other budget'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, dict(budget, time_budget_s=600.0))
out['other tools'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), dict(TOOLS, kicad='10.0.9'), budget)
pcb.write_text('(edited by hand after routing)', encoding='utf-8')
out['board edited'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
pcb.write_text('(routed)', encoding='utf-8')
out['restored'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
(rq.WORK / board / 'copper.json').unlink()
out['hole'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
out['from route after hole'] = contract.reusable_stages(rq, req, board, ['route', 'verify'], TOOLS, budget)
request = rq.REQUIREMENTS / 'board-request.json'
request.write_text(request.read_text(encoding='utf-8').replace('"run_id": "dab-10kw-linux"', '"run_id": "another-run"'), encoding='utf-8')
out['other request'] = contract.reusable_stages(rq, req, board, list(contract.STAGES), TOOLS, budget)
print(json.dumps(out))
''')
        everything = ['schematic', 'floorplan', 'copper', 'route', 'verify']
        self.assertEqual(result['no records'], [])
        self.assertEqual(result['all'], everything)
        self.assertEqual(result['other budget'], ['schematic', 'floorplan', 'copper'])  # the budget is an input of routing only
        self.assertEqual(result['other tools'], [])
        self.assertEqual(result['board edited'], ['schematic'])  # a board no recorded stage left behind: placement runs again
        self.assertEqual(result['restored'], everything)
        self.assertEqual(result['hole'], ['schematic', 'floorplan'])
        self.assertEqual(result['from route after hole'], [])
        self.assertEqual(result['other request'], [])


class Calls(unittest.TestCase):
    """What is decided before any board is touched. KiCad is hidden from these calls, so they behave the same everywhere."""
    NO_KICAD = {'AIPE_KICAD_CLI': '/nonexistent/kicad-cli', 'PATH': '/nonexistent'}

    def one_json(self, done):
        payload = json.loads(done.stdout)
        self.assertIn('outcome', payload); self.assertIn('reason', payload)
        return payload

    def test_without_kicad_build_and_verify_are_not_executed_and_touch_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'p'
            self.assertEqual(cli('new-project', '--project-dir', str(project)).returncode, 0)
            before = sorted(str(p.relative_to(project)) for p in project.rglob('*'))
            for command in (('build', '--board', 'all'), ('build', '--board', 'control', '--stages', 'schematic,floorplan'), ('verify', '--board', 'control')):
                with self.subTest(command=command):
                    done = cli(command[0], '--project-dir', str(project), *command[1:], env=self.NO_KICAD)
                    payload = self.one_json(done)
                    self.assertEqual((done.returncode, payload['outcome']), (3, 'not_executed'), done.stderr)
                    self.assertTrue(payload['missing_for_board_generation'])
                    self.assertEqual(sorted(str(p.relative_to(project)) for p in project.rglob('*')), before)
            doctor = cli('doctor', '--require-kicad', env=self.NO_KICAD)
            self.assertEqual(doctor.returncode, 3)
            report = json.loads(doctor.stdout)
            self.assertEqual(report['missing_for_board_generation'], payload['missing_for_board_generation'])  # one detection for both
            self.assertEqual(set(report['tools']), {'aipe_pcb_agent', 'kicad', 'python', 'pcbnew', 'numpy', 'host_python', 'host_numpy', 'host_shapely'})
            self.assertEqual((report['outcome'], bool(report['reason'])), ('not_executed', True))
            self.assertEqual(json.loads(cli('doctor', env=self.NO_KICAD).stdout)['outcome'], 'not_executed')  # exit 0 without the flag, same answer

    def test_a_missing_host_package_is_found_before_the_build_not_inside_it(self):
        # 0.4.0 listed Shapely as an extra: doctor said a board could be built and the build then failed at the copper stage.
        # A stand-in kicad-cli makes KiCad itself "present", so the only thing missing is the package of this interpreter.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake = tmp / 'bin'
            fake.mkdir()
            (fake / 'kicad-cli').write_text('#!/bin/sh\necho 10.0.9\n', encoding='utf-8')
            (fake / 'kicad-cli').chmod(0o755)
            (fake / 'python3').write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding='utf-8')
            (fake / 'python3').chmod(0o755)
            stubs = tmp / 'stubs'
            stubs.mkdir()
            (stubs / 'pcbnew.py').write_text('def Version():\n    return "10.0.9"\n', encoding='utf-8')
            broken = tmp / 'broken'
            broken.mkdir()
            (broken / 'shapely.py').write_text('raise ImportError("shapely is not installed (test stand-in)")\n', encoding='utf-8')
            base = {'AIPE_KICAD_CLI': str(fake / 'kicad-cli')}
            ready = subprocess.run([sys.executable, '-m', 'automation.cli', 'doctor', '--require-kicad'], cwd=ROOT, capture_output=True, text=True,
                                   env={**os.environ, **base, 'PYTHONPATH': os.pathsep.join([str(ROOT), str(stubs)])})
            self.assertEqual((ready.returncode, json.loads(ready.stdout)['outcome']), (0, 'ready'), ready.stdout + ready.stderr)
            env = {**os.environ, **base, 'PYTHONPATH': os.pathsep.join([str(broken), str(ROOT), str(stubs)])}
            project = tmp / 'p'
            self.assertEqual(subprocess.run([sys.executable, '-m', 'automation.cli', 'new-project', '--project-dir', str(project)], cwd=ROOT,
                                            capture_output=True, text=True, env=env).returncode, 0)
            doctor = subprocess.run([sys.executable, '-m', 'automation.cli', 'doctor', '--require-kicad'], cwd=ROOT, capture_output=True, text=True, env=env)
            report = json.loads(doctor.stdout)
            self.assertEqual((doctor.returncode, report['outcome'], report['can_generate_boards']), (3, 'not_executed', False))
            self.assertEqual(len(report['missing_for_board_generation']), 1)
            self.assertIn('shapely', report['missing_for_board_generation'][0])
            build = subprocess.run([sys.executable, '-m', 'automation.cli', 'build', '--project-dir', str(project), '--board', 'all'], cwd=ROOT,
                                   capture_output=True, text=True, env=env)
            payload = json.loads(build.stdout)
            self.assertEqual((build.returncode, payload['outcome']), (3, 'not_executed'), build.stderr)
            self.assertEqual(payload['missing_for_board_generation'], report['missing_for_board_generation'])
            self.assertEqual(sorted(p.name for p in project.iterdir()), ['requirements'])  # no board was touched

    def test_refusals_exit_2_before_anything_is_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / 'absent'
            done = cli('build', '--project-dir', str(project), '--board', 'all', env=self.NO_KICAD)
            self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'))
            self.assertIn('new-project', self.one_json(done)['reason'])
            self.assertFalse(project.exists())
            self.assertEqual(cli('new-project', '--project-dir', str(project)).returncode, 0)
            for extra in (('--stages', 'route,schematic'), ('--stages', 'solder'), ('--work-budget', '1000'), ('--time-budget', '0')):
                with self.subTest(extra=extra):
                    done = cli('build', '--project-dir', str(project), '--board', 'control', *extra, env=self.NO_KICAD)
                    self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'), done.stdout)
            (project / 'requirements/selection.json').write_text('{"schema": 1}', encoding='utf-8')
            done = cli('build', '--project-dir', str(project), '--board', 'control', env=self.NO_KICAD)
            self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'))
            self.assertIn('Use this instead', self.one_json(done)['reason'])
            done = cli('summary', '--project-dir', str(project))
            self.assertEqual((done.returncode, self.one_json(done)['outcome']), (2, 'refused'))
            self.assertEqual(sorted(p.name for p in project.iterdir()), ['requirements'])


if __name__ == '__main__':
    unittest.main()
