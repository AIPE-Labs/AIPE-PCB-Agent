# Changelog

## 0.2.1 - 2026-11-30

### Fixed
- `automation/setup/install_kicad_ubuntu.sh` retries when a package mirror refuses a download.

### Removed
- From the working tree, not from history: the generated outputs of the buck examples (`examples/buck-48v-24v-1kw`,
  `examples/sic-buck-400v-200v-5kw`, `examples/sic-buck-400v-200v-5kw-v3`), about 130 MB. The input and record files
  the test suite reads stay (about 30 MB). `docs/history/README.md` gives the commit that holds everything and the command that
  brings a directory back.

## 0.2.0 - 2026-11-29

First release from the AIPE-Labs organisation.

### Added
- `LICENSE` (MIT).
- CI job that installs KiCad 10 and runs the whole test suite; with `AIPE_REQUIRE_KICAD=1` a KiCad-dependent test
  that skips is a failure. `automation/setup/install_kicad_ubuntu.sh` installs KiCad 10 on Ubuntu 24.04.
- CI workflow `DAB boards`: regenerates each DAB board from its requirement files on a clean runner, runs ERC, DRC
  and the exports, and uploads the result. `automation.dab_v1.clean` and `automation.dab_v1.ci_gate` support it.
- `AIPE_DAB_PROJECT_DIR`: generate the DAB boards in a directory outside the repository.
- `requirements/selection.json` and `automation.dab_v1.selection`: the bridge MOSFETs follow the device selection
  of a design run (TO-247-4 only; other packages and power modules are refused with the reason).
- `docs/agent-interface.md`, `docs/scope-and-limits.md`.

### Fixed
- The DAB pipeline stopped before DRC and exports whenever the router left a connection open, so the open
  connections of a run were reported nowhere; the saved board is now always verified.

### Changed
- Repository address is `https://github.com/AIPE-Labs/AIPE-PCB-Agent`.
- DAB evidence records store paths relative to the repository or project directory, with forward slashes.
- The original task briefs moved from the repository root to `docs/history/`.

### Removed
- From the working tree, not from history: the frozen `examples/*/releases/` copies with their review-package
  archives and every whole-board `board.step` export (about 590 MB). They remain at commit `b0e0710`.
- Two tests that could only guard those copies or skip.

## 0.1.0 - 2026-10-21

First declared version: SiC buck V1 to V3 and the 10 kW DAB three-board set, generated on a Windows workstation.
