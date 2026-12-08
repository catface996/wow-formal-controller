# 中立 NPC 打队员或盯着队员时也算怪（hostile-npc-mobs，50c8342）

审的是第二次复审（`reviews/review-hostile-npc-mobs-followup2-20261208.md`，写在 3ead166 上）之后的 50c8342（`git diff 3ead166 50c8342`）。它实现 Supervisor 2026-12-08 稍后的决定"正在打队员或者盯着队员的中立 NPC 也收进怪物列表，按普通怪处理；没在打人的中立 NPC 照旧不收"：`collector/record.py` 的 `is_mob` 对每个观察者的 look 单独判断，中立 NPC 的 look 目标是队员（包括看的人自己 "you"）时收进 `mobs`，`merge_mobs` 把队员 id 传进去；另外做了第二次复审的两条建议。四个测试集 155 / 565 / 96 / 271 全过；和 main a3e1ea6 合并没有冲突，合并后 155 / 592 / 109 / 271 全过；我在临时副本里跑了 6 个变异，全部杀死。主要问题是规则只看这一轮的目标：中立 NPC 一没目标就从 `mobs` 消失，而打架时它没目标的时候，恰好是残血逃跑和被眩晕的时候。

Watch for：
- 中立 NPC 残血逃跑、被 Hammer of Justice 眩晕时没有目标，当轮就不算怪了（confirmed，临时探针）。逃跑的路上有没开打的敌对怪时，换成 creature，坦克、盗贼、骑士三个都会 `stop_attack`（用户 2026-12-05："追的前提是前方没有更多的怪"）；换成中立 NPC，三个都不停，服务器的自动攻击会追着它跑进怪堆。坦克还把锁记成"死了"。阻塞。
- 规则只看 look 的目标，不看战斗。代码路径 confirmed：服务器要是在对话或脚本里把 NPC 的目标设成队员，守护会一起去打这个商人（探针：目标是 Owenheal 时，坦克 attack、骑士 Hammer of Justice、盗贼 attack）。会不会真的触发是 possible：存下的回复里没有一次 NPC 在战斗外盯着玩家，但也没有一次 look 能确定是在对话时读的。建议加一条"被盯的那个队员这一轮在战斗中"，这一条要 Supervisor 同意。
- 几处说明还写着"中立 NPC 不是怪"（confirmed）：`collector/README.md:119` 最后一句、`:161`，`decide/README.md:96`，`collector/record.py:7`。

**Verdict**: NEEDS_CHANGES

## High-level view

`is_mob(e, party_ids, viewer_id)` 对每个观察者看到的那一条单独判断：中立 NPC 的 `target`（"you" 换成看的人自己）是队员才收。收进来以后，它和 creature 一样是那个队员的 `seen: true` 攻击者，也是坦克锁定、骑士救治疗的目标。"盯着"只能用 look 的 `target` 来判断：look 工具说明它是这个单位自己当前的目标（客户端目标框里显示的目标的目标），look 不给仇恨。规则的每个条件都有测试钉住。

收不收只看这一轮。中立 NPC 逃跑时没有目标（项目在 creature 身上实测过），被眩晕时按坦克树自己的假设也没有，它当轮就离开 `mobs`；被变羊的怪保留目标，不受影响。离开以后，"前方有怪不追"失效，坦克的锁按死亡结算，被打队员的 status 让它变成谁都看不见的攻击者。修法是让刚在打队员的中立 NPC 再留在 `mobs` 里一段时间（比如 `FLEE_FOUGHT_S` 的 10 秒），按 creature 的方式合并。探针里这样做以后，守护的决定和 creature 完全一样。

对话这条风险，没有证据会发生，但发生了代价很大。存下的回复里没见过 NPC 在战斗外盯着玩家，但也没有一条能确定是在对话时读的；就我所知，cmangos 处理对话时不设目标，脚本 NPC 怎样不清楚。一旦发生，守护会整队去打一个商人：在地精城镇会招来守卫、掉声望，模块 2 也可能因此撤退。加一条"被盯的队员这一轮在战斗中"就能防住。真打架不受影响，因为单位一开打，双方当场进战斗。

几个观察者看到的目标不一样时，只有看到它在打队员的观察者算数，合并偏向"算怪"；代价是 `seen_by` 和 `nearest` 会少人，和 README 写的不一样。长途移动的危险记忆和走路检查只收敌对的（`longmove/danger.py:146-150`），中立 NPC 不会被记成危险守卫。

第二次复审的两条建议都做了。那次的第 3 条（重启采集后的三项核对）还没做，可以再加一项：第一次和中立 NPC 打时，看它逃跑、眩晕时 `target` 是不是空的。

<details>
<summary>Issues (6)</summary>

1. **中立 NPC 没了目标就出列**（阻塞；confirmed）— 让最近一段时间（比如 10 秒）在打队员的中立 NPC 留在 `mobs` 里、按 creature 合并：runner 记下 id，传给 `merge_mobs`。补三个测试：逃跑、路上有怪时三个近战停追；坦克身边被眩晕的锁不丢；过了保留时间、不再盯队员的 NPC 离开 `mobs`。
2. **对话或脚本设的目标会被当成攻击**（代码路径 confirmed，触发 possible）— Supervisor 同意后，要求被盯的队员这一轮自己的 look 在战斗中，并加一个"不在战斗中的队员被商人盯着，不算怪"的测试。改代码之前，主力下次和 NPC 对话后，查 `/api/sightings` 里这个 NPC 的 `target` 来验证。
3. **观察者意见不一时 `seen_by` 少人**（confirmed，影响小）— 随第 1 条一起按 creature 合并；不改的话，在 `collector/README.md:102` 和 `record.py:7-8` 写明。
4. **过时的说明**（confirmed）— 改 `collector/README.md:119` 末句、`:161`，`decide/README.md:96`，`record.py:7`；`runner.py:235` 的 `look_full_npcs_max` 传上队员 id，或者在说明里写一句。
5. **坦克和盗贼没有中立 NPC 的测试** — `decide/tests/test_npc_mobs.py` 只给骑士救治疗加了中立的版本，坦克锁定和盗贼保护治疗也各加一个。
6. **重启后的核对**（沿用第二次复审第 3 条）— 那三项之外，再看中立 NPC 逃跑、眩晕时记录里的 `target`。

</details>

<details>
<summary>Details</summary>

## 中立 NPC 一没目标就出列

```python
# collector/record.py:144-146（50c8342）
if kind == "npc" and e.get("reaction") in NPC_ON_PARTY_REACTIONS:
    t = _target(e.get("target"), None, viewer_id)
    return bool(t) and t["id"] in party_ids
```

规则是逐轮、逐个观察者判断的，记录（`build_record`）不记得上一轮。creature 没目标时还在 `mobs` 里（`target: None`），守护靠这一点处理打架中的三种状态：逃跑（`shared.py:424-427`：live 里逃跑的 Goblin Craftsman 等都没有目标；`test_flee.py` 也写着 "seen live: a fleeing mob has none"）、眩晕（`tank.py:51` "near the tank: stunned or fleeing, kept"，`tank.py:442` "no target at all (stunned, fleeing)"）、回家（evade）。被变羊的怪不在其中，`shared.py:120` 记的是 "a sheep keeps its last victim as target"。中立 NPC 进入这三种状态时，它不再是怪，只剩被打队员 status 里的那一条。

我在 50c8342 的导出树里跑了三个探针（`decide/tests/party.py` 的整队模拟和 `build_record`，没改项目文件）：

```
逃跑，路上 30 码有一只没开打的敌对怪（test_flee.MobAhead 的布置）
  creature  Owentank stop_attack (stop_chase)   Owenblade stop_attack (C0_stop_chase)   Owenlight stop_attack (stop_chase)
            坦克锁结算 fled
  中立 NPC  Owentank 无动作 (no_target)         Owenblade 无动作 (no_target)            Owenlight 无动作 (idle)
            坦克锁结算 dead，kills 1；三个人的 attacking 仍是 A

坦克身边 2 码，眩晕两轮后回来
  creature  锁一直保持
  中立 NPC  锁结算 dead，kills 1；回来后重新锁上

没了目标、Owenheal 的 status 仍列着它
  creature  在 mobs 里，target None，不是任何人的攻击者
  中立 NPC  不在 mobs 里，Owenheal attackers [N]，seen: false（位置取 status 的）
```

第一组是阻塞的原因。`b_stop_chase`（`shared.py:541-555`）只在 `fleeing(c)` 里找到那只怪时才发 `stop_attack`，而 `fleeing` 只看 `c.mobs`（`shared.py:475`）。NPC 一消失，三个近战的攻击命令还挂在它身上，服务器会带着他们追过去。用户 2026-12-05 那条规则要防的正是这个，而且规则说的是"所有近战，都要是一样的逻辑"。人形 NPC 残血逃跑是常态，Supervisor 的决定又是"按普通怪处理"，所以这不是边角情况。

第二组让坦克的击杀数多算一次。远处锁的 `next_in_fight` 规则要看 `kills`：这一仗已经死过一只锁时，坦克马上走过去，不再等。第三组和 creature 是反过来的：它变成"谁都看不见的攻击者"，采集把这个队员放进 `hidden`（`runner.py:456`）；治疗在 NPC 逃跑期间仍然算自己被打（`healer.attackers` 把 status 里的攻击者算进去，只扣掉被控的）；撤退（`retreat.py:182-183`）和赶路不还手（`travel.py:121`）从 `mobs` 取 rank，取不到就按普通怪算，精英 NPC 在撤退打分里被低估三倍，赶路不还手也不会因为"有精英"放开。

修法放在采集。runner 记住最近 `NPC_KEEP_S` 秒内在打队员的中立 NPC（`{id: 最后一次的时间}`），把这组 id 传给 `merge_mobs`；在这组里的 NPC 按 creature 的方式合并，所有观察者都算，目标可以是空的，`record.py` 仍是纯函数。时长建议和 `FLEE_FOUGHT_S`（10 秒）对齐，具体由作者或 Supervisor 定。这样它在逃跑、眩晕、回家时还在 `mobs` 里；中立的怪不算没开打的敌对怪，留着它不会让谁躲它或去拉它。我在同一个逃跑布置里把 A 改成中立 NPC 留在 `mobs` 里（`target: None`），三个近战都 `stop_attack`，坦克的锁结算为 `fled`，和 creature 完全一样。

## 和 NPC 说话时它会不会"盯着"队员

先说代码路径（confirmed）。我把一个中立商人放在 Owentank 身边 2 码，五个人都不在战斗，它的 look 目标是一个队员：

```
目标 Owentank：第 0 轮 Owentank attack N；第 1 轮 Battle Shout
目标 Owenheal：第 0 轮 Owentank attack N，Owenlight Hammer of Justice N，Owenblade attack N，Owenheal C3_safe_spot（Fade）
               第 1 轮 Owentank Taunt N，Owenlight attack N，Owenblade 技能 N
```

没有哪一层会拦：`fight_clock`（`shared.py:801-802`）只要有队员 `attacked` 就开打；赶路不还手只在主力边走边被打时才生效；`decide/gate.py` 不知道主力在不在对话。模块 2 的撤退按 `RANK_WEIGHT` 和 `level_factor`（`retreat.py:54-55`，每高一级 ×1.2）把它算成在打队伍，一个高 10 级的普通 NPC 就有 1.2^10 ≈ 6.2，过了五人在场时 6 的线（`retreat_threat`），整队会撤退。长途移动会把这个队员当成被打，移动停下（`longmove/engine.py:36-37`、`:1071`、`:1146`）。

再说会不会发生（possible）。look 的说明写 `target` 是 "the unit's OWN current target"，也就是客户端目标框显示的目标的目标。能找到的证据：桌面上 wow\teamfight、wow-ev2、wow-ev3、wow-archive 等目录存下的完整 look 回复里有 138 个 NPC 实体（find_npc 日志里的摘要不带目标，没算），全是友好的，只有 1 个带目标（Mountaineer Stenn，目标 Forest Lurker）；`~/.kiro` 的会话记录里有 137 处 NPC 实体（53 个不同的 NPC），也全是友好的，带目标的只有在打 Forest Lurker 的 Mountaineer Roghan，其余是测试数据。会话记录里的 `interact` 调用都是和队员交易，找不到"刚和 NPC 对话完就 look"的样本。视野缓存会存 NPC 的目标（`sightings.state_of`），但只在内存里放 10 分钟；现在队伍在副本里，`/api/categories` 显示 NPC 0 个。所以能说的只有：NPC 在战斗外盯着玩家，一次都没见过，但也没有在对话时专门看过。就我所知，cmangos 处理对话（gossip hello）时只暂停 NPC 的巡逻，不设目标，普通对话大概率不会触发；脚本 NPC（交任务后转身、对玩家放法术、护送）怎么设目标不清楚。

建议的防护：

```python
# merge_mobs：这一轮自己的 look 说在战斗中的队员
fighting = {m["id"] for n, m in members.items() if not look_error(looks.get(n)) and looks[n]["self"].get("combat")}
# is_mob 的中立分支
return bool(t) and t["id"] in party_ids and t["id"] in fighting
```

WoW 里一个单位对玩家开打，双方当场进战斗，所以真在打人的中立 NPC 不受影响；对话、交任务不会让玩家进战斗。剩下的漏洞是队员正在和别的怪打、旁边一个 NPC 因为别的原因盯着他，这种情况少得多。这一条把"盯着队员"收窄成"盯着一个在战斗中的队员"，要 Supervisor 同意。不改代码也能先验证：main 上每个人只看 NPC 的 look 已经每两三秒把附近 NPC 的目标写进缓存，主力下次和任何 NPC 对话后 10 分钟内查 `GET http://127.0.0.1:8771/api/sightings?name=<NPC 名>&exact=1&fields=name,reaction,target,age_s`，就知道对话时它的 `target` 是不是主力。友好 NPC 和中立 NPC 在服务器上走同一套对话处理，查友好的也算数。

## 观察者看到的目标不一样

```
Owentank 5 码看到 N 没有目标（或盯着别人），Owenheal 20 码看到 N 盯着自己
  中立 NPC  attacking Owenheal，nearest Owenheal，distance 20，seen_by {Owenheal: 20}
  creature  attacking None，nearest Owentank，distance 5，seen_by {Owentank: 5, Owenheal: 20}
```

`merge_mobs` 遍历的顺序不影响结果：只有看到它在打队员的观察者参与合并，其中最近的那个决定位置和目标。和 creature 的差别在于只要有一个观察者看到它在打队员就算数，最近的观察者看到什么都不管，合并偏向"算怪"这一侧。问题是 `seen_by` 少了人：`collector/README.md:102` 写的是"坐标取离它最近的那个人看到的；`seen_by` 记录每个看见它的人到它的距离"，`record.py:7-8` 也这么说。读 `seen_by` 的有法师的 C4_los（`mage.py:743`，走到看得见目标的队员那里，候选点会少）和撤退的同一地图判断（`retreat.py:159`）。第一节的修法（保留组里的 NPC 按 creature 合并）会顺带修好这里；不修的话，README 应写明中立 NPC 的 `seen_by` 只列看到它在打队员的人。

## 第二次复审的建议、测试和文档

第二次复审第 1 条：`test_engine.py:1303`（视野里一只在路边 50 码，同名的记忆位置在路边 30 码、2 秒前见过）在 50c8342 上停下；把"去掉离视野里同名那只 25 码以内的位置"放回 `_seen_now`，这个测试失败，其他 270 个通过。第 2 条：`engine.py:460-462` 和 `longmove/README.md:81` 补了"记录把记忆里的 NPC 报成 creature 时，现在照算，只会多停"。

变异（每次重新复制导出树，`python -B`）：

```
is_mob 去掉中立分支                 杀死：test_record 1 个，test_npc_mobs 2 个
中立 NPC 有目标就收（不看是不是队员） 杀死：test_record 2 个，test_runner 1 个
"you" 不换算成看的人                 杀死：test_record 1 个
中立 NPC 没目标也收                  杀死：collector 5 个，test_npc_mobs 1 个
merge_mobs 不传队员 id               杀死：test_record 1 个，test_npc_mobs 2 个
longmove 25 码以内同名去重           杀死：test_engine.py:1303
```

Not tested：中立 NPC 没了目标的那几轮（第一节）；几个观察者意见不一时的合并；坦克锁定和盗贼保护治疗遇到中立 NPC 的情形（`test_npc_mobs.py` 只给骑士救治疗加了中立的版本，`:95`）。

过时的说明（confirmed）：`collector/README.md:119` 末尾还是"中立 NPC 被打还手时也不是怪……Supervisor 定的是只收 `hostile`，所以没改"，和同一段前面的新规则矛盾；`:161` 视野缓存一节写"记录只把敌对的当怪"；`decide/README.md:96` 写"中立、友好的 NPC 不算"；`record.py:7` 的 mobs 规则只列敌对 NPC。另外 `runner.py:235` 的 `look_full_npcs_max` 调 `record.is_mob(e)` 时不传队员 id，盯着队员的中立 NPC 会被算成"不是怪的 NPC"，只影响统计。

</details>

<details><summary>文件</summary>

`3ead166..50c8342`：

- `collector/record.py`：`is_mob(e, party_ids, viewer_id)` 收目标是队员的中立 NPC，`NPC_ON_PARTY_REACTIONS`，`merge_mobs` 传队员 id，说明。
- `collector/tests/test_record.py`：新测试（盯着 Owenheal、盯着看的人自己、盯着别人、没目标、友好、尸体），两个旧测试的数据改成目标不是队员。
- `collector/tests/test_runner.py`：满 40 个的测试数据里，中立商人的目标改成队外的人。
- `decide/tests/test_npc_mobs.py`：中立 NPC 在队员身上是怪，骑士救治疗对中立 NPC 和 creature 一样。
- `collector/README.md`：每轮 look、`mobs`、"敌对 NPC 也是怪"三处写上中立 NPC 的新规则。
- `longmove/engine.py`、`longmove/README.md`：第二次复审第 2 条的说明。
- `longmove/tests/test_engine.py`：第二次复审第 1 条的测试。
- `reviews/review-hostile-npc-mobs-followup2-20261208.md`：第二次复审文件随提交进来。

完整 diff：`git diff 3ead166 50c8342`；整个分支 `git diff 276d950 50c8342`。

</details>

结论：NEEDS_CHANGES
