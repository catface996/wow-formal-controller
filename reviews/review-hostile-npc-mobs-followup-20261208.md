# 敌对 NPC 进守护的怪物列表：复审（hostile-npc-mobs，bf29512）

审的是第一轮（`reviews/review-hostile-npc-mobs-20261208.md`，写在 2b0f45c 上）之后的修复 `git diff 65acd70..bf29512`，以及整个改动 `git diff 276d950..bf29512`。第一轮的第 2–7 条都解决了（第 7 条按建议写明交 Supervisor 定）。第 1 条按我上一轮给的式子改了：走路时只去掉视野里同名那只走得到的记忆位置（`danger_merge_yd` 加上每秒 3 码乘位置的年龄）。这个式子本身有缺口：允许的距离每秒长 3 码，前方路边另一只同名守卫被挡住几秒以后，它的位置还是被视野里那只吞掉，而 main 上这个位置 30 秒内一直算；新测试也只防"去掉得太少"。测试 154 / 564 / 96 / 269 全过，和 main d1d4545 合并没有冲突，合并后 154 / 591 / 96 / 269 全过。

Watch for：
- `longmove/engine.py:485-487`（`same_one`）：视野里一只 Tarren Mill Deathguard 离另一只的记忆位置 D 码时，那个位置年龄超过 (D−25)/3 秒就不算了，50 码时 9 秒，80 码时 19 秒。前方路边被挡住的那只不再让走路停下；main 上同一个位置 30 秒内都算（confirmed，临时测试复现）。
- 新测试杀不死"年龄一律按 30 秒算"和"不看名字"两个变异，去重往危险方向错时没有测试失败（confirmed）。
- README 说的 139 个 NPC 实体是 64 个不同的友好 NPC，存下的回复里没有一个敌对 NPC，也没有在施法的 NPC。"敌对 NPC 打人时带 target"是推断（likely 成立），重启后的第一场仍要看（缺口 confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

第一轮的 2–7 条可以关掉：longmove 的旧说法改了，NPC 字段查过，分钟汇总加了 `look_full` 和 `look_full_npcs_max`，rank 的说法和测试数据改对了，赶路不还手和大撤退的变化写进了 README。分钟汇总的两项只进 `logs/collector.jsonl`；控制台的采集统计行是固定模板，不读这两项，不用改 renderer.js 和 check.js。

走路检查的去重从"按名字"改成"按名字、距离和年龄"。巡逻的那只自己的旧位置去得对，但同名守卫成群站：另一只在视线外（被房子挡住，或者在挤满的城里没进每轮 look 的 40 个名额）时，只要视野里那只离它的位置不到 25 + 3×年龄 码，它就被当成视野里那只。记录的怪和视野缓存的条目都带 look 的 id，按 id 去重能分清"同一只"和"同名的另一只"，不用猜。

作者的三个新测试都是"自己那只"或者"远在 117 码外"，没有"同名另一只离得不远、位置是新的"。把年龄一律当 30 秒（允许 115 码）或者不看名字，所有测试照样通过。

`look_full_npcs_max` 里"只数 NPC"的条件没有测试钉住。存下的 10451 次 look 没有一次回来 40 个，这两项要等重启后在城里才有数。

和 main 合并干净。main 新加的法师后撤点视线（C3_walk_off_sight）用自己 look 的 `seen_by` 判断看不看得见，和治疗的 `main_seen` 一样会受 40 个名额影响；不打人的敌对 NPC 也让"少退"的候选点变少。这是按普通怪处理的直接结果，除此之外法师的三个提交和敌对 NPC 没有别的交互，重启后看数据即可。

<details>
<summary>Issues (6)</summary>

1. **同名守卫的位置几秒后仍被吞掉**（`longmove/engine.py:478-489`；confirmed，可能性 possible 到 likely，后果是团灭）— 走路去重改成按 look id：`danger_sightings`（`longmove/live.py:369-372`）把 id 传下来，走路时用"视野缓存 30 秒内见过、现在视图里没有这个 id 的敌对 NPC 的最后位置"；没有 id 的位置才用现在的距离规则。阻塞。
2. **去重往危险方向错时没有测试**（`longmove/tests/test_engine.py:1258-1300`；confirmed）— 加两个测试：同名另一只离视野里那只 50 码、位置 2 秒前见过，要停下；别的名字的怪站在守卫位置旁 10 码，要停下。它们杀得死"年龄一律 30 秒"和"不看名字"两个存活的变异。和第 1 条一起改。
3. **`look_full_npcs_max` 的 NPC 条件没钉住**（`collector/runner.py:235`，`collector/tests/test_runner.py:826-850`；confirmed）— 满 40 个的测试数据里放一个队员或友好 creature，去掉 `kind == "npc"` 时测试要失败。
4. **NPC 字段的证据只来自友好 NPC**（`collector/README.md:119`；confirmed）— 写明 139 个实体是 64 个友好 NPC，没有敌对的、没有在施法的；保留"重启后第一次和敌对 NPC 打，看 `kind: "npc"` 的怪有没有 `attacking` 和 `cast`"。
5. **法师后撤点视线受 40 个名额和不打人的敌对 NPC 影响**（main 上 `decide/trees/mage.py:310-330`、`:414`；机制 confirmed，城里打架才会发生）— 不改代码；重启后在城里对一下 `look_full` 和法师 `C3_walk_off` 的 void 次数。
6. **两个测试说明的旧说法**（`longmove/tests/test_engine.py:876`、`:913`）— 还写着 NPC 不进记录，顺手改掉。

</details>

<details>
<summary>Details</summary>

## 第一轮 7 条

1. 同名 NPC 的记忆位置被吞掉：部分解决，见下一节。
2. longmove 的旧说法：解决。`danger.py`、`engine.py`、`live.py`、`longmove/README.md` 都改成"2026-12-08 起视线内的敌对 NPC 在记录里，缓存带来其余的"。只剩 `longmove/tests/test_engine.py:876`、`:913` 两个测试说明还写着 NPC 不进记录，不影响行为。
3. NPC 实体字段：基本解决，见"NPC 实体字段的说法"。
4. 40 个名额：解决（`collector/runner.py:224-236`、`:557`，`collector/README.md:135`）。
5. rank 的说法：解决。线上 `data/atlas.json` 的 644 条名录记录都没有 `rank` 字段，和 README 一致。
6. 赶路不还手：解决。README 的描述和 `common/travel.py` 的放开顺序一致（"没人看见、rank 不知道"只对谁都看不见、`ranks` 里没有的攻击者成立）；1.2^26 ≈ 114 对得上 `common/retreat.py:55`、`:96`。
7. 中立 NPC：写进了 `collector/README.md:119`，交 Supervisor 定，代码没改。

## 走路检查：同名守卫的位置几秒后还是会被吞掉

```python
# longmove/engine.py:478-489
def same_one(r):
    reach = self.danger.merge_yd + DANGER_SAME_NPC_YD_S * max(0.0, now - r["seen_t"])
    return any(danger_mod.d2(p, r["pos"]) <= reach for p in in_view.get(r["name"], ()))
return seen + [r for r in self.danger.recent(map_, now - DANGER_RECENT_S) if not same_one(r)]
```

`reach` 回答的是"视野里这只有没有可能是那只"，不是"它是不是那只"。年龄一长，答案总是"有可能"。`recent` 只给 30 秒内的位置，所以视野里有同名 NPC 时，离它 D 码的位置只在 (D−25)/3 秒内算。main（276d950）的记录里没有 NPC，同一个位置 30 秒内都算。

记忆里有、记录里没有的 NPC 实际有两种。一种刚才看见、现在被挡住（look 按视线过滤，见 `collector/sightings.py` 的说明），位置从被挡住那一刻开始变老。另一种在敌对城镇里，每轮 look 的 40 个名额被更近的单位占满，它只从只看 NPC 的 look 来（每人不打架时至少 5 秒一次），位置年龄一般 0–5 秒，允许 25–40 码。

场景（Tarren Mill，10:15 那类）：长途移动沿镇边的路走。守卫 A 在视线内，离主力不到 80 码、离前方路线 55 码，按平常的 40 码不命中。守卫 B 在前方 60 码处、路边 15 码，离 A 50 码，被一栋房子挡住 9 秒了。B 的位置年龄 9 秒，允许 52 码，A 在 50 码，B 被当成 A，`_danger_ahead` 不命中，移动继续朝 B 走；之后年龄只会更大，直到 B 重新进视线。临时测试（`started(LONG, 5)`，A 在 (x+30, 55)，B 的位置在 (x+60, 15)）：

```
B 位置的年龄（秒）   0   5   8 |  9  15  25
A 在视野里          停  停  停 | 走  走  走
没有 A（main 的情形）          | 停      停
A 在路线外 95 码、离 B 80 码：17 秒停，19 秒走
```

可能性：敌对城镇里同名守卫成群、房子挡视线是常态，但要同时满足"视野里那只本身不命中、被挡住那只在前方路边、两只相距不远"，单次移动碰到的机会不高（possible 到 likely）；碰到时就是 10:15 那样的团灭。

其余边界。巡逻的那只最多每秒走开 2.5 码，追不上每秒 3 码的允许范围，它自己的一串旧位置都会被去掉；跑步或骑马巡逻（每秒约 7 码）的旧位置 6 秒后又算，多停几次，偏安全。两只同名守卫相距不到 `danger_merge_yd`（25 码）时记忆里本来只有一个位置，视野里有一只就去掉，这是合并带来的。视野里的守卫每轮由 `_learn_danger` 把离它 25 码内最近的位置刷新成现在，它自己的位置年龄是 0，正好被去掉；但一只巡逻的从被挡住的同名守卫身边 25 码内走过时，也会刷新、接管那个位置，之后 30 秒内那个位置都算成巡逻那只。视图里没有位置的怪不进 `in_view`，它的记忆位置照样算，偏安全。时钟：记忆和缓存的时刻都来自同一台机器的 `time.time()`（`longmove/live.py:318`，`collector/runner.py:113`）；往回跳时年龄被截成 0，位置多算一阵，偏安全；往前跳时位置提前掉出 30 秒窗口，最多影响 30 秒。

修法：按 id 去重。记录的怪带 look 的 `id`（`longmove/live.py:275` 的 `MOB_KEYS`），视野缓存的条目也带 id，只是 `danger_sightings`（`longmove/live.py:369-372`）没往下传。走路时"记忆里最近 30 秒的 NPC 位置"改成"视野缓存最近 30 秒见过、现在视图里没有这个 id 的敌对 NPC 的最后位置"：`_learn_sightings` 读缓存时按 id 记一份（只放内存，不写 `danger.json`），`_seen_now` 加上 id 不在视图里的那几条。每个 id 只有一个最后位置，巡逻的那只在视野里时它的旧位置自然不算，同名的另一只照样算。视图里没有位置的 id 不算"在视野里"。没有 id 的（名录、旧文件里的位置）再用现在的 `same_one`。出发和规划路线用的 `Memory.hits` 不用动。

## 新测试只防了一边

作者的三个新测试（`longmove/tests/test_engine.py:1258-1300`）是：同名另一只 117 码外、位置年龄 0；Samantha 自己 10 秒走开 30 码，另有同名的在 182 码外；Samantha 自己 24 码、年龄 0。不加年龄、不加 `merge_yd` 时后两个会失败，所以"去掉得太少"有人防；"去掉得太多"没有。我在临时副本里（清 `__pycache__`，`python -B`）试了四个变异：

- 年龄一律当 `DANGER_RECENT_S`（允许 115 码）：269 个全过，存活。
- 年龄至少按 20 秒算：全过，存活。
- 不看名字（视野里任何怪走得到就去掉）：全过，存活。
- 只把 `kind == "npc"` 的视图怪放进 `in_view`：全过，但这是等价变异（记忆认识的 NPC 在 `seen` 里都被补成 kind npc）。

两个测试能杀掉前三个，我在临时副本的 HEAD 上跑过都通过：A 在 (x+30, 55)、B 的位置 (x+60, 15) 年龄 2 秒，要停下；一只别的名字的 20 级 creature 站在 B 的位置旁 10 码、视野里没有同名 NPC，要停下。按 id 改了以后这两个测试照样适用（两只守卫用不同的 id）。

## 分钟汇总的 look_full

控制台的采集统计行（`heal-guard-app/renderer/renderer.js:129-133`）是固定模板，只取 `seconds`、`rounds`、`look` 等，`look_full`（一个字典）不会被拼进文字，和早就在汇总里的 `quest_look` 一样不显示；这不是新的日志种类，renderer.js 和 check.js 不用改。

缺口：`look_full_npcs_max` 用 `e.get("kind") == "npc" and not record.is_mob(e)`（`runner.py:235`），测试（`collector/tests/test_runner.py:826-850`）满 40 个的那组里只有 NPC 和中立 creature，没有队员和友好 creature，所以去掉 `kind == "npc"`、把队员和友好小动物也算进去，测试照样通过（我跑过，存活）。在那 40 个里换一个队员或友好 creature 进去就能钉住。

存下的 10451 次 look（`wow\teamfight` 等目录）没有一次回来 40 个，这两项现在没有真实数字，只能等重启后在城里看。

## NPC 实体字段的说法

我按作者说的五个目录重扫了一遍（只读）。带 `kind: "npc"` 的实体一共 139 个，和 README 的数字一样；去掉同一文件里重复的是 109 个，按 id 是 64 个不同的 NPC，全部是 `friendly`。都带 `aggressive, alive, can, difficulty, distance, facing, hp, id, kind, level, name, pos, rank, reaction, roles`（82 个另带 `quest_status`）。只有一个带 `target`：`team_fight-20261130T155650Z.debug.jsonl` 里打 Forest Lurker 的 Mountaineer Stenn（questgiver，friendly）。同一批文件里 171517 个 creature 实体，施法时带 `casting`（638 个）；没有一个 NPC 在施法。视野缓存那 48 个 NPC 要调 `/api/sightings` 才能查，这次没查。

所以"look 给 NPC 的字段和 creature 一样、有目标时带 target"有 Stenn 这个直接证据，对敌对 NPC 则是推断：服务端很可能对所有单位用同一套字段（likely）。`collector/README.md:119` 应写明这 139 个是 64 个友好 NPC，没有存下过敌对 NPC，也没有在施法的 NPC；README 的上线步骤里留一句"重启后第一次和敌对 NPC 打，看记录里 `kind: "npc"` 的怪有没有 `attacking` 和 `cast`"。

## 和 main 合并、法师后撤点视线

`git merge-tree --write-tree bf29512 main` 干净（树 065828c）。我用 `git archive` 导出合并树跑测试：collector 154、decide 591、common 96、longmove 269 全过；`decide/README.md` 合并后仍全是 CRLF（456 / 456 行），这次改的其余文件都是 LF。`heal-guard-app/test/check.js` 在分支树和合并树上都只失败读真实日志的 3 项，因为导出的目录里没有 `logs/`，和这次改动无关。

main 的 424d3a8 / 702d82d / d1d4545 给法师加了 C3_walk_off_sight。它的 `sees_fight`（main 上 `decide/trees/mage.py:310-330`）看自己 look 的 `seen_by` 里有没有主力或目标。现在每轮 look 带上了 NPC，城里打架时友好 NPC 可能把主力或目标挤出法师的 40 个名额，`sees_fight` 返回 False，看得见的退开点被作废，改成少退。方向偏保守，代价是法师在城里退得近。"少退"的候选点用 `S.spot_ok(..., idle_yd=15)`（`mage.py:414`），不打人的敌对 NPC 15 码内的点不要，影牙城堡院子这类地方更容易落到"就地打"。两条都是按普通怪处理的直接结果，不用改代码；重启后在城里打过一场，对一下 `look_full` 和法师 spotlog 里 `C3_walk_off` 的 void 次数。

</details>

<details><summary>文件</summary>

修复提交 `65acd70..bf29512`：

- `longmove/engine.py`：`DANGER_SAME_NPC_YD_S`，`_seen_now` 按名字、距离、年龄去重，说明。
- `longmove/danger.py`：`Memory.recent` 给每个位置带 `seen_t`，模块和 `recent` 的说明。
- `longmove/live.py`、`longmove/README.md`：旧说法改掉，"走的时候也看 NPC"重写。
- `longmove/tests/test_engine.py`：`DangerNpc` 三个走路去重测试。
- `collector/runner.py`：`count_full`，汇总加 `look_full`、`look_full_npcs_max`。
- `collector/tests/test_runner.py`：`EveryRoundNpcs` 的 look_full 测试。
- `collector/README.md`：NPC 字段的核对、rank、赶路不还手、大撤退、中立 NPC、40 个名额怎么看。
- `collector/tests/test_record.py`、`decide/tests/test_npc_mobs.py`：NPC 测试实体带 rank 等字段。

整个改动 `276d950..bf29512` 另有第一轮审过的 `collector/record.py`、`collector/sightings.py`、`decide/README.md`、`longmove/tests/test_http.py`。

完整 diff：`git diff 276d950..bf29512`。

</details>

结论：NEEDS_CHANGES
