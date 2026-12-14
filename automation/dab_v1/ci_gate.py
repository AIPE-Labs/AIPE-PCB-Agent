"""Gate and Markdown summary of one DAB-V1 board after a pipeline run (used by .github/workflows/dab-boards.yml).

    python -m automation.dab_v1.ci_gate --board primary-power [--require-routed]

Exit code 1 when the run did not produce what it claims to check: a stage before verification failed, the summary is
missing, ERC has findings, the model / schematic / board netlists differ, the exports failed, or the DRC reports
anything other than open connections and the dangling track ends that belong to them.  Open connections are an
honest property of the time-boxed grid router; they are stated in the summary and as a warning annotation, and they
fail the gate only with ``--require-routed``.  A board with open connections is not a finished board.
"""
from __future__ import annotations

import argparse
import json
import sys

from automation.dab_v1 import requirements as rq

ROUTING_TYPES = ('unconnected_items:unconnected_items:', 'violations:track_dangling:')


def evaluate(board: str, require_routed: bool = False) -> tuple[list[str], list[str], list[str]]:
    """Return (summary lines, failures, warnings)."""
    lines, failures, warnings = [f'### DAB-V1 {board}', ''], [], []
    pipeline_path, summary_path = rq.VERIFICATION / f'pipeline_{board}.json', rq.VERIFICATION / f'summary_{board}.json'
    if pipeline_path.is_file():
        stages = json.loads(pipeline_path.read_text(encoding='utf-8'))['stages']
        lines += ['| Stage | OK | Seconds |', '|---|---|---|'] + [f"| {s['stage']} | {s['ok']} | {s['seconds']} |" for s in stages] + ['']
        # verify is judged below from its records; a route stage that saved a board with open connections is too
        failures += [f"stage {s['stage']} failed" for s in stages
                     if not s['ok'] and s['stage'] != 'verify' and not (s.get('result') or {}).get('board_saved')]
    else:
        failures.append('no pipeline record: the pipeline did not finish')
    if not summary_path.is_file():
        failures.append('no verification summary: the verify stage did not run')
        return lines, failures, warnings
    s = json.loads(summary_path.read_text(encoding='utf-8'))
    erc, drc, routing = s.get('erc') or {}, s.get('drc') or {}, s.get('routing') or {}
    by_type = drc.get('by_type') or {}
    other = {k: v for k, v in by_type.items() if not k.startswith(ROUTING_TYPES)}
    open_items = (drc.get('finding_counts') or {}).get('unconnected_items')
    lines += ['| Check | Result |', '|---|---|',
              f"| ERC findings | {erc.get('finding_count')} |",
              f"| DRC findings by type | `{json.dumps(by_type)}` |",
              f"| Schematic parity | {(drc.get('finding_counts') or {}).get('schematic_parity')} |",
              f"| Open connections | {open_items} |",
              f"| Router | {routing.get('tracks')} tracks, {routing.get('vias')} vias, {routing.get('zones')} pours, {routing.get('seconds')} s |",
              f"| Router work | {routing.get('expansions')} expansions, stopped by `{routing.get('stopped_by')}`, time box {routing.get('time_budget_s')} s |",
              f"| Model = schematic = board netlist | {(s.get('netlist') or {}).get('passed')} |",
              f"| Pours are single islands | {(s.get('copper_islands') or {}).get('passed')} |",
              f"| Exports | {(s.get('export') or {}).get('status')}, {(s.get('export') or {}).get('artifacts')} artifacts |", '']
    if erc.get('finding_count') != 0:
        failures.append(f"ERC findings: {erc.get('finding_count')}")
    if 'finding_counts' not in drc:
        failures.append('DRC did not run')
    if other:
        failures.append(f'DRC findings other than open connections: {other}')
    if not (s.get('netlist') or {}).get('passed'):
        failures.append('netlist equality failed or did not run')
    if (s.get('export') or {}).get('status') != 'passed':
        failures.append('manufacturing exports failed or did not run')
    if open_items:
        message = f'{board}: {open_items} connections are not routed - a routing candidate, not a finished board'
        (failures if require_routed else warnings).append(message)
    return lines, failures, warnings


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--board', choices=rq.BOARDS, required=True)
    parser.add_argument('--require-routed', action='store_true', help='fail when any connection is open')
    args = parser.parse_args(argv)
    lines, failures, warnings = evaluate(args.board, args.require_routed)
    lines += [f'- FAILED: {f}' for f in failures] + [f'- WARNING: {w}' for w in warnings]
    lines.append('' if failures or warnings else '- all checks passed, every connection routed')
    print('\n'.join(lines))
    for w in warnings:
        print(f'::warning::{w}', file=sys.stderr)
    for f in failures:
        print(f'::error::{args.board}: {f}', file=sys.stderr)
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
