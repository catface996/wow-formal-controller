# 敌对 NPC 进守护的怪物列表：第二次复审（hostile-npc-mobs，3ead166）

审的是复审（`reviews/review-hostile-npc-mobs-followup-20261208.md`，写在 bf29512 上）之后的 3ead166（`git diff bf29512 3ead166`），并按整个分支（`git diff 276d950 3ead166`）核对两轮审查的条目。复审唯一阻塞的第 1 条换了一种办法解决：走路检查不再因为视野里有同名 NPC 而去掉任何记忆位置（`longmove/engine.py:477`），`Memory.recent` 回到 main 的字段，`DANGER_SAME_NPC_YD_S` 删掉。复审建议的按 look id 去重没有做，代价是视野里那只 NPC 自己 30 秒内的旧位置也会让走路停下；main 上同一只 NPC 不在视图里，它的位置本来就全算，所以这个代价不是新的。分支上四个测试集 154 / 564 / 96 / 270 全过；和现在的 main a3e1ea6 合并没有冲突，合并后 154 / 591 / 109 / 270 全过；我在临时副本里跑了 8 个变异，杀死 7 个。两轮审查没有剩下阻塞的条目。

Watch for：
- 提交说明和代码注释说走路检查对 NPC 位置"和 main 完全一样"，不完全准：look 把一个已知 NPC 报成 creature 时，main 按名字去掉它的记忆位置，3ead166 照样算（confirmed，临时探针：同一场景 main `moving`，3ead166 `stopped`）。方向是多停一次，不是少停。
- "去掉离视野里同名那只 25 码以内的位置"这个变异存活（confirmed）。两只同名守卫站得很近时记忆里只有一个合并后的位置，这样的去重会把被挡住的那只吞掉，现在没有测试拦它。
- 重启采集后的三项核对还没人做（缺口 confirmed，沿用前两轮）：`kind: "npc"` 的怪有没有 `attacking` 和 `cast`，城里的 `look_full`，法师 `C3_walk_off` 的 void 次数。

**Verdict**: APPROVED with suggestions

## High-level view

3ead166 把走路检查改回不去重：`_seen_now` 返回视图里的怪加上记忆里最近 30 秒的全部 NPC 位置。和 main 比，交给 `live_hits` 的列表只多不少，所以走路时不会比 main 少停。复审的场景（视野里的守卫 A 离守卫 B 的位置 50 码，B 被房子挡住 9 秒）现在会停下，和 main 一样。

代价是视野里那只敌对 NPC 自己的旧位置 30 秒内照样算，巡逻守卫离开路边以后可能多停一次。main 上同一只 NPC 根本不在视图里，它的位置也全算；唯一比 main 多停的情况是 look 把已知 NPC 报成 creature。按 id 去重能去掉这个代价，作者留作以后的选择，这个代价 main 上就有，不必在这个分支上做。

新测试补上了复审要的"往危险方向错"的情形，并把代价钉住。按名字去重、bf29512 的"走得到"规则、只看 15 秒、不看记忆位置都会让测试失败，只有 25 码以内的同名去重能过。

采集这边，`look_full_npcs_max` 的测试数据加了一个友好 creature 和一个队员，去掉 `kind == "npc"` 时测试失败；`collector/README.md` 写明了 139 个实体是 64 个友好 NPC、敌对 NPC 的 `target` / `cast` 是推断，也写了 40 个名额对法师后撤点视线的影响。两轮审查的 13 条里，阻塞的两条（第一轮第 1 条、复审第 1 条）都解决了，其余的已解决，或者交给 Supervisor 和重启后的核对。

审查期间 main 走到了 a3e1ea6（赶路不还手和大撤退共用 `common/samemap.py` 的同一地图规则）。两边都改的只有 `decide/README.md`，合并干净。合并后，有人看得见的敌对 NPC 攻击者按它的 `seen_by` 判断在不在主力的地图上，和 creature 一样，`collector/README.md` 里赶路不还手和大撤退的描述仍然成立。

<details>
<summary>Issues (4)</summary>

1. **25 码以内的同名去重没有测试**（`longmove/tests/test_engine.py` 的 `DangerNpc`；confirmed）— 加一个测试：守卫 A 在视野里 (x+60, 50)，同名的记忆位置在 (x+60, 30)、2 秒前见过，要停下。临时探针在 3ead166 上停下，在存活的变异上继续走。不阻塞。
2. **"和 main 一样"的说法不完全准**（`longmove/engine.py:452-462` 的说明、`longmove/README.md:81`；confirmed）— 补一句：look 把已知 NPC 报成 creature 时，现在比 main 多算它的旧位置（只会多停）。不阻塞。
3. **重启后的核对**（沿用第一轮第 3 条和复审第 5 条；缺口 confirmed）— 重启采集后：第一次和敌对 NPC 打时看 `kind: "npc"` 的怪有没有 `attacking` 和 `cast`；在城里看 `logs/collector.jsonl` 的 `look_full`、`look_full_npcs_max` 和 `round_ms`；对一下法师 spotlog 里 `C3_walk_off` 的 void 次数。
4. **中立 NPC 打人看不见**（第一轮第 7 条）— 仍等 Supervisor 定，代码不改。

</details>

<details>
<summary>Details</summary>

## 走路检查：回到不去重，比 main 只多不少

```python
# longmove/engine.py:477（3ead166）
return seen + self.danger.recent(map_, self.deps.clock() - DANGER_RECENT_S)

# longmove/engine.py（main 276d950）
named = {x.get("name") for x in seen if isinstance(x, dict)}
return seen + [x for x in self.danger.recent(map_, self.deps.clock() - DANGER_RECENT_S)
               if x["name"] not in named]
```

"不会比 main 少停"成立的理由：分支上的 `seen` 是 main 上那些怪，加上记录里的敌对 NPC（`kind: "npc"`、`roles`）。`_seen_now` 前半段的补全（记忆认识的 NPC 补成 kind npc，记忆认识的守卫在自己的 roles 不说话时补上 guard）没改，creature 现在带的 `kind: "creature"` 和没有 kind 一样被补全。`recent` 只去掉了 `seen_t`（`longmove/danger.py:290-299`）。`live_hits`（`danger.py:312-332`）对每个条目单独判断，`_one_per_name`（`engine.py:480`）只在同名命中里挑一条，所以 main 上的每个命中在分支上都还在。出发和规划路线用的 `Memory.hits` 没动。

代价由 `test_engine.py:1303` 钉住：Samantha 10 秒前在路边 15 码，现在在视野里、路边 45 码，走路照样停下；40 秒前的位置不再算。提交说明说这对 NPC 位置"正是 main 的行为（main 上视图里从来没有 NPC）"，`_seen_now` 的说明和 `longmove/README.md:81` 也这么写。但 main 的 `_seen_now` 已经处理过视图里的 NPC：look 把一个已知 NPC 报成 creature 时（longmove-danger-kind 审查第 1 条），它进记录的 `mobs`，main 按名字把它的记忆位置去掉。我在 main 和 3ead166 的导出树上跑了同一个探针：记忆里 Samantha 10 秒前在路边 15 码，视图里一只同名、没有 kind 的 creature 在路边 45 码。main 上 `moving`，3ead166 上 `stopped`（"前方有高等级怪：Samantha Swifthoof（40 级 NPC……）"）。这种情况会不会发生，那次审查判断是 likely；差别只会让走路多停，不影响阻塞条目的结论，但说法应该补一句。

## 新测试和变异

我在 3ead166 的导出树里一个一个试（每次重新复制，`python -B`，不写 `__pycache__`）：

```
按名字去重（main 那一行）                       杀死：test_engine.py 1260、1274、1303 失败
bf29512 的 engine.py / danger.py（走得到规则）  杀死：1274（9 s、25 s）、1303
不加记忆位置（return seen）                     杀死：6 个测试失败
只看最近 15 秒的位置                            杀死：1274（25 s）
去掉离同名视野怪 40 码内的位置                  杀死：1303
recent 的位置一律不当守卫                       杀死：test_danger 和 test_engine 各一个
look_full_npcs_max 不看 kind == "npc"           杀死：test_runner.py:826
去掉离同名视野怪 25 码内的位置                  存活：270 个全过
```

存活的这个变异会出事。两只同名守卫相距不到 `danger_merge_yd`（25 码）时，记忆只留一个位置：先被看到的那只的坐标，之后视野里另一只每轮都把它的时间刷新（`danger.py` `learn` 的合并）。视野里那只离路线远、被挡住的那只在路边时，这个位置是唯一能让走路停下的东西，去掉它就和复审第 1 条一样。现有测试里同名的视野怪和记忆位置最近也相距 30 码（Samantha），25 码以内没人管。临时探针：`started(LONG, 5)`，守卫 A 在视野里 (x+60, 50)（离路线 50 码，不命中），同名的记忆位置在 (x+60, 30)、2 秒前见过；3ead166 上 `stopped`（"前方有高等级怪：Tarren Mill Deathguard（55 级 NPC 守卫……"），变异上 `moving`。把它加成测试即可。

## 两轮审查的条目

第一轮（`review-hostile-npc-mobs-20261208.md`）：

1. 同名 NPC 的记忆位置被吞掉（阻塞）：解决，见上。bf29512 的"走得到"规则已经删掉，分支上没有任何按名字或距离的去重。
2. longmove 的旧说法：解决（复审已确认，3ead166 又改了 `test_engine.py:876`、`:913` 两处测试说明）。
3. NPC 字段没在真实回复里看过：README 写明证据只来自友好 NPC（`collector/README.md:119`），敌对 NPC 的 `target` / `cast` 留到重启后的第一场看。
4. 40 个名额塞满看不出来：解决（`look_full`、`look_full_npcs_max`）。
5. rank 的说法：解决。
6. 赶路不还手的变化：解决；和 main a3e1ea6 的同一地图规则合并后仍然成立，见下一节。
7. 中立 NPC 打人看不见：按 Supervisor 的决定不改，README 写明交 Supervisor 定。

复审（`review-hostile-npc-mobs-followup-20261208.md`）：

1. 同名守卫的位置几秒后仍被吞掉（阻塞）：解决，办法和建议的不同（不去重，而不是按 id 去重），在漏停这一侧更保守。
2. 去重往危险方向错时没有测试：解决（`test_engine.py:1274`、`:1289`），只剩 25 码以内这一档。
3. `look_full_npcs_max` 的 NPC 条件：解决（`collector/tests/test_runner.py:833-835`），变异被杀死。
4. NPC 字段的证据只来自友好 NPC：解决（`collector/README.md:119`）。
5. 法师后撤点视线：按建议不改代码，`collector/README.md:135` 写了 `main_seen` 和 `C3_walk_off_sight` 都按看不见处理；重启后的核对还没做。
6. 两个测试说明的旧说法：解决。

## 和 main a3e1ea6 合并

`git merge-tree --write-tree main 3ead166` 干净（树 96ac598）。main 从 276d950 之后加了法师后撤点视线（424d3a8 / 702d82d / d1d4545）和同一地图规则（a7d78aa / 3606d85 / a3e1ea6）；两边都改的只有 `decide/README.md`，合并后仍是 456 / 456 行 CRLF。

`common/samemap.attackers_on` 对记录 `mobs` 里有的攻击者按它的 `seen_by` 判断地图，只在 status 里的（`seen: false`）按被打的那个队员的地图。这个分支以前，敌对 NPC 打人时只在 status 里；现在有人看得见时它在 `mobs` 里，按 `seen_by` 判断，和 creature 一样，谁都看不见时还是 `seen: false`。所以赶路不还手（看得见时按 rank 照常不还手，看不见时马上放开）和大撤退（按 creature 打分、算 `coming`）的描述在合并后仍然对。

</details>

<details><summary>文件</summary>

修复提交 `bf29512..3ead166`：

- `longmove/engine.py`：`_seen_now` 不再去重，删掉 `DANGER_SAME_NPC_YD_S`，说明。
- `longmove/danger.py`：`Memory.recent` 去掉 `seen_t`，说明。
- `longmove/README.md`：走路时的 NPC 位置全算，代价。
- `longmove/tests/test_engine.py`：`DangerNpc` 三个新测试替换 bf29512 的两个去重测试，两处测试说明。
- `collector/tests/test_runner.py`：满 40 个的测试数据加友好 creature 和队员。
- `collector/README.md`：NPC 字段证据的范围，40 个名额对治疗和法师的影响，长途移动那条。
- `reviews/review-hostile-npc-mobs-followup-20261208.md`：复审文件随提交进来。

整个改动 `276d950..3ead166` 另有前两轮审过的 `collector/record.py`、`collector/runner.py`、`collector/sightings.py`、`collector/tests/test_record.py`、`decide/README.md`、`decide/tests/test_npc_mobs.py`、`longmove/live.py`、`longmove/tests/test_http.py`。

完整 diff：`git diff bf29512 3ead166`，`git diff 276d950 3ead166`。

</details>

结论：APPROVED with suggestions
