"""Device selection of a design run applied to the DAB-V1 boards.

The requirement files fix the board (floorplan, insulation table, drivers, sensing).  Which SiC MOSFET sits in each
bridge is the result of a design run, so it can be supplied separately as ``requirements/selection.json``:

    {"schema": 1,
     "source": {"kind": "aipe-workflows", "run": "...", "task": "semiconductor-screening"},
     "switches": {"primary":   {"mpn": "C4MS047120K", "maker": "Wolfspeed", "package": "TO-247-4",
                                "rth_jc_K_per_W": 0.635, "source": "..."},
                  "secondary": {...}}}

When the file exists the loader replaces ``components.switches.<side>`` with it before anything is generated, so the
schematic, the BOM, the design records and the hashed requirement set of the run all carry the selected part.

What follows the selection and what does not.  The board is laid out for discrete TO-247-4 devices with the lead
order drain, source, driver source, gate (``SUPPORTED``); a selection in that package changes the part on the board
and nothing in the copper.  Any other package or a power module needs another floorplan and is refused here with
the reason, instead of producing a board for a part that does not fit it.  The gate-drive network (2 ohm, +15/-4 V),
the heat-sink envelope and the track widths are requirement-file values and are NOT re-derived from the selected
device: they are listed in the returned record as review items.

    python -m automation.dab_v1.selection --from-workflows <run>/tasks/semiconductor-screening/envelope.json \\
        --project-dir <new project directory>
    AIPE_DAB_PROJECT_DIR=<new project directory> python -m automation.dab_v1.pipeline --board primary-power

The first command copies the requirement files of the repository's example into the new project directory and writes
its ``selection.json``; the second generates the boards there.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import shutil
from pathlib import Path

SIDES = ('primary', 'secondary')
# package name (normalised) -> footprint and pin table the DAB-V1 floorplan supports
SUPPORTED = {'TO-247-4': dict(footprint='Package_TO_SOT_THT:TO-247-4_Vertical', pins='1:D:passive 2:S:passive 3:KS:passive 4:G:input')}
REVIEW_ITEMS = (
    'Lead order of the selected device must be drain, source, driver source, gate (the TO-247-4 order the footprint assumes).',
    'Gate resistors, gate voltages and the desaturation threshold are requirement-file values; they were not re-derived for the selected device.',
    'Heat-sink envelope, insulating pad and track widths are requirement-file values; they do not follow the selected device or its losses.',
)


class SelectionError(ValueError):
    pass


def normalise_package(text: str) -> str:
    """'TO-247-4', 'TO247-4L', 'to-247 4 lead' -> 'TO-247-4'; anything else is returned stripped."""
    t = re.sub(r'[\s_]+', '-', str(text).strip().upper())
    if re.fullmatch(r'TO-?247-?4(-?L(EAD)?)?', t):
        return 'TO-247-4'
    return str(text).strip()


def apply(components: dict, selection: dict) -> dict:
    """Replace the switch entries of ``components`` in place; return the record of what was applied."""
    if not isinstance(selection, dict) or selection.get('schema') != 1:
        raise SelectionError('selection.json must be an object with "schema": 1')
    switches = selection.get('switches')
    if not isinstance(switches, dict) or not switches or set(switches) - set(SIDES):
        raise SelectionError(f'selection.json "switches" must name one or both of {SIDES}')
    applied = {}
    for side, chosen in switches.items():
        for key in ('mpn', 'maker', 'package'):
            if not chosen.get(key):
                raise SelectionError(f'selection.json switches.{side} lacks "{key}"')
        package = normalise_package(chosen['package'])
        if package not in SUPPORTED:
            raise SelectionError(
                f'switches.{side}: {chosen["mpn"]} is in package {chosen["package"]!r}; the DAB-V1 boards are laid out for '
                f'{sorted(SUPPORTED)} only. Another discrete package or a power module needs a different floorplan '
                '(for a module: gate-driver and control boards, with the power stage on busbars), not this board.')
        previous = components['switches'][side]
        entry = dict(mpn=str(chosen['mpn']), maker=str(chosen['maker']),
                     source=str(chosen.get('source') or 'not given by the selection'),
                     rating=str(chosen.get('rating') or f'{package}; ratings as recorded by the selecting run'),
                     footprint=SUPPORTED[package]['footprint'], pins=SUPPORTED[package]['pins'],
                     verification=f'selection: chosen by {json.dumps(selection.get("source") or "an external run", sort_keys=True)}; '
                                  'lead order assumed to be the TO-247-4 order of the footprint - confirm against the datasheet')
        for key in ('qg_nC_typ', 'rth_jc_K_per_W'):
            if chosen.get(key) is not None:
                entry[key] = float(chosen[key])
        components['switches'][side] = entry
        applied[side] = dict(mpn=entry['mpn'], maker=entry['maker'], package=package, replaced=previous.get('mpn'))
    return dict(source=copy.deepcopy(selection.get('source')), switches=applied, review_items=list(REVIEW_ITEMS))


def from_workflows(envelope: dict) -> dict:
    """selection.json content from the envelope of AIPE-Workflows' ``semiconductor-screening`` task."""
    out = envelope.get('outputs') or {}
    switches = {}
    for side in SIDES:
        chosen = out.get(f'{side}_selected')
        if not chosen:
            continue
        switches[side] = dict(mpn=chosen['part_number'], maker=chosen['manufacturer'], package=chosen['package'],
                              rth_jc_K_per_W=out.get(f'{side}_rth_jc_K_per_W'),
                              source=f'AIPE-Semiconductor-Database record {chosen.get("canonical_id")}',
                              rating=f'{chosen["package"]}; {chosen.get("id_rating_A")} A rating as recorded in AIPE-Semiconductor-Database')
    if not switches:
        raise SelectionError('the envelope has no primary_selected / secondary_selected output')
    return dict(schema=1, source=dict(kind='aipe-workflows', task=envelope.get('task_id'), state=envelope.get('source_state_id'),
                                      state_sha256=envelope.get('source_state_sha256'), dataset_sha256=out.get('dataset_sha256')),
                switches=switches)


def prepare_project(project_dir: Path, selection: dict, template: Path | None = None) -> Path:
    """Copy the requirement files into ``project_dir/requirements`` and write selection.json; validates by loading."""
    from automation.dab_v1 import requirements as rq
    if template is None:
        example = rq.ROOT / 'examples/dab-10kw/requirements'
        template = example if example.is_dir() else rq.TEMPLATE  # an installed wheel has no examples/: use the packaged copy
    template = Path(template)
    target = Path(project_dir) / 'requirements'
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(template.iterdir()):
        if path.suffix in ('.yaml', '.md') or path.name in ('baseline.json', 'source_manifest.json'):
            shutil.copy2(path, target / path.name)
    (target / 'selection.json').write_text(json.dumps(selection, indent=2) + '\n', encoding='utf-8')
    rq.Requirements(target)  # raises on an unsupported selection before any board is generated
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--from-workflows', type=Path, help='envelope.json of the semiconductor-screening task of an AIPE-Workflows run')
    source.add_argument('--selection', type=Path, help='a selection.json written by hand or by another tool')
    parser.add_argument('--project-dir', type=Path, required=True, help='directory that receives requirements/ and later the generated boards')
    args = parser.parse_args(argv)
    from automation.dab_v1 import selection as module  # one class identity when this file runs as __main__
    try:
        selection = (module.from_workflows(json.loads(args.from_workflows.read_text(encoding='utf-8'))) if args.from_workflows
                     else json.loads(args.selection.read_text(encoding='utf-8')))
        target = module.prepare_project(args.project_dir, selection)
    except module.SelectionError as error:
        print(f'selection refused: {error}')
        return 2
    print(json.dumps(dict(project_dir=str(Path(args.project_dir).resolve()), requirements=str(target),
                          switches={s: v['mpn'] for s, v in selection['switches'].items()},
                          next=f'AIPE_DAB_PROJECT_DIR={Path(args.project_dir).resolve()} python -m automation.dab_v1.pipeline --board <board>'), indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
