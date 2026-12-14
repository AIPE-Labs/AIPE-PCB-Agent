"""Remove the generated outputs of one DAB-V1 board so that a following pipeline run proves it produced them.

    python -m automation.dab_v1.clean --board primary-power

Only generated files are removed (project directory, design records, plans, verification records, exports, BOM); the
requirement files are never touched.
"""
from __future__ import annotations

import argparse
import shutil

from automation.dab_v1 import requirements as rq


def targets(board: str) -> list:
    e = rq.EXAMPLE
    out = [e / board, rq.MANUFACTURING / board, e / 'components' / f'bom_{board}.csv',
           rq.VERIFICATION / f'summary_{board}.json', rq.VERIFICATION / f'pipeline_{board}.json',
           rq.VERIFICATION / 'erc', rq.VERIFICATION / 'drc', rq.WORK]
    for folder in (rq.DESIGN, e / 'pcb', rq.VERIFICATION / 'circuit_checks', rq.VERIFICATION / 'engineering_checks'):
        if folder.is_dir():
            out += sorted(p for p in folder.iterdir() if p.stem.endswith('_' + board))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--board', choices=rq.BOARDS, required=True)
    args = parser.parse_args(argv)
    removed = 0
    for path in targets(args.board):
        if path.is_dir():
            shutil.rmtree(path)
            removed += 1
        elif path.exists():
            path.unlink()
            removed += 1
    print(f'{args.board}: removed {removed} generated paths under {rq.EXAMPLE}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
