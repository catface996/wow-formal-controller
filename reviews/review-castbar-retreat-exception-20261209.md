# 大撤退例外：撤退开始马上走、丢掉正在读的条，只有撤退 b 自己的读条照旧读完：审查（8acf82d..9a420b2）

审查范围是 `git diff 8acf82d 9a420b2`，即 Supervisor msg_d1208f0117a9 的撤退例外这一个提交：治疗、法师 `R_retreat` 里改动 C 加的通用 `self_save` / `casting` 去掉了；`walk` 发移动时自己的读条等待还没完，就由 `shared.bar_drop_mark` 记下这次移动，`learn_common` 学到服务器受理了它以后调 `drop_cast_bar` 结束等待，记一行 `{"cast_bar": "dropped"}`；治疗 `MOBBED` 表的头两行只认撤退 b 自己开始的读条（`healer.b_mark` / `b_learn` / `b_busy`）。行号都按 9a420b2 计（工作树 `C:\Users\Administrator\Desktop\wow-castbar-guard2`）。在工作树根目录跑 decide 1115 条、common 160 条，全过；check.js 在仓库外的副本里放进 live 日志的拷贝后是 22604 passed、0 failed（9564 行真实日志，0 行没有格式）。没有 high 或 medium 的问题，有 2 条 low。

Watch for：开关 `retreat_rooted` 打开时，定身表 `ROOTED` 读的条在定身结束后也会被 `walk` 丢掉（confirmed，草稿 P2：8acf82d 是读完再走，现在在还剩 1.5 秒时丢掉）。Supervisor 的原话只说了"大撤退开始时"，这一点没有测试钉住，控制台还会把它写成"大撤退开始马上走"。撤退开始时正在给被围队友读的 Heal，在撤退 b 能站时会被同一个 Heal 顶掉重读，第一口治疗晚 1.6 秒落地（confirmed，草稿 P3）。live 日志里治疗 36 次撤退开始时都没在读条，所以这种情况很少碰上。

**Verdict**: APPROVED

## High-level view

五棵树共用 `shared.retreat_group`，`walk` 行外面包了 `bar_drop_mark`。现在的顺序是：治疗 rooted → stop_attack → mobbed_heal → walk → instant_heal → self_guard → mobbed_instant → hold；法师 rooted → stop_attack → frost_nova → walk → hold；骑士、坦克、盗贼 rooted → stop_attack → walk → hold。坦克和盗贼没有读条，不会有记号。只有学到的动作正是记下的那次移动（同一坐标、不早于记号）、服务器受理了、等待还没完时，等待才结束。live 日志里法师 36 次撤退开始有 3 次在读条（Fireball 剩 1.04 秒，Scorch 剩 0.43 / 0.42 秒），现在都和改动 C 之前一样当轮就走。

撤退 b 的读条分两步认：MOBBED 行决定施法时记下，下一次学到时确认就是那次施法、被受理了、有读条；之后每轮由 `b_busy` 对照 `follow_cast_bar` 的 `cast_bar` 记录和这次撤退的 `since`。只有这样的读条让 MOBBED 的 `self_save` / `casting` 生效，`mobbed_track` 也只为它把撤退 b 留着。这修了最终审查第 1 条：撤退前的读条不会再在有人被围时被读完、又不算进 8 秒。代价是撤退 b 能站时，`C2_danger` / `C4_heal` 当这个读条不存在；旧读条正好是给被围队友的同一个 Heal 时，已经读掉的部分白扔（第 2 条）。

被丢掉的读条之后 events 报 interrupted，`undo_failed_cast` 不还等待；后面同名的新 Heal 由 castwatch 的 `ambiguous` 窗口保护。第二遍决策先学到移动，可以接瞬发；第二遍没发出去时下一轮再学一次，`dropped` 只记一行。

`retreat_rooted` 打开时，定身表读的条在定身结束后不再读完，这超出了 Supervisor 的原话（第 1 条）。这个开关五个人都默认关着。

新增的 27 条测试覆盖了 drop 的单元路径、`b_mark` / `b_learn` / `b_busy`，以及三棵树撤退开始时的走路。我另做的 12 个变异里，只在开关打开时才有区别的 1 个没被抓住，5 个是等价变异。四份文档的换行没变（decide/README.md、通用-决策流程.md 仍是 CRLF）。

<details>
<summary>Issues (2)</summary>

1. **定身结束后丢掉定身表读的条**（low，confirmed）：`decide/trees/healer.py:1153-1162`（`b_busy` 不认 `ROOTED` 行的读条）、`decide/README.md:84`、`heal-guard-app/renderer/renderer.js:657-661`。场景：开关 `retreat_rooted` 打开，治疗被冰霜新星定住时按 `ROOTED` 表给 10 码外的骑士读 Heal，定身在读条还剩 1.5 秒时结束，下一轮 `walk` 发移动把它丢掉（8acf82d 是读完再走）；法师定身时读的寒冰箭 / 火球也一样。修法：请 Supervisor 确认定身结束也算"马上走"；不管定哪种，都给治疗、法师各补一条"定身结束时读条还没完"的测试（变异"`b_busy` 不比施法时间"只在这条路径上有区别，现在没被抓住）；`dropped` 的控制台文字改成"大撤退的走路"、不写"开始"，或者用 `why` 区分撤退开始和定身结束。
2. **撤退开始时给被围队友的读条被同一个读条顶掉**（low，confirmed）：`decide/trees/healer.py:1363-1368`、`:1153-1162`。场景：战斗里给 Owenlight 读的 Heal 已经读了 1.6 秒，撤退开始时 Owenlight 被 3 只怪围着、血 40%，治疗能站；`C4_heal` 当轮就对 Owenlight 再读一个 Heal，顶掉还剩 0.9 秒的旧条，第一口治疗晚 1.6 秒落地。修法：请 Supervisor 确认；要改的话，能站（`stand_ok`）而且正在读的条是给被围队友的时候，把它当成撤退 b 的读条（`b_bar` 取 `cast_wait` 的时间和技能，`stand_mark` 从这一轮开始算），由 `casting` 读完，时间照样算进 8 秒。

</details>

<details>
<summary>Details</summary>

### 走路的记号和 drop：受理、被拒、第二遍

位置：`decide/trees/shared.py:845`（`walk` 行）、`:851-860`（`bar_drop_mark`）、`:1152`（`learn_common` 每次都取走记号）、`:1209-1212`（drop 的条件）、`:1447-1458`（`drop_cast_bar`）。

```
决定（c.now = 这一轮的决策时刻）            学下一个动作（第二遍或下一轮的 prepare）
walk 发 move，busy_until > c.now           learn_common 取走 bar_drop
  └─ memory["bar_drop"] = {pos, t, why}      ├─ 受理、同一坐标、t ≥ 记号、busy_until > t → drop_cast_bar
                                             └─ 被拒 / 别的动作 / 读条已完 → 等待不变
```

`busy_until > t` 这一条在 live 上是必须的。法师撤退开始时冰霜新星顶掉寒冰箭，`cut` 把等待设成冰霜新星的发出时刻 t；第二遍决策的 `c.now` 是这一轮的决策时刻，比 t 早（中间隔着决策和 events 读的时间），所以第二遍的 `walk` 也会被记号。下一轮学到这次移动时 t2 > t，靠这一条才不会多记一行 `left_s` 为负的 `dropped`。测试的 Party 时钟在没有 `call_dt` 时 t 等于决策时刻，所以草稿 P1 在模拟里不会记号；守着这一条的是单元测试 `Drop.test_the_bar_over_before_the_move_went_out_no_line`（变异 N1 被它抓住）。

移动被拒时记号照样取走、等待不变，下一轮 `walk` 重发并重新记号。第二个动作没发出去时记忆复原，下一轮再学一次：草稿 P5（开第二个动作、没人危险）里只有一行 `dropped`。第二遍学到 drop 以后 `busy()` 仍为真（决策时刻早于移动的发出时刻），但 `b_busy` 要的 `cast_bar` 记录已经删了；`R_retreat` 里除了 `rooted` 组没有别的行看 `busy`，而 `rooted` 组在第一遍就会接管。

### 定身结束后的读条

位置：`decide/trees/healer.py:1153-1162`（`b_busy` 的 docstring 写明"a ROOTED row's ... the walk drops it"），`decide/README.md:84`（"开关 `retreat_rooted` 打开时定身表读的条，定身结束后"），`heal-guard-app/renderer/renderer.js:657-661`（`why` 为 `retreat` 时一律写"大撤退开始马上走"）。

草稿 P2（`test_rooted.Healer.scene(speed=3.0)`，开关打开）：定身时 `rooted/C4_heal` 给 Owenlight 读 Heal，下一轮定身结束。

```
            定身结束后第 1 轮（施法后 1 秒）     第 2 轮               第 3 轮
8acf82d     R_retreat/casting                  R_retreat/casting     walk move（读完再走）
9a420b2     walk move（dropped，left_s 1.5）     walk move             walk move
```

Supervisor msg_d1208f0117a9 说的是"大撤退开始时马上走，丢掉正在读的条……撤退 b 允许的站着读条照旧"。定身表的读条来自 msg_1f58903c6869 的"治疗定身时照常读条治疗"，它既不是撤退开始时的读条，也不是撤退 b 的。定身结束时马上走同样符合"撤退是保命"的理由，两种做法都说得通；但这是实现者的推断，只在 `b_busy` 的 docstring 和 README 里写了一句，没请 Supervisor 确认，也没有测试。开关默认关，live 上不会发生。控制台这时显示的"大撤退开始马上走"和实际情况不符。

### 撤退 b 能站时的旧读条

位置：`decide/trees/healer.py:1363-1368`（`MOBBED` 表：`self_save` / `casting` 只认 `b_busy`，`C2_danger` / `C4_heal` 照常决定）。

草稿 P3（`test_retreat_mobbed.Scene`，Owenlight 被 3 只围着、血 40%，治疗站着；战斗里给 Owenlight 的 Heal 已读 1.6 秒，还剩 0.9 秒，公共冷却已过）：

```
            第 1 轮                         第 2 轮      第 3 轮      第 4 轮      第 5 轮
8acf82d     casting（旧 Heal 读完）          C4 读 Heal   casting      casting      C4 读 Heal
9a420b2     C4 读 Heal（cut，left_s 0.9）     casting      casting      C4 读 Heal   casting
```

按旧 Heal 的施法时刻算，8acf82d 的治疗在 2.5 秒、5.1 秒落地，9a420b2 在 4.1 秒、7.1 秒：第一口晚 1.6 秒，正好是旧条已经读掉的时间。这段站立算进了 8 秒（5 轮里 5.0 秒，8acf82d 是 4.0 秒），这是第 1 条修复想要的。旧读条的目标是别人（比如坦克）时，顶掉它符合"读条只给被围的队友"；只有目标就是被围队友时才白扔。提交说明写了"a new bar that cuts the old one"，是有意的，但 Supervisor 的话没覆盖这种情况。

### 核对过的交互

D：drop 之后 events 报"cast failed: Heal (interrupted)"时，`undo_failed_cast` 看到 `busy_until`（移动时刻）和 `cast_wait["busy"]`（原来的结束时刻）对不上，不还等待；interrupted 也不动公共冷却。后面撤退 b 的同名新 Heal：旧条那一行如果到新 Heal 第一次读时才读到，只要旧条的施法时间 + 读条 + 0.5 秒晚于上一次读，`_other_cast` 就把它记成 `ambiguous`，不算新 Heal 的失败。

`follow_cast_bar` 和 8 秒：drop 删掉 `cast_bar`，之后不会再有 `pushed` / `ended`；`follow_cast_bar` 在 prepare 里排在 `mobbed_track` 前面，`b_busy` 读到的是这一轮的记录。草稿 P6：撤退 b 的 Heal 被推迟 2 秒、被围的条件在施法后马上没了，两个提交都由 `casting` 等到推迟后的结束（施法后 4.5 秒），下一轮才走，`mobbed_end` 的 `stood_s` 都是 6.0，推迟的时间算进了站立。

法师：撤退的冰霜新星在公共冷却外当轮就放、顶掉读条（`cut`）；在公共冷却里不放，`walk` 当轮就走、丢掉读条。撤退里不再有保命冰霜新星，和没有读条时的撤退一致。被丢掉的 Polymorph 的羊标记不会随 drop 撤掉（confirmed，`drop_cast_bar` 不通知树），要等 events 的 interrupted（`sheep_failed`）或羊被判醒，和改动 C 之前一样；撤退中没人打它，影响很小。

骑士：`R_retreat` 排在 `rescue` 前面，撤退开始时给 Owenheal 的 Holy Light 也会被丢掉，这是 2026-12-08 的设计，现在多一行 `dropped`。演练：演练的移动算作被受理，drop 照样发生，日志行带 `dry_run`。

### 测试和变异

在仓库外的副本里做了 12 个变异，每个都跑 test_castbar、test_retreat_mobbed、test_rooted、test_retreat、test_healer、test_mage、test_paladin。

被抓住的 6 个：drop 不看 `busy_until > t`（N1）；`b_busy` 不看 `busy()`；`mobbed_track` 从不为撤退 b 的读条留着撤退 b；drop 不删 `cast_bar`、任何受理的移动都结束等待（复核实现者的 D5、D3）；`b_mark` 只记主技能有读条的施法（备选里的读条认不出）。

没被抓住、但有实际区别的 1 个：`b_busy` 不比施法时间、只比技能和撤退（N5）。开关关着时，撤退里能开始读条的只有 MOBBED 行，同一次撤退里不会有不是撤退 b 的同名读条，所以没有区别；开关打开时，定身表在撤退 b 的 Heal 之后读的 Heal 会被当成撤退 b 的读条读完。第 1 条要补的测试会覆盖它。

等价的 5 个：`b_learn` 里 `cast_wait` 的时间 / 技能、`busy_until == end`、`end > t` 这几个核对（`learn_common` 刚写下的值必然满足；瞬发顶掉读条时 `cast_bar` 已删，`b_busy` 也是假），`b_learn` 的"不早于记号"（学到的动作总在记号之后），`b_busy` 的技能比较（施法时间唯一）。

</details>

<details>
<summary>文件清单</summary>

- `decide/trees/shared.py`：`retreat_group` 的 `walk` 包上 `bar_drop_mark`，`learn_common` 取记号并调 `drop_cast_bar`，读条日志说明加 `dropped`
- `decide/trees/healer.py`：`R_retreat` 去掉通用 `self_save` / `casting`，`b_mark` / `b_learn` / `b_busy`，`MOBBED` 头两行和 `mobbed_track` 改认 `b_busy`，`learn` 调 `b_learn`，注释
- `decide/trees/mage.py`：`R_retreat` 去掉 `self_save` / `casting`，注释
- `decide/runner.py`：docstring 加 `dropped`
- `decide/tests/test_castbar.py`：`Drop`、`BBar`、`HealerRetreatBar`、`MageBar`、`PaladinBar`、`HealerRetreatB`、`Rows`；`decide/tests/test_retreat_mobbed.py`：`Table` 的顺序
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`dropped` 的文字和两条检查
- `decide/README.md`、`决策树/通用-决策流程.md`、`决策树/Owenheal-治疗-决策树.md`、`决策树/Owenfrost-法师-决策树.md`：说明

完整改动：`git diff 8acf82d 9a420b2`。草稿和变异都在仓库外的 `C:\Users\Administrator\AppData\Local\Temp\2\castbar-retreat-review\` 里：`wt\` 是 9a420b2 工作树的副本（`wt\logs\` 是 live 日志的拷贝，跑 check.js 用），`base\` 是 8acf82d 的 `git archive`，`probe_review.py` 是草稿 P1–P6（两边各复制一份到 `decide\tests\` 下跑），`mutate.py` / `mut.out` 是变异。撤退开始的统计用的是上一次审查的 `C:\Users\Administrator\AppData\Local\Temp\castbar-review\retreat_bars.py`，结果和上次相同（12-09 02:27 以后没有新的撤退）。live 日志只读，没改；没有调用游戏服务器。

</details>

Verdict: APPROVED
