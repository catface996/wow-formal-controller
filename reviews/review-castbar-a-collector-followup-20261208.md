# 队员读条改成"最晚到达的读数算"，`seen_by` 改名 `viewer`（复审跟进）

评审范围是 5dbcf92（`git diff ec617c4 5dbcf92`），它处理上一份评审 review-castbar-a-collector-20261208 的两条低项。改名只动了队员 `cast` 里的那个键，队员自己的 `seen_by` 列表和怪的 `seen_by` 映射没动，collector、common、decide、longmove、heal-guard-app 里没有地方读旧键。新规则是 `party_sightings` 给每个队员记下"看到他没在读"的最晚 `read_ts`（`idle`），比最新的在读读数严格更晚就把 `cast` 清成 `null`；读失败的 look、他自己的 look、时刻不知道的"没在读"都清不掉，时刻不知道的"在读"会被清掉，`cast_seen` 没变，临时副本里都核对过。问题出在比较的两边精度不一样，以及这条规则把单独一份 look 里"没有 cast"当成定论，而旧日志里同一时刻几个看的人对有没有读条会不一致。collector 174 条、common 118 条测试通过。

**Watch for**：(1) 一轮的五份 look 一起发出、几十毫秒内到齐，"最晚"只晚几毫秒；旧 teamfight 日志里这样几乎同时的读数，410 对里有 25 对一个看到读条一个看不到，其中 12 份"没在读"之后同一条读条照常倒数，新规则会把这种读数当成读条已停，把正在读的条清掉一轮（低，likely）；(2) `idle` 存的是原始时刻，`cast.read_ts` 是四舍五入到毫秒的，两份读数相差不到 0.5 ms 时清不清由舍掉的那几位决定，早 0.1 ms 到的"没在读"也会清掉，和"严格更晚才清"不符（低，confirmed）；(3) 平局、他自己的 look、读失败的 look 三种情形没有测新分支，`>` 改成 `>=` 的变异测试照样全过（低，confirmed）；(4) 模块文档和 README 第 154、155 行没跟上新规则（低，confirmed）。

**Verdict**: APPROVED

## High-level view

新规则的前提是 README 第 154 行说的"每个人看到的是服务器上同一条读条"。旧日志说明几个看的人在同一时刻对"有没有读条"会不一致：读条刚开始时，先拼好、后到达的回复里还没有读条；读条读到一半时，也有看的人的 look 里没有 `cast`，之后别人的 look 里同一条读条照常倒数。原来的规则里不一致没有影响（谁看到在读都算），新规则让最晚到达的一份说了算，而采集一轮的几份 look 一起发出，"最晚"通常只晚几毫秒，正好落在不一致出现的范围里。错的方向和上一份评审第 1 条相反：正在读的条报成 `cast: null` 加 `cast_seen: true`，也就是"没在读"，最多一轮。守护那一半照"没在读就能施法"走时，会在自己读条时再发一次施法。

比较时 `idle` 用原始时刻，`cast.read_ts` 用四舍五入到毫秒的值。线上快照里同一毫秒到达的 look 很常见，这时清不清取决于被舍掉的几位，平局和不到 0.5 ms 的先后都可能和提交说明的"严格更晚"相反。`idle` 也四舍五入就行，现有测试照样通过。

改名在 `record.py` 里只换了 `_member_cast` 和 `_freshest` 两处，README 第 108、152、158、168 行、`决策树/通用-数据采集与加工流程.md` 第 70 行、三个测试文件跟着改。生产代码里读 `seen_by` 的地方（`decide/trees/healer.py:166,270`、`mage.py:369,397,403-431,1146`、`spotlog.py:115`、`common/samemap.py:40`）读的都是队员的列表或怪的映射，读 `cast` 的地方只读怪，heal-guard-app 两样都不读。

新分支只有 `test_one_viewer_sees_it_casting_another_does_not_the_latest_wins` 一条用例，四组时刻里没有平局；他自己的 look 和读失败的 look 的用例只测"在读"那一面。模块文档没写新的清空规则。

<details>
<summary>Issues (4)</summary>

1. **单独一份更晚的"没在读"就清掉读条**（低，likely）：`collector/record.py:265-275`、`collector/README.md:154-155`。场景：Owenheal 的 look 看到 Owenfrost 的 Fireball 还剩 2300 ms（共 3000），晚 2 到 3 ms 到的 Owenblade 的 look 里 0.8 码外的 Owenfrost 没有 `cast`（旧日志 2026-12-04 06:08:10 UTC 的真实读数，1 秒后同一条 Fireball 还剩 1300 ms），记录报 `cast: null`、`cast_seen: true`。修法：要么"更晚"加余量（如 `idle[name] > best["read_ts"] + 0.15`，盖住一轮 look 正常的到达间隔），要么照上一份评审的只加不改方案，`cast` 照记、另加 `idle_ts` 让守护决定；两种都要在 README 写明几个看的人同一时刻可能不一致，`cast: null` 可能是没被最晚那个人看到的读条。
2. **`idle` 原始时刻对毫秒 `read_ts`**（低，confirmed）：`collector/record.py:268` 存原始 `t`，`232` 把在读那份四舍五入到毫秒，`272` 拿两者比。场景：在读 1796776227.7074、没在读 1796776227.7073（早 0.1 ms）时清掉；两边都是 1796776227.7074 时清掉，都是 .7076 时照记。修法：第 268 行存 `round(t, 3)`，加一条平局用例（两边 1000.1234，照记）。
3. **新分支缺测试**（低，confirmed）：`collector/tests/test_record.py:505-518`、`553-558`、`560-570`。场景：`>` 改 `>=`、或者把他自己 look 里"没在读"的自己记进 `idle`，测试都照样通过；提交说明说"a looser comparison"被抓到，`>=` 没有。修法：加平局、他自己的 look 列出没在读的自己且时刻更晚、读失败的 look 里他没在读且时刻更晚、"没在读"夹在两份"在读"之间这几条。
4. **文档没跟上**（低，confirmed）：`collector/record.py:30-36` 仍写 "None when no viewer's look shows it casting"、`243-244` 没提清空；README 第 154 行"每个人看到的是服务器上同一条读条"和旧日志不符，第 155 行没写平局；`test_record.py:466` 测试名还叫 `..._seen_by_and_read_ts`。修法：模块文档和 `party_sightings` 说明加上清空规则和平局，README 第 154 行改成"几个看的人同一时刻可能不一致"，测试名换成 `viewer`。

</details>

<details>
<summary>Details</summary>

### 单独一份"没在读"的 look 能不能当定论

```
t0  五份 look 一起发出（record 一轮，poll_s 1）
 │   每台服务器在"发出"和"到达"之间某个时刻拼回复
 │     Owenheal 的 look：拼的时候 Owenfrost 还没开始读          ─┐
 │     Owentank 的 look：拼的时候 Fireball 已经开始              │ 到达顺序可以和拼的顺序相反
 ▼                                                              │
read_ts：Owentank .461        Owenheal .463   ◄─────────────────┘
记录：最晚到达的 Owenheal 看到没在读 -> Owenfrost.cast = null，其实他在读
```

数据来自旧 teamfight 的 `logs\mcp-debug.jsonl`：`t` 是回复到达后写日志的时刻，`ms` 是这次调用多久，只存回复的前 600 个字符，所以只看得到离看的人最近的一两个实体（`teamfight\lib\wowmcp.py:131,168-183`）。解析了 21.98 万份 look、18.4 万次一个队员出现在另一个队员的 look 里，其中 1890 次带 `cast`（最远 43.6 码）。

取读条中段的读数（已经读了 300 ms 以上、还剩 300 ms 以上），找另一个看的人 150 ms 内对同一个队员的 look：385 对也看到在读，25 对看不到（约 6%），看不到的人离他都在 0 到 3 码。再严一点，找"没在读"之后、原来那条读条预计结束之前，别人的 look 里同一个法术的 `left_ms` 和原来的倒计时对得上（差 300 ms 以内）的：有 12 份，那条读条一直在读。其中 8 份是读条刚开始（在读那份里只过去 0 到 103 ms，就是上图的情形），4 份在读条中段（过去了 0.65 到 1.15 秒），中段的一例就是 Issues 第 1 条的 Fireball。12 份里 7 份比在读那份晚 1 到 41 ms 到达，按新规则一定会清掉读条；另外 5 份和在读那份在同一毫秒（日志只记到毫秒），清不清看下一节说的舍入。

旧日志是旧 teamfight 各个脚本各自发的 look（`{"limit": 60}`），采集用 `LOOK_ARGS`，同一个工具、同一批服务器，`cast` 字段应该一样，但没有在采集的记录上量过，所以是 likely。粗算一下，一轮里四个人看一个正在读条的队员，最晚那个人看不到的机会大约就是这 6%，再加上每条读条开始的那一轮；上一份评审第 1 条修掉的情形要求读条恰好在一轮几份 look 的到达间隔里被打断（平时不到 0.1 秒），新规则引入的错误不一定比它修掉的少。

余量的做法里，0.15 秒盖住一轮 look 正常的到达间隔（seq 1417 五份在 42 ms 内，旧日志 look p99 111 ms），一轮被拉长、几份 look 前后差出几百毫秒时照样清（上一份评审的例子差 0.3 秒）。

### `idle` 和 `cast.read_ts` 的精度不一样

```python
# collector/record.py
232   read_ts=round(read_ts, 3) if isinstance(read_ts, (int, float)) else None)   # 在读那份：四舍五入到毫秒
266   t = (read_ts or {}).get(viewer)
267   if isinstance(t, (int, float)) and (idle[who] is None or t > idle[who]):
268       idle[who] = t                                                           # 没在读那份：原始时刻
272   if best is not None and idle[name] is not None and (best["read_ts"] is None or idle[name] > best["read_ts"]):
```

临时副本里用 `build_record` 跑（Owentank 看到 Owenheal 在读，Owenfrost 看到没在读）：

```
平局，三位小数           cast 1000.1            idle 1000.1            -> 照记
平局，原始值往下舍       cast 1796776227.7074   idle 1796776227.7074   -> 清掉
平局，原始值往上入       cast 1796776227.7076   idle 1796776227.7076   -> 照记
没在读的早 0.1 ms 到     cast 1796776227.7074   idle 1796776227.7073   -> 清掉
没在读的晚 0.3 ms 到     cast 1796776227.7076   idle 1796776227.7079   -> 照记
```

采集的时钟是 `time.time()`（`runner.py:116,373`），这台机器上是 Python 3.12 的 `GetSystemTimeAsFileTime()`，取到的值带亚毫秒的位数。线上快照 seq 2570（2026-12-09 00:30 UTC）里五份 `read_ts` 有两对相同（Owenlight、Owenheal 都是 .708，Owenfrost、Owenblade 都是 .707），一对 look 在同一毫秒到达不少见。这样的一对一个看到在读、一个看不到时，结果取决于被舍掉的位数，和"严格更晚才清"无关；守护那一半要是照记录里的 `read_ts` 自己核对，会和采集得出不同的结论。

第 268 行存 `round(t, 3)` 以后，和 `_member_cast`、队员自己的 `read_ts`（第 347 行）一致，"平局照记"按记录里看得到的数成立。临时副本里这样改，`test_record`、`test_runner` 全过。

### 新分支的测试缺口

临时副本里对 `collector.tests.test_record`、`collector.tests.test_runner` 跑了两个变异，都没被抓到：第 272 行 `>` 改成 `>=`（平局也清）；他自己的 look 里列了自己、没在读、时刻更晚时也记进 `idle`。

`test_one_viewer_sees_it_casting_another_does_not_the_latest_wins`（`test_record.py:505-518`）的四组时刻是 0.1 对 0.3、0.3 对 0.1、0.1 对 None、None 对 0.3，没有相同的。`test_its_own_look_is_never_used_for_itself`（553-558）只让他自己的 look 列出"在读"的自己；`test_a_target_you_is_the_viewer_and_a_failed_look_counts_for_nothing`（560-570）里读失败的 look 也只列"在读"的他。代码在这两处是对的（跳过发生在记 `idle` 之前），只是没有测试钉住。

Not tested：两份 `read_ts` 相同（一个在读、一个没在读）；他自己的 look 列出没在读的自己、时刻比别人的在读读数晚；读失败的 look 里他没在读、`read_ts` 更晚；三份以上读数里"没在读"夹在两份"在读"中间（临时副本里跑过，取最晚的那份在读）。

</details>

<details>
<summary>File map</summary>

- `collector/record.py`：模块文档和 `_member_cast` 说明里 `seen_by` 改 `viewer`；`_member_cast`、`_freshest` 换键；`party_sightings` 新增 `idle`（看到没在读的最晚原始 `read_ts`），比最新的在读读数严格更晚时 `cast` 为 `null`。
- `collector/tests/test_record.py`：`..._does_not` 改成 `..._does_not_the_latest_wins`（`left_ms` 1800，四组时刻），其余用例换键。
- `collector/tests/test_runner.py`、`common/tests/test_common.py`：换键。
- `collector/README.md`：队员字段、规则一节换成 `viewer`，第 155 行换成"最晚到达的那份算"。
- `决策树/通用-数据采集与加工流程.md`：`viewer`，加一句"最晚到达的那份算"。

完整改动：`git diff ec617c4 5dbcf92`。临时副本和分析脚本在 `%TEMP%\2\castbar-fu-scratch`（`probe.py`、`mutate.py`、`idlecheck*.py`），没有改工作区。

</details>

Verdict: APPROVED
