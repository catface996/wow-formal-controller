# 队员读条：`cast` 回到最新的在读读数，另加 `cast_idle_ts` 报"没在读"的最晚时刻（复审终审）

评审范围是 3e4aa74（`git diff 5dbcf92 3e4aa74`；其中 `reviews/review-castbar-a-collector-20261208.md` 是中间的 bd5cb5b 带进来的，不属于这次提交）。它回答复审跟进 review-castbar-a-collector-followup-20261208 的 4 条低项：`cast` 不再被更晚到达的"没在读"清掉，又是 ec617c4 评审通过的"最新的在读读数"；新加只加不改的队员字段 `cast_idle_ts`，记这一轮看到他没在读的那几份 look 里最晚的到达时刻，四舍五入到毫秒，和 `cast.read_ts` 精度一样，怎么判断交给守护那一半。要求核对的几种情形代码都对，读队员字段的地方都不受影响，问题都在测试和文档。collector 175 条、common 118 条测试通过。

**Watch for**：(1) 新字段有三处行为测试没钉住：取"最晚"还是取"成员顺序里最后一个"、`ok: false` 的队员有没有 `cast_idle_ts`、带实体的读失败 look（加载中）算不算，临时副本里三个变异都没被抓到（低，confirmed）；(2) 模块文档、README 第 157 行和测试说明把旧日志里两份不同样本的数字写成包含关系："410 对里 25 对不一致，其中 12 对照常倒数（8 对在读条刚开始）"，可是 25 对来自读条中段（已读 300 ms 以上），读条刚开始的 8 对不可能在里面（低，likely）；(3) README 第 109 行和模块文档写"毫秒"，读起来像单位是毫秒，实际是精确到毫秒的秒数（`1000.123`）（低，confirmed）。

**Verdict**: APPROVED

## High-level view

错的方向又回到 ec617c4：有人看到在读，`cast` 就照记，记录不会把正在读的条报成"没在读"；读条被打断时 `cast` 会照旧报到原来的结束时刻，反证是 `cast_idle_ts` 比 `cast.read_ts` 晚。比较和取舍都留给守护那一半，现在没有决策读队员的 `cast`，这次提交不改变任何守护的行为。

要求核对的边界：他自己的 look 在记 `idle` 之前就跳过（`record.py:262`，`who == viewer`）；读失败的 look，包括加载中那种带实体、带 `read_ts` 的，整份跳过（`record.py:256`）；时刻不知道和 `bool` 都不记（`272`）；`round(t, 3)` 和 `_member_cast` 第 236 行同一个舍法，同一毫秒的两份读数得出相等的值；`ok: false` 的队员也有这个字段（`367` 在 ok 分支外）。临时副本里逐个跑过：原始值 .7074 对 .7074、.7073 对 .7074 都得到相等的 `.707`；加载中的 look 在 1000.9 看到他没在读，`cast_idle_ts` 仍是 `null`；他自己读失败、别人在 1000.2 看到他没在读，得到 1000.2。

`MEMBER_KEYS` 加了 `cast_idle_ts`（`record.py:60`），`test_record.py:44,68,480` 的整组键比较照样成立。模块 2 把 `members` 原样放进 `collected`（`common/pipeline.py:167`）；decide 里读 `cast` 的地方只读怪（`healer.py:159`、`mage.py:700`、`paladin.py:271`、`rogue.py:208`、`tank.py:793`、`spotlog.py:95`）；longmove 的 `member_view` 只挑自己要的键（`longmove/tests/test_http.py:600` 用 `MEMBER_KEYS` 造样本）；heal-guard-app 只读队员的 `id` 和人数（`main.js:138,464`）。

新测试盖住了平局、舍入、他自己的 look、没有时刻、谁都看不到他，但"取最晚"那组数据里最晚的恰好也是循环里最后一个，`ok: false` 的队员没测这个字段，读失败的 look 用的是一份没有实体的回复，这三处改坏了测试照样全过。

文档在模块文档、`party_sightings` 说明、README 字段表、规则一节、`ok: false` 那条和 `决策树/通用-数据采集与加工流程.md` 第 70 行都加了 `cast_idle_ts`。剩下的是旧日志数字之间的关系写错了，以及"毫秒"的写法会让读的人当成单位。

<details>
<summary>Issues (5)</summary>

1. **"取最晚"没被钉住**（低，confirmed）：`collector/tests/test_record.py:523-530`，代码在 `collector/record.py:274-275`。场景：把 `t > idle[who]` 换成无条件覆盖，成员顺序里最后一个看到他没在读的人说了算，测试全过；线上成员顺序和 look 到达顺序无关，会报出比最晚早的时刻。修法：把两份时刻对调（Owentank 1000.4、Owenfrost 1000.2），或者像 `test_two_viewers_the_freshest_look_wins` 那样再用倒序的成员跑一遍。
2. **`ok: false` 的队员的 `cast_idle_ts` 没测**（低，confirmed）：`collector/record.py:366-367`，README 第 110、159 行。场景：只给 ok 的队员写 `cast_idle_ts`，测试全过。修法：在 `test_cast_idle_ts_the_latest_not_casting_look_never_its_own` 里把 Owenheal 自己的 look 换成 `{"_error": "timeout"}`，断言仍是 1000.4。
3. **带实体的读失败 look 没测**（低，confirmed）：`collector/tests/test_record.py:531-533`，代码在 `collector/record.py:116-117,256`。场景：测试里的失败 look 没有 `entities`，去掉跳过时只是崩溃；加载中的 look（`level` 0，带实体，`runner.py:373` 也给了 `read_ts`）不跳过时测试全过。修法：把 Owenfrost 那份换成 `look([5, 0, 0], [idle_h], level=0)`、时刻 1000.4，断言 1000.2。
4. **旧日志数字写成包含关系**（低，likely）：`collector/record.py:37-38`、`collector/README.md:157`、`collector/tests/test_record.py:507`（提交说明同样）。场景：25 对来自读条中段（已读 300 ms 以上），12 份里读条刚开始的 8 份（只过去 0 到 103 ms）不在其中，"12 of 25"不成立；按"不一致里一半是误报"定守护的阈值会估错。修法：分开写，例如"读条中段几乎同时的 410 对读数里 25 对不一致；另外有 12 次'没在读'之后同一条读条照常倒数，8 次在读条刚开始"，测试说明去掉"of 25"。
5. **"毫秒"像单位**（低，confirmed）：`collector/README.md:109`、`collector/record.py:36,248`。场景：照第 109 行"最晚的到达时刻（毫秒）"写 `cast_idle_ts / 1000`，时刻全错；README 第 157 行也没说两者相等怎么读。修法：写成"秒，精确到毫秒（和 `cast.read_ts` 一样）"，第 157 行加一句"相等表示同一毫秒到达，分不出先后"。

</details>

<details>
<summary>Details</summary>

### 三处没被测试钉住的行为

临时副本里对 `collector.tests.test_record`、`collector.tests.test_runner` 跑了三个变异，都照样全过：

```
SURVIVED  record.py:274-275  去掉 t > idle[who]，成员顺序里最后一个看到他没在读的人说了算
SURVIVED  record.py:367      cast_idle_ts 只给 ok 的队员（ok: false 时是 None）
SURVIVED  record.py:256      加载中（level 0）的 look 不跳过
```

第一个：`test_cast_idle_ts_the_latest_not_casting_look_never_its_own`（`test_record.py:523-530`）里 Owentank 1000.2、Owenfrost 1000.4，`MEMBERS3` 的顺序是 Owentank、Owenheal、Owenfrost，最晚的恰好是循环里最后一个。提交说明里被抓到的是"取最早"，"取最后一个"在这组数据上和"取最晚"分不开。线上成员顺序是配置里的顺序，写成"最后一个"会报出比最晚早的时刻，守护会以为那份"没在读"早于在读那份。

第二个：README 第 110、159 行写明 `ok: false` 的人照样有 `cast_idle_ts`，但两条新测试里 Owenheal 自己的 look 都是好的；`test_a_target_you_is_the_viewer_and_a_failed_look_counts_for_nothing`（`578` 起）里他读失败，只测了 `cast`。

第三个：第 531-533 行的失败 look 是 `{"error": "look: ERR server busy"}`，没有 `entities`，`look_error` 判它 "bad look reply"；去掉跳过时测试失败只是因为在 `lk["entities"]` 上崩了。线上带着实体、带着 `read_ts`（`runner.py:373`，回复一到就记时刻）却不能用的是加载中的 look（`record.py:116-117`，`self.level == 0`）。

### 410、25、12 三个数的关系

复审跟进的 Details 里，25 对来自"读条中段的读数（已经读了 300 ms 以上、还剩 300 ms 以上），找另一个看的人 150 ms 内的 look"：385 对也看到在读、25 对看不到，合起来 410 对。12 份是另一次查找："没在读"之后、原来那条读条预计结束之前，别人的 look 里同一个法术的倒计时对得上；其中 8 份在读那份里只过去 0 到 103 ms，不满足"已经读了 300 ms 以上"，不在 25 对里，最多 4 份中段的能在里面。

3e4aa74 写成了包含关系："of 410 near-simultaneous pairs 25 disagreed, and in 12 the bar went on counting down after the 'not casting' one, 8 of them at the bar's start"（`record.py:37-38`），README 第 157 行"410 对几乎同时的读数有 25 对不一致，其中 12 对……（8 对在读条刚开始）"，测试说明"in 12 of 25 such pairs the bar went on"（`test_record.py:507`），提交说明也一样。上一份评审"再严一点"的说法容易读成子集；原始分析脚本已经不在（`%TEMP%\2\castbar-fu-scratch` 不存在），没能重算，所以是 likely。数字只用来说明几个人看到的会不一致，这个结论不变。

</details>

<details>
<summary>File map</summary>

- `collector/record.py`：模块文档加 `cast_idle_ts`；`MEMBER_KEYS` 加键；`party_sightings` 不再清 `cast`，"没在读"的时刻排除 `bool`、四舍五入到毫秒后取最晚，放进 `cast_idle_ts`；`build_record` 把它写进每个队员（含 `ok: false`）。
- `collector/tests/test_record.py`：`..._latest_wins` 改成 `..._both_are_reported`（加平局和舍入）；新 `test_cast_idle_ts_the_latest_not_casting_look_never_its_own`；测试名里的 `seen_by` 换成 `viewer`。
- `collector/README.md`：样例加 `"cast_idle_ts": null`；字段表、`ok: false` 那条、"队员自己的读条"规则一节（三个字段、两样都报、旧日志数字）。
- `决策树/通用-数据采集与加工流程.md`：第 70 行"两样都报"。
- `reviews/review-castbar-a-collector-20261208.md`：bd5cb5b 的评审文件，不是 3e4aa74 的改动。

完整改动：`git diff 5dbcf92 3e4aa74`。临时副本和脚本在 `C:\Users\Administrator\AppData\Local\Temp\castbar-final-scratch`（`probe.py`、`mutate.py`），没有改工作区。

</details>

Verdict: APPROVED
