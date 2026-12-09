# 读条等待跟着服务器的读条（A 守护一半）和读条中只有自救能顶掉读条（C）：审查（3cb1ef4..8acf82d）

审查范围是整个分支落到 main 后的样子，即 `git diff 3cb1ef4 8acf82d`：70532c1（A 的守护一半，`shared.follow_cast_bar` / `cut_cast_bar`）、cc532b4（C，治疗和法师读条中只有自救能顶掉读条，骑士核对过没改）、8acf82d（合并 main 的撤退 a / b 和 `self_guard`）。行号都按 8acf82d 计（工作树 `C:\Users\Administrator\Desktop\wow-castbar-guard`）。在工作树根目录跑 decide 1088 条、common 160 条，全过。check.js 在工作树里有 3 条"真实日志"检查失败，因为工作树没有 `logs\`；在仓库外的副本里放进 live 日志的拷贝后是 15030 passed、0 failed（6338 行真实日志；live 跑的还是 main，日志里没有 `cast_bar` 行）。没有 high 或 medium 的问题，有 7 条 low。

Watch for：撤退开始时还在读的条，现在要读完才走（治疗和法师都是），最长是施法时间 + 2 秒。这段时间不看自己是否在挨打，法师撤退用的冰霜新星也要等（confirmed）。live 日志里（12-06 到 12-09 02:27）治疗 36 次撤退开始，没有一次正在读条；法师 36 次里有 3 次，读条剩 0.42–1.04 秒。所以实际影响小，但它改了撤退的行为，也会让一个不是救急的治疗在撤退中落地，请 Supervisor 明确确认。`read_ts` 记的是 look 回复到达的时刻，回复慢时读条终点会算晚，出现假的"被推迟"（confirmed，live 有一例：Owenfrost 01:48 脱战时用 Fireball 拉怪，没挨打，算出来推迟 0.98 秒）。读条中治疗自己濒危时先救自己，读条是给同样濒危的主力的也一样（confirmed，实现者有意这样做，有测试，README 也写了）。这和 C2 的"主力 → 自己"顺序不一致，请 Supervisor 确认。

**Verdict**: APPROVED

## High-level view

A 在治疗、法师、骑士的 prepare 里每轮调一次 `follow_cast_bar`，排在 `undo_failed_cast` 和各树自己的撤回之后。队友看到同一个技能还在读，等待就延到看到的终点，最多到"施法时间 + 2 秒"；连续两轮有更新的读数显示没在读，等待才提前结束；谁都看不到时，按自己的计时；服务器又受理了自己的施法，等待马上结束（`cut`）。终点按 `read_ts + left_ms` 算，而 `read_ts` 是回复到达的时刻，所以算出的终点只是上限，回复慢时就成了假推迟。

C 在战斗、撤退、定身和撤退 b 的 `MOBBED` 表里，都把自救行放在"读条中不动"前面，只在公共冷却过后发。治疗的自救是绝望祷言，回退是自己的盾；法师只有 `C2_survive` 的冰霜新星，而且要有怪在近战打它。治疗读条中先救自己、不先救主力，是对 Supervisor 原话的一种解读，需要他确认。骑士的规则没改，但 A 的 `cut` 改了它的行为：救治疗的瞬发打断自己的 Holy Light 之后，等待马上结束，以前要等到读条原本的结束时刻。

撤退开始时先把读条读完，是这次最大的行为变化；以前撤退第一轮的走路会打断读条。上一次审查（review-retreat-ab-final 第 1 条）的修法之一是只让撤退 b 自己开始的读条 HOLD，现在的方向正好相反，任何读条都读完。按 C 的原话"其他都等读条结束"，这样做说得通，live 日志里也很少碰上；但它不看挨打，被打还会把读条推得更晚，请 Supervisor 定一句。撤退 b 里，被推迟的读条会让站立时间超过 8 秒，最多超 2 秒。README 写了这一点，但另外两处"≤ 2.5 秒""约 50 码"没跟着改。

演练模式下，`follow_cast_bar` 会去判一个服务器上根本没有的读条：队友的 look 显示它没在读，两轮后等待就提前结束，日志里还会记一行假的 `ended`。这只影响演练，但违背了 `learn_common` 写明的"演练和 live 一样决策"。

我在仓库外的副本里又做了 14 个变异，没被抓住、而且会改变行为的有 4 个：法师自救的"看不到 Owenheal"条件、治疗自救的虚弱灵魂判断、"在读别的技能"读数的开始宽限、法师 `C0_self_save` 只在读条中生效。法师决策树的撤退流程图把 `stop_attack` 画在了读条判断后面。

<details>
<summary>Issues (7)</summary>

1. **撤退开始时先读完读条**（low，confirmed）：`decide/trees/healer.py:1330-1334`、`decide/trees/mage.py:2114-2116`。场景：撤退开始时 Heal / Fireball 还在读，治疗或法师站着读完（最长施法时间 + 2 秒），不看挨打，一个非救急的治疗在撤退中落地，法师撤退的冰霜新星也要等。修法：请 Supervisor 确认撤退也适用"其他都等读条结束"；要收窄，就只在读条 1 秒内结束、或目标在 C2 危险线下时读完，否则照旧走，法师撤退的冰霜新星排到 `casting` 前面。
2. **慢 look 回复造成假推迟**（low，confirmed）：`decide/trees/shared.py:1350-1354`、`:1392`，`collector/runner.py:371-373`。场景：look 回复慢 1.1 秒，`read_ts + left_ms` 比真实终点晚约 1 秒，没挨打的 Fireball 也被判成推迟，法师读完后白等一轮（live 01:48:26）。修法：采集记录加 look 的发出时刻或耗时，守护对慢回复（比如超过 0.3 秒）的读数不推迟；至少在 `pushed` 行里记下 look 耗时。
3. **演练模式判一个不存在的读条**（low，confirmed）：`decide/trees/shared.py:1138-1141`、`:1166-1170`、`:1374-1415`。场景：演练时服务器上没有读条，队友看到它没在读，两轮后 `ended`，每个读条都在施法后约 2 秒结束，日志记假的 `ended`。修法：`cast_bar` 记下 `dry_run`，`follow_cast_bar` 跳过演练的读条。
4. **读条中先救自己、后救主力**（low，confirmed）：`decide/trees/healer.py:888`、`decide/tests/test_castbar.py:383`、`decide/README.md:119`。场景：给 15% 的坦克读 Heal，还剩 0.8 秒，治疗自己 18%，绝望祷言顶掉这个 Heal，和 C2 的"主力 → 自己"不一致。修法：请 Supervisor 确认；要按 C2 的顺序，读条目标是濒危的主力时不顶掉。
5. **撤退 b 的 8 秒上限和落后距离**（low，confirmed）：`decide/trees/healer.py:1011-1015`、`decide/README.md:80`、`:86`。场景：被推迟的读条让一次站立超过 8 秒，最多超 2 秒，主力最远到约 64 码，README 两处仍写"≤ 2.5 秒""约 50 码"。修法：改这两处数字，并请 Supervisor 确认 8 秒可以超出最多 2 秒。
6. **四个变异没被抓住**（low，confirmed）：`decide/trees/mage.py:1106`、`:2135`，`decide/trees/healer.py:891`，`decide/trees/shared.py:1355`。场景：去掉法师自救的"看不到 Owenheal"条件、去掉治疗自救的虚弱灵魂判断、去掉"在读别的技能"读数的开始宽限、让法师 `C0_self_save` 在读条外也生效，测试都照过。修法：各补一条测试：Owenheal 在 30 码内但看不到法师时放冰霜新星；有虚弱灵魂、绝望祷言在冷却时 HOLD；施法后 0.5 秒内看到别的技能不算读完；法师不在读条中时 `C0_self_save` 不决定（保命走位途中）。
7. **法师撤退流程图的顺序**（low，confirmed）：`决策树/Owenfrost-法师-决策树.md:42`。场景：图里读条判断在 `stop_attack` 前面，代码是 `stop_attack` 在前。修法：把 `stop_attack` 移到读条判断前面。

</details>

<details>
<summary>Details</summary>

### 撤退开始时先读完读条

位置：`decide/trees/healer.py:1330-1334`（`R_retreat` 的 `before`：`mobbed_heal` 组之后是 `self_save`、`casting`），`decide/trees/mage.py:2114-2116`（`self_save`、`casting` 排在撤退的 `frost_nova` 前面）。

以前撤退第一轮的 `walk` 会发 `move_to`，把撤退前开始的读条打断（提交说明里写了"before: the walk cut it at once"）。现在这个读条要读完，读完之前不走、不放瞬发，法师也不放撤退的冰霜新星。只有自救能顶掉读条：治疗要血量低于 20%（或 3 秒内会低于 20%），法师要血量低于 50%，并且离 Owenheal 超过 30 码或看不到它。这段时间里，挨打不影响是否站着；读条被打得推迟，等待也跟着延长（A）。最长的情况，治疗的 Heal 是 2.5 + 2 秒，法师 5 级 Fireball 是 3.5 + 2 秒。

live 日志（`logs\archive\decide_*-20261206/07/08` 和当前的 12-09 文件，只读）里，把"10 秒没有 `R_retreat` 行之后的第一行 `R_retreat`"算作一次撤退开始，对比上一次被受理的读条技能（按技能 id 查施法时间）：

```
治疗  36 次撤退开始，读条中 0 次（离开始最近的读条是 9 秒前的 Heal）
法师  36 次撤退开始，读条中 3 次：Fireball 剩 1.04 秒（12-08 05:39:36）、
      Scorch 剩 0.43 秒（18:08:29）、Scorch 剩 0.42 秒（19:37:59）
骑士  34 次撤退开始，读条中 0 次（它的设计照旧走）
```

每次撤退最多多站一个读条，而且很少碰上。它也不是已记录的撤退死亡的成因：那些死亡是 45 秒以上的长撤退、12-06 20:54 和 12-07 00:33 跑路中给坦克放恢复 / 盾、09:17 骑士只走路、17:42 坦克卡住后跳点。不过它和 12-06 / 12-07 那两次有一点相同：读完的那个 Heal 是战斗中给坦克的常规治疗，在撤退中落地，同样会把追兵引向治疗；用户定"撤退时，除非救急，否则不加血"就是为了这个。法师这边，撤退开始时有 2 只怪近战打它、血量高于 50% 时，以前公共冷却一过就用冰霜新星把它们定住，现在要等读条读完，挨的打还会继续把读条推迟。

C 的原话是"其他都等读条结束"，没有提撤退；而撤退的另外两个改动（`retreat_rooted`、`retreat_stuck_to`）因为"用户说暂时不改撤退"，都放在默认关的开关后面。两种做法都说得通，请 Supervisor 定一句。如果要收窄，可以这样：撤退开始时只有读条 1 秒内结束、或者读条目标在 C2 的危险线下时才读完，否则照旧走。法师撤退的冰霜新星也可以考虑像自救一样排到 `casting` 前面。

### 慢 look 回复造成的假推迟

位置：`decide/trees/shared.py:1350-1354`（`end = read_ts + left_ms / 1000`），`:1392`（只要比等待晚 0.2 秒就推迟），`collector/runner.py:371-373`（`read_ts` 在 `client.call("look")` 返回之后才记）。

`left_ms` 是服务器生成 look 那一刻的剩余时间，`read_ts` 却是回复到达的时刻，所以 `read_ts + left_ms` 比真实终点多出回复在路上的时间。`BAR_PUSH_MIN_S` 的注释提到了这段延迟，但 0.2 秒只盖得住平时的情况。`castbars.jsonl`（只读）里有 229 次看到读条的读数，`read_ts` 减去该轮记录时刻，中位数 0.06 秒，p90 0.10 秒，5 次超过 0.3 秒，最长 1.12 秒。最长的那次正好造出一个假推迟（时刻省略前缀 17967809xx）：

```
01:48:22  轮 02.50  read_ts 02.52  Fireball 剩 2925/3500  终点 05.45   combat false
01:48:23  轮 03.50  read_ts 03.56  剩 1972               终点 05.53   combat false
01:48:26  轮 04.50  read_ts 05.61  剩  901               终点 06.52   combat false（回复慢 1.1 秒）
01:48:26  轮 06.12  没在读（cast_idle_ts 06.167）          combat true
```

前三行 Owenfrost 都不在战斗中，Fireball 是它的开怪技能，读条期间没挨打，不可能被推迟。按第三行算，读条终点应在 906.52，而 906.17 已经看到它没在读，前后矛盾。A 上线后，这一读数会把等待延长约 1 秒，法师在读条结束后白等一轮。代价不大，但回复慢于 0.3 秒的读数约占 2%，会时不时出现。它还会让 `pushed` 日志把回复延迟记成推迟：题目给的 01:00–02:20"5 次 0.7–1.2 秒的推迟"里，这一次很可能就是其中之一（likely），拿这些数据定 `BAR_PUSH_MAX_S` 时要注意。修法：采集记录再带上 look 的发出时刻或调用耗时，守护对慢回复的读数不推迟，或者改用"发出时刻 + `left_ms`"。最少也要在 `pushed` 行里记下这次 look 花了多久，好在日志里分辨。

### 演练模式判一个不存在的读条

位置：`decide/trees/shared.py:1138-1141`（演练算作被受理），`:1166-1170`（照样记 `cast_bar`），`:1374-1415`。

仓库外副本里的草稿（`probe_review.py`）：演练模式下 Fireball（3.5 秒）在 100.0 "被受理"，队友的 look 在 100.95 和 101.95 都显示没在读（服务器上本来就没有这个读条）。第二轮就 `ended`，等待在 102.0 结束，而自己的计时是 103.5，日志里还多一行 `{"cast_bar": "ended", "early_s": 1.5, ...}`。也就是说，演练时每个读条都在施法后约 2 秒结束，演练会比 live 早出手，日志里的 `ended` 也是假的。修法：`learn_common` 在 `cast_bar` 里记下 `r.get("dry_run")`，`follow_cast_bar` 对演练的读条直接跳过，只按自己的计时；`cut` 照留，因为 live 上服务器也会打断读条。

### 读条中先救自己，读条是给主力的也一样

位置：`decide/trees/healer.py:888`（只看"自己在危险名单里"），`decide/tests/test_castbar.py:383`（`test_its_self_save_comes_before_the_main_in_danger`），`decide/README.md:119`（"主力也濒危、读条是给主力的，也是先救自己"）。

C2 的顺序是主力 → 自己 → 队友，在战斗里，治疗只有在主力不濒危时才会救自己。读条中的 `C0_self_save` 不看这个顺序。场景：Heal 读给 15% 的坦克，还剩 0.8 秒；治疗自己 18%，正在挨打。公共冷却一过，绝望祷言就顶掉给坦克的 Heal。下一轮 C2 又从坦克开始：坦克没有虚弱灵魂就上盾，有的话就要重新读一个 2.5 秒的 Heal。Supervisor 的原话是"只有 C2_danger 救自己 ... 可以顶掉读条"，可以理解成"C2 会选择救自己的时候"，也可以理解成"自己濒危的时候"。实现者选了后一种，有测试、有文档。请 Supervisor 确认；如果要按 C2 的顺序，就加一条：读条目标是濒危的主力时，不顶掉。

### 撤退 b：被推迟的读条、8 秒上限和落后距离

位置：`decide/trees/healer.py:1011-1015`（`room_s` 按施法时间算），`decide/README.md:80`（"最多再站一个读条（≤ 2.5 秒）"），`:86`（"读条最长 2.5 秒 ... 这时主力约在 50 码"），`:84`（新写的"最多多 2 秒"）。

`room_s` 按施法时间判断一个读条装不装得进 8 秒，而被推迟的读条最多还要再站 2 秒，这一次站立就可能到 10 秒。README `:84` 写了这一点，也写了真实站立时间照样算进 8 秒；但 `:80` 的"≤ 2.5 秒"和 `:86` 的"约 50 码"还是按不推迟算的。按 7 码/秒算，读条推迟 2 秒，主力会再远 14 码，约 64 码，仍在模块 2 的 100 码之内。修法：改这两处数字；超过 8 秒、最多超 2 秒这件事，请 Supervisor 一并确认（他定的是"每次撤退最多站 8 秒"）。

### 核对过的交互

`castwatch` 的 `ambiguous` 窗口（`decide/castwatch.py:288`）仍按施法时间 + 0.5 秒算，README `:115` 说被推迟的读条报的失败行"可能晚于它的窗口（还没改）"。我追到的路径里，这种情况不会出现。原因是窗口和"上一次读"比，而上一次读总是旧读条自己的读：中途那次读只在施法时间之内（`:192`）；推迟出来的那段时间里没有任何读，除非有施法顶掉了它，而顶掉它的施法和它不同名。所以新的同名施法第一次读时，`since` 早于旧读条的施法时间结束，旧读条在推迟时段末尾报的失败行照样被认作 `ambiguous`。

两轮才算读完的规则，在 `castbars.jsonl` 里没有碰到反例：26 次"看到没在读、紧接着看到在读"里，没有一次读条其实已经开始。`busy_until` 的读者（治疗、法师的 `C0_casting` / `casting` / `busy` / `rooted_casting`、`mobbed_track`，骑士的 `casting` / `healer_bar` / `r_heal_healer`，大撤退、赶路不还手、脱战组里的 `casting`）都在 `follow_cast_bar` 之后读。第二遍决策用第一遍的时刻，比新读条的施法时刻早，这一遍里 `follow_cast_bar` 只得到 `none`；第二遍没发出去时记忆会恢复，`cut` 行在下一轮重新学到时记一次。

### 测试和变异

我在仓库外的副本里跑了 14 个变异，每个都跑 test_castbar、test_rooted、test_retreat_mobbed、test_healer、test_mage、test_paladin、test_retreat（491 条）。被抓住的 4 个：自救只放盾；读条中又放读条技能不算顶掉；治疗的 `C0_self_save` 在读条外也生效；顶掉读条的瞬发不记 `busy`。

没被抓住、而且会改变行为的 4 个：

- `mage.py:1106` 去掉 `seen is not False`：Owenheal 在 30 码内、但看不到法师时，法师就不会放冰霜新星自救了。
- `healer.py:891` 去掉虚弱灵魂判断：绝望祷言在冷却时，会每轮发一个会被拒绝的盾。
- `shared.py:1355` 去掉"在读别的技能 / 已读完"这类读数的 0.5 秒开始宽限。
- `mage.py:2135` 的 `C0_self_save` 条件换成永远成立：保命走位途中血量低于 60% 时，会放冰霜新星，`c2_survive` 的记账也被跳过。

另有两个只影响日志：读条等待结束以后，仍会写 `ended` / `unseen`（`shared.py:1401`、`:1410`）。剩下 4 个是等价变异：`walk_off`、`SURVIVE_EXIT_HP`（读条和保命走位不会同时出现）、"none"那一轮不重新数（在 `over` 之后到不了这一步）、`follow_cast_bar` 挪到 `undo_failed_cast` 前面（结果相同）。

### 法师决策树的撤退流程图

`决策树/Owenfrost-法师-决策树.md:42` 的撤退流程图写的是"读条没完：self_save … casting → stop_attack → frost_nova"，代码里 `stop_attack` 在前（`shared.retreat_group`；`test_castbar.Rows.test_mage` 断言的就是这个顺序）。同一份文档第 2 行的表格写对了。

</details>

<details>
<summary>文件清单</summary>

- `decide/trees/shared.py`：`learn_common` 的 `cast_bar` 记录和 `cut`，`bar_reading` / `follow_cast_bar` / `cut_cast_bar` / `_set_bar_wait`，三个常数
- `decide/trees/healer.py`：`c0_self_save` / `SELF_SAVE_IN_BAR`，`C_fight`、`R_retreat`、`ROOTED`、`MOBBED` 的自救行和 `casting` 行，prepare 调 `follow_cast_bar`
- `decide/trees/mage.py`：`c0_survive_nova` / `SELF_SAVE_IN_BAR`，`C_fight`、`R_retreat`、`ROOTED` 的自救行和 `casting` 行，prepare 调 `follow_cast_bar`
- `decide/trees/paladin.py`：prepare 调 `follow_cast_bar`
- `decide/runner.py`：`cast_bar_log` 行写进日志
- `decide/tests/test_castbar.py`（新）、`decide/tests/test_rooted.py`、`decide/tests/test_retreat_mobbed.py`：A / C 的测试、表的顺序
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`formatCastBar`（标签「读条」）、节点名 `C0_self_save`
- `decide/README.md`、`collector/README.md`、`决策树/` 下四份：说明

完整改动：`git diff 3cb1ef4 8acf82d`。草稿和变异都在仓库外的 `C:\Users\Administrator\AppData\Local\Temp\2\castbar-review\` 里：`wt\` 是工作树的副本，其中 `wt\logs\` 是 live 日志的拷贝，`wt\decide\tests\probe_review.py` 是演练和推迟的草稿；`mutate.py` / `mut.out` 是变异；`cb*.py` 读 `castbars.jsonl`。撤退开始的统计脚本在 `C:\Users\Administrator\AppData\Local\Temp\castbar-review\retreat_bars.py`、`gaps.py`。live 日志、数据和 `castbars.jsonl` 只读，没改；没有调用游戏服务器。

</details>

Verdict: APPROVED
