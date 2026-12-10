# 小批次 4 修改轮复审：回气点可达、到点判定、高度上限、水下记忆半径、主力回岸（96729f2..b683005）

审查范围：`git diff 96729f2..b683005`（10 个提交，15 个文件），worktree `C:\Users\Administrator\Desktop\wow-small4`，分支 small-4。对照上一份审查 `reviews/review-small4-20261210.md` 的中 1–2、低 3–9，以及 Supervisor 的决定 msg_a7f6798a3bf4、msg_ce1b1a40d89b、msg_b573c176f050（四个解释）和合并时的硬规则 msg_314d55adc34e（船甲板永远不算干地）。行号都按 b683005。严重程度分 中 / 低；把握程度分 confirmed（读代码或探针复现）/ likely / possible。线上目录 `C:\Users\Administrator\Desktop\wow-formal-control` 的状态和预期一致：`git status --short` 是 11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`）和 15 个未跟踪文件（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`）；本次没有在里面建任何文件。

上一份审查的九条里，八条在这一轮做到了，低 9 按约定留到合并。中 2 按 Supervisor 的决定 b 实现：守护把"在岸上等主力出水"写进自己的决策记录，长途移动看到后让主力走回那个人身边、停下、把这一段记进水下记忆。中 1 让游不到的回气点不再挡在近处的干地前面。复跑全部通过：decide 1,273 个、longmove 533 个测试，check.js 在线上日志副本上 172,827 项、0 失败，`mutations_small4.py` 135 / 135、`mutations_breath.py` 57 + 57 全杀。新发现两条中，都是这一轮引入的，改起来都只要几行。

**Watch for:**
- Owenlight、Owenblade 也会触发主力回岸（中，confirmed）：`shore_wait` 由每棵树的 `A_breath` 写，不只是有 B 等待的治疗、法师。探针里 Owenlight 刚浮上岸、离游泳的主力 31 码，长途移动就以"Owenlight 在岸上等主力出水……（这个队伍不游泳过河）"停下，记下一处不会过期的水下记忆；930baf1 只等了几秒，他被长途移动的跟随带上来，这一趟到达。
- 只知道一个游不到的回气点时原地不动（中，confirmed）：中 1 的 `far` 让回气点在什么都没有时也不用了，`_pick` 返回 none，人 HOLD 到淹死。探针里回气点 50–70 码、剩 18–26 秒，b683005 三种都淹死；回气点不查距离时三种都游到了，剩 2–4 秒。
- Supervisor 第 (1) 条照现在的写法，12-09 Hillsbrad 那片岸还是选不到（低，confirmed）：主力、Owenlight、Owenblade 离那两个人水平都不到 8 码，`dry_member` 判它们 near，跟高度无关；只有 `dry_any` 能取它们，而 `dry_any` 留在 4 码。要达到 Supervisor 说的效果，`dry_any` 里队友站的点也要用 8 码。
- 合并 small-3 时：路线检查要用剪过的路线（低 9，`longmove/engine.py:3252`）；甲板不算干地要改 6 处；`decide/runner.py` 现在两边都改了。

**Verdict**: NEEDS_CHANGES

## High-level view

逐条核对，都做到了：中 1 的 `far` 在 `decide/trees/breath.py:715-718`；低 3 的到点时刻在 `_note_there`（:587）、`surface_there` 一行（:942），上次的探针（status 晚 0.3 / 0.6 / 0.9 秒，被判错 6 / 5 / 8 次）现在是 `LateStatusAtTheBank` 测试，都是 0；低 4 的高度上限在 `_high`（:657）；低 5 的两个半径在 `longmove/engine.py:572-646`；低 6 的三处在 `longmove/http.py:401`、`engine.py:539-552`、`longmove/live.py:565-586`；低 7 的文字在 `_water_text`（engine.py:595-607）和 `_shore_stop`；低 8 的四个测试缺口都补上了；60 秒关键事件在 `_main_wait`（breath.py:385-403），我上次列的 7 个测试和变异行都有。

中 2（决定 b）：守护每轮把 `shore_wait {main, since, ashore, at}` 写进 `data/decisions/<成员>.json`（`decide/runner.py:325-328`），长途移动只认 5 秒内、不是演练、活着、`ashore` 为真的记录（`live.py:659-671`）。主力在游泳、有这样的成员离主力超过 30 码时，主力走回他站的位置，到了或 40 秒后停下，水下记忆记下主力下水前最后的干地点、这一段的潜水点和折返点（`engine.py:2664-2724`）。等的人死了，这一趟先在 `engine.py:1546-1548` 以"死了"停下；守护崩溃后它的记录 5 秒过期，退回原来的掉队等待。缺口是 `shore_wait` 的来源太宽（Watch for 第一条）。

中 1：`air` 超出 `reach_yd` 就跳过，让 `dry_any` 的近点先上。但 `reach_yd` 是保守估计（距离 × 1.3、留 5 秒），而"什么都不知道"时守护整轮 HOLD、不再动，所以回气点是唯一知道的点时，这一轮比 930baf1 更糟。4 码上限让"没有可用的干地"更常见。

高度上限：杜斯伍德 12-10 的两次选的都是比游泳的 z 高 1.2 码的点，不受影响；Hillsbrad 12-09 的回放现在是往上一次、然后 none（HOLD）。Supervisor 的跟进决定只给 `dry_member` 放宽到 8 码，而 Hillsbrad 那三个人水平都不到 8 码，`dry_member` 根本轮不到看高度，所以回放不变；`dry_any` 里队友的点也放宽才会变。

四个解释：Supervisor 在 msg_b573c176f050 定了。(2)、(3)、(4) 我同意；(1) 我建议按点的来源放宽（队友站的点，不论出现在 `dry_member` 还是 `dry_any`），否则 Hillsbrad 那个例子不成立。

合并 small-3（现在是 4ed4d68）：两边都改了的文件多了 `decide/runner.py`，共 9 个。路线检查那一行要用 small-3 剪过的 `w["path"]`。small-3 的门控让守护在船上不跑决策树，但别人或主力站在甲板上、以及这一轮新加的三处，仍然只看 `swimming`，甲板会被当成干地。

<details>
<summary>Issues (6)</summary>

1. **Owenlight、Owenblade 的 shore_wait 也触发主力回岸**（中，confirmed）— `decide/trees/breath.py:523-529` 在五棵树里都写这个标记，`longmove/engine.py:2680` 不看是谁；圣骑士、盗贼没有 B 等待，长途移动自己跟随他们，结果是一趟本来能到的移动停下，并留下一处不会过期的水下记忆。修：`_shore_back` 只认 `follow_skip` 里的人（或者守护只在 `b_follow` 的等待分支写这个标记）；补"Owenlight 有 shore_wait、在岸上离游泳的主力 30 码外 → 照旧掉队等待、到达"的测试和一行变异。
2. **游不到的回气点是唯一的点时原地不动**（中，confirmed，本轮引入）— `breath.py:715-718`：别的什么都没有时 `_pick` 返回 none，人 HOLD 到淹死，930baf1 会游过去。修：`far` 只管顺序，`WAYS` 最后再加一档不查距离的回气点；补"只有 60 码外的回气点、剩 22 秒 → up，然后 air"的测试。
3. **跟进提交的 8 码要跟着点的来源走**（低，confirmed）— 只放宽 `dry_member` 时 Hillsbrad 12-09 的回放不变（三个人水平都不到 8 码，判 near）；`_any_dry` 里队友站的点也要用 8 码。同一个提交里改 `HighDryPoint` 和 `Hillsbrad20261209` 的测试、`mutations_small4.py:105-111`、`breath.py` 的文档字符串、`decide/README.md`、`决策树/README.md`、`决策树/通用-决策流程.md`、`renderer.js:586` 的 `BREATH_SKIP.high` 和 `KEY_TIP.breath`、`check.js:1231-1235`。
4. **合并：路线检查用剪过的路线**（低，confirmed，即上次的低 9）— `engine.py:3252` 合并后写成 `self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`。
5. **合并：甲板不算干地**（低，confirmed，msg_314d55adc34e）— `_keep_dry`、`on_dry_ground`、`_keep_main_dry`、`shore_wait.ashore`、长途移动的 `main_dry`（W6a 和 `_shore_stop` 的水下记忆都用它）、`_shore_back` 的"到了"都要加 `transport` 判断；合并后各补一条测试。
6. **合并：两边都改的日志清单和控制台**（低，confirmed）— `renderer.js` 的 `BREATH_CLS` 一行（`main_wait` 对 small-3 的 `aboard`）、`breathText` 的 case、日志清单两边都留，`KEY_TIP.breath` 合成一段；`decide/runner.py` 两边的改动都留。解完重跑 check.js（线上日志副本）、`test_breath`、`test_water`、`mutations_small4.py`。

</details>

<details>
<summary>Details</summary>

## 主力回岸：Owenlight、Owenblade 也写 shore_wait

`breath.prepare`（`breath.py:523-529`）在"有等待记忆、这次没在憋气、主力在水里、自己没在掉气"时设 `c.flags["shore_wait"]`。`A_breath` 是五棵树的第一个节点，所以圣骑士、盗贼的守护也会在一次上浮之后写这个标记。B 的等待（不跟随、在岸上等主力出水）只在 `shared.b_follow` 里，只有治疗和法师的树用它。长途移动给 Owenlight、Owenblade 自己发跟随（`follow_skip` 只有 Owenheal、Owenfrost，`longmove/config.py:182`）；他们出水、呼吸条满了（`air_ok`）以后，长途移动随后就重新跟随，把他们带回主力身边。`_shore_back`（`engine.py:2680`）只看记录里的 `ashore`，不看这个人是谁。

探针一（`probe_light.py`，`Party` 夹具，和 `ShoreWait.surfaced` 同样的过程）：三个角色各自卡在水下、上浮、浮上来以后站到离游泳的主力 40 码的岸上。四轮里三个人的决策记录都有 `shore_wait {"ashore": true}`，Owenlight 的决策是 `assist/idle` 和 `buffs`，Owenblade 是 `B_out_of_combat`，都没有等待。

探针二（`probe_shore.py`，longmove 的 `WaterWorld`）：主力向西走进河里，Owenlight 站在东岸 x 5 不动（刚出水），主力离他 30 码以后放开他，让长途移动的跟随带他。`shore_waits` 按探针一的记录给出 Owenlight 在岸上等：

```
b683005, 有 shore_wait   stopped  "Owenlight 在岸上等主力出水，这段是水路（这个队伍不游泳过河），主力回到 Owenlight 旁边，交回执行者（记作水下记忆第 1 处 ..."
                          shore_back 1 次、water_learned 1 次
930baf1 行为（没有记录）  arrived  "到达目的地"（掉队等待几秒，他跟上了）
```

什么时候会碰上：Owenlight 憋气、他的守护上浮（A 去自己来路上 8 码外的干地，可能是 40 码外的岸），W5 在他缺氧时停着主力；他一呼吸，W5 放行，主力接着游。他在岸上出水、离主力超过 30 码的第一轮，长途移动就停下了。12-10 杜斯伍德的上浮点有 4.5 码的，也有 42 码的，所以在离主力 30 码以外上岸是会发生的。停下本身交回执行者，不出事；问题是那一处水下记忆不会过期，之后 40 码内的出发都被拒，执行者只能 `forget` 或者带 `ignore_water`。

修法：`_shore_back` 只认 `follow_skip` 里的人（`engine.py:2680` 的过滤加一个 `n in c["follow_skip"]`，这两个人的守护自己跟随，也只有他们会在岸上等）；或者守护只在 `b_follow` 的等待分支里写这个标记。前一种改一行，后一种更准（治疗打架时 `b_follow` 不跑，但那时长途移动本来也在暂停）。测试：Owenlight 有 `ashore` 的 `shore_wait`、在岸上离游泳的主力 30 码外 → 照旧掉队等待，跟上后到达，没有 `shore_back`、没有 `water_learned`；`mutations_small4.py` 加一行"不看是谁"。

## 回气点：别的什么都不知道时原地不动

`_target("air")`（`breath.py:715-718`）在回气点比 `reach_yd(r["left_s"])` 远时返回 `far`。`_pick` 依次问完 `WAYS`，都没有点就返回 none，`_move` 发 HOLD，此后每 3 秒重新挑一次（`_go`）。剩的秒数只会减少，`reach_yd` 只会变小，所以一旦判了 far，这次憋气里回气点再也不会被选。

`reach_yd` 是给干地排序用的保守估计：(剩余秒数 − 5) × 4.7 / 1.3。剩 22 秒时是 54 码；直线游 60 码只要 12.8 秒。

探针（`probe_airfar.py`，`DuskRiver` 的服务器改成"到处是深水，只有回气点 2.5 码内能呼吸"；其他四个人都在水里游，没有任何干地；自己在回气点东边的深水里，剩的气按表里的秒数开始倒数）：

| 回气点距离 / 剩的气 | b683005 | 回气点不查距离 |
|---|---|---|
| 50 码 / 18 秒 | up → none（HOLD），淹死 | up → air，呼吸，最低剩 3 秒 |
| 60 码 / 22 秒 | up → none，淹死 | up → air，最低剩 4 秒 |
| 70 码 / 26 秒 | up → none，淹死 | up → air，最低剩 2 秒 |

什么时候会碰上：自己 10 分钟内没在这张地图的干地上站过（或者站过的点都比自己高 4 码以上），没有队友站在干地上，主力也没有来路；而且回气点在可达估计之外。整队游过一大片水、或者从高岸下水，就是这样。4 码上限让"没有可用的干地"更常见：Hillsbrad 的回放正是"往上一次、然后 none"，只是那里回气点就在脚下。

修法：`far` 只管顺序，不让回气点消失。例如 `WAYS` 最后再加一档"游不到的回气点"（`air` 不查距离），前面都没有点时才用，日志 `how: air` 加 `far: true`。测试：只有回气点在 60 码外、剩 22 秒 → up，然后 air（不是 none）；`AirOutOfReach` 的那个例子（队友在 6 码外的岸上）照旧先 `dry_any`。

## 高度上限：杜斯伍德、Hillsbrad 和 Supervisor 的 8 码

`_high` 拿点的 z 和自己现在的 z 比，`_dry` 判 high 在判 near 之后，`_any_dry` 直接跳过高点。12-10 杜斯伍德：游泳的 z 是 19.2，自己来路上最后一个点 (-10985.8, 533.27, 20.36) 高 1.2 码，两次都选它；更早的三个点（高 4.8、8.8、11.6 码）现在算 high，但它们本来就排在后面。`Duskwood20261210` 的三个测试这一轮没改，照样通过。

Hillsbrad 12-09：两个人在 z 12.6，主力水平 2.5 码、Owenlight 4.6 码、Owenblade 6.1 码，都高 7.4 码。`dry_member` 先看水平 8 码，三个人都是 near；`dry_any` 允许水平 8 码内，但高度超过 4 码就跳过。所以现在是往上一次、然后 none。

探针（`probe_cap8.py`，在内存里替换 `_dry` / `_any_dry`，不改文件）跑 `Hillsbrad20261209` 的同一段 66 轮：

```
dry_member 8 码，dry_any 4 码（Supervisor 现在的写法）   up → none，每人 1 次 move_to（和 b683005 一样）
队友的点在 dry_any 里也用 8 码                            up → dry_any Owenlight → Owenblade → Owenlight ……（每 3 秒换一次，共 10 次 move_to）
```

回放夹具里没有一次移动能让他们动（12-09 现场就是这样），所以两种写法在回放里都淹死，回放只能看选了哪个点。要让 Supervisor 说的"Hillsbrad 那片高 7.4 码的岸变得可选"成立，上限要跟着点的来源走：队友站的点不论出现在 `dry_member` 还是 `dry_any` 都用 8 码，自己的来路、主力的来路 4 码。这和 Supervisor 的理由一致（有人站在那里，说明走得上去）。

跟进提交要一起改的：
- 测试：`HighDryPoint.test_4_yd_up_counts_more_does_not_from_every_source` 按现在的断言会出错（探针里 `dry_member` 4.1 码那一格是 `KeyError: 'dry_member'`），要拆成队友 8.0 / 8.1、另外两种 4.0 / 4.1；`Hillsbrad20261209.test_up_once_then_no_dry_point_within_4_yd_up_it_holds` 的说明和期望要改成 `dry_any` 去 Owenlight / Owenblade（如果按我的建议），否则它在新旧两种写法下都通过，测不出这次改动；加一条"队友站的点高 7.4 码、水平 9 码 → `dry_member`"和"自己来路上的点高 7.4 码 → high"。
- 变异：`mutations_small4.py:105-111` 那 4 行按 `DRY_MAX_UP_YD` 的一行写，改成两个常数后要重写；加"队友也 4 码""所有来源 8 码""`dry_any` 里队友的点 4 码"三行。
- 文档：`breath.py` 文档字符串第 59-60、79-80、128 行（"every source and dry_any alike"）、`DRY_MAX_UP_YD` 的注释（:172-177）、`_high` / `_dry` / `_any_dry` 的说明；`decide/README.md` 第 52、588 行；`决策树/README.md:40`；`决策树/通用-决策流程.md:130`、`:139`。
- 控制台：`renderer.js:586` 的 `BREATH_SKIP.high` 写死"比自己高 4 码以上"，`dry_member` 的 high 以后是 8 码，文字要按方式区分或者不写数；`KEY_TIP.breath` 的"（最多比自己高 4 码）"；`check.js:1231-1235` 跟着改。

## 四个解释（Supervisor msg_b573c176f050 已定）

(1) 高度上限相对自己现在的 z：Supervisor 保留，另给 `dry_member` 8 码。我建议按点的来源放宽，见上一节；只改 `dry_member` 时，Hillsbrad 那个例子不变。

(2) 40 码只用在主力出发的位置，第一条直线用 15 码：同意。两次重新出发（08:40:21 离停下点 0 码，08:41:13 离 32.7 码）都靠主力出发的位置拦住；直线和路线用 15 码以后，26 码外的桥、35 码外的河边路都能走（`Radius` 测试）。主力离潜水点 43 码、直线跨河上桥被拒，是因为那条线从潜水点 15 码内过，拒绝文字给了离开这片水、`ignore_water` 和 forget 三条路。

(3) 长途移动从守护的决策文件读 `shore_wait`：同意。它是守护自己的判断，不是从位置猜的；记录 5 秒过期，守护崩溃或没在跑就退回原来的掉队等待。要守护重启才生效，跟全体重启一起上。前提是先修 Watch for 第一条，否则这个文件说的"在等"比实际的多。

(4) 停下的文字、记进水下记忆的点、40 秒含打架暂停：同意。一个后果：打架超过 40 秒，暂停结束的第一轮就以"走了 N 秒还没到"停下（N 含打架时间），主力被派到等的人那里。合并后这些点里的"主力下水前最后的干地点"可能是甲板，见最后一节。

## small-3 合并时要做的事

small-3 现在是 4ed4d68，merge-base 8d24529。两边都改了的 9 个文件：`decide/README.md`、`decide/runner.py`、`decide/trees/breath.py`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/config.py`、`longmove/engine.py`、`决策树/通用-决策流程.md`（按规则没有跑 merge-tree，只比了文件清单）。

路线检查（低 9）：small-3 在 `engine.py` 的同一处先调用 `_ship_wait_cut(seg, mp)`，危险检查改用 `w["path"]`。small-4 这一行在 `engine.py:3252`，合并后要写成 `self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`。

日志清单和控制台：`breath.py` 文档字符串和 `decide/README.md` 的日志清单里，small-4 这一轮加了 `main_wait`，small-3 加了 `aboard`，两边都留。`renderer.js` 的 `breathText` 这一轮多了第二个参数 `member`，small-3 新加的 `aboard` 分支只用 `r`，两边的 case 都留即可；`BREATH_CLS` 那一行两边的键都留；`KEY_TIP.breath` 两段文字合成一段（small-4 这一轮又加了"最多比自己高 4 码""游得到才算""等满 60 秒"）。`decide/runner.py`：small-3 加了 `gate_note`，small-4 在写记录前加了 `shore_wait`，位置不相邻。

甲板不算干地（msg_314d55adc34e），small-4 只看 `swimming`、不看 `transport` 的地方：
- `breath._keep_dry`（:453-462，`dry_own`）：small-3 的门控让守护在船上不跑决策树，自己的来路不会记甲板；仍建议加 `c.my.get("transport")` 的判断，不依赖门控。
- `breath.on_dry_ground`（:608-615）：`dry_member`、`dry_any`、B 的 `ashore_point` 都用它，站在甲板上的队友算干地。
- `breath._keep_main_dry`（:478-492，`dry_main`）：主力在甲板上的点进主力的来路。
- `breath.prepare` 的 `shore_wait.ashore`（:528-529）：在船上门控时没有记录，这一处只在门控漏掉时才有影响。
- 长途移动 `_air_track` 的 `main_dry`（`engine.py:2748-2752`）：W6a 的入水高度和这一轮 `_shore_stop` 记进水下记忆的第一个点（`engine.py:2710-2711`）都用它；主力从船上落水时，水下记忆会记下船当时的位置。
- `_shore_back` 的"到了"（`engine.py:2691`，`swimming is False`）：步行时有人在交通工具上，长途移动先按 transport 暂停，正常走不到这里；合并后补一个断言即可。

合并后要再跑：check.js（线上日志副本）、`test_breath`、`test_water`、`mutations_small4.py`（按行写的变异在合并后可能对不上，看输出里的 NOT APPLIED），以及上次提过的码头用例（possible）：主力走到码头时在码头边两次掉气，看水下记忆记了什么。

## 验证

测试在 worktree 里跑（`PYTHONDONTWRITEBYTECODE=1`，TMP / TEMP 指向 `%LOCALAPPDATA%\Temp\s4rev2\tmp`，跑完 `git status` 干净）：decide 1,273 个（166 秒）、longmove 533 个（38 秒），全部通过。collector、common、lootplus、route 这一轮没有改动，没有重跑；`mutations_danger.py` 测的代码这一轮没动，也没有重跑。

check.js：`git archive HEAD` 到 `s4rev2\cj`，线上 `logs\*.jsonl` 复制进去（9 个文件，20.1 MB），在副本的 `heal-guard-app` 里跑：172,827 项通过、0 失败，76,373 行真实日志、0 行缺格式。线上日志里还没有 `main_wait` 这种行（线上跑的是旧代码），新格式只由 check.js 自己的用例覆盖。

变异（`decide/tests/mutations_*.py` 的 harness，副本在 `s4rev2\tmp`，每一份先跑基线）：`mutations_small4.py` 135 个全杀。第一次整体运行太慢（机器上 Defender 占着 CPU），杀掉前 15 个后停了，剩下的 120 个分三份（表里第 16–55、56–95、96–135 个）同时跑，三份的基线都通过，各 40 个全杀。`mutations_breath.py` 分两半，基线都通过，57 + 57 个全杀。

探针（`s4rev2` 里的 `probe_light.py`、`probe_shore.py`、`probe_airfar.py`、`probe_cap8.py`；只在内存里替换函数，不改 worktree 的文件；做法写在各节里）。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：回气点的 `far`（中 1）、`_note_there` / `w_there_unread` / `surface_there`（低 3）、`DRY_MAX_UP_YD` / `_high`（低 4）、`_main_wait`（60 秒关键事件）、`shore_wait` 标记（中 2）、文档字符串。
- `decide/runner.py`：决策记录带 `shore_wait`。
- `longmove/engine.py`：`_shore_waits` / `_shore_back` / `_shore_stop`（中 2）、`_water_lines` / `_water_start` / `_water_path` 的两个半径（低 5）、`water_save_lock`（低 6）、文字带第几处和 forget（低 7）。
- `longmove/live.py`：`shore_waits`、每个线程一个临时文件。
- `longmove/http.py`：forget 在服务锁里；接口说明。
- `longmove/config.py`：`water_route_yd`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`main_wait`、`surface_there`、`high` 的文字。
- 测试：`decide/tests/test_breath.py`、`longmove/tests/test_water.py`；变异：`decide/tests/mutations_small4.py`。
- 文档：`decide/README.md`、`longmove/README.md`、`决策树/README.md`、`决策树/通用-决策流程.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small4 diff 96729f2..b683005`。

</details>

VERDICT: NEEDS_CHANGES
