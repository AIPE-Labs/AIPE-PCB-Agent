# Scope and limits

What the generated boards are, what is checked, and where the generator stops applying. Written for someone deciding
whether to rely on a result.

## What is checked

| Check | Against | By |
|---|---|---|
| ERC | KiCad's electrical rules on the generated hierarchical schematic | `kicad-cli sch erc` |
| DRC with schematic parity, zones refilled | the generated `.kicad_dru`: net-class clearances derived from the insulation table in `requirements/design_constraints.yaml` (IEC 60664-1 reference values: clearance by impulse voltage, creepage for pollution degree 2 / material group I, 8.0 mm between hazardous and SELV domains), minimum track, via and hole sizes | `kicad-cli pcb drc` |
| Netlist equality | part model = schematic = board, pad by pad | `automation/verification` |
| HV-to-SELV barrier | 8.0 mm on every copper layer and across the stack | geometry check |
| Pour continuity | every power pour is one island | Shapely on the filled copper |
| Layout metrics | gate-loop length, DC-link capacitor distance, sense-line separation and others against design targets | measured and reported; exceeding a target does not fail the run |

## What is not checked

- **Insulation compliance.** The spacing values are table inputs marked to-be-reviewed. Creepage is enforced as a
  copper-to-copper distance; slots, coating, the CTI of the real laminate and the package creepage of the isolation
  parts are not evaluated.
- **Current capacity.** Power nets are pours and the copper area and via count per net are reported, but no
  temperature-rise calculation (IPC-2152) sizes them, and nothing derives them from the converter's currents.
- **Commutation-loop and gate-loop inductance.** Lengths and areas are measured as proxies; no inductance is
  extracted. On the committed DAB boards the driver-to-gate distance is about 52 mm against a 15 mm target.
- **Thermal.** No thermal vias are designed, no board temperature is computed; the heat sink is a reserved envelope.
- **EMC, signal integrity, manufacturability** beyond KiCad's DRC (no DFM rule set of a fabricator, no assembly review).
- **Pin tables.** Several are transcribed and flagged for confirmation against the datasheet in
  `requirements/components.yaml`.

## How far from a finished board

The grid router is deterministic and time-boxed. On the DAB example it leaves 26, 23 and 61 connections open
(primary, secondary, control; CI run of 2026-11-29). The control board's router stops at its 45-minute time box, so
a faster machine routes more of it (24 open on the original workstation); the DRC reports them, and `verify` fails while they exist. Between a netlist check and a board one would send
to a fabricator, these boards are a **placed, mostly routed, rule-checked proposal**: correct connectivity where
routed, correct spacing classes, sensible partitioning, and not yet a power-stage layout. The largest missing pieces,
in order: completing the routing; a gate-drive layout placed for loop area rather than routed after the fact;
commutation-loop design with extracted inductance; copper and via sizing from the currents; thermal vias and the
real heat-sink mechanics; isolation slots; and a review by a power-electronics layout engineer, which no check here
replaces. Nothing has been fabricated or energised.

## What follows a design run and what is fixed

Through `requirements/board-request.json` the bridge MOSFETs follow a design run, within the TO-247-4 package the
floorplan is laid out for. The request carries each device's voltage rating and the run's nominal bus voltage: a
rating below the bus voltage of the requirement file, or a bus above it, is refused. No derating margin is checked. Fixed in the requirement files: topology and part count, gate driver and bias supply,
gate resistors, sensing, the heat-sink envelope, board size, stack-up and placement regions. Transformer and
inductor are off-board, connected at terminals, so a magnetics result does not change the boards.

## Power range

The DAB generator assumes discrete TO-247-4 SiC devices soldered into a four-layer FR-4 board with 70 um copper,
off-board magnetics, clip-on heat sinks along one edge, and bus voltages up to 800 V with the 8 mm reinforced gap.

- **Around 3 kW.** The approach holds and becomes easier. The fixed 300 x 150 mm outline, 1200 V devices and 8 mm
  gaps would be oversized; surface-mount devices (TO-263-7, TOLL) and planar or board-mounted magnetics become the
  natural choice, and neither is supported: every package needs its own floorplan.
- **Tens of kilowatts and above.** The assumptions break. At 100 kW and 800 V the bus current is about 125 A and
  the bridge currents are higher; 70 um board copper, through-hole TO-247 leads and board-mounted terminals do not
  carry that, paralleling discretes makes the commutation loop and current sharing the design problem, and the
  loss per device position needs a cold plate the board cannot be built around. The power stage becomes power
  modules on a laminated busbar with a DC-link capacitor bank.

For high power the right deliverable from this repository is therefore not a larger power board. It is the
**gate-driver board** per module (isolated supply, driver, desaturation, Kelvin connection, module-specific
connector) and the **control and sensing board**, with the busbar and module mechanics in AIPE-CAD-Agent. The
insulation rules, the isolated-driver blocks, the schematic and verification tooling and the knowledge base (which
already holds an analysis of a half-bridge-module driver board) carry over; the floorplans and the power copper do
not. A board request naming a power module is refused by `aipe-pcb new-project` with that explanation instead of
producing a board for a part that does not fit it.
