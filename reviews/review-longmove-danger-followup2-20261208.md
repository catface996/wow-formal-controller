# 长途移动高等级怪：复审修正（bcf1cc0）的二次复审

bcf1cc0 处理上一轮复审（`review-longmove-danger-followup-20261208.md`，NEEDS_CHANGES）。两个阻塞问题都修好了：只有离主力 120 码（`LOCAL_YD`）以内的地点才按"已经在范围里"判断，NPC 查询的 limit 提到 5000。另外加了走路时的 NPC 检查（最近 30 秒见过的记忆位置当成视野里的怪），按 `stop_short_yd` 截短第一轮 path_plan 的路线，停下说明每个名字只留一条，种子脚本能分辨旧版服务的 404。worktree 里 214 个测试全部通过。

**Watch for：** "最近 30 秒"检查对普通怪也生效。一只高 5 级以上的怪被打死后，它会从记录的 `mobs` 里消失，但最后的位置在 30 秒内仍算"在视野里"。战斗结束后如果不需要休息，接着走就会在尸体前停下（机制已模拟 confirmed，实际发生 likely）。截短是从 path_plan 路线的最后一点往回量的。最后一段步行被分成 truncated 的几段、或者 partial 时，这个点并不是终点，于是这一段最后 `stop_short_yd` 码不检查。模拟里带 `stop_short_yd: 80` 的一趟走到记忆里 Mor'Ladim 30 码处并且到达了，不带时第一次规划就停下（confirmed）。NPC 第一次停下的说明只让带 `ignore_danger`，照做后走路时会因为最近位置再停一次（confirmed）。这几条都不挡上线。

**Verdict**: APPROVED with suggestions

## High-level view

阻塞问题 1：主力站在 Samantha 一个地点南边 30 码，路线从她另外 4 个地点各 5 码处经过，现在在 (-11390, -293) 命中。用种子数据重算 Mor'Ladim：从两个团灭点往 16 个方向走出去，仍然 0/16 拒绝；从外面穿过巡逻区，16/16 拒绝。阻塞问题 2：对正在运行的采集服务查过，limit 5000 时 553 个 NPC 全部返回，Apothecary Faustin 和 Deathstalker Zraedus 都在；limit 500 时这两个仍然读不到。回答大约 340 KB，用时 22 ms。

走路时的新检查把记忆里 30 秒内见过的位置并进视野列表，这一刻在视野里的名字排除在外（去掉排除会让已有测试失败）。新的误停来自来源不分：被打死的怪的最后位置照样算"在视野里"（likely）。另外 `_danger_path` 没有用这些最近位置，所以一个 NPC 先在规划时作为记忆命中，再在走路时作为视野命中，执行者要停两次才看到 `ignore_danger_in_view`（confirmed）。

`cut_short` 只对规划到终点（complete）的路线是对的。truncated 和 partial 的路线没有到终点，walker 会一直走到路线最后一点，截掉的那一段就成了记忆检查的盲区（confirmed）。上一轮第 3 条的另一半仍然没改：最后一段不从主力出发时，start 仍按画到完整终点的直线检查（confirmed）。

`_one_per_name` 在同名时选视野那条，选法没错。但测试只直接调用了这个函数，把 `_danger_path` 里对它的调用去掉，214 个测试仍然全部通过（confirmed）。

种子脚本对旧版服务的 404 放行，现在 8772 回的就是 404，上线计划可以走通。服务停着时这台机器上反而写不了，因为探测先超时（confirmed）。README 75 行仍写着"服务停着的时候跑""停 longmove → 跑种子 → 启 longmove"。

其余没有发现退步。`danger_end_yd` 或 `danger_path_yd` 设成超过 120（配置允许到 300 和 200）时，`hits` 会因为 `min(near)` 拿到空列表而抛 ValueError，默认值 60 和 40 碰不到（confirmed）。上一轮第 8 条（`{"entries": null}` 这类内容坏的文件不留底就被覆盖）没有处理，`live.load_danger` 367–383 行没变。上线计划可行：main（1b5eeee）是 bcf1cc0 的祖先，可以快进；合并只改 longmove/、scripts/、reviews/。主目录里未提交的 route/ 改动是 12-05 写的，现在的 longmove 进程 12-08 00:23 启动时已经加载了它们，所以重启不会多带进新的 route 代码。我查的时候正在走一趟（phase moving，去 node:Astranaar），要等它结束。主目录还没有 `data/longmove/danger.json`，由种子脚本创建。

<details>
<summary>Issues (8)</summary>

1. **打死的怪 30 秒内仍算在视野里** — `Memory.recent` 不分来源，死掉的普通怪最后的位置让接着走的一趟在尸体前停下（likely）。只对 NPC 条目用最近位置（给 npc 查询读到的条目打标记，或者由 walker 保留最近一次读到的 NPC 列表）。
2. **NPC 停两次** — `_danger_path` 的视野部分不含最近位置，第一次停下的说明只提 `ignore_danger`（confirmed）。在 `_danger_path` 的 `live_hits` 里并进同样的最近位置。
3. **truncated / partial 路线被截短** — `cut_short` 按 `path[-1]` 截，路线没到终点时截掉的是要走的路（confirmed）。只在 `w["final"]` 时截，或者像 `_arrived` 一样按到 `w["target"]` 的距离截；补一个 truncated 加 `stop_short_yd` 的测试。
4. **start 最后一段的直线仍画到完整终点** — 上一轮第 3 条的另一半，`_danger_start` 492 行起的循环用的是 `[a, b]`（confirmed）。最后一段步行画到 `ep`。
5. **`_danger_path` 里的去重没有测试** — 去掉调用后测试全部通过（confirmed）。加一个经过 walker 的测试：同一只怪既在记忆里又在视野里，停下说明带 `ignore_danger_in_view`。
6. **种子探测的 timeout 太短，README 顺序过时** — 服务停着时探测得到超时，脚本拒绝写（confirmed）。timeout 提到 5 秒；README 75 行改成这次的上线顺序。
7. **半径超过 `LOCAL_YD` 时抛错** — 非默认配置下 `min(near)` 拿到空列表（confirmed）。近处阈值用 `max(LOCAL_YD, radius)`，或者 `near` 为空时按路线判断。
8. **内容坏的记忆文件仍被悄悄覆盖** — 上一轮第 8 条没有处理（confirmed）。`entries` 不是列表、或读进来的条目比文件里少时，同样留一份 `.bad` 并记 `danger_error`。

</details>

<details>
<summary>Details</summary>

### 打死的怪在 30 秒内仍算"在视野里"

`Memory.recent`（danger.py 195–201）返回这张图上所有 30 秒内见过的位置，不管这个位置来自记录的 `mobs` 还是采集缓存。记录只保留活着的生物（`collector/record.py` 136 行），所以一只怪死了，名字就不再出现在 `named` 里，`_danger_ahead`（engine.py 549 行）会把它最后的几个位置当成视野里的怪。用测试替身模拟（`LONG`，主力 28 级）：一只 33 级的 Plains Creeper 在主力前方 25 码，主力进入战斗；3 轮后怪从 `mobs` 里消失，主力离开战斗。如果战斗再持续 5 秒或 25 秒才结束，接着走就停下："前方有高等级怪：Plains Creeper…离路线 5 码、离主力 14 码"。持续 35 秒的话照常走。实际从战斗结束到接着走，中间有 3 秒的 `calm_s`；只有血量低于 70% 或治疗蓝量低于 60% 时才休息；拾取最多 30 秒。所以走得快的时候会落在这 30 秒里。

这个检查本来是为 NPC 加的，记录里从来没有 NPC。普通怪活着时就在记录的 `mobs` 里，死了就消失，这本身已经是最准的信号，所以最近位置只给 NPC 用就够了。

### NPC 要停两次

`_danger_path`（511–529）的视野部分只看 `v["mobs"]`。模拟：Samantha 在 (250, 15)，缓存里一直见得到她。第一次停在规划时，说明是"…离路线 15 码；…确实要去就带 ignore_danger: ["Samantha Swifthoof"] 重新出发"。照做以后，走到 119 码处又停下，这次说明写的是"离主力 132 码…ignore_danger_in_view: true"。上一轮第 5 条描述的就是这种停两次的情况，现在换成了 NPC。

### truncated 和 partial 路线的截短

`_danger_path` 520–521 行只要是最后一段步行就截短。但 `_plan_walk`（1965–1970）在 truncated 和 partial 时 `final` 为 False，`path[-1]` 是这一段路线的终点，不是这趟移动的终点；而 `_arrived`（1796–1805）量的是到 `w["target"]` 的距离。模拟：从 0 走到 600，path_plan 每次最多给 250 码（truncated），记忆里 Mor'Ladim 在 (230, 30)。不带 `stop_short_yd` 时，第一次规划就停下（"离路线 30 码"）。带 `stop_short_yd: 80` 时，170–250 这一段被截掉了，主力走到离它 30 码处。从 (250, 0) 开始的下一次规划又把主力算成"已经在范围里"，只看终点，最后这一趟顺利"到达"。我在临时副本里给截短加上 `final` 条件，214 个测试仍然全部通过。

### 种子脚本的探测

37–47 行的判断：404 放行，其他 HTTP 错误拒绝，连接被拒绝放行，超时拒绝。实测：`127.0.0.1:8772` 回 404 用了 0.01 秒。没人监听的 `127.0.0.1:8799`，timeout 为 2 时报 `TimeoutError`（用时 2.02 秒），timeout 为 6 时报 `ConnectionRefusedError`（也是 2.02 秒）。Windows 收到拒绝后还会重试几次才报错，所以服务停着时总是落进"判断不了"。

</details>

<details>
<summary>File map</summary>

- `longmove/danger.py`：`LOCAL_YD`，`hits` 把地点分成近处和远处，`cut_short`，`Memory.recent`。
- `longmove/engine.py`：`DANGER_RECENT_S`，`_one_per_name`，`_danger_path` 截短并去重，`_danger_ahead` 并进最近位置，`_plan_walk` 传 `seg`。
- `longmove/live.py`：`SIGHTINGS_LIMIT` 5000。
- `longmove/__main__.py`：退出时 `flush_danger` 挪到 `flush_notify` 前面。
- `scripts/seed_longmove_danger.py`：探测分辨 404、连接被拒绝、其他错误。
- `longmove/README.md`：在里面穿过去的代价、走路时看 NPC。
- `longmove/tests/test_danger.py`、`test_engine.py`：远处地点、最近见过的 NPC、截短、去重。
- `reviews/review-longmove-danger-followup-20261208.md`：上一轮复审。

完整差异：`git diff 1f17d07 bcf1cc0`

</details>

**Verdict**: APPROVED with suggestions
