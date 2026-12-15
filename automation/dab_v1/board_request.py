"""The board request: what a design run hands to the DAB-V1 board generator.

The requirement files fix the board (floorplan, insulation table, drivers, sensing).  Which SiC MOSFET sits in each
bridge, and at which bus voltage the run operates it, is the result of a design run and arrives as one JSON file,
``requirements/board-request.json`` (schema ``aipe.pcb-agent/board-request/1``, published next to this module as
``schema/board-request-1.schema.json``):

    {"schema": "aipe.pcb-agent/board-request/1",
     "source": {"kind": "aipe-workflows", "run_id": "...", "task_id": "semiconductor-screening", ...},
     "switches": {"primary": {"mpn": "C4MS047120K", "maker": "Wolfspeed", "package": "TO-247-4", "integration": "discrete",
                              "vds_rating_V": 1200, "id_rating_A": 37.0, "dc_bus_V": 800, "device_id": "..."},
                  "secondary": {...}},
     "informative": {"simulated_dc_bus_V": {...}, "currents": {}, "magnetics": {}, "cooling": {}, "insulation": {}}}

When the file exists the requirement loader replaces ``components.switches.<side>`` with it before anything is
generated, so the schematic, the BOM, the design records and the hashed requirement set all carry the requested part.

Refused (``RequestError``; exit code 2 of ``aipe-pcb new-project``), before anything is written:

- a package other than TO-247-4 or ``integration: module``: floorplan, footprint and lead order are for that package;
- ``vds_rating_V`` below the bus voltage of that board's requirement file (plain comparison, no tolerance, no derating
  margin: choosing the margin is the job of the device screening);
- ``dc_bus_V`` (the run's NOMINAL bus voltage) above the bus voltage of that board's requirement file, whose spacing
  classes were made for it;
- a malformed request.

Not derived from the request: the gate-drive network (2 ohm, +15/-4 V), the heat-sink envelope, the track widths and
the spacing classes are requirement-file values; ``REVIEW_ITEMS`` says so in every record.  Everything under
``informative`` is stored and reported as ignored.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
from pathlib import Path

SCHEMA_ID = 'aipe.pcb-agent/board-request/1'
FILE_NAME = 'board-request.json'
SCHEMA_FILE = Path(__file__).resolve().parent / 'schema' / 'board-request-1.schema.json'
SIDES = ('primary', 'secondary')
REQUIRED = ('mpn', 'maker', 'package', 'vds_rating_V', 'dc_bus_V')
RECORDED = ('id_rating_A', 'device_id')
SOURCE_KEYS = ('kind', 'run_id', 'task_id', 'state_id', 'state_sha256', 'dataset_sha256')
# package name (normalised) -> footprint and pin table the DAB-V1 floorplan supports
SUPPORTED = {'TO-247-4': dict(footprint='Package_TO_SOT_THT:TO-247-4_Vertical', pins='1:D:passive 2:S:passive 3:KS:passive 4:G:input')}
REVIEW_ITEMS = (
    'Lead order of the requested device must be drain, source, driver source, gate (the TO-247-4 order the footprint assumes).',
    'Gate resistors, gate voltages and the desaturation threshold are requirement-file values; they were not re-derived for the requested device.',
    'Heat-sink envelope, insulating pad and track widths are requirement-file values; they do not follow the requested device or its losses.',
    'No derating margin was checked: the rating is only required not to be below the bus voltage of the requirement file.',
)
REMOVED_SELECTION = ('requirements/selection.json (schema 1 of release 0.3.0, without voltage ratings) is not read any more. '
                     'Use this instead: write a board request (schema "aipe.pcb-agent/board-request/1", see docs/workflows-interface.md) '
                     'and run "aipe-pcb new-project --project-dir DIR --request REQUEST.json", or "--from-workflows RUN_DIR".')


class RequestError(ValueError):
    """The request is refused; the message is the reason given to the caller."""


def normalise_package(text: str) -> str:
    """'TO-247-4', 'TO247-4L', 'to-247 4 lead' -> 'TO-247-4'; anything else is returned stripped."""
    t = re.sub(r'[\s_]+', '-', str(text).strip().upper())
    if re.fullmatch(r'TO-?247-?4(-?L(EAD)?)?', t):
        return 'TO-247-4'
    return str(text).strip()


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value and abs(value) != float('inf')


def validate(request) -> None:
    """Shape of the request (what the JSON Schema states); raises RequestError with the first problem."""
    if not isinstance(request, dict):
        raise RequestError('the board request must be a JSON object')
    if request.get('schema') != SCHEMA_ID:
        hint = f' {REMOVED_SELECTION}' if request.get('schema') == 1 else ''
        raise RequestError(f'the board request must have "schema": "{SCHEMA_ID}" (found {request.get("schema")!r}).{hint}')
    source = request.get('source')
    if not isinstance(source, dict) or not isinstance(source.get('kind'), str) or not source['kind']:
        raise RequestError('the board request lacks "source.kind" (who wrote it, e.g. "aipe-workflows" or "manual")')
    switches = request.get('switches')
    if not isinstance(switches, dict) or not switches:
        raise RequestError(f'the board request "switches" must give at least one of {SIDES}')
    if set(switches) - set(SIDES):
        raise RequestError(f'the board request names the side(s) {sorted(set(switches) - set(SIDES))}; only {SIDES} exist')
    for side, chosen in switches.items():
        if not isinstance(chosen, dict):
            raise RequestError(f'switches.{side} must be an object')
        for key in ('mpn', 'maker', 'package'):
            if not isinstance(chosen.get(key), str) or not chosen[key].strip():
                raise RequestError(f'switches.{side} lacks "{key}" (a non-empty string)')
        for key in ('vds_rating_V', 'dc_bus_V'):
            if not _number(chosen.get(key)) or chosen[key] <= 0:
                raise RequestError(f'switches.{side} lacks "{key}" (a positive number of volts)'
                                   + ('; dc_bus_V is the NOMINAL bus voltage of the run, not a simulated value' if key == 'dc_bus_V' else ''))
        if chosen.get('id_rating_A') is not None and not _number(chosen['id_rating_A']):
            raise RequestError(f'switches.{side}.id_rating_A must be a number')
        for key in ('integration', 'device_id'):
            if chosen.get(key) is not None and not isinstance(chosen[key], str):
                raise RequestError(f'switches.{side}.{key} must be a string')
    if 'informative' in request and not isinstance(request['informative'], dict):
        raise RequestError('"informative" must be an object')


def bus_voltages(constraints: dict) -> dict:
    """side -> (board name, bus voltage of that board's requirement file)."""
    out = {}
    for board, entry in constraints['boards'].items():
        if entry.get('side') in SIDES:
            out[entry['side']] = (board, entry['bus_voltage_V'])
    return out


def check(request: dict, constraints: dict) -> dict:
    """Everything that can refuse a request; returns side -> dict(board, package, requirement_bus_V). Changes nothing."""
    validate(request)
    buses = bus_voltages(constraints)
    checked = {}
    for side, chosen in request['switches'].items():
        package = normalise_package(chosen['package'])
        if package not in SUPPORTED or str(chosen.get('integration') or 'discrete').strip().lower() == 'module':
            raise RequestError(
                f'switches.{side}: {chosen["mpn"]} is in package {chosen["package"]!r} (integration {chosen.get("integration")!r}); the '
                f'DAB-V1 boards are laid out for discrete {sorted(SUPPORTED)} devices only. Another discrete package or a power module '
                'needs a different floorplan (for a module: gate-driver and control boards, with the power stage on busbars), not this board.')
        board, bus = buses[side]
        if chosen['vds_rating_V'] < bus:
            raise RequestError(f'switches.{side}: {chosen["mpn"]} is rated {chosen["vds_rating_V"]} V, below the {bus} V bus of the '
                               f'{board} requirement file; a board for that bus is not built with it.')
        if chosen['dc_bus_V'] > bus:
            raise RequestError(f'switches.{side}: the run asks for a {chosen["dc_bus_V"]} V bus, above the {bus} V bus the {board} '
                               'requirement file and its spacing classes were made for; a requirement set for the higher voltage is needed.')
        checked[side] = dict(board=board, package=package, requirement_bus_V=bus)
    return checked


def fields(request: dict) -> tuple[list, list]:
    """(fields used, fields ignored) as dotted paths, for the summaries."""
    used, ignored = ['schema'], []
    for key in sorted(request.get('source') or {}):
        (used if key in SOURCE_KEYS else ignored).append(f'source.{key}')
    for side in SIDES:
        for key in sorted((request.get('switches') or {}).get(side) or {}):
            (used if key in REQUIRED + RECORDED + ('integration',) else ignored).append(f'switches.{side}.{key}')
    for key in sorted(request.get('informative') or {}):
        ignored.append(f'informative.{key}')
    ignored += sorted(k for k in request if k not in ('schema', 'source', 'switches', 'informative'))
    return used, ignored


def apply(components: dict, request: dict, constraints: dict) -> dict:
    """Check the request, then replace the switch entries of ``components`` in place; return the record of what was applied."""
    checked = check(request, constraints)
    applied = {}
    for side, chosen in request['switches'].items():
        package, previous = checked[side]['package'], components['switches'][side]
        components['switches'][side] = dict(
            mpn=chosen['mpn'].strip(), maker=chosen['maker'].strip(),
            source=f'board request ({request["source"]["kind"]}), device {chosen.get("device_id") or "without an identifier"}',
            rating=f'{package}; {chosen["vds_rating_V"]:g} V'
                   + (f', {chosen["id_rating_A"]:g} A' if chosen.get('id_rating_A') is not None else '') + ' as given by the board request',
            footprint=SUPPORTED[package]['footprint'], pins=SUPPORTED[package]['pins'],
            verification=f'board request: chosen by {json.dumps(request["source"], sort_keys=True)}; '
                         'lead order assumed to be the TO-247-4 order of the footprint - confirm against the datasheet')
        applied[side] = dict(mpn=chosen['mpn'].strip(), maker=chosen['maker'].strip(), package=package, replaced=previous.get('mpn'),
                             board=checked[side]['board'], vds_rating_V=chosen['vds_rating_V'], id_rating_A=chosen.get('id_rating_A'),
                             dc_bus_V=chosen['dc_bus_V'], requirement_bus_V=checked[side]['requirement_bus_V'],
                             device_id=chosen.get('device_id'), derating_margin_checked=False)
    used, ignored = fields(request)
    return dict(schema=SCHEMA_ID, source=copy.deepcopy(request['source']), switches=applied, sides_not_requested=[s for s in SIDES if s not in applied],
                fields_used=used, fields_ignored=ignored, review_items=list(REVIEW_ITEMS))


def _read_json(path: Path, what: str):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise RequestError(f'{what} not found: {path}') from None
    except (OSError, ValueError) as error:
        raise RequestError(f'{what} could not be read ({path}): {error}') from None


def from_workflows_run(run_dir: Path) -> dict:
    """Board request from the records of an AIPE-Workflows run directory.

    Devices come from ``tasks/semiconductor-screening/envelope.json`` (``<side>_selected``, never
    ``<side>_top_ranked_overall``, which may be a module), the nominal bus voltages from
    ``tasks/requirements/envelope.json``.  A simulated bus voltage is passed on as informative only and is never used
    in place of a missing nominal one.
    """
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise RequestError(f'--from-workflows takes the directory of a run (with tasks/semiconductor-screening/envelope.json and '
                           f'tasks/requirements/envelope.json), not a file: {run_dir}. Use this instead of the envelope path of release 0.3.0: '
                           'the run directory itself, or write a board request and pass it with --request.')
    screening = _read_json(run_dir / 'tasks' / 'semiconductor-screening' / 'envelope.json', 'the semiconductor-screening record of the run')
    out = screening.get('outputs') or {}
    nominal_path = run_dir / 'tasks' / 'requirements' / 'envelope.json'
    unavailable = ('the nominal bus voltage of the run is not available ({}); it is never replaced by a simulated value. '
                   'Write a board request with dc_bus_V for each side and pass it with --request instead.')
    if not nominal_path.is_file():
        raise RequestError(unavailable.format(f'no requirements record at {nominal_path}'))
    ports = (_read_json(nominal_path, 'the requirements record of the run').get('outputs') or {}).get('requirements') or {}
    nominal = dict(primary=ports.get('input_voltage_V'), secondary=ports.get('output_voltage_V'))
    switches, simulated = {}, {}
    for side in SIDES:
        chosen = out.get(f'{side}_selected')
        if not chosen:
            continue
        if not _number(nominal[side]):
            key = 'input_voltage_V' if side == 'primary' else 'output_voltage_V'
            raise RequestError(unavailable.format(f'outputs.requirements.{key} is missing in {nominal_path}'))
        missing = [k for k in ('part_number', 'manufacturer', 'package', 'vds_rating_V') if chosen.get(k) is None]
        if missing:
            raise RequestError(f'outputs.{side}_selected of the screening record lacks {missing}')
        switches[side] = dict(mpn=chosen['part_number'], maker=chosen['manufacturer'], package=chosen['package'],
                              integration=chosen.get('integration'), vds_rating_V=chosen['vds_rating_V'], id_rating_A=chosen.get('id_rating_A'),
                              dc_bus_V=nominal[side], device_id=out.get(f'{side}_device_id') or chosen.get('canonical_id'))
        bus = (out.get(f'{side}_loss_evaluation') or {}).get('dc_bus_voltage_V')
        if bus is not None:
            simulated[side] = bus
    if not switches:
        raise RequestError('the screening record has no primary_selected / secondary_selected output')
    run_record = run_dir / 'run.json'
    run_id = _read_json(run_record, 'run.json').get('run_id') if run_record.is_file() else None
    return dict(schema=SCHEMA_ID,
                source=dict(kind='aipe-workflows', run_id=run_id, task_id=screening.get('task_id'), state_id=screening.get('source_state_id'),
                            state_sha256=screening.get('source_state_sha256'), dataset_sha256=out.get('dataset_sha256')),
                switches=switches,
                informative=dict(simulated_dc_bus_V=simulated, currents={}, magnetics={}, cooling={}, insulation={}))


def template_dir() -> Path:
    from automation.dab_v1 import requirements as rq
    example = rq.ROOT / 'examples/dab-10kw/requirements'
    return example if example.is_dir() else rq.TEMPLATE  # an installed wheel has no examples/: use the packaged copy


def prepare_project(project_dir: Path, request_bytes: bytes | None = None, template: Path | None = None) -> dict:
    """Write ``project_dir/requirements`` (the requirement files and, when given, the request, byte for byte).

    The request is checked against the requirement files BEFORE anything is created, so a refusal leaves no trace.
    Returns dict(requirements=path, request_sha256, applied=record or None, rule_set={file: sha256}).
    """
    from automation.dab_v1 import requirements as rq
    template = Path(template) if template else template_dir()
    request = None
    if request_bytes is not None:
        try:
            request = json.loads(request_bytes.decode('utf-8'))
        except ValueError as error:
            raise RequestError(f'the board request is not valid JSON: {error}') from None
        check(request, rq.load_yaml(template / 'design_constraints.yaml'))
    target = Path(project_dir) / 'requirements'
    if (target / 'selection.json').is_file():  # a file of the caller's: refused, not deleted
        raise RequestError(f'{target / "selection.json"} exists. {REMOVED_SELECTION}')
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(template.iterdir()):
        if path.suffix == '.yaml':
            shutil.copy2(path, target / path.name)
    if request_bytes is not None:
        (target / FILE_NAME).write_bytes(request_bytes)
    elif (target / FILE_NAME).is_file():
        (target / FILE_NAME).unlink()  # a project without a request must not inherit the request of an earlier call
    loaded = rq.Requirements(target)
    return dict(requirements=target, request=request,
                request_sha256=hashlib.sha256(request_bytes).hexdigest() if request_bytes is not None else None, applied=loaded.selection,
                rule_set={p.stem: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.glob('*.yaml'))})
