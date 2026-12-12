# Changelog

## History rewritten - 2026-12-10

The history of this repository was rewritten once to remove a personal file-system path. No version number changes.

- What changed: in recorded absolute paths, the account segment of a Windows user-profile path is now the word
  `user` (288 occurrences in 73 file versions over the whole history). The rest of each path is unchanged.
- Recorded checksums: where a file changed in this way and its SHA-256 was recorded elsewhere in the repository, the
  recorded string was replaced by the SHA-256 of the rewritten file (31 digests in full form, 21 in the shortened form
  of `docs/dab-10kw/review-report.md`), so that records still match their files at every release. No other value,
  measurement or result changed; code is unchanged.
- Commit ids: all 91 commits have new ids. `docs/history-rewrite-2026-12-commit-map.txt` lists old and new id of each;
  commit ids quoted in documents and code (192 references in 25 files) were translated with it.
- `main`: `2d2f539e2bf4c0e3d98a116f4f208ad29ea43942` became `45fc0250dd6c55c2c4b0c2b8db7a801e818fe46f`.
- Tag and release `v0.2.1` were recreated on that commit, which is the equivalent of the one they pointed at.
- Tag and release `v0.2.0` were removed on the owner's decision and not recreated. The commit they pointed at,
  `031954746c0a5fdb0ead3544a80288a86f82c0fc`, is in the history of `main` as
  `24fbfeeaa0acd66eef4a2ff6ce05de965b09d7c0`.
- Clones and forks made before 2026-12-10 hold the old history and cannot be fast-forwarded; clone again.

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
  archives and every whole-board `board.step` export (about 590 MB). They remain at commit `7bbce1d`.
- Two tests that could only guard those copies or skip.

## 0.1.0 - 2026-10-21

First declared version: SiC buck V1 to V3 and the 10 kW DAB three-board set, generated on a Windows workstation.
