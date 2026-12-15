"""Command line of AIPE-PCB-Agent: `aipe-pcb <command>`.

    aipe-pcb describe        what the package offers, as JSON: commands, what each needs, inputs, outputs, exit codes
    aipe-pcb doctor          what is installed here: Python, KiCad 10, optional packages, a repository checkout
    aipe-pcb self-test       checks of the pure-Python parts against stored values; needs no KiCad and no checkout
    aipe-pcb new-project     a requirement set for the DAB boards in a directory of your own

The three first commands work from an installed wheel in an empty directory.  The board generators are run as
modules (`python -m automation.dab_v1.pipeline ...`) from a clone of the repository with KiCad 10; `describe` lists
them with what each needs.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import sys
from pathlib import Path

DIST = 'aipe-pcb-agent'
DOCS = 'https://github.com/AIPE-Labs/AIPE-PCB-Agent/blob/v{version}/docs/agent-interface.md'


def version() -> str:
    try:
        from importlib.metadata import version as dist_version
        return dist_version(DIST)
    except Exception:  # running from a checkout that was never installed
        return 'unknown (not installed)'


def checkout_root() -> Path | None:
    """The repository checkout this code runs from, or None for an installed wheel."""
    root = Path(__file__).resolve().parents[1]
    return root if (root / 'aipe.yaml').is_file() and (root / 'examples/dab-10kw/requirements').is_dir() else None


def describe() -> dict:
    need = lambda checkout, kicad: dict(checkout=checkout, kicad=kicad)
    boards = ['primary-power', 'secondary-power', 'control']
    outcomes = {'0': 'generated_clean: every stage ran, no ERC or DRC finding of any severity, nothing open, netlists equal, exports complete',
                '1': 'failed: a stage crashed or timed out, or the records are inconsistent; "failed_stage" names the stage',
                '2': 'refused: the request, the requirement set or the options were refused before anything was generated',
                '3': 'not_executed: KiCad 10 with pcbnew and numpy in its Python was not found; nothing was generated',
                '4': 'generated_not_clean: every stage ran, but "not_clean_reasons" lists open_connections, erc_errors, erc_warnings, drc_errors, drc_warnings or schematic_parity',
                '5': 'partial: only some stages were asked for with --stages'}
    return dict(
        name=DIST, version=version(), import_name='automation',
        note='The wheel installs one top-level Python package named "automation". The name is generic: do not install it '
             'into an environment that holds another distribution providing a package of that name.',
        documentation=DOCS.format(version=version()),
        commands=[
            dict(command='aipe-pcb describe', purpose='this description as JSON', needs=need(False, False), exit_codes={'0': 'always'}),
            dict(command='aipe-pcb doctor [--require-kicad]', purpose='report whether a full board build can run here ("outcome": ready or not_executed, with "reason"): KiCad 10 with its '
                 'pcbnew and numpy, numpy and Shapely in this Python, and the "tools" block of a summary',
                 needs=need(False, False), exit_codes={'0': 'report written; read "can_generate_boards" and "missing_for_board_generation"',
                                                       '3': 'with --require-kicad when a build would be not_executed'}),
            dict(command='aipe-pcb self-test', purpose='check the pure-Python parts against stored values; states what a pass does not show',
                 needs=need(False, False), exit_codes={'0': 'every check passed', '1': 'a check failed'}),
            dict(command='aipe-pcb new-project --project-dir DIR [--request REQUEST.json | --from-workflows RUN_DIR]',
                 purpose='write the DAB requirement files into DIR/requirements, with the board request of a design run checked, applied and '
                         'stored; stdout is one JSON object with "outcome", "reason", the SHA-256 of the stored request and of every requirement file',
                 needs=need(False, False), outputs=['DIR/requirements/*.yaml', 'DIR/requirements/board-request.json (with a request)'],
                 request_schema=dict(id='aipe.pcb-agent/board-request/1', file='automation/dab_v1/schema/board-request-1.schema.json (in the installed package)'),
                 exit_codes={'0': 'written', '2': 'refused, nothing written: a package other than TO-247-4 or a module, vds_rating_V below the bus '
                                                  'voltage of the requirement file, dc_bus_V above it, or a malformed request'}),
            dict(command='aipe-pcb build --project-dir DIR --board BOARD|all [--time-budget S] [--stages ...] [--resume]',
                 purpose='generate boards in DIR from DIR/requirements (schematic, ERC, placement, pours, routing), then verify them and write the '
                         'summaries; stdout is one JSON object, progress goes to stderr',
                 needs=need(False, True), outputs=['DIR/<board>/ (KiCad project)', 'DIR/design/', 'DIR/pcb/', 'DIR/verification/', 'DIR/manufacturing/<board>/',
                                                   'DIR/summary_<board>.json', 'DIR/summary.json', 'DIR/.work/ (stage records, router checkpoints; may be deleted)'],
                 options={'--time-budget': 'seconds of routing per board after which the router stops, still pours, fills and saves; default per board '
                                           'in "default_time_budget_s"; build prints the budget it uses on stderr and echoes it in routing.budget',
                          '--stages': 'some of schematic,floorplan,copper,route,verify in that order; fewer than all gives outcome partial',
                          '--resume': 'skip the stages whose records under DIR/.work/<board>/ still describe the files on disk'},
                 default_time_budget_s={'primary-power': 6000.0, 'secondary-power': 6000.0, 'control': 2700.0},
                 exit_codes=outcomes),
            dict(command='aipe-pcb verify --project-dir DIR --board BOARD|all',
                 purpose='ERC, DRC with schematic parity, netlist equality, exports and the summaries for boards that already exist in DIR',
                 needs=need(False, True), outputs=['DIR/verification/', 'DIR/manufacturing/<board>/', 'DIR/summary_<board>.json', 'DIR/summary.json'],
                 exit_codes=outcomes),
            dict(command='aipe-pcb summary --project-dir DIR [--board BOARD|all]', purpose='print the stored summary (one board, or the set); runs nothing',
                 needs=need(False, False), exit_codes=dict(outcomes, **{'2': 'no summary stored in DIR'})),
            dict(command='python -m automation.dab_v1.pipeline --board BOARD [--stages ...] [--time-budget SECONDS]',
                 purpose='the stage driver behind "build", for development: human-readable output, no outcome vocabulary',
                 needs=need(True, True), environment={'AIPE_DAB_PROJECT_DIR': 'project directory; default examples/dab-10kw of the checkout'},
                 outputs=['<project>/<board>/*.kicad_pro|sch|pcb|dru', '<project>/verification/summary_<board>.json', '<project>/manufacturing/<board>/'],
                 exit_codes={'0': 'every stage ok', '1': 'a stage failed; verify is not ok while any connection is open'}),
            dict(command='python -m automation.dab_v1.ci_gate --board BOARD [--require-routed]',
                 purpose='judge the records of the last pipeline run and print a Markdown summary', needs=need(True, False),
                 exit_codes={'0': 'run consistent', '1': 'failed stage, ERC findings, netlist mismatch, DRC findings other than open connections, failed exports; open connections only with --require-routed'}),
            dict(command='python -m automation.dab_v1.clean --board BOARD', purpose='remove the generated files of one board; never touches requirements/',
                 needs=need(True, False), exit_codes={'0': 'done'}),
            dict(command='python -m automation.knowledge.query "QUESTION"', purpose='ranked engineering rules, skills and reference analyses from knowledge/',
                 needs=need(True, False), exit_codes={'0': 'results printed'}),
            dict(command='python -m pytest -q', purpose='the test suite; KiCad-dependent tests skip without KiCad and fail instead with AIPE_REQUIRE_KICAD=1',
                 needs=need(True, False), exit_codes={'0': 'passed'}),
        ],
        boards=boards,
        contract='docs/workflows-interface.md: stdout of new-project, build, verify and summary is exactly one JSON object with "outcome" and "reason"',
        schemas={'aipe.pcb-agent/board-request/1': 'automation/dab_v1/schema/board-request-1.schema.json',
                 'aipe.pcb-agent/board-summary/1': 'automation/dab_v1/schema/board-summary-1.schema.json',
                 'aipe.pcb-agent/set-summary/1': 'automation/dab_v1/schema/set-summary-1.schema.json'},
        schema_directory=str(Path(__file__).resolve().parent / 'dab_v1' / 'schema'),
        requirement_files={
            'specification.yaml': 'converter ratings, operating point, verification policy',
            'design_constraints.yaml': 'stack-ups, minimum features, insulation reference table, routing defaults',
            'components.yaml': 'part selections with sources and verification level of each pin table',
            'interfaces.yaml': 'harness map, controller card contacts, connectors',
            'floorplan_<board>.yaml': 'placement regions and geometry of one board',
            'routing_<board>.yaml': 'router parameters of one board',
            'board-request.json': 'optional: bridge MOSFETs with ratings and the nominal bus voltages of a design run (TO-247-4 only)',
        },
        limits=['Generated boards are routing candidates for human review: connections can stay open and are reported.',
                'A clean ERC or DRC is a statement about the generated files under the recorded rules, not a qualification.'],
    )


def doctor() -> dict:
    from automation.dab_v1 import contract
    found = contract.detect()
    root = checkout_root()
    modules = {name: importlib.util.find_spec(name) is not None for name in ('numpy', 'yaml', 'shapely', 'scipy')}
    return dict(version=version(), python=platform.python_version(), platform=platform.platform(),
                packages=modules, kicad=found['kicad'], checkout=str(root) if root else None,
                host_packages=found['host_packages'], can_self_test=modules['numpy'], can_generate_boards=found['can_generate_boards'],
                missing_for_board_generation=found['missing_for_board_generation'], tools=found['tools'])


def use_project(project_dir) -> Path:
    """Fix the project directory of the generators; they read it from the environment when first imported."""
    project = Path(project_dir).expanduser().resolve()
    os.environ['AIPE_DAB_PROJECT_DIR'] = str(project)
    loaded = sys.modules.get('automation.dab_v1.requirements')
    if loaded is not None and loaded.EXAMPLE != project:
        raise RuntimeError('the generators were already loaded for another project directory in this process; use one process per project')
    return project


def boards_of(value: str) -> list:
    return ['primary-power', 'secondary-power', 'control'] if value == 'all' else [value]


def run_contract(args) -> int:
    project = use_project(args.project_dir)
    from automation.dab_v1 import contract
    if args.command == 'build':
        stages = [s.strip() for s in args.stages.split(',') if s.strip()]
        ordered = [s for s in contract.STAGES if s in stages]
        if not stages or set(stages) - set(contract.STAGES) or ordered != stages:
            payload, code = dict(outcome='refused', reason=f'--stages must be some of {",".join(contract.STAGES)} in that order (got {args.stages!r})'), 2
        elif args.work_budget is not None:
            payload, code = dict(outcome='refused', reason='--work-budget is not available in this release: the router is stopped by '
                                 '--time-budget (seconds) only; the work it did is reported as routing.expansions'), 2
        elif args.time_budget is not None and args.time_budget <= 0:
            payload, code = dict(outcome='refused', reason='--time-budget must be a positive number of seconds'), 2
        else:
            payload, code = contract.build(project, boards_of(args.board), stages, args.time_budget, args.resume)
    elif args.command == 'verify':
        payload, code = contract.verify(project, boards_of(args.board))
    else:
        payload, code = contract.stored(project, boards_of(args.board) if args.board else None)
    payload.setdefault('project_dir', str(project))
    return emit(payload, code)


def emit(payload: dict, code: int) -> int:
    """The one JSON object of a contract command on stdout; the readable line goes to stderr."""
    print(f'aipe-pcb: {payload["outcome"]}: {payload["reason"]}', file=sys.stderr)
    print(json.dumps(payload, indent=2))
    return code


def new_project(args) -> int:
    from automation.dab_v1 import board_request
    project = Path(args.project_dir)
    try:
        request_bytes, origin = None, None
        if args.from_workflows:
            request_bytes = (json.dumps(board_request.from_workflows_run(Path(args.from_workflows)), indent=2) + '\n').encode('utf-8')
            origin = f'converted from the run directory {Path(args.from_workflows).resolve()}'
        elif args.request:
            try:
                request_bytes = Path(args.request).read_bytes()
            except OSError as error:
                raise board_request.RequestError(f'the board request could not be read: {error}') from None
            origin = f'copied unchanged from {Path(args.request).resolve()}'
        done = board_request.prepare_project(project, request_bytes)
    except board_request.RequestError as error:
        return emit(dict(outcome='refused', reason=str(error), project_dir=str(project.resolve()), written=[]), 2)
    applied = done['applied']
    target = done['requirements']
    stored = target / board_request.FILE_NAME
    return emit(dict(
        outcome='written',
        reason=('requirement set written with the board request applied' if applied else
                'requirement set written without a board request: the boards carry the devices of the requirement files'),
        project_dir=str(project.resolve()), requirements=str(target.resolve()),
        request=dict(path=str(stored.resolve()), sha256=done['request_sha256'], origin=origin,
                     fields_used=applied['fields_used'], fields_ignored=applied['fields_ignored']) if applied else None,
        selection_applied={side: side in applied['switches'] for side in board_request.SIDES} if applied
                          else {side: False for side in board_request.SIDES},
        bridge_devices=applied['switches'] if applied else {},
        rule_set=dict(id='DAB-V1 / IEC 60664-1 reference table, PD2, material group I', requirement_sha256=done['rule_set']),  # as in every summary
        next='with KiCad 10: AIPE_DAB_PROJECT_DIR=<project_dir> python -m automation.dab_v1.pipeline --board <board>'), 0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='aipe-pcb', description=__doc__.split('\n\n')[0])
    parser.add_argument('--version', action='version', version=f'{DIST} {version()}')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('describe', help='commands, what each needs, inputs, outputs and exit codes as JSON')
    doc = sub.add_parser('doctor', help='what is installed here, as JSON')
    doc.add_argument('--require-kicad', action='store_true', help='exit 3 when a board build would be not_executed (KiCad 10, pcbnew or numpy in its Python missing)')
    sub.add_parser('self-test', help='check the pure-Python parts; needs no KiCad and no checkout')
    new = sub.add_parser('new-project', help='write a DAB requirement set into a directory of your own')
    new.add_argument('--project-dir', required=True)
    group = new.add_mutually_exclusive_group()
    group.add_argument('--request', help='a board request (schema aipe.pcb-agent/board-request/1): devices with ratings and the nominal bus voltages')
    group.add_argument('--from-workflows', metavar='RUN_DIR', help='directory of an AIPE-Workflows run; its screening and requirements records become the board request')
    choices = ['primary-power', 'secondary-power', 'control', 'all']
    bld = sub.add_parser('build', help='generate boards in DIR and verify them; stdout is one JSON object, the exit code is the outcome')
    bld.add_argument('--project-dir', required=True)
    bld.add_argument('--board', required=True, choices=choices)
    bld.add_argument('--time-budget', type=float, default=None, help='seconds of routing per board after which the router stops, pours and saves '
                     '(default per board: 6000 for the power boards, a safety net their router does not reach; 2700 for the control board)')
    bld.add_argument('--work-budget', type=int, default=None, help='not available in this release')
    bld.add_argument('--stages', default='schematic,floorplan,copper,route,verify', help='a leading or trailing part gives a partial build')
    bld.add_argument('--resume', action='store_true', help='skip the stages whose records and files are unchanged')
    ver = sub.add_parser('verify', help='ERC, DRC, netlist equality, exports and the summaries for boards that exist in DIR')
    ver.add_argument('--project-dir', required=True)
    ver.add_argument('--board', required=True, choices=choices)
    summ = sub.add_parser('summary', help='print the stored summary; runs nothing')
    summ.add_argument('--project-dir', required=True)
    summ.add_argument('--board', choices=choices)
    args = parser.parse_args(argv)
    if args.command in ('build', 'verify', 'summary'):
        return run_contract(args)
    if args.command == 'describe':
        print(json.dumps(describe(), indent=2))
        return 0
    if args.command == 'doctor':
        report = doctor()
        ready = report['can_generate_boards']
        # the same two keys as every other command; without --require-kicad the exit code stays 0, the answer is in "outcome"
        report = dict(outcome='ready' if ready else 'not_executed',
                      reason='a full board build can run here' if ready else
                             'a board build would not be executed; missing: ' + '; '.join(report['missing_for_board_generation']), **report)
        print(json.dumps(report, indent=2))
        return 3 if args.require_kicad and not report['can_generate_boards'] else 0
    if args.command == 'self-test':
        from automation import selftest
        return selftest.run()
    return new_project(args)


if __name__ == '__main__':
    raise SystemExit(main())
