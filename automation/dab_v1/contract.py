"""The caller-facing commands of the DAB-V1 boards: ``build``, ``verify``, ``summary`` (docs/workflows-interface.md).

One vocabulary tells the results apart, as exit code and as ``outcome`` in the one JSON object each command prints:

    generated_clean 0   every stage ran, no ERC or DRC finding of any severity, nothing open, netlists equal, exports complete
    failed 1            a stage crashed or timed out, or the records are inconsistent
    refused 2           the request or the requirement set was refused before anything was generated
    not_executed 3      KiCad 10 with pcbnew and numpy in its Python was not found
    generated_not_clean 4   every stage ran, records consistent, but findings or open connections remain
    partial 5           only some stages were asked for

The module imports ``requirements`` lazily: the project directory is fixed by the environment variable before that
import (``automation.cli`` sets it from ``--project-dir``).
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

BOARD_SCHEMA = 'aipe.pcb-agent/board-summary/1'
SET_SCHEMA = 'aipe.pcb-agent/set-summary/1'
EXIT = dict(generated_clean=0, failed=1, refused=2, not_executed=3, generated_not_clean=4, partial=5)
WORST_FIRST = ('failed', 'generated_not_clean', 'partial', 'generated_clean')
STAGES = ('schematic', 'floorplan', 'copper', 'route', 'verify')
NOT_CLEAN = ('open_connections', 'erc_errors', 'erc_warnings', 'drc_errors', 'drc_warnings', 'schematic_parity')
# Wall-time limit of the router per board, in seconds.  For a board whose router finishes on its own (both power boards:
# 1336 to 2278 s of routing for the same copper on GitHub runners of one kind) the limit is a safety net and sits well
# above twice the slowest time seen, so that machine speed does not decide the copper; routing.stopped_by "completed" is
# the proof in every summary.  The control board's router does not finish inside its limit: its counts depend on the machine.
DEFAULT_TIME_BUDGET_S = {'primary-power': 6000.0, 'secondary-power': 6000.0, 'control': 2700.0}
STATEMENT = dict(
    **{'is': 'A CAD statement about the generated files under the recorded rule set: ERC and DRC counts, pad/net equality, export hashes.'},
    is_not='Not a statement that the board is correct, complete or manufacturable. Nothing was fabricated, energised or measured.')
NOT_DRIVEN = ['track and pour widths and via counts', 'gate resistors, gate voltages and the desaturation threshold',
              'clearance and creepage classes (IEC 60664-1 reference table of the requirement file, to be reviewed)',
              'the heat sink and mounting', 'transformer and inductor', 'board outline, stack-up, part count, controller, sensing and connectors']
RULE_SET_ID = 'DAB-V1 / IEC 60664-1 reference table, PD2, material group I'


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def dist_version() -> str:
    try:
        return importlib.metadata.version('aipe-pcb-agent')
    except importlib.metadata.PackageNotFoundError:
        # a checkout that was never installed: the version of its pyproject.toml, marked as such
        import re
        project = Path(__file__).resolve().parents[2] / 'pyproject.toml'
        found = re.search(r'^version\s*=\s*"([^"]+)"', project.read_text(encoding='utf-8'), re.M) if project.is_file() else None
        return f'{found.group(1)}+checkout' if found else 'unknown (not installed)'


# Packages the stages of a full build import in the interpreter that runs aipe-pcb (schematic, pour merging, checks,
# exports); placement and routing run under KiCad's own interpreter and are probed there.  Both are dependencies of the wheel.
HOST_PACKAGES = ('numpy', 'shapely')


def host_package_version(name: str):
    """Version of a package this interpreter can import, or None. Imported for real: a broken install counts as missing."""
    try:
        module = importlib.import_module(name)
    except Exception:
        return None
    return str(getattr(module, '__version__', 'unknown'))


def detect() -> dict:
    """What a board build needs, found or not. ``doctor`` and ``build`` both use this, so they cannot disagree."""
    from automation.setup.detect_kicad import find_kicad_cli
    try:
        cli = find_kicad_cli()
        problem = None if cli else 'kicad-cli not found (AIPE_KICAD_CLI, PATH, conventional install folders)'
    except Exception as error:  # a broken override is a finding, not a crash
        cli, problem = None, f'{type(error).__name__}: {error}'
    kicad = dict(found=bool(cli), path=str(cli) if cli else None, version=None, is_version_10=False, problem=problem,
                 python=None, python_version=None, pcbnew=None, numpy=None)
    if cli:
        try:
            kicad['version'] = subprocess.run([str(cli), 'version'], capture_output=True, text=True, timeout=30).stdout.strip() or None
        except (OSError, subprocess.SubprocessError) as error:
            kicad['problem'] = f'kicad-cli did not run: {error}'
        kicad['is_version_10'] = bool(kicad['version'] and kicad['version'].startswith('10.'))
        python = Path(cli).parent / ('python.exe' if sys.platform == 'win32' else 'python3')
        if python.is_file():
            kicad['python'] = str(python)
            # placement and routing run under this interpreter: it needs pcbnew and numpy of its own
            for key, code in (('python_version', 'import platform; print(platform.python_version())'),
                              ('pcbnew', 'import pcbnew; print(pcbnew.Version())'), ('numpy', 'import numpy; print(numpy.__version__)')):
                try:
                    probe = subprocess.run([str(python), '-c', code], capture_output=True, text=True, timeout=60)
                    kicad[key] = probe.stdout.strip() if probe.returncode == 0 else None
                except (OSError, subprocess.SubprocessError):
                    kicad[key] = None
    host = {name: host_package_version(name) for name in HOST_PACKAGES}
    missing = [text for text, absent in (
        ('KiCad 10 with kicad-cli', not kicad['is_version_10']),
        ("pcbnew in KiCad's Python (next to kicad-cli)", bool(cli) and not kicad['pcbnew']),
        ("numpy in KiCad's Python", bool(cli) and not kicad['numpy']),
        *((f'{name} in the Python that runs aipe-pcb ({sys.executable})', version is None) for name, version in host.items())) if absent]
    return dict(kicad=kicad, host_packages=host, can_generate_boards=not missing, missing_for_board_generation=missing,
                tools=dict(aipe_pcb_agent=dist_version(), kicad=kicad['version'], python=kicad['python_version'], pcbnew=kicad['pcbnew'],
                           numpy=kicad['numpy'], host_python=platform.python_version(), host_numpy=host['numpy'], host_shapely=host['shapely']))


# ----- records of finished stages (build --resume) ----------------------------------------------------------------

def stage_files(rq, req, board: str) -> dict:
    """stage -> (input files, output files). A file rewritten in place by a later stage is that stage's output too."""
    name = req.board(board)['name']
    directory = rq.EXAMPLE / board
    sch, pcb = directory / f'{name}.kicad_sch', directory / f'{name}.kicad_pcb'
    circuit = rq.DESIGN / f'circuit_{board}.json'
    floorplan = rq.EXAMPLE / 'pcb' / f'floorplan_{board}.json'
    routing = rq.EXAMPLE / 'pcb' / f'routing_report_{board}.json'
    return dict(schematic=([], [sch, circuit]), floorplan=([sch, circuit], [pcb, floorplan]), copper=([], [floorplan]),
                route=([circuit], [pcb, routing]), verify=([sch], [rq.VERIFICATION / f'summary_{board}.json']))


def stage_basis(rq, tools: dict, stage: str, budget: dict) -> dict:
    """What a stage's result depends on besides its input files: the requirement set, the request, the tools, the budget."""
    basis = dict(requirement_sha256={k: sha(v) for k, v in sorted(rq.requirement_files().items())}, tools=tools)
    if stage == 'route':
        basis['budget'] = budget
    return basis


def write_record(rq, req, board: str, stage: str, tools: dict, budget: dict) -> None:
    inputs, outputs = stage_files(rq, req, board)[stage]
    record = dict(stage=stage, board=board, basis=stage_basis(rq, tools, stage, budget),
                  inputs={rq.rel(p): sha(p) for p in inputs if p.is_file()}, outputs={rq.rel(p): sha(p) for p in outputs if p.is_file()})
    path = rq.WORK / board / f'{stage}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')


def reusable_stages(rq, req, board: str, stages: list, tools: dict, budget: dict) -> list:
    """The leading stages of ``stages`` whose records still describe the files on disk (see docs: build --resume)."""
    files = stage_files(rq, req, board)
    records, count = {}, 0
    for stage in stages:
        path = rq.WORK / board / f'{stage}.json'
        if not path.is_file():
            break
        record = json.loads(path.read_text(encoding='utf-8'))
        inputs, outputs = files[stage]
        if record.get('basis') != stage_basis(rq, tools, stage, budget) or any(not p.is_file() for p in inputs + outputs):
            break
        records[stage] = record
        count += 1
    # every stage before the first one of this call must be on record too, or the chain has a hole
    if count and STAGES.index(stages[0]) > 0 and not (rq.WORK / board / f'{STAGES[STAGES.index(stages[0]) - 1]}.json').is_file():
        return []
    # states of a file that a recorded later stage left behind: the board after routing is still a board the placement made
    later_states: dict = {}
    for stage in STAGES:
        path = rq.WORK / board / f'{stage}.json'
        if path.is_file():
            for name, digest in json.loads(path.read_text(encoding='utf-8')).get('outputs', {}).items():
                later_states.setdefault(name, {})[stage] = digest
    while count:
        kept = stages[:count]
        last_writer = {}
        for stage in kept:
            for path, digest in records[stage]['outputs'].items():
                last_writer[path] = (stage, digest)
        current = {rq.rel(p): sha(p) for stage in kept for p in files[stage][0] + files[stage][1]}
        # an input is good when it is what the stage saw, or when a kept later stage rewrote that file itself
        stale = [kept.index(stage) for stage in kept for path, digest in records[stage]['inputs'].items()
                 if current.get(path) != digest and last_writer.get(path, (stage, None))[0] == stage]
        stale += [kept.index(stage) for path, (stage, digest) in last_writer.items() if current.get(path) != digest
                  and current.get(path) not in [d for later, d in later_states.get(path, {}).items() if STAGES.index(later) > STAGES.index(stage)]]
        if not stale:
            return kept
        count = min(stale)
    return []


# ----- running -----------------------------------------------------------------------------------------------------

def run_board(board: str, stages: list, time_budget: float, resume: bool, tools: dict) -> dict:
    """Run the stages of one board; returns the pipeline log (also written to verification/pipeline_<board>.json)."""
    from automation.dab_v1 import pipeline, requirements as rq
    req = rq.load()
    budget = dict(time_budget_s=time_budget, work_budget_expansions=None)
    skipped = reusable_stages(rq, req, board, stages, tools, budget) if resume else []
    log = dict(board=board, started_utc=datetime.now(timezone.utc).isoformat(), stages=[], stages_requested=list(stages),
               time_budget_s=time_budget, resumed=list(skipped))
    start = time.monotonic()
    for stage in stages:
        if stage in skipped:
            log['stages'].append(dict(stage=stage, ok=True, seconds=0.0, reused=True, result={}))
            print(f'aipe-pcb: {board}: {stage} reused (record and files unchanged)', file=sys.stderr, flush=True)
            continue
        record = rq.WORK / board / f'{stage}.json'
        if record.is_file():
            record.unlink()  # the stage is about to rewrite its outputs: its old record must not outlive them
        print(f'aipe-pcb: {board}: {stage} ...', file=sys.stderr, flush=True)
        began = time.monotonic()
        try:
            entry = pipeline.run_stage(board, stage, 'erc,drc,export,netlist,quality,layout,islands', time_budget)
        except subprocess.TimeoutExpired as error:
            entry = dict(stage=stage, ok=False, seconds=round(time.monotonic() - began, 1), crashed=True,
                         result=dict(error=f'process timeout after {error.timeout} s'))
        except Exception as error:
            entry = dict(stage=stage, ok=False, seconds=round(time.monotonic() - began, 1), crashed=True,
                         result=dict(error=f'{type(error).__name__}: {error}', traceback=traceback.format_exc()[-3000:]))
        log['stages'].append(entry)
        print(f'aipe-pcb: {board}: {stage} {"ok" if entry["ok"] else "not ok"} in {entry["seconds"]} s', file=sys.stderr, flush=True)
        # a router that left connections open still saved its board, and a verification with findings still wrote its records
        # ... and a schematic whose ERC ran and found something is a finished stage: the findings are the board's result
        erc_ran = stage == 'schematic' and ((entry['result'].get('erc') or {}).get('by_severity') is not None) and bool((entry['result'].get('erc') or {}).get('report'))
        finished = not entry.get('crashed') and (entry['ok'] or stage == 'verify' or entry['result'].get('board_saved') or erc_ran)
        entry['finished'] = bool(finished)
        if not finished:
            print(json.dumps(entry['result'], indent=2, default=str)[-3000:], file=sys.stderr, flush=True)
            break
        write_record(rq, req, board, stage, tools, budget)
    log['finished_utc'] = datetime.now(timezone.utc).isoformat()
    log['wall_seconds'] = round(time.monotonic() - start, 1)
    rq.VERIFICATION.mkdir(parents=True, exist_ok=True)
    (rq.VERIFICATION / f'pipeline_{board}.json').write_text(json.dumps(log, indent=2, default=str) + '\n', encoding='utf-8')
    return log


def connections_total(rq, board: str):
    """Pad-to-pad connections the board needs: for every net, one less than its pads on the board."""
    path = rq.DESIGN / f'circuit_{board}.json'
    if not path.is_file():
        return None
    pads: dict = {}
    for part in json.loads(path.read_text(encoding='utf-8')):
        if part.get('on_board', True):
            for net in part['nets'].values():
                if net:
                    pads[net] = pads.get(net, 0) + 1
    return sum(n - 1 for n in pads.values() if n > 1)


def board_summary(board: str, log: dict, tools: dict) -> dict:
    """The contract summary of one board from the records its stages wrote; decides the outcome."""
    from automation.dab_v1 import board_request, requirements as rq
    req = rq.load()
    side = req.side(board)
    name = req.board(board)['name']
    directory = rq.EXAMPLE / board
    records_path = rq.VERIFICATION / f'summary_{board}.json'
    done = [s['stage'] for s in log['stages'] if s.get('finished', s['ok'])]
    crashed = next((s for s in log['stages'] if not s.get('finished', s['ok'])), None)
    verified = 'verify' in done and records_path.is_file()
    records = json.loads(records_path.read_text(encoding='utf-8')) if verified else {}
    schematic = next((s for s in log['stages'] if s['stage'] == 'schematic' and s.get('finished', s['ok'])), None)

    applied = (req.selection or {}).get('switches', {}).get(side) if side in board_request.SIDES else None
    if side in board_request.SIDES:
        current = req.components['switches'][side]
        devices = dict(mpn=current['mpn'], maker=current['maker'], **({'from': 'board request', 'replaced': applied['replaced'],
                       'vds_rating_V': applied['vds_rating_V'], 'dc_bus_V': applied['dc_bus_V'], 'requirement_bus_V': applied['requirement_bus_V']}
                       if applied else {'from': 'requirement file'}), derating_margin_checked=False)
    else:
        devices = None  # the control board carries no bridge devices
    request_path = rq.REQUIREMENTS / board_request.FILE_NAME
    request = None
    if request_path.is_file():
        used, ignored = req.selection['fields_used'], req.selection['fields_ignored']
        other = [s for s in board_request.SIDES if s != side]
        mine = [f for f in used if not any(f.startswith(f'switches.{o}.') for o in other)]
        request = dict(path=rq.rel(request_path), sha256=sha(request_path), fields_used=mine if side in board_request.SIDES else [],
                       fields_ignored=sorted(set(ignored) | set(used) - set(mine)) if side in board_request.SIDES else sorted(set(used) | set(ignored)))
    dru = directory / f'{name}.kicad_dru'
    summary = dict(
        schema=BOARD_SCHEMA, board=board, outcome=None, outcome_exit_code=None, not_clean_reasons=[], reason=None,
        stages_requested=log.get('stages_requested'), stages_completed=done,
        selection_applied=bool(applied), bridge_devices=devices, statement=dict(STATEMENT), tools=tools,
        rule_set=dict(id=RULE_SET_ID, requirement_sha256={k: sha(v) for k, v in sorted(rq.requirement_files().items()) if k != 'board-request'},
                      design_rules=dict(path=rq.rel(dru), sha256=sha(dru)) if dru.is_file() else None),
        request=request, not_driven_by_the_run=list(NOT_DRIVEN))

    erc_source = records.get('erc') if verified else ((schematic or {}).get('result') or {}).get('erc')
    if erc_source and erc_source.get('by_severity') is not None and erc_source.get('status') is not None:
        sev = erc_source['by_severity']
        summary['erc'] = dict(executed=True, errors=sev.get('error', 0), warnings=sev.get('warning', 0), excluded=sev.get('exclusion', 0),
                              by_type=erc_source.get('by_type', {}), report=erc_source.get('report'), latest=erc_source.get('latest'),
                              report_sha256=erc_source.get('report_sha256'))
    else:
        summary['erc'] = dict(executed=False)
    drc = records.get('drc') or {}
    if verified and 'finding_counts' in drc and drc['finding_counts'] is not None:
        by = {}
        for key, count in (drc.get('by_type') or {}).items():
            category, kind, severity = key.split(':')
            by.setdefault(severity, {})
            if category == 'violations':
                by[severity][kind] = by[severity].get(kind, 0) + count
        summary['drc'] = dict(executed=True, errors=sum(by.get('error', {}).values()), warnings=sum(by.get('warning', {}).values()),
                              excluded=sum(by.get('exclusion', {}).values()),
                              by_type={k: v for sev in sorted(by) for k, v in sorted(by[sev].items())},
                              schematic_parity_errors=drc['finding_counts'].get('schematic_parity'),
                              unconnected_items=drc['finding_counts'].get('unconnected_items'),
                              report=drc.get('report'), latest=drc.get('latest'), report_sha256=drc.get('report_sha256'))
    else:
        summary['drc'] = dict(executed=False)
    routing = records.get('routing') or {}
    if verified and 'route' in STAGES and (rq.EXAMPLE / 'pcb' / f'routing_report_{board}.json').is_file():
        summary['routing'] = dict(
            connections_total=connections_total(rq, board), connections_open=summary['drc'].get('unconnected_items'),
            open_nets=sorted(drc.get('unconnected_nets') or {}), tracks=routing.get('tracks'), vias=routing.get('vias'), pours=routing.get('zones'),
            budget=dict(time_budget_s=routing.get('time_budget_s'), work_budget_expansions=None),
            expansions=routing.get('expansions'), stopped_by=routing.get('stopped_by'),
            # only a router that finished on its own gives the same copper on any machine
            counts_depend_on_machine_speed=routing.get('stopped_by') != 'completed',
            note='connections_open counts the unconnected items KiCad lists (it lists at most about 500 per report)')
    netlist = records.get('netlist')
    summary['netlist_equality'] = dict(executed=True, model_schematic_board_equal=bool(netlist.get('passed')),
                                       schematic_mismatches=netlist.get('schematic_mismatches'), board_mismatches=netlist.get('board_mismatches'),
                                       **({'error': netlist['error']} if netlist.get('error') else {})) if verified and netlist else dict(executed=False)
    export = records.get('export')
    summary['exports'] = dict(executed=True, status=export.get('status'), artifacts=export.get('artifacts'), manifest=export.get('manifest'),
                              manifest_sha256=export.get('manifest_sha256')) if verified and export else dict(executed=False)

    # ----- outcome
    full = list(log.get('stages_requested') or []) == list(STAGES) or log.get('verify_only')
    reasons, text = [], []
    if crashed:
        outcome = 'failed'
        summary['failed_stage'] = crashed['stage']
        text.append(f'stage {crashed["stage"]} did not finish: {str((crashed.get("result") or {}).get("error") or (crashed.get("result") or {}).get("tail") or "see the pipeline record")[-400:]}')
    elif not full:
        outcome = 'partial'
        text.append(f'only the stages {", ".join(done)} were asked for; '
                    + ('nothing was routed and no DRC was run' if 'route' not in done else 'not a full build'))
        if summary['erc'].get('executed'):
            text.append(f'ERC: {summary["erc"]["errors"]} errors, {summary["erc"]["warnings"]} warnings')
    else:
        broken = []
        if not summary['erc'].get('executed'):
            broken.append('no ERC record')
        if not summary['drc'].get('executed'):
            broken.append('no DRC record')
        if not summary['netlist_equality'].get('executed') or not summary['netlist_equality'].get('model_schematic_board_equal'):
            broken.append('model, schematic and board netlists are not equal or were not compared')
        if not summary['exports'].get('executed') or summary['exports'].get('status') != 'passed':
            broken.append('manufacturing exports incomplete')
        if broken:
            outcome = 'failed'
            summary['failed_stage'] = 'verify'
            text += broken
        else:
            e, d = summary['erc'], summary['drc']
            for flag, count, words in (('open_connections', d['unconnected_items'], 'connections are not routed'),
                                       ('erc_errors', e['errors'], 'ERC errors'), ('erc_warnings', e['warnings'], 'ERC warnings'),
                                       ('drc_errors', d['errors'], 'DRC errors'), ('drc_warnings', d['warnings'], 'DRC warnings'),
                                       ('schematic_parity', d['schematic_parity_errors'], 'schematic parity findings')):
                if count:
                    reasons.append(flag)
                    text.append(f'{count} {words}' + (f' ({", ".join(sorted(d["by_type"]))})' if flag.startswith('drc_') and d['by_type'] else ''))
            outcome = 'generated_not_clean' if reasons else 'generated_clean'
            if not reasons:
                text.append('every stage ran; no ERC or DRC finding, no open connection, netlists equal, exports complete')
    if (summary.get('routing') or {}).get('counts_depend_on_machine_speed'):
        text.append('the router was stopped by its wall-time limit, so the routing counts depend on the speed of the machine')
    summary.update(outcome=outcome, outcome_exit_code=EXIT[outcome], not_clean_reasons=reasons, reason='; '.join(text))

    listed = [directory / f'{name}.kicad_sch', directory / f'{name}.kicad_pcb', directory / f'{name}.kicad_pro', dru]
    for block in (summary['erc'], summary['drc']):
        if block.get('report'):
            listed.append(_resolve(rq, block['report']))
    if summary['exports'].get('manifest'):
        listed.append(_resolve(rq, summary['exports']['manifest']))
    summary['files'] = [dict(path=rq.rel(p), bytes=p.stat().st_size, sha256=sha(p)) for p in listed if p and p.is_file()]
    times = {s['stage']: s['seconds'] for s in log['stages']}
    summary['wall_time_s'] = dict(times, total=round(sum(times.values()), 1))
    summary['timestamps'] = dict(started_utc=log.get('started_utc'), finished_utc=log.get('finished_utc'))
    return summary


def _resolve(rq, recorded: str) -> Path:
    path = Path(recorded)
    if path.is_absolute():
        return path
    return next((base / path for base in (rq.EXAMPLE, rq.ROOT) if (base / path).exists()), rq.EXAMPLE / path)


def write_summaries(summaries: dict) -> dict:
    """Write DIR/summary_<board>.json for the given boards and DIR/summary.json for every board that has one."""
    from automation.dab_v1 import requirements as rq
    for board, summary in summaries.items():
        (rq.EXAMPLE / f'summary_{board}.json').write_text(json.dumps(summary, indent=2, default=str) + '\n', encoding='utf-8')
    boards = {}
    for board in rq.BOARDS:
        path = rq.EXAMPLE / f'summary_{board}.json'
        if path.is_file():
            boards[board] = json.loads(path.read_text(encoding='utf-8'))
    any_board = next(iter(boards.values()))
    outcome = next(o for o in WORST_FIRST if any(b['outcome'] == o for b in boards.values()))
    total = lambda block, key: sum((b.get(block) or {}).get(key) or 0 for b in boards.values())
    combined = dict(
        schema=SET_SCHEMA, outcome=outcome, outcome_exit_code=EXIT[outcome],
        reason='; '.join(f'{name}: {b["outcome"]}' for name, b in boards.items()),
        boards={name: dict(outcome=b['outcome'], not_clean_reasons=b['not_clean_reasons'], reason=b['reason'], selection_applied=b['selection_applied'],
                           summary=f'summary_{name}.json') for name, b in boards.items()},
        boards_without_summary=[b for b in rq.BOARDS if b not in boards],
        statement=any_board['statement'], tools=any_board['tools'],
        rule_set=dict(id=any_board['rule_set']['id'], requirement_sha256=any_board['rule_set']['requirement_sha256']),
        request=dict(path=any_board['request']['path'], sha256=any_board['request']['sha256']) if any_board.get('request') else None,
        totals=dict(erc_errors=total('erc', 'errors'), erc_warnings=total('erc', 'warnings'), drc_errors=total('drc', 'errors'),
                    drc_warnings=total('drc', 'warnings'), open_connections=total('routing', 'connections_open'),
                    schematic_parity_errors=total('drc', 'schematic_parity_errors'),
                    wall_time_s=round(sum((b.get('wall_time_s') or {}).get('total') or 0 for b in boards.values()), 1)))
    (rq.EXAMPLE / 'summary.json').write_text(json.dumps(combined, indent=2, default=str) + '\n', encoding='utf-8')
    return combined


def call_result(boards: list, summaries: dict) -> tuple[dict, int]:
    """The JSON object of a build/verify call: the board's own summary for one board, a set object for several."""
    if len(boards) == 1:
        summary = summaries[boards[0]]
        return summary, summary['outcome_exit_code']
    outcome = next(o for o in WORST_FIRST if any(summaries[b]['outcome'] == o for b in boards))
    payload = dict(schema=SET_SCHEMA, outcome=outcome, outcome_exit_code=EXIT[outcome],
                   reason='; '.join(f'{b}: {summaries[b]["outcome"]}' for b in boards),
                   boards={b: dict(outcome=summaries[b]['outcome'], not_clean_reasons=summaries[b]['not_clean_reasons'], reason=summaries[b]['reason'],
                                   summary=f'summary_{b}.json') for b in boards}, summary='summary.json')
    failed = [summaries[b].get('failed_stage') for b in boards if summaries[b]['outcome'] == 'failed']
    if failed:
        payload['failed_stage'] = failed[0]
    return payload, EXIT[outcome]


def precheck(project_dir: Path) -> tuple[dict | None, dict]:
    """(refusal or not_executed payload, detection). Decided before any board is touched; creates nothing."""
    from automation.dab_v1 import board_request
    found = detect()
    requirements = Path(project_dir) / 'requirements'
    if not requirements.is_dir():
        return dict(outcome='refused', reason=f'{requirements} does not exist: run "aipe-pcb new-project --project-dir {project_dir}" first'), found
    try:
        from automation.dab_v1 import requirements as rq
        rq.load()
    except board_request.RequestError as error:
        return dict(outcome='refused', reason=str(error)), found
    except Exception as error:  # an invalid requirement set is a refusal with its reason, not a crash
        return dict(outcome='refused', reason=f'the requirement set in {requirements} is not valid: {type(error).__name__}: {error}'), found
    if not found['can_generate_boards']:
        return dict(outcome='not_executed', reason='nothing was generated; missing: ' + '; '.join(found['missing_for_board_generation']),
                    missing_for_board_generation=found['missing_for_board_generation'], tools=found['tools']), found
    return None, found


def build(project_dir: Path, boards: list, stages: list, time_budget: float | None, resume: bool) -> tuple[dict, int]:
    stop, found = precheck(project_dir)
    if stop:
        return stop, EXIT[stop['outcome']]
    budgets = {board: float(time_budget) if time_budget is not None else DEFAULT_TIME_BUDGET_S[board] for board in boards}
    for board in boards:
        print(f'aipe-pcb: {board}: router budget {budgets[board]:g} s of routing (wall time'
              f'{", given by --time-budget" if time_budget is not None else ", the default of this board"}); work budget: none', file=sys.stderr, flush=True)
    summaries = {}
    with contextlib.redirect_stdout(sys.stderr):  # the generators print progress; stdout belongs to the one JSON object
        for board in boards:
            log = run_board(board, stages, budgets[board], resume, found['tools'])
            summaries[board] = board_summary(board, log, found['tools'])
        write_summaries(summaries)
    return call_result(boards, summaries)


def verify(project_dir: Path, boards: list) -> tuple[dict, int]:
    """Run the verification of boards that exist; the earlier stages' entries of the pipeline record are kept."""
    stop, found = precheck(project_dir)
    if stop:
        return stop, EXIT[stop['outcome']]
    from automation.dab_v1 import requirements as rq
    req = rq.load()
    for board in boards:
        if not (rq.EXAMPLE / board / f'{req.board(board)["name"]}.kicad_pcb').is_file():
            return dict(outcome='refused', reason=f'{board} has no board file in {rq.EXAMPLE / board}: run "aipe-pcb build" for it first'), EXIT['refused']
    summaries = {}
    with contextlib.redirect_stdout(sys.stderr):
        for board in boards:
            previous = rq.VERIFICATION / f'pipeline_{board}.json'
            earlier = [s for s in json.loads(previous.read_text(encoding='utf-8'))['stages'] if s['stage'] != 'verify'] if previous.is_file() else []
            log = run_board(board, ['verify'], 0.0, False, found['tools'])
            log['stages'] = earlier + log['stages']
            routed = any(s['stage'] == 'route' and s.get('finished', s['ok'] or (s.get('result') or {}).get('board_saved')) for s in earlier)
            # a verification of a routed board is a full result; of a merely placed board it is a partial one
            log['verify_only'] = routed
            log['stages_requested'] = [s['stage'] for s in log['stages']]
            (rq.VERIFICATION / f'pipeline_{board}.json').write_text(json.dumps(log, indent=2, default=str) + '\n', encoding='utf-8')
            summaries[board] = board_summary(board, log, found['tools'])
        write_summaries(summaries)
    return call_result(boards, summaries)


def stored(project_dir: Path, boards: list | None) -> tuple[dict, int]:
    """Print what verify wrote; runs nothing."""
    project_dir = Path(project_dir)
    if boards is None:
        path = project_dir / 'summary.json'
    elif len(boards) == 1:
        path = project_dir / f'summary_{boards[0]}.json'
    else:
        path = project_dir / 'summary.json'
    if not path.is_file():
        return dict(outcome='refused', reason=f'{path} does not exist: no build or verify has written a summary in this project directory'), EXIT['refused']
    summary = json.loads(path.read_text(encoding='utf-8'))
    return summary, summary['outcome_exit_code']
