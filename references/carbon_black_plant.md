# Carbon black plant: what to look for on the P&IDs

A furnace black plant is usually drawn as a set of sheets that follow the product. Use this as a
checklist while reading, and to name equipment types consistently.

## Units, in process order

| Unit | Typical tag | What to capture |
|---|---|---|
| Feedstock oil storage | T-, TK- | Heating coils or tracing, level (LT/LAL/LAH), temperature, tank farm transfer pumps |
| Feedstock oil system | P-, S-, E-, F- | Duplex strainers/filters (PDI), main feed pumps A/B with check valves, oil preheater (steam, hot oil or smoke exchanger), additive injection (potassium salt solution), flow to each reactor |
| Combustion air | B-, K-, C- | Main air blower, air flow (FT/FE), air preheater (smoke to air), hot air duct to the reactor |
| Fuel | — | Natural gas or oil to the burner, burner management system (BMS) shutdown valves, flame scanners (BE/BS) |
| Reactor | R- | Combustion zone, choke/throat, reaction zone, quench points (often several, selected by valve), refractory, oil injectors, skin or outlet temperature (TT), pressure |
| Heat recovery | E-, HE- | Air preheater, oil preheater, waste heat boiler; temperatures in and out |
| Secondary quench | — | Water spray to cool smoke before the filter (TIC on filter inlet) |
| Main unit filter | BF-, F- | Bag filter compartments, pulse or reverse-air cleaning, dP across bags (PDT), inlet temperature, explosion vents |
| Tail gas | — | Tail gas to dryer burner, boiler, flare or thermal oxidiser, CO/O2 analysers (AT) |
| Conveying | B-, C-, CY- | Pneumatic conveying blower, cyclone, rotary valves |
| Micro-pulveriser | M-, MP- | Grinds grit before pelletising |
| Pelletiser | PL-, M- | Pin mixer, water and binder (molasses/lignosulphonate) addition, ratio control to carbon black rate |
| Dryer | DR-, D- | Rotary dryer fired by tail gas or gas, dryer temperature and outlet moisture |
| Screening and magnets | SC-, MS- | Screens, magnetic separator, oversize return |
| Storage and packing | SI-, SL-, H- | Silos, level, bagging and bulk loading |

## Control loops you should expect

- **Oil-to-air ratio** (FFIC on oil, with the air flow as the wild stream). Sets the grade. Often with a potassium additive ratio loop too.
- **Air flow** to the reactor (FIC on the blower or damper).
- **Quench** (TIC at the reactor outlet moving quench water). Quench position or valve selection sets residence time.
- **Oil preheat temperature** (TIC on the preheater).
- **Air preheater outlet temperature** (often indication only).
- **Filter inlet temperature** (TIC moving secondary quench water) to protect the bags.
- **Bag filter dP** (PDI/PDIC) and cleaning sequence.
- **Pelletiser water ratio** to carbon black rate.
- **Dryer temperature** (TIC on the burner or tail gas).

## Interlocks and safety devices

- BMS: oil and fuel shutdown valves (XV, SDV) close on flame failure, low air flow, high reactor temperature or loss of quench.
- Explosion vents and rupture discs on the filter and conveying system.
- Relief valves on the oil system and steam lines.
- Draw only what the drawing shows. Cause-and-effect detail usually lives in a separate chart.

## Common reading traps on carbon black drawings

- Oil injectors at the throat are often drawn as several small nozzles fed from one ring header. Model the header as one node and note the number of injectors in `attrs`.
- Quench is often drawn at several positions with block valves. Capture each position as a separate edge with `at`.
- The same TT number can appear on the reactor outlet and on the filter inlet on different sheets. Check the full tag, not just the number.
- Air preheater and oil preheater are both heat exchangers with two streams. Keep the two sides separate by medium.
- Off-page connectors (smoke to filter, tail gas to dryer) link the sheets together. Record every one.
