# 撤退中被定身：修复轮复查（开关 `retreat_rooted`，默认关）

审查对象：worktree `C:\Users\Administrator\Desktop\wow-rooted`，分支 `retreat-rooted`。主体是修复轮 c69a2e0（`git diff 8b56ed0..c69a2e0`），另看合并 8b56ed0（tank-near-mob 的 cb3aa6f）的冲突解决和它与本改动的交互。上一轮审查是 `reviews/review-retreat-rooted-20261208.md`（NEEDS_CHANGES，9 条）。父会话要求先合并 tank-near-mob / tank-healer-reach：这两个分支（cb3aa6f、b7d6a33）都已经是 HEAD 的祖先（`git merge-base --is-ancestor`）。本审查没有合并、没有改代码、没有提交。

这一轮把整套定身行为放到了每个角色的开关 `retreat_rooted` 后面（`shared.rooted_on`，`decide/config.json` 五个分区都是 `false`），并按上一轮的第 1、3、4(1)、5、7、8、9 条做了修改；第 2、4(2)、6 条按提交说明留给 Supervisor。"关 = 以前"我用两种办法核对过，都成立。第一种：把改动前的测试集（6e3544d 合并 cb3aa6f 得到的基线，805 个用例，其中 `test_retreat` 还是用 Frost Nova 测卡住行）放到现在的代码上跑，全部通过。第二种：40 个随机撤退场景（随机定身 / 昏迷 / Dazed、剩余秒数、status 年龄 0.2–5 秒、血量、近身怪，第二遍开着，坦克的 `retreat_stuck_to` 开着），基线代码和现在的代码逐轮输出的动作、`by`、第二个动作和全部 `retreat` 日志行逐字节相同。四套测试重跑通过（decide 858、collector 163、common 117、longmove 301）。check.js 在临时副本里建 junction 跑过：183089 通过、0 失败、0 行没有格式，junction 已删除。

Watch for：新加的"沿用上一次 status 的定身"（`hold_kept`，`unread` 行）期间什么都不发（确认）。治疗自己的 status 超过 3 秒没更新、身上还挂着定身时，10 码外 12% 的骑士连续 3 轮得不到治疗（确认，模拟；开关关着时同一场景放了盾和恢复）。沿用的时长取的是被选中那一个 debuff 的剩余时间：冰霜新星 8 秒加战争践踏 2 秒时，2 秒后就当作已经解除，接着两段路被判卡住跳过（确认，模拟）。控制台的「大撤退」说明没写这套行为在开关后面（确认）。这三条只在开关打开时生效，不影响现在上线的行为。第 2 条（模块 2 不认定身）仍是打开开关的前提。

**Verdict**: APPROVED

## High-level view

`rooted_on` 在三个入口最先判断：`rooted` 组的 `when`、每棵树 prepare 里的 `held_end`、骑士保命前的 `stunned_in_retreat`。开关关着时 `held()` 根本不会被调用，记忆里不会出现 `rooted`，`no_walk` 也不会被设置。开关在定住途中被关掉时，这次定身直接丢掉、不写结束行，之后按以前的规则走。

8b56ed0 的冲突解决保留了两边的内容（`settings.py` 说明、`shared.py` 常量、带 `rooted=` 和 `stuck_to_on` 的 `retreat_group`、`tank.py` 说明、坦克文档的 `R_retreat` 行）。两个开关可以分别打开；同时打开时，定身结束后坦克当轮就接着朝 Owenheal 走（有测试）。

第 1、3、5、7、8 条已经改对：定身结束改由每棵树的 prepare 判断，撤退在定住期间结束时写 `why: "retreat_over"`；骑士在撤退中昏迷时不放保命；`rooted` 行的 `leg` 不超过 `legs`，并加了 `to`；正常结束后重新写 `leg` 行。

第 4 条的修法 (1) 对单个 debuff、status 中断的情况有效，但带来两个新问题：沿用期间什么都不发，治疗不救急，近战挂着的攻击会带人追怪；沿用时长只按被选中的那个 debuff 算。两条都只在开关打开时出现，要在打开开关前改。

留给 Supervisor 的第 2、4(2)、6 条在开关默认关闭时可以接受。模块 2 的"主力走不动就结束"不管开关开不开都一样，所以关着时行为和以前完全相同。但不改第 2 条，打开开关后主力被定住 6 秒以上时，"定身结束再接着撤"仍然做不到，而这正是 17:42 的场景。`decide/README.md` 和 `通用-决策流程.md` 都写了第 2 条和第 4(2) 条；第 6 条只写在 README 里。

<details>
<summary>Issues (7)</summary>

1. **沿用期间什么都不发**（中，确认；开关打开前要改，现在不阻塞）— `decide/trees/shared.py:825`、`879-890`。场景：治疗被 Frost Nova 定住，自己的 status 年龄 3.5–5.5 秒，Owenlight 在 10 码外 12%，连续 3 轮 `rooted/unread`，什么都没发；开关关闭时同一场景放了盾和恢复。定身提前断掉时（很可能：Frost Nova、Gouge、Sap、Polymorph 挨打会断），人会站着不动最多约 5 秒；近战挂着的攻击命令会带人追怪到沿用结束（很可能）。修法：沿用从 status 变旧算起最多约 3 秒，和剩余时间取较早的；`unread` 行按角色给可做的事，治疗放 `r_heal` 那种只救急的瞬发，其他人照旧 HOLD。
2. **沿用时长只取被选中的那个 debuff**（低，确认）— `decide/trees/shared.py:868-874`、`927`。场景：Frost Nova 8 秒加 War Stomp 2 秒，之后 status 一直不新鲜，第 2 轮就写 `rooted_end(free)`，随后 `stuck_skip 2`、`stuck_skip 3`；两个定身（Frost Nova 2 秒排在前面，Encasing Webs 8 秒）的结果一样。修法：昏迷和定身各记最晚的结束时间，`hold_kept` 先看昏迷，再看定身。
3. **控制台说明没写开关**（低，确认）— `heal-guard-app/renderer/renderer.js:13`。「大撤退」的说明（`KEY_TIP.retreat`）没列被定住 / 定身结束，也没写开关；需求要求控制台说明这套行为在开关后面。修法：照交水那一条（"默认关，decide/config.json water_handoff"）加一句，check.js 加一条检查。
4. **第 2 条：模块 2 不认定身**（高，确认；留给 Supervisor，开关关着时不影响）— `common/retreat.py:66`、`294-299`。打开开关前必须定下来，否则主力被定住 6 秒以上时撤退以 `stuck` 结束，同一场不再撤。建议在 `decide/README.md:78` 的开关说明里写明"打开前先解决这一条"。
5. **第 4 条修法 (2)：debuff 显示之前已经跳过的点不补回来**（中，确认；留给 Supervisor）— status 比位置晚 1–2 轮时仍会跳点，文档已写（`decide/README.md:88`、`决策树/通用-决策流程.md:200`）。
6. **第 6 条：定身结束那一轮读条被打断、攻击命令带人追怪**（低，确认；留给 Supervisor）— 补进 `决策树/通用-决策流程.md:200` 的"已知没做"，现在只有 README 写了。
7. **新的测试缺口**（低）— `decide/tests/test_rooted.py`：沿用期间治疗救急、沿用期间近战挂着攻击命令、两个定身 / 昏迷叠加后 status 中断、骑士在沿用的昏迷里残血，都没有用例。

</details>

<details>
<summary>Details</summary>

## "关 = 以前"怎么核对的

基线是在临时克隆里用 6e3544d（定身改动之前）合并 cb3aa6f 得到的，相当于"今天的撤退 + 坦克的三个开关"；合并时只有 `settings.py` 的说明文字冲突。和 c69a2e0 相比，代码上的差别只剩定身这一套。`healer.py` 里 `c2_danger` 拆出了 `danger_heal`，`c4_heal` 的 `stay` 多了 `no_walk`：`no_walk` 不在 flags 里时，每个分支都和原来相同，而 `no_walk` 只由 `r_held` 设置。

随机场景覆盖到了 `stuck_skip` 333 行、`stuck_to` 37 行、`frost_nova` 37 行、骑士 `self_save` 27 次、治疗撤退中的瞬发 91 次，第二遍开着。把开关打开再跑同样的场景，得到 `rooted` 451 行、`rooted_end` 393 行、`unread` 32 轮，`stuck_skip` 降到 3 行，说明这些场景确实走到了定身的各条路径。

开关在定住途中由开变关时，`held_end` 去掉 `memory["rooted"]`，不写行。定住期间 `r_held` 每轮都清掉 `retreat_stopped`，所以反击时挂了攻击命令的话，关掉后第一轮会先发一次 `stop_attack`，再重发这一段的移动。由关变开时，当轮开始写 `rooted` 行。

## 沿用上一次 status 的定身：两个新问题

`hold_kept`（`shared.py:879-890`）在这一轮 status 不新鲜时，沿用上一次新鲜 status 里定身的结束时间，`rooted` 组随后命中 `unread` 行（`shared.py:825`）直接 HOLD。上一轮第 4 条场景 a 的跳点因此不会再发生（`Kept` 的 5 个用例），但有两个缺口。

第一个缺口：沿用期间什么都不发（确认），一直持续到旧 status 上的剩余时间用完。Frost Nova 最长约 8 − 3 = 5 秒，Entangling Roots、Net 这类更长的定身更久。定身其实可能已经提前解除（很可能）：Frost Nova 挨打会断，Gouge、Sap、Polymorph、Sleep 挨打也会断，而被定住的人恰恰都在挨打。临时副本里的模拟：治疗被定住，自己的 status 年龄 3.5–5.5 秒，Owenlight 在 10 码外 12%。开关打开时连续 3 轮都是 `R_retreat/rooted/unread`，什么都没发；开关关闭时依次是 `instant_heal` 盾 → `walk` → `instant_heal` 恢复。对治疗来说，这一轮的修法让救急比改动前更差。近战如果在反击时挂了攻击命令，定身一断，服务器的自动攻击就会带着人追怪，直到沿用结束、下一轮发出 `stop_attack`（很可能）。上一轮第 6 条说的是"追一轮"，这里可能追好几秒。骑士沿用的若是 Gouge / Sap / Polymorph 这类挨打会断的昏迷，残血时的保命也会一起推迟（很可能，`paladin.py:580` 用的是 `holding`）。

第二个缺口：沿用的结束时间只取被选中那个 debuff 的（确认）。`held` 先取昏迷，再取名单里排在前面的定身（`shared.py:868-874`），`r_held` 只记这一个的 `until`（`shared.py:927`）。模拟：Frost Nova 8 秒加 War Stomp 2 秒，第一轮 status 新鲜，之后一直不新鲜。第 1 轮是 `stunned`，第 2 轮起就是 `walk`，日志依次是 `rooted_end(free)`、`stuck_skip 2`、`stuck_skip 3`，而这时 Frost Nova 还剩约 6 秒。两个定身叠加（Frost Nova 2 秒排在前面，Encasing Webs 8 秒）的结果相同。这正是第 4 条要防的跳点。

## 逐条复查

第 1 条（开关）：`is True` 让 `1`、`"true"`、`"yes"`、缺省都算关（`test_missing_or_not_true_is_off`），`test_the_file_has_it_off_for_all_five` 检查 config 文件本身。骑士在开关关闭时，昏迷中照旧放保命（`test_off_the_stunned_paladin_saves_itself_as_before`）。

第 3 条（撤退在定住期间结束）：`held_end`（`shared.py:935-956`）在五棵树的 prepare 里都调用了，位置在 `learn` 之后。撤退关闭或开始了另一次撤退（`since` 变了）写 `retreat_over`；同一次撤退里新鲜的和沿用的定身都没有了，写 `free`。另一次撤退开始的那一轮，先写旧定身的结束行，同一轮再为新撤退写 `rooted`，`leg` 从 1 开始。`test_the_retreat_ends_while_it_is_held` 走的是模块 2 真实的结束路径。沿用因为时间到而结束、status 仍然不新鲜时，写的也是 `free`，控制台显示"接着往回走"，其实并不知道定身是否已经解除（确认，只影响日志的含义）。

第 5 条（骑士昏迷时放保命）：`paladin.py:580` 在开关打开、撤退中、昏迷时不放，昏迷一结束当轮就放（`test_the_stunned_paladin_saves_itself_only_once_the_stun_ends`），撤退外照旧（`Outside`）。

第 7 条：控制台按 `to` 显示"朝 X 走的路"，`rooted_end` 按 `why` 区分文案，NODE 加了 `unread`，check.js 加了 5 条检查。上一轮建议的 `done` 字段没加，来路已经走完时会显示"第 12/12 个点不跳、不换路"，可以接受。

第 8 条：正常结束时 `retreat_walk["leg"] = None`（`shared.py:954`），下一次移动重新写 `leg` 行、重置 `leg_t` / `leg_from`（`test_after_the_hold_its_leg_is_logged_anew`）。

第 9 条：test_rooted 现在 53 个用例，上一轮列出的缺口只剩"主力被定住 6 秒以上撤退不结束"没测（第 2 条没做）。新缺口见 Issues 第 7 条。

## 合并 8b56ed0

`retreat_group` 的 walk 行是 `r_walk(c, stuck_to_on(c, stuck_to))`，`rooted` 组排在 `stop_attack` 前面。`r_to_member` 里 tank-near-mob 新加的 `STUCK_TO_LEFT_YD` / `arrived` 重置和定身没有交互，因为定住期间 `r_walk` 不运行。CRLF（CRLF/LF 行数）：`decide/README.md` 552/0、`decide/trees/tank.py` 819/0、`decide/trees/mage.py` 2087/0、`决策树/通用-决策流程.md` 301/0，LF 文件里没有混进 CRLF。`git diff --check` 报的 trailing whitespace 都是这四个文件里的 `\r`。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`ROOTED_SWITCH` / `rooted_on`；`retreat_group` 的 `rooted` 组加开关和 `unread` 行，去掉 `R_retreat` 的 prepare；`held` 记 `held_fresh` / `held_until`；新增 `hold_kept`、`holding`、`stunned_in_retreat`；`r_held` 记 `last` / `until`，`leg` 不超过 `legs`，加 `to`；`r_held_end` 改为 `held_end`（加 `why`，正常结束时重置 `leg`）。
- `decide/trees/healer.py`、`mage.py`、`paladin.py`、`rogue.py`、`tank.py`：prepare 里调用 `S.held_end`；骑士的 `self_save_now` 加昏迷判断；说明里写开关；`held` 改用 `holding`。
- `decide/config.json`：五个分区都加 `"retreat_rooted": false`；`decide/settings.py`：说明。
- `decide/tests/test_rooted.py`：53 个用例（新增 `Kept`、`More`、`Off`，`Lines` 里加了结束原因）。
- `heal-guard-app/renderer/renderer.js`：`rooted` / `rooted_end` 文案、NODE `unread`；`heal-guard-app/test/check.js`：对应检查。
- `decide/README.md`、`决策树/通用-决策流程.md`（CRLF）、`决策树/README.md`、五个角色文档：开关、沿用、结束原因、已知没做。

完整 diff：`git diff 8b56ed0..c69a2e0`；合并：`git show --cc 8b56ed0`（都在 `C:\Users\Administrator\Desktop\wow-rooted`）。

</details>

## 仍然开着

留给 Supervisor 的：第 2 条（模块 2 判"主力走不动"不看定身，是打开开关的前提）、第 4 条修法 (2)（debuff 显示之前已经跳过的点不补回来）、第 6 条（定身结束那一轮读条被打断、攻击命令带人追怪）。本轮新发现、开关打开前要改的：沿用期间什么都不发；沿用时长只取被选中的那个 debuff；控制台说明没写开关；对应的测试缺口。

VERDICT: APPROVED
