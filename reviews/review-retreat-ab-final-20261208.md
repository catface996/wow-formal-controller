# 撤退 a / b 和治疗挨打自保：最终审查（f1ee593..71e24b8）

审查范围是整个改动落到 main 后的样子，即 `git diff f1ee593 71e24b8`（95b6b7e、1e969c7、275a353、b1ba3bc、合并 3d2eda6，以及 Supervisor msg_06232534b4a9 要求一起审的 71e24b8）。模块 2 加了结束原因 `chased`（撤退 a）；治疗树的 `R_retreat` 加了撤退 b（`mobbed_heal` 组、`mobbed_instant`），以及 71e24b8 的 `self_guard`：治疗挨打时，血 < 80% 给自己上盾，< 70% 补恢复。前两次审查的 14 条都处理了。common 160、decide 1043（3d2eda6 上是 1039）、collector 175、longmove 301 全过；check.js 在 live 日志副本（12-08 归档加当前文件，87701 行）上 207118 passed、0 failed。没有 high 或 medium 的问题，剩下 4 条 low。文中的行号都按 71e24b8 计（即 `C:\Users\Administrator\Desktop\wow-retreat-ab3` 里的文件）。

Watch for：治疗自己被围、血 40% 时，`mobbed_instant` 在盾和恢复之后就放绝望祷言，比 20% 高。msg_06232534b4a9 的原话是"绝望祷言照旧只在 <20% 救急"，两者字面上冲突（confirmed，测试 `test_itself_mobbed_it_walks_and_casts_instants_only` 钉住的正是这个行为），请 Supervisor 确认。另外，MOBBED 的 `casting` 行也会把撤退 b 之前开始的读条读完：不看治疗是不是在挨打，也不算进 8 秒（confirmed，最多 2.5 秒）。

**Verdict**: APPROVED

## High-level view

撤退 a 的计数、10 码限制、5 秒断档和强怪记忆，都在模块 2 每轮一次的判断里，五个守护在同一轮离开 `R_retreat`。太强的判断和 longmove 的 `counts` 一致，只是把主力等级换成队伍平均等级。守卫用 longmove 自己的函数认，两条线和守卫开关在启动时用 longmove 的加载器读，导入或加载失败时回退到副本（7 / 3 / 1）。

撤退 b 只在治疗没挨打、主力 30 码内、这次撤退站立不到 8 秒、没有别人排在救急前面时，才停下给被围的队友读条；下一轮读不了就不停。实现者的四个开放选择都可以接受。live 上五个人都开着 `second_action`，所以 C2 的救急瞬发先放，不会让来路晚一轮。

71e24b8 的 `self_guard` 排在 `instant_heal` 后面、`mobbed_instant` 前面，只放瞬发，不管有没有人被围都生效，替代了"被 1–2 只打时自己只在 20% 救急"这个开放选择。治疗自己被围时，`mobbed_instant` 的盾和恢复都已放过，就放绝望祷言，这是 Watch for 里的第一条。

main 上的 D 在治疗的 prepare 里排在 `mobbed_track` 前面，撤退 b 和 `self_guard` 读到的是失败施法已经退回之后的等待。第二遍决策没发出去时记忆会恢复原样，不会改坏站立记账。G1 / G2 和采集模块的队员读条字段，和这次改动没有交集。

<details>
<summary>Issues (4)</summary>

1. **casting 行读完撤退 b 之外的读条**（low，confirmed）：`decide/trees/healer.py:1273`、`:1129`。撤退开始时还在读的战斗读条，在有人被围时会被读完，不看挨打、不看主力距离、不算进 8 秒。修法二选一：只为这次撤退里 MOBBED 行开始的读条 HOLD（记下读条开始的时间，和 `stand()["since"]` 对照）；或者 `busy` 时也调 `stand_mark` 记账。如果维持现状，就在 decide/README.md 写明。
2. **被围时绝望祷言在 20% 以上放**（low，confirmed）：`decide/trees/healer.py:1256`（`b_instant` 给自己 盾 → 恢复 → 绝望祷言），对照 `:723-741`（`self_guard` 不放绝望祷言）和 msg_06232534b4a9。请 Supervisor 确认"照旧只在 <20%"包不包括自己被围。如果包括，就去掉 `b_instant` 里自己的 `dp`，并改 `decide/tests/test_retreat_mobbed.py:241-252` 和两份文档里"自己 盾 → 恢复 → 绝望祷言"那句。
3. **几处文档没跟上**（low，confirmed）：`决策树/通用-决策流程.md:159` 的 SOK 节点没写"也没在挨打"，`:172` 的流程图里没有 `self_guard`；`decide/README.md:76` 仍写"没人危险就只跑"，`:80` 的 `self_guard` 挂在"治疗，有人被围（撤退 b）"下面，实际上不管有没有人被围都生效；`决策树/Owenheal-治疗-决策树.md:71` 第 2 行的链条里没有 `self_guard`，仍写"没人危险就不加血"。改的时候保留 CRLF。
4. **变异没被抓住的几处**（low，confirmed）：`common/retreat.py:519-520`（只在 status 里超过 5 秒时，npc / 守卫从记忆里取）；`common/config.py:90`（重读 common/config.json 时保留 longmove 的值）；`decide/trees/healer.py:923-931`（队友的攻击者：两个来源各自起作用、被控和已死的排除）；`:1025`（`danger_first` 的 40 码过滤）；`:718-741`（`self_hit` 认"目标是它"的怪、盾后面备选的恢复、80 / 70 的边界）。每处各补一条测试。

</details>

<details>
<summary>Details</summary>

### 实现者的四个开放选择

C2 的救急瞬发在走路中立刻放、C4 的瞬发让给往回走：可以接受。草稿 S2a（被围的 Owenlight 15%，开第二遍决策）里，第一轮第一个动作是给他的盾（`mobbed_heal/C2_danger`），第二个动作是同一行为了 Heal 发的停下；第二轮在公共冷却里 HOLD，第三轮读 Heal。主力在 23–30 码、不能停下时，按代码第二遍里这两行会返回 None（走路中、公共冷却里），轮到 `walk`；这一轮该重发时，移动就作为第二个动作发出（`pairing` 允许瞬发后接移动）。

"下一轮"检查假设主力每轮走 7 码：偏保守，估错时只是少停一次。撤退中主力停住只有两种情况：被定住，或者走不动，后者 6 秒后模块 2 就以 `stuck` 结束撤退。反方向的误差只在一轮超过 1 秒（延迟高）时出现：停下的那一秒可能白站，但仍受 8 秒上限约束。

挨打前开始的读条读完再走（≤ 2.5 秒）：和战斗里 C0 读条中不打断一致。范围上的问题见下一节。

### MOBBED 的 casting 行也读完撤退 b 之外的读条

位置：`decide/trees/healer.py:1273`（`("casting", busy, lambda c: HOLD)`），`:1089-1140`（`mobbed_track` 里有人被围时直接置 `mobbed_on`，不看读条是谁开始的）。

撤退中能开始读条的只有 MOBBED 行（`retreat_rooted` 开时还有 ROOTED 行）。另一种来源是撤退开始那一刻还在读的战斗读条，比如 C4 给坦克的 Heal。以前撤退第一轮的 `walk` 会发移动，把它打断。现在只要那一刻有人被围，`casting` 行就 HOLD 到它读完。这时不判断 `stand_why`，治疗自己被 5 只打着也照样站着；`stand_mark` 没被调用，这段时间不算进 8 秒，也不重记 `leg`。草稿 S1（`busy_until` 设在 2.4 秒后，Owenlight 被围，治疗身上分别有 0 只和 2 只怪）：两种情况都 HOLD 了 3 轮，`stood` 都是 0，第 4 轮才往回走。有 2 只怪时 `mobbed` 行写的是 `stand: "hit"`，人却站了 3 秒。

影响小：每次撤退最多一次、最多 2.5 秒，而且发生在撤退刚开始、队伍还没拉开的时候。但它不符合"挨打不站着读条"和"8 秒上限"两条决定的字面意思，文档里也没写。

```
撤退开始  ── 战斗里的 Heal 还剩 2.4 秒 ──┐
有人被围  → mobbed_on → casting 行 HOLD  │  不看 stand_why，8 秒不记
                                         └─→ 读完以后才轮到 walk
```

### 治疗自己被围时的绝望祷言

位置：`decide/trees/healer.py:1242-1262`（`b_instant`：自己 盾 → 恢复 → 绝望祷言），`:723-741`（`r_self_guard`：只有盾和恢复，docstring 写"Desperate Prayer ... stays r_heal's emergency"），`decide/tests/test_retreat_mobbed.py:241-252`（断言 40% 时依次放 [PWS, RENEW, DP]）。

msg_06232534b4a9 说"撤退中治疗只要正在被打（1 只以上）……绝望祷言照旧只在 <20% 救急"，而被围（≥ 3 只、< 50%）也是在挨打。按现在的代码，被围的治疗先由 `self_guard` 放盾和恢复；之后 `mobbed_instant` 里盾和恢复都不可放，就放绝望祷言。草稿 `scratch_self.py`（治疗自己 42%、身上 3 只、开第二遍决策）里，第 0 轮放盾，第 2 轮放恢复，第 4 轮在往回走的移动之后、作为第二个动作放绝望祷言，当时血 42%。实现者在提交说明里写了"mobbed_instant then the prayer"，保留的是 msg_f64cda038366 决定 1 的顺序。两条决定在这里冲突，需要 Supervisor 定一句。

不定为 medium 的理由：早放和晚放加的血一样多，早放还不怕最后一下爆发时来不及放。代价是掉到 20% 以下时，救急行只剩已经放过、还在等待的盾和恢复（绝望祷言冷却 10 分钟）。两种做法都说得通，问题在于代码、测试和最新这条话的字面不一致。

### 和 main 上新功能的交互

治疗的 prepare 顺序是 `learn` → `undo_failed_cast` → `hot_failed` → `dot_failed` → …… → `mobbed_track`。所以被打断或失败的读条先把 `busy_until` 退回去，`casting` 行不再 HOLD，挨打的治疗当轮就接着走；失败的盾 / 恢复先清掉计时，连续第二次失败等 3 秒（`repeat_wait`）。被接受后又失败的 Heal 会让 C4 行再读一次，最多耗掉 8 秒的站立时间。

第二遍决策（`decide/runner.py` 的 `second_pass`）没发出去时记忆恢复原样，所以停下之后第二遍里选中、又被 `pairing` 以"移动后不能读条"拒掉的 Heal，不会把 `stand()["act"]` 改掉。草稿 S2b 里停下 → Heal → 读条 → 读条 → Heal，`stood` 每轮加 1 秒。

G1 / G2 只在坦克的 C_fight 里，`R_retreat` 排在它们前面；`chased` 结束以后，G1 会对打 Owenheal 的更危险的怪嘲讽。采集模块的 `cast` / `cast_seen` / `cast_idle_ts` 这次没有被读，`busy()` 仍用 `busy_until`。`retreat_rooted` 关着时，`stand_track` 的定身分支由 `rooted_on` 挡住；`retreat_stuck_to` 只在坦克树里，这次没碰。其他四棵树的 `R_retreat` 没变（`Unchanged.test_the_other_four_trees_do_the_same`）。

### 模块 2 读 longmove 的危险线和守卫规则

导入链是 `common.config` → `common.retreat` → `longmove`（`__init__` 只有 docstring）→ `longmove.danger`（只导入 `math`），不成环，导入时不读写文件。守卫函数的导入和 `longmove_lines` 的加载都兜住了全部异常，回退时 start 行的 `retreat_danger_from` 会写明。`runner.Common` 用 `{**cfg, **lines}` 合并，longmove 的值优先；把顺序反过来的变异会被测试抓到。重读 common/config.json 时 `parse(raw, self.cfg)` 从当前值出发，所以这三个值会保留，但没有测试守着（Issue 4）。live 上没有 `longmove/config.json`，生效值是 longmove 的默认值 7 / 3 / 1，和副本相同。

### 文档

decide/README.md 和 `决策树/通用-决策流程.md` 仍是 CRLF（583 / 314 行 CRLF，0 行裸 LF），其余三份是 LF，和 main 一致。Issue 3 的几处，都是 275a353（`hit`）和 71e24b8（`self_guard`）只改了正文、没改流程图和总述留下的。

### 测试和变异

我在仓库外的副本里做了 36 个变异（3d2eda6 上 28 个，71e24b8 上 8 个），并把 3d2eda6 上没被抓住的 8 个在 71e24b8 上重跑了一遍，结果相同。被抓住的有 17 个：longmove 的值被副本覆盖、没用 longmove 的值、没有队伍等级时也算太强、正跑过来的怪也算强、`b_instant` 不看蓝、先恢复后盾、只给自己放、8 秒判断差一、任何动作都开始站立、"挨打"只看 status、撤退结束不结算站立、`casting` 也要 `stand_ok`、条件没了不等读条读完，以及 71e24b8 的需要 2 只、先恢复、被控的怪也算、排到 `instant_heal` 前面。

没被抓住、又有实际影响的列在 Issue 4。原因之一是 `mob_on` 每次都同时设置"怪的目标是他"和"他 status 里的攻击者"，所以只去掉其中一个来源，3 只照样数得够；被控、已死的排除在队友那边也没有测试。另外 5 个是等价变异：写记忆时的等级和类型（`strong()` 已经合并过）、主力未知时的 `main_near_next`（`stand_why` 先返回 `no_main`）、`stand_track` 的 `>=` 改 `>`（相等只发生在停下那一轮，而停下本身被排除）、`follow` 不结束站立（撤退中 `no_walk`，不会跟随）。还有 4 个只是 40 码、读条时间等于剩余时间、80% / 70% 这样的边界。

</details>

<details>
<summary>文件清单</summary>

- `common/retreat.py`：结束原因 `chased`（`_counted` / `_chase_note` / `_held` / `_chased`），`danger_line` / `too_strong` / `hostile_guard`，`strong` / `_strong_round`（强怪记忆）/ `_withheld`，`chase_withheld` 行，end / tick 行的新字段
- `common/config.py`、`common/config.json`：`retreat_chase_s`，`defaults()` 里的三份副本，`longmove_lines`
- `common/runner.py`：启动时读 longmove 的值，start 行的 `retreat_danger_from`
- `decide/trees/healer.py`：`MOBBED` 表、`mobbed_track`、`stand_*`、`stood` / `b_row` / `b_c2` / `b_c4` / `b_instant`，`c4_heal(order=)`，71e24b8 的 `self_hit` / `r_self_guard` 和 `R_retreat/self_guard`
- `common/tests/test_retreat.py`、`common/tests/test_common.py`、`decide/tests/test_retreat_mobbed.py`：撤退 a、撤退 b 和 `SelfGuard` 的测试
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：新日志行和节点名（`mobbed_heal`、`mobbed_instant`、`self_guard`）
- `common/README.md`、`decide/README.md`、`决策树/通用-决策流程.md`、`决策树/Owenheal-治疗-决策树.md`、`决策树/通用-数据采集与加工流程.md`：说明

完整改动：`git diff f1ee593 71e24b8`。草稿和变异都在仓库外的 `C:\Users\Administrator\AppData\Local\Temp\2\scratch-review-retreat-ab-final\` 里：`proj\`（3d2eda6）、`proj2\`（71e24b8），其中的 `logs\` 是 live 日志的副本；`scratch_b2.py`（S1、S2a、S2b）、`proj2\scratch_self.py`、`proj2\scratch_far.py`、`mutate.py`、`mutate2.py`。live 日志只读、没改。

</details>

Verdict: APPROVED
