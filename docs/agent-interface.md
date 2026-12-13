# Interface for agents and scripts

Everything below is a command with documented inputs, outputs and exit codes; no source reading is needed. Commands
run from the repository root. `<board>` is `primary-power`, `secondary-power` or `control`.

## Start here

```text
python -m pip install "aipe-pcb-agent @ git+https://github.com/AIPE-Labs/AIPE-PCB-Agent@v0.3.0"
aipe-pcb describe
```

`aipe-pcb describe` prints this interface as JSON: every command with `needs: {checkout, kicad}`, its outputs and
its exit codes. The table below says the same for people.

| Command | Needs a clone | Needs KiCad 10 | Exit codes |
|---|---|---|---|
| `aipe-pcb describe` | no | no | 0 |
| `aipe-pcb doctor [--require-kicad]` | no | no | 0; 2 with `--require-kicad` when KiCad 10 is missing |
| `aipe-pcb self-test` | no | no | 0 every check passed; 1 a check failed |
| `aipe-pcb new-project --project-dir DIR [--from-workflows F \| --selection F]` | no | no | 0; 2 selection refused |
| `python -m automation.dab_v1.pipeline ...` | yes | yes | 0; 1 a stage failed or a connection is open |
| `python -m automation.dab_v1.ci_gate ...`, `clean ...` | yes | no | see below |
| `python -m automation.knowledge.query ...` | yes | no | 0 |
| `python -m pytest -q` | yes | no (KiCad-dependent tests then skip) | 0 |

The wheel installs a top-level package named `automation`; install it into an environment of its own.

`aipe-pcb self-test` checks the packaged requirement set, the insulation lookups against IEC 60664-1 table values and
a hand calculation, the router search on a hand-solved grid, the size and content of the part models, and the device
selection. It does not generate a KiCad file and does not run ERC or DRC, with or without KiCad installed, and says so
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

| Command | Does | Exit code |
|---|---|---|
| `aipe-pcb new-project --project-dir <dir> --from-workflows <envelope.json>` (also `python -m automation.dab_v1.selection ...`) | Creates `<dir>/requirements` from the example and writes `selection.json` from the `semiconductor-screening` envelope of an AIPE-Workflows run. `--selection <file>` takes a hand-written selection instead. Prints a JSON object (`project_dir`, `switches`, `next`). | 0; 2 when the selection is refused (reason on stdout, e.g. a package other than TO-247-4) |
| `python -m automation.dab_v1.pipeline --board <board> [--stages schematic,floorplan,copper,route,verify] [--time-budget <s>]` | Generates the board. Prints one JSON line per stage (`stage`, `ok`, `seconds`) and writes `verification/pipeline_<board>.json`. | 0 when every stage is ok; 1 otherwise. `verify` is not ok while any connection is open. |
| `python -m automation.dab_v1.ci_gate --board <board> [--require-routed]` | Reads the records of the last run, prints a Markdown summary. | 1 when the run is inconsistent (failed stage, ERC findings, netlist mismatch, DRC findings other than open connections, failed exports); open connections fail only with `--require-routed` |
| `python -m automation.dab_v1.clean --board <board>` | Removes the generated files of one board; never touches `requirements/`. | 0 |

`selection.json`:

```json
{"schema": 1,
 "source": {"kind": "aipe-workflows", "task": "semiconductor-screening"},
 "switches": {"primary":   {"mpn": "C4MS047120K", "maker": "Wolfspeed", "package": "TO-247-4", "rth_jc_K_per_W": 0.635},
              "secondary": {"mpn": "C3M0025065K", "maker": "Wolfspeed", "package": "TO-247-4"}}}
```

Outputs, all under the project directory:

| Path | Content |
|---|---|
| `<board>/dab-*.kicad_pro`, `.kicad_sch`, `.kicad_pcb`, `.kicad_dru`, `libraries/` | The KiCad 10 project |
| `verification/summary_<board>.json` | One record per board: `erc.finding_count`, `drc.finding_counts` (`violations`, `unconnected_items`, `schematic_parity`), `drc.by_type`, `routing` (`tracks`, `vias`, `unresolved`, `seconds`), `netlist.passed`, `copper_islands.passed`, `export.status`, hashes of inputs and requirement files |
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
