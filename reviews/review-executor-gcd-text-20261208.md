# 执行器：服务器明说 "on the global cooldown" 的拒绝一律按公共冷却处理

审查对象：工作树 `C:\Users\Administrator\Desktop\wow-exec-gcd`，分支 `executor-gcd-text`，提交 8a82f74，对比 a3e1ea6（`git diff a3e1ea6 8a82f74`）。实盘数据取自 `wow-formal-control\logs\decide_*.jsonl`，2026-12-08 00:00–14:28 UTC。main 现在是 5caeebe，a3e1ea6 之后没有提交碰过这两个文件和下面提到的两份文档。

8a82f74 让 `classify()` 先看回复里有没有 "global cooldown"，有就返回新的 `gcd`（`decide/execute.py:112-113`）。施法遇到它时不再看离上次受理多久、技能有没有自己的冷却，一律标记 `GCD_WAIT_S`（0.5 秒）并结束这一轮的备选链（`execute.py:307-312`），物品加了同样的分支（`execute.py:358-361`）；五个守护经 `decide/__main__.py:42` 共用这个 `Executor`，一处改动五个都生效。今天这句回复出现 285 次（10:11:51 起），旧代码把其中 8 次当成技能自己的冷却：Owenfrost 的 Fire Blast 4 次各锁 4 秒，Owenlight 的自救两次（13:59:41.95、14:17:04.50）把 Divine Protection 和 Lay on Hands 各锁 15 秒，两次之后它都死了（13:59:58.69、14:17:09.38）。新代码把这 8 次都改判为公共冷却，其余 10 种拒绝文本的归类不变，没有哪条真冷却的文本含 "global cooldown"。583 个测试全过，12 个变异杀掉 10 个。

Watch for：
1. 服务器真冷却的新写法 "spell not ready (on cooldown) (N ms left)"（今天 Owentank 的 Bloodrage 2 次）没有测试钉住它仍归为 cooldown：把 "ms left" 也当公共冷却的变异，583 个测试照样全过（confirmed）。今天的数据里没有这种误判，缺的是测试。
2. 中文文档没跟上（confirmed）：`decide/README.md:142-149` 仍写"服务器对公共冷却和技能自身冷却回的是同一句 not ready"，`决策树/通用-决策流程.md:232、239、250` 没写按回复文本认公共冷却。之前改执行器的 870b888、803e8e3 都同步改了这两份文档。

**Verdict**: APPROVED with suggestions

## High-level view

归类改成文本优先。"global cooldown" 的检查排在 "cooldown" / "not ready" 前面，所以 "on the global cooldown (N ms left)" 不会再落进技能冷却。今天 11 种拒绝文本里只有这一种的归类变了；真冷却的两种写法（"spell not ready (on cooldown)" 和带 "(N ms left)" 的）都不含 "global"，仍走原来按时间区分的那条路。

用 14:17:04.50 的两条回复重放新代码：Divine Protection 判为公共冷却、标记 0.5 秒，这一轮停下，Lay on Hands 不再发（它当时同样被公共冷却拒了），两个都不锁，0.85 秒后的下一轮 Divine Protection 会再发。旧代码那一轮是 `assist/idle`。13:59 那次，旧代码要等锁满 15 秒，在 2% 血时才放出 Divine Protection。

圣骑士树里只有 `learn` 的 `loh_t` 读 `tried[].why == "cooldown"`（`decide/trees/paladin.py:292-294`）。新标签是 `gcd`，公共冷却的拒绝不再把 Lay on Hands 记成一小时冷却，已有测试守着这条。其他树只读 `target`、`transport` 和法师的 Polymorph 结果，对它们没有变化。

固定等 0.5 秒、不用回复里的毫秒数，在每秒一轮下是对的：标记总在下一轮前过期，剩余时间比轮间隔长时只多一次被拒的调用（今天 1 次），不会锁。按毫秒数标记反而会让技能在下一轮显示"没好"，树会落到下面的规则。

物品分支是预防性的：今天 24 次物品拒绝全是 "you don't have that item in your bags"，没有公共冷却也没有冷却，这条分支没有实盘验证。`scripts/check_issues.py` [B] 按 `why == "gcd"` 计数，新标签照样被数到，还会多数到旧标签漏掉的 Owenlight 两轮自救。

<details>
<summary>Issues (4)</summary>

1. **真冷却带毫秒数的文本没有测试**（低；confirmed，变异存活；`decide/tests/test_decide.py` 的 `Execute`）：把任何含 "ms left" 的回复当公共冷却，583 个测试照样全过，而今天真有 "cast: ERR spell not ready (on cooldown) (22 ms left)"（Owentank 12:05:13.35 的 Bloodrage）。修法：加一个 `classify` 的表格测试，用今天的 11 种原文，至少钉住这条仍是 `cooldown`、"cast: ERR on the global cooldown (598 ms left)" 是 `gcd`。
2. **中文文档和文档串没跟上**（建议；confirmed）：`decide/README.md:142-149` 还说两种冷却回同一句话，`决策树/通用-决策流程.md:232、239、250` 没写按文本认公共冷却；`execute.py:110` 的 `classify` 文档串和 `execute.py:330-331` 的 `_use_item` 文档串没列 `gcd`。修法：各加一句"服务器回 on the global cooldown 时不管时间都按公共冷却：等 0.5 秒、不锁、这一轮不试别的技能 / 物品"。README 同一张表里的"1.5 秒 / 标记 1 秒"早已是 2.6 / 0.5 秒，可以一起改。
3. **圣骑士自救没有端到端测试**（低；confirmed，覆盖缺口；`decide/tests/test_paladin.py`）：新测试用的是 Fade / Renew，`loh_t` 的测试走按时间判出的 `gcd`，两半各自有测试，但没有一个测试走 self_save → 执行器 → `learn`。修法：Divine Protection 和 Lay on Hands 都回 "ERR on the global cooldown (598 ms left)"、`cast_ok_t` 在 10 秒前；这一轮只发 Divine Protection、`loh_t` 不设，下一轮 Divine Protection 发出。
4. **[B] 的分子分母不一致**（低；confirmed，今天 0 次）：`scripts/check_issues.py:78` 把 `use_item` 的 `gcd` 条目数进分子，分母 `casts` 只数 `do == "cast"`；文件头第 4 行"right after an accepted cast"也不再准确。修法：分子只数施法动作，文件头改成"被公共冷却拒绝的施法"。

</details>

<details>
<summary>Details</summary>

### 今天每种拒绝文本的归类，前后对照

数字换成 N，按次数排列。"按时间"是 `_cast` 原有的区分：技能没有自己的冷却，或离这个守护上次受理不到 `GCD_S`（2.6 秒），算公共冷却，否则算技能冷却。

| 文本 | 次数 | a3e1ea6 | 8a82f74 |
|---|---|---|---|
| `cast: ERR no line of sight to target` | 1224 | target / sight | 不变 |
| `cast: ERR spell not ready (on cooldown)` | 496 | cooldown，按时间：gcd 443、cooldown 53 | 不变 |
| `cast: ERR invalid target for that spell` | 487 | target / invalid | 不变 |
| `cast: ERR not enough power (mana/rage/energy)` | 302 | power | 不变 |
| `cast: ERR on the global cooldown (N ms left)` | 285 | cooldown，按时间：gcd 277、cooldown 8 | gcd 285 |
| `cast: ERR out of range` | 28 | target / range | 不变 |
| `use_item: {'error': "you don't have that item in your bags", ...}` | 24 | other，再由 `_ITEM_ABSENT` 认成包里没有 | 不变 |
| `cast: ERR no such target (use an id from look)` | 13 | target / invalid | 不变 |
| `cast: ERR no line of sight to that point` | 10 | target / sight | 不变 |
| `cast: ERR spell not ready (on cooldown) (N ms left)` | 2 | cooldown，按时间：gcd 1、cooldown 1 | 不变 |
| `cast: ERR that ability needs combo points ...` | 1 | other | 不变 |

改判的 8 次：Owenfrost 的 Fire Blast，10:40:15.08（1449 ms）、11:04:26.08（849）、12:15:35.10（949）、14:11:15.34（1249），旧代码锁 4 秒后接着试备选 Scorch，Scorch 也被公共冷却拒了，新代码停在 Fire Blast、下一轮再试；Owenlight 的 13:59:41.95（Divine Protection 848、Lay on Hands 748）和 14:17:04.50（598、498）。这 8 次离守护上次受理的施法都超过 2.6 秒（4.07–273 秒），按时间的区分认不出来。

真冷却读成公共冷却：今天没有一条回复同时含 "global cooldown" 和真冷却的说法。检查是排在最前的子串匹配，如果服务器以后对真冷却也写出 "global cooldown"，那个技能会每轮被重试，排在它后面的备选永远轮不到；今天 2872 条拒绝里没有这种形状。公共冷却掩盖真冷却：285 次公共冷却拒绝之后，同一技能的下一次尝试没有一次回 "spell not ready"，没有证据表明服务器在两者都成立时先报公共冷却；即使先报，代价也只是一轮，下一轮拿到真文本照常锁上。

不少公共冷却不是守护自己受理的施法开的：Owenlight 14:20:00.55 的 Blessing of Might 剩 949 ms，离它上次受理已经 187 秒；两次自救分别在上次受理后 7.18 秒和 10.94 秒。其他日志在这两个时间也看不出是谁开的。修法只看回复文本，不依赖来源。

### 自救：Divine Protection 被拒后这一轮停下

```
14:17:04.50  self_save：Divine Protection，备选 Lay on Hands（自己）
  旧  DP  "global cooldown (598 ms left)" -> cooldown，锁 15 s -> 接着试 LoH
      LoH "global cooldown (498 ms left)" -> cooldown，锁 15 s；树把 loh_t 记成现在
      14:17:05.35  两个都没好 -> assist/idle  ...  14:17:09.38 死
  新  DP  "global cooldown (598 ms left)" -> gcd，0.5 s，这一轮停，LoH 不发
      14:17:05.35  DP 可用（公共冷却约 14:17:05.10 结束）-> 再发
```

我用新的 `Executor` 重放了这两条回复（假客户端、`cast_ok_t` 设在 10.94 秒前）：只发了 1 次施法，`tried` 是 `[Divine Protection: gcd]`，只有 Divine Protection 被标 0.5 秒。Lay on Hands 100 ms 后得到的是同样的拒绝，停下这一轮不丢东西。Divine Protection 真在自己冷却里时回 "spell not ready"，被锁 15 秒，Lay on Hands 同一轮照常发出，这条备选路径没变。

13:59 那次：13:59:41.95 两个技能被锁 15 秒；13:59:42.76 那一轮 Flash of Light 被受理，说明公共冷却已过，新代码在这一轮会先走 self_save 发 Divine Protection。旧代码要到 13:59:57.86 锁过期才在 2% 血时放出来，0.8 秒后死亡。14:17 那次旧代码到死都没发出自救，新代码会在死前约 4 秒发出；13:59 那次会提前约 15 秒。前提是那一轮 `self_save_now` 仍成立（likely：血量在 29% / 28% 并在下降）。能不能活下来，日志证明不了。

### `loh_t` 和其他读 `tried[].why` 的地方

`paladin.learn` 看到 Lay on Hands 以 `why == "cooldown"` 被拒，就把 `loh_t` 设成现在（`paladin.py:292-294`），`loh_cooling()` 据此在一小时内认为 Lay on Hands 在冷却，`heal_healer` 会因此给 Owenheal 用 Holy Light。旧代码在 13:59:41.95 和 14:17:04.50 都这样记了，新标签 `gcd` 不触发。`test_paladin.py:888` 的 `test_a_lay_on_hands_refused_in_the_global_cooldown_starts_nothing` 用的是按时间判出的 `gcd`，标签相同，把 `gcd` 也算进 `loh_t` 的变异被它杀掉。`self_save_opts` 和 `healer_saves` 用 `top()`（执行器的 `ready()`），不看 `loh_t`，所以 14:17 时 Lay on Hands 仍在备选里。

其他读 `tried` 的地方：`rogue.py:336-337`、`tank.py:412-413`、`shared.py:385-386 / 835-840`、`paladin.py:297-298` 只认 `target` 和 `transport`；`mage.py:649-650` 对 Polymorph 的任何非 transport 拒绝都一样处理，而 Polymorph 没有自己的冷却，以前就判为 `gcd`。

### 固定 0.5 秒和回复里的剩余毫秒

今天 285 次的剩余时间：250 ms 以下 226 次，250–499 ms 33 次，500–749 ms 10 次，750–999 ms 12 次，1000 ms 以上 4 次（最多 1449，与 1.5 秒的公共冷却吻合），中位数 98 ms。按轮号算的轮间隔，五个守护的第 5 百分位是 0.79–0.84 秒，中位数 0.93–0.99 秒，0.6 秒以内的约 1%。

0.5 秒短于几乎所有轮间隔，被拒的技能下一轮总是可用。剩余 750 ms 以上的 16 次里，只有 10:40:15 的 Scorch（1350 ms）在下一轮又被拒（剩 449 ms），再下一轮成功；那一轮本来也放不了技能。按毫秒数标记时，剩余时间比轮间隔长的技能下一轮显示"没好"，树会落到下面的规则，对 self_save 来说就是让给 assist。`GCD_WAIT_S` 不需要改，和 Supervisor 说的"0.5 秒左右"一致。

### `check_issues.py` [B]

[B] 数的是 `tried` 里有 `why == "gcd"` 的动作（`scripts/check_issues.py:74-87`）。在实盘日志上跑（`--since 2026-12-08T00:00:00`），Owenlight 是 90 / 2280 次施法，换成新标签会多出 13:59:41.95 和 14:17:04.50 两轮。Owenfrost 那 4 轮里 Scorch 备选本来就判为 `gcd`，计数不变。分子分母的出入见 Issues 第 4 条，今天不影响数字。

### 测试和变异

583 个测试全过。新施法测试把 `cast_ok_t` 设在 60 秒前、用有 30 秒冷却的 Fade，结果只取决于文本，测到了"不锁、这一轮停、下一轮能发"；物品测试测了 0.5 秒和不试下一个物品。

在临时副本里跑了 12 个变异。被杀的 10 个：去掉 `classify` 的新行；`_cast` 条件去掉 `why == "gcd" or`；`_cast` 公共冷却分支的 `break` 改 `continue`；去掉物品分支；物品分支 `break` 改 `continue`；物品分支改等 30 秒；"global cooldown" 检查挪到 "cooldown" 后面；任何 "cooldown" 都当公共冷却；`paladin` 的 `loh_t` 也认 `gcd`；明说的公共冷却等 1.5 秒。存活的 2 个：含 "ms left" 就当公共冷却（对应今天真实的 Bloodrage 回复，Issues 第 1 条）；含 "global" 就当公共冷却（今天没有别的含 "global" 的文本）。

没测到的：真冷却带毫秒数的文本仍是 `cooldown`；圣骑士从 self_save 到执行器再到 `learn` 的整条路径（Issues 第 3 条）。

### 没改的部分：纯 "spell not ready" 仍按时间判

10:11:51 服务器开始明说公共冷却以后，纯 "spell not ready (on cooldown)"（含带毫秒数的）一共 43 次，每一次都是技能自己的冷却刚要结束：Fire Blast 在它上次施放后 7.9–8.6 秒（冷却 8 秒），Revenge 4.9–5.2 秒（5 秒），Kick 10.1 秒（10 秒），Frost Nova 25.1 秒（25 秒），Bloodrage 60.0 秒（60 秒）。按时间的区分把其中 24 次判成 `gcd`（0.5 秒），其余按 `COOLDOWN_END_S` 或半个冷却处理，大多一轮后就再发了。这部分不在这次改动范围内；数据说明这个服务器现在把两种情况分开说，按时间的区分只剩兼容旧文本的作用。

</details>

<details>
<summary>File map</summary>

- `decide/execute.py`：模块文档串（22-31 行）补上明说公共冷却的规则和 14:17 事故；`classify()` 先认 "global cooldown"（112-113）；`_cast` 公共冷却分支的条件加 `why == "gcd"`（307-308）；`_use_item` 新增 `gcd` 分支（358-361）。
- `decide/tests/test_decide.py`：`Execute.test_a_reply_naming_the_global_cooldown_is_the_gcd_whenever_it_comes`（273-285）、`ItemNotInTheBags.test_an_item_on_the_global_cooldown_is_tried_again_next_round`（379-385）。

完整 diff：`git diff a3e1ea6 8a82f74`。

</details>

**Verdict**: APPROVED with suggestions
