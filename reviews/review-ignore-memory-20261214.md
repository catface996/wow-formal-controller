# Grind judges out-of-view targets from longmove's danger memory for ignore_danger

`Grind.own_targets_ignored()` (`grind/runner.py` 629-668) used to put a target name into `ignore_danger` only when grind's current record showed mobs of that name and every one was a normal creature at most the main's level + 1. At 16:36 in Alterac the centre was 187 yd out, no Argus Shadow Mage was in view, the list was empty, and longmove stopped the walk 68 yd from a group of them. The commit adds a second source. Target names with no live mob in view are now judged from `GET /api/longmove/danger`. A name passes only if every memory entry with that name, lower-cased, is normal rank, not an NPC, not a guard, and at most the main's level + 1. Names in view are still judged only by the view. The grind suite passes (95 tests, `timeout 1200 python3 -m unittest discover -s grind/tests -t .`).

Watch for: the entry's `map` is ignored, so a name known only from another map can enable `ignore_danger_in_view` here, and names from other continents compete for the 10 slots (**confirmed**, low). Memory holds only sightings that counted as danger, so it is a partial sample of a name's mobs. A same-named variant never seen before is still ignored in view for the whole walk (**likely**, low). Elites, guards, NPCs and higher-level mobs that memory has recorded under a target name are never ignored.

**Verdict**: APPROVED

## High-level view

The memory gate is fail-closed for known dangers. Longmove's `Memory.learn` keeps the maximum level ever seen per `map|name` and keeps the NPC and guard flags once set. If any entry of a target name is elite, rare, boss, an NPC, a guard or above main + 1, on any map, the name is not ignored. A name memory has never seen is not ignored either, and longmove has no memory stop for such a name anyway. Grind cannot walk the party into an elite, a guard or an NPC that longmove has recorded under a target's name.

The residual risk comes from what memory leaves out. `learn` stores only mobs that counted when seen: normal +6, elite/NPC +3, guards, packs at +3, crowds of 6 at −2. The Argus entry most likely got in as a crowd. Once a name passes, `ignore_danger_in_view: true` makes longmove skip that name in every live check for the whole walk, packs and crowds included. A pack of higher-level same-named mobs that memory never recorded would not stop the move. The in-view path already had this property. The new path grants it on weaker evidence (old sightings, possibly from another map), without any live mob of that name.

Names in view win over memory. A name with one normal mob in view is ignored even if memory holds an elite or guard entry of that name. The memory check is stricter than the view check, so the stricter source loses exactly when both are available. Before this commit memory was not consulted at all, so this is not a regression. The prior review's issue 2 (a same-named elite in memory gets ignored with the normal ones) stays open for names in view.

The 10-name cap is applied to an alphabetical sort of all passing names, which now includes memory names from every map. Bad responses degrade to "no memory names", except a truthy non-iterable `mobs`, which raises inside `start_body`. The extra GET happens only when some target is out of view, once per centre move. When longmove is unreachable, the GET costs at most 1.5 s, and the POST that follows fails anyway.

<details>
<summary>Issues (6)</summary>

1. **Memory map ignored** (low, confirmed): entries from other maps can pass a name and take cap slots. Filter memory entries to the main's map (`rec["members"][main]["map"]`), or at least sort same-map names first.
2. **Cap order drops in-view names** (low, confirmed): `sorted(...)[:10]` mixes view and memory names alphabetically, so memory names can push out names in view, which is the evidence the walk-time ignore depends on. Rank in-view names first, then same-map memory names, then truncate.
3. **View overrides a stricter memory** (low, likely): a name with a normal mob in view is ignored even when memory has an elite/guard/higher entry for it. Also apply the memory veto to names in view (ignore only if both view and memory pass), or document the choice.
4. **Partial-sample memory widens the in-view ignore** (low, likely): memory has only the sightings that counted, and the ignore covers live packs and crowds of that name for the whole walk. Note this trade-off in the docstring, or send `ignore_danger_in_view` only for names that passed on a live view.
5. **Casing splits the "every entry" rule** (low, confirmed): `known` is keyed by the memory name's original casing, so two casings of one name are judged separately and both can be sent. Longmove matches case-insensitively, so a passing casing would cover a failing one. Key `known` and `seen` by the lower-cased name and keep one display name.
6. **Odd `mobs` shape raises** (low, confirmed): `{"mobs": 5}` or `{"mobs": true}` raises TypeError out of `start_body`. The tick handler catches it, but the centre move is skipped for that tick. Guard with `isinstance(..., list)`. Tests also miss the main-level + 1 boundary from memory, `_quest` names judged from memory, map filtering, the cap with mixed sources, and the no-GET case when every target is in view.

</details>

<details>
<summary>Details</summary>

### What the memory can and cannot vouch for

```
own_targets_ignored()
  names = --targets (lower) | _quest (already lower)
  view:   alive mobs in last_rec with a target name -> seen[name] (all must pass)
  rest = names - lower(seen keys)
  memory: GET /api/longmove/danger -> mobs[] with lower(name) in rest
          -> known[name] (all entries, any map, must pass) -> merged into seen
  -> sorted(passing)[:10] -> start body ignore_danger + ignore_danger_in_view: true
```

`/api/longmove/danger` returns `Memory.state()` (`longmove/danger.py` 602-620). That output has `name`, `map`, `level`, `rank`, `npc` and `guard`, the fields the grind check reads. In `learn` (`danger.py` 395-430), `rank` is overwritten by the latest counted sighting, but `level` is a max. An elite at L40 followed by a normal crowd at L36 is stored as "normal, L40" and still fails on level. A passing entry is a target that has only ever counted as a low-level normal creature, which in practice means a crowd or pack flag.

`learn` skips anything that does not count when seen (line 406). An L39 normal mob of a target name seen alone by an L37 main is never stored, because +2 is below `danger_levels` 6 and it is not in a pack. Memory may say the name is L36 while L39 ones exist. With `ignore_danger_in_view`, `live_hits` (`danger.py` 623-655) skips the name before the pack and crowd tests, so a pack of three L40s of that name on the road would not stop the walk. Mob names in WoW usually span two or three levels, so this needs a wide-ranging name to matter. A missing `rank` defaults to normal on both paths. Longmove stores the record's rank, so this matters only if the record omits rank for elites.

### Multiple maps and the cap

Entries are keyed `map|name`, so one target name can have entries on several maps. The commit treats all of them as one population. In the strict direction, an elite or high entry on another continent vetoes the name here. That costs only a missed ignore, so it fails closed. In the loose direction, a name whose only entries are on another map passes. It adds nothing to the memory check, because `Memory.hits` filters by `e["map"] != map_` (line 472), so there was no memory stop here to suppress. It still turns on the in-view ignore for that name on this map, with no local evidence. Such names also take slots under the cap. `own_targets_ignored` already has `rec`, so the main's `map` is available for a filter.

```python
return sorted(k for k, v in seen.items() if v)[:10]   # longmove's MAX_IGNORE
```

Before this commit, the list held only names in view, which were usually few. Quest targets come from `core.quest_targets` after `zone_filter`, so they are usually limited to the zone. When the mob-zone table is empty, though, `_quest` can hold many collect-objective mobs. Every memory entry for those names now competes alphabetically. An in-view "Syndicate Wizard" can lose its slot to a remembered "Alterac Grizzly" from another visit. A name in view is the one that most needs the in-view ignore on this walk, so dropping it is the costly loss.

### Case handling

Matching is lower-cased on grind's side (`names`, `in_view`, `rest`), and longmove's `danger.ignored()` strips and lower-cases too. The gap is the output keys. `known[str(e.get("name"))]` is keyed by each entry's own casing, so "Argus Shadow Mage" (L36) and "argus shadow mage" (L45) form two separate verdicts. One passes, and longmove then ignores both casings. The same holds for `seen` on the view side. Game names have one canonical casing, so this is unlikely in live data. It breaks the "every entry of that name" rule as written.

### Bad responses and cost

`get_json` returns `None` on any network or JSON error, and `{"ok": false}`, a string `mobs` and non-dict items all fall through to no memory names. The tests cover exactly those four shapes. A truthy non-iterable `mobs` (number, `true`) gets past `or []` and raises. `Grind.run` catches tick exceptions (line 850), so the effect is a skipped tick, not a crash. Longmove's real handler always returns a list, so this is hardening only. The GET happens only when `rest` is non-empty, from the two `start_body` callers (`move_to_center` line 618, `go_center` line 702), once per centre move. `danger_state` takes longmove's `danger_lock` and serializes up to 500 entries (`KEEP_NAMES`), which is small next to a walk.

### Tests

`OwnTargetsIgnored` gains a `gm` helper and a `World.danger` stub. The four new tests cover the 16:36 case: one target from memory passes, a non-target is left out and an unknown target is not ignored. They also cover each veto (elite, L39, NPC, guard, one bad entry among good ones), the view winning over memory when the view shows an elite, and the four bad-response shapes. Not tested: the main + 1 boundary from memory (L38 for an L37 main), a `_quest` name judged from memory, entries on another map, the cap with view and memory names mixed, two casings of one name, the reverse precedence case (normal in view, elite in memory), and that no GET is made when every target is in view.

</details>

<details>
<summary>Files</summary>

`grind/runner.py`: `own_targets_ignored` adds the danger-memory pass for target names not in view (lines 647-667). The docstring above it still describes only the view rule.
`grind/tests/test_grind.py`: `World.http` serves `/api/longmove/danger` from `World.danger`. Four `OwnTargetsIgnored` tests are added.

Full diff: `git show 167af7c`.

</details>
