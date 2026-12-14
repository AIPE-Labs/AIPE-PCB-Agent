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
    return dict(
        name=DIST, version=version(), import_name='automation',
        note='The wheel installs one top-level Python package named "automation". The name is generic: do not install it '
             'into an environment that holds another distribution providing a package of that name.',
        documentation=DOCS.format(version=version()),
        commands=[
            dict(command='aipe-pcb describe', purpose='this description as JSON', needs=need(False, False), exit_codes={'0': 'always'}),
            dict(command='aipe-pcb doctor', purpose='report Python, KiCad 10, optional packages and whether a checkout is present',
                 needs=need(False, False), exit_codes={'0': 'report written; read "kicad.found" and "can_generate_boards"', '2': 'with --require-kicad when KiCad 10 is missing'}),
            dict(command='aipe-pcb self-test', purpose='check the pure-Python parts against stored values; states what a pass does not show',
                 needs=need(False, False), exit_codes={'0': 'every check passed', '1': 'a check failed'}),
            dict(command='aipe-pcb new-project --project-dir DIR [--request REQUEST.json | --from-workflows RUN_DIR]',
                 purpose='write the DAB requirement files into DIR/requirements, with the board request of a design run checked, applied and '
                         'stored; stdout is one JSON object with "outcome", "reason", the SHA-256 of the stored request and of every requirement file',
                 needs=need(False, False), outputs=['DIR/requirements/*.yaml', 'DIR/requirements/board-request.json (with a request)'],
                 request_schema=dict(id='aipe.pcb-agent/board-request/1', file='automation/dab_v1/schema/board-request-1.schema.json (in the installed package)'),
                 exit_codes={'0': 'written', '2': 'refused, nothing written: a package other than TO-247-4 or a module, vds_rating_V below the bus '
                                                  'voltage of the requirement file, dc_bus_V above it, or a malformed request'}),
            dict(command='python -m automation.dab_v1.pipeline --board BOARD [--stages ...] [--time-budget SECONDS]',
                 purpose='generate one DAB board: schematic, ERC, placement, pours, routing, DRC, exports, checks',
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
    from automation.setup.detect_kicad import find_kicad_cli
    import subprocess
    try:
        cli = find_kicad_cli()
        problem = None if cli else 'kicad-cli not found (AIPE_KICAD_CLI, PATH, conventional install folders)'
    except FileNotFoundError as error:
        cli, problem = None, str(error)
    kicad = dict(found=bool(cli), path=str(cli) if cli else None, version=None, is_version_10=False, problem=problem)
    if cli:
        try:
            kicad['version'] = subprocess.run([str(cli), 'version'], capture_output=True, text=True, timeout=30).stdout.strip() or None
        except (OSError, subprocess.SubprocessError) as error:
            kicad['problem'] = f'kicad-cli did not run: {error}'
        kicad['is_version_10'] = bool(kicad['version'] and kicad['version'].startswith('10.'))
        python = cli.parent / ('python.exe' if sys.platform == 'win32' else 'python3')
        kicad.update(python=str(python) if python.is_file() else None, pcbnew=None, numpy=None)
        if python.is_file():
            # placement and routing run under this interpreter: it needs pcbnew and numpy of its own
            for module, expression in (('pcbnew', 'pcbnew.Version()'), ('numpy', 'numpy.__version__')):
                try:
                    probe = subprocess.run([str(python), '-c', f'import {module}; print({expression})'], capture_output=True, text=True, timeout=60)
                    kicad[module] = probe.stdout.strip() if probe.returncode == 0 else None
                except (OSError, subprocess.SubprocessError):
                    kicad[module] = None
    root = checkout_root()
    modules = {name: importlib.util.find_spec(name) is not None for name in ('numpy', 'yaml', 'shapely', 'scipy')}
    return dict(version=version(), python=platform.python_version(), platform=platform.platform(),
                packages=modules, kicad=kicad, checkout=str(root) if root else None,
                can_self_test=modules['numpy'],
                can_generate_boards=bool(kicad['is_version_10'] and kicad.get('pcbnew') and kicad.get('numpy')),
                missing_for_board_generation=[text for text, absent in (
                    ('KiCad 10 with kicad-cli', not kicad['is_version_10']),
                    ("pcbnew in KiCad's Python (next to kicad-cli)", bool(cli) and not kicad.get('pcbnew')),
                    ("numpy in KiCad's Python", bool(cli) and not kicad.get('numpy'))) if absent])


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
        rule_set=dict(requirement_files=done['rule_set']),
        next='with KiCad 10: AIPE_DAB_PROJECT_DIR=<project_dir> python -m automation.dab_v1.pipeline --board <board>'), 0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='aipe-pcb', description=__doc__.split('\n\n')[0])
    parser.add_argument('--version', action='version', version=f'{DIST} {version()}')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('describe', help='commands, what each needs, inputs, outputs and exit codes as JSON')
    doc = sub.add_parser('doctor', help='what is installed here, as JSON')
    doc.add_argument('--require-kicad', action='store_true', help='exit 2 when KiCad 10 is not found')
    sub.add_parser('self-test', help='check the pure-Python parts; needs no KiCad and no checkout')
    new = sub.add_parser('new-project', help='write a DAB requirement set into a directory of your own')
    new.add_argument('--project-dir', required=True)
    group = new.add_mutually_exclusive_group()
    group.add_argument('--request', help='a board request (schema aipe.pcb-agent/board-request/1): devices with ratings and the nominal bus voltages')
    group.add_argument('--from-workflows', metavar='RUN_DIR', help='directory of an AIPE-Workflows run; its screening and requirements records become the board request')
    args = parser.parse_args(argv)
    if args.command == 'describe':
        print(json.dumps(describe(), indent=2))
        return 0
    if args.command == 'doctor':
        report = doctor()
        print(json.dumps(report, indent=2))
        return 2 if args.require_kicad and not report['can_generate_boards'] else 0
    if args.command == 'self-test':
        from automation import selftest
        return selftest.run()
    return new_project(args)


if __name__ == '__main__':
    raise SystemExit(main())
