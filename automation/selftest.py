"""Self-test of an installed AIPE-PCB-Agent: runs without KiCad, without a checkout, without network.

    aipe-pcb self-test

It computes values with the installed code and compares them with stored ones, writes nothing to the current
directory, exits 0 only when every check passes, and ends by stating what a pass shows and what it does not show.
Every check names where its expected value comes from:

    independent  - a value that does not come from this code: a table row of the cited standard, a hand calculation,
                   a count measured by KiCad on a generated board, a value of the requirement file itself
    regression   - this code's own earlier output, stored here; it detects change, not error

A pass is a statement about the pure-Python parts.  No KiCad file is generated and no ERC or DRC is run by this
command, whether or not KiCad is installed.
"""
from __future__ import annotations

import hashlib
import json

# regression values: SHA-256 of the part model of each board as canonical JSON (sorted keys), from the packaged template
MODEL_SHA256 = {
    'primary-power': '44b7e2fec2b9eba6',
    'secondary-power': 'f83431e912bcf0c0',
    'control': '5a3df5ff53c27a8b',
}
# independent: footprint counts read by pcbnew 10 from the boards generated from the same requirement files
# (examples/dab-10kw/verification/engineering_checks/layout_metrics_<board>.md, row "Footprints")
FOOTPRINTS_ON_BOARD = {'primary-power': 309, 'secondary-power': 312, 'control': 224}
# independent: IEC 60664-1 Table F.4, creepage for pollution degree 2 and material group I, working voltage (V) -> mm
IEC_60664_1_F4_PD2_MG1 = {160: 0.8, 400: 2.0, 500: 2.5, 800: 4.0, 1000: 5.0}
TEMPLATE_FILES = ('components', 'design_constraints', 'floorplan_control', 'floorplan_primary-power', 'floorplan_secondary-power',
                  'interfaces', 'routing_control', 'routing_primary-power', 'routing_secondary-power', 'specification')


class Report:
    def __init__(self, emit=print):
        self.emit, self.failed, self.count = emit, 0, 0

    def check(self, kind: str, name: str, got, expected, note: str = '') -> bool:
        ok = got == expected
        self.count += 1
        self.failed += not ok
        self.emit(f'{"ok  " if ok else "FAIL"} [{kind}] {name}: {got!r}' + ('' if ok else f' (expected {expected!r})') + (f' - {note}' if note else ''))
        return ok


def run(emit=print) -> int:
    from automation.dab_v1 import board_request, model, requirements as rq
    from automation.kicad_tools import grid_router as gr
    from automation.setup.detect_kicad import find_kicad_cli

    r = Report(emit)
    emit('AIPE-PCB-Agent self-test (pure-Python parts; no KiCad needed)')

    # 1. the packaged requirement set is complete and passes its own validation
    present = tuple(sorted(p.stem for p in rq.TEMPLATE.glob('*.yaml')))
    r.check('independent', 'packaged requirement files', present, tuple(sorted(TEMPLATE_FILES)), 'the ten files a board set needs')
    req = rq.Requirements(rq.TEMPLATE)
    r.check('independent', 'requirement set loads and validates', sorted(req.constraints['boards']), sorted(rq.BOARDS))

    # 2. insulation lookups against the cited standard table and a hand calculation
    for volts, mm in IEC_60664_1_F4_PD2_MG1.items():
        r.check('independent', f'functional spacing at {volts} V (mm)', req.functional_gap_mm(volts), mm, 'IEC 60664-1 Table F.4, PD2, material group I')
    # between the rows 320 V -> 1.6 mm and 500 V -> 2.5 mm: 1.6 + 0.9 * (450 - 320) / 180 = 2.25 mm, already a multiple of 0.05
    r.check('independent', 'functional spacing at 450 V, interpolated (mm)', req.functional_gap_mm(450), 2.25, 'hand calculation between the 320 V and 500 V rows')
    r.check('independent', 'reinforced HV-to-SELV spacing (mm)', req.reinforced_gap_mm(), 2 * IEC_60664_1_F4_PD2_MG1[800], 'twice the 800 V creepage row')

    # 3. the grid router's search on a problem small enough to solve by hand: a 21 x 11 grid with a one-cell frame,
    #    start (2, 5), end (18, 5); then a wall at x = 10 from y = 2 to y = 8, open only at y = 1 and y = 9
    free = gr.Grid(21, 11, 1, grid=0.25, margin_cells=1)
    r.check('independent', 'router, free grid: cells on the path', len(free.astar((2, 5, 0), (18, 5, 0), 7, (0,))), 17, '16 straight steps')
    wall = gr.Grid(21, 11, 1, grid=0.25, margin_cells=1)
    wall.occ[0, 2:9, 10] = -1
    r.check('independent', 'router, wall, 4 directions: cells on the path', len(wall.astar((2, 5, 0), (18, 5, 0), 7, (0,), moves=4)), 25,
            '16 steps across plus 4 up and 4 down')
    r.check('independent', 'router, wall, 8 directions: cells on the path', len(wall.astar((2, 5, 0), (18, 5, 0), 7, (0,), moves=8)), 17,
            '8 steps to the gap and 8 back, diagonals allowed')
    closed = gr.Grid(21, 11, 1, grid=0.25, margin_cells=1)
    closed.occ[0, 1:10, 10] = -1
    r.check('independent', 'router, closed wall: no path', closed.astar((2, 5, 0), (18, 5, 0), 7, (0,), moves=8), None, 'the wall has no gap')

    # 4. requirement files -> part model of each board
    for board in rq.BOARDS:
        parts = model.build(req, board).parts
        r.check('independent', f'{board}: parts in the model', len(parts), FOOTPRINTS_ON_BOARD[board], 'footprints pcbnew counted on the generated board')
        digest = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]
        r.check('regression', f'{board}: part model digest', digest, MODEL_SHA256[board])
    primary = model.build(req, 'primary-power').parts
    fets = sorted({p['mpn'] for p in primary if p['kind'] == 'Q'})
    r.check('independent', 'primary bridge devices', (len([p for p in primary if p['kind'] == 'Q']), fets),
            (4, [req.components['switches']['primary']['mpn']]), 'four of the device named in components.yaml')

    # 5. a board request reaches the model; what the board cannot be built for is refused
    def request(**primary):
        return dict(schema=board_request.SCHEMA_ID, source=dict(kind='self-test'),
                    switches=dict(primary=dict(dict(mpn='SELFTEST-TO247', maker='self-test', package='TO-247-4L', vds_rating_V=1200, dc_bus_V=800), **primary)))

    def refused(**primary):
        fresh = rq.Requirements(rq.TEMPLATE)
        try:
            board_request.apply(fresh.components, request(**primary), fresh.constraints)
            return False
        except board_request.RequestError:
            return True
    chosen = rq.Requirements(rq.TEMPLATE)
    board_request.apply(chosen.components, request(), chosen.constraints)
    r.check('independent', 'requested device reaches the board model', sorted({p['mpn'] for p in model.build(chosen, 'primary-power').parts if p['kind'] == 'Q'}),
            ['SELFTEST-TO247'])
    r.check('independent', 'a power-module request is refused', refused(package='power module'), True)
    r.check('independent', 'a 650 V device on the 800 V bridge is refused', refused(vds_rating_V=650), True)
    r.check('independent', 'a run bus above the bus of the requirement file is refused', refused(dc_bus_V=900), True)
    r.check('independent', 'a rating equal to the bus is accepted (no margin is checked)', refused(vds_rating_V=800), False)

    # 6. the built-in YAML subset parser agrees with PyYAML where PyYAML is installed
    try:
        import yaml
    except ImportError:
        emit('note: PyYAML is not installed; the built-in YAML subset parser was used and not compared with it')
    else:
        same = all(rq.load_yaml_text(p.read_text(encoding='utf-8')) == yaml.safe_load(p.read_text(encoding='utf-8')) for p in sorted(rq.TEMPLATE.glob('*.yaml')))
        r.check('independent', 'built-in YAML parser equals PyYAML on the ten files', same, True)

    try:
        cli = find_kicad_cli()
    except FileNotFoundError as error:  # an explicit AIPE_KICAD_CLI that does not exist
        cli, why = None, str(error)
    else:
        why = 'kicad-cli not found'
    emit('')
    if r.failed:
        emit(f'FAILED: {r.failed} of {r.count} checks')
        return 1
    emit(f'PASS: {r.count} checks.')
    emit('Shown: the packaged requirement set is complete and valid; the insulation lookups return the IEC 60664-1 table values; '
         'the router search finds the shortest path on a hand-solved grid; the part models have the expected size and content; '
         'a board request is applied or refused as documented.')
    emit('NOT shown: no KiCad file was generated, no ERC or DRC was run, no board was placed or routed'
         + (f' ({why}; this command does not run KiCad even when it is installed: KiCad found at {cli}).' if cli else f': {why}.')
         + ' Nothing here says a generated board is correct, complete or manufacturable.')
    return 0
