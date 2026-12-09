# 采集记下每个队员自己的读条（改动 A 的采集一半）

评审范围是 ec617c4（`git diff 8606126 ec617c4`）。这个提交给记录里每个队员加两个字段：`cast` 是别的队员的 look 里看到的他自己的读条（怪的 `cast` 那几项，加 `total_ms`、`seen_by`、`read_ts`），`cast_seen` 表示这一轮有没有别人看得到他。几个人都看到他在读条时，取 `read_ts` 最晚的那份；他自己的 look 和读失败的 look 都不用。没有多发游戏调用，模块 2 原样传给守护，现在没有决策读它。在临时副本里拿新旧两版 `build_record` 跑了 3000 组随机输入，原有字段（怪的 `cast`、队员的 `seen_by`、`target` 等）的值和键的顺序完全相同；collector 174 条、common 118 条测试通过。

**Watch for**：(1) 一个人先看到他在读条，另一个人稍后看到他没在读（读条被打断、移动取消、死了），记录照样报在读，算出的结束时刻落在那次更新的 look 之后（低，confirmed，临时副本复现；只发生在一轮里几份 look 的到达间隔内，下一轮纠正）；(2) `cast.seen_by` 是一个名字，队员的 `seen_by` 是名字列表，怪的 `seen_by` 是 `{名字: 码数}`，同一个键名有三种类型（低，confirmed）。

**Verdict**: APPROVED

## High-level view

读条只出现在队友 look 里他那个实体上，所以 `party_sightings` 在原来算 `seen_by` / `target` 的同一个循环里，收下每个看到他在读条的人的那一份，取 `read_ts` 最晚的。取最新而不取最近，是因为大家看的是服务器上同一条读条，`left_ms` 随时间减少、被打还会推迟。旧 teamfight 日志里，同一个人对同一条读条的相邻两次读数有 163 对比时钟少减了 200 ms 以上，看的人确实看得到推迟。

这条规则只在"看到在读"的几份之间比新旧，更晚的一份 look 看到他没在读，盖不掉更早一份"在读"的读数。读条自然读完时算出的结束时刻已经过去，不受影响；读条提前停下时，记录会报一条已经不存在的读条，最多错一轮。README 和测试把这种情形当成"读条在两次 look 之间读完了"，没有覆盖提前停下。

`read_ts` 可以给守护那一半用：look 是每个人一轮里的第一个调用，回复一到就记时间，后面的调用和被拉长的一轮都不会让它变晚，错过期限的回复直接丢掉。守护要从 `read_ts` 往后算，不能从 `ts` 或 `written_ts` 算。算出的结束时刻偏晚一次调用的时间（旧日志 look p50 52 ms），偏在"别在自己读条时再发施法"安全的一侧。

`cast_seen` 就是 `seen_by` 不空：`cast: null` 加 `true` 是看的那几个人读 look 的时刻他没在读，`false` 是不知道。读条目标里的 "you" 换成看的人；这个人自己读失败时，两项照样来自别人的 look。

读队员数据的模块都按字段名取值，decide 里读 `cast` 的地方都只读怪，现有读者看不到变化。快照每轮多 165 字节（线上 5.7 KB，约 3%），五个人都在读条时多 1.4 KB（约 24%），五个守护文件各多同样的量。

`cast` 里的 `seen_by` 换成了第三种类型（一个字符串）。守护那一半照着队员 `seen_by` 的写法去读，不会报错，只会悄悄算错；现在还没有人读它，改名的成本最低。

<details>
<summary>Issues (2)</summary>

1. **更晚的 look 看到没在读，盖不掉更早的"在读"**（低，confirmed）：`collector/record.py:260-265`（只有在读的那几份进 `casts`，再按 `_freshest` 取最新）、`collector/README.md:155`（"按它算出的结束时刻已经过去"）、`collector/tests/test_record.py:505-510`（docstring 写"The bar ended between the two reads"，只测 `left_ms` 50）。场景：Owentank 的 look 在 1000.10 到达，Owenheal 的 Heal 还剩 1800 ms；Heal 被打断，Owenfrost 的 look 在 1000.40 到达，Owenheal 身上没有 `cast`。记录写 `cast` = Heal、`seen_by` Owentank、`read_ts` 1000.1、`left_ms` 1800，结束时刻 1001.9，比更新的那次 look 晚 1.5 秒，`cast_seen` 为 true。守护那一半要是按 `read_ts + left_ms` 等，治疗被打断后最多空等 1.5 秒；要是按最新一份记录走，大约空等一轮。修法：至少改 README 第 155 行和测试 docstring，写明这时读数可能已经作废，并写明怎么认出来（`seen_by` 里 `collected[看的人]["read_ts"]` 严格晚于 `cast.read_ts` 的人看到的都是没在读，不然取最新时会选他），再加一条 `left_ms` 1800 的用例。更稳的做法是 `party_sightings` 同时记下"看到他没在读"的最晚 `read_ts`，晚于在读那份时给 `cast` 加一项（比如 `idle_seen_ts`，只加不改）或者不报这份读条，守护就不用自己查别人的 `read_ts`。
2. **`seen_by` 一个键名三种类型**（低，confirmed）：`collector/record.py:230`、`collector/README.md:152`。场景：守护那一半照队员 `seen_by`（名字列表）的写法读 `c.me["cast"]["seen_by"]`（一个字符串），`for` 逐个字符遍历，`len` 得到 8，`"Owen" in ...` 按子串匹配，都不报错，只是结果不对；怪的 `seen_by` 又是 `{名字: 码数}`。修法：趁还没有读者，改名为 `viewer`（`record.py:230`、模块文档第 31 行、README 第 79、152 行、`decide/context.py:121` 的说明、三处测试一起改）。

</details>

<details>
<summary>Details</summary>

### 取最新的读条：只在"在读"的几份之间比

```
每个看的人 v 的 look（look_error 为空才用）
   └─ 实体 kind=player、id 是队员 who、who != v
        ├─ seen_by[who] += v                    （原有）
        ├─ target[who] 取第一个看到的人         （原有）
        └─ e.cast 是 dict -> casts[who] += _member_cast(...)   （新）
members[who].cast      = casts[who] 里 read_ts 最晚的那份（同时按名字），没有就是 null
members[who].cast_seen = bool(seen_by[who])
          │
          ▼  common/pipeline.py:167 原样放进 collected.members
守护：c.me["cast"] / c.me["cast_seen"]，队友：c.collected[名字]["cast"]
```

`casts` 只收在读的那几份。一份更晚的 look 看到他身上没有 `cast`，只会让他进 `seen_by`，对 `cast` 没有影响。在临时副本里复现：

```
Owentank  read_ts 1000.10  看到 Owenheal：Heal left_ms 1800
Owenfrost read_ts 1000.40  看到 Owenheal：没有 cast（被打断）
记录：Owenheal.cast = Heal, seen_by Owentank, read_ts 1000.1, left_ms 1800 -> 结束 1001.9
      cast_seen true, seen_by [Owenfrost, Owentank]
```

README 第 155 行的理由（"读条在两次 look 之间结束了……按它算出的结束时刻已经过去"）只在读条自然读完时成立，那时算出的结束时刻最多比更新的那次 look 晚一次回复的路上时间。读条提前停下时（被怪打断、自己移动取消、发了别的施法把它顶掉、死了），算出的结束时刻可以比更新的那次 look 晚将近 `total_ms`。

出事的窗口是一轮里几份 look 到达时刻的间隔。线上 seq 1417 五份 `read_ts` 在 42 ms 内（1796775072.461 到 .503），旧日志 look 调用 p90 76 ms、p99 111 ms，所以平时不到 0.1 秒；一轮被拉长时，一份 look 可以晚到期限（2 秒）才回来，窗口跟着变大。下一轮所有人都看到他没在读，`cast` 回到 null，所以错的时间最多一轮，除非守护那一半把算出的结束时刻存进自己的 `busy_until`、不再看后来的记录。

记录里已经有认出这种情况的信息：`seen_by` 里有人的 `read_ts` 严格晚于 `cast.read_ts`，那个人看到的一定是没在读，不然 `_freshest` 会选他。所以最省事的修法是把这条写进 README 让守护那一半照着查，更稳的是采集自己把这个时刻记在 `cast` 上，或者不报这份读条。

### `read_ts` 和一轮的时序

```
t0 ─ look ─> read_ts(v) ─ status ─ 宽视野 ─ NPC look ─ 包裹 ─> 都回来或到期限 = written_ts ─> 模块 2 ─> 守护
                │                                                  （最多 deadline_s = 2 s）
                └─ left_ms 从这里算
```

`read_one` 的调用顺序 look 在最前（`runner.py:365-369`），`read_ts` 在 look 回复返回时记下（`runner.py:372-373`）。上一轮没赶上期限、还在跑的读取，回来以后直接丢掉（`runner.py:414`），这个人这一轮写成超时、`read_ts` 为 null，所以"最新"不会落到上一轮的 look 上。

`read_ts` 是回复到达的时刻，服务器拼回复的时刻在调用发出和到达之间，所以 `read_ts + left_ms / 1000` 偏晚，偏差不超过一次 look 调用的时间（旧 teamfight `logs\mcp-debug.jsonl` 21.98 万次 look：p50 52 ms、p99 111 ms、最多 1061 ms）。同一个人对同一条读条的相邻两次读数（973 对），`left_ms` 的减少量减去到达时间差，中位数 -5 ms、95% 分位 +53 ms，按到达时刻倒数是准的。另有 163 对在读条还没读完时比时钟少减了 200 ms 以上（比如 1665 ms，1.15 秒后还是 1665 ms），这就是"取最新"要应付的推迟。

原来就有、这次没改的一点会影响 `cast_seen`：一个人的 look 按时回来了，后面的宽视野或包裹调用却超过期限，整份读取都按超时处理（`runner.py:424-437`），那份按时的 look 也不用，看的人少一个。

### 只加不改的核对和快照大小

临时副本里把 8606126 和 ec617c4 的 `record.py` 并排放，3000 组随机输入（look 随机失败、互相看见或看不见、带不带读条、目标是不是 "you"、有没有带读条的怪）。去掉 `cast` / `cast_seen` 以后每个队员的字典和键的顺序完全相同，`mobs`、`ok`、`failed` 也相同，`cast_seen` 每次都等于 `bool(seen_by)`，`cast.target` 里没有剩下 "you"。

读队员数据的地方：`common/indicators.py:10-31` 的 `member`、`longmove/live.py:195-205` 的 `member_view` 都按字段名取值；decide 里读 `cast` 的 `decide/trees/rogue.py:208`、`tank.py:793`、`mage.py:700`、`paladin.py:271`、`healer.py:159`、`spotlog.py:95` 都只读怪；heal-guard-app 只用队员的 `id`（`main.js:464`）；视野缓存不收玩家（`collector/sightings.py:8`）。`party_sightings` 只有 `build_record` 一个调用者。用到 `MEMBER_KEYS` 或 `build_record` 的 `longmove.tests.test_http`、`decide.tests.test_flying`、`decide.tests.test_npc_mobs` 共 73 条通过。

快照是紧凑 JSON（`snapshot.py:23`）。没人读条时每人多 `"cast": null, "cast_seen": false` 33 字节，五人 165 字节；一份读条约 250 字节，五人都在读时多 1.4 KB。线上快照 5.7 KB、每个守护文件 35.7 KB（2026-12-09 00:11，seq 1417）。

### 测试

`MemberCasts`（`test_record.py:457-570`）覆盖了单人看到时的完整形状、两人看到时取最新（含推迟、成员顺序、不知道的 `read_ts`、同名排序）、谁都看不到、没在读、引导法术、`left_ms` 0、自己的 look 不用、"you" 和读失败的 look、怪的 `cast` 不变。读失败那条用例给失败的 Owenfrost 一个更晚的 `read_ts`，用了它就会赢，能抓到"用了失败的 look"。`test_runner.py` 钉住落盘的 `read_ts` 来自 look 到达的时钟，`test_common.py` 钉住记录经模块 2 到 `Context.me["cast"]`。

Not tested：读条提前停下，也就是一份更早的读数 `left_ms` 1800、一份更晚的 look 看到没在读（Issues 第 1 条）。现有的 `test_one_viewer_sees_it_casting_another_does_not` 只用了 `left_ms` 50，这时算出的结束时刻确实已经过去。

</details>

<details>
<summary>File map</summary>

- `collector/record.py`：模块文档加读条规则；`MEMBER_KEYS` 加 `cast`、`cast_seen`；新增 `_member_cast`、`_freshest`；`party_sightings` 收读条、取最新、算 `cast_seen`；`build_record` 把 `read_ts` 传进去并写这两个字段。
- `collector/tests/test_record.py`：新增 `MemberCasts` 10 条。
- `collector/tests/test_runner.py`：一轮落盘后的 `cast` 和 `read_ts`。
- `common/tests/test_common.py`：记录经模块 2 到 `Context.me["cast"]`。
- `decide/context.py`：`me` 的说明提到 `cast` / `cast_seen`。
- `collector/README.md`：队员字段、`ok: false` 的例外、新的一节"队员自己的读条"。
- `决策树/通用-数据采集与加工流程.md`：队员字段列表加一行。

完整改动：`git diff 8606126 ec617c4`。

</details>

Verdict: APPROVED
