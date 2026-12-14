# AIPE — PCB Agent

AIPE-PCB-Agent is the PCB design automation of the AIPE power-electronics ecosystem. Python generators turn a
requirement file set (specification, insulation table, components, interfaces, floorplan and routing inputs) into
native KiCad 10 projects — hierarchical schematics, placed and grid-routed boards, net classes and design rules —
and run the real `kicad-cli` ERC, DRC and exports with SHA-256 manifests. It sits downstream of
AIPE-Electrical-Design in the AIPE-Workflows pipeline. Its output is an AI-generated engineering prototype for human
review: nothing has been fabricated, energised or measured.

## Features

- Requirement-driven generators (`automation/dab_v1`, `automation/sic_v3`, `automation/kicad_tools`): schematics with
  project libraries, insulation-aware placement, a deterministic grid router with fine-pitch row escapes, pour nets,
  rip-up, time budget and checkpoints.
- Net classes and `.kicad_dru` rules derived from an IEC 60664-1 reference table; values are documented review inputs
  and are never relaxed by the code.
- Native verification: `kicad-cli sch erc`, `pcb drc --schematic-parity --severity-all --refill-zones`, exports
  (Gerber, drill, BOM, placement, STEP, PDF, netlist) with hashed manifests; netlist-equality, routing-quality,
  layout-metric and copper-island checkers.
- Engineering knowledge base (skills, rules, component records) with traceable manufacturer sources.
- Worked examples: SiC buck V1–V3 and the 10 kW dual-active-bridge three-board set DAB-V1.

## Installation

To try it (no KiCad, no clone needed):

```text
python -m pip install "aipe-pcb-agent @ git+https://github.com/AIPE-Labs/AIPE-PCB-Agent@v0.4.0"
aipe-pcb self-test      # 22 checks of the pure-Python parts; says what it does not show
aipe-pcb describe       # every command, and whether it needs a clone or KiCad, as JSON
aipe-pcb doctor         # what is installed here
```

The wheel installs one top-level Python package named `automation` (import `automation.dab_v1`, ...). The name is
generic, so use an environment of its own: another distribution that also provides `automation` would collide with it.

To generate boards you need a clone of this repository and KiCad 10; the wheel carries the code and the DAB
requirement files, not `examples/`, `knowledge/` or the tests:

```text
git clone https://github.com/AIPE-Labs/AIPE-PCB-Agent && cd AIPE-PCB-Agent
python -m pip install -e ".[test]"          # Python 3.10+; numpy, PyYAML, Shapely, SciPy, jsonschema, pytest
bash automation/setup/install_kicad_ubuntu.sh   # Ubuntu 24.04; elsewhere install KiCad 10 yourself
aipe-pcb doctor --require-kicad             # exit 0 when a board can be built here, 3 when KiCad 10 is missing
```

## Usage

```text
python -m pytest -q
python -m automation.knowledge.query "recommended layout practices for an isolated SiC gate driver"
aipe-pcb new-project --project-dir <dir> --request <request.json>   # requirement set with a design run's devices
aipe-pcb new-project --project-dir <dir> --from-workflows <run dir>  # the same, from an AIPE-Workflows run directory
aipe-pcb build --project-dir <dir> --board primary-power             # generate, route, verify; one JSON object on stdout
aipe-pcb summary --project-dir <dir>                                 # the stored result of all boards
```

`build` answers with one of six outcomes, also as its exit code: `generated_clean` 0 (the only pass), `failed` 1,
`refused` 2, `not_executed` 3 (no KiCad 10), `generated_not_clean` 4 (findings or open connections, listed),
`partial` 5 (only some stages asked for). The three example boards end as `generated_not_clean` today: connections
stay open. The whole interface, with the request and summary formats, is in
[docs/workflows-interface.md](docs/workflows-interface.md).

Without KiCad the KiCad-dependent tests skip and say so; CI also runs the whole suite on a runner with KiCad 10, where a
skip is a failure (`AIPE_REQUIRE_KICAD=1`). `build --time-budget <seconds>` time-boxes the router (default 2700): unrouted
connections are counted in the summary, the board is still saved and verified.

## Project Information

- Version: 0.3.0 ([changelog](CHANGELOG.md))
- Status: experimental prototype - commands, file formats and capability ids may change between releases without a
  migration note. The three DAB-V1 boards are regenerated from their requirement files by CI on a clean Ubuntu
  runner with KiCad 10.0.8 (run of 2026-11-29: 37 / 37 / 49 minutes for primary / secondary / control): ERC 0, no DRC
  finding other than open connections, netlists equal, exports complete - and 26 / 23 / 61 connections still open.
  The power boards reproduce the workstation result of 2026-10-21 exactly; the control board's router is cut by its
  45-minute time box, so its result depends on machine speed (24 open on the workstation). These are routing
  candidates, not finished boards; see [scope and limits](docs/scope-and-limits.md). The SiC buck examples (V1 to V3) are archived outside the
  working tree; their V3 boards recorded zero native ERC/DRC findings on a workstation and are not regenerated in CI. No board has been fabricated.
- Developer: Fulong Li
- Organisation: Spirit Connect / AIPE Labs
- License: code - MIT ([LICENSE](LICENSE)); KiCad library data under `examples/*/libraries` - CC-BY-SA-4.0 with the
  KiCad library exception (`examples/dab-10kw/control/libraries/LICENSE.md`).

## Documentation

- [Interface for agents and scripts](docs/agent-interface.md), [scope and limits](docs/scope-and-limits.md) - what is
  checked, how far the boards are from finished, what breaks outside 10 kW
- [Automation architecture](docs/architecture.md), [workflow and acceptance gates](docs/agent-workflow.md),
  [PCB design rules](docs/pcb-design-rules.md), [knowledge system](docs/knowledge-system.md)
- DAB-V1: [example README](examples/dab-10kw/README.md), [architecture review](docs/dab-10kw/architecture-review.md),
  [review report](docs/dab-10kw/review-report.md), [routing remediation](docs/dab-10kw/routing-remediation.md)
- SiC buck examples and milestone history (former README): [docs/history.md](docs/history.md),
  [V3 package](https://github.com/AIPE-Labs/AIPE-PCB-Agent/tree/24fbfee/examples/sic-buck-400v-200v-5kw-v3)
  (archived, see [docs/history](docs/history/README.md))
- [Host environment](docs/environment.md), [installation plan](docs/installation-plan.md),
  [CI tests](.github/workflows/tests.yml),
  [CI board generation](.github/workflows/dab-boards.yml), [automatic release](.github/workflows/release.yml), [task briefs of each generation](docs/history/README.md)
