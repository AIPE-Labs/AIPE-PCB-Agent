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
            dict(command='aipe-pcb new-project --project-dir DIR [--from-workflows ENVELOPE.json | --selection SELECTION.json]',
                 purpose='write the DAB requirement files into DIR/requirements, optionally with the device selection of a design run',
                 needs=need(False, False), outputs=['DIR/requirements/*.yaml', 'DIR/requirements/selection.json (with a selection)'],
                 exit_codes={'0': 'written', '2': 'selection refused (reason on stdout), e.g. a package other than TO-247-4'}),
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
            'selection.json': 'optional: bridge MOSFETs chosen by a design run (TO-247-4 only)',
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


def new_project(args) -> int:
    from automation.dab_v1 import requirements as rq, selection
    target = Path(args.project_dir) / 'requirements'
    try:
        chosen = None
        if args.from_workflows:
            chosen = selection.from_workflows(json.loads(Path(args.from_workflows).read_text(encoding='utf-8')))
        elif args.selection:
            chosen = json.loads(Path(args.selection).read_text(encoding='utf-8'))
        if chosen is not None:
            selection.prepare_project(Path(args.project_dir), chosen)
        else:
            import shutil
            target.mkdir(parents=True, exist_ok=True)
            for path in sorted(rq.TEMPLATE.glob('*.yaml')):
                shutil.copy2(path, target / path.name)
            rq.Requirements(target)
    except selection.SelectionError as error:
        print(f'selection refused: {error}')
        return 2
    print(json.dumps(dict(project_dir=str(Path(args.project_dir).resolve()), requirements=str(target.resolve()),
                          selection=sorted(chosen['switches']) if chosen else None,
                          next='from a clone of the repository with KiCad 10: AIPE_DAB_PROJECT_DIR=<project_dir> python -m automation.dab_v1.pipeline --board <board>'), indent=2))
    return 0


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
    group.add_argument('--from-workflows', help='envelope.json of the semiconductor-screening task of an AIPE-Workflows run')
    group.add_argument('--selection', help='a selection.json')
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
