# Interface for a design run (draft contract for 0.4.0)

Status: **draft, not implemented**. This document proposes the command-line contract by which another program
(AIPE-Workflows first) gets boards for its own design run: from an installed package, into a directory the caller
names, without a checkout. Every section says what today's code (v0.3.0) already does and what has to change. Nothing
here is promised until both sides have agreed and 0.4.0 implements it.

The words used for a result are fixed here and in the JSON: `verified_clean`, `open_connections`, `findings`,
`refused`, `not_executed`, `failed` (section 5). Only `verified_clean` is a pass; a board with open connections never
looks like one.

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
| `aipe-pcb new-project --project-dir DIR [--request REQUEST.json \| --from-workflows ENVELOPE.json]` | requirement set for a run; validates the request; applies and records it | `DIR/requirements/*.yaml`, `DIR/requirements/board-request.json` (the request as consumed), `DIR/requirements/selection.json` |
| `aipe-pcb build --project-dir DIR --board BOARD\|all [--time-budget S] [--stages ...] [--resume]` | schematic and libraries, ERC, placement, pours, routing; then `verify` | `DIR/<board>/` (KiCad project), `DIR/design/`, `DIR/pcb/`, plus everything `verify` writes |
| `aipe-pcb verify --project-dir DIR --board BOARD\|all` | ERC, DRC with schematic parity and refilled zones, netlist equality, routing completeness, exports, layout records; writes the summaries | `DIR/verification/`, `DIR/manufacturing/<board>/`, `DIR/summary_<board>.json`, `DIR/summary.json` |
| `aipe-pcb summary --project-dir DIR [--board BOARD\|all]` | prints the stored summary; runs nothing | nothing |
| `aipe-pcb doctor [--require-kicad]`, `aipe-pcb describe`, `aipe-pcb self-test` | as in 0.3.0 | nothing |

Each board is built from `DIR/requirements/` alone: no board reads another board's output, so one call per board, in
any order or in parallel jobs on separate copies of `DIR`, gives the same boards as `--board all`. Two calls must not
write into the same `DIR` at the same time (they share `verification/` and `summary.json`).

Today: `new-project` exists with `--from-workflows` and `--selection`; the board request of section 3 does not. `build`, `verify` and `summary` do not exist under these names; their work is
done by `python -m automation.dab_v1.pipeline --board B` (one board per call, stages `schematic, floorplan, copper,
route, verify`) and `python -m automation.dab_v1.ci_gate --board B`, both from a checkout, with the project directory
given by the environment variable `AIPE_DAB_PROJECT_DIR` instead of an option.

## 3. The board request

The input of a design run is one JSON file whose schema this repository publishes: the **board request**,
`schema: "aipe.pcb-agent/board-request/1"`. The caller writes it; `new-project --request` consumes it, stores it
unchanged as `DIR/requirements/board-request.json`, and every summary echoes its SHA-256 together with the list of
fields that were used and the list that were ignored. `--from-workflows ENVELOPE.json` stays as a convenience that
converts a `semiconductor-screening` envelope into a board request and then does the same; the envelope layout is not
the contract.

```json
{
  "schema": "aipe.pcb-agent/board-request/1",
  "source": {"kind": "aipe-workflows", "run_id": "...", "state_id": "...", "state_sha256": "...",
             "files": [{"path": "tasks/semiconductor-screening/envelope.json", "sha256": "..."}]},
  "switches": {
    "primary":   {"part_number": "C4MS047120K", "manufacturer": "Wolfspeed", "package": "TO-247-4", "integration": "discrete",
                  "vds_rating_V": 1200, "id_rating_A": 37.0, "rth_junction_to_case_K_per_W": 0.635, "device_id": "wolfspeed_c4ms047120k"},
    "secondary": {"part_number": "C3M0025065K", "manufacturer": "Wolfspeed", "package": "TO-247-4", "integration": "discrete",
                  "vds_rating_V": 650, "id_rating_A": 70.0, "rth_junction_to_case_K_per_W": 0.458, "device_id": "wolfspeed_c3m0025065k"}
  },
  "operating_point": {"primary_dc_bus_V": 800, "secondary_dc_bus_V": 400, "power_W": 10000, "switching_frequency_Hz": 100000},
  "informative": {"currents": {}, "magnetics": {}, "cooling": {}, "insulation": {}}
}
```

Required: `schema`, `source.kind`, and at least one side of `switches` with `part_number`, `manufacturer`, `package`.
A side that is absent keeps the device of the requirement file, and the summary says so.

### Used

| Field | Effect on the board |
|---|---|
| `switches.<side>.part_number`, `.manufacturer` | value and part number of the four bridge MOSFETs of that board: schematic, BOM, model records |
| `switches.<side>.package`, `.integration` | must be a discrete TO-247-4; otherwise refused |
| `switches.<side>.vds_rating_V` | checked against the bus voltage the board is designed for (800 V primary, 400 V secondary; with a 450 V envelope on the secondary); a device rated below it is refused |
| `operating_point.<side>_dc_bus_V` | checked against the same design voltage; a run whose bus is higher than the board's is refused, because the spacing classes would be too small |
| `switches.<side>.rth_junction_to_case_K_per_W`, `.id_rating_A`, `.device_id` | recorded on the part; no geometry depends on them |
| `source.*` | recorded as provenance |

From an envelope, `--from-workflows` takes `outputs.<side>_selected` (never `<side>_top_ranked_overall`, which may be
a module), `outputs.<side>_loss_evaluation.dc_bus_voltage_V`, `outputs.dataset_sha256`, `task_id`, `source_state_id`
and `source_state_sha256`.

### Refused

Exit code 2, no board file written, `outcome: "refused"` with a `reason` in the JSON printed on stdout, whose first
line is `selection refused: <reason>`:

- a package other than TO-247-4 (spellings `TO-247-4`, `TO247-4`, `TO-247-4L`, `TO247 4 lead` are accepted) or
  `integration: "module"`: floorplan, footprint and lead order are for that package only. The reason says that a
  module needs gate-driver and control boards, not this board;
- `vds_rating_V` below the design bus voltage of its board, or `<side>_dc_bus_V` above it;
- a request without the required fields, with an unknown `schema`, or naming a side other than `primary`/`secondary`.

Today: the package and malformed-input refusals exist (for `--selection` and `--from-workflows`); the two voltage
checks and the request format do not.

### Accepted and ignored

Everything under `informative` is stored and echoed as ignored; no board geometry follows it today. It is in the
schema so that a run can hand over what it has and a later release can start using a field without a new format:

- `currents` (RMS and peak per switch, inductor and DC-link currents): track and pour widths and via counts stay
  requirement-file values;
- `magnetics` (transformer envelope, STEP hash): the transformer is off-board, connected at terminals;
- `cooling` (heat-sink candidate, device positions on the sink, STEP hash): the board reserves a clip-on envelope per
  device pair, a different mechanical arrangement from a shared base plate;
- `insulation` (requested clearance or creepage values): the board's spacing classes come from the insulation table
  of the requirement file.

### Insulation assumptions

The run computes no creepage, so the board does not ask for one. It uses the table of
`requirements/design_constraints.yaml`: IEC 60664-1 reference values for pollution degree 2, material group I,
overvoltage category II, up to 2000 m; working voltages 800 V and 400 V; 8.0 mm between hazardous and SELV domains.
They are labelled to-be-reviewed in the file and in every summary's `not_driven_by_the_run`. A caller that needs
another pollution degree, material group or working voltage must change the requirement file; the request cannot.

### Not driven by the run

Written into every summary as `not_driven_by_the_run`: track and pour widths and via counts; gate resistors, gate
voltages and the desaturation threshold; clearance and creepage classes; the heat sink and mounting; transformer and
inductor; board outline, stack-up, part count, controller, sensing and connectors.

## 4. Summaries

`DIR/summary_<board>.json` per board and `DIR/summary.json` for the set, written by `verify` (and therefore by
`build`). Proposed schema, `schema: "aipe.pcb-agent/board-summary/1"` (the numbers in the example are illustrative):

```json
{
  "schema": "aipe.pcb-agent/board-summary/1",
  "board": "primary-power",
  "outcome": "open_connections",
  "outcome_exit_code": 4,
  "reason": "26 connections are not routed",
  "statement": {
    "is": "A CAD statement about the generated files under the recorded rule set: ERC and DRC counts, pad/net equality, export hashes.",
    "is_not": "Not a statement that the board is correct, complete or manufacturable. Nothing was fabricated, energised or measured."
  },
  "tools": {"aipe_pcb_agent": "0.4.0", "kicad": "10.0.8", "python": "3.12.3", "pcbnew": "10.0.8", "numpy": "1.26.4"},
  "rule_set": {"id": "DAB-V1 / IEC 60664-1 reference table, PD2, material group I", "requirement_sha256": {"components": "...", "design_constraints": "..."},
               "design_rules": {"path": "primary-power/dab-primary.kicad_dru", "sha256": "..."}},
  "request": {"sha256": "...", "used": ["switches.primary.part_number", "switches.primary.package", "switches.primary.vds_rating_V"],
              "ignored": ["informative.currents", "informative.magnetics", "informative.cooling"],
              "applied": {"primary": {"part_number": "C4MS047120K", "package": "TO-247-4", "replaced": "C3M0075120K"}}},
  "not_driven_by_the_run": ["track and pour widths", "gate drive network", "spacing classes", "heat sink", "magnetics", "outline and stack-up"],
  "erc": {"executed": true, "errors": 0, "warnings": 0, "excluded": 0, "report": "verification/erc/<stamp>/erc.json", "report_sha256": "..."},
  "drc": {"executed": true, "errors": 0, "warnings": 18, "excluded": 0, "by_type": {"track_dangling": 18},
          "schematic_parity_errors": 0, "report": "verification/drc/<stamp>/drc.json", "report_sha256": "..."},
  "routing": {"connections_total": 1203, "connections_open": 26, "open_nets": ["BIAS_ENF", "VEEA_BL"],
              "tracks": 2501, "vias": 436, "pours": 22, "time_budget_s": 2700, "time_budget_reached": false},
  "netlist_equality": {"executed": true, "model_schematic_board_equal": true, "schematic_mismatches": 0, "board_mismatches": 0},
  "exports": {"executed": true, "status": "passed"},
  "files": [{"path": "primary-power/dab-primary.kicad_pcb", "bytes": 3195827, "sha256": "..."}],
  "wall_time_s": {"schematic": 6.2, "floorplan": 57.7, "copper": 0.1, "route": 1006.7, "verify": 840.0, "total": 1911.0},
  "timestamps": {"started_utc": "...", "finished_utc": "..."}
}
```

Times of day appear only under `timestamps`; `wall_time_s` and `timestamps` are the two fields that differ between
two runs on the same inputs, besides the SHA-256 of routed boards and of reports (section 6). The `files` list always
holds the schematic, board, project and rule files, the ERC and DRC reports and the export manifest; the bulk exports
(Gerbers, drill, STEP, PDFs) are listed with their hashes in the export manifest, not repeated here.

`summary.json` for the set: `schema: "aipe.pcb-agent/set-summary/1"`, the same `statement`, `tools`, `rule_set` and `request`, a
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

One vocabulary, as the exit code of `build` and `verify` and as `outcome` with a `reason` string in the JSON:

| Outcome | Exit | Meaning | Summary written |
|---|---|---|---|
| `verified_clean` | 0 | every stage ran; ERC 0 errors; DRC 0 errors; 0 open connections; parity 0; netlists equal; exports complete. **The only pass.** | yes |
| `failed` | 1 | a stage crashed or exceeded its process timeout, or the records are inconsistent (netlists differ, exports incomplete, a record missing). `failed_stage` names the stage reached. Never reported as verified, and no ERC/DRC counts are given for a board whose verification did not finish | yes when the run got as far as writing one |
| `refused` | 2 | the request or the requirement set was refused before anything was generated | on stdout only; no board files |
| `not_executed` | 3 | KiCad 10 (or its Python with `pcbnew` and numpy) was not found, or it is not major version 10; nothing was generated | on stdout only |
| `open_connections` | 4 | generated and verified, records consistent, no ERC/DRC/parity error, but at least one connection is not routed. `routing.time_budget_reached` says whether the router stopped at its time box | yes |
| `findings` | 5 | generated and verified, records consistent, and ERC, DRC or parity report at least one error (open connections may be present too and are counted) | yes |

The router's time box is not a failure: a router that stops at its box still pours, fills and saves the board, which
is then verified and comes out as `open_connections`. A process that has to be killed is `failed`.

Warnings: ERC and DRC warnings are counted and listed by type and do not change the outcome, with one exception that
is not a judgement call: `track_dangling` warnings accompany open connections and disappear with them. If the caller
wants any warning to block a pass, `--warnings-as-findings` turns warnings into `findings`.

For `--board all` the exit code is that of the worst board in the order failed > not_executed > findings >
open_connections > verified_clean; each board's own outcome is in `summary.json`. Today's three boards would report
`open_connections`.

Knowing before running: `aipe-pcb doctor` prints JSON with `can_generate_boards` and `missing_for_board_generation`
and, with `--require-kicad`, exits 3 when a build would be `not_executed`, 0 otherwise. `aipe-pcb --version` prints
the distribution version, which is also `tools.aipe_pcb_agent` in every summary.

Today: the pipeline exits 1 for both a crashed stage and open connections; `ci_gate` tells them apart (exit 1 for a
broken run, 0 with a warning for open connections, 1 with `--require-routed`). KiCad absent is a `FileNotFoundError`
traceback from `build`. `doctor` exists and reports `can_generate_boards`, but counts a missing checkout as missing
and uses exit code 2 with `--require-kicad`; `--version` exists.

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

Resuming: a board is built in five stages (schematic, floorplan, copper, route, verify) and every stage reads the
files of the one before. Contract: each finished stage writes a record `DIR/.work/<board>/<stage>.json` holding the
SHA-256 of the board request, of every requirement file, of the stage's input files and the tool versions. `build
--resume` skips a stage only when its record exists, every recorded hash equals the current one and its output files
exist; the first stage that does not match is re-run together with every stage after it. Without `--resume` a build
starts from the first stage. An interrupted routing stage starts again from the placed board: there is no resume
inside routing (a router checkpoint board is written after each router phase as a debugging aid only). Today only the
manual form exists: `--stages` restarts from a named stage and trusts the files it finds.

Determinism, as observed: the same requirement files give the same schematic bytes and the same placement. Routing
gives the same copper item for item on the same machine speed (the power boards reproduced a Windows result exactly on
Linux: 2501/2598 tracks, 436/449 vias, 26/23 open), but **not** byte-identical board files: KiCad assigns fresh random
identifiers to tracks, vias and zones on every run, and reports and manifests carry timestamps and absolute paths. The
control board is **not** reproducible across machines today: its router reaches the time box, so a slower machine
routes less (24 open connections on the workstation, 61 on the runner). Stable run to run on one machine: every count in the summary, the schematic, the placement, the rule file. Not stable:
the bytes and SHA-256 of routed boards, of reports and of exports derived from them, `wall_time_s`, `timestamps`. A
caller must therefore compare counts and the hashed inputs, not file bytes, and must treat the control board's open-connection count as machine-dependent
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
   pipeline cannot distinguish `failed` from `open_connections` by exit code, and reports a missing KiCad as a traceback.
4. **Summary content.** Tool versions, outcome, statement, file list, totals and the set summary are new; ERC counts
   by severity need the report parsed (the DRC side already is).
5. **CI on the caller's side.** A routed board takes 37 to 49 minutes on a GitHub runner, so it belongs in a
   scheduled or dispatched workflow with one board per job; the 3-minute short build (`--stages
   schematic,floorplan`) fits a per-pull-request job and shows that the run's devices are on the board, without ERC of a
   routed board or any DRC.
6. **Board request, voltage checks, resume records, the split of open connections from findings.** All new.
7. **The control board's machine dependence.** Not solved by this contract. Options: a larger time box for that
   board, or reporting `time_budget_reached: true` (in the proposed summary) so the caller can see why counts differ.
8. **Package name.** `aipe_pcb` becomes the import name in 0.4.0, with `automation` kept as a compatibility package
   for two releases; the commands above do not depend on the import name.

Not in this contract: finishing the routing, any layout-quality claim, boards for other topologies or packages.
