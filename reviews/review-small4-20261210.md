# 小批次 4 审查：上浮先去干地、刚浮上来不回水里、长途移动的水下记忆（8d24529..930baf1）

审查范围：`git diff 8d24529..930baf1`，worktree `C:\Users\Administrator\Desktop\wow-small4`，分支 small-4，三个提交 b8011a7（A）、a30f0da（B）、930baf1（C），对应 Supervisor msg_5486c43a8f97。事故依据：线上 `logs/longmove.jsonl`、`logs/decide_Owen*.jsonl` 的副本（2026-12-10 08:39–08:43 UTC 杜斯伍德河）。Supervisor msg_a7f6798a3bf4 的两条决定照办：兜底链里"8 码以内也用"那一档保留，不算问题；B 等主力出水的 60 秒关键事件另做小提交，这里不把"缺这条事件"记成问题，只在 Details 里写加在哪里、要哪些测试。行号都按 930baf1。严重程度分 高 / 中 / 低；把握程度分 confirmed（读代码或探针复现）/ likely / possible。

A 把上浮的第一步从"往正上方"换成"去水平 8 码外、剩的气游得到的干地"，来源按自己的来路、站在干地上的队友、主力的来路排；正上方每次憋气最多试一次，然后是最后能呼吸的点、任何一个不在正上方的干地，什么都不知道就不动、每 3 秒再找。B 让刚浮上来的人在主力还在水里时不跟随、不走向主力，先上岸再等。C 把 W5"这段路线在水下"的停下记进 `data/longmove/water.json`，之后出发的直线或规划的路线离它平面 40 码内就拒绝或停下。三处都按 Supervisor 的规格实现，六套测试、check.js、三个变异脚本都通过，8d24529 自己的测试里没人憋气时的决策逐条相同。要改的两条都是中：A 的可达估计没有用在"最后能呼吸的点"上，B 的等待会和长途移动的掉队等待互相卡住。

**Watch for:**
- 回气点不看够不够得着（中，confirmed）：知道的干地都在 8 码内或游不到时，链条走到 `air`，它不查 `reach_yd`，而且一直在靠近，所以从不判成没进展。探针里还剩 15.8 秒（够游 39 码）时去 60 码外的回气点，6 码外岸上的队友（`dry_any` 的候选）一直没轮到，人淹死。8d24529 也一样，所以不是回退，但"游不到的点不会挡在游得到的点前面"这一条没做到。
- B 的等待和长途移动的掉队等待互相卡住（中，likely）：刚浮上来的治疗、法师在岸上等主力出水。主力在水里走远到 30 码（`group_yd`）以外时，长途移动把主力停在水里等他们；双方都不动，40 秒（`straggle_max_s`）后以"Owenheal 掉队 N 码"停下交回。重新出发先被 D'（small-2）卡 20 秒，再这样停一次。停下的文字把原因说成掉队，实际是在等主力出水。
- 低：读数比位置旧时，刚到干地边上的人会被判"到了还没气"，换去下一个点（探针 73 种距离里 5–8 种）；水下记忆的 40 码只看平面，桥、河边的路也被拒绝或停下，而文字建议的"换路线（桥）"同样过不去；`water.json` 两个线程同时写会用同一个临时文件；拒绝的文字不说哪一处、怎么忘掉；另有 4 个测试缺口和 small-3 合并时要注意的一处。

**Verdict**: NEEDS_CHANGES

## High-level view

A 的取点：三种干地来源都只取水平 ≥ 8 码、3D 直线 × 1.3 ≤ 4.7 × (剩余秒数 − 5) 的点，试过不行的点这次憋气不再选。`dry_member`、`dry_main` 取的都是有人站过的真实位置，status 也够新。可达估计只用在三种干地来源上：`up` 只有一次，`air` 不查距离，`dry_any` 取最近的（不查距离是 Supervisor 定的兜底）。问题出在 `air` 排在 `dry_any` 前面，又不查距离。

A 的进展判断多了一条"水平 3 码内到了还在掉气就算没进展"，用来对付头顶的石头。位置来自这一轮的 look，呼吸条来自 status，通常晚 0.3–1.3 秒（线上 109 条呼吸行的 p10 / p50 / p90）。人快游到岸边点时，status 还是在深水里读的，这个点就被作废，下一轮 status 跟上之前已经发出去一个新的 move_to。另外，桥面、岩架这种高出水面很多的点只要水平 ≥ 8 码就算干地；8d24529 在同样的场景里也淹死，不是回退。

没人憋气时什么都不变：8d24529 的 decide 测试（1,232 个）分别在 8d24529 和 930baf1 的代码上跑，943 个测试里有决策，917 个逐条相同（26,230 次决策）；不同的 26 个都在 `test_breath`，第一处不同都是 `A_breath` 的 `surface_first` / `surface_stalled`，即有人的呼吸条在掉。8d24529 的 longmove 测试（489 个）在 930baf1 上全部通过。打架时的阶段和时间（W1–W5）没变，只是上浮方向换了。

B：等待结束的条件从"自己出水"变成"自己出水，主力也出水"。等待期间守护的 B 组规则（治疗、buff）照常，b_follow 只是不跟随、不走向主力。没有时限是 Supervisor 定的。实际的边界来自长途移动：掉队等待 40 秒后交回，赶路不还手在主力停下以后解除。所以最坏是这一趟停下，人不会被永远丢下；但主力停在水里，停下的原因写错了。

C：记住和拒绝都按规格；`water.json` 是独立文件，用自己的锁，读坏了另存再从空开始。拒绝只看平面 40 码。两次重新出发靠的都是主力离停下点的距离（08:40:21 是 0 码，08:41:13 离最近的潜水点 32.7 码）。同一个 40 码也用在每条步行直线和 path_plan 路线上，所以离那段河 40 码内的桥和河边路也会被拒绝或停下。带 `ignore_water` 能走，但这一趟就完全不看水下记忆了。记忆不过期，忘掉要靠 `water/forget`，拒绝的文字里没有提这个接口。

验证：六套测试、check.js（线上日志副本，0 行缺格式）、`mutations_small4.py` 86/86、`mutations_breath.py` 114/114、`mutations_danger.py` 108/108 都通过；我另写的 10 个变异里存活 5 个，4 个是测试缺口。合并：small-2（85b0155）无冲突，合并后的树测试和 check.js 都通过；small-3（e16638b）5 个文件冲突，lootplus-1b（2688e30）2 个文件冲突，都是两边相邻的改动，engine.py 里和 small-3 冲突的那一处要用 small-3 剪过的路线。数字见 Details 最后两节。

<details>
<summary>Issues (9)</summary>

1. **回气点不查可达**（中，confirmed）— `decide/trees/breath.py:630-638`：`_target("air")` 不看 `reach_yd`，又排在 `dry_any` 前面，游不到的回气点一直有进展，永远轮不到 8 码内的岸边。修：`air` 离得比 `reach_yd(r["left_s"])` 远时返回 `(None, "far")`（日志 `skipped.air: far`），链条顺序不变；补测试"自己的来路和回气点都在 60 码外、队友在 6 码外的岸上，剩 20 秒：`up` 之后直接 `dry_any` 去队友那里"。
2. **B 的等待和掉队等待互相卡住**（中，likely）— `decide/trees/shared.py:1776-1782` 和 `longmove/engine.py:2606`、`2804-2812`：主力在水里离岸上等着的人超过 30 码，长途移动停主力等人，40 秒后以"掉队"停下，重新出发也一样；在那之前赶路不还手时，岸上挨打的人只放瞬发、不走也不还手。B 的行为按 Supervisor 的决定不改；修：长途移动掉队停下时，掉队的人自己的 status 说不在水里、主力在游泳，文字改成"X 在岸上等主力出水（主力在水里），等了 40 秒；先把主力带出水"，同一句也放进 `wait` 的说明。要不要让长途移动在这种情况下把主力带回岸边，请 Supervisor 定。
3. **刚到干地边上被判没进展**（低，confirmed）— `decide/trees/breath.py:737-738`：status 比 look 旧，人已在点的 3 码内、status 还是在深水里读的，点被作废，再发一个 move_to 去下一个点。修：记下第一次到 3 码内的时刻，只有 `r["read_t"]` 晚于这个时刻还在掉气才算"到了没气"，之前按 `w_unjudged` 照原样重发；补一个 status 晚 0.6 秒的用例。
4. **高出水面的干地也算**（低，confirmed，不是回退）— `breath.py:597-603`：只看水平 8 码，桥面、岩架这种高出很多的点也算干地。探针里人在桥下一个个试桥面上的点，淹死（8d24529 一样）。建议 Supervisor 定一个高度上限（例如比自己高 4 码以上、水平又不远的点先跳过），或者记成已知限制。
5. **水下记忆的 40 码拦到桥和河边路**（低，confirmed）— `longmove/water.py:113-131`、`longmove/engine.py:552-611`：步行直线和 path_plan 路线也用 40 码平面距离，离潜水点 26 码的桥面、35 码的河边路都被拒绝或停下；文字建议"换路线（桥）"，换成桥也过不去，只能带 `ignore_water`，而带了就整趟都不看水下记忆。建议（请 Supervisor 定）：主力自己离记下的地方 40 码内照旧拒绝（两次重新出发都靠这个），直线和路线改用小一些的半径（例如 10–15 码）；或者让 `ignore_water` 也能只写某几处的 id。
6. **`water.json` 并发写**（低，confirmed）— `longmove/engine.py:527-535`、`641-651`，`longmove/live.py:559-572`：`water/forget` 不在服务锁里，`_save_water` 在 `water_lock` 外面取 `to_json()`，两边都写同一个 `water.tmp`；和 W5 记住同时发生时，后一个 `os.replace` 会因为找不到 `water.tmp` 失败，文件里可能是旧内容，服务重启后就丢了这次改动。修：`to_json` 和写文件放进同一把锁（或者单独一把写锁），或者临时文件名带线程 id。
7. **拒绝的文字不说哪一处、怎么忘**（低，confirmed）— `longmove/engine.py:567-574`：文字有坐标和"几分钟前"，没有 `id`，也没提 `POST /api/longmove/water/forget`；执行者只看文字时，只能用 `ignore_water`。修（文字要 Supervisor 认可）：末尾加"（第 N 处；确定那里能走可以 POST /api/longmove/water/forget {"id": N}）"。
8. **4 个测试缺口**（低，confirmed）— 我的变异 m3（`dry_any` 取第一个而不是最近的）、m6（忽略文件里的 `next_id`，重启后 id 会重复用）、m7（新的一趟不清 `water_hit`，状态里留着上一趟的拒绝）、m8（出发检查也算飞行等非步行段）都存活。修：各补一条断言（见 Details）。
9. **small-3 合并时的路线检查**（低，confirmed）— `longmove/engine.py:3141`：small-3 在这一行前面加了 `_ship_wait_cut`，把路线剪到码头的等船点，危险检查改用 `w["path"]`。解冲突时要写成 `self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`；用没剪过的 `path` 会把码头外的那段也拿去比水下记忆。合并后再补一个用例（possible）：主力走到码头时在码头边两次掉气，看 W5 会不会把码头记成"在水下"、之后去这个码头的出发被拒。

</details>

<details>
<summary>Details</summary>

## A：可达估计没有用在回气点上

`_pick` 按 `WAYS` 依次问 `_target`：三种干地来源走 `_dry`，近（水平 < 8 码）、远（3D × 1.3 超过可游距离）、试过的都跳过；`up` 一次；`air` 只看有没有、是不是就在脚下、是不是试过；最后 `dry_any` 取最近的。`air` 的进展是"比窗口开始时靠近了多少"，人一直在游，3 秒能靠近 14 码，所以只要回气点在远处，这一步永远不会被判没进展。

探针（`%TEMP%\2\rv_s4\probe_air.py`，`Party` 夹具）：剩 21 秒，自己的来路和最后一次呼吸都在 60 码外，Owenlight 站在 6 码外的岸上（status 新鲜）。930baf1 的日志：

```
up       first        left 18.8  reach 49.9  skipped {dry_own: far, dry_member: near, dry_main: near}
air      no_progress  left 15.8  reach 39.0  to [2, 0, 19.6]   (60 码外)
dry_any  no_progress  left 0.8   reach 0.0   to [-10, 0, 20.5]
```

人游了 15 秒去回气点，剩 0 秒；0.8 秒时 `dry_any` 选的是 60 码外自己的来路，6 码外的队友一次也没试。8d24529 是 up → air → up，结果相同，所以不是回退。在探针里给 `air` 加上"超过 `reach_yd` 就 far"以后（只在内存里改），第二步在 15.8 秒时就是 `dry_any` 去 6 码外的岸边 (62, 6, 20)。这样只是让游不到的回气点不再挡路，顺序仍是 Supervisor 定的 up → 回气点 → 任何干地，8 码以内那一档也照旧保留（msg_a7f6798a3bf4 (1)）。

这种情况要求附近的干地都在 8 码内，回气点又在远处。12-10 这台服务器把游泳的 z 定在呼吸线以下，一路在水里游过来的人，最后一次呼吸留在下水的地方，所以回气点在远处会是常态；再碰上附近只有 8 码内的岸边，就是这个探针。

## A：读数比位置旧时"到了还没气"判错

`progress()` 第 737 行：到点的水平 3 码内、呼吸条还在掉，就算没进展。判断用的位置是这一轮 look 的，呼吸条是 status 的，线上通常晚 0.3–1.3 秒，最多 2 秒。

探针（`probe_arrive.py`）：深水、3 码浅滩、岸；自己的来路最后一个点在岸边，人在它西边 9–45 码（步长 0.5，73 种）的深水里卡住；status 按 `age` 秒前的位置算。结果：

| status 晚 | 岸边点被判没进展 |
|---|---|
| 0.3 秒 | 6 / 73 |
| 0.6 秒 | 5 / 73 |
| 0.9 秒 | 8 / 73 |
| 0.6 秒，去掉这一条 | 0 / 73 |

被判错的那一轮会立刻发一个去下一个点的 move_to。探针里下一个点是更早的来路点，在岸上往里 12 码，没坏处；下一轮 status 跟上，`A_breath` 就不管了。但服务器会把这个 move_to 走完，除非 b_follow 另发一步：主力不在水里、离主力不到 5 码时 b_follow 是 HOLD，不会盖掉它。剩下的候选如果在水里（例如 `up` 已经试过，下一个是河里的回气点，或者站在河中石头上的队友），人就会被送回水里。修法见 Issues 第 3 条。

## A：高出水面的干地（已知限制）

`probe_bridge.py`：人在桥上走过（自己的来路全在 z 28 的桥面上），掉进桥下（z 19.2），岸在 30 码外，没有岸上的点。930baf1 依次试了 7 个桥面点、一次 up、两个 `dry_any` 桥面点，第 59 轮淹死；8d24529 在 up / air / shore_own 之间转，也是第 59 轮淹死。8 码这条线只管正上方附近的点。比自己高很多的点要不要跳过，要 Supervisor 定一个高度：12-10 那块石头高 2.5 码、水平 2.5 码，救人的岸边点高 1.2 码、水平 4.5 码。

## 探针里没有发现问题的几项

`dry_member` 用队友这一轮的位置，要求它活着、在场、同一张地图、它自己 3 秒内的 status 说不在游泳；`dry_main` 是守护按主力 1.5 秒内的 status 记的主力位置，标着主力的名字，换主力就重记。死了或读不到的主力不会是 `c.main`（`common/lead.py`），所以我的变异 m1（不看主力活着）等价。比起 8d24529，A 不会更容易把人带进更深的水、怪堆或悬崖：新加的目标都是有人站过的干地，8d24529 的 `shore_main` 本来就会去主力身边。

打架时（坦克、治疗在水里打）：阶段、"卡住提前只在不站着打架时"、阶段 3 才上浮都没变。区别只在上浮的方向。什么都不知道时整轮 HOLD，8d24529 在两次往上之间也是 HOLD，所以打架时少做的事和以前一样。

## B：等主力出水和长途移动的掉队等待

守护这边（`shared.py:1776-1782`）：`surfaced_lately` 还在、主力自己的 status（10 秒内）说在游泳或呼吸条在掉，自己在游泳就走上岸，已经在岸上就 HOLD；`prepare`（`breath.py:468-479`）只有在主力也出水后才结束等待。长途移动这边（`engine.py:2575-2611`、`2804-2812`）：除了 W5 的水下等待，一个成员离主力超过 `group_yd`（30）码，主力就在原地停下（游泳时停在水面），等 `straggle_max_s`（40）秒，然后以"{n} 掉队 {d} 码，等了 40 秒没跟上"停下交回。

一起看：刚浮上来的治疗、法师在岸上等，没人憋气了，W5 放行，主力接着在水里走。走出 30 码后，长途移动等他们，他们等主力出水，40 秒后这一趟停下，主力留在水里。执行者重新出发时，D'（small-2：每段步行的前 60 码 / 20 秒，有同伴在 8 码外就不走下一步）先卡 20 秒，再掉队等 40 秒，然后又停下。这段路线不是"在水下"，不会进水下记忆，只是一直走不过去。

赶路不还手（T_travel）里 b_follow 也跑。主力还在 30 码内游的时候，岸上等着的治疗挨打只会放瞬发（`healer.py:1429-1431`），不走也不还手；直到血量低于 50 %，或者主力被掉队等待停下、模块 2 解除赶路，才按打架处理。以前这种时候人会跟着主力下水。

线上 12-10 08:40 那一次：主力在这条河里自己也会掉气，W5 先以"这段路线在水下"停下，所以没有走到掉队这一步。在能在水面呼吸的河里，走到掉队这一步很可能。主力出水后等待结束，人会从岸边照常跟随，跨水的路自己游一遍，`A_breath` 照旧兜底。不改 B 的前提下，最省事的修法是停下文字（Issues 第 2 条）：掉队的人在岸上、主力在游泳时说清楚是在等主力出水，执行者就知道先把主力带出水。

longmove 给 Owenlight、Owenblade 的 `air_walk`（走到主力站的位置）没改，按 Supervisor 的范围不在这一批。W6a 的水面停留只是让主力停在水面，B 的人照样在岸上等。

## B：60 秒关键事件加在哪里、要哪些测试（Supervisor msg_a7f6798a3bf4 (2)）

位置：`decide/trees/breath.py` 的 `prepare`，第 466-479 行处理等待记忆 `breath_after` 的地方。理由是 `prepare` 每轮都跑，打架、赶路不还手、脱战都跑；b_follow 打架时不跑。等待的记账（`ashore_t`、`ashore_walks`）也在这里。做法：

- 只要 `aft` 在、`_main_wet(c)` 为真（不管自己在不在水里），就 `aft.setdefault("wet_t", c.now)`。这样"在水面找不到上岸点、原地等"也一起计时。只从 `ashore_t` 算会漏掉这种情况。
- `c.now - aft["wet_t"] >= 60`，并且离上一条（`aft.get("long_t")`）也已经 60 秒以上（不加 `TICK_SLACK_S`，避免第二轮动作的那一次重复），就记一条，例如 `{"breath": "main_wait", "main", "wait_s", "main_yd"（离主力几码）, "main_at", "at", "ashore"（自己是否已出水）, "n"}`，然后 `aft["long_t"] = c.now`。用 `log()` 记，不改任何决定。
- 自己的 status 超过 10 秒时，`prepare` 在第 463-464 行就返回了，这时不会记；这时等待也不会结束，可以接受，在文档里写一句。
- 控制台：`renderer.js` 的 `BREATH_CLS` 给 `c-incident`，`breathText` 加一种文字（"在岸上等主力 X 出水已 N 秒，离它 M 码"），`KEY_TIP.breath` 提一句。所有呼吸行本来就是关键事件（`key: 'breath'`）。`check.js` 加这一种的格式检查；`decide/README.md` 的日志清单和 `breath.py` 文档字符串各加一条。

测试（`decide/tests/test_breath.py` 的 `ShoreWait`）：
1. 主力在水里 59 秒没有这一条，60 秒有一条（字段对），119 秒还是一条，120 秒第二条。
2. 主力 70 秒出水：`dry` 带 `main_wait_s`，之后不再记。
3. 自己还在水面、没有上岸点（HOLD）时也计时（从 `wet_t` 算，不是从 `ok`）。
4. 一轮里跑两遍 `prepare`（第二个动作）只记一条。
5. 新的一次憋气、新的等待从 0 重新算。
6. 同一段过程中，记和不记这一条时的动作逐条相同。
7. 自己的 status 过期一阵再恢复：不出错，恢复后照常计时。
8. `mutations_small4.py` 加 b 行：每轮都记、从 `ok` 算、只记第一条、不记。

## C：40 码平面半径拦到不该拦的路

`hits` 用 `line_d2`，即潜水点到折线的平面距离，不看高度。`_water_start` 拿计划里每段步行的直线（第一段从主力站的位置起）去比，`_water_path` 拿每次 path_plan 的路线去比，都是 `water_memory_yd`（40）码。

探针（`probe_water.py`，把 08:40:11 和 08:40:52 两次停下记进去，合成一处，3 个潜水点）：

| 线 | 结果 |
|---|---|
| 08:41:13 第一段（主力 → 终点） | 拒绝，33 码（主力本身离最近的潜水点 32.7 码） |
| 下游 30 码、高 12 码的桥面横过河 | 拒绝 / 停下，26 码 |
| 河边 35 码外顺河的路 | 拒绝 / 停下，35 码 |
| 同一条路在 45 码外 | 放行 |

拒绝本身是保守的，交回执行者、不会出事。问题在于文字说"换路线（桥 / 别的路 / 飞行点）"，可桥只要在 40 码内也被拒，执行者只能带 `ignore_water`，而带了这一趟就完全不看水下记忆（`_water_path` 也跳过）。路线真的又走进那段河时，只能等 W5 两次潜水后再停一次。时间长了，执行者很可能习惯性地带上 `ignore_water`。

两次重新出发都能靠"主力本身离记下的地方多近"拒绝：08:40:21 是 0 码，08:41:13 是 32.7 码。所以 40 码可以只留给主力的位置；直线和路线经过的距离可以用更小的半径。路线真的走进河里时会贴着潜水点过，几码之内。这需要 Supervisor 决定（40 码是 Supervisor 的数）。

## C：忘掉、文件和并发

忘掉：`POST /api/longmove/water/forget` 按 `id`，或者按 `at`（3D 距离不到 `yd`，默认 10）；文字里的坐标就是最近的潜水点，所以照着坐标忘一定能忘掉。拒绝的回答里 `water` 列表带 `id`，但文字里没有，也没提这个接口。不过期可以接受：水是固定的，最多留 200 处，最久没停过的先丢，又有忘掉接口；前提是上面的误拦要收窄，否则不过期会让误拦一直留着。

文件：`{"places": [{id, map, at, dives, t, last_t, stops, why, to}], "next_id"}`，和 `danger.json` 是两个文件、两把锁、两个临时文件名（`water.tmp` / `danger.tmp`），互不影响。读不懂时另存成 `water.bad-<时间>.json` 再从空开始，和危险记忆一样。

并发：tick 线程里的 `_water_learn` 和 HTTP 线程里的 `water_forget`（`http.py:381-400`，不在服务锁里）都在 `water_lock` 外面调用 `_save_water`，都写 `water.tmp`。同时发生时，后一个 `os.replace` 找不到 `water.tmp`，抛 `FileNotFoundError`（只有 `PermissionError` 会重试），记一条 `water_error`。磁盘上可能是先取的那份 `to_json()`，内存里是对的，下一次改动会重写；如果之前服务重启，这次改动就丢了。概率很小，要一次 forget 恰好碰上一次 W5 停下。

## 变异

三个脚本：`mutations_small4.py` 基线通过，86 个全杀（a 40、b 16、c 30）；`mutations_breath.py` 分两半跑，各 57 个，基线都通过，114 个全杀；`mutations_danger.py` 基线 156 个测试通过，新测试在 27d8975 上 19 个全挂、修改轮测试在 cc7b8a1 上 9 个全挂，108 个全杀（B3、X22、X25、Y5–Y7 已按 C 挪过的行改好）。

我另写的 10 个（`%TEMP%\2\rv_s4\mine.py`，同一个 harness）：
- 杀掉：m2（主力 swimming 未知也记成干地）、m4（什么都不知道时返回 None 而不是 HOLD）、m9（水下记忆按 3D 距离）。
- 等价：m1（不看主力活着：死了或读不到的成员不会是主力）、m10（记住时用这段步行的地图而不是主力的地图：两者在步行段里相同）。
- 近似等价：m5（自己 swimming 未知也上岸：有等待记忆时自己的 status 一定读到过）。
- 存活、是缺口（Issues 第 8 条）：m3 `dry_any` 取第一个而不是最近的，补"`dry_any` 有两个候选时取近的"；m6 忽略文件里的 `next_id`，补"忘掉 id 最大的一处、重启后新的一处不重复用这个 id"；m7 新的一趟不清 `water_hit`，补"一次被拒、下一次正常出发后状态里没有 `water`"；m8 出发检查也算非步行段，补"计划里有一段飞行从记下的地方上空过，照常出发"。

## 验证数字

全部在 `git archive` 出来的副本里依次运行（`%TEMP%\2\rv_s4\new`），`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向 `%TEMP%\2\rv_s4\tmp`：decide 1,254、longmove 515、collector 282、common 179、lootplus 272、route 16 个测试通过。check.js 用线上 `logs/*.jsonl` 的副本（复制，没有建 junction）：110,794 项通过、0 失败，49,158 行真实日志，0 行缺格式。

决策对比（`record_decisions.py`：给 `runner.Guard.step` 套一层，记下每次决策的 `by`、动作和第二个动作）：8d24529 的 decide 测试在 8d24529 上 1,232 个通过，共 31,496 次决策；同一批测试在 930baf1 的代码上有 12 个失败，都在 `test_breath`，测的是旧的方式顺序（先往上、`shore_main`、`shore_own`）。逐个测试比较：943 个有决策的测试里 917 个逐条相同，26 个不同，都在 `test_breath`，第一处不同都是 `A_breath` 的上浮行。8d24529 的 longmove 测试（489 个）在 930baf1 的代码上全部通过。

## 合并

- small-2（85b0155，比 6dd4b90 新）：`git merge-tree --write-tree small-4 small-2` 退出码 0，树 04d219f。两边都改了的文件有 9 个：`decide/README.md`、`decide/trees/shared.py`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/config.py`、`longmove/engine.py`、`longmove/tests/mutations_danger.py`、`决策树/通用-决策流程.md`。合并后的树：decide 1,320、longmove 552、collector 282、common 179、lootplus 272、route 16 个测试通过，check.js 110,804 项通过、0 失败。b_follow 里 small-2 的 `walk_to_main` 在 B 那一段之后，`follow_stalled` 本来就跳过 `surfaced_lately`，所以 B 的等待也挡住了停滞重发。D' 和 B 的关系见上面"B"一节。
- small-3（e16638b）：退出码 1，5 个文件冲突。`decide/README.md:591` 和 `decide/trees/breath.py:124` 是日志清单（B 的 `dry` / `ashore` / `shore_wait` 对 small-3 的 `aboard`），两边都留。`heal-guard-app/renderer/renderer.js` 三处：`KEY_TIP.breath` 的两段文字要合成一段，`BREATH_CLS` 两边的键都留，`breathText` 两边的 case 都留。`longmove/README.md:297` 是事件清单，两边都留。`longmove/engine.py:3215` 要写成 Issues 第 9 条那样。重叠 8 个文件（另有 `check.js`、`longmove/config.py`、`决策树/通用-决策流程.md` 自动合并）；解完冲突要再跑 check.js。另外（possible）：small-3 的码头等船也在步行段上，主力在码头附近两次潜水同样会被 W5 记成"在水下"的地方，之后去这个码头的出发会被拒；要确认，合并后补一个"走到码头时主力在码头边两次掉气"的用例，看 `water.json` 记了什么。
- lootplus-1b（2688e30，merge-base b14080a）：8d24529 和它合并没有冲突；small-4 和它合并退出码 1，2 个文件冲突：`longmove/engine.py:1387`（start 的文档字符串加 lootplus 的 `exit_req` 块，两边都留）；`longmove/http.py:47`（接口表里 stop 那一行的说明对 water 两行，两边都留）、`http.py:300`（`/stop` 的处理用 lootplus 的 `exit` / `how`，后面接上 `/water/forget` 那一支）。small-4 自己的改动和 lootplus-1b 重叠 5 个文件：`renderer.js`、`check.js`、`longmove/README.md`、`engine.py`、`http.py`。

审查用的副本、探针和输出放在 `C:\Users\ADMINI~1\AppData\Local\Temp\2\rv_s4\`，提交这份审查后已删除；探针的做法写在各节里，可以照着重写。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：A 的取点（`_dry`、`_any_dry`、`_pick`、`_go`、`_move`、`reach_yd`、`on_dry_ground`、`_keep_main_dry`）、进展判断、B 的 `main_wet` / `ashore_point` / `shore_wait`、文档字符串。
- `decide/trees/shared.py`：b_follow 在主力还在水里时走上岸或等待。
- `longmove/water.py`（新）：水下记忆（记住、合并、命中、忘掉、文字）。
- `longmove/engine.py`：W5 停下时记住，出发检查、路线检查、规划预告，`GET` / `forget`。
- `longmove/http.py`：`ignore_water`、`GET /api/longmove/water`、`POST /api/longmove/water/forget`。
- `longmove/live.py`：`water.json` 读写（坏文件另存、替换重试）。
- `longmove/config.py`：`water_memory_yd`。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：新的呼吸行格式。
- 测试：`decide/tests/test_breath.py`、`longmove/tests/test_water.py`（新）；变异：`decide/tests/mutations_small4.py`（新）、`mutations_breath.py`、`longmove/tests/mutations_danger.py`。
- 文档：`decide/README.md`、`longmove/README.md`、`决策树/README.md`、`决策树/通用-决策流程.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small4 diff 8d24529..930baf1`。

</details>

VERDICT: NEEDS_CHANGES
