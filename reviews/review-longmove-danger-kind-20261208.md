# 长途移动高等级怪：按种类分两条线（679eea5）

Supervisor 16:12 定的阈值：精英、稀有、敌对 NPC 比主力高 3 级以上就拒绝或停下，普通怪要高 7 级以上才拦。以前所有怪只有一条线，高 5 级。起因是阿拉希高地 34 级的普通野兽 Highland Thrasher 让 29 级主力的行程停了一次。679eea5 把这条线做成 `danger.Levels(normal, big)`：rank 是 elite / rare / rare_elite / boss 的怪和敌对 NPC 用 `danger_levels_elite`（3），其余用 `danger_levels`（7）。记忆学习、start 检查、规划路线检查、走路时的视野检查、`/api/longmove/danger` 和种子脚本都改成按每只怪的种类判断。232 个测试全部通过，我在内存里用测试的 World 把每个检查点都跑过一遍，结果和决定一致。

**Watch for：** 走路时的视野检查不看记忆里的 NPC 标记。同一个 NPC 如果也出现在记录的 `mobs` 里（那里没有 kind），就按普通怪的 7 级算；它从视野缓存来的近期位置又因为同名被丢掉，所以比主力高 3–6 级的敌对 NPC 走路时拦不住（代码路径 confirmed，内存模拟复现；触发条件是 look 把这个 NPC 报成 creature，`learn` 里"已知 NPC 仍是 NPC"这条规则防的就是这种情况，likely）。测试比 commit 说明里写的弱：31 处单行回退中有 12 处改完后 232 个测试仍然全过，其中包括把走路检查、规划路线检查、后几段步行检查和视野缓存学习改回只用一个数（confirmed）。这些 walker 测试用 35 级 Mor'Ladim 对 28 级主力，高 7 级，三条线都算，分不出种类。

**Verdict**: APPROVED with suggestions

## High-level view

所有判断"算不算"的地方都按种类判断了。模拟结果：走路前方的精英 +3 停、+2 不停，普通怪 +6 不停、+7 停；规划路线检查一样；`danger_levels` 设 0 后精英 +3 仍然停；视野缓存里 +3 的 NPC 会被记住，并让 start 拒绝出发。

各个来源给出种类的方式不一样。记录的 `mobs` 来自 look，带 `rank`（普通怪是 `"normal"`），没有 kind，而且 `collector/record.py:136` 只收 creature。视野缓存的 `mob_hostile` 带 `state.rank` 和 `live.py` 加的 `kind: "creature"`；`npc` 类和名录带 `kind: "npc"`，rank 常常为空（Samantha）或是 `"normal"`（Brumn Winterhoof）。种子读的 module 2 撤退日志带 rank，没有 kind。rank 缺失或是不认识的值一律按普通怪的 7 级算，对没有 rank 的精英来说是放行。现在 `danger.json` 的 53 条里只有 4 条 rank 为 null，全是 `npc: true`，没有 rank 为 null 又不是 NPC 的条目。已知的 NPC 在 `learn`、`hits`、`state`、`recent` 里都按 NPC 的线算，只有走路时的视野检查例外。

旧记忆：按主力现在的 29 级算，从"算"变成"不算"的只有 Highland Thrasher（34 级普通，+5）和 Forsaken Bodyguard（35 级普通，+6），没有条目从"不算"变成"算"。旧规则下比主力高 3–4 级的精英和 NPC 从来没被记过，这是个空档，要等再次看到才补上。用新线重放 module 2 的 3 个日志文件，没有一只这样的精英不在记忆里，所以重跑种子也补不进东西。重启后几秒内第一次读视野缓存，会补上最近 10 分钟见过的怪和名录里的敌对 NPC，剩下的空档只有 10 分钟以前在 look 里见过、之后再没见过的精英。

配置：两个都设 0 整个检查关掉，各设 0 只关那一类。含义变了的只有 `danger_levels: 0`，以前是全关，现在只关普通怪；`longmove/config.json` 不存在，README 已经写明。

API 的 `levels` 从数字变成 `{normal, elite_rare_npc}`，仓库里没有读它的代码：`heal-guard-app/main.js` 只用 `/api/longmove` 和 `/api/longmove/stop`，`longmove/page.js` 不读 danger，种子脚本只看状态码。`test_http.py:46` 的假 walker 还回 `"levels": 5`，README 的"查看"一行没写 `levels` 和新加的每只怪的 `npc` 字段。

测试守住了 `Levels` 本身、`danger.py` 各函数的按种类判断、start 的终点检查和视野学习；walker 往走路检查、规划路线检查、后几段步行和视野缓存学习传 `Levels` 的地方没有测试守着。

<details>
<summary>Issues (6)</summary>

1. **视野里的 NPC 按普通怪算** — `engine.py:448–454` 的 `_seen_now` 和 `danger.py:258` 的 `live_hits` 只看视野怪自己的 kind；同名 NPC 在记录的 `mobs` 里时按 7 级算，它的近期 NPC 位置也被同名过滤掉（likely）。在 `_seen_now` 里给记忆中 `npc: true` 的同名视野怪补上 `kind: "npc"`（rank 为空时用记忆里的），再加一个"+4 的 NPC 同时在缓存和记录里，走路要停"的测试。
2. **走路、规划路线、后几段步行的分线没有测试** — `test_engine.py:749`、`999`、`1013` 都用 35 级 Mor'Ladim 对 28 级主力（+7），把 `engine.py:518`、`538`、`539`、`563–564` 改回 `c["danger_levels"]` 后测试全过（confirmed）。把这几处的精英改成 31 级（+3），每处再加一只 34 级普通怪（+6）不拦的断言。
3. **视野缓存的 NPC 线没有端到端测试** — `test_engine.py:877` 的假数据没有 `kind`，等级 40（+12）；`test_http.py:674–698` 不检查 `danger_sightings` 输出的 `kind`。把 `engine.py:439` 改回一个数，或者把 `live.py:365` 改成全是 `"creature"`，测试全过（confirmed）。假数据加上 `kind: "npc"`、等级改成 31，`test_http` 里断言 Samantha 是 `"npc"`、Mor'Ladim 是 `"creature"`。
4. **普通怪关掉时的开关没有测试** — 只测了 start（`test_engine.py:971–976`）。把 `engine.py:410`、`532`、`552`、`965` 的开关改成只看 `danger_levels`，测试全过（confirmed），而这样改了以后 `danger_levels: 0` 会把学习、规划路线检查和走路检查一起关掉。加一个 `danger_levels=0` 的测试：空闲时学到 +3 的精英，走路时视野里 +3 的精英让行程停下。
5. **记忆 rank 回退和 state 的 NPC 判断没有测试** — 去掉 `danger.py:167` 的 `(e or {}).get("rank")` 或 `danger.py:243` 的 `e.get("npc")`，测试全过（confirmed）。各加一条单元测试：记忆里是精英、这次看到时没有 rank 的 +3 仍然记住；`state` 里 +4 的 NPC `counts_now` 为 true。
6. **API 文档和假数据过时** — README 第 76 行写上 `levels: {normal, elite_rare_npc}` 和每只怪的 `npc`，`test_http.py:46` 的假 walker 改成新形状。

</details>

<details>
<summary>Details</summary>

## 种类从哪来，到哪去

```
look → 记录 mobs              rank，无 kind ───────────┐
视野缓存 mob_hostile           rank?，kind "creature" ──┤
视野缓存 / 名录 npc            rank?，kind "npc" ───────┼─> Memory.learn ─> danger.json {rank, npc}
module 2 撤退日志（种子）       rank，无 kind ───────────┘        │
                                                                ├─> hits()    start 的终点和后几段步行，规划路线
                                                                ├─> state()   GET /api/longmove/danger
                                                                └─> recent()  kind "npc" ─┐
look → 记录 mobs（无 kind）────────────────────────────────────────┴─> live_hits()  规划路线的视野部分，走路前方
```

记忆这一侧对种类的处理是"粘的"：`learn`（`danger.py:166–167`）判断时，记忆里已经是 NPC 的照样按 NPC 算，这次没有 rank 时用记忆里的 rank；`hits` 和 `state` 读的也是记忆里的 `rank` 和 `npc`。视野这一侧没有这层回退：`live_hits`（`danger.py:258`）只看传进来的那只怪自己的 `rank` 和 `kind`。从 `recent()` 来的 NPC 位置带着 `kind: "npc"`；从记录 `mobs` 来的怪既没有 kind，也不查记忆。

## 视野检查里的 NPC 副本

`_seen_now`（`engine.py:448–454`）把记录的 `mobs` 和 `recent()` 的 NPC 位置合在一起，但跳过记录里已经有的名字。假设 Samantha 在记忆里是 `npc: true`，这一轮 look 又把她报成 creature，她就进了记录的 `mobs`，没有 kind，rank 是 `"normal"`。`live_hits` 按 7 级判断她，她那条带 `kind: "npc"` 的近期位置已经因为同名被跳过了。

内存模拟（测试里的 `started(LONG, 5)`，主力 28 级，32 级的 Samantha 在前方 60 码、离路线 15 码，记忆里是 NPC）：她只在视野缓存里时，行程停下，"前方有高等级怪：Samantha Swifthoof（32 级 NPC，比主力 Owentank 高 4 级）"；同一个位置她也在记录的 `mobs` 里时，行程继续走，而记忆里她仍然是 `npc: true`。规划路线检查的记忆部分（`hits`）仍按 NPC 判断，所以出发前和每次重新规划时拦得住；走路途中只有 `_danger_ahead` → `live_hits`，拦不住。旧规则下这没有区别，因为线不分种类。

触发条件是 look 把这个 NPC 报成 creature，因为 `collector/record.py:136` 只收 creature。`learn` 166 行和测试 `test_a_known_npc_stays_one_and_its_recent_places_count_in_view` 防的正是视野缓存把一个已知 NPC 当 creature 带来的情况，而 `mob_hostile` 类和记录的 `mobs` 用的是同一种 look 分类。如果这种情况会发生，她多半也会进记录。建议在 `_seen_now` 里补上记忆的种类：

```python
def _seen_now(self, v, map_):
    seen = []
    for x in (v or {}).get("mobs") or []:
        e = self.danger.entries.get(f"{map_}|{x.get('name')}") if isinstance(x, dict) and map_ is not None else None
        if e and e.get("npc"):
            x = dict(x, kind="npc", rank=x.get("rank") or e.get("rank"))
        seen.append(x)
    named = {x.get("name") for x in seen if isinstance(x, dict)}
    return seen + [x for x in self.danger.recent(map_, self.deps.clock() - DANGER_RECENT_S) if x["name"] not in named]
```

测试就用上面的模拟：+4 的 NPC 同时在缓存和记录里，走路要停。

## 测试：拿掉功能仍然通过的部分

做法是在内存里变异：每次在 import 时把一行源码替换掉，再跑完整的 `discover`，没有改任何文件。31 处变异里 19 处被测试抓到，`danger.py` 里每个函数不看种类、`Levels` 的开关、`_danger_levels` 参数对调、start 终点和视野学习改回一个数、两个默认值改回 5 都会让测试失败。剩下 12 处改完 232 个测试全过：

```
engine.py:563-564  _danger_ahead 传 c["danger_levels"]          走路前方检查
engine.py:539      _danger_path 视野部分传一个数                  规划路线（视野）
engine.py:538      _danger_path 记忆部分传一个数                  规划路线（记忆）
engine.py:518      _danger_start 后几段步行传一个数               start 后几段
engine.py:439      _learn_sightings 传一个数                    视野缓存学习
live.py:365        kind 全写 "creature"                        NPC 标记来源
engine.py:410/532/552/965  开关只看 danger_levels               普通怪关掉时
danger.py:167      learn 去掉记忆 rank 回退
danger.py:243      state 去掉 npc
```

原因都一样：walker 层的路线、前方、后几段测试用 35 级 Mor'Ladim 对 28 级主力（+7），NPC 的测试用 40 级（+12），这些等级在 3、5、7 三条线下都算，换成哪条线结果都一样。`test_danger.py` 的 `ByKind` 在函数层面把 6/7、2/3 的边界测得很清楚，只是没有延伸到 walker。commit 说明里"each fails when its part is taken out"对上面这些地方不成立。修法见 Issues 2–5。

</details>

<details>
<summary>File map</summary>

`longmove/danger.py`：`BIG_RANKS`、`Levels`，`counts` 加 rank / npc，`learn` / `hits` / `state` / `live_hits` 按种类判断，`recent` 带 `kind: "npc"`，`describe` 写 NPC。
`longmove/engine.py`：`_danger_levels()`，所有检查点和开关换成它，`danger_state` 的 `levels` 变成对象。
`longmove/config.py`：`danger_levels` 7（原来 5），新加 `danger_levels_elite` 3。
`longmove/http.py`：接口说明。
`scripts/seed_longmove_danger.py`：`--levels-elite`，用 `Levels`。
`longmove/README.md`：两条线、关掉的方法、配置表。
`longmove/tests/test_danger.py`：`ByKind`。
`longmove/tests/test_engine.py`：普通怪 7 级、精英 / 稀有 / NPC 3 级的 start 检查，按种类关掉，视野学习。

完整 diff：`git show 679eea5`（worktree `C:\Users\Administrator\Desktop\wow-lm-danger`，分支 `lm-danger-ranks`）。

</details>
