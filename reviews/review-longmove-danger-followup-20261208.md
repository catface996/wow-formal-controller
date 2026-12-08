# 长途移动高等级怪：审查修正（29ae8e4）和敌对 NPC（1f17d07）复审

29ae8e4 逐条处理了上一轮审查（`review-longmove-danger-20261208.md`，NEEDS_CHANGES，11 条），核心是把 `Memory.hits` 改成按怪判断：主力已在某只怪的范围里时只看终点。1f17d07（分支 lm-danger-npc，worktree `wow-lm-danger2`）在它上面加了一个来源：每 15 秒读采集服务的 `/api/sightings`，把视野缓存里的敌对怪、缓存和名录（atlas）里能攻击的敌对 NPC 记进同一份记忆，起因是荆棘谷路边 40 级的 Samantha Swifthoof，NPC 从不出现在记录的 `mobs` 里。阻塞问题 1 在 Mor'Ladim 的情形里修好了：用种子数据重算，从两个团灭点往 16 个方向走出去，现在一个都不拒绝（原来是 16/16 和 11/16），从外面穿过巡逻区的 16 条路线全部拒绝。两个 worktree 的测试都通过（205 个和 208 个）。

**Watch for：** "主力已经在范围里"是按名字、在整块大陆上判断的：主力离某个名字的任何一个地点 40 码以内，这个名字其余所有地点在这次检查里都只看终点（confirmed）。Samantha 在名录里有 5 个地点、跨 464 码，主力站在其中一个旁边时，一条从另外 4 个地点各 5 码处经过的路线不会被拦住，而 NPC 不进视野检查，没有别的检查兜底（confirmed，已模拟）。1f17d07 读 NPC 时 `limit: 500` 在本地过滤敌对之前就截断了；名录现在有 528 个 NPC，暮色森林两个 40 级的敌对 NPC（Apothecary Faustin、Deathstalker Zraedus）排在第 525、526 位，永远读不到（confirmed，对正在运行的采集服务查过）。第 5 条只修了 start：带 `stop_short_yd` 时 start 通过，第一轮 path_plan 仍按完整终点检查，这一趟照样在第一步之前停下（confirmed，已模拟）。上线计划有时序问题：longmove 退出后控制台最多 5 秒就重新启动它，"停 → 跑种子 → 启动"中间几乎没有窗口（confirmed，`heal-guard-app/main.js` 718–722）。

**Verdict**: NEEDS_CHANGES

## High-level view

逐条看：第 1 条在 Mor'Ladim 的情形里修好了，但带出了下面按名字判断的新问题；第 2、3、4 条修好了；第 5 条只修了 start；第 6 条修好了，第 7 条只覆盖外层形状不对的文件；第 8 条的探测把 HTTP 错误当成"没在运行"；第 9 条修好了，但写记忆排在发通知之后；第 10 条在同一只怪两条命中时不起作用；第 11 条说的变异结果，我复测对不上。

用户问的 Mor'Ladim 三种情形：从外面走进巡逻区，16 条穿过中心的路线全部拒绝；终点在巡逻区里，主力在外面时按 60 码拒绝，主力在里面时终点比它现在更靠近才拒绝，离某个地点 20 码以内的终点基本都被拒绝；主力在里面、路线穿过整个巡逻区，记忆不拦，只剩视野检查。最后这一种是上一轮建议这条规则时就写明的代价，README 的"做不到的"里还没有写。去掉外面的"近 5 码"规则是对的：主力离所有地点都超过半径时，路线进到半径以内本身就是在靠近，两条规则只在主力离地点 40–45 码、路线横着走的一小段上有差别。

新问题是"在范围里"的范围太大。记忆按"地图|名字"存，地图是大陆（0 是整个东部王国），主力离一个名字的某个地点 40 码以内，这个名字在整块大陆上的所有地点就都只按终点判断。这对独一只、8 个地点都在 120 码以内的 Mor'Ladim 正合适；对有很多只的怪（Plains Creeper、Sky Shadow）和会沿路走动的 Samantha，等于站在一只旁边时记忆对这一种怪失明。start 检查飞行之后那几段步行时，也用主力现在的位置判断"在不在里面"。只对离主力 120 码以内的地点用"只看终点"、其余照旧按路线判断，就能补上，而且两个团灭点往外走仍然一条都不拒绝。

停下说明在同一只怪既在记忆里又在视野里时出错。这是常态，因为视野里的怪当轮就被记住。排在前面的是记忆那条，说明只让带 `ignore_danger`，也不写离主力多远；执行者照做后会因为视野那条再停一次，第二次才看到 `ignore_danger_in_view`。

`stop_short_yd` 只在 start 生效。走路时 path_plan 总是规划到完整终点，`_danger_path` 检查的就是这条完整路线，所以终点后 20 码的怪照样让这一趟停下；最后一段不从主力出发时，start 也仍按画到完整终点的直线检查。

1f17d07 让 NPC 进了记忆，但记忆只在 start 和每次 path_plan 时被查。走路时的前方检查只看记录的 `mobs`，NPC 永远不在里面：规划时 Samantha 在别处、走到一半她沿路过来，下一次规划之前没有任何检查。读 NPC 的查询先按最新排序截到 500 条再在本地过滤敌对，名录一过 500 条，最久没见过的敌对 NPC 就读不到，现在已经丢了两个。

坏文件和上线：一个 JSON 对象里 `entries` 是 null 或条目全坏时，仍然当成空记忆，不留底、不记日志，下次保存就被覆盖。种子脚本的探测把 HTTP 错误和超时都当成"没在运行"，现在运行的旧版 longmove 对 `/api/longmove/danger` 回 404，探测就会放行。控制台 5 秒内会重启 longmove，所以种子要在停服务之前跑。

我在临时副本里对 29ae8e4 的新代码做了 11 处变异，除去一处等价变异，有 9 处改掉后 205 个测试仍然全部通过，其中包括"在范围里"的边界。

<details>
<summary>Issues (11)</summary>

1. **按名字判断"在范围里"（阻塞）** — 主力离一个名字的任何地点 40 码以内，这个名字在整块大陆上的其他地点都只看终点，有很多只的怪和会走动的 NPC 因此失明；Samantha 的 5 个地点跨 464 码，又不在视野检查里（confirmed）。只对离主力 120 码以内的地点用"只看终点"，其余照旧按路线判断（start 的后几段也就不再受主力位置影响），并加一个"同名两个地点相距 200 码以上"的测试。
2. **NPC 查询先截断再过滤（阻塞）** — `danger_sightings` 的 `limit: 500` 在本地过滤敌对之前生效，528 个 NPC 里最旧的两个 40 级敌对 NPC 读不到（confirmed）。把 limit 提到采集的 `MAX_LIMIT`（5000），并加一个条目多于 limit 的测试。
3. **stop_short_yd 只修了 start** — 第一轮 path_plan 按完整终点检查，终点后 20 码的怪仍让这一趟停下；最后一段不从主力出发时，start 仍按画到完整终点的直线拒绝（confirmed）。最后一段的路线检查截到真正停下的位置，start 最后一段的直线也只画到 `ep`；测试要让 walker 真的走到停下。
4. **走路时不看 NPC** — 前方检查只用记录的 `mobs`，NPC 只在 start 和 path_plan 时被查（confirmed）。把 `_learn_sightings` 读到的、最近半分钟内在缓存里见过的敌对 NPC 也交给 `_danger_ahead` 和 `_danger_path` 的视野部分。
5. **同一只怪两条命中时的说明** — 记忆那条排在前面，说明不提 `ignore_danger_in_view`、不写离主力距离，执行者要多停一次（confirmed）。同名里有视野命中时用视野那条写说明。
6. **种子脚本把 HTTP 错误当成没在运行** — `HTTPError` 和超时都是 `OSError`，404、500、慢回答都会放行写文件（confirmed）。只有连接被拒绝才算没在运行，其余一律拒绝，除非 `--force`。
7. **上线顺序** — 控制台 5 秒内就重启 longmove，"停 → 种子 → 启动"没有窗口（confirmed）。改成：合并 → 旧版还在运行时跑种子（先 `--dry-run`）→ 等当前这趟移动结束后停 longmove，由控制台用新代码启动 → 查 `/api/longmove/danger`。
8. **内容坏的文件仍被悄悄覆盖** — `{"entries": null}` 这类对象、条目全坏的对象不留底、不记日志（confirmed）。`entries` 不是列表、或者读进来的条目比文件里少时，同样留一份 `.bad` 并记 `danger_error`。
9. **退出时先发通知再写记忆** — `flush_danger` 排在最多约 35 秒的 `flush_notify` 之后，控制台退出时只等 3 秒就杀进程（confirmed）。把 `flush_danger` 挪到 `flush_notify` 前面。
10. **README 没写"在里面穿过去"这条代价** — 主力已在范围里时，穿过整个巡逻区的路线只有视野检查，NPC 连视野检查也没有（confirmed）。写进"做不到的"。
11. **测试缺口** — 9 处变异存活（confirmed）。至少补上：调用 `flush_danger` 并检查写出、读取失败时的 `danger_error`、说明按名字去重、主力离步行起点几码时仍跳过直线、主力离地点 45 码穿过巡逻区被拒绝、终点只近 3 码不拒绝、NPC 读取恢复后再出错会再记一条。

</details>

<details>
<summary>Details</summary>

### 用种子数据重算 Mor'Ladim 的三种情形

种子脚本从 module 2 日志学到的 8 个地点（只读重算，没有写文件），相对 00:31 团灭点 P（-10455.1, 404.4）是 (+27,+26)、(-42,-7)、(-41,-34)、(-33,-57)、(-11,+33)、(+50,-58)、(+45,-20)、(+75,-12)，离 P 35–77 码，整条轨迹跨 118 码。新判断在 `danger.py` 138–146 行：主力离最近地点不超过半径时，只比较终点和主力各自离最近地点的距离，终点近 `APPROACH_YD`（5 码）以上才算。

从 P（离最近地点 35 码）和 00:41 团灭点 Q（-10388.9, 413.7，23 码）各往 16 个方向走 300 码，现在都是 0/16 拒绝，a0466d6 是 16/16 和 11/16。从轨迹中心外 150 码出发、穿过中心走到对面 150 码，16/16 拒绝；只走到中心外 70 码，同样 16/16 拒绝。主力在里面、终点也在里面时，取离某个地点 20 码以内的 370 个格点当终点：主力在 P 时全部拒绝，在 Q 时拒绝 323 个，在西边离地点 38 码处时全部拒绝。

代价出在主力刚好在 40 码范围边上时。从中心往 16 个方向找到离最近地点 38 码的位置，从那里穿过中心走到对面 300 码，16 条全部放行，路线离某些地点 0 码。这时只剩 `_danger_path` 和 `_danger_ahead` 的视野检查，而且要他此刻正在五个人的视野里。README 76 行起的"做不到的"只写了"绕开"和视野外的怪，没有这一条。

### "在范围里"按名字、按大陆判断

`d_here` 取的是这个名字所有地点里离主力最近的一个，`e["map"]` 是大陆编号，所以"在范围里"一旦成立，就对这个名字在整块大陆上的全部地点生效。

Samantha Swifthoof 在 `data/atlas.json` 里有 5 条记录，经 `Memory.learn` 合并后是 5 个地点：(-11688,-36)、(-11684,-228)、(-11635,-260)、(-11390,-293)、(-11365,-369)，跨 464 码。主力站在 (-11688,-36) 南边 30 码，路线依次从另外 4 个地点各 5 码处经过、终点在最南的地点外 120 码：`hits` 返回空。同一条路线从离她最近地点 80 码处出发，就被拒绝。NPC 不在记录的 `mobs` 里，`_danger_path` 和 `_danger_ahead` 的视野部分都看不到她，记忆就是全部保护。

用 test_engine 的 World 替身走 `LONG`（0 → 400 码）：记忆里一只 33 级 Plains Creeper 在 (300, 10)，第一轮规划就停下（"规划的路线上有高等级怪：Plains Creeper…离路线 10 码"）；给同名再加一个离主力 30 码的地点 (10, 28)，40 秒后主力还在走、已到 280 码，会从那只的 10 码处经过。start 检查后几段也一样：计划是"步行 0→100、飞到 2000、步行 2000→2400"，记忆里只有 (2200, 10) 时第 3 段被拒绝；加上离主力 30 码的 (10, 28) 就不拒绝了，因为 `_danger_start` 463 行对同图的后几段传的是主力现在的位置。第 3 段起步时 `_danger_path` 会用落地点重新判断，所以这一例最后是落地后停下，而不是 start 时拒绝。

建议只对主力附近的地点用"只看终点"：

```python
local = [q for q in e["pts"] if d2(q, here) <= LOCAL_YD]       # 例如 120 码
d_here = min((d2(q, here) for q in local), default=None)
if d_here is not None and d_here <= radius:                    # 在它这一片的范围里
    deeper = min(d2(q, pts[-1]) for q in local) < d_here - APPROACH_YD
    farther = [q for q in e["pts"] if d2(q, here) > LOCAL_YD]  # 同名的远处地点照旧按路线判断
    hit = deeper or any(line_d2(q, pts) <= radius for q in farther)
```

用种子数据试过 LOCAL_YD 取 80、100、120：从 P 往外走都是 0/16 拒绝；从 Q 往外走分别拒绝 5、3、0 条；从边上穿过巡逻区的 16 条，三种取值都拦下 7 条。取 120 不影响两个团灭点往外走，又能拦住 Samantha 的情形和同名的远处地点。

### stop_short_yd：start 放行，第一轮规划又停下

`_danger_start` 445–448 行把终点沿最后一段往回挪了 `stop_short_yd`，`test_the_end_where_it_stops_short` 只检查 start 的回答。走路时 `w["target"]` 是完整终点（engine.py 1688 行），`_plan_walk` 向它规划，1932 行的 `_danger_path` 检查的是到完整终点的整条路线；`_arrived`（1752–1761）只是在离终点 `stop_short_yd` 以内时提前结束。用替身模拟：`LONG`、Mor'Ladim 在 (420, 0)、`stop_short_yd: 80`，start 返回 ok，3 秒后停下，原因"规划的路线上有高等级怪：Mor'Ladim…离路线 20 码"，主力一步没走；它本来要停在 320 码处，离这只怪 100 码。同样的终点放在第 2 段（不从主力出发），start 直接拒绝："第 2 段步行路线上有高等级怪"，因为 464 行检查的是到完整终点的 `[a, b]`。

### 同一只怪既在记忆里又在视野里时的说明

`_danger_path` 先放记忆的命中、再放视野的命中，按 `yd` 稳定排序；视野里的怪当轮就被记住，两条的 `yd` 往往相同，排在前面的就是记忆那条。模拟：Mor'Ladim 在视野里、离路线 30 码，停下说明是"…离路线 30 码；…确实要去就带 ignore_danger: ["Mor'Ladim"] 重新出发"，没有离主力的距离。照它带上 `ignore_danger` 重新出发，又停一次，这次才写"离主力 202 码…ignore_danger_in_view: true"。`_danger_text`（417–428）按名字去重时，同名里只要有一条 `in_view`，就该用那一条。

### 1f17d07：敌对 NPC 进记忆

`live.danger_sightings`（wow-lm-danger2 的 live.py 345–365）查两次 `/api/sightings`：`mob_hostile` 和 `npc&atlas=1`，各 `limit: 500`。采集那边（`collector/sightings.py` 的 `query`）先把缓存和名录合在一起按 `last_seen` 从新到旧排序，再截到 limit；敌对、能攻击的过滤在 longmove 这边做。对正在运行的采集服务查过：`category=npc&alive=1&atlas=1&limit=500` 的 total 是 528、count 500，敌对的只剩 Samantha 和 Braug Dimspirit；limit 改成 5000 后多出 Apothecary Faustin（40）和 Deathstalker Zraedus（40），都在暮色森林 (-10351, -1528) 附近，队伍现在 28 级。名录只会越来越大，被截掉的总是最久没见过的那些，也就是最可能在别的区域、等队伍过去时才用得上的那些。

`_learn_sightings`（engine.py 420–440）只往记忆里写。走路时的 `_danger_ahead`（516–536）只用 `v["mobs"]`，所以 NPC 只在 start 和每次 path_plan 时被检查。Samantha 的 5 个地点说明她会沿路走：路线规划时她不在附近，走到一半她出现在缓存里，记忆每 15 秒会多一个地点，但直到下一次规划都没有检查会用它。`_learn_sightings` 已经每 15 秒拿到她的位置，留一份最近半分钟内来自缓存（`source: cache`）的敌对 NPC，并入 `_danger_ahead` 的视野列表就行。

测试没有覆盖条目多于 limit 的情况，也没有覆盖"出错、恢复、再出错"时第二次会不会再记一条。

### 坏文件、种子脚本和上线顺序

`live.load_danger`（29ae8e4 的 live.py 343–359）只在文件不是 JSON 或不是对象时留底并抛错。`{"entries": null}`、`{"entries": {...}}`、条目全部读不懂的对象会原样返回，`Memory` 把它当成空记忆，`_load_danger` 不记日志，下一次保存就覆盖，这正是上一轮第 7 条描述的结果。

种子脚本 35–40 行只要 `urlopen` 抛 `OSError` 就继续写。`urllib.error.HTTPError` 和超时都是 `OSError` 的子类，所以服务回 404、500 或者 2 秒内没回答，都算"没在运行"。现在主目录跑的是 1b5eeee 的旧版 longmove（`GET /api/longmove/danger` 回 404），探测会放行；旧版不读写 danger.json，这次放行没有坏处，但新版出错回 500 时一样会放行。

控制台（`heal-guard-app/main.js` 718–722）每 5 秒检查一次，longmove 退出、且离上次启动超过 30 秒就重新启动它。所以"停 longmove → 跑种子 → 让控制台启动"之间最多 5 秒。新版起来以后探测会拒绝写；带 `--force` 写进去，运行中的新版第一次学到东西就立即保存（`danger_saved_t` 从 0 开始），用自己的记忆覆盖种子。1f17d07 每 15 秒读名录，Samantha 一定会让它在启动后几秒内保存。可行的顺序：在主目录合并（main 现在是 1b5eeee，可以快进到 1f17d07）；趁旧版还在运行，先 `python scripts/seed_longmove_danger.py --dry-run` 看结果，再不带参数跑一次（旧版回 404，探测会放行）；然后停 longmove，让控制台用新代码启动；最后 `GET /api/longmove/danger` 确认 Mor'Ladim 有 8 个地点、`counts_now` 为 true，日志里没有 `danger_error`。我查的时候 longmove 正在执行一趟移动（phase moving），停服务会中断它，要等它结束。

`__main__.py` 203–205 行先 `flush_notify` 再 `flush_danger`。有通知没发出去时，`flush_notify` 最多要 3 次 orca 调用乘 `notify_timeout_s`（10 秒）再加 5 秒；控制台退出时（main.js 441–442）只等 3 秒就杀进程，最后不到 30 秒学到的记忆就丢了。`flush_danger` 只写一个本地文件，放在前面没有代价。

### 测试：变异后仍然通过的地方

在 `%TEMP%` 的副本里（worktree 没动）对 29ae8e4 做了 11 处变异，每处都跑完整的 205 个测试。去掉停下说明里的 `ignore_danger_in_view` 提示会让测试失败。下列 9 处改掉后全部通过：`flush_danger` 什么都不做；`__main__` 不调用 `flush_danger`；读取失败时不记 `danger_error`；停下说明不按名字去重；`START_AT_MAIN_YD` 改成 0（测试里主力正好站在步行起点上）；`stop_short_yd` 不再要求最后一段是步行；"在范围里"的边界改成半径减 15 或加 20；"更深"的 5 码余量改成 0。去掉 `d_end <= radius` 也通过，但那是等价变异（`d_here <= radius` 加上 `d_end < d_here - 5` 已经推出它）。边界那两处和安全直接相关：改成加 20 后，离地点 41–60 码的主力会被当成在里面，穿过巡逻区也不拦，没有测试会发现。

</details>

<details>
<summary>File map</summary>

29ae8e4（worktree `wow-lm-danger`）：

- `longmove/danger.py`：`hits` 按怪判断（在范围里只看终点，外面去掉近 5 码规则）；`entries` 不是列表时不崩；`live_hits` 带 `in_view`。
- `longmove/engine.py`：`_load_danger` 包住构造并记日志；`flush_danger`；`_danger_text` 去重、离主力距离、按命中来源给提示；`_danger_start` 按 `stop_short_yd` 挪终点、跳过从主力出发那段、去掉视野检查；`_view_ignore` 和 start 的 `ignore_danger_in_view`。
- `longmove/http.py`：`ignore_danger_in_view` 校验和传递。
- `longmove/live.py`：`load_danger` 把读不懂的文件复制成 `danger.bad-<时间>.json` 再抛错。
- `longmove/__main__.py`：退出时 `flush_danger`。
- `scripts/seed_longmove_danger.py`：探测 8772、`--force`、临时文件加 `os.replace`。
- `longmove/README.md`、`longmove/tests/`：说明和测试；`reviews/review-longmove-danger-20261208.md`：上一轮审查。

1f17d07（worktree `wow-lm-danger2`）：

- `longmove/live.py`：`danger_sightings`（缓存的敌对怪、缓存和名录的敌对 NPC，按地图）。
- `longmove/engine.py`：`_learn_sightings` 每 15 秒读一次、出错只记一条。
- `longmove/danger.py`：`learn` 用条目自带的 `t`。
- `longmove/README.md`、`longmove/tests/test_engine.py`、`test_http.py`：说明和测试。

完整差异：`git diff a0466d6 29ae8e4`（wow-lm-danger），`git -C ../wow-lm-danger2 diff 29ae8e4 1f17d07`

</details>

**Verdict**: NEEDS_CHANGES
