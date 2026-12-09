# 小批次 1 审查：读条假推迟、跟随回差、地图来回跳提示、W-D 低项和三处测试（b14080a..e11d580）

审查范围：`git diff b14080a..e11d580`，worktree `C:\Users\Administrator\Desktop\wow-small1`，分支 small-1，七个提交，对应 next_small_batch.md 第 1–6 项和第 8 项。行号都按 e11d580。

1f7be10 把读条"被推迟"的门槛从固定的 0.2 秒改成这次读数的 look 延迟加 0.1 秒（至少 0.2 秒）。56d6eb0 在"没有主力"停掉跟随之后，要主力连续 2 轮在、而且满 1.5 秒才再跟。aa80a59 在模块 2 加了 ③b：60 秒内 A → B → A 记一行日志。659b893 改完 W-D 复审的低 1–5，POST /plan 多了 `would_stop`。另外三个提交只改测试。第 1、3、4、5、6、8 项和 Supervisor 的决定一致；六套测试、check.js 和三个变异脚本都通过，和 lootplus-1b 合并没有冲突。问题出在第 2 项：回差本来要挡的是"自己的位置跳走"，现在也挡住了最常见的那种"没有主力"，也就是主力这一轮的 look 没读到。

**Watch for:** 主力只有一轮读不到，跟随也要等回差（中，confirmed）。2026-12-09 治疗的 35 次 "stop_follow no main" 里有 33 次、法师的 35 次里有 30 次，都发生在 Owentank 那一轮 look 失败时（"Too many open files"），以前下一轮就重新跟上；法师来回跳只占 5 次。现在要晚 2 轮才跟。探针里坦克每轮走 7 码，跟上时的距离从 21 码变成 35 码；主力每三轮读失败一次时，跟随一直发不出去。地图来回跳提示对真的"出副本再进去"也会报（低，confirmed）：60 秒内出去再进来，五个人各记一行「建议炉石」。另有三处新行为没有测试守着（低，confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

读条：延迟 `bar_lag` 等于读数到达的时刻 `read_ts` 减去守护文件的 `source.ts`（采集这一轮发出 look 的时刻），门槛 `bar_slack` 取 max(0.2, 延迟 + 0.1)，没有 `source.ts` 时还是 0.2。采集器会丢掉晚到的回复，所以读条读数一定来自这一轮，延迟在 0 到 deadline（2 秒）之间。代价是慢的一轮会把门槛一起抬高：这次读数里不超过"延迟 + 0.1 秒"的真推迟会被当成延迟，要等下一次读数再判断。12-09 的 1,346 分钟里，每分钟最慢一轮的 p99 是 1.02 秒，只有 14 分钟出现过超过 1 秒的轮，而 look 只是一轮的一部分。

跟随回差：HOLD 只出现在 B 组和 T_travel 组的最后一条规则里，排在前面的规则（喝水、buff、读条、战斗里的移动）不受影响；战斗里停跟随用的是 "fight"，不记 `follow_lost`，打完架照常马上跟。问题在于 "no main" 有两个来源：一是自己的地图跳走，也就是 Supervisor 要挡的来回跳，这时 `c.main` 为空；二是主力这一轮没读到，`c.main` 还在，只是没有位置。12-09 绝大多数 "no main" 属于第二种，现在每次多停 2 秒。

地图来回跳放在模块 2 是对的：模块 2 每轮看得到五个人的地图，自己不做决定；这一步出错时只关掉它，守护文件逐字节相同（`test_flips` 有比较），所以这条提示不会停掉任何动作。规则照 Supervisor 的原话写（60 秒内 2 次变化，并且回到了离开过的地图），所以真的出去再进来也满足条件。

W-D 低项都改对了。种子脚本现在只给本次新建的条目和 `SEED_NAMES` 里的名字打 `seed`；在线上 `danger.json` 的副本上 dry-run，不会再有怪变成"一直拦"。

验证：六套测试、check.js、三个变异脚本（33、108、120 个变异）全部通过或被杀；我另写的 11 个变异杀掉 7 个。small-1 和 lootplus-1b 合并没有冲突，重叠 6 个文件，合并后的树测试通过。数字见 Details 最后一节。

<details>
<summary>Issues (3)</summary>

1. **主力一轮读不到也触发跟随回差**（中，confirmed）：`decide/trees/shared.py:1753-1757` 在主力存在、只是位置为空（这一轮 look 失败，`common/lead.py` 把它留在主力位上，`common/indicators.py:28` 给 `pos: None`）时也记 `follow_lost`，主力回来后要再等 2 轮才跟。12-09 治疗 35 次 "no main" 里 33 次、法师 35 次里 30 次属于这种情况；探针里跟上时离主力 35 码（以前 21 码），主力每三轮读失败一次时一直不跟。改法：只在这里没有主力时（`not main` 或主力是自己）才记 `follow_lost`；主力在、只是没读到位置时照旧（停跟随，下一轮马上跟）。补一个用例：Party 里坦克一轮 `ok=False`，治疗和法师下一轮就发 follow。`test_follow_flip` 里来回跳的用例照样要通过。
2. **地图来回跳提示对真的出入副本也报**（低，confirmed）：`common/flips.py:31-63` 只要 60 秒内出现 A → B → A 就报；比如出副本、重置、再进去，五个人各记一行关键事件「错误」「建议炉石」，照着做会白白用掉炉石（冷却 1 小时）。请 Supervisor 定：要求中间那张地图只停留很短（复现里地图 0 每次只停 1 轮，最长两轮 0.83 秒；过传送门有读图，会停好几秒），或者要求 3 次以上变化，或者在提示文字里加"进出副本时可忽略"。
3. **三处新行为没有测试守着**（低，confirmed）：我写的变异 r4（没在跟随时的 "no main" 也记 `follow_lost`：打完架第一轮主力没读到，跟随会多等 2 秒）、r5（跟随开着时也等回差）、r6（只有回到窗口里第一张地图才算来回跳：刚换过一次地图就开始跳，要等第一次变化过了 60 秒才报）都没有被测试杀掉。改法：补"没在跟随时没有主力，主力回来马上跟""跟随开着、`follow_lost` 还在时照常重发""窗口里先有一次真的换图，再 B → C → B 也报"三条断言。

</details>

<details>
<summary>Details</summary>

### 跟随回差挡住了"主力这一轮没读到"

`b_follow` 第 1753 行把三种情况都当成"没有主力"：`not main`、`not main.get("pos")`、主力是自己。第 1756 行在三种情况下都记 `follow_lost`，`main_track` 在 `not main.get("pos")` 时也会结束连续计数（第 1702-1704 行）。主力这一轮的 look 失败时，`lead.py` 在 `hold_s` 内仍让它当主力（文档原话："one failed read does not hand the main to the next member and back"），`indicators.py:28` 给它 `pos: None`，于是守护停跟随，主力回来后还要再等 2 轮。

线上数据（`logs/decide_Owenheal.jsonl`、`decide_Owenfrost.jsonl` 和 `collector.jsonl` 的副本，2026-12-09）：

```
                      no main 次数   同一轮 Owentank 读失败   其中下一轮(≤2.5 s)就重新跟上   重新跟上时 ≥10 码
Owenheal                  35                33                         32                         9
Owenfrost                 35                30                         28                         9
```

法师剩下的 5 次正是 16:28–16:32 的来回跳。读失败都是 "sidecar transport error ... Too many open files"，比如 06:49:15.77 坦克读失败，06:49:15.94 两人 stop_follow，06:49:16.57 两人 follow "Owentank 4 yd"。重新跟上时 ≥10 码的那 9 次，坦克正在走。

探针（`%TEMP%\s1rev\probe_unread.py`，`decide.tests.party.Party`，坦克每轮向前走 7 码），在 b14080a 和 e11d580 上各跑一遍：

```
坦克第 2 轮读失败一次：           b14080a 第 3 轮 follow "Owentank 21 yd"；e11d580 第 5 轮 follow "Owentank 35 yd"
坦克第 2、5、8 轮各读失败一次：   b14080a 第 3、6、9 轮都重新跟上；e11d580 从第 2 轮到第 11 轮一直不跟，第 11 轮时坦克已在 77 码外
```

跟随的人和主力跑得一样快，多落下的约 14 码要等主力停下才追得回来，离"脱战离主力不超过 5 码"比以前更远。T_travel（赶路不还手）的 `follow_main` 也是 `b_follow`，影响一样。每三轮失败一次是最坏情况，12-09 的数据里没有出现过：坦克 103 段"两次读失败之间的正常读数"里只有 1 段短于 2.2 秒。

改法只多一个条件：

```python
    if not main or not main.get("pos") or main["name"] == c.name:
        if not f:
            return HOLD
        if not main or main["name"] == c.name:   # nobody here (its own map flipped away): the main must stay first
            m["follow_lost"] = c.now
        return {"do": "stop_follow", "why": "no main"}
```

来回跳那几轮，法师在地图 90 上时其余四人都算"不在附近"，`c.main` 为空，所以照样会记下 `follow_lost`，`test_follow_flip` 的用例不受影响；主力只是没读到位置时，回到以前的做法。另一种做法是主力只有一轮读不到时干脆不停跟随（服务器跟随认的是主力 id），但这会改掉 b14080a 以前就有的行为，要由 Supervisor 决定。

### 地图来回跳的误报

误报探针（`%TEMP%\s1rev\probe_flip.py`）：五个人都在地图 90，第 10 秒走出到地图 0，第 45 秒再进 90。结果是第 45 秒五个人各一行 `{"maps": [90, 0], "changes": 2, "within_s": 35.0}`，控制台显示为关键事件「错误」、标签「位置」（`renderer.js:290`）。凡是在 60 秒内出去再进来（重置副本、走错门、进门后又退出来）都是这样。Supervisor 的原话（60 秒内来回换 2 次以上）字面上包括这种情况，但"像传送没走完，建议炉石"这句话在这里给错了建议。收紧办法见 Issues 第 2 条：复现里的"另一张地图"每次只停 1 轮，真过传送门有读图，会停好几秒；如果要求 3 次变化，复现会在 16:30:11 报，而不是 16:29:49。

### W-D 种子脚本和 would_stop

低 1 的核对：我把线上 `danger.json` 和 `logs/common.jsonl`、`logs/archive/common-*.jsonl` 复制到 `%TEMP%\s1rev\new`，在副本上跑 `scripts/seed_longmove_danger.py --dry-run`。dry-run 不访问 8772，也不写文件，没有碰线上数据。结果：读到 45 次撤退开始，0 个新条目，没有新增的"一直拦"；副本里一直拦的仍然只有 Mor'Ladim、Ursol'lok（seed）和 Tarren Mill Deathguard（guard）。b14080a 的脚本用 `seed=True` 学习，会把 Boulderfist Mauler 也标上。

低 2：`_danger_first_walk`（`longmove/engine.py:761`）只查起点在主力 `START_AT_MAIN_YD` 内的那段步行，不查终点；会被拒时不写这一句（第 792 行）。简报判断"有新鲜位置"时用的是 `from_main=True`，所以同一只怪不会既出现在 `would_stop` 里，又出现在简报里。

### 测试、变异和合并的数字

六套测试在 `%TEMP%\s1rev\new`（`git archive e11d580`）里依次在前台运行，带 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`：decide 1,224、longmove 489、collector 282、common 173、lootplus 272、route 16 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（复制，没有建 junction）：161,770 项通过、0 项失败，74,873 行真实日志，0 行缺格式。

三个变异脚本在 wow-small1 里运行（只读工作树，改动在 `%TEMP%` 的副本里做，每次副本里 0 个 `__pycache__`）。`mutations_small1.py`：基线通过，33 个变异全部被杀（第 1 项 7 个、第 2 项 11 个、第 3 项 9 个、第 5 项 2 个、第 6 项 4 个）。`mutations_danger.py`：基线 156 个测试通过；新测试跑 27d8975 时 19 个全挂，修改轮测试跑 cc7b8a1 时 9 个全挂；108 个变异全部被杀。`mutations_breath.py`：基线通过，120 个变异全部被杀，其中 "pa" 组的 4 个就是第 8 项补的 p1、p3、p4、q1。

我另写的 11 个变异（`%TEMP%\s1rev\mine.py`，用同一个 harness）杀掉 7 个：r1 延迟改用守护文件自己的 `ts`、r2 去掉 `lag_s`、r7 `within_s` 改从最后一次变化算、r8 不记 map_flip 的 `stage_error`、r9 / r10 start 留下 `would_stop` 的文字或键、r11 最后一次尝试之后也 sleep。存活 4 个：r3（门槛处 `>` 改 `>=`，只在浮点数恰好相等时不同，算等价变异），以及 r4、r5、r6（见 Issues 第 3 条）。

合并：lootplus-1b 已经包含 b14080a（merge-base 就是 b14080a）。`git merge-tree --write-tree small-1 lootplus-1b` 退出码 0，得到树 4a4cb58，没有冲突。两边都改了的文件有 `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md`、`longmove/engine.py`、`longmove/http.py`、`longmove/tests/test_http.py`。`engine.py` 里两边的改动块不挨着：small-1 在 684–815 行，lootplus-1b 的改动在 172–1899 行之间的其他位置。合并后的树（`%TEMP%\s1rev\merged`）：longmove 498、lootplus 314、decide 1,224 个测试通过，check.js 161,783 项通过、0 项失败。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`BAR_LAG_PAD_S`、`bar_lag`、`bar_slack`，`follow_cast_bar` 的门槛和 `lag_s`；`FOLLOW_BACK_ROUNDS` / `FOLLOW_BACK_S`、`main_track`、`main_steady`，`b_follow` 记 `follow_lost`、回差 HOLD。
- `decide/trees/healer.py`、`decide/trees/mage.py`：prepare 里调 `main_track`。
- `common/flips.py`（新）：③b `MapFlips`。
- `common/pipeline.py`、`common/runner.py`：③b 作为可单独关掉的一步，`flip_lines` 写进 common.jsonl。
- `longmove/engine.py`：`_danger_places(main_walk)`、`_danger_first_walk`，`_with_danger_brief` 的 `would_stop` 和提示顺序。
- `longmove/http.py`、`longmove/README.md`：`would_stop`、提示位置、这次不用跑种子。
- `scripts/seed_longmove_danger.py`：只给新条目打 `seed`，打印新增的"一直拦"。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`lag_s`、`map_flip` 行、`STAGE_ZH.map_flip`。
- `decide/README.md`、`common/README.md`、`决策树/通用-决策流程.md`、`决策树/通用-数据采集与加工流程.md`：三项的说明。
- 测试：`decide/tests/test_castbar.py`、`test_follow_flip.py`（新）、`test_breath.py`，`common/tests/test_flips.py`（新），`longmove/tests/test_engine.py`、`test_danger.py`、`test_http.py`，`collector/tests/test_party_items.py`；变异脚本 `decide/tests/mutations_small1.py`（新）、`mutations_breath.py`、`longmove/tests/mutations_danger.py`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small1 diff b14080a..e11d580`。审查用的副本、探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s1rev\`。

</details>

VERDICT: NEEDS_CHANGES
