# 小批次 1 修改轮复审：主力没读到不进回差、来回跳要求另一张地图只停 ≤ 5 秒（196a202..58ea181）

审查范围：`git diff 196a202..58ea181`，worktree `C:\Users\Administrator\Desktop\wow-small1`，分支 small-1，两个提交。039a95e 改第 1 条（中）并补第 3 条（低）的测试，58ea181 改第 2 条（低）。行号都按 58ea181。

上一轮的三条都按 Supervisor msg_69aed679c9ad 的决定改好了。主力在、只是这一轮没读到位置时，`b_follow` 照旧停跟随，但不记 `follow_lost`；`main_track` 不把这一轮算进连续轮数，也不因它结束计数。探针结果和 b14080a 逐轮相同：坦克读失败一次，下一轮就跟上，距离 21 码。来回跳现在要求离开那张地图到回来不超过 5 秒（`STAY_MAX_S`）：出去 30 秒再进来不再报，16:29:49 和 16:31:53 两次提示照旧。r4、r5、r6 都有测试杀掉。这一轮只改了 9 个文件（见 File map），批次里别的东西没动。六套测试、check.js、`mutations_small1.py`（46 个变异）和我另写的 6 个变异全部通过或被杀。

**Watch for:** `STAY_MAX_S` 的理由写错了（低，likely）。`common/flips.py:21` 和 `common/README.md:77` 说过传送门要读图、会在另一张地图上停好几秒。这句话出自我上一轮的审查，当时没有核对。12-09 的采集日志里，"loading" 只在登录时出现过，过副本门时一次都没有。所以进门马上退出来（或出门马上进去），只要在 5 秒内走完，五个人照样各记一行「建议炉石」。另有一个罕见的叠加情况，我不建议改（低，confirmed）：坦克读失败和法师自己跳走正好在同一轮时，回差会少挡一次。

**Verdict**: APPROVED

## High-level view

跟随：`b_follow`（`decide/trees/shared.py:1762-1767`）现在只在附近真的没有主力，或者主力就是自己时，才记 `follow_lost`。`main_track`（第 1706-1707 行）遇到主力还是这次计数的那个人、只是没有位置的一轮，直接返回，不加轮数也不结束计数。换成另一个主力，而且它也没有位置时，照旧结束计数。实现方补的这两条判断都对；结束计数只会让一次真的"没有主力"之后的跟随晚一点。剩下的缺口是：守护分不清"坦克没读到"和"自己跳走了，坦克又正好没读到"，后一种按前一种处理。

来回跳：`common/flips.py:56-60` 给每张地图记最后一次离开的时刻，回到这张地图时，离开到回来不超过 5 秒（含 5 秒，和 Supervisor 说的"≤ 5 秒"一致）才算。从最后一次离开算是必需的，否则"出去 30 秒再进来，之后又快速跳一次"就报不出来。A → B → C → A 把 B 和 C 加在一起，就是离开 A 的总时间。12-09 的五次实际停留是 0.74 到 1.91 秒，离 5 秒还差 3 秒以上。

遗留的误报：5 秒能挡住"重置副本、走错门"，前提是在另一张地图上要停超过 5 秒。日志里过传送门不会读出 loading，所以停多久只看走了多久，进门马上退出来仍然会报。这一点要让 Supervisor 知道。

<details>
<summary>Issues (1)</summary>

1. **5 秒的理由写错了，进门马上退出来照样报**（低，likely）：`common/flips.py:19-22` 的 "the portal's loading screen alone takes several seconds" 和 `common/README.md:77` 的"真的过传送门有读图，在另一张地图上要停好几秒"没有根据。采集器每次状态变化都记一行（`collector/runner.py:917-919`）。12-09 的 "loading"（`collector/record.py:137-138`：look 读到 0 级）只在 00:07、02:31、08:27 的登录和 16:31:34 法师重新进世界时出现过，每次 2 到 4 秒。trail_cut 行显示 14:52–14:56 五人先后进了地图 90，16:39–16:41 四人回到地图 0，这两段时间里没有一行 loading（只有 16:40:55 五人同一轮 "server busy"）。探针里第 10 秒进门、第 13 秒出来，五个人各记一行。改法：把这两句改成已知的事实（12-09 来回跳在另一张地图上停了 0.74 到 1.91 秒；重置副本、走错门回来通常要走得更久；进门马上退出来、5 秒内回来的仍然会报），再请 Supervisor 确认是照旧用 a)，还是再加上一轮选项 c) 的文字"刚进出副本可忽略"。代码不用改。

</details>

<details>
<summary>Details</summary>

### 主力没读到：探针和逐轮对比

上一轮的探针 `%TEMP%\2\s1rev\probe_unread.py`（`decide.tests.party.Party`，坦克每轮向前走 7 码）在 58ea181、e11d580、b14080a 上各跑一遍：

```
                         58ea181 = b14080a                       e11d580
坦克第 2 轮读失败一次     第 3 轮 follow 21 yd                     第 5 轮 follow 35 yd
第 2、5、8 轮各失败一次   第 3、6、9 轮 follow 21 / 42 / 63 yd      第 2 到 11 轮一直不跟
打完架第一轮              第 3、6、9 轮 follow 21 / 42 / 63 yd      同左
```

58ea181 的三组输出和 b14080a 逐行相同。用 `test_mage.Sim`（模块 2 的真实 pipeline 和 lead.py 的 hold，加上守护的 runner）跑 16:28–16:32 的模式（`%TEMP%\2\s1fu\probe_guard.py` 的 `flips_plain`），58ea181 只有开头那一对，也就是真的离开那一次；b14080a 每次跳回出口都发一对 follow / stop_follow。

### 叠加情况：坦克读失败的那一轮法师正好跳走（低，confirmed，不建议改）

守护判断"不在附近"时只看有位置的队员（`decide/context.py:64`）。所以坦克这一轮没读到时，就算法师自己的读数在地图 90，坦克也还算"在"，这一轮按"主力在、只是没读到"处理。`probe_guard.py` 里有两种情况。第一种：跳走的第一轮正好碰上坦克读失败。这一轮停跟随但不记 `follow_lost`，下一轮回到出口就马上跟，再跳走就多一对 follow / stop_follow（`unread_on_first_flip_away`；e11d580 没有这一对）。第二种：回差等待中跳走的那一轮正好碰上坦克读失败。`main_track` 跳过这一轮，不结束计数，法师回到出口后的第 2 轮就跟，比 e11d580 早 2 轮（`unread_while_inside_mid_wait`）；之后再跳走，就多一对。不管哪种，多出来的也只是 b14080a 每次跳都会发的那一对，下一次跳走时 `follow_lost` 会照常记下。

这种叠加很少见。12-09 坦克有 161 行读失败的状态变化，16:28–16:32 之间采集器没有坦克的状态行，五次跳走都没碰上。`test_the_flips_still_wait_with_unread_rounds_between`（`decide/tests/test_follow_flip.py:217-223`）只让坦克在法师回到出口时读失败，没有覆盖这种情况。要堵上，可以只在附近还有别的有位置的队员时，才把没读到的主力当作"在"。这要给守护加一条新的判断，换来的只是很少见的一对动作，我不建议现在改。

### 来回跳：实际时间回放和误报探针

`%TEMP%\2\s1fu\probe_flip_live.py` 用 12-09 `decide_Owenfrost.jsonl` 副本里 16:28–16:33 的 follow / stop_follow 重建法师每轮的地图：src 就是采集轮号，follow 那轮在出口，stop_follow 那轮在里面；记录时刻取动作时刻减 0.06 秒。喂给 `MapFlips` 后，58ea181 在 16:29:49.77（src 25040）和 16:31:53.86（src 25164）各报一次，和 e11d580 相同。五次停在地图 0 的时间是 1.01、1.06、1.06、0.74、1.91 秒，最后一次是两轮。

合成的五人场景：出去 30 秒再进来，0 行（e11d580 有 5 行）；出去 5 秒，5 行；出去 6 秒，0 行；第 10 秒进门、第 13 秒出来，5 行，就是 Issues 第 1 条说的情况。上一轮的 `probe_flip.py`（第 10 秒出去，第 45 秒进来）在 58ea181 上 0 行。

### 测试、变异和数字

六套测试在 `%TEMP%\2\s1fu\new`（`git archive 58ea181`）里依次在前台运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`：decide 1,232（上一轮 1,224，新增 8 个）、longmove 489、collector 282、common 178（上一轮 173，新增 5 个）、lootplus 272、route 16，全部通过。

check.js：审查过程中线上日志在 00:00 轮换了，轮换后的线上日志副本只有 294 行，1,216 项通过、0 项失败。改用 `logs/archive/*-20261209-*.jsonl` 的副本（按原文件名放进副本的 `logs/`）：186,085 项通过、0 项失败，85,537 行真实日志，0 行缺格式。

`decide/tests/mutations_small1.py` 在 wow-small1 里运行：基线通过（退出码 0；基线失败时这个 harness 以 2 退出），46 个变异全部被杀，其中本轮新加 13 个（f1 4 个、r4–r6、f2 6 个），副本里 0 个 `__pycache__`。脚本说明里列为等价、没有写进去的那个变异（去掉 `main["name"] == c.name`）确实等价：只有治疗和法师的树调用 `b_follow`（`healer.py:1431`、`mage.py:2144`），主力链是 Owentank → Owenlight → Owenblade（`common/config.json:2`）。

我另写的 6 个变异（`%TEMP%\2\s1fu\mine_fu.py`，同一个 harness）全部被杀：fu1 主力没读到时保持跟随（HOLD），fu2 停留只算最后一张地图，fu3 `left` 按到达的地图记，fu4 跳过的一轮刷新 `t`，fu5 6 秒也算来回跳，fu6 跳过的一轮重置 `since`。

范围核对：`git diff e11d580..196a202` 只加了上一轮的审查文件。`git diff 196a202..58ea181` 的代码改动只有 `shared.py` 的一个跳过分支和一个条件，以及 `flips.py` 的 `STAY_MAX_S` 和 `left` 循环，其余是测试、变异脚本和文档。两个旧测试换了输入：`test_a_chain_back_to_the_first_map_is_one` 改成几秒的间隔，`test_the_60_s_window_on_both_sides` 改为测这次来回跳什么时候结束。原来的输入在新规则下停留都超过 5 秒，不改就什么都测不到。60 秒边界仍由变异 `i3 the window's end left out` 守着。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`main_track` 跳过主力没读到的一轮（1706-1707），`b_follow` 只在真的没有主力时记 `follow_lost`（1765-1766），两处 docstring。
- `common/flips.py`：`STAY_MAX_S = 5.0`，`left` 改为"地图 → 最后一次离开的时刻"，docstring。
- `decide/tests/test_follow_flip.py`：`UnreadMain`（一次、每三轮一次、连续两次读失败，回差中途读失败，跳动中读失败），`Others` 的 r4、r5 用例，`Track` 的跳过用例。
- `common/tests/test_flips.py`：5 秒边界、30 秒出入、最后一次离开、A → B → C → A、r6 用例、五人出入（`InModule2`）。
- `decide/tests/mutations_small1.py`：f1、r4–r6、f2 共 13 个变异，改了一个旧变异的匹配文字。
- `common/README.md`、`decide/README.md`、`决策树/通用-决策流程.md`、`决策树/通用-数据采集与加工流程.md`：两条规则的说明。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small1 diff 196a202..58ea181`。审查用的副本、探针和变异在 `C:\Users\Administrator\AppData\Local\Temp\2\s1fu\`，上一轮的探针在 `...\Temp\2\s1rev\`。

</details>

VERDICT: APPROVED
