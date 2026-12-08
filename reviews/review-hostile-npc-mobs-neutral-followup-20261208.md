# 中立 NPC：被盯的队员要在战斗中，没了目标再留 10 秒（hostile-npc-mobs，8959931）

审的是 8959931（`git diff 50c8342 8959931`），它回应 `reviews/review-hostile-npc-mobs-neutral-20261208.md`（NEEDS_CHANGES）的两条阻塞意见，两条 Supervisor 都同意了。现在中立 NPC 的 look 目标是队员、而且这个队员这一轮自己的 look 显示在战斗中，记录才收它（`record.is_mob` 的 `combat_ids`）；runner 在 `neutral_kept` 里记下它最后一次打战斗中队员的时间，之后 `NEUTRAL_KEEP_S`（10 秒）内没有目标也照样收，并像 creature 一样合并。四个测试集 158 / 565 / 96 / 271 全过；和 main a3e1ea6 合并没有冲突，合并后 158 / 592 / 109 / 271 全过（现在的 main 5caeebe 同样没有冲突，158 / 592 / 117 / 271）。端到端探针（真的 `Collector.round` 产出记录，喂给五个真守护）里，中立 NPC 逃跑、被眩晕时守护的决定和 creature 完全一样；15 个变异杀死 12 个，存活的三个里有一个是测试缺口。

Watch for：
- 保留期满（离它最后一次打战斗中的队员已过 10 秒）时，NPC 要是还没有目标，就会从 `mobs` 里消失，同样的 creature 还在。坦克正追着它时，锁会按"死了"结算，`kills` 加 1（confirmed，探针）。live 坦克日志里 213 次逃跑有 11 次到了 10 秒（结束原因 `fought_long_ago`），约 5%。到这时 `fleeing` 对 creature 也已经结束，"前方有怪不追"对两者同样失效，差别只在坦克的锁和击杀数。不阻塞。
- 看的人自己看到的目标是 "you"、而他自己不在战斗中，这种情况没有测试（confirmed，变异 M2 存活）。和 NPC 说话的那个队员，在自己的 look 里看到的正是 "you"。
- 过时的说明（confirmed）：`collector/README.md:119` 这一段在本提交里改过，末句却还是"中立 NPC 被打还手时也不是怪……Supervisor 定的是只收 `hostile`，所以没改"，和同一段前面的新规则矛盾；`record.py:7` 的 mobs 规则仍只列敌对 NPC。

**Verdict**: APPROVED

## High-level view

准入条件是"look 目标是队员，而且这个队员这一轮自己的 look 在战斗中"。目标是 "you" 时，战斗状态和目标来自同一条回复；被盯的是另一个队员时，两条 look 是同一轮分别读的，探针里被盯的队员第一轮还没读成战斗，NPC 就晚一轮（1 秒）进 `mobs`。对话的商人不再算怪。剩下的漏洞是被盯的队员正好在战斗中，上次审查说明过，Supervisor 接受了。

保留只在记录里这只 NPC 的 `attacking` 是战斗中的队员时续期（`neutral_on_party`），每轮建记录前先删掉超过 10 秒的。保留中的 NPC 所有观察者都参与合并，上次第 3 条（`seen_by` 少人）只剩第一轮。保留期间不看目标：它盯着一个不在战斗中的队员时，就是这个队员的攻击者，这个窗口只在和这只 NPC 真打过之后的 10 秒内。

10 秒和 `shared.FLEE_FOUGHT_S` 对齐：逃跑判定只认 10 秒内打过队伍的怪，保留覆盖了 `fleeing` 起作用的整段时间。逃跑且前方有怪时三个近战都 `stop_attack`、坦克的锁结算为 `fled`；坦克身边没目标三轮时锁不丢，两种都和 creature 一样。两个常量分别写在 collector 和 decide 里，没有测试把它们绑在一起。

长途移动、撤退和同一地图规则都不受影响。被盯的队员 look 读失败时不续期，10 秒后 NPC 出列，creature 不会；live 5804 个分钟统计里，单个队员连续失败 10 次以上一次也没出现过。

新测试钉住了准入、续期、过期和死亡。decide 层没有中立 NPC 保留的测试：上次第 1 条要的三个测试只做了"过期后出列"，第 5 条（坦克、盗贼的中立版本）没做。

<details>
<summary>Issues (8)</summary>

1. **"you" 不在战斗中没有测试**（confirmed）— 在 `test_record.py` 加一个：Owenheal 自己的 look 里商人目标是 "you"、他不在战斗中，商人不是怪，`attacked` 为 false。
2. **保留期满时还在逃跑的 NPC 被坦克记成击杀**（confirmed，约 5% 的逃跑）— 在 `collector/README.md` 写明；要和 creature 完全一样，就把 `NEUTRAL_KEEP_S` 加长（比如 30 秒），代价是攻击者窗口也变长，由作者或 Supervisor 定。
3. **`NEUTRAL_KEEP_S` 和 `FLEE_FOUGHT_S` 没绑在一起**（confirmed）— 在 `decide/tests/test_npc_mobs.py` 加 `assertGreaterEqual(record.NEUTRAL_KEEP_S, shared.FLEE_FOUGHT_S)`。
4. **过时的说明**（confirmed）— 删掉 `collector/README.md:119` 末句；`record.py:7-10` 和 `merge_mobs` 的 docstring 补上战斗条件和保留；`collector/README.md:102`、`decide/README.md:96` 改成"10 秒内不管目标都算，盯着不在战斗中的队员也算他的攻击者"，并写上期满时坦克的锁按死亡结算、第一轮 `seen_by` 少人。
5. **被盯的队员读失败时不续期**（代码路径 confirmed，live 没出现过）— 可选：`neutral_on_party` 对 `ok: false` 的队员也续期，和 runner 的 `fighting` 一样；只改续期，准入不变。
6. **decide 层没有中立 NPC 保留的测试**（沿用上次第 1、5 条）— 用 `build_record(keep_npcs=...)` 造的中立 NPC 跑"前方有怪，三个近战停追"和"坦克身边被晕，锁不丢"；坦克锁定、盗贼保护治疗各加一个中立版本。
7. **`neutral_kept` 懒建；`look_full_npcs_max` 不传队员 id**（confirmed，小事）— 把 `self.neutral_kept = {}` 放进 `__init__`；`runner.py:235` 沿用上次第 4 条，传上队员 id 或在说明里写一句。
8. **重启后的核对**（沿用上次第 6 条；"逃跑、被晕时没有目标"对 NPC 是 likely，只在 creature 身上见过）— 第一次和中立 NPC 打时，看它逃跑、被晕时记录里的 `target` 是不是空的，保留是否在 10 秒后结束。

</details>

<details>
<summary>Details</summary>

## 准入：被盯的队员这一轮在战斗中

```python
# collector/record.py:174-175（merge_mobs）
combat_ids = {str(m["id"]) for name, m in members.items()
              if not look_error(looks.get(name)) and (looks[name].get("self") or {}).get("combat")}
# collector/record.py:147-151（is_mob 的中立分支）
if str(e.get("id")) in keep_npcs:
    return True
t = _target(e.get("target"), None, viewer_id)
return bool(t) and t["id"] in party_ids and t["id"] in combat_ids
```

被盯的是别人时有一点时间差。探针里 Owenheal 第一轮的 look 还没进战斗，坦克已经看到 NPC 在打他：这一轮 NPC 不在 `mobs`，Owenheal 的 `attacked` 是 false（他的 `status` 列出它时会是 `seen: false` 攻击者），下一轮才进来。creature 没有这一轮延迟。look 读失败的队员不在 `combat_ids` 里，后果见下一节。

测试缺口在 "you" 这条路径上。对话探针里，Owenheal 自己的 look 里商人目标是 "you"，坦克的 look 里是 Owenheal；没人在战斗中、或者只有坦克在战斗中，商人都不是怪。但 `test_record.py:196` 和 `test_runner.py:826` 的"对话"布置都只有坦克的视角，没有一个测试让看的人自己看到 "you"、而他自己不在战斗中。把 is_mob 改成"目标是看的人自己时不看战斗"（M2），collector 158 个和 decide 的 `test_npc_mobs` / `test_flee` 全部通过。和商人说话的那个队员看到的正是 "you"，所以这条路径需要一个测试。

## 保留的生命周期

```python
# collector/runner.py:447-455
kept = getattr(self, "neutral_kept", None)
if kept is None:
    kept = self.neutral_kept = {}       # neutral NPC id -> the last round it was on a member in combat
for k in [k for k, t in kept.items() if t0 - t > record.NEUTRAL_KEEP_S]:
    del kept[k]
body = record.build_record(..., keep_npcs=set(kept))
for k in record.neutral_on_party(body):
    kept[k] = t0
```

保留中的 NPC 盯着不在战斗中的队员时不续期（`test_record.py:204` 的 talk 部分），但在剩下的保留时间里，它仍是那个队员的 `seen: true` 攻击者，`attacked` 为 true（探针确认）。这个窗口只在和这只 NPC 真打过之后的 10 秒内，其他时候对话那条防护照常生效。README 应写明保留期间不看目标。

被盯的队员整轮读失败时，准入和续期都不成立（他的记录 `ok: false`，`combat` 是 null）。探针里 Owenheal 从第 1 轮起 look 读失败，坦克一直看到 NPC 在打他：NPC 第 11 轮出列，creature 14 轮都在。live 采集日志（2026-12-06 到 12-08，5804 个分钟统计）里，只要某一分钟有队员失败 10 次以上，五个人就都在失败（整体断线），所以影响很小。要堵上，可以只在续期时把 `ok: false` 的队员当作可能在战斗中，和 runner 自己的 `fighting`（`runner.py:464-465`，"unread: may be fighting"）一样；准入不变，对话那条不受影响。战斗标志闪动没有影响：探针里 Owenheal 的 `combat` 在第 2、3、6 轮和第 9-14 轮读成 false，16 轮 NPC 都在 `mobs` 里。

其余几项探针和代码核对过，没有问题：`alive: false` 在保留之前判断（`record.py:143`，M4 被杀死）；看不见、走出 `range_yd` 时照旧不在 `mobs` 里（120 码外的探针）；重生的 NPC 是新 id；保留表的条目最多留 10 秒。续期读的是按距离过滤后的 `mobs`，所以 100 码外的 NPC 不会续期；不过 100 码外还盯着战斗中队员的 NPC 每轮都满足准入，照样是他的 `seen: true` 攻击者，和 creature 一样。

`neutral_kept` 在 `round()` 里用 `getattr` 懒建；runner 其他跨轮状态（`hidden`、`fighting`、`inflight` 等）都在 `__init__` 里建（`runner.py:129-148`），测试也没有绕过 `__init__` 的地方。

在合并后的树上用 `build_record` 和 `samemap.attackers_on` 验证：保留中、没目标、Owenheal 的 `status` 仍列着它时，`mobs` 里有它，`seen_by` 两个观察者都在，Owenheal 的攻击者和 `attackers_on` 都为空，和 creature 一样。第一轮（还没进保留）只有看到它在打战斗中队员的观察者参与合并，`seen_by` 少人。

## 逃跑、被眩晕时守护的决定

探针：每轮用真的 `Collector.round`（假游戏客户端）产出记录，把它的 `mobs` 交给 `decide/tests/party.py` 的五个真守护。A 分别是敌对 creature 和中立 NPC，其他都一样。

```
逃跑，路上 30 码有一只没开打的敌对怪 I（test_flee.MobAhead 的布置；A 先在坦克身上）
  creature  Owentank stop_attack (stop_chase)  Owenblade stop_attack (C0_stop_chase)  Owenlight stop_attack (stop_chase)
            同一轮锁结算 fled，kills 0
  中立 NPC  完全相同
坦克身边 2 码、60 %，没目标三轮后回到坦克身上
  creature / 中立 NPC  锁一直是 A，kills 0
逃跑超过 10 秒、前方没怪，坦克追在它身后 2 码
  creature  第 1-14 轮锁一直是 A，kills 0
  中立 NPC  第 1-10 轮相同；第 11 轮出列，锁结算 dead，kills 1
```

前两组是上次阻塞的地方。`fleeing`（`shared.py:463`）只认 `FLEE_FOUGHT_S` 内打过队伍的怪（`shared.py:478`），保留的 10 秒正好覆盖它；"前方的怪"只算敌对的（`shared.py:507`），留着中立 NPC 不会让谁停追或躲开。

第三组是保留的边界。到第 11 轮，creature 在 `fleeing` 里也因为 `fought_long_ago` 结束了，`b_stop_chase` 对两者都不再起作用。差别只在坦克：creature 还在，锁在 `LOCK_EVADE_YD` 内继续保持；中立 NPC 从 `mobs` 里消失，最后一次看到时 12 %、离坦克 2 码，满足 `DEAD_HP` 20 和 `DEAD_NEAR_YD` 8（`tank.py:155-156`、`:320-322`），锁按"死了"结算，`kills` 加 1。`kills` 大于 0 时，`next_in_fight` 让坦克马上走向下一只打队伍的怪，不再等。live 坦克日志（2026-12-05 到 12-08，三个文件）里 213 次逃跑有 11 次以 `fought_long_ago` 结束，也就是 10 秒还没目标、还在低血，约 5%。代价不大，应在 README 写明。要和 creature 完全一样，可以把保留加长（比如 30 秒），代价是"盯着不在战斗中的队员也算攻击者"的窗口跟着变长。

`NEUTRAL_KEEP_S` 的注释写着对齐 `shared.FLEE_FOUGHT_S`，但两边各自写死 10.0。把 `FLEE_FOUGHT_S` 改成 15 不会有测试失败，保留却短于逃跑判定，上次第一组的问题会在 10-15 秒之间重现。`decide/tests/test_npc_mobs.py` 已经 import 了 `collector.record`，加一行 `assertGreaterEqual(record.NEUTRAL_KEEP_S, shared.FLEE_FOUGHT_S)` 就能绑住。

## 合并、下游和测试

`git merge-tree --write-tree 8959931 a3e1ea6` 和 `... 5caeebe` 都没有冲突，两棵合并树各自跑四个测试集，结果见开头；main 在 a3e1ea6 之后的三个提交没碰 collector。`samemap.mob_on` 看 `seen_by`，一只 NPC 只会出现在同一张地图的 look 里，所以第一轮 `seen_by` 少人只在那几个观察者的地图未知时才影响判断。长途移动的 `learn` 和 `live_hits` 都经过 `danger.hostile_mobs`（`longmove/danger.py:146-150`），只收敌对的；撤退（`common/retreat.py:174-178`）只算攻击者和走过来的敌对怪。

变异（每次重新复制导出树，`python -B`；跑 collector 全部 158 个和 `decide.tests.test_npc_mobs`、`decide.tests.test_flee`）：

```
M1  is_mob 不看战斗                              杀死：test_record 1，test_runner 1
M2  看的人自己（"you"）不看战斗                   存活
M3  看观察者的战斗，不看被盯的人                   杀死：test_record 1，test_runner 1
M4  保留放在死活判断之前                          杀死：test_record 1
M5  续期不看战斗                                  杀死：test_record 1
M6  mobs 里的中立 NPC 全部续期                     杀死：test_record 1，test_runner 1
M7  永不过期                                      杀死：test_runner 1
M8  > 改成 >=（9 秒）                             杀死：test_runner 1
M9  先建记录、后删过期的（11 秒）                  杀死：test_runner 1
M10 不续期                                        杀死：test_runner 1
M11 merge_mobs 不把保留交给 is_mob                 杀死：test_record 1，test_runner 1
M12 续期不看 kind / reaction                      存活（无影响：保留只在中立 NPC 分支起作用）
M13 NEUTRAL_KEEP_S 改成 5                         杀死：test_runner 1
M14 combat_ids 含全部队员                          杀死：test_record 1，test_runner 1
M15 保留对任何 reaction 都生效                     存活（只在 reaction 中途变成友好时有差别）
```

M2 第一次跑时有一个无关的时序测试（`test_the_writer_thread_writes_and_close_flushes`）报错，重跑后全过；未变异的树连跑两次也都通过。15 个变异都没有让任何 decide 测试失败。

Not tested："you" 目标、看的人自己不在战斗中（M2）；被盯的队员 look 读失败时的续期；保留期满时 NPC 还在逃跑（第三组）；`NEUTRAL_KEEP_S` 不小于 `FLEE_FOUGHT_S`；decide 层用保留中的中立 NPC 跑"前方有怪停追"和"眩晕时锁不丢"（上次第 1 条的前两个）；坦克锁定和盗贼保护治疗遇到中立 NPC（上次第 5 条，`test_npc_mobs.py` 只给骑士加了中立版本，`:98`）。

## 过时的说明

`collector/README.md:119` 在本提交里改了前半段，末句仍是"中立 NPC 被打还手时也不是怪：它只在被打的人自己的 `status` 攻击者里……Supervisor 定的是只收 `hostile`，所以没改（审查 2026-12-08 第 7 条，要不要改由 Supervisor 定）"，和同一段前面的新规则矛盾，应删掉。`record.py:7-10` 模块说明的 mobs 规则只列"every living hostile NPC"（14-18 行另有说明），`merge_mobs` 的 docstring（`:171-172`）写"every living neutral NPC on a party member"，都没提战斗和保留。`collector/README.md:102`、`decide/README.md:96` 写的是"之后 10 秒内没目标也算"，实际是 10 秒内不管目标是什么都算，盯着不在战斗中的队员时也算他的攻击者；这两处还应写上保留期满时坦克的锁按死亡结算，以及第一轮 `seen_by` 只列看到它在打人的观察者。上次第 4 条里 `runner.py:235` 的 `look_full_npcs_max`（`record.is_mob(e)` 不传队员 id，只影响统计）也还没改。

</details>

<details><summary>文件</summary>

`50c8342..8959931`：

- `collector/record.py`：`NEUTRAL_KEEP_S`；`is_mob` 加 `combat_ids`、`keep_npcs`；新的 `neutral_on_party`；`merge_mobs`、`build_record` 传保留；模块说明。
- `collector/runner.py`：`round()` 里的 `neutral_kept`：过期、传给 `build_record`、续期。
- `collector/tests/test_record.py`：中立 NPC 的测试加上战斗条件；新测试"对不在战斗中的队员不算""保留中没目标仍算、不续期、死了不算"。
- `collector/tests/test_runner.py`：`EveryRoundNpcs` 新测试，保留 10 秒后出列，对话不算。
- `decide/tests/test_npc_mobs.py`：`via_record` 给被盯的队员一条在战斗中的 look。
- `collector/README.md`、`decide/README.md`：mobs 规则加上战斗条件和 10 秒保留。
- `reviews/review-hostile-npc-mobs-neutral-20261208.md`：上次审查文件随提交进来。

完整 diff：`git diff 50c8342 8959931`；整个分支 `git diff 276d950 8959931`。

</details>

结论：APPROVED
