# Interface for a design run (contract, implemented in 0.4.0)

Status: **agreed by both sides at commit `c09fe8d` and implemented in 0.4.0**; what moved after that commit is listed
under "Changes since c09fe8d" at the end. This document is the command-line contract by which another program
(AIPE-Workflows first) gets boards for its own design run: from an installed package, into a directory the caller
names, without a checkout. 0.4.0 implements it on the present import name (`automation`); 0.5.0 renames the package
to `aipe_pcb`, and the commands below stay the same. Paragraphs that start with "State in 0.4.0" say what the code
does and how it is checked.

The words used for a result are fixed here and in the JSON: `generated_clean`, `generated_not_clean`, `partial`,
`refused`, `not_executed`, `failed` (section 5). Only `generated_clean` is a pass; a board with open connections, with
any ERC or DRC finding, or built only in part never looks like one.

## 1. What the caller needs installed

| Need | For | State in 0.4.1 |
|---|---|---|
| the wheel (`pip install "aipe-pcb-agent @ git+...@v0.4.1"`), which brings numpy and Shapely 2 | every command; Shapely for the copper stage of `build` | `doctor` imports both and lists a missing one |
| KiCad 10 with `kicad-cli` and its Python with `pcbnew` | `build`, `verify` | found through `AIPE_KICAD_CLI`, `PATH` or the usual install folders |
| numpy in KiCad's Python | placement and routing | present in the Ubuntu packages (`automation/setup/install_kicad_ubuntu.sh`); `doctor` probes it there |
| a checkout | nothing in this contract | not needed |

These lines are tested as written: CI makes a virtual environment with nothing but the wheel, installs KiCad with the
script above, deletes the checkout and builds one board through every stage.

`knowledge/` is not read by the board generators (checked: no module on the DAB path refers to it) and is not part of
this contract. What the generators read: the ten requirement YAML files, the optional `board-request.json`, KiCad's own
symbol and footprint libraries from the KiCad installation, and the package's Python code.

## 2. Commands

All commands take `--project-dir DIR`. They read `DIR/requirements/` and write only below `DIR`. `BOARD` is
`primary-power`, `secondary-power` or `control`; `--board all` means the three in that order.

Output rule for every command and every exit code: **stdout carries exactly one JSON object and nothing else**;
progress and human-readable lines go to stderr. The object always has `outcome` and `reason`; for `failed` it also has
`failed_stage`. Exit codes are those of section 5.

| Command | Does | Writes |
|---|---|---|
| `aipe-pcb new-project --project-dir DIR [--request REQUEST.json \| --from-workflows RUN_DIR]` | requirement set for a run; validates the request; applies and records it. Its JSON gives the SHA-256 of the request it stored and the `rule_set` requirement hashes, so a caller has them even if a later build ends without a summary | `DIR/requirements/*.yaml`, `DIR/requirements/board-request.json` (the request as consumed, or as converted from the run) |
| `aipe-pcb build --project-dir DIR --board BOARD\|all [--time-budget S] [--work-budget N] [--stages ...] [--resume]` | schematic and libraries, ERC, placement, pours, routing; then `verify` | `DIR/<board>/` (KiCad project), `DIR/design/`, `DIR/pcb/`, plus everything `verify` writes |
| `aipe-pcb verify --project-dir DIR --board BOARD\|all` | ERC, DRC with schematic parity and refilled zones, netlist equality, routing completeness, exports, layout records; writes the summaries | `DIR/verification/`, `DIR/manufacturing/<board>/`, `DIR/summary_<board>.json`, `DIR/summary.json` |
| `aipe-pcb summary --project-dir DIR [--board BOARD\|all]` | prints the stored summary; runs nothing | nothing |
| `aipe-pcb doctor [--require-kicad]`, `aipe-pcb describe`, `aipe-pcb self-test` | as in 0.3.0 | nothing |

Each board is built from `DIR/requirements/` alone: no board reads another board's output, so one call per board, in
any order or in parallel jobs on separate copies of `DIR`, gives the same boards as `--board all`. Two calls must not
write into the same `DIR` at the same time (they share `verification/` and `summary.json`).

State in 0.4.0: all commands of the table exist and print one JSON object. `python -m automation.dab_v1.pipeline` and
`ci_gate` remain as development tools from a checkout, with the project directory in `AIPE_DAB_PROJECT_DIR`; they are
not part of this contract. A successful `new-project` answers with `outcome: "written"` and exit code 0.

## 3. The board request

The input of a design run is one JSON file whose schema this repository publishes: the **board request**,
`schema: "aipe.pcb-agent/board-request/1"`. The caller writes it; `new-project --request` consumes it, stores it
unchanged as `DIR/requirements/board-request.json`, and every summary echoes its SHA-256 together with the list of
fields that were used and the list that were ignored. `--from-workflows RUN_DIR` stays as a convenience that converts
the records of an AIPE-Workflows run into a board request and then does the same; the run's envelope layout is not the
contract.

```json
{
  "schema": "aipe.pcb-agent/board-request/1",
  "source": {"kind": "aipe-workflows", "run_id": "...", "task_id": "semiconductor-screening",
             "state_id": "...", "state_sha256": "...", "dataset_sha256": "..."},
  "switches": {
    "primary":   {"mpn": "C4MS047120K", "maker": "Wolfspeed", "package": "TO-247-4", "integration": "discrete",
                  "vds_rating_V": 1200, "id_rating_A": 37.0, "dc_bus_V": 800, "device_id": "wolfspeed_c4ms047120k"},
    "secondary": {"mpn": "C3M0025065K", "maker": "Wolfspeed", "package": "TO-247-4", "integration": "discrete",
                  "vds_rating_V": 650.0, "id_rating_A": 70.0, "dc_bus_V": 400, "device_id": "wolfspeed_c3m0025065k"}
  },
  "informative": {"simulated_dc_bus_V": {"primary": 799.394, "secondary": 392.08},
                  "currents": {}, "magnetics": {}, "cooling": {}, "insulation": {}}
}
```

Required: `schema`, `source.kind`, and at least one side of `switches` with `mpn`, `maker`, `package`,
`vds_rating_V` and `dc_bus_V`. Numbers may be integers or floats (`650` and `650.0` are the same). The JSON Schema
ships in the package and `describe` names it. The `selection.json` format of 0.3.0 (`schema: 1`, without voltages)
and the option `--selection` are removed in 0.4.0: a request without ratings is what the voltage check exists to
prevent. This is a breaking change and the changelog names it.

`dc_bus_V` is the **nominal** bus voltage of the run, the port voltage of its specification, not a simulated value. A
waveform value (799.394 V and 392.08 V in the reference run) may be handed over as `informative.simulated_dc_bus_V`;
it is stored and ignored, so that a board is never refused for 0.4 V of simulation ripple.

A side that is absent keeps the device of the requirement file. That board's summary then says
`selection_applied: false`, names the kept device, and must not be read as driven by the run (a caller that needs both
boards to follow the run treats `false` as its own failure).

### Used

| Field | Effect on the board |
|---|---|
| `switches.<side>.mpn`, `.maker` | value and part number of the four bridge MOSFETs of that board: schematic, BOM, model records |
| `switches.<side>.package`, `.integration` | must be a discrete TO-247-4; otherwise refused |
| `switches.<side>.vds_rating_V` | refused when `vds_rating_V < bus voltage of that board's requirement file` (800 V primary, 400 V secondary). Plain numeric comparison, no tolerance |
| `switches.<side>.dc_bus_V` | the run's nominal bus voltage; refused when `dc_bus_V > bus voltage of that board's requirement file`, whose spacing classes were made for it. Equal or lower is accepted and recorded. Plain numeric comparison, no tolerance |
| `switches.<side>.id_rating_A`, `.device_id` | recorded on the part; no geometry depends on them |
| `source.*` | recorded as provenance |

No derating margin is checked: a 650 V device on a 400 V bus and a 1200 V device on an 800 V bus are both accepted
because the rating is not below the bus. Choosing the margin is the job of the device screening, and every summary
says that the board did not check it.

`--from-workflows RUN_DIR` reads two records of the run and writes the board request from them:

- `RUN_DIR/tasks/semiconductor-screening/envelope.json`: `outputs.<side>_selected` (`part_number`, `manufacturer`,
  `package`, `integration`, `vds_rating_V`, `id_rating_A`; never `<side>_top_ranked_overall`, which may be a module),
  `outputs.<side>_device_id`, `outputs.dataset_sha256`, `task_id`, `source_state_id`, `source_state_sha256`, and
  `outputs.<side>_loss_evaluation.dc_bus_voltage_V` as `informative.simulated_dc_bus_V` only;
- `RUN_DIR/tasks/requirements/envelope.json`: `outputs.requirements.input_voltage_V` as the primary `dc_bus_V` and
  `outputs.requirements.output_voltage_V` as the secondary `dc_bus_V`.

If the requirements record is missing or lacks a port voltage, the conversion is refused (exit 2) and the reason says
that the nominal bus voltage is not available and that a board request should be written instead. The converter never
falls back to the simulated value.

### Refused

Exit code 2; the JSON on stdout has `outcome: "refused"` and the `reason` (a readable line also goes to stderr). A
refusal is a property of the call, not of a board: nothing is written, no requirement directory and no board directory
is created:

- a package other than TO-247-4 (spellings `TO-247-4`, `TO247-4`, `TO-247-4L`, `TO247 4 lead` are accepted) or
  `integration: "module"`: floorplan, footprint and lead order are for that package only. The reason says that a
  module needs gate-driver and control boards, not this board;
- `vds_rating_V` below the bus voltage of its board's requirement file, or `dc_bus_V` above it; the reason gives both
  numbers;
- a request without the required fields, with an unknown `schema`, or naming a side other than `primary`/`secondary`.

State in 0.4.0: implemented as written, with host tests for every refusal and for "nothing is written". A project
directory that still holds a `requirements/selection.json` of 0.3.0 is refused with the line that says what to use
instead; the file is not deleted.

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
  "outcome": "generated_not_clean",
  "outcome_exit_code": 4,
  "not_clean_reasons": ["open_connections", "drc_warnings"],
  "reason": "26 connections are not routed; 18 DRC warnings (track_dangling)",
  "stages_completed": ["schematic", "floorplan", "copper", "route", "verify"],
  "selection_applied": true,
  "bridge_devices": {"mpn": "C4MS047120K", "from": "board request", "replaced": "C3M0075120K", "derating_margin_checked": false},
  "statement": {
    "is": "A CAD statement about the generated files under the recorded rule set: ERC and DRC counts, pad/net equality, export hashes.",
    "is_not": "Not a statement that the board is correct, complete or manufacturable. Nothing was fabricated, energised or measured."
  },
  "tools": {"aipe_pcb_agent": "0.4.0", "kicad": "10.0.8", "python": "3.12.3", "pcbnew": "10.0.8", "numpy": "1.26.4"},
  "rule_set": {"id": "DAB-V1 / IEC 60664-1 reference table, PD2, material group I", "requirement_sha256": {"components": "...", "design_constraints": "..."},
               "design_rules": {"path": "primary-power/dab-primary.kicad_dru", "sha256": "..."}},
  "request": {"path": "requirements/board-request.json", "sha256": "...",
              "fields_used": ["switches.primary.mpn", "switches.primary.maker", "switches.primary.package", "switches.primary.vds_rating_V", "switches.primary.dc_bus_V", "source"],
              "fields_ignored": ["switches.secondary", "informative.currents", "informative.magnetics", "informative.cooling", "informative.insulation"]},
  "not_driven_by_the_run": ["track and pour widths", "gate drive network", "spacing classes", "heat sink", "magnetics", "outline and stack-up"],
  "erc": {"executed": true, "errors": 0, "warnings": 0, "excluded": 0, "report": "verification/erc/<stamp>/erc.json", "report_sha256": "..."},
  "drc": {"executed": true, "errors": 0, "warnings": 18, "excluded": 0, "by_type": {"track_dangling": 18},
          "schematic_parity_errors": 0, "report": "verification/drc/<stamp>/drc.json", "report_sha256": "..."},
  "routing": {"connections_total": 1203, "connections_open": 26, "open_nets": ["BIAS_ENF", "VEEA_BL"],
              "tracks": 2501, "vias": 436, "pours": 22,
              "budget": {"time_budget_s": 2700, "work_budget_expansions": null}, "expansions": 41250377, "stopped_by": "completed"},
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

For a `partial` build with `--stages schematic,floorplan` the summary holds: `outcome: "partial"`, `stages_completed`,
`selection_applied`, `bridge_devices`, the `request` and `rule_set` blocks, the `erc` block with its error and warning
counts, `drc: {"executed": false}`, `netlist_equality: {"executed": false}`, `exports: {"executed": false}`, and no
`routing` block. That is the whole result of a short build.

The newest ERC and DRC reports are also copied to stable paths, `verification/erc/latest/<board>/erc.json` and
`verification/drc/latest/<board>/drc.json`, next to the time-stamped directories.

`summary.json` for the set: `schema: "aipe.pcb-agent/set-summary/1"`, the same `statement`, `tools`, `rule_set` and `request`, a
`boards` object with each board's `outcome` and the path of its summary, `outcome` = the worst board outcome, and
`totals` (ERC errors, DRC errors, open connections, parity errors, wall time). A JSON Schema file for both ships in the
package and `describe` names it.

State in 0.4.0: implemented; the JSON Schemas are `automation/dab_v1/schema/board-summary-1.schema.json` and
`set-summary-1.schema.json`, next to `board-request-1.schema.json`, and `describe` names the three and their
directory. The working records of earlier releases stay under `verification/` (`summary_<board>.json`,
`pipeline_<board>.json`) and are not part of the contract. Fields beyond the example above are listed under "Changes
since c09fe8d".

## 5. Telling the outcomes apart

One vocabulary, as the exit code of `build` and `verify` and as `outcome` with a `reason` string in the JSON. Exit
code 0 means `written` for `new-project` and `generated_clean` for `build`, `verify` and `summary`: a successful
`new-project` is not a clean board.

| Outcome | Exit | Meaning | Summary written |
|---|---|---|---|
| `ready` | 0 | **`doctor` only**: a full board build can run here; otherwise `doctor` says `not_executed` (exit 3 with `--require-kicad`, 0 without) | on stdout only |
| `written` | 0 | **`new-project` only**: the requirement set (and the request, if one was given) was written. Says nothing about any board | on stdout only |
| `generated_clean` | 0 | **`build` and `verify`**: every stage ran; ERC 0 findings; DRC 0 findings; 0 open connections; parity 0; netlists equal; exports complete. **The only pass.** | yes |
| `failed` | 1 | a stage crashed or exceeded its process timeout, or the records are inconsistent (netlists differ, exports incomplete, a record missing). `failed_stage` names the stage reached. Never reported as verified; no ERC/DRC counts are given for a verification that did not finish | yes when the run got as far as writing one |
| `refused` | 2 | the request or the requirement set was refused before anything was generated | on stdout only |
| `not_executed` | 3 | KiCad 10, or its Python with `pcbnew` and numpy, was not found, or KiCad is not major version 10; nothing was generated | on stdout only |
| `generated_not_clean` | 4 | every stage ran and the records are consistent, but the board is not clean. `not_clean_reasons` lists why, from a fixed vocabulary: `open_connections`, `erc_errors`, `erc_warnings`, `drc_errors`, `drc_warnings`, `schematic_parity` | yes |
| `partial` | 5 | only some stages were asked for (`--stages`) and they ran; `stages_completed` lists them. With `schematic,floorplan`: the ERC result is given, and the statement says that nothing was routed and no DRC was run. A partial build is never clean and never not-clean: it is not a board | yes |

`refused` and `not_executed` are properties of the call, not of a board: they are decided before any board is touched,
and no board directory is created. With `--board all` they apply to the whole call.

Any ERC or DRC finding of any severity keeps a board out of `generated_clean`; there is no list of acceptable
warnings. If one is ever agreed, it will be a versioned file in the package that the summary names and hashes.

The router's own budget is not a failure: a router that stops at its budget still pours, fills and saves the board,
which is then verified and comes out as `generated_not_clean` with `open_connections`, and `routing.stopped_by` says
what stopped it (`completed`, `work_budget` or `wall_time_limit`). A process that has to be killed is `failed`.
The budget is an input: `--time-budget S` (seconds of routing; default per board: 6000 for the power boards, 2700
for the control board, see "Changes since c09fe8d") and, when the work budget of section 6
exists, `--work-budget N` (expanded search nodes). `build` writes the budget it will use to stderr before it starts and
echoes it exactly in `routing.budget`; a changed default in a new release is named in the changelog. The caller's own
timeout has to be larger than the time budget plus the time of verification and exports (about 15 minutes on a GitHub
runner).

For `--board all` the exit code is that of the worst board in the order failed > generated_not_clean > partial >
generated_clean (with `--stages` every board is partial); each board's own outcome is in `summary.json`. Today's three boards would report
`generated_not_clean` with `open_connections` and `drc_warnings`.

Knowing before running: `aipe-pcb doctor` prints JSON with `outcome`, `reason`, `can_generate_boards`, `missing_for_board_generation`
(KiCad 10, `pcbnew` and numpy in KiCad's Python, numpy and Shapely in the Python that runs `aipe-pcb`) and the same `tools` block as a summary, so a caller can compute its
input hash before a build; with `--require-kicad` it exits 3 when a build would be `not_executed`, 0 otherwise.
`doctor` and `build` use the same detection function, so a passed pre-check followed by `not_executed` from `build`
cannot happen unless the machine changed in between. The change of `doctor --require-kicad` from exit code 2 to 3 is
breaking and the changelog names it. `aipe-pcb --version` prints the distribution version, which is also
`tools.aipe_pcb_agent` in every summary, so a caller can key its reuse on it from outside the environment.

State in 0.4.0: implemented. `doctor` and `build` call one detection function. A schematic whose ERC ran and found
something does not stop the build: the later stages run and the board ends `generated_not_clean` with `erc_errors` or
`erc_warnings`. `verify` on a routed board gives a full result, on a board that was only placed `partial`, and with no
board file `refused`. `--stages` must name stages in their order; all five is a full build.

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

### A budget of work instead of a time box (measured in 0.4.0, not switched)

The router counts the nodes its searches expand; 0.4.0 reports the total as `routing.expansions`. The count does not
depend on the machine: the power boards gave 68,546,097 and 71,106,914 expansions on every run, with routing times
from 1091 to 2031 s and from 1204 to 2278 s. Their router finishes on its own, so their time limit is a safety net
(6000 s) and their copper is the same everywhere; CI fails if it is not.

The control board does not finish. Measured on GitHub runners (ubuntu-24.04, KiCad 10.0.9):

| time limit | routing | expansions | what the router got through | tracks / vias | open |
|---|---|---|---|---|---|
| 2700 s | 2704 s | 166,153,646 | first signal order cut with 4 of 160 nets left; no rip-up, no retry | 2739 / 558 | 46 |
| 2700 s | 2724 s | 182,569,565 | first signal order complete, cut after it | 2827 / 579 | 30 |
| 9000 s | 7171 s | 361,798,170 | two signal orders (171,360,577 expansions each, 25 and 20 unresolved), a third did not fit; rip-up and retry ran | 2764 / 612 | 18 |

So the control board's counts depend on the machine at 2700 s (`routing.counts_depend_on_machine_speed: true`,
`stopped_by: "wall_time_limit"`), and letting it run to its natural end would take about four signal orders, near four
hours on a runner. 0.4.0 keeps the 2700 s limit for it and says so in every summary. A budget in expansions (about
200 million: one signal order plus rip-up and retry, 50 to 70 minutes of routing on a runner, the same copper on any
machine) is the planned replacement; `--work-budget` is refused until it exists.

### Resuming

A board is built in five stages (schematic, floorplan, copper, route, verify) and every stage reads the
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
routes less (24 open connections on the workstation, 61 on the runner). What a regression reference may rely on: times of day appear only in `timestamps`; report directories that carry a
time stamp in their name are listed in `files` with the path as written; and apart from those paths, `timestamps`,
`wall_time_s`, the SHA-256 of routed boards and of the reports and exports derived from them, and the routing counts
of a board whose router was stopped by the wall-time limit, a summary contains nothing that changes between two runs
with the same inputs and tool versions. A caller must therefore compare counts and the hashed inputs, not file bytes, and must treat the control board's open-connection count as machine-dependent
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

State in 0.4.0: nothing is written outside `DIR`; a CI job builds a board from the installed wheel in an empty
directory with the checkout deleted and checks that the directory stays empty and that nothing appears next to the
installed package.

## 8. What 0.3.0 could not honour, and what 0.4.0 did about it

1. **No checkout.** Done: KiCad's interpreter gets the package location explicitly (appended to its module path, so
   its own numpy wins), the helper scripts run as modules, the working directory of child processes is `DIR/.work/`.
2. **Writes outside the project directory.** Done: router checkpoints and scratch files are under `DIR/.work/`.
3. **Commands and exit codes.** Done (sections 2 and 5).
4. **Summary content.** Done (section 4).
5. **CI on the caller's side.** Unchanged advice: a routed board takes 25 to 50 minutes on a GitHub runner, so it
   belongs in a scheduled or dispatched workflow with one board per job; the 3-minute short build (`--stages
   schematic,floorplan`, outcome `partial`) fits a per-pull-request job and shows that the run's devices are on the
   board, without ERC of a routed board or any DRC.
6. **Board request, voltage checks, `selection_applied`, the `partial` outcome, resume records.** Done.
7. **The control board's machine dependence.** Visible as `routing.stopped_by: "wall_time_limit"` with the work done
   in `routing.expansions`; see section 6 for whether the work budget replaced the time box.

Moved to 0.5.0: the import name becomes `aipe_pcb`, with `automation` kept as a compatibility package for two releases.
The commands of this contract do not depend on the import name.

Not in this contract: finishing the routing, any layout-quality claim, boards for other topologies or packages.

## Changes since c09fe8d

Announced to the consumer before they were made; nothing was removed or renamed.

1. **`new-project` success** has `outcome: "written"`, exit code 0 (the vocabulary had no word for it). Its JSON
   carries `request.sha256` and `rule_set: {id, requirement_sha256}` with the keys and values of a summary.
2. **ERC findings do not stop a build.** The board is routed and verified and ends `generated_not_clean` with
   `erc_errors` / `erc_warnings`; before, those reasons could not be reported.
3. **`verify`**: full result on a routed board, `partial` on a board that was only placed, `refused` without a board file.
4. **`--board all`**: stdout is a set object (`schema: "aipe.pcb-agent/set-summary/1"`: `outcome`,
   `outcome_exit_code`, `reason`, `boards`, `summary`, and `failed_stage` when a board failed) for the boards of the
   call. `DIR/summary.json` covers every board that has a summary and lists `boards_without_summary`.
5. **`--work-budget`** is not available in this version: a call that passes it is refused (exit 2) with that reason.
   `--time-budget` must be positive.
6. **Resume records.** A stage's record holds the hashes of every requirement file and of the request, the `tools`
   block and, for routing only, the budget, besides its input and output files. Routing rewrites the board file in
   place, so an earlier stage is reused while its outputs are in the state a recorded later stage left them; a board
   file changed by anything else sends the build back to placement.
7. **Added fields**: `tools.host_python` (`tools.python` is the version of KiCad's interpreter, under which placement
   and routing run); `bridge_devices.maker`, `.vds_rating_V`, `.dc_bus_V`, `.requirement_bus_V`; `bridge_devices` is
   `null` for the control board, whose `selection_applied` is `false`; `stages_requested`; `failed_stage` in a board
   summary; `erc.by_type`, `erc.latest`, `drc.latest`, `drc.unconnected_items`; `routing.note`;
   `routing.counts_depend_on_machine_speed`; `exports.artifacts`, `.manifest`, `.manifest_sha256`; `project_dir` on
   stdout only.
8. **`request.fields_used` and `fields_ignored` are dotted leaf paths** (`"source.kind"`,
   `"switches.primary.vds_rating_V"`, `"informative.currents"`), not the group names of the example in section 4. In
   a power board's summary the other side's fields (`"switches.secondary.mpn"` in the primary board's) are under
   `fields_ignored`; in the control board's summary every field is.
9. **A leftover `requirements/selection.json`** makes `new-project` and `build` refuse with the line that says what to
   use instead; the file is never deleted.
10. **Schemas** for the two summaries ship in the package next to the request schema.
11. **Default time limit per board** instead of 2700 s for all: `primary-power` 6000 s, `secondary-power` 6000 s,
    `control` 2700 s (`describe` gives them as `default_time_budget_s`; `build` prints the one it uses on stderr
    before routing and echoes it in `routing.budget`). Reason, measured: the power boards route the same copper in
    1336 to 2278 s on GitHub runners of one kind, so 2700 s let a slow machine cut the routing and change the result.
    Their router finishes on its own; the limit is a safety net and `routing.stopped_by: "completed"` is the proof.
    The control board's router does not finish inside its limit; its counts are machine-dependent and its summary
    says `wall_time_limit`. **For the caller's timeout:** routing of a power board took up to 38 minutes on a runner
    and may take the full 100 minutes on a much slower machine; a control board takes 45 minutes of routing by
    construction. Add about 15 minutes for the other stages: 60 minutes per board covers the control board and the
    power boards as measured, 115 minutes covers the power boards' safety net.
12. **0.4.1.** Shapely 2 is a dependency of the wheel (the copper stage needs it in the interpreter that runs
    `aipe-pcb`; with 0.4.0 the documented install line ended in `failed` at that stage). The detection shared by
    `doctor`, `build` and `verify` imports numpy and Shapely in that interpreter: when one is missing the answer is
    `not_executed`, exit 3, before any board is touched. `doctor` prints `outcome` (`ready` or `not_executed`) and
    `reason`; its exit code without `--require-kicad` stays 0. Added: `tools.host_numpy`, `tools.host_shapely`,
    and `host_packages` in the output of `doctor`.
