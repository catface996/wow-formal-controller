# 小批次 4 第二轮修改复审：只认治疗、法师的岸上等待，游不到的回气点做最后一种方式，高度上限按点的来源，米奈希尔 17:36 回放（77c5a1d..6ad6d0d）

审查范围：`git diff 77c5a1d..6ad6d0d`（80bda14、c9f5b8c、1a84788、6ad6d0d 四个提交，13 个文件），worktree `C:\Users\Administrator\Desktop\wow-small4`，分支 small-4。对照上一份审查 `reviews/review-small4-followup-20261210.md`（NEEDS_CHANGES）的中 1、中 2、低 3，Supervisor 的 msg_b573c176f050 (1) 和它在 msg_f00e1f36899d 里的细化（按来源的高度上限），msg_d6a82e1f14ae（米奈希尔 17:36 的现场），以及 msg_f00e1f36899d（这是 small-4 最后一轮；到岸落水另开 small-9）。行号都按 6ad6d0d。严重程度分 中 / 低；把握程度分 confirmed（读代码或探针复现）/ likely / possible。线上目录 `C:\Users\Administrator\Desktop\wow-formal-control` 的状态和预期一致：`git status --short` 是 11 个修改（route/ 下 9 个、`lootplus/config.json`、`common/config.json`）和 15 个未跟踪文件（5 个 `decide/skills/*.json.bak`、`r1.json`–`r10.json`）；本次没有在里面建任何文件。

上一份审查要的三条都做到了，米奈希尔的回放测试和线上 `decide_Owentank.jsonl` 逐行对得上。16 个新增或改过的测试里，13 个在 77c5a1d 上失败或出错，剩下 3 个本来就该通过（治疗、法师发布等待；治疗照旧让主力回岸；船上的四个人不算干地）。在 c9f5b8c 上，Hillsbrad 回放、`HighDryPoint` 的 3 个和米奈希尔码头那一个仍然失败；只给 `dry_member` 放 8 码的变体，Hillsbrad 回放也失败。在 6ad6d0d 上全部通过。复跑：decide 1,283 个、longmove 536 个测试全部通过，`mutations_small4.py` 150 / 150 全杀。新发现三条，都是低，都不挡合并。

**Watch for:**
- 喝水、休息的那几轮不写 `shore_wait`（低，confirmed）：等待只在 `b_follow` 的等待分支发布，而治疗喝水时 `b_follow` 在那之前就返回了（`decide/trees/shared.py:1773-1774`），法师的休息规则排在 `b_follow` 前面。探针里 Owenheal 在岸上喝水 30 轮、Owenfrost 蓝 20% 休息 30 轮，决策记录里都没有 `shore_wait`。这段时间长途移动退回掉队等待：主力停在水里，等满 `straggle_max_s`（40 秒）就以"掉队"停下，和 small-4 B 之前一样。
- 骑士、盗贼的控制台还说他们"在岸上等主力出水"（低，confirmed）：`breath.prepare` 在五棵树里都记 `shore_wait` 行和每 60 秒一次的 `main_wait` 关键事件。探针里 Owenlight 被长途移动跟着、在游泳的主力 3 码外游了 70 秒，关键事件写的是"【等主力出水】Owenlight 浮在水面……已等 60 秒：不跟随、不走向主力"。
- `air_far` 会去别的地图上的回气点（低，confirmed，c9f5b8c 引出）：最后能呼吸的点不记地图（`decide/trees/breath.py:563`）。探针里坦克在 1 号图塞拉摩最后一次呼吸，坐船到 0 号图直接落进深水，周围没人站在干地上：往上一次以后，每 3 秒向 3,954 码外的塞拉摩坐标发一次 move_to。b683005 在同样的情况下原地不动，也活不了。这是到岸落水的情形，归 small-9。
- 合并：integrate 9a2e548 里除了 small-3 还有 small-2，`shared.b_follow` 两边都改了；两边都改的文件现在是 14 个。

**Verdict**: APPROVED

## High-level view

主力回岸现在过两道关。守护这边，`breath.prepare` 只把等待记在 `flags["breath"]["shore_wait"]`（`breath.py:554-560`），由 `b_follow` 的等待分支调用 `publish_shore_wait`（`shared.py:1782`、`breath.py:401-412`）放进决策记录（`decide/runner.py:325-329`）。长途移动这边，`_shore_back` 只认 `follow_skip` 里的人（`longmove/engine.py:2683`）。上一份审查的探针（Owenlight 刚出水、离游泳的主力 31 码）现在照旧掉队等待，跟上以后到达。缺口是只有 `b_follow` 发布：排在它前面的规则做决定的那几轮，记录里没有等待。

`air_far` 是 `WAYS` 的最后一种（`breath.py:206`），和 `air` 同一个点，只是不查距离（`breath.py:753`）。在同一张地图上它不会比 b683005 差：让给它的只有 b683005 原地不动的那些情况。问题出在回气点本身可能在另一张地图上。

高度上限按点的来源走：队友现在站的点 8 码（`DRY_MEMBER_MAX_UP_YD`，`breath.py:192`），不论它出现在 `dry_member` 还是 `dry_any`；自己的来路、主力的来路 4 码（`up_cap` / `_high`，`breath.py:688-699`）。Hillsbrad 12-09 的回放现在是往上一次，然后 `dry_any` 轮流去 Owenlight、Owenblade。线上日志里找不到队友站在游泳的人上方 4–8 码的桥或崖上的例子，这种点能不能爬上去，日志说明不了。

米奈希尔的回放（`test_breath.py:2523`）得出的负面结论成立：17:37:02 该上浮时四个人都在 100 码外，他自己是主力，这张图上没有自己的干地点，回气点在正上方，small-4 的树也只会往上一次然后不动。small-4 不用再为这次事故改什么。这个测试顺带证明了合并清单里两条甲板规则已经成立。

合并 small-3 + small-4 的清单在 Details 最后一节更新了。两边都改的文件多了 small-2 等分支带来的 `shared.py`、`longmove/http.py`、`longmove/tests/mutations_danger.py`。`on_dry_ground`、`_keep_main_dry`、`_keep_dry` 的甲板规则已经由 `context.away` 和门控做到；还要做的是长途移动的 `main_air` / `main_dry`、`shore_wait.ashore`、`_shore_back` 的"到了"，以及路线检查用剪过的路线。

<details>
<summary>Issues (7)</summary>

1. **喝水、休息、加血的轮次不发布等待**（低，confirmed，不挡合并）— 按树发布，不看哪条规则做了决定：`breath.prepare` 在有 `b_follow` 的两棵树里设 `flags["shore_wait"]`，或者 `decide/runner.py` 对这两个成员写 `flags["breath"]["shore_wait"]`；补"Owenheal 在岸上喝水 30 秒、主力在水里 → 记录里一直有等待"的测试；`decide/README.md:57` 的"每一轮"跟着改。
2. **骑士、盗贼的等待文字和关键事件是假的**（低，confirmed，不挡合并）— `shore_wait` 行和 `main_wait` 关键事件（`breath.py:545`、`:415-431`）只在有 `b_follow` 的树里记，或者控制台按成员换文字；补"Owenlight 跟着游泳的主力 60 秒 → 没有 `main_wait`"的测试。
3. **`air_far` 取了别的地图上的回气点**（低，confirmed，归 small-9）— `m[AIR]`（`breath.py:563`）记上地图，`_target`（`breath.py:747-762`）里地图不同就当没有。
4. **合并：`b_follow` 两边都改了**（合并时做，confirmed）— 刚浮上来分支用 small-4 的 `main_wet` 分支（含 `publish_shore_wait`），保留 small-2 的 `walk_to_main` 和停滞规则；`longmove/http.py`、`mutations_danger.py` 两边都留。
5. **合并：路线检查用剪过的路线**（合并时做，confirmed）— `longmove/engine.py:3256` 写成 `self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`。
6. **合并：甲板规则剩下的几处**（合并时做，confirmed）— 长途移动的 `main_air` / `main_dry`（`engine.py:2747-2756`）不记 transport 亮着的读数，`shore_wait.ashore`（`breath.py:560`）和 `_shore_back` 的"到了"（`engine.py:2695`）加 transport 判断；守护那边保留米奈希尔的测试，补"主力在船上不记来路"和 small-3 要的第 5 组测试。
7. **合并：日志清单、控制台和重跑**（合并时做）— 两边的日志行、`BREATH_CLS` / `breathText` / `BREATH_HOW` / `breathSkip` 都留，`KEY_TIP.breath` 合成一段，`decide/runner.py` 两边都留；合并后重跑 check.js（线上日志副本）、`test_breath`、`test_water`、DeckCheck、`mutations_small4` / `mutations_small3` / `mutations_breath` / `mutations_danger`。

</details>

<details>
<summary>Details</summary>

## 主力回岸：两道过滤，和没有发布的那几轮

做到的证据：`ShoreWaitPublisher`（`test_breath.py:1768`）里治疗、法师在岸上的四轮都发布，骑士、盗贼四轮都没有；`ShoreBack` 的三个新测试（`longmove/tests/test_water.py:442-500`）里 Owenlight、Owenblade 带着 `ashore` 的等待照旧掉队等待、到达，Owenheal、Owenfrost 照旧让主力回岸，两人都说在等时停下的文字只写 Owenheal。守护和长途移动两边都有变异。

没有发布的轮次。`b_follow` 里喝水的判断在等待分支之前（`shared.py:1773-1774`），治疗的 `B_out_of_combat` 里加血、交水、buff 排在 `follow_main` 前面（`healer.py:1432-1440`），法师的 `rest`、`buffs`、`restock`、`handoff` 也排在前面（`mage.py:2133-2145`）。这些规则做决定的那一轮，`flags["shore_wait"]` 不设，决策记录里就没有等待。探针 `probe_gap.py`（`ShoreWaitPublisher.records` 的同一过程）：

```
Owenheal 在岸上，主力在水里
  喝水前 3 轮          follow_main, shore_wait ashore=True ×3
  身上有 Drink 30 轮    follow_main（HOLD），有 shore_wait 的轮数 0
  喝完 3 轮            follow_main, ashore=True ×3
Owenfrost 蓝 20%，在岸上，主力在水里
  30 轮                rest/drink、rest/drinking，有 shore_wait 的轮数 0
```

长途移动那边，`_shore_back` 只在开始时读等待（`engine.py:2680-2693`）；读不到时走原来的掉队等待（`engine.py:2919-2927`）：主力停在水里，`far_since` 开始计时。等待重新出现时 `_shore_back` 接手、把计时清零，所以喝一瓶水（18–30 秒，`collector/drinks.py`）只是让主力在水里多停这么久。法师的休息要到满蓝，或者主力在 40 码外、蓝到 70%（`mage.py` 的 `rest_update`），可以超过 40 秒；那样长途移动先以"Owenfrost 掉队 N 码，等了 40 秒没跟上"停下，不记水下记忆。这是 small-4 B 之前的行为，主力的气由 W5 管，所以定为低。改法：按树发布，不看哪条规则做了决定，例如 `breath.prepare` 在有 `b_follow` 的两棵树里直接设 `flags["shore_wait"]`（树上带一个标记），或者 `decide/runner.py` 写记录时对这两个成员取 `flags["breath"]["shore_wait"]`。治疗、法师自己树上的 prepare 不行，它在 `A_breath` 的 prepare 之前跑（`decide/tree.py:52-54`）；只把 `publish_shore_wait` 挪到喝水判断之前，补不了法师休息和加血。`decide/README.md:57` 说守护"每一轮"都写，也要跟着改。

骑士、盗贼的文字。`prepare` 是五棵树共用的，所以 Owenlight、Owenblade 上浮以后、主力还在水里时，仍然记一条 `shore_wait`（控制台 `renderer.js:635`："上岸了，主力还在水里：在岸上等它出水再跟随"）；之后只要他不在掉气、主力还在水里，`_main_wait`（`breath.py:415-431`）每 60 秒记一条关键事件。他们其实被长途移动跟着走。探针：Owenlight 上浮、在岸上 3 轮，然后在游泳的主力 3 码外游 70 秒：

```
ok         follow_wait=True, main_wet=True
shore_wait main=Owentank, after_s=1.0
main_wait  main=Owentank, wait_s=60.0, ashore=False, n=1   → 控制台关键事件（c-incident）：
           【等主力出水】Owenlight 浮在水面（没有上岸的点）等主力 Owentank 出水，已等 60 秒：不跟随、不走向主力，主力出水才跟
```

决策和长途移动都不受影响，但关键事件栏里会出现假的"等主力出水"，一次长距离游泳每 60 秒一条。实现者提到了 `shore_wait` 那一行，`main_wait` 那条更显眼。这是上一轮 b683005 引入的，上一份审查漏了。改法：这两种行只在有 `b_follow` 的树里记（和发布同一个条件），或者控制台按成员换一句话。

## air_far：只管顺序，但回气点不带地图

`_target`（`breath.py:747-762`）里，`air` 超出 `reach_yd` 返回 far，`air_far` 不查这一条，其余判断两者相同。`AirFarLastWay`（`test_breath.py:2205`）复现了上一份审查的探针（回气点 50 / 60 / 70 码、剩 18 / 22 / 26 秒，三种都游到了），也覆盖了"`dry_any` 唯一的点没进展，接着是 `air_far`"。

`air_far` 会不会在有更近的干地时把人带去远处：被判 near 的点（水平 `ARRIVE_YD` 到 8 码之间）和游不到的点 `dry_any` 都会取（`breath.py:722-735`），轮不到 `air_far`。让给它的只有两种：水平 3 码内的点（正上方），以及超过来源高度上限的点。这两种情况 b683005 都是 none，原地不动到淹死。

不同的地方在地图。`memory["breath_air"]` 只有 `pos` 和 `t`（`breath.py:563`）；干地点在 review-breath-w1-w5-20261209 第 8 条之后都按地图过滤了，回气点没有。坐船、坐飞艇、进副本以后，这个点可能在另一张图上，门控在船上不跑决策树（`decide/gate.py:82-84`），到岸前不会更新它。b683005 里这样的点一定超出 `reach_yd`（剩 60 秒时也只有 199 码），被判 far；c9f5b8c 的 `air_far` 把它放了回来。探针 `probe_airmap.py`：五个人在 1 号图塞拉摩站两轮、上船一轮，然后坦克（治疗也一样）在 0 号图米奈希尔码头下 (-3925.3, -576.9, -11.7) 的深水里，气从 60 秒往下掉，其余四人在 100 码外：

```
AIR memory: {'pos': [-3840.0, -4530.0, 10.0], 't': ...}            ← 1 号图的点
surface up first        left 28.8   to (-3925.3, -576.9, 18.3)
surface air_far no_progress  left 25.8 … 1.8（每 3 秒一次）  to (-3840.0, -4530.0, 10.0)，3,954 码
skipped {dry_own: none, dry_member: none, dry_main: none, up: tried, air: far, dry_any: none}
```

人被卡住时（像 17:36 那样，服务器不动他），`air_far` 每 3 秒没进展、重新挑一次，和 none 一样每 3 秒重新看一遍，这期间出现的干地照样能选上。人能动时，他会朝那个坐标游；只要还在靠近，表里的 `surface_on` 就不重新挑，后来站上码头的队友也不看，而 b683005 的 none 每 3 秒重新看一次。落水后至少 30 秒才轮到上浮，下船的人那时早已上岸，所以这种先后不太会发生；两种情况活下来的机会都很小，所以定为低。改法两行：`m[AIR]` 记上 `c.my.get("map")`，`_target` 里地图不同就当没有。它只在到岸落水时出现，放进 small-9。

## 按来源的高度上限

`up_cap`（`breath.py:688-692`）按 `ref["source"]` 取上限，`_dry` 和 `_any_dry` 都用它（`breath.py:702-735`）。`HighDryPoint`（`test_breath.py:2277-2336`）按三种来源分别量了 4.0 / 4.1、8.0 / 8.1，也有上一份审查要的两个例子（队友 7.4 码高、水平 9 码 → `dry_member`，自己的来路在同一处 → high；`dry_any` 取 7.4 码高的队友，不取同一处的主力来路）。上一份审查列的三行变异和另外四行都在。

日志里看不出这种点能不能爬上去。线上 12-08 到 12-10 的 `decide_Owen*.jsonl`（含 archive 里 12-08、12-09 的）只有 13 条上浮走向干地的 `surface`，都是 `shore_main` / `shore_own`（线上跑的代码还没有 `dry_member`），主力站的点比游泳的人高 1–3 码；比游泳的人高 4–8.5 码的只有一条，是 Owenfrost 自己的岸边点（12-10 08:43:34，高 5.0 码、水平 12.8 码）。决策日志不记队友每一轮的位置，所以"队友站在桥上、游泳的人在桥下"只能从重建的事故里看：12-09 Hillsbrad 那片岸高 7.4 码，12-10 米奈希尔的栈桥比他卡住的地方高 7.5 码、比他呼吸过的水面高 5.1 码。两次服务器都没让人动过，分不出能不能上去。目标点在水面以上时，往那里游一般会先浮到水面换上气；上不去的代价是每个队友的点一个 3 秒的窗口（Hillsbrad 回放里 `dry_any` 每 3 秒换一个人），然后才轮到 `air_far`。这是 Supervisor 定的取舍，日志里没有反例，也没有正例。

## 米奈希尔 17:36 回放

`Menethil20261210` 的时间线和线上日志一致：17:36:23.61 notice 59.7 秒在 (-3925.3, -576.9, -11.7)；17:36:30.56 ok 在 (-3915.6, -576.0, 0.5)；17:36:32.49 再次掉气在 (-3915.6, -576.0, -1.9)；17:36:42.59 stuck，剩 50.7 秒，第 1 段；17:37:02.59 unfollow，剩 29.8 秒；17:37:03.56 第一次 up，剩 28.8 秒，`skipped.air` 是 here；到 17:37:42.60 一共 14 次 up，都回 "OK queued"，位置一直没变。队友的位置有一部分是近似：Owenblade 用的是他自己的 trail；Owenheal、Owenfrost 按 follow 行里的距离放在 Owenblade 的路上（17:36:35.64 已经报 96 码）；Owenlight 当时的 trail 已被覆盖，按 17:37:55 他和 Owenblade 在一起推断。测试的说明里都写了。"17:36:43 起四个人都在 100 码外"（`AREA_YD`，`decide/context.py:18`）在 Owenblade 身上是实测（17:36:42.29 95.7 码、17:36:44.30 110 码），在 Owenlight 身上是推断。

三个测试分别说明：照当时的情况，small-4 的树往上一次，然后 none（HOLD）；四个人如果还站在栈桥上，第一种方式就是去他们站的点（28.9 码、高 7.5 码，落在 8 码以内，77c5a1d 的 4 码会判 high）；四个人如果还在停着的船上，他们是 away，不算干地。负面结论成立：small-4 的规则这一次救不了他，原因是时机（该上浮时队友已经走远）和服务器不让他动，不是选点。small-9 的"刚上岸的人在附近留 60 秒"能让 `dry_member` 选到栈桥，但服务器会不会让一个 70 秒没动过的人动起来，要在 small-9 里另外验证。

这个测试顺带确认了两条合并时要查的甲板规则。在船上的队友由 `context.away`（`decide/context.py:67-68`）变成 `state: away`，`on_dry_ground`（`breath.py:639-646`）和 `_keep_main_dry`（`breath.py:508-522`）都要求 `alive`，所以不会被当成干地，也不会记进主力的来路（`test_the_four_aboard_the_docked_ship_are_no_dry_point`）。门控在船上不跑决策树，船上那一轮的位置没有进自己的干地点（`test_as_it_happened…` 断言自己的干地点只有 1 号图的）。

## 合并 small-3 + small-4 时要做的

integrate 现在是 9a2e548（small-3 已合入，此前还合了 small-2、blade-backstab、lootplus-1b），和 small-4 的 merge-base 是 8d24529。两边都改了的 14 个文件：`decide/README.md`、`decide/runner.py`、`decide/tests/mutations_breath.py`、`decide/tests/test_breath.py`、`decide/trees/breath.py`、`decide/trees/shared.py`、`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/config.py`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/mutations_danger.py`、`决策树/通用-决策流程.md`（按规则没有跑 merge-tree，只比了文件清单）。small-3 第四轮复审（`wow-small3/reviews/review-small3-followup4-20261210.md` 最后一节）和 small-4 三份审查里合并时要做的，合在一起：

1. `shared.b_follow`（新）：integrate 的刚浮上来分支还是 `if d <= FOLLOW_MAX_YD or breath.drains(c, main["name"])`（9a2e548 的 shared.py 第 2003 行），small-2 在后面加了 `walk_to_main`。合并后这一处用 small-4 的 `main_wet` 分支（`publish_shore_wait`、`ashore_point`、`note_ashore`），small-2 的拒绝和停滞规则照留。`longmove/http.py`（loot+ 和 small-4 的 forget 锁）、`mutations_danger.py`（small-2 和 small-4）两边的改动都留。
2. 路线检查用剪过的路线：small-4 这一行在 `longmove/engine.py:3256`，合并后写成 `self._danger_path(mp, w["path"], seg) or self._water_path(mp, w["path"])`，small-3 在前面调用 `_ship_wait_cut(seg, mp)`。
3. 甲板不算干地（msg_314d55adc34e），守护这边：`on_dry_ground` / `dry_member` / `_keep_main_dry` 已经靠 `context.away` 做到，不用加代码；合并后保留米奈希尔的测试，再补一条"主力在船上，它的来路不记点"。`_keep_dry` 已经靠门控做到，small-3 要的测试由 `Menethil20261210` 的断言覆盖。`prepare` 的 `shore_wait.ashore`（`breath.py:560`）只看 `swimming`，门控漏掉时会把甲板当岸，加一个 `transport` 判断或一条测试。
4. 甲板不算干地，长途移动这边：`_air_track` 的 `main_air`、`main_dry`（`engine.py:2747-2756`）在主力 transport 亮着时不记（small-3 的 `_track_dry`、`_dry_walk` 也读 `main_dry`，一起确认），补"坐船到岸后第一次潜水，W5 不回甲板上的点"；`_shore_stop` 记进水下记忆的第一个点就是 `main_dry`（`engine.py:2714`）；`_shore_back` 的"到了"（`engine.py:2695`，`swimming is False`）加 transport 判断或断言。
5. 守护那边第 5 组测试（small-3 复审要的）：船边水里的人剩 30 秒并且卡住 10 秒、或者剩 20 秒时，走向真正的岸，不选甲板上的人和点；他上岸以后主力在甲板上，"主力还在水里就在岸上等"不成立；治疗、法师恢复跟随时不把他带回船边的水里。
6. 日志清单和控制台：`breath.py` 文档字符串和 `decide/README.md` 的日志清单两边都留（small-3 的 `aboard`，small-4 的 `main_wait`、`air_far`）；`renderer.js` 的 `BREATH_CLS` 一行、`breathText` 的 case、`BREATH_HOW`、新的 `breathSkip` 都留，`KEY_TIP.breath` 合成一段；`decide/runner.py` 的 `gate_note`（small-3）和 `shore_wait`（small-4）都留。small-3 那边不挡合并的一条可以一起做：`deck_handoff_back` 不在控制台里。
7. 合并后重跑：check.js（线上日志副本）、`test_breath`、`test_water`、DeckCheck（`retake_run` 那几条、BesideAub）、`mutations_small4.py`（按行写的变异看 NOT APPLIED）、`mutations_small3`、`mutations_breath`、`mutations_danger`。

## 归 small-9 的

- 回气点要带地图（Issues 第 3 条）：到岸前最后一次呼吸在另一张图上时，`air` / `air_far` 都不用它。longmove 的 `main_air` 在船上也会记（small-3 复审第 3 条），可以一起改。
- 测试的起点用 `Menethil20261210` 重建的位置（坦克 (-3925.3, -576.9, -11.7)，四人 (-3897.6, -597.3, 5.6)）。17:36:32–17:37:43 他 70 秒一码没动过，14 次 up 都回 "OK queued"：small-9 的"走到刚上岸的人那里"在这种状态下动不动得了要先验证，"船还停着就再上船"可能是唯一有用的一条。

## 验证

测试在 worktree 里跑（`PYTHONDONTWRITEBYTECODE=1`，TMP / TEMP 指向 `C:\Users\Administrator\AppData\Local\Temp\s4rev3\tmp`，跑完 `git status` 干净）：decide 1,283 个（98 秒）、longmove 536 个（35 秒），全部通过。collector、common、lootplus、route 这一轮没有改动，没有重跑。

新测试：`git archive` 解出 77c5a1d、c9f5b8c、6ad6d0d 三份副本，把 6ad6d0d 的 `test_breath.py`、`test_water.py` 放进前两份，跑 `ShoreWaitPublisher`、`Hillsbrad20261209`、`AirFarLastWay`、`HighDryPoint`、`Menethil20261210`、`Dry.test_the_ways_and_their_order`、`ShoreBack`（25 个）：77c5a1d 10 个失败、4 个出错；c9f5b8c 3 个失败、3 个出错（Hillsbrad 回放、`HighDryPoint` 的 3 个、米奈希尔码头那一个；子测试分开算）；6ad6d0d 全部通过。只给 `dry_member` 放 8 码的变体（`_any_dry` 里用 `_high(pos, p, {})`）：Hillsbrad 回放失败，`HighDryPoint` 的 `dry_any` 那条出错。

变异：`mutations_small4.py` 150 行，用一个包装脚本分成 6 份（各 25 行，每份自己的副本，先跑基线）同时跑，6 份基线都通过，150 个全杀，没有 NOT APPLIED。`mutations_breath.py` 没有重跑：114 行在 6ad6d0d 上都只匹配一次，没有一行落在这一轮改过的行上，实现者报的是 57 + 57 全杀。

check.js：在 6ad6d0d 的副本里不带线上日志跑，593 项通过，失败的 3 项都是"真实日志行数为 0"那几项；新的 `air_far`、8 码的格式都在通过的里面。控制台格式没有可疑的地方，所以没有复制线上日志重跑；线上日志里也还没有 small-4 的新行。

探针（都在 `s4rev3` 里，只用副本，不改 worktree）：`probe_gap.py`（喝水、休息、骑士的等待文字）、`probe_airmap.py`（别的地图上的回气点）、`scan_high.py`（只读扫描线上日志里走向干地的 `surface` 行的高度差）、`variant_dm_only.py`（只给 `dry_member` 8 码）。跑完删掉了 `s4rev3`。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：`publish_shore_wait`，`prepare` 把等待记进 `flags["breath"]`；`air_far`（`WAYS`、`_target`）；`DRY_MEMBER_MAX_UP_YD`、`up_cap`、`_high` 带来源；文档字符串。
- `decide/trees/shared.py`：`b_follow` 的等待分支发布等待。
- `decide/runner.py`：注释。
- `longmove/engine.py`：`_shore_back` 只认 `follow_skip`；文档。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`air_far` 的文字、`breathSkip`、`KEY_TIP.breath`。
- 测试：`decide/tests/test_breath.py`（`ShoreWaitPublisher`、`AirFarLastWay`、`HighDryPoint`、Hillsbrad 回放、`Menethil20261210`）、`longmove/tests/test_water.py`（`ShoreBack` 的三个）；变异：`decide/tests/mutations_small4.py`。
- 文档：`decide/README.md`、`longmove/README.md`、`决策树/README.md`、`决策树/通用-决策流程.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small4 diff 77c5a1d..6ad6d0d`。

</details>

VERDICT: APPROVED
