# Interface for agents and scripts

Everything below is a command with documented inputs, outputs and exit codes; no source reading is needed. Commands
run from the repository root. `<board>` is `primary-power`, `secondary-power` or `control`.

## Start here

```text
python -m pip install "aipe-pcb-agent @ git+https://github.com/AIPE-Labs/AIPE-PCB-Agent@v0.4.1"
aipe-pcb describe
```

`aipe-pcb describe` prints this interface as JSON: every command with `needs: {checkout, kicad}`, its outputs and
its exit codes. The table below says the same for people.

| Command | Needs a clone | Needs KiCad 10 | Exit codes |
|---|---|---|---|
| `aipe-pcb describe` | no | no | 0 |
| `aipe-pcb doctor [--require-kicad]` | no | no | 0 (read `outcome`: `ready` or `not_executed`); 3 with `--require-kicad` when a board build would be `not_executed` |
| `aipe-pcb self-test` | no | no | 0 every check passed; 1 a check failed |
| `aipe-pcb new-project --project-dir DIR [--request F \| --from-workflows RUN_DIR]` | no | no | 0 written; 2 refused |
| `aipe-pcb build --project-dir DIR --board B\|all ...`, `aipe-pcb verify ...` | no | yes | the outcome: 0, 1, 2, 3, 4 or 5 (below) |
| `aipe-pcb summary --project-dir DIR [--board B\|all]` | no | no | the stored outcome; 2 when nothing is stored |
| `python -m automation.dab_v1.pipeline ...` | yes | yes | 0; 1 a stage failed or a connection is open |
| `python -m automation.dab_v1.ci_gate ...`, `clean ...` | yes | no | see below |
| `python -m automation.knowledge.query ...` | yes | no | 0 |
| `python -m pytest -q` | yes | no (KiCad-dependent tests then skip) | 0 |

The wheel installs a top-level package named `automation`; install it into an environment of its own.

`aipe-pcb self-test` checks the packaged requirement set, the insulation lookups against IEC 60664-1 table values and
a hand calculation, the router search on a hand-solved grid, the size and content of the part models, and the board
request (applied, and refused for a module, a rating below the bus and a bus above the requirement file's). It does not generate a KiCad file and does not run ERC or DRC, with or without KiCad installed, and says so
in its last line.

## Environment

| Variable | Meaning |
|---|---|
| `AIPE_KICAD_CLI` | Path of `kicad-cli` when it is not on `PATH`. On Linux the interpreter with `pcbnew` is `python3` next to it. |
| `AIPE_KICAD_DATA` | KiCad share directory (symbols, footprints) when it is not next to `kicad-cli`. |
| `AIPE_DAB_PROJECT_DIR` | Project directory of the DAB generator: `requirements/` is read from it and every output is written to it. Default `examples/dab-10kw`. |
| `AIPE_REQUIRE_KICAD=1` | Test suite only: a KiCad-dependent test that skips is a failure. |

`python -m automation.setup.detect_kicad` prints the `kicad-cli` path and exits 0, or exits 2 when KiCad is absent.
`bash automation/setup/install_kicad_ubuntu.sh` installs KiCad 10 on Ubuntu 24.04.

## DAB boards

The commands a caller uses, and their full contract (request format, summaries, outcomes, resuming, file layout), are
in [workflows-interface.md](workflows-interface.md). In short:

| Command | Does | Exit code |
|---|---|---|
| `aipe-pcb new-project --project-dir <dir> [--request <request.json> \| --from-workflows <run dir>]` | Writes `<dir>/requirements` from the packaged requirement set. A board request (schema `aipe.pcb-agent/board-request/1`: bridge devices with ratings and the run's nominal bus voltages) is checked, applied and stored byte for byte as `requirements/board-request.json`; `--from-workflows` converts the screening and requirements records of an AIPE-Workflows run directory into one. | 0 `written`; 2 `refused`, nothing written: a package other than TO-247-4 or a module, `vds_rating_V` below the bus voltage of the requirement file, `dc_bus_V` above it, a malformed request |
| `aipe-pcb build --project-dir <dir> --board <board>\|all [--time-budget <s>] [--stages ...] [--resume]` | Generates, routes and verifies; writes `summary_<board>.json` and `summary.json`. | the outcome (table below) |
| `aipe-pcb verify --project-dir <dir> --board <board>\|all` | ERC, DRC with schematic parity, netlist equality, exports and the summaries for boards that exist. | the outcome |
| `aipe-pcb summary --project-dir <dir> [--board <board>\|all]` | Prints the stored summary; runs nothing. | the stored outcome; 2 when nothing is stored |
| `python -m automation.dab_v1.pipeline --board <board> [--stages ...] [--time-budget <s>]` | The stage driver behind `build`, for development from a clone: one JSON line per stage, `verification/pipeline_<board>.json`. Project directory from `AIPE_DAB_PROJECT_DIR`. | 0 when every stage is ok; 1 otherwise |
| `python -m automation.dab_v1.ci_gate --board <board> [--require-routed]` | Reads the records of the last run, prints a Markdown summary. | 1 when the run is inconsistent; open connections fail only with `--require-routed` |
| `python -m automation.dab_v1.clean --board <board>` | Removes the generated files of one board; never touches `requirements/`. | 0 |

Stdout of `new-project`, `build`, `verify` and `summary` is exactly one JSON object with `outcome` and `reason`;
progress goes to stderr.

| Outcome | Exit | Meaning |
|---|---|---|
| `generated_clean` | 0 | every stage ran; no ERC or DRC finding of any severity; no open connection; netlists equal; exports complete. The only pass |
| `failed` | 1 | a stage crashed or timed out, or the records are inconsistent; `failed_stage` names the stage |
| `refused` | 2 | the request, the requirement set or the options were refused before anything was generated |
| `not_executed` | 3 | KiCad 10 with `pcbnew` and numpy in its Python was not found; nothing was generated |
| `generated_not_clean` | 4 | every stage ran; `not_clean_reasons` lists `open_connections`, `erc_errors`, `erc_warnings`, `drc_errors`, `drc_warnings`, `schematic_parity` |
| `partial` | 5 | only some stages were asked for (`--stages`) |

Outputs, all under the project directory:

| Path | Content |
|---|---|
| `<board>/dab-*.kicad_pro`, `.kicad_sch`, `.kicad_pcb`, `.kicad_dru`, `libraries/` | The KiCad 10 project |
| `summary_<board>.json`, `summary.json` | The result a caller reads: outcome, tools, rule-set and request hashes, ERC and DRC counts by severity, routing counts with the router's work (`expansions`) and `stopped_by`, file hashes, wall times. Schemas in `automation/dab_v1/schema/` |
| `verification/summary_<board>.json` | The working record behind it, one per board: `erc.finding_count`, `drc.finding_counts` (`violations`, `unconnected_items`, `schematic_parity`), `drc.by_type`, `routing` (`tracks`, `vias`, `unresolved`, `seconds`), `netlist.passed`, `copper_islands.passed`, `export.status`, hashes of inputs and requirement files |
| `verification/erc/*/run.json`, `verification/drc/*/run.json` | Every `kicad-cli` run: command, hashes, counts, report |
| `verification/engineering_checks/` | Layout metrics against the design targets, routing quality, HV-to-SELV barrier geometry, pour islands |
| `manufacturing/<board>/` | Gerbers, drill, BOM, placement, STEP, PDFs, netlist and `export-manifest.json` |
| `components/bom_<board>.csv`, `design/` | Model BOM and design records |

A board is finished as far as this tool can tell only when `drc.finding_counts.unconnected_items` is 0 and
`ci_gate --require-routed` exits 0. Even then it is an unreviewed layout, see [scope and limits](scope-and-limits.md).

## Knowledge base

`python -m automation.knowledge.query "<question>"` prints ranked rules, skills and reference analyses with their file
paths. `python -m automation.knowledge.validate` checks the knowledge records against their schemas.

## Tests

`python -m pytest -q` (no KiCad needed; KiCad-dependent tests skip and say so).
