# Changelog

## 0.4.1 - 2026-12-15

### Fixed
- **The install line of 0.4.0 could not build a routed board.** `aipe-pcb build` failed at the copper stage with
  `ModuleNotFoundError: No module named 'shapely'` in an environment made as documented (a virtual environment with
  the wheel, KiCad 10 from the install script): the pour rectangles are merged with Shapely in the interpreter that
  runs `aipe-pcb`, and the wheel listed Shapely only as the extra `geometry`. Shapely 2 is now a dependency of the
  wheel. Found by the first full builds of AIPE-Workflows through 0.4.0.
  Why our CI did not see it: the three routed boards were built from a checkout with the system interpreter, where
  the KiCad install script had put `python3-shapely`; the job that used the installed wheel in a clean environment
  built only the stages `schematic,floorplan` and never reached the copper stage.
- `aipe-pcb doctor` said `can_generate_boards: true` in that environment. It now also imports numpy and Shapely in
  its own interpreter, lists what is missing in `missing_for_board_generation`, and exits 3 with `--require-kicad`.
  `build` and `verify` use the same detection and answer `not_executed` (exit 3) before any board is touched, instead
  of `failed` after the first stages.
- `doctor` prints `outcome` (`ready` or `not_executed`) and `reason` like every other command; the contract said so
  and 0.4.0 did not do it. Without `--require-kicad` its exit code stays 0.
- The heading of 0.4.0 below said 2026-12-14; the tag was created on 2026-12-15.
- `automation/setup/install_kicad_ubuntu.sh` stopped when any repository configured on the machine failed the index
  refresh, also one unrelated to KiCad (seen on a CI runner: a vendor repository answering 403). The refresh may now
  report errors; the installation of the packages decides.

### Added
- `tools.host_numpy` and `tools.host_shapely` in `doctor` and in every summary (the pours depend on Shapely).
- CI, in the workflow a release waits for: one board (`primary-power`) is built in full from the installed wheel, in
  a virtual environment that holds nothing but the wheel and its dependencies, with the checkout deleted, and must
  come out with the recorded counts. It runs on every pull request and on every push to `main`; the release is
  tagged only after it has passed.

## 0.4.0 - 2026-12-15

Boards for a design run, from the installed package: another program (AIPE-Workflows first) hands over a board
request, calls `aipe-pcb build` in a directory of its own and reads one JSON summary. The contract is
[docs/workflows-interface.md](docs/workflows-interface.md). The three example boards are unchanged and still end as
`generated_not_clean`: connections stay open.

### Breaking changes
- **`requirements/selection.json` (schema 1) and `new-project --selection` are removed.** A selection without voltage
  ratings is what the new voltage check exists to prevent. *Use this instead:* a board request, schema
  `aipe.pcb-agent/board-request/1` (bridge devices with `vds_rating_V` and the run's nominal `dc_bus_V`), passed as
  `aipe-pcb new-project --project-dir DIR --request REQUEST.json`. A directory that still holds a `selection.json` is
  refused with this advice; the file is not deleted. `python -m automation.dab_v1.selection` is gone with it.
- **`new-project --from-workflows` takes the directory of an AIPE-Workflows run, not the path of one envelope file.**
  The nominal bus voltages come from the run's requirements record, which the single file did not hold. *Use this
  instead:* `--from-workflows RUN_DIR` (it reads `tasks/semiconductor-screening/envelope.json` and
  `tasks/requirements/envelope.json`), or write a board request and pass it with `--request`.
- **`aipe-pcb doctor --require-kicad` exits 3 instead of 2** when a board cannot be built, the same code as the
  `not_executed` outcome of `build`. *Use this instead:* test for 3; exit code 2 now always means `refused`.
- Stdout of `new-project` is one JSON object with `outcome` and `reason` (`written`, exit 0, or `refused`, exit 2)
  instead of human-readable lines; the readable line is on stderr.

### Added
- `aipe-pcb build --project-dir DIR --board BOARD|all [--time-budget S] [--stages ...] [--resume]`, `aipe-pcb verify`
  and `aipe-pcb summary`. Stdout is exactly one JSON object; the exit code is the outcome: `generated_clean` 0 (the
  only pass: no ERC or DRC finding of any severity, nothing open, netlists equal, exports complete), `failed` 1,
  `refused` 2, `not_executed` 3, `generated_not_clean` 4 with `not_clean_reasons`, `partial` 5.
- Summaries `DIR/summary_<board>.json` and `DIR/summary.json`: outcome, tool versions, hashes of the requirement
  files, the design rules and the request, which request fields were used and which ignored, ERC and DRC counts by
  severity, routing counts, per-file hashes, wall times. JSON Schemas for the request and both summaries ship in the
  package (`automation/dab_v1/schema/`); `describe` names them.
- The board request is refused, before anything is written, for a package other than a discrete TO-247-4, for a
  `vds_rating_V` below the bus voltage of the requirement file, for a `dc_bus_V` above it, and when malformed. No
  derating margin is checked, and every summary says so.
- The board build runs from the installed wheel without a clone: nothing is read from or written to the repository
  root; scratch files and router checkpoints are under `DIR/.work/`. CI builds a board from the wheel in an empty
  directory with the checkout deleted.
- The router reports the work it did (`routing.expansions`: nodes expanded by its searches, independent of machine
  speed) and what stopped it (`routing.stopped_by`: `completed` or `wall_time_limit`); `routing.counts_depend_on_machine_speed`
  is true whenever the router did not finish on its own, and the `reason` then says so.
- `build --resume` skips the stages whose hash records under `DIR/.work/<board>/` still describe the files on disk.
- The newest ERC and DRC reports are also at `verification/erc|drc/latest/<board>/`.
- `doctor` checks KiCad's own Python for `pcbnew` and numpy, no longer asks for a clone, and prints the `tools` block
  of a summary; `doctor` and `build` use one detection.

### Changed
- **Default router time limit per board** (it was 2700 s for every board, as the `--time-budget` of the pipeline):
  6000 s for the two power boards, 2700 s for the control board. Measured reason: the power boards route the same
  copper in 1336 to 2278 s on GitHub runners of one kind, so 2700 s was close enough for a slow machine to cut the
  routing and change the result. Their router finishes on its own; the limit is now only a safety net, and CI fails
  when a power board is not `stopped_by: completed` or differs from the recorded counts (2501 tracks / 436 vias /
  26 open; 2598 / 449 / 23). The control board's router does not finish inside its limit: its counts depend on the
  machine (46, 30 and 28 open connections on three runs at 2700 s; 18 at 9000 s, still not finished) and its summary says `stopped_by: wall_time_limit`. A
  caller's own timeout must exceed the limit plus about 15 minutes of verification and exports.
- A schematic with ERC findings no longer stops the build: the board is routed and verified and ends
  `generated_not_clean` with `erc_errors` or `erc_warnings`.
- A control-board build that writes no records (candidate trials, the placement test) exports its netlist next to its
  own board instead of into the tracked `design/netlist_control.xml`; the KiCad test job fails when the suite changes
  a tracked file.
- The KiCad install script retries the PPA step.
- `aipe.yaml`: `type` is `tool` instead of `agent`. The repository is a set of deterministic generators with a command
  line; no part of it acts on its own.

### Not in this release
- A work budget (`--work-budget`, expansions instead of seconds) that would make the control board reproducible on
  any machine: the option is refused. Measured for it: one signal order of the control board costs 171 million
  expansions; the numbers are in section 6 of the contract. Planned for 0.5.0 with about 200 million expansions
  for the control board, which means 50 to 70 minutes of routing on a runner and needs the caller's agreement first. The import name stays `automation`; the rename to `aipe_pcb` is planned for 0.5.0.

### Fixed
- `python -m automation.sic_v3.verify_package` and `review_package` no longer fail at their first file read when the V3
  example is not in the working tree. They say that it was archived in 0.2.1, name the commit that holds it and the
  command that restores it, and exit with code 3.
- The check `historical_designs_unchanged` of the V3 package verification compared the two older buck examples with a
  baseline commit by `git diff`, which lists every file archived in 0.2.1 as changed. It now compares the files kept
  from those examples with a stored manifest, `examples/kept-buck-files.sha256.json` (341 files with size and
  SHA-256). Between 0.2.1 and this change the check could not pass, for a reason unrelated to the designs.

### Added (maintenance)
- `python -m automation.verification.kept_examples`: compares the kept files with the manifest (exit 0 unchanged,
  1 changed); `--write` rewrites the manifest after a deliberate change. A test in the normal suite fails when a kept
  file is changed, added or removed without the manifest.

## 0.3.0 - 2026-12-13

### Added
- Command line `aipe-pcb`: `describe` (commands, what each needs, inputs, outputs and exit codes as JSON), `doctor`
  (what is installed: Python, KiCad 10, optional packages, a checkout), `self-test`, and `new-project` (the DAB
  requirement files in a directory of your own, optionally with a design run's device selection).
- `aipe-pcb self-test` runs from an installed wheel in an empty directory without KiCad: 22 checks, 19 of them
  against values that do not come from this code (IEC 60664-1 table rows, hand-solved router cases, footprint counts
  measured by KiCad, values of the requirement files), 3 against stored digests. It ends by saying that no KiCad file
  was generated and no ERC or DRC was run.
- The wheel now carries the DAB requirement files (`automation/dab_v1/template`, kept identical to
  `examples/dab-10kw/requirements` by a test).
- `aipe.yaml`: `quickstart` (one install line from the release tag, self-test, first command) and five `tasks`.
- CI: the manifest is validated with the AIPE-Registry validator (v0.3.4), alone and together with AIPE-Core's; a job
  installs the built wheel into a clean environment and runs the manifest's self-test and first command in an empty
  directory on a runner without KiCad.
- `.github/workflows/release.yml`: after the `Tests` workflow has succeeded for a push to `main`, a version in
  `pyproject.toml` that has a changelog section and no tag yet is tagged and released automatically. A tag is never
  moved or deleted by it.

### Changed
- Releases are no longer made by hand: merging a pull request that raises the version releases it.
- README and manifest state that the wheel installs a top-level package named `automation`, and which commands work
  from the wheel and which need a clone of the repository.

### Known and unchanged
- The board generators, the knowledge base and the tests need a clone of the repository; only `self-test`,
  `describe`, `doctor` and `new-project` work from the installed wheel.
- `automation/sic_v3/verify_package.py` cannot run since 0.2.1: the V3 example it verifies was archived out of the
  working tree, and its comparison of the older examples with a baseline commit would report the archived files as
  changed. This is unrelated to the design; the check is kept and will be re-based in a later release.
- `status` stays `experimental` and `maturity` stays `prototype`: commands and file formats may still change between
  releases without a migration note, and the documented case (the DAB boards) runs end to end in CI with open
  connections reported.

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
