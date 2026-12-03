# Facts, observations, hypotheses (2026-12-03)

## Based on user-provided saves and in-game screenshots
- Game version observed: **1.1.99 beta**.
- A game-created sample save held **32 racks**: 22 first floor, 4 second floor, 6 DMZ.
- Racks' Y positions distinguish the floors: first floor around **1**, second floor around **6**.
- Additional installed hardware was visible in a second example save: server, switch, router, firewall, patch panels, cabling/SFP, SAN.
- Historical reference table from a third-party save editor includes **512** first-floor positions, **24** DMZ positions and **one other** position; redistribution status not known.

## Direct response from Waseku on Discord (relayed by user, 2026-12-03)
- Second-floor rack placement: **"same as first floor, copy paste and raise"**.
- Waseku does not publish an exact binary save specification and creates data through multiple game scripts.
- Official supported modding is currently limited to moving/static objects, without functional scripting; no public plan for full scripts support due to security concerns.

## Inferences — NOT yet proven
- The second floor may expose all **512** first-floor X/Z locations at Y+5. Only four second-floor pads were directly observed in a save.
- Unseen second-floor pad UIDs are **unknown**, not derivable from the four samples.
- The previous cost and 457-rack blueprint is a planning hypothesis, not a fully validated, wired, operating datacenter.

## Known failure
A directly edited save with one new rack caused the game to hang on loading. It was syntactically decodable but **not** known to be game-loadable. Do not retry it. Cause is unconfirmed.
