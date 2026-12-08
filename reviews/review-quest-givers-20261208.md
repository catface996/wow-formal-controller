# 任务 NPC：每人的 NPC 视野和 `GET /api/quests/givers`（c894486）

Supervisor 的要求：把每个任务 NPC 对每个成员的 quest_status 带时间记进视野缓存，再加一个只读接口，按区域或距离列出对至少一个成员可接的 NPC。c894486 在采集里加了一次只看 NPC 的 `look`（`QUEST_LOOK_ARGS`：`kinds ["npc"]`，40 个，不限 reaction），每轮最多给一个成员，每人每 `quest_look_s`（默认 5 秒）一次，在打、没读到、做宽视野和看包裹的人跳过；回复只进视野缓存和名录，`LOOK_ARGS` 和记录不变。`_merge` 让同一轮里离得远的成员的标记也进名录，`Sightings.quest_givers` 把缓存和名录合成一个 NPC 一条，由 `GET /api/quests/givers` 返回。三套测试都过（collector 136、decide 524、longmove 242），实现者对覆盖率低的诊断我用在线数据复核过。10:15 Tarren Mill Deathguard 那次团灭之后，Supervisor 又要求这个 `look` 兼做敌对 NPC 的预警：每个不在战斗中的成员至少每 5 秒一次，走路时也要有。

**Watch for：** 合并只按名录的位置规则（同种类编号、同地图、30 码内），没有按 id。会走动的任务 NPC 在名录里有好几条同 id 的记录（今天名录里有 15 个，如 Watcher Ladimore、Crier Goodman、Ol' Emma，各 2–6 条），接口把它们列成多条；成员在新位置接了任务后，旧位置那条记录的 `available` 不会被替换，接口照样说这个 NPC 对他可接（confirmed，模拟复现）。每人"至少每 5 秒一次"不成立：一轮一次、轮流来，今天每分钟 57–60 轮，所以每人间隔 5 轮，也就是 5.0–5.3 秒；慢轮次之后轮转会错位，模拟里最长 17–20 秒（confirmed，代码和模拟）。合并规则里的 30 码限制、"名录的标记比缓存新"这一方向和调用顺序都没有测试守着，我做的 18 个变异有 6 个改完后测试全过（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

覆盖率的诊断成立。"664 个里 13 个"数的是 `state.quest_status`，而名录条目（`_atlas_item`）根本不带这个字段。按 `marker_hint` 数，今天 09:51 存的名录（636 条）里 454 条有标记，其中 391 条五个人都有，20 / 15 / 12 / 16 条只有 1 / 2 / 3 / 4 个人的；标记年龄中位数 5.7 小时，最老 53 小时。缺口在"每个人"和"新不新"，不在有没有。

守护读的记录不受影响：进 `record.build_record` 的只有每人的 `look`，测试比过开和关各 5 轮的记录；一个人一轮最多三个调用，和宽视野那个人一样。代价在时间上：一轮要等所有人回来才写记录，以前每轮通常只有宽视野那个人连发三个调用，现在多了一个，多等多久没有量过。longmove 的 `danger_sightings` 读缓存的 `npc` 类，所以敌对 NPC 会更常进入走路的危险检查，这正是新的预警要求要的。

预警这一面，敌对 NPC 覆盖到了：`QUEST_LOOK_ARGS` 和宽视野一样没有 reaction 和 alive 过滤（Deathguard 就是宽视野带回来的），回复走同一条路进缓存，带 `category: "npc"`、`state.kind`、`state.reaction`、`pos`、`map`、`zone`、`last_seen`。走路不跳过，只有在打、被打和没读到才跳过。节奏不够：五个人一轮一个，每人最快 5 轮一次，轮次比 1 秒长就超过 5 秒，慢轮次后还会错位多等一整圈。

标记在缓存和名录里都按人替换，`seen_t` 留着，但替换只发生在同一条名录记录里。`quest_givers` 按 `atlas.note` 的位置规则合并，管住了服务器重启后 id 变了的情况，却丢掉了 `query(atlas="also")` 用的 id 规则，走动的 NPC 因此多出几条、旧标记留着。用今天的名录副本跑，五种状态全选时 454 条里有 17 个 NPC 多出 47 条；只看 `available` 今天还没有重复，下一次有人在走动的 NPC 那里接任务就会有。

接口只加不改：旧路径没动，`start()` 的 `members=None` 加在最后；13 种怪参数在进程内试过，都是 400，没有 500。

<details>
<summary>Issues (7)</summary>

1. **走动的任务 NPC 重复、旧标记不替换** — `quest_givers` 只按位置合并，同 id 的多条名录记录各成一条，旧那条的 `available` 一直留着。先按 id 把名录记录折成一条（最新记录的位置，每人取最新标记），缓存条目先找同 id 的，再退回 30 码规则；README 和 docstring 跟着改，加走动 NPC 的测试。
2. **每人 5 秒一次的预警节奏不成立** — 一轮一个、轮流指针、跳过宽视野的人，间隔至少 5 轮，慢轮次后可到 17–20 秒。改成最久没看的人先来、一轮最多两个、`quest_look_s` 3，再决定慢轮次后还跳不跳；加多轮的节奏测试。
3. **合并规则缺测试** — 去掉 30 码限制，或去掉"名录标记更新时用名录的"，测试全过。加同种类编号相距 60 码的两个 NPC 各成一条、名录标记比缓存新时用名录的两个测试。
4. **敌对 NPC 进缓存没有测试** — 测试里只看 NPC 的 `look` 已经带了一个敌对 NPC，但只断言它不进记录。再断言它在缓存里是 `npc`、`reaction: "hostile"`、`last_seen` 是这一轮。
5. **调用顺序缺测试** — 把只看 NPC 的 `look` 挪到 `status` 前面，测试全过；这个顺序保护着会话断开那一轮的 `status`。加一个断言调用顺序、并让它抛非 ToolError 后 `status` 仍读到的测试。
6. **记录延迟没量过** — 上线后对比每分钟统计的 `round_ms_avg` / `round_ms_max` / `timeouts`，明显变慢就调大 `quest_look_s`，或者让这一轮不等它。
7. **半个周期的提前量缺测试** — 去掉 `- self.poll_s / 2` 测试全过；加一个上次在 4.6 秒前（`quest_look_s` 5）仍然轮到的断言。

</details>

<details>
<summary>Details</summary>

## 一轮里只看 NPC 的 look 排在哪

```
round(t0)
  wide  = names[wide_turn % 5]                 每轮一个人，轮流
  bag   = bags_due(skip=(wide,))               每人 bags_s 一次
  quest = quest_due(skip=(wide, bag))          每人 quest_look_s 一次，一轮最多一个
  每个没在忙的人：look ─ status ─ [wide look | NPC look | inventory]   最多三个调用
  wait(所有人, 2 s)
  build_record(每人的 look)  →  snapshot.write   ← 守护读的记录
  feed_sightings(look + wide + NPC look)           ← 只进缓存和名录
```

顺序有讲究。`read_one` 遇到会话断开这种非 ToolError 的异常会丢掉会话并 `break`（`runner.py:316–319`），后面的调用都不发了。只看 NPC 的 `look` 排在 `status` 后面，它出事时这一轮的 `status`（守护要用的生命和攻击者）已经读到了；排在前面的话，`status` 就记成失败。这个顺序没有测试守着：把它挪到 `status` 前面，136 个测试全过（变异 M8）。

延迟的机制是确定的：`wait(list(futs.values()), timeout=deadline)`（`runner.py:352`）要等所有人，记录在那之后才建。只看 NPC 的 `look` 本身要多久，这次评审不调用游戏，没法量。今天 09:56–10:03 的八条每分钟统计是 `calls_per_s` 10.43–10.99、`round_ms_avg` 200–568、`round_ms_max` 1063–1380、`timeouts` 0，上线后可以直接拿来对比。

## 预警的节奏

`quest_due`（`runner.py:227–246`）一轮最多给一个人，按 `quest_turn` 指针轮流，跳过宽视野和看包裹的人，上一轮慢过截止时间一半（1 秒）时整轮不发。五个人一轮一个，每人最快 5 轮一次。今天每分钟 57–60 轮（`wait_next` 在一轮超过 0.7 秒时只留 0.3 秒间隔，轮次会略长于 1 秒），所以稳定时每人间隔 5.0–5.3 秒，从来不会短于 5 秒。

慢轮次之后的那一轮没有只看 NPC 的 `look`，指针不动；下一轮轮到的人如果正好做宽视野，指针跳过他给下一个人，他和宽视野错开的相位就变了，要再等一整圈。我用 `Collector.quest_due` / `bags_due` 本身跑了 3000–6000 轮的模拟（五个人都不在打，`bags_s` 300）：

```
轮次 1.00 s，0% 慢轮次     每人间隔 5.0 s，最长 5.0 s
轮次 1.00 s，3% 慢轮次     平均 5.2 s，最长 17.0 s，9% 的间隔超过 5 s
轮次 1.03 s，0% 慢轮次     平均 5.2 s，最长 7.2 s，全部超过 5 s
轮次 1.03 s，3% 慢轮次     平均 5.3 s，最长 20.6 s，全部超过 5 s
```

一个 11 秒的例子：Owentank 在第 8 轮看过；第 13 轮他到期了，指针却先到 Owenblade；第 14 轮是慢轮次；第 15 轮指针到他，他正做宽视野，跳过；他下一次在第 19 轮。跳过的那一轮他有宽视野，所以把宽视野也算上，每个人两次看到 NPC 的间隔最长 5 轮。但宽视野的 40 个名额要和物件、怪、尸体分，Deathguard 那次就是它带回来的，带回来时队伍已经走进去了。

一轮一个在轮次略长于 1 秒时做不到每人每 5 秒，得允许一轮两个。模拟的结果：

```
最久没看的先来、一轮最多两个、quest_look_s 3、慢轮次照样跳过   平均 3.5 s，最长 7.2 s（3% 慢轮次）/ 10.3 s（10%），+1.4 次/秒
同上，但慢轮次后不跳过                                        平均 3.4 s，最长 5.15 s（一轮），+1.45 次/秒
最久没看的先来、一轮最多两个、quest_look_s 4                   平均 5.15 s，宽视野的跳过把间隔卡在 5 轮
```

`quest_look_s` 4 不够，是因为每个人刚好在自己的宽视野之后一轮看，4 轮后到期那一轮又是他的宽视野，被跳过。`quest_look_s` 3 加一轮最多两个，总调用从今天的 10.4–11.0 次/秒变成约 11.8–12.4 次/秒，有的轮次会有三个人连发三个调用，延迟问题（Issue 6）跟着变重。慢轮次后跳不跳，是在预警和截止时间之间取舍：截止 2 秒，今天最慢的一轮 1.38 秒，只看 NPC 的 `look` 要多久没量过。

## 缓存和名录的合并：走动的 NPC

`quest_givers` 先把名录记录按 `(entry, map)` 分组，再让每个缓存条目拿组里离它最近、30 码以内的那条（`sightings.py:352–370`）：

```python
group = spare.get((c["entry"] ..., c["map"])) or []
best = min(group, key=lambda r: _yd2(r.get("pos"), c["pos"]), default=None)
if best is None or _yd2(best.get("pos"), c["pos"]) > atlas_mod.SAME_YD:
    continue
group.remove(best)
```

没被拿走的名录记录各成一条（`source: "atlas"`）。`atlas.note` 找的是 30 码内的同种类编号记录，找不到就新开一条，所以一个走动的 NPC 两次被看到的地点隔了 30 码以上，就会留下两条 id 相同的记录。今天的名录副本里有 15 个任务 NPC 是这样：Watcher Ladimore、Ol' Emma、John Turner、Watcher Backus 各 6 条，Crier Goodman、Samantha Swifthoof 各 5 条，Bart Tidewater 4 条，Yarlyn Amberstill 3 条，Courier Hammerfall、Nikova Raskol、Lieutenant Valorcall、Stromgarde Cavalryman、Guard Parker 各 2 条，每组只有一个 id。用 worktree 的代码对这份副本跑 `quest_givers`（五种状态全选），454 条里有 17 个 `(entry, map, id)` 多出 47 条。

标记按记录存，成员在新位置看到的新标记只写进新记录，旧记录里他的 `available` 一直留着。在内存里模拟一个走动的任务 NPC（同一个 id）：Owenheal 在 A 点看到 `available`（t=100）；NPC 走了 100 码，Owenheal 在 B 点又看到 `available`（t=1000），接了任务后在 B 点看到 `accepted`（t=1010）。名录这时有两条记录，`quest_givers(now=1010)` 返回一条 `source: "atlas"`、位置 A、`members: ["Owenheal"]`、`available` 910 秒前的条目，而他 0 秒前看到的是 `accepted`；缓存忘掉它以后也一样。这正是需求要省掉的白跑。

实现者特意没用 id 规则（`test_sightings.py:319–327` 的 Redpath：重启后 id 变了，位置还在）。那种情况位置规则管得住，走动的 NPC 要靠 id 规则，两条都需要。改法：在 `quest_givers` 里先把名录记录按 `(id, map)` 折成一条，位置、区域、`last_seen` 和 roles 用 `last_seen` 最新的那条，每个人的标记取 `seen_t` 最新的；缓存条目先找同 id 的折叠记录（距离不限），找不到再用现在的 30 码规则。

```python
folded = {}
for r in self.atlas.records():
    k = (r.get("id"), r.get("map")) if r.get("id") else r["key"]
    f = folded.get(k)
    if f is None:
        folded[k] = r
        continue
    new, old = (r, f) if (r.get("last_seen") or 0) > (f.get("last_seen") or 0) else (f, r)
    hints = dict(old.get("marker_hint") or {})
    for m, h in (new.get("marker_hint") or {}).items():
        if (_num(h.get("seen_t")) or 0) >= (_num((hints.get(m) or {}).get("seen_t")) or 0):
            hints[m] = h
    folded[k] = dict(new, marker_hint=hints)
# spare 用 folded.values() 建；缓存条目：
best = next((r for r in group if r.get("id") == c["id"]), None) or min(group, key=..., default=None)
if best is None or (best.get("id") != c["id"] and _yd2(best.get("pos"), c["pos"]) > atlas_mod.SAME_YD):
    continue
```

种类编号是从 id 里解出来的，同 id 的记录种类编号一定相同；在线数据里同一种类编号的不同刷新点 id 都不同（Auberdine Sentinel 20 条、13 个 id），所以按 id 折叠不会把两个刷新点合在一起。名录文件和 `/api/atlas` 不用动。README 第 194 行"同一个 id 也就是同一个种类编号"和 `sightings.py:331–333` 的 docstring 读起来像是 id 已经算进去了，第 178 行"替换他原来那条"对走动的 NPC 也不成立，改完一起更新。

## 设计取舍

只为任务 NPC 的话，一轮最多一次只看 NPC 的 `look` 是对的：所有到期的人一起发，每 5 秒会有一轮五个人都连发三个调用；把宽视野的种类轮换成只看 NPC 不加调用，但物件、怪和尸体的覆盖少一半，每人也要每 10 轮才看一次 NPC。新的预警要求改变了这个取舍，见上面的节奏一节。`markers` 只列 `member=` / `max_age_s=` 筛过以后算数的标记、没有 `near` 时按 NPC 最后被看到的时间排，这两个选择我同意。不给 `max_age_s` 时 53 小时前的 `available` 也算，要"当前可接"的调用方应该带上它（README 的第一个例子带了 900）。

## 测试

新测试覆盖了采集的轮转、跳过规则、开和关时记录一样、`LOOK_ARGS` 原样、失败不算成员失败、各种关掉的情况和每分钟统计；标记替换、远处成员的标记进名录（两种顺序）、没有 `state.quest_status` 仍算；接口的每个参数、17 种 400 和旧接口的字段。

我做了 18 个单点变异（每次改一处，跑 collector 测试，再 `git checkout --` 还原，跑完 `git status` 干净），12 个被抓住。改完测试仍全过的有：去掉合并的 30 码限制（M4），缓存有标记就不看名录的（M1），只看 NPC 的 `look` 挪到 `status` 前面（M8），去掉间隔判断里的 `- self.poll_s / 2`（M7），`status=` 不转小写（M17），`max_age_s` 放过没有 `seen_t` 的标记（M18），后两个影响很小。M4 存活是因为 `southshore()` 每个 `(entry, map)` 组只有一条名录记录；M1 存活是因为夹具里名录的标记总比缓存的旧。commit 说明里"37 个变异都被抓住"对合并规则和调用顺序不成立。

没有测试的还有：节奏测试都是 1 秒整的时钟、只跑几轮，没有略长于 1 秒的轮次和慢轮次，测不出上面的错位；`test_the_record_and_the_every_round_look_are_unchanged`（`test_runner.py:547`）让只看 NPC 的 `look` 带了一个敌对 NPC（Bandit），只断言它不进记录，没断言它进了缓存。

</details>

<details>
<summary>File map</summary>

`collector/runner.py`：`QUEST_LOOK_ARGS`、`quest_due`、`read_one(with_quest)`、`feed_sightings` 加上 NPC look、统计 `quest_look`，`start_sightings_http` 传 `members`。
`collector/config.py`：`quest_look_s`（5，0–600）。
`collector/sightings.py`：`QUEST_MARKERS`、`_yd2`，`_merge` 让远处成员的标记进名录，`quest_givers`。
`collector/sightings_http.py`：`_finite`、`quest_args`、`/api/quests/givers`，`start(members=)`。
`collector/README.md`：配置表、读取频率、"任务 NPC"一节。
`collector/tests/test_runner.py`：`QuestLook`，Config 测试加 `quest_look_s`。
`collector/tests/test_sightings.py`：`QuestMarkers`、`QuestGivers`、`QuestGiversHttp`、`InTheCollector` 的接线测试。

完整 diff：`git diff 5fab511 c894486`（worktree `C:\Users\Administrator\Desktop\wow-quest-givers`，分支 `quest-givers`）。

</details>

## 结论

1. **中** — `collector/sightings.py:352–370`（还有 `:331–333` 的 docstring、`collector/README.md:178`、`:194`）：合并只按位置规则，走动的任务 NPC 的多条同 id 名录记录各成一条，旧记录的标记不会被替换，成员接了任务后接口仍按旧记录报 `available`（confirmed：今天名录里 15 个这样的 NPC，全状态列表多出 47 条，内存模拟复现）。改法：先按 `(id, map)` 折叠名录记录（最新记录的位置和字段，每人取最新 `seen_t` 的标记），缓存条目先找同 id 的，再退回 30 码规则（见 Details 里的代码）；README 和 docstring 改成"同 id，或同种类编号、同地图、30 码内"；加测试：同 id 的两条名录记录相距 100 码，旧的 `available`、新的 `accepted`，有缓存和没缓存时都只出一条，且不列在 `available` 里。
2. **中** — `collector/runner.py:227–246`、`:337`，`collector/config.py:22`：新的预警要求（每个不在战斗中的成员至少每 5 秒一次）不成立。一轮一个、轮流指针、跳过宽视野的人，每人间隔至少 5 轮，今天的轮次下是 5.0–5.3 秒，慢轮次后可到 17–20 秒（confirmed：代码和模拟）。敌对 NPC 本身覆盖到了：没有 reaction 过滤，进缓存的字段和宽视野一样。改法：`quest_due` 返回最多两个人，按 `quest_tried` 最老的先来（不用 `quest_turn` 指针），`quest_look_s` 默认 3；慢轮次后对不在打的人是否照样发，由 Supervisor 在预警和截止时间之间定（跳过时最长约 7–10 秒，不跳过约 5.15 秒）。README 的负载一行改成约 +1.4 次/秒。加测试：时钟每轮走 1.03 秒、中间夹慢轮次，跑 60 轮，断言每个不在打的人两次只看 NPC 的 `look` 间隔不超过 5.2 秒。
3. **低** — `collector/tests/test_sightings.py:272–292`、`:319–327`：合并的 30 码限制（`sightings.py:361`）和"名录标记比缓存新时用名录的"（`sightings.py:365`）去掉后测试全过（confirmed，变异 M4、M1）。改法：在 `southshore()` 里加同种类编号、不同 id、相距 60 码的两个 NPC（一个在缓存，一个只在名录，标记不同），断言是两条；再让一条名录记录里某人的标记比缓存里的新，断言用的是名录的。
4. **低** — `collector/tests/test_runner.py:547–577`：只看 NPC 的 `look` 带回的敌对 NPC 进缓存，这是新预警要求的核心，但没有断言（confirmed：Bandit 只被断言不进记录）。改法：在这个测试里加断言：`self.c.sightings.items["18"]` 的 `category` 是 `"npc"`、`state.reaction` 是 `"hostile"`、`last_seen` 是那一轮的 `t0`，`query(cat="npc", alive=True, atlas="also")` 里有它（longmove `danger_sightings` 的查询）。
5. **低** — `collector/runner.py:301–304`、`collector/tests/test_runner.py:505–513`：只看 NPC 的 `look` 排在 `status` 后面没有测试，挪到前面测试全过（confirmed，变异 M8）；排在前面时，它抛出会话断开这种异常会让这一轮的 `status` 没读（`runner.py:319` 的 `break`）。改法：加测试，`status_s` 1 时轮到的人的调用顺序是 `look`、`status`、只看 NPC 的 `look`；让只看 NPC 的 `look` 抛 `RuntimeError`，断言这一轮他的 `status` 读到了、`status_failed` 没加。
6. **低（观察）** — `collector/runner.py:352`：记录要等最慢的成员，现在每轮有两个人连发三个调用（采用第 2 条后有时是三个），多等多久没有量过（likely）。改法：上线后对比每分钟统计的 `round_ms_avg`（今天 200–568）、`round_ms_max`（1063–1380）和 `timeouts`（0）；`round_ms_avg` 明显上升或出现超时，就调大 `quest_look_s`，或者让这一轮不等只看 NPC 的 `look`，留到下一轮再进缓存。
7. **提示** — `collector/runner.py:242`：去掉"提前半个周期也算"（`- self.poll_s / 2`）测试全过（confirmed，变异 M7），真实轮次有抖动时这会让人晚一轮。改法：加断言，`quest_look_s` 5、上次在 4.6 秒前，`quest_due` 仍返回这个人。

**Verdict**: NEEDS_CHANGES

---

## Follow-up review (da58720)

da58720 处理了上面的 7 条，并按 10:15 团灭后的新要求把只看 NPC 的 `look` 改成敌对 NPC 的预警：每轮给最久没看的两个人（`QUEST_PER_ROUND` 2），`quest_look_s` 默认 2，宽视野那个人仍然跳过，看包裹的人从其余的人里挑，慢轮次之后照发。`quest_givers` 先用 `fold_atlas` 把名录里同一张地图上同 id 的记录折成一条，缓存条目先按 id、再按 30 码规则找名录记录。7 条都修了或有了答复，上次存活的 6 个变异（M1、M4、M7、M8、M17、M18）现在都被抓住，三套测试都过（collector 143、decide 524、longmove 242）。敌对 NPC 覆盖到了：`QUEST_LOOK_ARGS` 没有 reaction 过滤，Deathguard 以 `npc` 类、`reaction: "hostile"`、位置和这一轮的 `last_seen` 进缓存，longmove 的查询读得到，有测试守着。

**Watch for：** "每人间隔最多 3 轮"只在没人被跳过时成立。一个成员因为在打、被打或没读到被跳过几轮再回来时，他的 `quest_tried` 最老，排到最前，一直在走路的成员会被挤到 4 轮，少数情况 5 轮（confirmed：真实测试夹具里 1,620 种跳过组合有 429 种出现 4 轮、6 种出现 5 轮）。按今天每轮约 1.0 秒，4 轮是 4 秒，5 轮约 5 秒，其间再有一轮慢就超过 5 秒；README、模块 docstring 和测试 docstring 却把"最多 3 轮"写成了保证。`fold_atlas` 把旧记录里每人的标记并进来这一步没有测试守着，去掉后测试全过（confirmed）。

**Verdict**: APPROVED with suggestions

### High-level view

没人被跳过时，用 worktree 里的 `Collector.quest_due` 本身模拟，轮长固定在 1.0–2.3 秒之间任何一个值，每人间隔都只有 2 或 3 轮，最长间隔就是连着三轮的总长；commit 里的 3.8 / 4.6 / 5.0 秒，我用自己的轮长分布复现为 3.2 / 4.7 / 5.0 秒。超过 5 秒有两种情况。一种是轮长：连着三轮加起来超过 5 秒，即平均超过 1.67 秒，例如三轮的 `round_ms` 都在 1,370 以上，或者一轮超时（2.0 秒截止加 0.3 秒间隔）再加两轮 1.35 秒以上。另一种是跳过之后的长间隔：4 轮的平均超过 1.25 秒就超（一轮超时加三轮正常是 5.3 秒），5 轮的只要有一轮超过 1.0 秒就超。今天 644 个整分钟里 614 个是每分钟 60–61 轮，没读到的成员-轮次占 4.2%（38,782 轮里 1,635 次），超时 30 次，都在同一分钟里。按这个比例让成员随机缺一轮来模拟，0.4% 的间隔是 4 轮，最长 4.74 秒，没有超过 5 秒的。今天的轮长下要求基本做到了，缺的是一个真正的保证和写对它的文档。改法只有十来行，模拟和真实夹具里都验证过，见新 1。

守护读的记录内容不变（`LOOK_ARGS` 原样，开和关时的记录相同，有测试守着），风险在时间上。在线配置 `status_s` 是 1，现在每轮有三个人连发三个调用，以前只有宽视野那一个人；只看 NPC 的 `look` 拖过 2 秒截止时间时，这个人这一轮已经到手的 `look` 和 `status` 也会作废。今天离截止时间的余量很大，风险小；README 给的上线对照数取自 8 分钟的样本，偏高，见新 3。

`fold_atlas` 按 `(id, map)` 折叠，按今天的名录看不会把两个刷新点合成一个。id 的低 24 位是数据库里的刷新点编号：Auberdine Sentinel 的 13 个 id 是 38978 起的一串相邻编号，12 个 Spirit Healer 折叠后仍是 12 条。今天名录 639 条折成 558 条。同 id 有多条记录的 25 组，每组只有一个名字和一个种类编号；记录之间离得最远的是 552 码（Antonio Perelli）、464 码（Samantha Swifthoof）、401 码（Crier Goodman），都是会走路的 NPC。要合错，得服务器把一个 id 换给同种类的另一个刷新点，这只有动态召唤的 NPC 在重启后才可能。折叠时每人取最新标记这一步，今天在 7 个 NPC 上保住了 38 个只在旧记录里的标记，可它没有测试，见新 2。

<details>
<summary>Issues (4)</summary>

1. **跳过之后的长间隔** — 有人因为在打或没读到被跳过、再回来时，一直在走路的成员会等 4–5 轮，"最多 3 轮"不成立。按"最后一次看过"和"最后一次因为在打被跳过"中较晚的那个排序，下一轮做宽视野的人提前一轮（Details 有代码），加"两人同一轮失败"的节奏测试，改正 README / docstring 里的"最多 3 轮"和"至少隔 `quest_look_s`"。
2. **折叠合并缺测试** — `fold_atlas` 的每人标记合并（`sightings.py:150`）和位置规则的 `taken` 过滤（`:402`）去掉后测试全过。走动 NPC 的测试加一个只在旧地点有标记的成员，再加一个两个同种类 NPC 共用一条名录记录的测试。
3. **上线对照数取样太短** — README 第 181 行的对照数换成全天的中位数和 p99；上线后超时变多时，让 `look` 和 `status` 不等后面的额外调用就进记录。
4. **两人小队没有包裹读** — 只有两个成员时看包裹永远轮不到。挑不到人时让包裹到期的只看 NPC 的人改看包裹，或者写明只支持五个人。

</details>

### 上次七条的状态

1. **走动的任务 NPC 重复、旧标记不替换**：已修。`fold_atlas`（`sightings.py:137–151`）先把同 id 的名录记录折成一条，字段用 `last_seen` 最新的那条，每人取 `seen_t` 最新的标记；缓存条目先按 id 找，距离不限，找不到再用 30 码规则（`sightings.py:391–407`）。走动 NPC 的测试（`test_sightings.py:377`）在有缓存和只有名录两种情况下都只出一条，接了任务后不再列为可接。README 第 196 行和 docstring 已改。剩下一个测试缺口，见新 2。
2. **每人 5 秒一次的预警节奏**：按上次的建议修了。现在一轮两个人，最久没看的先来，`quest_look_s` 2，慢轮次后照发。新测试在 1.03 / 1.7 秒混合的轮长下断言最长不超过 5.0 秒；`QUEST_PER_ROUND` 改成 1、恢复慢轮次跳过、去掉排序这几个变异都被测试抓住。剩下的问题是有人被跳过之后的长间隔，见新 1。
3. **合并规则缺测试**：已修。60 码外同种类的两个 NPC 各成一条（`test_sightings.py:399`），名录标记更新时用名录的（`:418`）。M4、M1 现在被抓住。
4. **敌对 NPC 进缓存没有测试**：已修。测试断言 Deathguard 在缓存里的 `category`、`kind`、`reaction`、`level`、`pos`、`map`、`zone`、`last_seen`，也断言它出现在 longmove 用的 `query(cat="npc", alive=True, atlas="also")` 里。把只看 NPC 的 `look` 从 `feed_sightings` 拿掉的变异（Q13）被抓住。
5. **调用顺序缺测试**：已修。测试断言调用顺序是 `look`、`status`、只看 NPC 的 `look`，并断言只看 NPC 的 `look` 抛 `ConnectionError` 时这一轮的 `status` 仍然读到、下一轮重开会话。M8 被抓住。
6. **记录延迟没量过**：已答复。README 第 181 行写明上线后对比 `round_ms_avg` / `round_ms_max` / `timeouts`，也写了调大 `quest_look_s` 的代价。对照数需要换，见新 3。
7. **半个周期的提前量缺测试**：已修。测试断言 9.5 秒（`quest_look_s` 10）算到期、9.4 秒不算。M7 被抓住。

<details>
<summary>Details</summary>

### 被跳过的成员回来，挤掉一直在走路的人

`quest_due`（`runner.py:235–253`）按 `quest_tried` 从老到新排，取前两个。一个成员在打、被打或没读到时被跳过，`quest_tried` 就停在跳过之前；他一回来就是最老的，先占一个名额。被挤掉的人如果下一轮正好轮到宽视野，又要再等一轮。真实测试夹具（`QuestLook` 的 `collector()` 和 `rounds()`，五个人，每轮 1 秒）里的一个例子：Owentank 第 4–6 轮的 `look` 失败，Owenheal 第 5 轮失败，Owenblade 一直正常。

```
round  4  上一份记录跳过: -                   宽视野 Owenblade  只看 NPC: Owenlight, Owenheal
round  5  上一份记录跳过: Owentank            宽视野 Owentank   只看 NPC: Owenfrost, Owenblade
round  6  上一份记录跳过: Owenheal, Owentank  宽视野 Owenlight  只看 NPC: -          （能发的两个人上一轮刚看过）
round  7  上一份记录跳过: Owentank            宽视野 Owenheal   只看 NPC: Owenlight, Owenfrost
round  8  上一份记录跳过: -                   宽视野 Owenfrost  只看 NPC: Owentank, Owenheal   （两个回来的人最老）
round  9  上一份记录跳过: -                   宽视野 Owenblade  只看 NPC: Owenlight, Owenfrost
round 10  上一份记录跳过: -                   宽视野 Owentank   只看 NPC: Owenheal, Owenblade
```

Owenblade 第 5 轮看过以后，下一次在第 10 轮，中间隔了 5 轮。我在夹具里把两个成员的失败组合遍历了一遍：一个人连续失败 1–3 轮、另一个人失败 1 轮、起点各不相同，共 1,620 种。从没失败过的成员里，最长间隔 3 轮的有 1,185 种，4 轮的 429 种，5 轮的 6 种。两个人同一轮各失败一次的 70 种里，有 24 种出现 4 轮。这些都是一次性的：之后轮转回到 2 / 3 轮，所以开局没人被跳过的长模拟看不到它。打架前后成员进出战斗的轮次本来就不一样，没读到也占 4.2% 的成员-轮次，这种情形在实际运行里经常出现。

改法：排序时用"最后一次看过"和"最后一次因为在打被跳过"两者中较晚的那个，因为不在打时的 5 秒就是从这里起算的；下一轮做宽视野的人当作早看了一轮。调用数不变。

```python
# __init__
self.quest_since = {}   # member -> 它最后一轮因为在打（self.fighting）被跳过的时刻：不在打的间隔从这里算

# round()，在 self.wide_turn += 1 之后
quest = self.quest_due(t0, running, skip=(wide,), next_wide=names[self.wide_turn % len(names)])

# quest_due(self, now, busy=(), skip=(), next_wide=None)
for n in self.members:
    t = self.quest_tried.get(n)
    if n in self.fighting:
        if self.seq:                 # 第一份记录之前谁都不知道，不算
            self.quest_since[n] = now
        continue
    if n in busy or n in skip:
        continue
    ...
def key(n):
    t = self.quest_tried[n]
    k = max(t if t is not None else float("-inf"), self.quest_since.get(n, float("-inf")))
    return k - self.poll_s if n == next_wide else k   # 它下一轮发不了
due.sort(key=key)
```

我验证过这个改法。在模拟里，一个或两个人各被跳过 1–4 轮的全部 7,980 种组合，以及最多 40% 轮次有人被跳过、10–20% 慢轮次的随机长跑，最长间隔都是 3 轮，每轮的调用数和现在一样（1.96 对 1.97 次）。我也把它临时改进 `runner.py` 跑过，之后用 `git checkout` 还原：上面 70 种"两人同轮失败"的组合全部不超过 3 轮；collector 测试只有 `test_a_failed_npc_look_is_no_failed_member`（`test_runner.py:660`）失败，原因是挑出的人从 `[Owentank, Owenlight]` 变成了 `[Owentank, Owenblade]`（Owenblade 下一轮做宽视野），改期望值就行。只改排序、不加 `next_wide` 的话，一人被跳过时最长 3 轮，两人时仍有 4 轮。

文档要跟着改。需要改的地方有：README 第 48、175、178 行的"每隔一两轮""间隔 2 或 3 轮""间隔最多 3 轮"，`runner.py:32–33` 和 `:69` 的 "every second or third round"，`sightings.py:41`，以及 `test_runner.py:458` 的测试 docstring。不改代码的话，这些地方要写成"没人被跳过时 2 或 3 轮，有人刚被跳过后最多 4–5 轮"。README 第 27 行"至少隔这么久"和第 175 行"至少隔 `quest_look_s` 秒"也不准：提前半个周期也算，实际最短 1.5 秒，一轮慢过 1.5 秒时一个人可以连着两轮都发。

### 只看 NPC 的 look 和记录的截止时间

`round()` 等所有人到截止时间（`runner.py:360`），只收已经做完的读（`:362`）。没做完的人整份结果都按超时算（`:369–373`），即使他的 `look` 和 `status` 早就回来了，而且他下一轮还在忙，不会发新的 `look`。只看 NPC 的 `look` 排在最后，所以它拖过 2 秒的代价是：这个人从守护的记录里消失一轮或几轮，还会进 `self.fighting`，又引出上一节的跳过。慢轮次后照发，正好在服务器慢的时候加负载，这是为了预警有意做的取舍。

今天（2026-12-08 00:00–10:47，旧代码）每分钟统计的 `round_ms_avg` 中位数 212、p90 247、最大 568，`round_ms_max` 中位数 311、p90 378、p99 1,176、最大 2,001，38,782 轮里超时 30 次。README 第 181 行给的对照数"200–568 ms / 1063–1380 ms / 0"是上次评审抄的 8 分钟样本，比全天的典型值高很多：上线后 `round_ms_max` 从 311 涨到 900，按 README 的数看像是变快了。如果上线后超时变多，可以让 `read_one` 把 `look` 和 `status` 一回来就交给这一轮，比如写进一个按成员分的字典，截止时间到了 `round()` 照收。这样拖慢的额外调用只影响视野缓存，不影响守护的记录。这是上次第 6 条里的另一条路，这次没做，先看上线后的数据再定也行。

### fold_atlas 和缓存条目的匹配

折叠本身今天不会合错（见 High-level view），剩下两个测试缺口。

第一个是折叠时的标记合并（`sightings.py:150`）。把它换成"只用最新那条记录的标记"（变异 Q1），collector 测试全过。走动 NPC 的测试只有 Owenheal 一个人，他最新的标记正好在最新的记录里。今天的名录里，有 38 个成员标记只存在于同 id 的旧记录里（Crier Goodman、John Turner、Watcher Backus 等 7 个 NPC，现在都是 `none`），Q1 会把它们丢掉；哪天其中有一个是 `available`，这个 NPC 就不会再对那个人列出。

第二个是位置规则里的 `taken` 过滤（`sightings.py:402`）。去掉它（变异 Q2），测试也全过。它管的情况是：两个同种类的 NPC 站在 30 码以内，名录按自己的规则只给它们一条记录（id 是最后记下的那个），另一个缓存条目找不到自己的 id，就按位置找到同一条记录。没有这个过滤，那条记录的标记会并给两个人。任务 NPC 很少这样站，但这是这次新写的代码，brief 要求新代码去掉时有测试失败。

### 变异复查

我做了 14 个针对这次改动的单点变异。做法和上次一样：每次改一处，删掉 collector 的 `__pycache__`，用 `python -B` 加 `PYTHONDONTWRITEBYTECODE=1` 跑 collector 测试，再用 `git checkout --` 还原。12 个被抓住：不折叠、折叠取旧记录的字段、不按 id 匹配、新的先来、不排序、恢复慢轮次跳过、看包裹的人可以是只看 NPC 的人、一轮一个、宽视野的人也发、忙的人也发、默认值改成 3、只看 NPC 的 `look` 不进缓存。Q1 和 Q2 存活，见上一节。上次存活的 M1、M4、M7、M8、M17、M18 现在都被抓住。跑完 `git status` 是干净的。

### 两个人的小队看不到包裹

`round()` 现在先挑只看 NPC 的人，再在剩下的人里挑看包裹的人（`runner.py:343–344`）。五个人时每轮还剩两个人可挑。只有两个人时，一个做宽视野，另一个每轮都到期做只看 NPC 的 `look`（隔 2 秒，过了 1.5 秒的线），看包裹永远轮不到。我用 `quest_due` / `bags_due` 本身跑 1,200 轮：2 个人时看包裹 0 次，3–5 个人时每人 4 次。c894486 是先挑看包裹的人，所以这是这次改出来的。配置写明是五个人，影响小。

</details>

### 结论（新发现）

1. **低** — `collector/runner.py:235–253`、`:343`（文档：`collector/README.md:27`、`:48`、`:175`、`:178`，`runner.py:32–33`、`:69`，`sightings.py:41`，`collector/tests/test_runner.py:458`）：每人"最多 3 轮"只在没人被跳过时成立。成员被跳过几轮再回来时，他最老、先占名额，一直在走路的成员会等 4 轮，少数情况 5 轮（confirmed：真实夹具 1,620 种组合里 429 种 4 轮、6 种 5 轮）。按今天约 1.0 秒一轮，5 轮约 5 秒，其间有一轮慢就超过 5 秒。改法：`quest_since` 记下每人最后一次因为在打被跳过的时刻，按它和 `quest_tried` 中较晚的那个排序，下一轮做宽视野的人提前一轮（代码见 Details）。模拟的 7,980 种组合和夹具里的 70 种都不超过 3 轮，调用数不变；`test_runner.py:660` 的期望值要改成 `[Owentank, Owenblade]`。再加一个测试：两个成员的 `look` 在同一轮失败一次，之后 15 轮里其余每人的间隔不超过 3 轮（现在的代码在 70 种组合里有 24 种失败）。改完后文档可以写"不在打的人间隔最多 3 轮"；不改代码的话，文档要写成"没人被跳过时 2 或 3 轮，有人刚被跳过后最多 5 轮"，并写明什么轮长会超过 5 秒。"至少隔 `quest_look_s`"要写成"至少隔 `quest_look_s` − 半个 `poll_s`"。
2. **低** — `collector/sightings.py:150`、`:402`，`collector/tests/test_sightings.py:377`：折叠时把旧记录里每人的标记并进来（Q1）和位置规则的 `taken` 过滤（Q2）去掉后测试全过（confirmed）。今天的名录里有 38 个成员标记只在旧记录里。改法：在走动 NPC 的测试里加 Owenblade，只在 A 点看到 `available`，断言折叠后那一条的 `markers` 有他、`members` 里有他。再加一个测试：缓存里两个同种类、相距 10 码的 NPC（名录按 30 码规则只给它们一条记录），断言那条记录的标记只并给其中一个。
3. **提示** — `collector/README.md:181`：上线后对照用的"200–568 ms / 1063–1380 ms / 0"是 8 分钟的样本。改成全天的数：2026-12-08 00:00–10:47 每分钟 `round_ms_avg` 中位数 212、p90 247，`round_ms_max` 中位数 311、p90 378、p99 1,176，38,782 轮超时 30 次。一个成员只有全部调用都回来才算读到（`runner.py:360–373`），超时变多时，可以让 `look` 和 `status` 不等后面的额外调用就进这一轮的记录。
4. **提示** — `collector/runner.py:343–344`：只有两个成员时，看包裹永远轮不到（confirmed：模拟 1,200 轮 0 次；c894486 先挑看包裹的人，没有这个问题）。改法：`bags_due` 在剩下的人里挑不到人、而某个只看 NPC 的人包裹到期时，让他这一轮看包裹，只看 NPC 的 `look` 推到下一轮。也可以在配置里写明只支持五个人。

**Verdict**: APPROVED with suggestions
