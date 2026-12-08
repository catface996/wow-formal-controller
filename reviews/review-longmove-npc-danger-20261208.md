# 长途移动：敌对 NPC 不论等级都算、NPC 用 80 码、移动中每 3 秒读视野缓存（fecf498）

fecf498 修的是 UTC 10:15 Tarren Mill Deathguard 打死 Owentank 和 Owenheal 这件事，一共三项改动。`danger_npc_all`（1）让每个敌对 NPC 不论等级都算危险。NPC 在终点、后几段步行、规划路线、走路前方四处检查里，按 `danger_npc_yd`（80 码）和平常半径取大的那个。移动中每 `danger_sightings_moving_s`（3）秒读一次视野缓存，空闲时仍是 15 秒。复盘的主要结论和数据对得上：三只 Deathguard 在缓存里的 first_seen 是 10:14:58.62 和 10:14:59.62，记忆里最早的位置是 10:15:12.63，walker 上一次读缓存就在第一次看到之前不到 1 秒。不过三项里有两项（等级、半径）对这次事故不起作用，第三项（3 秒读缓存）最多让 walker 早 12 秒知道。249 个测试全部通过。

**Watch for：** `npc_all` 拦下的是不危险的 NPC。缓存和名录里眼下比主力低的敌对 NPC 只有两个：Deathstalker Lesh（25 级，在 Hillsbrad 去影牙城堡的路边）和 Deathstalker Vincent（21 级，在影牙城堡里，difficulty `trivial`）。10:32:55 队伍从 Lesh 身边 19 码走过，没有打架；按这个 commit，那趟会停下，以后走这条路每次规划完路线都会停下交回（confirmed，用 10:28 那趟的路线模拟）。80 码还把 `Memory.hits` 里"已经在它范围内"的判断也放大到了 80 码：主力离一只记住的 NPC 41–80 码时，一条穿过它走到另一头的路线不再被拒，改之前会被拒（confirmed，walker 端到端复现，测试照样全过）。另外，规划路线视野检查和后几段步行检查里的 80 码，去掉以后测试照样全过（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

问题 1 的答案是"名录里没有"，而且名录永远不会有。`collector/atlas.py:35–38` 只收有服务角色或任务标记的 NPC。Deathguard 的 roles 只有 `gossip`，Southshore Guard 的 roles 是空的。名录现有 640 个 NPC，没有一个只有 `gossip` 或没有角色；名字带 Guard / Sentinel 的 50 个全是任务 NPC。事发前记忆里也没见过它们。和 40 码没有关系：记忆现在给 Deathguard 记了 4 个位置，其中 3 个离 10:11 那条路线只有 0.1–1.5 码，第 4 个离路线 93 码，80 码也够不到。用今天的记忆跑改之前的代码，同一条路线照样会被拒。

问题 2：守卫 10:14:58.6 第一次进缓存，walker 下一次读缓存是 10:15:13 左右。10:15:07 已经开始大撤退，而暂停期间走路检查不跑。commit 说"10:14:45 已经开打"，`longmove.jsonl` 不支持这个说法：10:14:49、10:14:56、10:15:03 都还是正常的 step，第一次暂停就是 10:15:07 的 retreat。

改成 3 秒读一次，这次 walker 大约 10:15:01 就能知道。但那时守卫多半已经在 55 级对 29 级的仇恨范围里，所以多半救不了这一次（likely）。真正的延迟在第一次被看到之前：守卫一进宽视野就每轮都在（48 秒里 49 轮），说明拖住它的是 40 个最近实体的名额和距离，不是成员轮转（likely）。commit 指望的"只看 NPC 的 look"在 quest-givers 分支（c894486）上，还没合进 main，而且正在战斗的成员不跑这个 look。读缓存本身很便宜：两次 GET 一共 433 KB，实测中位 36 ms，在 tick 里持锁同步执行，每 3 秒一次。

"敌对阵营城镇的守卫一律算危险"在代码里成了"每个敌对 NPC 都算"。中立阵营的 NPC（地精等）reaction 是 neutral，不受影响。Tarren Mill 的守卫是 55 级，主力 52 级以前旧规则本来就算，所以 `npc_all` 现在新增的只是比主力低、或者高不到 3 级的敌对 NPC。眼下数据里这样的只有 Lesh 和 Vincent，两个都不危险。建议把"不论等级"限定在守卫上：roles 只有 `gossip` 或为空的敌对 NPC。按这个规则，现有数据里只有 Deathguard 一个。具体怎么定要 Supervisor 拍板。

80 码在四处检查都用上了，但 `Memory.hits` 判断"主力已经在它范围内"时用的也是这个半径。以前主力离 NPC 40 码以内才算"在里面"（这时只看终点），现在 80 码以内都算，所以 41–80 码这一圈里的位置也只看终点。从 60 码外直接穿过一只记住的 NPC 走到另一头，规划路线检查会放行；走的时候只拦视野里的、或 30 秒内见过的。危险名单里的 7 个 NPC 有 5 个只记了一个位置，对这 5 个，记忆这一侧完全拦不住。

队伍已经在城里时能不能走出来，两种检查给出的答案不同。记忆这一侧每个方向都放行，比改之前还松。视野这一侧（视野里的加 30 秒内见过的）没有"在里面"的例外，80 码照用，所以只要从任何一只守卫旁边 80 码内经过、又比现在近 5 码，就会停。执行者只能带 `ignore_danger` 加 `ignore_danger_in_view` 重新出发，这样同名的守卫这一趟都不再拦。建议：主力已经在某只 NPC 80 码以内时，这只 NPC 按平常半径判断，记忆和视野两边都这样。

新测试覆盖了 `npc_all`、四个半径参数里的三个和 3 秒间隔。我做了 16 处单点改动，其中 3 处改完测试照样全过：后几段步行的 80 码（已知）、规划路线视野部分的 80 码、把"在里面"改回平常半径（就是上面那个洞，没有任何测试走到 41–80 码这一圈）。文档方面，README 和注释里还有 5 处写着 15 秒；"两个都设 0 整个检查关掉"已经不成立；比主力低的 NPC 在提示里写成"高 -4 级"。

<details>
<summary>Issues (10)</summary>

1. **`npc_all` 拦住不危险的低级 NPC**（confirmed）：`danger.py:106–107`、`config.py:102`。Deathstalker Lesh（25 级，10:32:55 队伍从他身边 19 码走过，没打架）和 Deathstalker Vincent（21 级，trivial）都会被拦下。建议把"不论等级都算"限定为守卫：roles 只有 `gossip` 或为空的敌对 NPC。`live.py:346` 的 `danger_sightings` 要带上 roles，记忆存一个 `guard` 标记；其他 NPC 继续按 3 级的线。Supervisor 决定之前，先把 `danger_npc_all` 的默认值改成 0。加测试：25 级的任务 NPC 对 29 级主力不拦；55 级的守卫对 58 级主力也拦。
2. **80 码放大了"已在它范围内"**（confirmed）：`danger.py:212–224`。主力离只有一个位置的 NPC 60 码，路线穿过它，改之前停，现在放行。修法：主力已经在这只 NPC 的 `npc_radius` 以内时，按平常半径判断（见 Details 里的代码）。加测试：离 60 码时穿过它要停、背向走不停；离 35 码时保持现在的"只看终点"。
3. **出城时视野检查按 80 码拦**（代码路径 confirmed，影响 likely）：`danger.py:271`。守卫在 60 码外围成一圈，从两只守卫中间（各隔 42 码）往外走，改之前放行，现在会停。修法：主力离这只 NPC 不到 `npc_radius` 时用 `path_yd`。加上这个围成一圈的场景测试。
4. **两处 80 码没有测试**（confirmed）：`engine.py:553`（规划路线的视野部分）和 `engine.py:530`（后几段步行）把 `danger_npc_yd` 去掉，测试照样全过。各加一个测试：NPC 在视野里、离规划路线 70 码；NPC 离后一段步行的直线 70 码。
5. **复盘时间对不上**（likely）：commit 说明、`README.md:68`（"10:14:58 第一次看到时队伍已经在打了"）、`test_engine.py:1147–1149`（"first seen 16 s before"）。`longmove.jsonl` 里一直 step 到 10:15:03，10:15:07 才开始大撤退。按日志改成：10:14:58.6 第一次看到，walker 大约 10:15:13 记下，10:15:07 开始撤退。10:14:45 如果出自别的日志，写明出处。
6. **3 秒读缓存的效果和依赖没写清**（likely）：`README.md:68` 说"只看 NPC 的 look 会让敌对 NPC 更早进缓存"，但这个 look 在没合入的 c894486 上，而且战斗中的成员不跑。在 README 里写明：没有它，3 秒只能省下最多 12 秒；同时安排好两个分支的合入顺序。
7. **出发检查用的可能是 15 秒前的记忆**（confirmed）：`engine.py:909` 出发前不读缓存，空闲时 15 秒才读一次（`engine.py:431`）。终点和后几段步行只在出发时检查。在 `_danger_start` 之前把 `danger_sight_t` 清零再读一次，每次出发多花约 36 ms。
8. **比主力低的 NPC 文案是"高 -4 级"**（confirmed）：`danger.py:139`。差值不大于 0 时改成"比主力低 N 级，敌对 NPC 一律算"之类的说法。
9. **文档和注释过时**（confirmed）：`README.md:72`、`81` 和 `danger.py:12`、`239`、`engine.py:427` 还写着 15 秒；`README.md:76`、`80` 没提 NPC 用 80 码；`README.md:78` 的 `levels` 少了 `every_hostile_npc`；`README.md:82` 和 `config.py:100` 写着"两个都 0 整个检查关掉"，而现在 `danger_npc_all` 为 1 时 NPC 照样算、照样学。`GET /api/longmove/danger`（`engine.py:590–595`）也没返回 `npc_yd`。
10. **读缓存的数据量**（可选）：`live.py:351–354` 的两次 GET 加上 `fields=name,level,rank,reaction,alive,can,pos,map,last_seen`。实测 npc 那次从 409 KB 降到 92 KB，耗时从约 30 ms 降到 18 ms。

</details>

<details>
<summary>Details</summary>

## Tarren Mill 复盘对照数据

```
10:11:06    start (-700,-430) → (268,-784)：记忆里没有 Deathguard，路线通过
10:14:34    打完熊后最后一次规划路线：记忆里仍然没有
~10:14:58   walker 读缓存（比第一次看到早不到 1 秒，没读到）
10:14:58.6  缓存第一次看到两只 Deathguard（第三只 10:14:59.6，Owenlight 在 102.6 码外看到）
10:15:03    step (-76.6,-705.9) → (-37.8,-715.3)
10:15:07    pause retreat（大撤退）：走路检查从这里开始不跑
~10:15:13   walker 下一次读缓存，记下 (-60.2,-711.4)，t = 10:15:12.63
10:15:31    stop（请求）
10:15:51    以 Owenlight 为主力重新 start；10:15:52 停下："Owentank（dead）、Owenheal（dead） 死了"
```

walker 读缓存的时间是推出来的。记忆里每个位置的 t 是读取那一刻缓存里的 last_seen：4 个位置分别是 10:15:12.63、10:15:19.63、10:15:27.64、10:15:43.65，小数部分和缓存的轮次对齐，所以都来自缓存读取，不是来自记录的 `mobs`。由此可知三次读取大约在 :13、:28、:43，前一次在 10:14:58 左右。缓存里的条目在第一次看到之后 48 秒内被看到 49 轮，也就是每轮的宽视野都有它们，可见第一次出现前拖延的是 40 个最近实体的名额和距离，不是"每轮只轮到一个成员"。

10:15:51 那次 start 没被拒，原因不在危险检查。出发检查只看终点和"不从主力出发的那几段步行"，从主力出发的那段留给规划路线检查，而那一轮先因为有人死了就停下了。用当时已有的记忆，那次规划路线检查会在 (-60.2,-711.4) 附近拦下（离路线 1 码），改之前和改之后的代码都会拦。

commit 给的两点（记忆从没见过、缓存 15 秒才读一次）都成立，缓存读取比第一次看到晚了 14.5 秒。另外还有一个结构上的原因：名录收不进守卫，所以没去过的敌对城镇，守卫永远不会被预先知道。下一次同样的出发会被拒，靠的是记忆里已有的位置，main 上就是这样，不依赖这个 commit。

## "每个敌对 NPC 都算"实际拦下的是谁

`danger_sightings`（`live.py:346–366`）只收 reaction 为 hostile 的条目，所以中立阵营的 NPC 一直不算。现在缓存和名录里的敌对 NPC 和它们的 roles 如下：

```
Tarren Mill Deathguard  55  [gossip]                         缓存（10 分钟后已过期）
Highlord Mastrogonde    51  [questgiver]                     名录
Brumn Winterhoof        50  [gossip, questgiver, trainer]    名录
Samantha Swifthoof      40  [questgiver]   5 个位置          名录
Deathstalker Zraedus    40  [questgiver]                     名录
Apothecary Faustin      40  [questgiver]                     名录
Braug Dimspirit         35  [gossip, questgiver]             名录
Deathstalker Lesh       25  [questgiver]   Hillsbrad (-611,402)   名录，10:32:50 第一次看到
Deathstalker Vincent    21  [questgiver]   影牙城堡 (-218,2151)    缓存，difficulty trivial
```

主力 29 级，前 7 个按改之前的线（NPC 高 3 级）本来就算，`danger.json` 里记住的 7 个 NPC 也全是这几个。`npc_all` 新增的只有 Lesh 和 Vincent。用 10:28:54 那趟（Hillsbrad → 影牙城堡入口）的实际路线模拟：改之后，Lesh 在第一次读缓存时就被记进记忆（名录里有他），规划路线检查报"Deathstalker Lesh（25 级 NPC，比主力 Owentank 高 -4 级）"，离路线 19 码；走路检查也会在 10:32:40 左右停下。改之前两项都不报。实际情况是队伍 10:32:55 从他身边 19 码走过，10:32–10:34 的日志里没有任何暂停。Vincent 在影牙城堡里，只要在副本里走到他 80 码以内就会停（likely，取决于副本里用不用长途移动）。

Supervisor 原话说的是城镇守卫。拿 roles 区分，正好能把守卫和其他 NPC 分开：守卫只有 `gossip`（Deathguard）或者什么都没有（Southshore Guard），任务 NPC、训练师、商人都有服务角色。这个界线也和名录的界线（`fixed_npc`）一致：守卫只能从缓存进记忆，名录永远不会有它们。这样改，Lesh、Vincent、Samantha 这类继续按 3 级线算，守卫到主力 60 级也一直算。代价是 `danger_sightings` 要多带 roles，记忆要多存一个标记，`_seen_now` 也要把这个标记传下去。

还有一处语义变了：`Levels.__bool__`（`danger.py:96–97`）现在加上了 `npc_all`，所以 `danger_levels` 和 `danger_levels_elite` 都设 0 时，学习和 NPC 检查仍然在跑。README 第 82 行和 `config.py:100` 还写着"两个都 0 整个检查关掉"。

## 80 码和"已经在它范围内"

```python
            radius = max(base, npc_radius or 0.0) if e.get("npc") else base      # danger.py:212
            far = e["pts"]
            if here is not None and e["pts"]:
                d_here = min(d2(q, here) for q in e["pts"])
                if d_here <= radius:          # inside its range already      # danger.py:216
                    near = [q for q in e["pts"] if d2(q, here) <= max(LOCAL_YD, radius)]
                    ...                         # near 里的位置只看终点
```

"在里面只看终点"是为了从 Mor'Ladim 的巡逻区里能走出来（复审 2026-12-08），README 第 80 行把它写成了已知代价。commit 把 `radius` 换成 80 以后，"在里面"的范围也跟着从 40 码变成了 80 码。单点 NPC 在 (0,0)，主力在 (-70,0)，路线 (-70,0) → (0,0) → (200,0)：改之前 `d_here` 70 大于 40，按路线判断，离路线 0 码，拒绝；改之后 70 小于 80，算"在里面"，终点离它 200 码，放行。主力在 (-45,0) 时也是这样。walker 端到端（测试的 World，LONG 路线，记住的 Brumn 在前方 60 码）：`danger_npc_yd` 0（等于改之前的 40）时规划路线后停下，80 时一直往前走。离它 100 码或 35 码时，改之前和改之后的结果相同。

这次 Tarren Mill 的路线不受影响，因为 Deathguard 的位置连成一串，120 码外的那几个仍然按路线判断。真正受影响的是只记了一个位置的 NPC（Brumn、Faustin、Zraedus、Mastrogonde、Braug），以及每次打完一架、离某个 NPC 位置 41–80 码时的重新规划。修法是让"已经在它 80 码以内"的 NPC 退回平常半径：

```python
            if here is not None and e["pts"]:
                d_here = min(d2(q, here) for q in e["pts"])
                if d_here <= radius:
                    radius = base     # already within npc_radius of it: the usual radius, as before
                if d_here <= radius:  # inside its range already ...
```

这样从 80 码外接近时用 80 码，进到 80 码以内后和改之前一样。

## 从城里走出来

```
            (-42,42) G       G (42,42)
                  \    ↑    /          ↑ 往北：从两只守卫中间走，各隔 42 码
      (-60,0) G ─── main ─── G (60,0)   → 往东：穿过 (60,0)
                       |
                    G (0,-60)
```

守卫在 60 码外围成一圈，都是 30 秒内见过的（视野检查 `live_hits`）。往东穿过 (60,0)：改之前改之后都停。往北：改之前放行，改之后被 (42,42) 和 (-42,42) 拦下（离路线 42 码，比离主力的 59 码近 5 码以上）。往西南：改之前改之后都被 (-60,0) 拦下（离路线 22 码）。记忆检查（`hits`）这三个方向都放行。

所以能不能从城里出来，取决于守卫是不是刚见过：没见过时记忆放行，刚见过时视野检查按 80 码拦，只有正对着离开所有守卫的方向能走。被拦以后，执行者只能带 `ignore_danger: ["Tarren Mill Deathguard"]` 和 `ignore_danger_in_view: true`，同名守卫这一趟后面就都不拦了。`live_hits` 可以照搬上一节的规则：

```python
        r = max(path_yd, npc_radius or 0.0) if m.get("kind") == "npc" and d2(p, mp) > (npc_radius or 0.0) else path_yd
```

两处一起改，在临时副本里跑：围成一圈往北放行、往东和往西南照样停；从 60 码外穿过单点 NPC 被拒，背向走放行；一只 108 码外、在前方路线旁 60 码的守卫照样停。249 个测试全部通过，说明现有测试都没有碰到 40–80 码这一圈。

## 移动中 3 秒读一次缓存的代价

`danger_sightings` 每次发两个 GET：`category=mob_hostile&alive=1&limit=5000` 和 `category=npc&alive=1&atlas=1&limit=5000`。用和 `live.py` 一样的 urllib 加 JSON 解析跑 20 次，结果是一共 433,001 字节（24,160 + 408,691）、694 条，其中真正用到的敌对条目 55 条；中位 35.8 ms，p90 37.6 ms，最长 55.7 ms。读取发生在 tick 里（`engine.py:417` → `_learn_sightings`），在服务锁内同步执行（`__main__.py:179–181`，tick_s 1 秒），每 3 秒占用一个 tick 约 36 ms，不影响走路节奏。采集卡住时，每个 GET 最多等 `HTTP_TIMEOUT_S` 1.5 秒（`live.py:49`），第一个失败后第二个就不发了；而 `view()` 每个 tick 也要 GET 同一个端口的 `/api/party`，所以采集卡住时 walker 本来就在等。

旧的 15 秒还用在两个地方：空闲时（`engine.py:97`、`431`，测试 `test_the_sightings_are_read_every_15_s...` 守着），以及间接用在出发检查上：`start()`（`engine.py:909`）在 `_danger_start` 之前不读缓存，所以终点和后几段步行最多用 15 秒前的记忆判断。出发后第一个移动中的 tick 通常会先读一次缓存再规划路线，所以从主力出发的那段是用新数据判断的。

90% 以上的字节是名录里 600 多个友好 NPC，在客户端才被过滤掉。`fields=` 参数可以把 npc 那次降到 92 KB、18 ms；缓存条目里 `can` 字段照样会返回（Deathstalker Vincent 的条目里有），名录条目本来就没有 `can`。

## 测试

我在临时副本（`git archive fecf498`，没有动工作区）里做了 16 处单点改动，每处跑完整的 longmove 测试。13 处有测试失败。这 3 处测试照样全过：

```
engine.py:530  后几段步行不传 danger_npc_yd                    （已知）
engine.py:553  规划路线的视野部分（live_hits）不传 danger_npc_yd
danger.py:216  "在里面"改用平常半径                            （就是上面的洞）
```

`test_a_planned_route_70_yd_from_an_npc_stops` 用的记忆位置 t = 900，不在 30 秒内，只覆盖到 `hits` 那一半。没有任何测试让主力站在一只 NPC 41–80 码以内。也没有测试检查"不该拦的 NPC"：如果 `npc_all` 按上面的建议收窄，要加一个 25 级任务 NPC 对 29 级主力不拦的测试，再加一个 55 级守卫对 58 级主力要拦的测试。`describe` 给低等级 NPC 输出"高 -8 级"，现有测试只检查了 `ok`，没检查文字。

</details>

<details>
<summary>File map</summary>

`longmove/danger.py`：`Levels` 加 `npc_all`，`counts` 在 `npc_all` 时 NPC 一律算；`hits` 和 `live_hits` 加 `npc_radius`。
`longmove/engine.py`：`_danger_levels` 传 `danger_npc_all`；四处检查传 `danger_npc_yd`；`_learn_sightings` 移动中按 `danger_sightings_moving_s` 读缓存。
`longmove/config.py`：新增 `danger_npc_all`（1）、`danger_npc_yd`（80）、`danger_sightings_moving_s`（3）。
`longmove/README.md`：新增"敌对 NPC 一律算、范围 80 码"一段和配置表一行。
`longmove/tests/test_danger.py`：新增 `Npcs`（counts、npc_radius）。
`longmove/tests/test_engine.py`：新增 `DangerNpc`（5 个测试），改了两个旧断言。

完整 diff：`git show fecf498`（在 `C:\Users\Administrator\Desktop\wow-lm-npc`）。

</details>

**Verdict**: NEEDS_CHANGES
