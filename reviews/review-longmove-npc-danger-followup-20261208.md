# 长途移动：危险 NPC 只算守卫、80 码只在主力还在 80 码外时用（40714fc，复审）

40714fc 按 Supervisor 审查后的决定改了 fecf498。现在只有守卫（敌对 NPC，roles 只有 `gossip` 或没有）不论等级都算，其他敌对 NPC 回到 3 级线和平常半径。守卫在主力离它超过 80 码时用 80 码，进到 80 码内用平常半径。`start` 出发前先读一次视野缓存。首审的第 1–4、7–9 条都改了，第 5、6 条（复盘时间线、依赖说明）写进了 README，第 10 条（`fields=`）按 commit 说明留着没做。263 个测试全部通过。我在临时副本里做了 26 处单点改动，22 处有测试失败。

**Watch for：** "主力已经在 80 码内"是按怪的名字判断的。主力离同名守卫的任何一个位置不到 80 码，这个名字下的所有位置都回到 40 码，包括 300 码外的另一只（confirmed，walker 端到端复现）。Tarren Mill 的守卫都叫 Tarren Mill Deathguard，正是这种情况。线上 `danger.json` 里的 Deathguard 条目是旧格式，没有 `guard` 标记，部署后在下次被看到之前一直按普通 NPC 的 40 / 60 码判断（confirmed）。规划路线视野部分的 80 码，现在的测试其实没有测到（confirmed）。

**Verdict**: APPROVED with suggestions

## High-level view

守卫判定在每个数据源上都按决定实现了。视野缓存的 `state_of` 会丢掉空的 roles，`live.py:366` 把缺的 roles 补成 `[]`，所以 Southshore Guard 这种没有任何角色的守卫也能认出来。固定 NPC 名录只收有 `gossip` 以外角色或带任务标记的 NPC，今天的 640 条里没有一条会被判成守卫。今天的数据（11:26 UTC）里：缓存 33 条全在影牙城堡，没有 NPC；名录有 12 条敌对 NPC（8 个名字），都是任务 NPC 或训练师；记忆里有 7 个 NPC 名字，都没有 `guard` 标记。按这条规则，已知的守卫只有 Tarren Mill Deathguard 一个，Deathstalker Lesh 和 Deathstalker Vincent 不再被拦。有两处要注意。第一，守卫标记只有"算数"的读数才能清掉，一个任务 NPC 只要有一次读数没带 roles，就会一直被当成守卫。第二，旧记忆里的 Deathguard 没有标记。

80 码接到了终点、后几段步行、规划路线、走路前方四处检查。从 85 码外接近单个守卫时，规划路线会被拦；守卫在视野里时，走路检查看前方 100 码，主力跨进 80 码之前就会停。主力已经在 80 码内时，终点按 60 码、路线按 40 码，从城里往外走和改之前一样。缺口在记忆这一侧：`Memory.hits` 用这个名字所有位置里离主力最近的那个，决定整只怪用 80 码还是 40 码，而 `live_hits` 按每个位置分别判断。按位置判断的改法在临时副本里 263 个测试照样通过。另外，记忆那一侧没有 5 码的接近余量，主力在 80 码外不远处时，擦边走过的路线也会被拒。

非守卫的敌对 NPC 按 3 级线和平常半径判断，和决定一致。

`start` 在服务锁内（`http.py:309`）读缓存：两次 GET，实测 401,629 字节，中位 34.9 ms。采集停掉时，`check_start` 拿不到 view 就先拒绝了，走不到这一步。只有 `/api/sightings` 失败而 `/api/party` 正常时，才会记一条 `danger_error`，然后照常出发（fail-open，和 tick 里一样，临时副本里验证过）。最坏情况下每个 GET 在锁内等 `HTTP_TIMEOUT_S` 1.5 秒，第一个失败后第二个就不发了。

首审列出的没测到的地方，现在只剩规划路线视野部分的 80 码：新加的那个测试在规划之前已经把视野里的守卫学进了记忆，拦下它的是记忆那一半。README、config 注释和 docstring 和代码基本一致。小处有两个：`describe` 在 `danger_guards_all` 为 0 时仍然写"守卫不论等级都算"；README 说只看 NPC 的 look 在"任务 NPC 分支"，而它 11:21 已经合进 main（da47a0d），只是采集还没重启，collector.jsonl 的 summary 里还没有 `quest_look`。

<details>
<summary>Issues (8)</summary>

1. **80 码开关按名字算，不按位置**（confirmed）：`danger.py:249–252`。主力离同名守卫的一个位置不到 80 码，其余位置（300 码外的也算）都按 40 码判断。改成在 `for q in far` 里按每个位置离主力的距离选半径（代码见 Details），再补一个测试：两个同名位置，主力离 A 60 码，路线从 300 码外的 B 旁边 60 码经过，应该停下。
2. **旧记忆里的 Deathguard 没有 `guard` 标记**（confirmed）：线上 `data/longmove/danger.json` 的这一条没有 `guard` 键，`Memory.__init__` 读成 False，下次被看到之前 80 码对它不起作用。上线时给这一条补上 `"guard": true`，或者在 README 里写明这个过渡期。现在跑的版本退出时也会写这个文件（`flush_danger`，`__main__.py:203`），所以要在旧版退出之后、新版读文件之前改。
3. **守卫标记只能被算数的读数清掉**（代码 confirmed，触发条件 possible）：`danger.py:203–216`。一个比主力低的任务 NPC 只要有一次读数不带 roles，就永远算守卫，名录每次给出的 `["questgiver"]` 都被跳过。条目已存在、而且这次读数带了 roles 时，在 `counts` 判断之前先更新 `e["guard"]`，并补测试（M18 现在存活）。
4. **规划路线视野部分的 80 码没被测到**（confirmed）：`engine.py:559–560`。`test_engine.py:1236` 的测试是被记忆那一半拦下的。给它加上 `ignore_danger: ["Tarren Mill Deathguard"]`（不带 `ignore_danger_in_view`），只有视野部分会看。
5. **记录 `mobs` 的 roles 约定**（likely）：`roles_guard`（`danger.py:91–97`）碰到 kind npc 却没有 roles list 时返回 None。hostile-npc-mobs 分支给记录加 NPC 时，要总是带 roles list，没有角色时给 `[]`，否则一个没有角色的新守卫要等下一次读缓存才算守卫。把这个约定写进 docstring 或 README。
6. **擦着 80 码圈走的路线也被拒**（confirmed，可选）：`hits` 的路线分支没有 `APPROACH_YD`。主力离守卫 82 码，路线最近到 79 码就被拒；主力在 78 码时，路线最近到 41 码也放行。可以在守卫按 `npc_radius` 判断时，要求路线比 `d_here` 近 `APPROACH_YD` 以上。
7. **`describe` 的守卫文案**（confirmed）：`danger.py:170` 只看 `h["guard"]`。`danger_guards_all` 为 0 时，守卫是按 3 级线算的，文案却写"守卫不论等级都算"；带 rank 的守卫显示成"55 级精英"，类型里没有"守卫"，只剩结尾那句。把开关状态传给 `describe`。
8. **README 的依赖说明**（confirmed）：`README.md:68` 写只看 NPC 的 look 在"任务 NPC 分支里"、"还没上线"。它已经合进 main（da47a0d，11:21 UTC），线上采集是 08:02 启动的，还没跑它。改成"已合入 main，采集重启后生效"。

</details>

<details>
<summary>Details</summary>

## 守卫从哪里来，标记怎么变

```
来源（2026-12-08 11:26 UTC）   条目                                 roles 只有 gossip 或为空
视野缓存 /api/sightings        33 条，影牙城堡，没有 npc 类           0
固定 NPC 名录 data/atlas.json  640 条（628 友好，12 敌对）            0
记忆 data/longmove/danger.json 54 条，其中 7 个 NPC 名字              没有一条带 guard 键
```

名录里的 12 条敌对 NPC 是 Apothecary Faustin、Braug Dimspirit、Brumn Winterhoof、Deathstalker Lesh、Deathstalker Vincent、Deathstalker Zraedus、Highlord Mastrogonde 和 Samantha Swifthoof（5 个位置），都有 `questgiver`。名录收 roles 去掉 `gossip` 后不为空、或者带任务标记的 NPC（`collector/atlas.py:37–38`），`_atlas_item`（`collector/sightings.py:312–320`）也会丢掉空的 roles。所以只因为任务标记才被收进名录、又没有角色的 NPC，到了 `live.py` 会被补成 `[]`，算守卫。今天的 640 条里没有这样的条目。

标记的写入和清除不对称：

```python
            g = roles_guard(m)                                   # danger.py:203
            guard = g if g is not None else bool(m.get("guard") is True or (e and e.get("guard")))
            if not counts(m["level"], main_level, levels, ..., npc, guard):
                continue                                         # 不算数的读数在这里就跳过了
            ...
            if bool(e.get("guard")) != guard:                    # danger.py:215
                e["guard"], changed = guard, True
```

只要有一次读数说它是守卫，它就算数（守卫不论等级），标记立刻写上。之后读到 `["questgiver"]` 时，`guard` 为 False，改按 3 级线判断；比主力低的 NPC 不算数，在清除标记之前就被跳过了。临时副本里的结果：25 级的 Lesh 读到一次 `roles: []` 以后，再读到 `["questgiver"]`，主力 29 级时 `guard` 仍为 True，`counts_now` 也为 True。只有主力降到 20 级、这次读数本身算数时，标记才被清掉。名录每 3 秒或 15 秒都会给出 Lesh 正确的 `["questgiver"]`，每一次都在这里被跳过。任务 NPC 什么情况下会读不到 roles，数据里没找到实例（possible）。但一旦发生，首审第 1 条的问题就会对这个 NPC 永久回来。

旧记忆的迁移：线上 `danger.json` 的 Tarren Mill Deathguard 条目是 `npc: true`，没有 `guard` 键，有 4 个位置：(-60.2,-711.4)、(-70.5,-803.1)、(-132.9,-695.4)、(-205.2,-668.8)。`Memory.__init__` 把缺的键读成 False。临时副本里，主力在 200 码外，路线从它旁边 70 码经过，不拦。要等缓存下次看到一只 Deathguard，`learn` 才会写上标记。首审发现其中 3 个位置离 10:11 那条路线只有 0.1–1.5 码，按 40 码照样会拒绝，所以丢掉的只是 41–80 码这一圈。"不论等级"现在用不上，55 级对 29 级本来就算。

将来的记录 `mobs`：hostile-npc-mobs 分支今天和 main 相同，还没有提交；记录今天只收 kind creature（`collector/record.py:136`），不带 roles。`roles_guard` 碰到 kind npc 却没有 roles list 的条目返回 None，然后回退到记忆里的标记。缓存靠 `live.py` 把缺的 roles 补成 `[]`，记录这边没有这一步。如果那个分支学 `state_of` 的写法把空 roles 丢掉，一只没有角色、第一次出现在记录里的守卫，要等下一次读缓存（移动中 3 秒内）才会被当成守卫（likely）。不能在 `roles_guard` 里把缺的 roles 一律当成 `[]`：`_seen_now`（`engine.py:465`）给记忆认识的 NPC 补 kind npc 时也不带 roles，那样 Samantha 也会变成守卫。所以要由那个分支总是带 roles list。

## 80 码开关按名字算，不按位置

```python
            d_here = min(d2(q, here) for q in e["pts"]) if here is not None and e["pts"] else None   # danger.py:249
            radius = base
            if e.get("guard") and (npc_radius or 0.0) > base and (d_here is None or d_here > npc_radius):
                radius = npc_radius           # 这个名字的所有位置一起换半径
```

记忆按"地图|名字"存。Tarren Mill 的守卫都叫 Tarren Mill Deathguard，一个名字最多记 20 个位置，来自不同的守卫。线上这 4 个位置互相隔 74–190 码。主力只要离其中一个不到 80 码，例如站在 (-205,-669) 西边 60 码，另外 3 个位置也都按 40 码判断，而主力离它们都超过 80 码。按决定的说法"主力还在 80 码外"，这 3 个位置应该用 80 码。

walker 端到端（测试的 World，LONG 路线 (0,0)→(400,0)，记忆里一个守卫名字有两个位置，t = 900，不在 30 秒内）：A 在 (-60,0)，B 在 (300,60)。出发成功，40 轮后主力走到 x = 280，一直没停，从 B 旁边 60 码经过。只有 B 一个位置时，规划路线后就停下了。走路检查拦不住，因为这两个位置都不是最近 30 秒见过的。`live_hits`（`danger.py:315`）按每个位置用各自的距离判断，所以这两个位置如果都在视野里，就会停。

这和"在里面只看附近的位置"是同一个教训：复审 2026-12-08 第 1 条发现 Samantha 的位置跨 464 码，离其中一个 30 码就让路线穿过其他几个都不受检查，于是加了 `LOCAL_YD`（测试 `test_engine.py:899`）。这次的 80 码开关没有照这个做。"在里面"分支里超过 120 码的那些位置也一样：主力离它们超过 80 码，却按 40 码判断。

改法：保留按名字判断的"在里面"，半径改成按位置选：

```python
            wide = bool(e.get("guard")) and (npc_radius or 0.0) > base
            if wide and (d_here is None or d_here > npc_radius):
                radius = npc_radius
            ...
            for q in far:
                d = line_d2(q, pts)
                r = npc_radius if wide and (here is None or d2(q, here) > npc_radius) else radius
                if d is None or d > r:
                    continue
```

在临时副本里，263 个测试全部通过，上面的两个位置场景在规划路线时停下。首审第 2 条的单点场景（离它 60–70 码，路线穿过它）照样被拒，因为那个位置在 80 码内，用 40 码，而路线离它 0 码。

## 擦着 80 码圈走的路线也被拒

`hits` 的路线分支没有 `APPROACH_YD` 的余量，`live_hits` 有（路线要比主力现在近 5 码以上）。半径是 40 码时影响不大；换成 80 码，主力站在 80 码外不远处时就能看出来（confirmed，临时副本）：

```
主力离守卫 82 码，路线最近到 79 码（只近了 3 码）   → 规划路线被拒（离路线 79 码）
主力离守卫 78 码，路线最近到 41 码                  → 放行
```

在一个守卫很多的城镇外围，主力离最近的位置 81–85 码时，一条擦边走过的路线也会被拦下，执行者只能带 `ignore_danger` 重新出发。

## 测试

26 处单点改动，每处都在临时副本（`git archive 40714fc`，不写 .pyc）里跑完整的 longmove 测试，22 处有测试失败。存活的 4 处：

```
M14 engine.py:559–560  规划路线视野部分（live_hits）不传 danger_npc_yd        缺口
M18 danger.py:204      learn 里 roles 说"不是守卫"时不再清掉标记               缺口
M19 danger.py:204      learn 不看 m["guard"]                                  learn 的调用方都不带这个字段，不算缺口
M26 engine.py:464      _seen_now 不管 roles 都补 guard                        等价改动：is_guard 先看 roles
```

M14 存活的原因：`test_a_planned_route_70_yd_from_a_guard_in_view_stops`（`test_engine.py:1236`）里的守卫进了记录的视野以后，同一个 tick 先被 `_learn_danger` 学进记忆、带上 `guard`，规划路线时记忆那一半用 80 码先拦下了。把 M14 和 M15（记忆那一半）一起改掉，这个测试才失败。视野部分单独起作用的情况，是执行者带了 `ignore_danger`、没带 `ignore_danger_in_view`：记忆那一半跳过这个名字，只有视野部分会看。临时副本里带上 `ignore_danger: ["Tarren Mill Deathguard"]` 时，原代码在规划路线时停下，M14 一直往前走。

首审的其他测试缺口都由会失败的测试守住了：后几段步行的 80 码（M13）、80 码内用平常半径（M05、M07）、低等级的文案（M24）、出发前读缓存（M10、M11）。

</details>

<details>
<summary>File map</summary>

`longmove/danger.py`：`GUARD_ROLES`、`roles_guard`、`is_guard`；`Levels` 的 `npc_all` 改成 `guards_all`；`counts` 加 `guard`；`describe` 加守卫和"低 N 级 / 同级"的写法；`Memory` 记住、保存 `guard`；`hits` / `live_hits` 只对守卫、而且只在主力离它超过 `npc_radius` 时用 `npc_radius`；`recent` 带上 `guard`。
`longmove/engine.py`：`_danger_levels` 读 `danger_guards_all`；`_seen_now` 把记忆里的守卫标记带给视野里的怪；`danger_state` 返回 `npc_yd`；`start` 在出发检查前读一次缓存。
`longmove/live.py`：`danger_sightings` 带上 `roles`（缺的补成 `[]`）。
`longmove/config.py`：`danger_npc_all` 改名为 `danger_guards_all`，改了注释。
`longmove/README.md`：守卫规则、复盘时间线、采集那边的两项依赖、`levels` 的新形状、关掉的说法、配置表。
`longmove/tests/test_danger.py`：`Npcs` 改成 `Guards`（is_guard、counts、标记保存、按守卫用 80 码、80 码内用平常半径、文案）。
`longmove/tests/test_engine.py`：`DangerNpc` 新增 9 个测试（任务 NPC 不拦、高等级主力照样拦守卫、缓存 roles 端到端、出发前读缓存、后几段步行、视野里的规划路线、记忆认识的守卫、80 码内穿过、出城的一圈守卫）。
`longmove/tests/test_http.py`：`danger_sightings` 的 roles。
`reviews/review-longmove-npc-danger-20261208.md`：首审。

完整 diff：`git diff fecf498 40714fc`（在 `C:\Users\Administrator\Desktop\wow-lm-npc`）。

</details>

**Verdict**: APPROVED with suggestions
