# W-D 危险记忆的新鲜度：只算 120 秒内的点、看得到却不在就删、旧点只进简报

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-danger diff 27d8975 cc7b8a1`，行号按 cc7b8a1。改动给 `longmove/danger.py` 的危险记忆加了时间维度。出发检查和 path_plan 路线检查只用 `danger_fresh_s`（120）秒内见过的位置，更旧的只写进 `warnings` / `danger_old` 简报。记忆每次学习时，用这一轮没满 40 的新鲜 look 删掉 60 码内看不到的点；删掉的点记成墓碑 `gone`，挡住名录和缓存里比删点更早的见闻。两条 STV 测试用的是线上 `danger.json` 里 Samantha 的真实位置和时间：13:13:43 那次现在一路走到 Nesingwary；13:19:08 那次照样被 77 秒前的点拒绝，130 秒后放行；`danger_fresh_s` 设 0 时又被 34 小时前的点拒绝。在 `%TEMP%` 副本里 longmove 的 384 条测试全过，实现者的 45 条变异重跑后全部被杀。

Watch for：删点会把走路时前方检查要用的"30 秒内的 NPC 位置"一起删掉（中，confirmed）。一只每轮 look 看不见的敌对 NPC，只要离某个 look 没满的队员 60 码内，下一轮就从记忆里消失，前方检查不再为它停下。Supervisor 说过走路时的规则不变，这条改了它。守卫也按 120 秒放开（中，confirmed，需要 Supervisor 定）：Tarren Mill Deathguard 这类固定站岗、名录里又没有的守卫，10 分钟前见过的岗位不再拒绝出发，也不再让规划的路线停下。另有 5 条低。

**Verdict**: NEEDS_CHANGES

## High-level view

新鲜度靠 `Memory.hits` 新加的 since / before 两个参数切分。出发检查和路线检查传 since = now − 120 s，旧点当作不存在，也不再让主力算作"已经在它范围里"。这条规则不分种类，守卫和种子位置（Mor'Ladim 的 16 个点）都包括在内。

走路时的实时检查在每个步行段都生效：每个 tick 跑前方检查，每次 path_plan（包括截断后、卡住后、暂停后、落地或下船后的那一段）都用新鲜记忆加视野检查整条路线。飞行点集合、上下船的走位、拾取和战斗时不查，和 27d8975 一样；那时这些阶段也没有记忆检查，所以 W-D 没在这里开新口子。新口子在删点：它会删掉走路时"墙后 NPC"那部分检查要用的 30 秒内位置。

看见者的条件和实现者的说明一致。除了视线遮挡（Supervisor 接受的代价）和上面这一条，没找到别的误删路径。

墓碑只挡见闻时间早于删点那一轮的名录 / 缓存记录。之后再看到她，都会照常记回，不会长期压住真回来的怪。墓碑有两个副作用：只有 NPC-only look 看得到的 NPC，每读一次缓存就"记回再删"一次；墓碑的判断不看配置，把 `danger_fresh_s` 设 0 回不到 W-D 之前。

不涉及危险记忆时，游戏调用和事件和 27d8975 一样。唯一的差别是 `make_plan` 每次多读一次 view，包括 `GET /api/party`。

STV 两个场景测试是可信的。但新测试和原有的走路 NPC 测试都没设 `look_ok` / `look_full`，删点在这些测试里从来不跑，第 1 条就是这样漏掉的。我另做的 7 条变异有 4 条存活。

<details>
<summary>Issues (7)</summary>

1. **删点吃掉走路时的 30 秒 NPC 记忆**（中，confirmed）：`longmove/danger.py:435` 删点时不看位置多新、是不是 NPC；`longmove/engine.py:456` 每轮都调；`engine.py:545` 前方检查的 `recent()` 从同一份 `pts` 里取。场景：NPC-only look 2 秒前看到 Samantha 在前方 50 码的石头后面，Owenblade 的 look 没满 40、离她 60 码内，这一轮记录里没有她。下一个 tick 这个位置被删，走路继续（探针：look_full 未知时停下，look_full false 时继续走，记一行 `danger_dropped`）。改法：`forget_unseen` 不删 NPC 在 `DANGER_RECENT_S`（30 秒）内见过的位置，例如多传一个 `keep_after = now - DANGER_RECENT_S`；补一条设了 `look_ok` / `look_full`、有人在 60 码内的走路 NPC 测试。
2. **守卫也按 120 秒放开**（中，confirmed，需要 Supervisor 定）：`danger.py:354` 的时间过滤对所有条目一样。守卫（roles 为 gossip 或空）不进固定 NPC 名录（`collector/atlas.py` 的 `fixed_npc` 要求有服务角色或任务标记），10 分钟缓存 600 秒后就忘，所以 `danger.json` 是岗位唯一的长期记忆。改了以后，岗位在最后一次被看到 120 秒后就什么都不拦（探针：终点 30 码内有 10 分钟前见过的 Tarren Mill Deathguard，出发放行，只有一句简报；27d8975 会拒绝）。改法：`hits` 对 `guard` 条目不按 since 过滤，或者单设 `danger_fresh_guard_s`（0 = 不限）；删点照常适用，守卫真不在时由它处理。Mor'Ladim 这类种子精英要不要同样处理，一并请 Supervisor 定。
3. **`danger_fresh_s` 设 0 不是完整回退**（低，confirmed）：`longmove/README.md:87`、`:233` 写设 0 就"回到 W-D 之前"。但删点由 `danger_seen_yd` 单独控制，墓碑判断（`danger.py:301` 的 `_buried`）完全不看配置；两项都设 0 以后，文件里的 `gone` 照样挡住更早的名录 / 缓存见闻。改法：README 写明要两项都设 0，并说明墓碑会保留；或者 `danger_seen_yd` 为 0 时让 `learn` 跳过 `_buried`。
4. **只有 NPC-only look 看得到的 NPC 反复记回再删**（低，confirmed）：缓存每读一次（移动中 3 秒，空闲 15 秒），就把一条比上次删点更新的见闻记回，同一个 tick 里 `_forget_unseen` 又删掉，每次一行 `danger_dropped`，记忆每 30 秒写一次文件（探针：空闲 30 秒，读了 2 次缓存，删了 2 次）。改法：第 1 条的 30 秒保留能消掉大部分；或者同一个位置的 `danger_dropped` 几分钟内只记一次。
5. **`make_plan` 多读一次 view，且在锁外读记忆**（低，confirmed）：`engine.py:933` 在 `_make_plan`（`:947` 已经读过一次）之后再调 `deps.view()`，也就是再读一次快照、再发一次 `GET /api/party`。危险检查关掉或 `danger_fresh_s` 为 0 时也照读。`longmove/http.py:328`、`:337` 在锁外调 `make_plan`，简报读 `self.danger` 时 tick 线程可能正在改它。异常都被接住，最坏是 /plan 回答里一句简报不准；start 在锁里会重算，不受影响。改法：把 `_make_plan` 读到的 view 传出来复用；`_danger_levels()` 为假或 `danger_fresh_s` 为 0 时不读。
6. **几条新规则没有测试守着**（低，confirmed）：我加的变异里有 4 条存活：R1，`engine.py:510` 不按地图给看见者分组；R2，`engine.py:513` 的 `min(ts, now)` 改成 `now`，比记录还新的缓存见闻会被删；R3，`engine.py:935` `from="char:<主力>"` 时不写简报；R6，`engine.py:668-670` 简报出错时的兜底。STV 测试和 `DangerNpc` 的走路测试都没设 `look_ok` / `look_full`，删点在里面从不运行。改法：补这几条测试，STV 测试加一组"线上配置"（look_full false）。另外 `%TEMP%\wd_mutate.py` 的"新测试跑旧代码"一步取的是 `HEAD`，提交以后 HEAD 是 cc7b8a1，原样重跑会拿新代码比新代码，要改成 `27d8975`。
7. **简报的"最近一次位置"不按拦路规则挑**（低，confirmed）：`danger.py:369-381` 的 `_latest` 在组半径内挑最新的位置，不看 `APPROACH_YD` / `LOCAL_YD`，守卫也不用 80 码。简报可能报一个按拦路规则本来不算的位置，守卫则退回到报最近的位置。只影响文字，不影响是否出发。改法：可以不改；要改就让 `_latest` 只在 `_hit` 认可的那些位置里挑。

</details>

<details>
<summary>Details</summary>

## 1. 删点吃掉走路时的 30 秒 NPC 记忆

走路时的前方检查由两部分组成：记录的 `mobs`（五个人每轮 look 的合集），加上记忆里 30 秒内的 NPC 位置（`engine.py:122-123` 的 `DANGER_RECENT_S`；README"走的时候也看 NPC"那段）。后一部分是为 NPC-only look、宽 look 看到、而每轮 look 现在看不到的 NPC 留的，比如它走到了墙后，或者看到它的那个人的每轮 look 被 40 个上限截掉了。W-D 的删点恰好把这部分删掉：

```python
# engine.py:456   每轮学习的最后一步
self._forget_unseen(v, now)
# danger.py:435   不看这个位置多新，也不看是不是 NPC
if q[3] < ts and by is not None and by[0] <= seen_yd:
# engine.py:545   前方检查的 NPC 记忆从同一份 pts 里取
return seen + self.danger.recent(map_, max(since, self._fresh_since() or since))
```

缓存见闻的时间是看到它的那一轮的 ts，几乎总是早于当前记录。所以只要有一个 look 没满的队员离这个位置 60 码内，而这一轮记录里没有这个名字，它就在被记进来的同一个 tick 里删掉，`_danger_ahead` 只剩记录的 `mobs`。探针在 `started(LONG, 5)` 的步行中，往主力前方 (50, 15) 码放一个 2 秒前的 Samantha 位置，记录里没有她。所有人 look_full 未知时，下一轮停下（"前方有高等级怪"）；look_full 为 false 时（线上 `loot_window_s` 90 就是这样），记一行 `danger_dropped`，继续走。等转过建筑拐角、每轮 look 看到她时，可能已经在她的仇恨范围里。

改法是让删点不碰 NPC 在 30 秒内见过的位置。这样走路时的规则和 27d8975 完全一样，代价是刚见过的 NPC 位置在规划 / 出发检查里最多多拦 30 秒。13:19:08 那种 77 秒前的点照样会被删。

## 2. 守卫和种子位置也被 120 秒放开

`hits` 的过滤（`danger.py:354`）不分种类，受影响最大的是守卫。它们站在固定岗位上，旧位置仍然是好位置，Samantha 那种"巡逻走开了、点过期"的理由不适用；守卫真不在（被杀、换了位置）时，删点规则本来就会处理。守卫又不进名录（`collector/atlas.py` 的 `fixed_npc`），缓存 600 秒后就忘，所以 `danger.json` 是它们唯一的长期记忆。线上文件里 Tarren Mill Deathguard（55 级）有 6 个位置，最后一次是 2026-12-09 11:38 UTC。W-D 以后，队伍离开视野两分钟，这些岗位就只剩简报。探针：终点 30 码内有一个 10 分钟前见过的守卫位置，27d8975 拒绝出发；cc7b8a1 放行，`danger_old` 写"终点附近：10 分钟前在这附近见过 Tarren Mill Deathguard（55 级），现在不挡路"。

能接住的只剩实时检查。2026-12-08 起，记录的 `mobs` 里有了视线内的敌对 NPC，NPC-only look 也会提前看到守卫，比 10:15 那次死人时好得多。但在镇子里，每轮 look 的 40 个名额要和玩家、友方 NPC、生物共用，建筑也挡视线，这一层正好在镇子里最弱。建议守卫不受 `danger_fresh_s` 限制。这改的是 msg_33f9aaf2a8cc 的规则，要 Supervisor 定。实现者自己提的 Mor'Ladim 墓地这类种子精英是同一个问题，但它会巡逻，旧点过期的理由对它部分成立，可以一起问。

## 3. 旧点不拦以后，实时 look 漏看的残余口子

线上快照里五个人在 92–96 码处看到同一只 Caverndeep Pillager，大陆上的视距约 95 码，前方检查的 100 码基本够用。漏看主要有三种：视线被地形或建筑挡住；五个人的 look 都满 40；怪在 95 码以外，而路线拐进它 40 码内的那一段又不在前方 100 码里。到 27d8975 为止，这些情况有旧点在规划时兜底，现在没有了。这是 Supervisor 接受的代价，除了第 2 条的守卫例外，没有别的改法建议。不查的阶段（`engine.py:2478` 的飞行点集合，离主力 40 码内的飞行管理员；`:2577` 的上下船走位）和 27d8975 一样。

## 4. 删点规则会不会误删

看见者的条件在 `engine.py:504-510`。问到的几种情况都排除了：look 超时（记录的 `ok` 为 false）、满 40、`look_full` 未知（采集器 `loot_window_s` 为 0）、死人和灵魂、在飞、记录超过 5 秒、别的地图（按各人 status 里的 map 分组；只有 Memory 层有测试，见 issue 6）。传进去的是 `min(ts, now)`，比记录更新的缓存见闻不会被删，但也没有测试（R2）。同名守卫里只要有一只在视野里，这个名字的点就一个都不删。

三维距离：看见者在悬崖下方，平面 10 码、三维 55 码，照样删（探针）；在它上方 61 码，不删（实现者的测试）。种子位置没有 z（按 0 记），三维距离会偏大，只会往少删的方向偏。剩下的误删只有视线遮挡：60 码内被石头、建筑、地形挡住的怪会被删，直到有人再看到它。Supervisor 接受了这个代价，但第 1 条的 NPC 情况不该算在里面。

## 5. 墓碑和真回来的怪

`_buried`（`danger.py:456-459`）只挡"离墓碑 25 码内、而且见闻时间早于删点那一轮"的记录。探针：150 删掉的位置，记录在 200 又看到她（t = now），立刻记回；缓存里 140 的见闻被挡住。名录每看到她一次就更新那条记录的 last_seen，所以真回来以后，最晚下一次读名录就记回。墓碑每只最多 20 个，25 码内合并、取较晚的时间。墓碑是必要的：线上名录里 Samantha 有 6 条记录，最早的停在 2026-12-08 02:43，每 3 / 15 秒读一次，没有墓碑就删一个回来一个。

## 6. 实现者的偏离

`danger_seen_yd` 60 码、三维、不超过 `range_yd`：视距约 95 码，60 码给视线留了余量，可以接受。设 0 回到原来：只对出发检查和路线检查成立（issue 3）。墓碑：有必要，不挡真回来的怪（第 5 节）。look_full 未知时不删、一个人满 40 只排除他自己：都往安全的方向。简报报最近一次见到的位置：有一处小偏差（issue 7）。走路时 path_plan 路线经过旧点也写简报、`POST /plan` 只加简报：和要求一致，测试守着。实现者自己提的风险属实，守卫建议例外（issue 2）。

## 7. 不涉及危险记忆时和 27d8975 的差别

`_call` 的调用点没变，没有新增或改动任何游戏调用。新增的事件 `danger_dropped`、`danger_old` 和简报出错时的 `danger_error` 都要记忆里有相关条目才会出现。since / before 都为 None 时 `hits` 和原来一样；`_seen_now` 在默认 120 秒下取的仍是 now − 30。没有旧点时 `_with_danger_brief` 原样返回 plan，start 的回答和 `start` 事件的 `warnings` 不变。差别只有 `make_plan` 多读一次 view（issue 5）。

## 8. 测试和变异

两条 STV 测试（`longmove/tests/test_engine.py:1737`、`:1758`）用的是线上文件里 11 个真实位置和时间，主力位置、终点和 13:19:08 的拒绝理由都对得上 `logs/longmove.jsonl`。13:13:43 那次的 path_plan 路线是合成的，只保证经过 (-11684.4, -228.1) 1 码处。"120 秒内的点照拦""130 秒后放行""`danger_fresh_s` 0 回到原来"三件事都测到了。这两条测试里队员都没有 `look_ok` / `look_full`，删点不跑，和线上配置不同。

变异在我自己的副本 `%TEMP%\wd-review`（`git archive cc7b8a1`）里跑，脚本是 `%TEMP%\wd_review_mutate.py`。它复制自 `%TEMP%\wd_mutate.py`，改了两处：目录指向我的副本，"新测试跑旧代码"取 `27d8975`。基线 115 条全过；新测试在 27d8975 的代码上 20 条挂 19 条，唯一不挂的 `test_a_mob_that_stops_the_route_is_not_also_in_the_brief` 在旧代码里也会为这个点停下。实现者的 45 条全部被杀，每条都挂在具体的测试上，没有一条是靠导入错误被杀的，变异表可信。我另加的 7 条里，R5（`_buried` 用 now 代替见闻时间）、R7（路线检查不按 since）、R8（不看记录新鲜度）被杀，R1、R2、R3、R6 存活（issue 6）。

</details>

<details>
<summary>File map</summary>

- `longmove/danger.py`：`hits` 的 since / before / latest，`_latest`，`forget_unseen`、`_bury`、`_buried`，`gone` 的读写，`state` 的 `fresh_places` / `gone_places`，`ago_text`、`describe_old`。
- `longmove/engine.py`：`_forget_unseen`，`_danger_places`（从 `_danger_start` 拆出），`_fresh_since`，`_danger_brief`、`_with_danger_brief`、`_note_old_path`，`make_plan` 包一层简报，start 在读完视野缓存后重算简报，`_seen_now` 取 `danger_fresh_s`，`danger_state` 多了两个设置。
- `longmove/live.py`：view 的成员多了 `look_ok`、`look_full`，view 多了 `range_yd`。
- `longmove/config.py`：`danger_fresh_s`（120）、`danger_seen_yd`（60）。
- `longmove/README.md`：W-D 一节、日志事件、设置表。
- `longmove/tests/test_danger.py`：`Fresh`、`LiveView`。
- `longmove/tests/test_engine.py`：`DangerFresh`（STV 两条、简报、删点、名录不带回）。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-danger diff 27d8975 cc7b8a1`。

</details>

VERDICT: NEEDS_CHANGES
