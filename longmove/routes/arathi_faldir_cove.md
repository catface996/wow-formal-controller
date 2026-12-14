# Arathi west coast: the way to Faldir's Cove (-2118,-2011) and back

Notes, not a waypoint route: `python -m longmove.waypoints walk` cannot do the swim (every point goes through
`/api/longmove/start`, which follows the server's route along the sea floor). wow commander msg_49e5979142f6,
2026-12-14.

## Why

The server's route to the cove goes along the sea floor (z -16 to -55, water memory id 9 centred near
(-2519,-1634), r about 200). 390-600 yd under water with 60 s of breath: no. On 2026-12-14 05:21-05:25 the long move
looped twice at the same water (a detour round the water, then the next path_plan back to the same entry point).

## The way (west to east, then the cove)

1. **West shore (-2667,-1473) to east shore (-2430.6,-1749.4,0.67): walk, 396-445 yd, path_plan complete.**
   Along the shore and the shallows, z 0.67 or higher. Longmove, `walk_only`, with that end. An end at
   (-2386.3,-1767.9) is refused: it lies 3 yd from water memory id 9's under-water stop at (-2385.1,-1765.4,-18.1).
   Walked 2026-12-14 05:30-05:33.
2. **East shore (-2437,-1749) to the landing (-2133.3,-1922.1): surface swim, 349 yd.**
   A move_to every 40 yd on that line, z at the surface (-1.9 to 0.9):
   (-2402,-1769) (-2367,-1789) (-2333,-1809) (-2298,-1828) (-2263,-1848) (-2228,-1868) (-2194,-1888)
   (-2159,-1908) (-2133,-1922). No fatigue and no breath loss at the surface. Done by the navigator, all five ashore
   05:44. Watch every member's breath and fatigue. Before 417caae and its follow-up, the healer's and mage's guard
   follow dragged them to the bottom (Owenfrost z -28).
3. **Landing to the cove: shore path, path_plan complete, 126 yd from (-2235.8,-1862.4).**

Back: the same in reverse (cove, landing, swim west-north-west to the east shore, then walk the shore to the west
shore).

## Hazards on the way

- Bluegill murlocs (L29) at the west shore water's edge.
- The swim must not stop under the surface: a stop of about 10 s with the bar draining starts A_breath.
