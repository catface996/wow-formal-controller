# grind adopts the main's spot as the centre when a centre move stops short at a crowd

When longmove ends a centre move early because of a fight or a crowd near the end, it reports `near_target: {left_yd, crowd?}` in its brief state. Before this commit, grind ended on the first move ("没走到中心 ...") and counted `moved_fail` on later ones. Now, in the `moving` branch, a stopped move with a `near_target` dict, the main farther than `near_center_yd` from the centre and a known main position makes the main's x,y the centre. It overwrites `cfg["centers"][ci]` with that point (z from the main when numeric), logs `center="moved_here"` ("中心改为当前位置"), and then runs the normal arrived path (swimming check, `moved_fail = 0`, `z_check`, idle). Pulls then use `core.pick` as before, and `core.ready` handles rest.

Watch for: the rewrite of `cfg["centers"][ci]` lasts for the rest of the run, so later visits walk to the shortened spot and can move it again each time (likely). The trigger does not check that the stopped move is grind's own (`lm["to"] == my_move`) (confirmed, rare). With longmove's non-default `resume_after_retreat=1`, a big retreat near the end also produces `near_target`, and grind would set up where the party just ran from (confirmed, config-dependent). None of these blocks the commander's request. Danger, stuck, water and retreat stops (default config) still end the first move.

**Verdict**: APPROVED

## High-level view

The change is one extra branch in front of the arrived check, and it relies on a single signal. In longmove, only `_stop_near` sets `near_target`, and `start()` clears it (engine.py:2243) before the phase becomes `moving`. grind enters `moving` only after its own start POST returned ok. So a `near_target` left over from an earlier move cannot reach this check through grind's own moves. Danger refusals and stops, stuck, water and heading stops never set it, so they still take the old `not_arrived` path. The third CentreHere test pins that for the first move.

Pull safety does not depend on where the centre is. `core.pick` applies the level band, `alone_yd`, `line_yd`, `elite_yd` (no pull at all while an elite is within 60 yd of the main), the `--avoid` circles and no-go zones in `g.zones`, `bounds` and the water points the same way around any centre. `core.ready` still gates hp and mana. A crowd that `_crowd_at_end` reports because it contains an elite therefore blocks pulls near that elite. grind then runs dry and rotates through `empty_s`/`next_center`, or uses the single-centre "stay" rule. It does not pull into the elite.

Rewriting `cfg["centers"][ci]` keeps the data consistent: `go_center`'s single-centre "stay" check, `z_check` and `wet_points` all read the new point. The cost is that the original camp centre is forgotten for the rest of the run, and it survives only in the `moved_here` line's `old` field. `z_check` on this arrival always gives dz 0, because the centre's z is now the main's z.

<details>
<summary>Issues (5)</summary>

1. **Centre drift across rotations** — every later visit walks to the shortened point and can shorten it again, up to ~100 yd each time (longmove's base `near_fight_yd`), with no limit on total distance from the original. Keep the original centre and walk back to it on later rotations, or cap the total drift from it.
2. **No own-move check on `near_target`** — another client's move that ends with `near_target` while grind is in `moving` would move grind's centre to wherever that move left the main. Capture `my_move` before it is cleared and require `lm.get("to") == my_move` for the adopt branch.
3. **Retreat near the end with `resume_after_retreat=1`** — in that config a big retreat near the end ends through `_stop_near` with `near_target` set, and grind adopts the spot the party retreated from. Skip the adopt when the brief state carries `retreated`, or document that this only holds for the default config.
4. **New centre not checked against the water memory** — `move_to_center` refuses a centre in the water memory, but the adopted point is only checked through the main's `swimming` flag, and only on the first move. Run `in_water` on the new point before adopting it.
5. **Test gaps** — no test for a revisit of the rewritten centre, the `--center` path (no `centers`), a main position without z (z fallback), `moved_fail` reset from a value above 0, the first-move swimming check after an adopt, or `near_target` from a foreign move. Add at least the revisit and the z-fallback cases.

</details>

<details>
<summary>Details</summary>

### Why a leftover near_target cannot fire, and where the trigger is still loose

`_stop_near` (engine.py:1489-1500) is the only writer of `near_target`, and it stops the move at once. `start()` clears it synchronously inside the POST grind waits on (engine.py:2243-2244). A refused start (danger, water, zone) returns before that reset, but grind then never enters `moving`.

What the branch does not check is whose move it was. `stop_my_move` compares `lm["to"]` with `self.my_move`. The new branch clears `my_move` a few lines earlier and never compares (runner.py:517-523). If an operator or another agent stops grind's walk and starts their own, and that move ends with `near_target`, grind would treat the main's current spot as its centre. The map in `cs[ci][0]` would stay the same even if the main had changed maps. This is confirmed but rare. Before this commit the same situation ended grind or counted a failure, which was the safer outcome.

### Interaction with the other longmove stop reasons

Danger stops do not set `near_target`, so they still end the first move and count `moved_fail` on later moves. Neither do stuck, heading, water or straggler stops. Retreats are the edge case. Longmove sets `near_fight` for "a fight (or retreat) that begins within near_fight_yd". With the default `resume_after_retreat=0` (longmove/config.py:140), `_stop_retreat` runs first (engine.py:2474-2478) and sets `retreated`, not `near_target`, so grind ends as before. With `resume_after_retreat=1`, the same retreat ends through `_stop_near`. grind then adopts the spot where module 2 just ran from something it judged unbeatable. `elite_yd` covers elites still in view, but it does not cover a normal mob pack that caused the retreat (confirmed, config-dependent).

### Pull safety around the adopted centre

```
          original centre (end)
             x  <- crowd: hostiles within 60 yd (NEAR_CROWD_YD), >=3 or one elite/rare
            /
  left_yd  /   up to ~100 yd (base near_fight_yd) for a crowd stop, <=40 for a plain near_fight stop
          /
   main ● = new centre, radius_yd 80 around it
```

With `left_yd` up to ~100 and `radius_yd` 80, much of the camp can sit outside the new radius, so grind may see only the crowd's near edge and then run dry and rotate after `empty_s`. An elite in the crowd blocks every pull while it is within `elite_yd` of the main, and blocks any mob within 60 yd of it or of the path to it (core.py:231-289).

The adopted point is not run through `in_water` the way `move_to_center` checks a configured centre (runner.py:627-630). On the first move the existing `swimming` check still runs after the adopt. On later centre moves nothing checks the water. That was also true of a normal arrival 30 yd from the centre, but now the main's spot becomes the stored centre (likely low impact).

### The rewrite of cfg["centers"][ci] over the run

The lasting effect is on later rotations. With several centres, grind comes back to `ci` and walks to the shortened point. If a fight starts within 40 yd of that point on the way, or a crowd is seen at it, the stop repeats and the centre moves again, measured from the new end. The approach direction depends on which centre grind came from, so the drift is not even along one line. Nothing limits the total distance from the original camp. After a few rotations the centre can be somewhere the operator never chose, though still on the same map (likely). The original survives only in `moved_here.old`. It is worth deciding whether "this centre" means "for this visit" or "for this run". If it means "for this visit", keeping the original next to the override and restoring it on the next `go_center` would stop the drift.

`z_check` right after the adopt compares the main's z with itself and never warns. That is correct for the point the main stands on, but the "you arrived on another floor than the configured centre" warning is lost for this arrival.

### Logging

An adopt writes `center="moved_here"` (with `old`, `new`, `left_yd`, `why` and the Chinese text). It then writes the existing `move_to_center="arrived"` on the first move and `center="arrived"` with `stopped_near`. Anyone reading logs for "did the first move arrive" now has to look for a preceding `moved_here`, because `arrived` no longer means the configured centre was reached.

### Tests in CentreHere

The three tests cover the first move adopting the main's spot (state, `self.center`, the rewritten `centers[0]` including z, the `moved_here` fields, no `not_arrived` line), a later centre (`ci` stays 1, `moved_fail` 0) and a danger-style stop without `near_target` that still ends the first move. The full suite (`timeout 1200 python3 -m unittest discover -s grind/tests -t .`) ran 101 tests, all passing in 0.1 s.

Not tested: a revisit of a rewritten centre (the drift); the `--center` path with empty `centers`, where only `self.center` changes; a main position with no z or a non-numeric z (the `cs[ci][3]` fallback); `near_target` together with `phase` "arrived", or with the main already within `near_center_yd` (the adopt must not fire); `moved_fail` reset from a value above 0 (the later-centre test starts at 0, where the old code would have produced 1, so it checks the new branch but not the reset); the first-move swimming refusal after an adopt; and a `near_target` from a move whose `to` is not grind's. The later-centre test does not assert `cfg["centers"][1]`.

</details>

<details>
<summary>File map</summary>

`grind/runner.py` — the adopt branch in `tick()`'s `moving` state (lines 523-540): set `self.center`, rewrite `cfg["centers"][ci]`, log `moved_here`, continue as arrived.

`grind/tests/test_grind.py` — new class `CentreHere` (lines 710-747), three tests.

Full diff: `git show 407ec71` in `/home/catface/Desktop/wow/wow-formal-controller`.

</details>
