# Interface for a design run (draft contract for 0.4.0)

Status: **draft, not implemented**. This document proposes the command-line contract by which another program
(AIPE-Workflows first) gets boards for its own design run: from an installed package, into a directory the caller
names, without a checkout. Every section says what today's code (v0.3.0) already does and what has to change. Nothing
here is promised until both sides have agreed and 0.4.0 implements it.

The words used for a result are fixed here and in the JSON: **not executed**, **refused**, **failed**,
**generated with open connections or findings**, **generated clean**. A board with open connections is never a pass.

## 1. What the caller needs installed

| Need | For | Today (0.3.0) |
|---|---|---|
| the wheel (`pip install "aipe-pcb-agent @ git+...@v0.4.0"`) | every command | works for `self-test`, `describe`, `doctor`, `new-project` only |
| KiCad 10 with `kicad-cli` and its Python with `pcbnew` | `build`, `verify` | needed; found through `AIPE_KICAD_CLI`, `PATH` or the usual install folders |
| numpy in KiCad's Python | placement and routing | present in the Ubuntu packages CI uses; not checked by `doctor` today |
| a checkout | nothing in this contract | **needed today** for `build` and `verify`, see section 8 |

`knowledge/` is not read by the board generators (checked: no module on the DAB path refers to it) and is not part of
this contract. What the generators read: the ten requirement YAML files, the optional `selection.json`, KiCad's own
symbol and footprint libraries from the KiCad installation, and the package's Python code.

## 2. Commands

All commands take `--project-dir DIR`. They read `DIR/requirements/` and write only below `DIR`. `BOARD` is
`primary-power`, `secondary-power` or `control`; `--board all` means the three in that order. Every command prints one
JSON object on stdout as its last output and uses the exit codes of section 5.

| Command | Does | Writes |
|---|---|---|
| `aipe-pcb new-project --project-dir DIR [--from-workflows ENVELOPE \| --selection FILE]` | requirement set for a run; validates it; applies and records the selection | `DIR/requirements/*.yaml`, `DIR/requirements/selection.json` |
| `aipe-pcb build --project-dir DIR --board BOARD\|all [--time-budget S] [--stages ...] [--resume]` | schematic and libraries, ERC, placement, pours, routing; then `verify` | `DIR/<board>/` (KiCad project), `DIR/design/`, `DIR/pcb/`, plus everything `verify` writes |
| `aipe-pcb verify --project-dir DIR --board BOARD\|all` | ERC, DRC with schematic parity and refilled zones, netlist equality, routing completeness, exports, layout records; writes the summaries | `DIR/verification/`, `DIR/manufacturing/<board>/`, `DIR/summary_<board>.json`, `DIR/summary.json` |
| `aipe-pcb summary --project-dir DIR [--board BOARD\|all]` | prints the stored summary; runs nothing | nothing |
| `aipe-pcb doctor [--require-kicad]`, `aipe-pcb describe`, `aipe-pcb self-test` | as in 0.3.0 | nothing |

Today: `new-project` exists as specified. `build`, `verify` and `summary` do not exist under these names; their work is
done by `python -m automation.dab_v1.pipeline --board B` (one board per call, stages `schematic, floorplan, copper,
route, verify`) and `python -m automation.dab_v1.ci_gate --board B`, both from a checkout, with the project directory
given by the environment variable `AIPE_DAB_PROJECT_DIR` instead of an option.

## 3. The selection

### What is read today

`new-project --from-workflows ENVELOPE` reads these fields of the `semiconductor-screening` task envelope and nothing
else:

| Field | Used for |
|---|---|
| `outputs.primary_selected.part_number`, `.manufacturer`, `.package` | the four bridge MOSFETs of the primary board |
| `outputs.secondary_selected.part_number`, `.manufacturer`, `.package` | the four bridge MOSFETs of the secondary board |
| `outputs.primary_rth_jc_K_per_W`, `outputs.secondary_rth_jc_K_per_W` | recorded on the part, not used for any geometry |
| `outputs.<side>_selected.canonical_id`, `.id_rating_A` | recorded as source and rating text |
| `task_id`, `source_state_id`, `source_state_sha256`, `outputs.dataset_sha256` | recorded as the selection's provenance |

One side may be absent; that board then keeps the device of the requirement file.

### What is refused

Exit code 2, nothing written, first line on stdout `selection refused: <reason>`:

- a package other than TO-247-4 (spellings `TO-247-4`, `TO247-4`, `TO-247-4L`, `TO247 4 lead` are accepted), including
  every power module: the floorplan, the footprint and the lead order are for that package only. The message says so
  and that a module needs gate-driver and control boards, not this board;
- a selection without `schema: 1`, without `switches`, naming a side other than `primary`/`secondary`, or lacking
  `mpn`, `maker` or `package`;
- an envelope with neither `primary_selected` nor `secondary_selected`.

Not checked today and to be added in 0.4.0: that the device's voltage rating covers the bus of its board. The envelope
field read for it has to be agreed (the trimmed envelope we hold carries a current rating but no voltage rating).

### What does not follow the run

These stay requirement-file values whatever the run computed. They are listed in every summary under
`not_driven_by_the_run`, so that a reader of the result cannot take the board for more than it is:

- track and pour widths, via counts (no current from the run is read);
- gate resistors, gate voltages, desaturation threshold;
- clearance and creepage classes (the bus voltages of the requirement file are used: 800 V and 400 V);
- the heat sink (a clip-on envelope per device pair; the run's heat sink is a different mechanical arrangement) and
  mounting;
- the transformer and inductor (off-board, connected at terminals: no footprint from CAD is read);
- board outline, stack-up, part count, controller, sensing, connectors.

## 4. Summaries

`DIR/summary_<board>.json` per board and `DIR/summary.json` for the set, written by `verify` (and therefore by
`build`). Proposed schema, `schema: "aipe.pcb-agent/board-summary/1"` (the numbers in the example are illustrative):

```json
{
  "schema": "aipe.pcb-agent/board-summary/1",
  "board": "primary-power",
  "outcome": "generated_open",
  "outcome_exit_code": 4,
  "statement": {
    "is": "A CAD statement about the generated files under the recorded rule set: ERC and DRC counts, pad/net equality, export hashes.",
    "is_not": "Not a statement that the board is correct, complete or manufacturable. Nothing was fabricated, energised or measured."
  },
  "tools": {"aipe_pcb_agent": "0.4.0", "kicad": "10.0.8", "python": "3.12.3", "pcbnew": "10.0.8", "numpy": "1.26.4"},
  "inputs": {
    "requirement_sha256": {"components": "...", "design_constraints": "...", "selection": "..."},
    "selection": {"source": {"kind": "aipe-workflows", "task": "semiconductor-screening", "state_sha256": "..."},
                  "switches": {"primary": {"mpn": "C4MS047120K", "package": "TO-247-4", "replaced": "C3M0075120K"}}},
    "not_driven_by_the_run": ["track and pour widths", "gate drive network", "spacing classes", "heat sink", "magnetics", "outline and stack-up"]
  },
  "erc": {"executed": true, "errors": 0, "warnings": 0, "excluded": 0, "report": "verification/erc/<stamp>/erc.json", "report_sha256": "..."},
  "drc": {"executed": true, "errors": 0, "warnings": 18, "excluded": 0, "by_type": {"track_dangling": 18},
          "schematic_parity_errors": 0, "report": "verification/drc/<stamp>/drc.json", "report_sha256": "..."},
  "routing": {"connections_total": 1203, "connections_open": 26, "open_nets": ["BIAS_ENF", "VEEA_BL"],
              "tracks": 2501, "vias": 436, "pours": 22, "time_budget_s": 2700, "time_budget_reached": false},
  "netlist_equality": {"executed": true, "model_schematic_board_equal": true, "schematic_mismatches": 0, "board_mismatches": 0},
  "exports": {"executed": true, "status": "passed"},
  "files": [{"path": "primary-power/dab-primary.kicad_pcb", "bytes": 3195827, "sha256": "..."}],
  "wall_time_s": {"schematic": 6.2, "floorplan": 57.7, "copper": 0.1, "route": 1006.7, "verify": 840.0, "total": 1911.0},
  "started_utc": "...", "finished_utc": "..."
}
```

`summary.json` for the set: `schema: "aipe.pcb-agent/set-summary/1"`, the same `statement`, `tools` and `inputs`, a
`boards` object with each board's `outcome` and the path of its summary, `outcome` = the worst board outcome, and
`totals` (ERC errors, DRC errors, open connections, parity errors, wall time). A JSON Schema file for both ships in the
package and `describe` names it.

Today: `verification/summary_<board>.json` exists with other field names and holds ERC finding count (not split by
severity), DRC counts by category and by `category:type:severity`, routing counts with `unresolved`, netlist equality,
export status and requirement hashes. Missing today: tool versions, the `outcome` field, the `statement` (a `scope`
sentence exists), per-file hashes in one list (they are in `manufacturing/<board>/export-manifest.json` for exports
only), total wall time per board (stage times are in `verification/pipeline_<board>.json`), `connections_total`, and
any set-level summary.

## 5. Telling the outcomes apart

One vocabulary, in the exit code of `build` and `verify` and in `outcome`:

| Outcome | Exit | Meaning | Summary written |
|---|---|---|---|
| `generated_clean` | 0 | every stage ran; ERC 0 errors; DRC 0 errors; 0 open connections; parity 0; netlists equal; exports complete | yes |
| `refused` | 2 | the selection or the requirement set was refused before anything was generated | no; reason on stdout |
| `not_executed` | 3 | KiCad 10 or its Python with `pcbnew` and numpy was not found; nothing was generated | set summary only, `outcome: not_executed`, with what is missing |
| `generated_open` | 4 | every stage ran and the records are consistent, but connections are open or ERC/DRC report findings | yes, with the counts |
| `failed` | 1 | a stage crashed, timed out, or left inconsistent records (netlists differ, exports incomplete, a summary missing) | yes when `verify` got that far, with `failed_stage` and the log tail |

For `--board all` the exit code is that of the worst board in the order failed > not_executed > generated_open >
generated_clean; each board's own outcome is in `summary.json`. Warnings alone (for example DRC warnings without open
connections) do not leave `generated_clean` only if both sides agree on which warning types are acceptable; until then
any DRC or ERC finding of any severity gives `generated_open`. Today's boards would all report `generated_open`.

Today: the pipeline exits 1 for both a crashed stage and open connections; `ci_gate` tells them apart (exit 1 for a
broken run, 0 with a warning for open connections, 1 with `--require-routed`). KiCad absent raises
`FileNotFoundError` with a traceback. None of this is the table above yet.

## 6. Time, resuming, determinism

Measured, DAB example, router time box 2700 s:

| Board | GitHub runner (ubuntu-24.04, KiCad 10.0.8), whole pipeline | Workstation (Windows, KiCad 10.0.6), routing only |
|---|---|---|
| primary-power | 37 min | 1161 s |
| secondary-power | 37 min | 1189 s |
| control | 49 min (router stopped by the time box) | 2714 s (router stopped by the time box) |

On the runner a power board spends about 1 min before routing, 17 min routing and the rest in verification and
exports. The three boards are independent and can run in parallel jobs. `--stages schematic,floorplan` (schematic,
ERC, placement) takes about 3 min and is enough to show that a selection reached the board.

Resuming: a board is built stage by stage and every stage reads the files of the one before, so `--stages` can restart
from any completed stage (today, and as `--resume` in the contract: skip stages whose outputs exist and whose input
hashes match). There is no resume inside the routing stage: a router checkpoint board is written after each router
phase, as a debugging aid only.

Determinism, as observed: the same requirement files give the same schematic bytes and the same placement. Routing
gives the same copper item for item on the same machine speed (the power boards reproduced a Windows result exactly on
Linux: 2501/2598 tracks, 436/449 vias, 26/23 open), but **not** byte-identical board files: KiCad assigns fresh random
identifiers to tracks, vias and zones on every run, and reports and manifests carry timestamps and absolute paths. The
control board is **not** reproducible across machines today: its router reaches the time box, so a slower machine
routes less (24 open connections on the workstation, 61 on the runner). A caller must therefore compare counts and
the hashed inputs, not file bytes, and must treat the control board's open-connection count as machine-dependent
until the time box no longer binds.

## 7. Where files go

Everything under the caller's `DIR`:

```
DIR/requirements/            inputs (written by new-project)
DIR/<board>/                 KiCad project: .kicad_pro, .kicad_sch (hierarchical), .kicad_pcb, .kicad_dru, libraries/
DIR/design/  DIR/pcb/        model, floorplan, routing plan and router report records
DIR/verification/            erc/<stamp>/, drc/<stamp>/ (kicad-cli reports and run manifests), circuit_checks/, engineering_checks/
DIR/manufacturing/<board>/   Gerbers, drill, BOM, placement, STEP, PDFs, netlist, export-manifest.json
DIR/summary_<board>.json  DIR/summary.json
DIR/.work/                   router checkpoints and scratch files (contract: may be deleted by the caller)
```

Today two things are written outside the project directory, under the repository root: router checkpoints
(`.aipe/dab/checkpoints/`) and a scratch copper record (`.aipe/dab/copper_<board>.json`). The per-board summaries are
under `verification/`, not at the top.

## 8. What today's code cannot honour, and what it takes

1. **No checkout.** The placement, routing and two verification steps run under KiCad's own Python, started with the
   repository root as working directory so that `import automation` resolves. From a wheel in a virtual environment
   that interpreter does not see the package. Needed: pass the package location to the child interpreter
   (`PYTHONPATH`), stop using the repository root as working directory, and call the helper scripts as modules. The
   requirement template already ships in the wheel.
2. **Writes outside the project directory.** The two `.aipe` paths of section 7 move to `DIR/.work/`.
3. **Commands and exit codes.** `build`, `verify`, `summary` and the outcome table of section 5 are new; today's
   pipeline cannot distinguish `failed` from `generated_open` by exit code, and reports a missing KiCad as a traceback.
4. **Summary content.** Tool versions, outcome, statement, file list, totals and the set summary are new; ERC counts
   by severity need the report parsed (the DRC side already is).
5. **Voltage-rating check of the selection.** Not done; needs a field from the caller.
6. **The control board's machine dependence.** Not solved by this contract. Options: a larger time box for that
   board, or reporting `time_budget_reached: true` (in the proposed summary) so the caller can see why counts differ.
7. **Package name.** `aipe_pcb` becomes the import name in 0.4.0, with `automation` kept as a compatibility package
   for two releases; the commands above do not depend on the import name.

Not in this contract: finishing the routing, any layout-quality claim, boards for other topologies or packages.
