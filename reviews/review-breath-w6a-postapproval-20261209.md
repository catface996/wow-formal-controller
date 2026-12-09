# W6a 批准后提交复审：breath_main_above 开关、复审低 1 / 低 2 和测试（8233f1e..b065a3e）

审查范围：`git diff 8233f1e..b065a3e`（只有 b065a3e 一个提交），worktree `C:\Users\Administrator\Desktop\wow-breath6a`，分支 breath-w6a。对照 `reviews/review-breath-w6a-followup-20261209.md`（APPROVED，3 低和 15 个存活变异）和 Supervisor msg_92a96be42322。行号都按 b065a3e。

b065a3e 把守护的 `main_up` 放到开关 `breath_main_above` 后面，五个角色默认 `false`；entry 水面线在主力游泳期间不再按距离忘掉，水面线在游泳中消失时清掉 `w["sent"]`（复审低 1）；`seen_low` 按采集记录的 `ts` 数两轮（低 2）；给复审的 15 个存活变异补了测试，`mutations_breath.py` 加了 23 个变异。开关的写法和项目约定一致。关着时，2d0ffcb 的 1,187 个守护测试在 2d0ffcb 和 b065a3e 上的 26,957 次决策逐条相同。`decide/config.json` 只多了这一个键，所有文字都写明"开关打开时（默认关）"。两处修复是对的，没有带来新的误停，也没有让人多留在水下。实现者说的两条限制可以接受。我另写的 11 个变异杀掉 7 个，存活的 4 个是测试缺口，都是低项。

**Watch for:** 低 1 的两处新逻辑各有一个分支没有测试（confirmed）：`src: here` 的 entry 150 码后又被忘掉（变异 p1），去掉 `floor_was is not None` 后主力在没有水面线的水里每轮都清 `w["sent"]`（变异 p3：每轮重发一步，卡住判断不再跑），两个变异都没有让测试失败。看到的水面（`how: seen`）150 码后仍会被忘掉，这是实现者说的限制 1：探针里后果和 e80213f 一样，步进点回到河底、以"这段路线在水下"误停、开关关着时四人在水下 32–34 秒等守护在剩 30 秒时上浮。它要求连续约 32 秒没有任何人的 status 不超过 1.5 秒，采集器正常（status 每轮读）和退避（年龄 0、1、2 轮转）时都不会这样（likely 实际不触发）。`due()` 里"已经开始的 main_up"那一行的开关检查（变异 q1）只有骑士的 `self_save` 用得到，去掉它没有测试失败（confirmed，影响关掉开关的那一轮）。

**Verdict**: APPROVED

## High-level view

开关：`breath.main_above_on(c)` 就是 `c.setting("breath_main_above", False) is True`（`decide/trees/breath.py:243-246`），写法和 `shared.rooted_on`、`stuck_to_on` 一样。守护每轮都调 `settings.of` 读设置（`decide/runner.py:282-285`、`391`），文件改了下一轮生效。关着时 `main_above` 根本不被调用（`breath.py:238`），`due()` 第 233 行和 `prepare` 第 392 行的第 1 段复位也都看开关，所以上浮中途关掉时，还在第 1 段就在下一轮结束，到了第 2、3 段就做到能呼吸为止。测试覆盖了关（缺、`false`、`1`、`"true"`、`"yes"`，文件里五个都是 `false`，关着时和去掉 `main_up` 的代码逐字一样）、开，以及在第 1 段、第 2 段中途关掉。

文字和配置：五棵树的 [A0]、`决策树/*.md` 六个文件、`decide/README.md`（54、158、585、625 行）、`longmove/README.md:175`、`settings.py`、`breath.py` 文档、`renderer.js` 的 KEY_TIP 和 stuck 行、`check.js` 都写了开关和"默认关"。`decide/config.json` 五节各只在末尾加了 `"breath_main_above": false`，其他键、值、顺序、换行都没变。主工作树的 HEAD 还是 2d0ffcb，它的这个文件和 8233f1e 的逐字节相同，合并后守护下一轮读到的全是 `false`，行为不变。

低 1：entry 只在游泳结束时忘掉（`longmove/engine.py:2730`）。status 一直旧 2 秒时，1280 那条河 66 秒到达，每人在水下不超过 3 秒（e80213f 49 秒误停）。水面线在游泳中消失（只剩"看到的水面 150 码后忘掉"这一种）时清掉 `w["sent"]`（`2770-2771`），主力不再在够不着的步进点上站 6 秒被记卡住。看到的水面照旧 150 码后忘掉（Supervisor 决定 3），之后步进点回到河底。

低 2：`seen_low` 带上这一轮 view 的 `ts`（记录自己的时间，`live.py:401`），只有更新的记录才算第二轮（`engine.py:2758-2760`）。1331 那条河每条记录读两次时，水面线不再落到呼吸线下（e80213f 有一轮是 15.8，呼吸线 17.9）；entry 多留 2 秒（8 秒对 6 秒），和实现者说的一致。

验证：b065a3e 上 decide 1,203、longmove 479、collector 280、common 160、lootplus 272、route 16 个测试全部通过；check.js 134,516 项通过、0 失败（63,023 条真实日志行，0 条缺格式）。`mutations_breath.py` 的基线通过，116 个变异全部被杀，其中 "fu" 组 23 个；复审的 15 个存活变异都被新测试杀掉。

<details>
<summary>Issues (3)</summary>

1. **`src: here` 的 entry 不按距离忘，没有测试**（低，confirmed）— `longmove/engine.py:2730`：变异 p1（`how == "seen" or src == "here"` 时 150 码后忘）存活，现有用例只测了 `src: dry`。在 `test_low1_an_entry_floor_is_kept_while_the_main_swims_a_seen_one_is_not`（`longmove/tests/test_engine.py:1694`）里加一个没有 `main_dry`（`src: here`）、170 码后还在的断言。
2. **清 `w["sent"]` 的 `floor_was is not None` 条件没有测试**（低，confirmed）— `longmove/engine.py:2770-2771`：变异 p3（主力在游泳、没有水面线时每轮都清）和 p4（水面线变了也清）都存活。补一个"主力一直在游泳、一直没有水面线（status 都旧）"的用例：`resend_s` 内不重发步进点，站着不动 6 秒照样记 `stuck`；同一用例里让水面线升高一次，断言 `w["sent"]` 不变。
3. **`due()` 里 began 那一行的开关检查没有测试**（低，confirmed）— `decide/trees/breath.py:233`：变异 q1（`began == "main_up"` 不看开关）存活，因为 A_breath 的 `prepare`（`breath.py:392`）先把第 1 段的上浮复位了；只有骑士排在 A_breath 前面的 `self_save`（`paladin.breath_acting`，`decide/trees/paladin.py:535-538`）在关掉的那一轮直接调 `due()`。补一个骑士用例：第 1 段 `main_up` 上浮中关掉开关，同一轮 `breath_acting(c)` 为假。

</details>

<details>
<summary>Details</summary>

### 开关和约定逐条对照

关着等于 W3：给 `decide.runner.decide` 包一层（和原复审同一方法），记下每次决策的节点、动作、错误、呼吸条是否在掉，用 2d0ffcb 的 1,187 个守护测试分别跑 2d0ffcb 和 b065a3e 的代码：都没有失败，902 个有决策的测试、26,957 次决策完全相同。守护测试的 `Party` 每轮通过补丁过的 `decide.runner.settings.of` 读 `p.settings`（`decide/tests/party.py:174`），所以中途关掉的两个用例（`decide/tests/test_breath.py:864`、`887`）走的是 runner 每轮读设置的那条路。

`due()` 第 233 行的开关检查只在 `prepare` 还没跑的时候起作用。A_breath 组先跑 `prepare`（`decide/tree.py:54`），所以只有排在它前面、直接调 `due()` 的骑士 `self_save` 用得到，见 Issues 第 3 条。

`test_the_file_has_it_off_for_all_five`（`841`）读的是仓库里的 `decide/config.json`，和 `test_handoff.py:269`（`water_handoff`）、`test_rooted.py:815`（`retreat_rooted`）同一做法。试验 E 在主工作树打开开关期间跑 decide 测试，会有这一条失败，这是预期的，不是回归。

### 文字和 decide/config.json

`git grep` 找遍了提到 `main_up` 或"主力在上面的水面能呼吸"的地方（测试和 reviews 除外）。`renderer.js` 里 `unfollow` / `surface` / `ok` 的"（卡住提前：主力在上面的水面能呼吸）"没写开关：这几行只在开关打开时才会出现。

`decide/config.json` 按 JSON 和按行各比较了一次：每行只是在 `}` 前加了这个键，原有键的顺序和值、LF 换行、结尾换行都没变。8233f1e 的这个文件和 2d0ffcb、主工作树当前文件逐字节相同，主工作树里它没有本地修改，所以合并只会加这个键。

### 低 1：entry 不按距离忘，水面线消失时清 w["sent"]

BankWorld 的 `bank_plan` 每次都从岸上起点规划，卡住重新规划后会把主力带回起点，结果不可比。所以我按原复审的做法让它从主力现在的位置规划，再给 status 年龄排一个时间表，在 e80213f 和 b065a3e 的引擎上各跑一遍（b065a3e 的 `StaleBankWorld`，1280 那条约 290 码的河）：

```
                                         e80213f                          b065a3e
status 一直旧 2 秒（低 1 的情形）          49 s 误停（第 2 次潜水）            66 s 到达，每人水下 ≤ 3 s
status 旧 1 秒                             64 s 到达                         64 s 到达
年龄 0、1、2 轮转（退避）                  66 s 到达                         66 s 到达
前 15 秒旧 1 秒，之后一直旧 2 秒          53 s 误停，每人水下 6–7 s           73 s 误停，四人水下 32–34 s
前 30 秒旧 1 秒，之后一直旧 2 秒          95 s 误停，四人水下 32–34 s         88 s 误停，四人水下 32–34 s
前 15 秒旧 1 秒，之后每四轮一次新鲜        64 s 到达                         64 s 到达
```

第 4、5 行是实现者说的限制 1：看到的水面在最后一次被确认 150 码后忘掉，之后的步进点在河底，主力第一次缺氧时 W5 让它回到最后能呼吸的点，其他人留在河底（W5 等水时不发跟随）。开关关着时，守护要等到剩 30 秒才上浮（四次），第二次潜水以"这段路线在水下"停下。清掉 `w["sent"]` 只是让下潜早了约 7 秒，也少了一次卡住；e80213f 第 4 行的 6–7 秒是因为探针在停下时就不再计数，停下时那些人还在河底。所以这两处修改没有带来新的误停，也没有新的一种"留在水下"。

限制 1 可以接受：它要求连续约 32 秒没有任何人的 status 不超过 1.5 秒，第 6 行说明每四条记录有一次新鲜就够了。采集器默认 status 每轮读（`collector/config.json` 的 `status_s` 是 1）；退避时 status 这类额外读取最多每 3 秒一轮（`collector/runner.py:56-66`），年龄按 0、1、2 轮转。只有 status 完全读不到时才会触发，而那时 status 年龄 10 秒后就超过 `water_status_max_s` 和守护的 `STALE_S`，W5 和守护的呼吸判断本来就失效了。想彻底去掉这个限制，可以用原复审给的另一种改法：确认"有人在水面线附近能呼吸"时用 W5 的 `_air(m) == "ok"`（status 10 秒内）。这不是必须的。

### 低 2：按记录的 ts 数两轮

`ts` 来自这一轮读到的 view（`engine.py:1314`），也就是记录自己的 `ts`（`live.py:401`）。同一条记录被读两次时，链条不断，下一条新记录里同一个人还在同一高度才换掉 entry（把重读改成断开的 p2 被 `test_engine.py:1727` 杀掉）。

探针（status 旧 1 秒）：1331 每条记录读两次，e80213f 在 5 秒时把正在下潜的盗贼当成水面（水面线 15.8，呼吸线 17.9），b065a3e 的 entry 留到 8 秒，再换成 19.3；只读一次时 entry 在 6 秒被换掉。1280 读两次时，b065a3e 在 10 秒换掉 entry，e80213f 在 9 秒。两条河每人在水下最多 2 秒，没有守护上浮。"entry 偏高时多留约 2 秒"成立，可以接受。

年龄按 0、2 交替时，没有两条连续的新鲜记录，偏高的 entry 会一直留到上岸（1331：水面线 29.6，漂浮 z 20.3；1280：23.5 对 21.7）；在 e80213f 上，1280 的 entry 28 秒时按距离忘掉，马上换成看到的水面。采集器不会产生这种节奏，BankWorld 的服务器也把人停在水面，两条河都照常到达。它只在实地试验 D 不通过时有影响，原复审第 3 条给的上限（主力自己是新鲜样本时，entry 比它高 3 码以上就立刻按它算，不等两轮）也覆盖这种情况。

每条记录读两次的过河，在 e80213f 和 b065a3e 上都要 108 秒（读一次是 64 秒）：探针里新的一步只在新记录上发出，主力每到一个步进点要多站一秒。这和本提交无关。

### 测试和变异

六套测试在 `git archive b065a3e` 解出的副本（`%TEMP%\2\w6a-par\src`）里前台运行，`PYTHONDONTWRITEBYTECODE=1`，副本里 0 个 `__pycache__`。check.js 用主工作树 `logs/*.jsonl`（9 个文件）复制到副本里的 `logs`，没有建 junction。

`python decide/tests/mutations_breath.py` 在 wow-breath6a 里运行（脚本只读工作树，复制到 `%TEMP%\2\mut-breath-*`）：基线（decide 6 个模块、`longmove.tests.test_engine`、`test_http`）通过，116 个变异全部被杀，副本里 0 个 `__pycache__`，副本已删除。"fu" 组 23 个：开关 4 个、低 1 三个、低 2 两个，复审存活的 x1、x2、x4、x5、x6、x8、x11、x12、x25、d1–d4、d6 各一个。

我另写的 11 个（`%TEMP%\2\w6a-par\tools\mutate_pa.py`，结果 `mut_pa.json`）杀掉 7 个：p2（重读断开）、p5（`ts` 用时钟）、q2（`== True`，`1 == True` 成立）、q3（键名写错）、q4 / q5（`unfollow` / `ok` 的 `early` 只认 `stuck`）、q6（先问 `main_above` 再问开关）。存活的 p1、p3、p4、q1 见 Issues。探针是 `tools\probe_pa.py`、`probe_seen.py`、`probe_double.py`，决策比较是 `dc_trace_pa.py`、`cmp_pa.py`（结果 `dc_2d0.json`、`dc_new.json`）。

</details>

<details>
<summary>File map</summary>

- `decide/trees/breath.py`：`MAIN_ABOVE_SWITCH`、`main_above_on`，`due()` 和 `prepare` 的第 1 段复位带开关，文档。
- `decide/config.json`：五节各加 `"breath_main_above": false`。
- `decide/settings.py`：文档加上这个开关。
- `decide/trees/healer.py`、`mage.py`、`paladin.py`、`rogue.py`、`tank.py`：[A0] 写明开关、默认关。
- `decide/tests/test_breath.py`：`MainAbove` 打开开关，加 d1–d4、d6 的用例；新的 `MainAboveSwitch`。
- `decide/tests/mutations_breath.py`："fu" 组 23 个，原有变异按改动后的行更新。
- `longmove/engine.py`：`_swim_floor` 里 entry 不按距离忘、`seen_low` 带 `ts`、水面线消失时清 `w["sent"]`，文档。
- `longmove/tests/test_engine.py`：`StaleBankWorld`、`SwimFollowup`，`WaterPostApproval` 补 x25，旧用例设 `view_now`。
- `longmove/README.md`、`decide/README.md`、`决策树/*.md`：开关、默认关，低 1 / 低 2 的说明。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：KEY_TIP、stuck 行和断言。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-breath6a diff 8233f1e..b065a3e`。审查用的副本、脚本和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\w6a-par\`。

</details>

VERDICT: APPROVED
