# 定身结束后读完定身表的条、撤退 b 接手撤退开始时的条：审查（0aa2fcb..a06a142）

审查范围是 `git diff 0aa2fcb a06a142`，即 Supervisor msg_b6ee00c67622 对上次审查（`reviews/review-castbar-retreat-exception-20261209.md`）两条 low 的决定。第 1 条：开关 `retreat_rooted` 打开时，定身表 `ROOTED` 行开始的读条在定身结束后先读完再走（`R_retreat/rooted_bar`）。第 2 条：撤退开始时治疗正在给被围的队友读条、而且能站，就把这个条当作撤退 b 的读完（`R_retreat/mobbed_heal/adopt_bar`）。实现方式是把撤退 b 的 `b_mark` / `b_learn` / `b_busy` 改成按种类（`"b"` / `"root"`）共用的 `shared.bar_mark` / `bar_learn` / `bar_busy`。行号都按 a06a142 计。在工作树根目录跑 decide 1128 条，全过；check.js 在仓库外的副本（`C:\Users\Administrator\AppData\Local\Temp\2\cbg3_scratch`，草稿和变异也只在这里跑）里放进 live 日志的拷贝后是 25404 passed、0 failed（10856 行真实日志，0 行没有格式）。没有 high 或 medium 的问题，有 4 条 low。

Watch for：`dropped` 的 `why` 只要这次撤退里有过一次定身结束就写 `root_end`，不看丢掉的是哪种条（confirmed，草稿 P1、P2）。定身结束后再关开关时丢掉的是定身表自己读的条，昏迷结束后丢掉的条也一样，控制台都写成"定身结束马上走（撤退开始时就在读的条）"。`adopt_bar` 也不看条是不是撤退开始时的（confirmed，草稿 P3、P6）：被定身留着的撤退开始时的条、关开关后定身表读的条，只要目标被围、治疗能站，都会被接手，而 README 和决策树文档写的是"照旧丢掉"。两处都只在开关打开时出现，live 上五个人都关着。另有 3 个有意义的变异没被测试抓住。

**Verdict**: APPROVED

## High-level view

现在的顺序：治疗是 rooted → stop_attack → rooted_bar → mobbed_heal（self_save → casting → adopt_bar → C2_danger → C4_heal）→ walk → instant_heal → self_guard → mobbed_instant → hold；法师是 rooted → stop_attack → rooted_bar → frost_nova → walk → hold。`rooted_bar` 排在 `mobbed_heal` 前面，所以撤退 b 的 C2 / C4 顶不掉定身表的条。法师撤退的冰霜新星在 `rooted_bar` 里也要等读条，只有保命的冰霜新星能顶掉，这和 `ROOTED` 表里 `casting` 排在 `frost_nova` 前面一致。

第 1 条只在开关打开时生效。实现者的两个开放点我都同意。撤退开始时就在读、被定身留着的条，在定身结束后照旧丢掉：msg_d1208f0117a9 的理由是"晚起步比丢一个读条代价大"，定身结束是第一次走得了的时刻。定身表的条在定身结束后剩下的部分不算进撤退 b 的 8 秒：8 秒是撤退 b 自己选择站着读条的上限（决定 2），复查第 6 条已经把被定住的时间排除在外，这段时间最多一个读条长（法师火球 3.5 秒加推迟 2 秒）。要改的是 `root_end` 这个标签（第 1 条）。

第 2 条改了 live 的撤退 b。实现者加的"剩下的部分按施法时间算装得进 8 秒"这一条我同意保留：它和撤退 b 新读一个条的规则相同。在真正的撤退开始时它不起作用（新撤退的站立是 0，`room_s(c, 0)` 是 7 秒，比任何 Heal 的剩余都长），只在定身结束后接手时才有用，而它的边界没有测试钉住（第 3 条）。`adopt_bar` 排在 `C2_danger` 前面，被接手的条读完之前，另一个被围队友掉到 C2 线下也要等；这和改动 C"读条中只有自救能顶掉"一致，也是"当作撤退 b 的读条读完"的直接结果。

`follow_cast_bar` 的推迟和提前结束、D 的 castwatch 报 interrupted、第二遍决策、`mobbed_track`、开关中途开关，我都在副本里核对过，除了 P1、P3 两种开关在定身结束后关掉的情况，没有别的问题。

新增的 13 条测试覆盖了两条主路径和 `bar_marked` 的单元行为。我另做的 11 个变异里，3 个有意义的没被抓住（第 3 条）。四份文档的换行没变（decide/README.md、通用-决策流程.md、mage.py 仍是 CRLF，没有只有 LF 的行；`git diff --check` 报的 trailing whitespace 都是行尾的 CR）。通用-决策流程.md 的"读条等待"一行漏了 `adopted`（第 4 条）。

<details>
<summary>Issues (4)</summary>

1. **`root_end` 只看"这次撤退定身结束过"，不看丢掉的是哪种条**（low，confirmed）：`decide/trees/shared.py:863-866`（`bar_drop_mark`）、`:1069-1070`（`held_end` 记 `held_freed`）、`heal-guard-app/renderer/renderer.js:663-664`。场景 P1：开关打开，定身时 `rooted/C4_heal` 读 Heal，定身结束后 `rooted_bar/casting` 一轮，这时关掉开关，`walk` 丢掉这个定身表的条，日志写 `root_end`，控制台写"撤退开始时就在读的条"。场景 P2：撤退开始时被 Hammer of Justice 昏迷，昏迷结束后丢掉的条也写"定身结束"。修法：只有被丢的条早于这次 hold 开始（`cast_bar["t"]` 早于 hold 的 `t0`）才写 `root_end`，其余写 `retreat`；`held_freed` 一起记下 hold 的 `kind`，昏迷时控制台写"昏迷结束"；补 P1、P2 两条测试。
2. **`adopt_bar` 接手的范围比文档宽**（low，confirmed）：`decide/trees/healer.py:1155-1172`（`adopt_mate` / `adoptable`）、`decide/README.md:96`、`决策树/Owenheal-治疗-决策树.md:74`、`决策树/通用-决策流程.md:210`、`heal-guard-app/renderer/renderer.js:40`。场景 P6：开关打开，撤退开始时就被定住，给被围的 Owenlight 读的 Heal 在定身结束后被 `adopt_bar` 接手，文档说会被丢掉、写 `root_end`。场景 P3：定身表给被围的 Owenlight 读的 Heal，定身结束那一轮关掉开关，也被接手，控制台显示"撤退开始时的条给被围的人"，文档说"中途关掉：和以前一样"。修法：P6 是对的，文档在定身结束的那几处补上"目标是被围的队友、治疗能站时由 `adopt_bar` 接着读完"；P3 要么也写进文档，要么在 `adoptable` 里排除 `root_bar` 那一条（`bar_busy(c, "root")` 不看开关的那一半），补 P3、P6 两条测试。
3. **三个变异没被抓住**（low，confirmed）：`decide/trees/healer.py:1418`（`ROOTED` 行包 `bar_marked`）、`:1172`（`room_s(c, 0)`）、`decide/trees/shared.py:866`（比较 `since`）；测试在 `decide/tests/test_castbar.py:1026-1157`、`:1259-1281`。M2：治疗 `ROOTED` 的 `C2_danger` 行不包记号，它读的条在定身结束后被丢掉，没有测试发现。M6：`adoptable` 多给一轮 8 秒，没有测试发现。M9：`root_end` 不比 `since`，上一次撤退的定身结束让下一次撤退开始的 `dropped` 也写 `root_end`，没有测试发现。修法：补三条测试：定身时 `C2_danger` 读的 Heal（目标有虚弱灵魂，盾放不了）在定身结束后读完；站过 5.5 秒、Heal 还剩 2.1 秒时不接手；上一次撤退定身结束过，这次撤退开始时丢掉的条写 `retreat`。
4. **通用-决策流程.md 的"读条等待"一行漏了 `adopted`**（low，confirmed）：`决策树/通用-决策流程.md:250` 的日志只列了 `pushed / ended / unseen / cut / dropped`，decide/README.md 和 Owenheal 决策树的日志表都已经加了。修法：加上 `/ "adopted"`，保持 CRLF。

</details>

<details>
<summary>Details</summary>

### `root_end` 只看"这次撤退定身结束过"

位置：`decide/trees/shared.py:863-866`（`why` 没给时，`memory["held_freed"]` 等于这次撤退的 `since` 就写 `root_end`），`:1069-1070`（`held_end` 在 hold 正常结束时记下 `held_freed`，定身和昏迷都记），`heal-guard-app/renderer/renderer.js:663-664`（`root_end` 一律显示"定身结束马上走（撤退开始时就在读的条）"）。

这个标签说的是"丢掉的条是撤退开始时就在读的，被定身留到现在"，判断却只看 hold 结束过没有。草稿里有两种对不上的情况：

```
P1  开关打开，定身时 rooted/C4_heal 读 Heal → 定身结束 → rooted_bar/casting（held_freed 记下）
    → 这一轮之后关掉开关 → walk move → dropped why=root_end
    丢掉的是定身表自己读的条，不是"撤退开始时就在读的条"
    （实现者的测试 test_switched_off_during_the_bar_the_walk_drops_it_as_before 在 held_end 之前关开关：
     held_end 直接删掉 memory["rooted"]、不记 held_freed，所以得到 retreat）

P2  开关打开，撤退开始时 Heal 读了 0.2 秒，被 Hammer of Justice 昏迷 2 秒 → rooted/stunned
    → 昏迷结束 → walk move → dropped why=root_end，控制台写"定身结束"
```

P2 在游戏里少见（likely）：昏迷本身会打断读条，守护的等待多半已经被 `follow_cast_bar` 的 `ended` 结束了，只有短昏迷（Charge Stun 1 秒）来不及连续两轮看到读完才会走到这里。两种情况都只影响日志和控制台文字。

### `adopt_bar` 接手的不只是撤退开始时的条

位置：`decide/trees/healer.py:1155-1172`（`adopt_mate` / `adoptable` 只要求"不是撤退 b 的、目标被围、能站、装得进 8 秒"），`decide/README.md:96`（"定身前就在读的条……定身结束后往回走的移动照旧丢掉它"；"中途关掉：和以前一样，往回走的移动丢掉它"），`决策树/Owenheal-治疗-决策树.md:74`、`决策树/通用-决策流程.md:210`（同样写照旧丢掉），`heal-guard-app/renderer/renderer.js:40`（节点名"撤退开始时的条给被围的人"）。

```
P6  开关打开，撤退开始时就被冰霜新星定住，Heal 给 Owenlight 读了 0.2 秒，Owenlight 被 3 只围着
    rooted/casting → 定身结束 → mobbed_heal/adopt_bar（adopted）→ mobbed_heal/casting
    文档说这里是 walk move + dropped why=root_end

P3  开关打开，定身时 rooted/C4_heal 给被围的 Owenlight 读 Heal → 定身结束的同一轮关掉开关
    → mobbed_heal/adopt_bar（adopted）→ casting → C4_heal
    文档说"中途关掉：和以前一样"，即 walk move + dropped
```

P6 的条就是"撤退开始时治疗正在读、目标恰好被围"，Supervisor 第 2 条的原话覆盖它，只是文档在定身结束那几处没提。P3 接手的是定身表的条，不是撤退开始时的，控制台还会显示"撤退开始时的条给被围的人"。接手本身无害（目标被围、治疗能站，读完比丢掉好），但和"关掉开关就和以前一样"的说法不一致。不建议用 `cast_bar["t"] < since` 来限定"撤退开始时"：守护看到撤退比模块 2 的 `since` 晚一轮，那一轮里战斗行开始的条，施法时刻会晚于 `since`。

### 测试和变异

实现者列的 31 个变异之外，我在副本里另做了 11 个，跑 test_castbar、test_retreat_mobbed、test_rooted、test_retreat（基线 223 条全过）。`adopt_bar` 挪到 `casting` 前面、接手任意一个被围队友的条、`rooted_bar` 的 `casting` 不拦、法师 `rooted_bar` 挪到 `frost_nova` 后面这 4 个被抓住了，最后一个只靠 `Rows` 的顺序断言。

没被抓住、而且有意义的 3 个：

- M2：治疗 `ROOTED` 的 `C2_danger` 行不包 `bar_marked`。定身时救急读的条（目标有虚弱灵魂、盾放不了，就读 Heal）在定身结束后会被丢掉；现有测试只走 `C4_heal` 行。
- M6：`adoptable` 的 `room_s(c, 0)` 多给一轮（`+ MOBBED_ROUND_S`）。`test_not_when_its_rest_does_not_fit_in_the_8_s` 的两个点（站过 6.5 秒、4.5 秒）离边界都超过一轮，"读完以后还要一轮才发移动"那一轮没钉住。站过 5.5 秒、剩 2.1 秒时，原代码不接手，变异后接手。
- M9：`root_end` 不比 `since`，只看有没有 `held_freed`。上一次撤退里定身结束过，下一次撤退开始时丢掉的条也会写 `root_end`。实现者的 R12 测的是"不在撤退里"，没测"上一次撤退"。

另外 4 个是等价的或实际走不到的：`bar_learn` 去掉 `busy_until == end`（`learn_common` 刚把两者设成同一个值）、`held_freed` 在 `retreat_over` 时也记（`since` 不同，比不上）、`bar_busy` 不比技能（施法时刻已经唯一）、`b_adopt` 直接重设站立的起点（接手时撤退 b 一般没在站，除非它自己的条没被认出来）。

### 核对过的交互

`mobbed_track`：草稿 P5 里接手以后 Owenlight 血回到 90%，`b_busy` 让撤退 b 一直开着，`casting` 读完才走，`mobbed_end` 的 `stood_s` 是 3.0，包含了被接手的那段。草稿 P4 里接手以后治疗开始挨打，`casting` 照样读完再走，和撤退 b 自己的条一样。

第二遍决策：`adopt_bar` 和 `rooted_bar/casting` 返回 `HOLD`，没有第二遍。`rooted_bar/self_save` 放的绝望祷言 / 盾是瞬发，第二遍学到它顶掉读条以后，`walk` 的移动可以在同一轮发出（`pairing` 允许瞬发后移动）。第二遍没发出去时 runner 复原记忆，接手的 `b_bar` 和 `adopted` 行一起作废，下一轮第一遍再做一次。

D 的 castwatch：被接手的条和定身表的条都留着自己的 `cast_wait`，events 报 interrupted 时等待还原到 `busy_before`，`b_busy` / `bar_busy` 随之为假。被推迟的条 `bar_busy` 照样认（施法时刻、技能不变），`ended` 当轮放开。

开关：中途打开时没有 `root_bar`，和以前一样；定身期间关掉时 `held_end` 直接删掉 `memory["rooted"]`，`walk` 丢掉读条，`why` 是 `retreat`；定身结束后再关掉，见 P1、P3。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`bar_mark` / `bar_learn` / `bar_busy` / `bar_marked` / `rooted_bar_on` / `rooted_bar_group`；`bar_drop_mark` 的 `why` 默认按 `held_freed` 选 `retreat` / `root_end`；`held_end` 记 `held_freed`；文档字符串。
- `decide/trees/healer.py`：`b_mark` / `b_learn` / `b_busy` 改为转调；`adopt_mate` / `adoptable` / `b_adopt` 和 `MOBBED` 的 `adopt_bar` 行；`learn` 加 `bar_learn("root")`；`R_retreat` 的 `before` 加 `rooted_bar`，`ROOTED` 行包 `bar_marked`。
- `decide/trees/mage.py`：`learn` 加 `bar_learn("root")`；`R_retreat` 的 `before` 加 `rooted_bar`，`ROOTED` 行包 `bar_marked`。
- `decide/runner.py`：docstring 加 `adopted`。
- `decide/tests/test_castbar.py`：`RootedBar` 7 条、`AdoptBar` 6 条，`Rows` 的新顺序。
- `decide/tests/test_retreat_mobbed.py`：`Table` 的新行和新顺序。
- `heal-guard-app/renderer/renderer.js`：节点 `rooted_bar` / `adopt_bar`，`adopted` 和 `root_end` 的文字。
- `heal-guard-app/test/check.js`：6 条新检查。
- `decide/README.md`（CRLF）、`决策树/通用-决策流程.md`（CRLF）、`决策树/Owenheal-治疗-决策树.md`、`决策树/Owenfrost-法师-决策树.md`：两条决定的说明、流程图节点、日志表。

完整改动：`git diff 0aa2fcb a06a142`。

</details>

Verdict: APPROVED
