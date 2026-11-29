# V2 baseline (six files)

The frozen V2 release was removed from the tree (see `docs/history/README.md`; the complete release is at commit
`b0e0710`). These six files stay because the acceptance gates of the V2.1 schematic generator
(`automation/kicad_tools/generate_sic_schematics.py: verify_wired`) compare a new generation with them: the design
rules, the net-class settings and the exported netlist of each V2 board.
