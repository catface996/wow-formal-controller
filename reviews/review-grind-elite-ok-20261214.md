# grind --elite-ok: opt-in pulls of named elite / rare mobs

The commit adds `--elite-ok NAME[,NAME]` (cfg `elite_ok`, at most 10 names, default empty). An elite or rare whose name is listed becomes a pull candidate in `pick()` when it is a creature, alone (no other hostile within alone_yd), never part of a pair or pack, and at most the main's level + 3 (`ELITE_OK_ABOVE`). Listed names are also taken out of `bigs`, so they no longer hold off other pulls, and `fight_trouble()` no longer reports them as abnormal. Grind's own centre walks pass the names as `ignore_danger` (with `ignore_danger_in_view`). The direct safety rules hold: a non-listed elite, an NPC, an elite above +3, an elite with a hostile within 20 yd, and an elite in a pair or pack are all never picked. The weak spot is how the names are exempted. The exemption goes by name alone, so a listed mob stops counting as an elite for protection even when grind would never pull it, and the 60 yd elite buffer around other pulls drops to the 20 yd alone_yd check.

Watch for: a listed elite of any level (a +6 one 30 yd from the main) no longer holds off pulls (**confirmed**); a normal mob 21–60 yd from a listed elite is now pulled (**confirmed**); two listed elites 25 yd apart: one is pulled (**confirmed**); `fight_trouble()` stays silent for a listed elite of any level on the party (**confirmed**); one EliteOk test passes on the parent commit and does not test what its name says (**confirmed**).

**Verdict**: NEEDS_CHANGES

## High-level view

The pick rules match the spec. A listed elite uses a +3 cap in place of level_above, with level_below and the grey line unchanged. It cannot form a pair or pack, because `_pair_of` and `_pack_of` already reject BIG ranks. A side effect is that `--level-above 0` still lets +3 elites through.

Taking listed names out of `bigs` is where the protection weakens. `bigs` drives two checks. The first is the hold-off: any elite within 60 yd of the main blocks all pulls. The second is the per-target check: no pull of a mob whose position or path lies within 60 yd of an elite. A listed elite now drops out of both, even when it is not pickable itself (too high, fighting someone else, outside the radius, in a no-go zone). Only alone_yd (20) and line_yd (15) still keep pulls away from it. The per-target check already skips the mob being picked (`b is not m`), so leaving listed elites in that check would not block the elite's own pull. The only part of the hold-off a listed elite needs to escape is `near_main`. To answer the question in the brief: a listed elite should keep blocking pulls of other mobs within elite_yd of it. Only eligible listed elites (creature, within the level band) should be exempt from `near_main`.

`fight_trouble()` exempts listed names without checking level or pull context. A +8 elite of that name, or one that replaced the expected companion of a pair pull (2 on the party, expect 2), no longer adds an abnormal line. The retreat stays as the backstop, as the spec intends. A lone +3 elite scores 3 × 1.2³ = 5.18 against the full-party line of 6, so one normal add or a party average about one level under the main's pushes it over.

Grind's walks pass every listed name as `ignore_danger` with `ignore_danger_in_view`, unconditionally. Grind's own targets only get that pass after an in-view check (normal, at most main + 1); listed elites skip it. So the long move walks on past a camp of four +8 elites of that name in view. The names come after targets under the 10-name cap, so with 10 targets they are dropped silently.

The EliteOk tests cover the main pick path, the +3 cap, the other-elite hold-off, fight_trouble and the walk names. `test_named_elite_is_no_reason_to_hold_off_a_normal_pull` places its elite outside elite_yd and passes on the parent commit, so it does not test the `bigs` change.

<details>
<summary>Issues (7)</summary>

1. **Name-only exemption from `bigs`** — a listed elite that grind would never pull (above +3, busy, out of radius) no longer holds off pulls. Exempt from `near_main` only listed elites that pass the pick's own kind and level rules (**confirmed**).
2. **60 yd elite buffer around other pulls removed** — a normal mob or path 21–60 yd from a listed elite is now pulled. Keep listed elites in the per-target `elite_near` check (it already skips the mob being picked) (**confirmed**).
3. **Two listed elites 25 yd apart** — one is pulled while the other stands inside the 60 yd buffer. Fix 2 covers this. Add a test for it (**confirmed**).
4. **fight_trouble exemption has no level or pull context** — a listed elite of any level, or one that joined a pair pull in place of the companion, is never abnormal. Exempt it only at or below main + 3 and only when the pull was a single one (expect 1) (**confirmed**).
5. **Walk ignore_danger skips the in-view check** — listed names are passed with `ignore_danger_in_view` even when the ones in view are above +3 or in a group. Apply the same in-view gate as for targets (each in view at most main + 3, at most one), or confirm with the commander that an unconditional pass is intended (**likely**).
6. **Listed names lost under the 10-name cap** — with 10 targets the elite_ok names are dropped without a log line. Reserve room for them or log the drop (**confirmed**).
7. **Vacuous and missing tests** — `test_named_elite_is_no_reason_to_hold_off_a_normal_pull` passes on the parent commit (elite at 60.2 yd). Move the elite inside 60 yd. Add tests for two listed elites, a too-high listed elite near the main, kind npc, the grey line or level_below, and the cap ordering (**confirmed**).

</details>

<details>
<summary>Details</summary>

### What a listed elite can and cannot be

`ok_big = big and name in eok and kind in (None, "creature")` gates the pick. Probes on HEAD (main L37 at the origin):

```
named +3 elite alone at 30 yd                 -> picked
named +4 elite                                -> not picked (level)
named elite with kind npc                     -> not picked (big)
named elite, normal mob 5 yd away (pairs=on)  -> not picked (not_alone)
named elite, normal mob 21 yd away            -> picked
named elite at main-5 (L32)                   -> picked (above grey 28)
named +3 elite with --level-above 0           -> picked
```

The +3 cap ignores `level_above`. `_pack_of` sets the opposite precedent: it caps companions at `min(1, level_above)`, "never above --level-above". If a cautious `--level-above 0` run is meant to stay cautious, `top` could be `lv + min(ELITE_OK_ABOVE, level_above + 1)` or similar (**possible**: depends on what the commander wants; the spec only says "at most main + 3").

### Removing listed names from `bigs`

```
                 bigs (before: every elite; now: minus listed names)
                  |
      +-----------+-------------------+
      v                               v
  near_main: elite <= 60 yd       elite_near: elite <= 60 yd of the
  of the main -> no pull at all   target, its path or a pack member
                                  -> not that target (b is not m)
```

The new filter removes listed names from both branches whether or not the elite is pickable. Probe results, HEAD against the parent:

```
+6 named elite 30 yd W of main, normal 30 yd E   HEAD: normal pulled   parent: hold off
normal at 30, named +1 elite 25 yd beyond it      HEAD: normal pulled   parent: hold off
two named +1 elites 25 yd apart                   HEAD: one pulled      parent: hold off
```

In the second case the tank runs 30 yd to the normal mob and ends up about 25 yd from a +1 elite. That is roughly its aggro radius, and the fight moves around after that. The original 60 yd buffer (msg_8deacd5ac8d6) was set for roaming elites, and listed elites can roam as well. The third case meets the spec wording ("no other hostile within alone_yd"). Still, a single pull with a second elite 25 yd away is the situation the retreat is then left to handle.

The narrower fix keeps the commander's intent: listed elites are targets and should not freeze grind just by standing in view.

```python
def _eligible_big(m):   # same rule as ok_big plus the level band
    ...
bigs = [m for m in mobs if rank in BIG]                       # every elite, as before
near_main = [... for b in bigs if not _eligible_big(b) and d2(...) <= ey]
# elite_near unchanged: still skips b is m, so the picked elite does not block itself,
# but a listed elite still blocks other mobs (and other listed elites) within 60 yd
```

With this change, two listed elites 25 yd apart block each other, a normal mob next to a listed elite waits, and a lone listed elite is still pulled.

### fight_trouble and the retreat

The exemption in `fight_trouble()` goes by name only. Probes: a +8 "Kurzen Elite" on the party returns `[]`. A pair pull (expect 2) where the companion stayed and a listed elite joined also returns `[]`, because the count is 2 = expect and the elite line is suppressed. On the parent commit both produced the "（elite）在打队伍" line, which feeds `abnormal_max`. Restricting the exemption to `level <= main + 3` and `expect == 1` keeps it to the fight the spec has in mind.

The retreat is unchanged, as the spec requires. A lone +3 elite against a party of the main's level scores 3 × 1.2³ = 5.18 against a line of 6 (4.2 without the tank or healer near). One same-level normal add, or a party average about 0.8 levels below the main's, triggers a retreat during the elite pull (**likely**: depends on the party's actual levels at run time). The spec allows this, but the +3 cap leaves very little headroom.

### Walk ignore_danger for listed names

`own_targets_ignored()` appends every listed name after the targets, also on the early return when there are no targets or the level is unknown. `start_body()` then sends `ignore_danger_in_view: True`. Probe: four L45 "Kurzen Elite" in view with the main at L37 still produce `{'ignore_danger': ['Kurzen Elite'], 'ignore_danger_in_view': True}`. For targets, the same function only lets a name through when every one in view is normal and at most main + 1 (msg_baf7804a09c9). Listed elites get no comparable gate. The long move then neither refuses nor stops for them, and its memory zones around them are ignored as well (`engine._zones_on` takes `ignore_danger`). The spec says "pass these names as ignore_danger", so the memory part is intended. Extending the pass to in view, without a level or count check, is a separate decision worth confirming.

With 10 targets in view the result is the 10 targets and no elite names (probe). `__main__` also truncates `--elite-ok` to 10 without a message.

### Tests

The suite passes: `timeout 1200 python3 -m unittest discover -s grind/tests -t .`, 110 tests, OK. Running the new EliteOk class against the parent commit's code: 4 of 8 fail as expected. Three regression guards also pass there. So does `test_named_elite_is_no_reason_to_hold_off_a_normal_pull`, because its elite stands at (−45, 40), 60.2 yd from the main. It never tests the `bigs` change it is named after. `test_alone_only_even_with_pairs` accepts `None` or any non-elite pick, so it cannot tell the new `not ok_big` guard from `_pair_of`'s own BIG rejection.

Not tested: two listed elites near each other; a too-high or busy listed elite near the main; a normal mob 20–60 yd from a listed elite; kind npc with a listed name; listed elites against level_below and the grey line; the `--level-above` interaction; fight_trouble with a too-high listed elite or expect 2; the 10-name cap ordering; `__main__` parsing of `--elite-ok`.

### Cosmetic

In `DEFAULTS`, the `water_ok` comment now trails the `elite_ok` line (`core.py` ~42–43). `elite_ok_names()` sits between `PAIR_YD` and `PACK_YD` with no blank line before `PACK_YD`.

</details>

<details>
<summary>File map</summary>

- `grind/__main__.py` — `--elite-ok` flag, split on commas, capped at 10, into `cfg["elite_ok"]`.
- `grind/core.py` — `elite_ok` default, `ELITE_OK_ABOVE = 3`, `elite_ok_names()`; `pick()` drops listed names from `bigs`, admits them with the +3 cap and no pairing; `fight_trouble()` exempts listed names.
- `grind/runner.py` — `own_targets_ignored()` appends listed names (also on the early return).
- `grind/tests/test_grind.py` — new `EliteOk` class (8 tests).

Full diff: `git show 30e1867`.

</details>
