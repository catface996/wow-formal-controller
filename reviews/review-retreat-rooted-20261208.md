# 撤退中被定身 / 昏迷：不跳点、原地反击、照常治疗

审查对象：worktree `C:\Users\Administrator\Desktop\wow-rooted`，分支 `retreat-rooted`，`git diff 6e3544d..HEAD`（HEAD = b78af2c）：本次改动是提交 92ae330，另有合并 b78af2c（tank-healer-reach 的 c4bb020）。c4bb020 自身另有审查，这里只看它和本次改动的交互，以及合并时的冲突解决。依据：Supervisor 代用户 msg_1f58903c6869。审查期间父会话转达了需求变更 msg_1d63b9bd5104：整套定身行为默认关闭，放在开关 `retreat_rooted` 后面。父会话还要求合并 tank-near-mob。本审查按任务约束不改代码、不提交，所以没有合并，结论针对 b78af2c。

撤退中身上有定身或昏迷类 debuff 时，现在由 `R_retreat` 的第一个子组 `rooted` 接管这一轮。`shared.held` 按 debuff 名字认定身和昏迷，只认 3 秒内读到的 status。昏迷时什么都不发。定身时，近战普通攻击 6 码内在打自己的最近一只怪，法师打冰霜新星或火焰冲击 / 寒冰箭 / 火球，治疗按 C2 / C4 照常读条、谁都不走过去。定住期间这段路不判卡住，定身结束后先停一次攻击，再走同一段。在 status 新鲜、撤退一直开着的正常路径上，实现和设计一致，第二遍不会重复记行。四套测试在 b78af2c 上重跑全部通过（decide 825、collector 163、common 117、longmove 301）。

Watch for：坦克是主力，它被定住 6 秒，模块 2 就以 `stuck` 结束整次撤退，同一场战斗里也不会再撤（确认，内存模拟：冰霜新星 8 秒，第 7 轮 `how: "stuck"`）。所以在 17:42 那种场景下，规则里的"定身结束再接着撤"正好做不到。撤退在定住期间结束时不写 `rooted_end`（确认）。status 约 3 秒读不到时，定身被当成已经结束，这段路照样被判卡住、被跳过（确认，模拟）。骑士昏迷时照样发保命（确认，模拟）。按新需求整套行为要默认关闭，现在没有开关（确认）。

**Verdict**: NEEDS_CHANGES

## High-level view

`held` 和 `rooted` 组符合约定设计。记账（`r_held`）和治疗用的 `no_walk` 都只在这个组的 prepare 里设置，所以开关只要放进这个组的 `when`，关闭时就和今天的行为完全一样。

规则的后半句"定身结束再接着撤"有两处断开。第一处在模块 2：它不认识定身，主力定住 6 秒就结束撤退，并且整场不再撤。这条是实现者自己报告的遗留项，我认为必须阻塞。第二处是撤退在定住期间结束时，`rooted_end` 一行都不写，`memory["rooted"]` 一直留到下一次撤退才被悄悄丢掉。和第一处叠加后，这成了最常见的结局。

"不跳点、不换路"能成立的前提是：`held` 看到 debuff 不晚于 `walk_state` 判卡住，而判卡住只需要连续 2 轮几乎不动。status 约 3 秒读不到，或者 status 比位置晚 1–2 轮（README 自己写的"一般"情形），都可能让这段路先被跳过。跳过的段不会补回来；坦克开着 `stuck_to` 时，这次撤退剩下的时间会一直朝 Owenheal 走。

治疗定住时用 C4 照常加血，和 2026-12-07 的"撤退时，除非救急，否则不加血"相冲突。按最新规则"照常读条治疗"和约定设计，这个取舍可以接受。定身结束那一轮有两处小损失：正在读的条会被下一步移动打断，挂着的攻击命令会带着人追怪一轮。骑士的保命排在大撤退组前面，昏迷时也照样发。

定住期间 `r_walk` 不运行，所以 c4bb020 的 `stuck_target` 和"读不到等 3 秒"都不受影响。和 c4bb020 唯一的交互问题在 `stuck_facts`：同一段的 `leg_s` / `moved_yd` 把定住的时间也算进去了。

新用例覆盖了正常路径和第二遍。缺的场景有：撤退在定住中结束、status 中途读不到、从定身转为昏迷、已经在 `stuck_to` 模式时被定住、骑士昏迷且低血，以及开关。文档里"已知没做"漏了骑士昏迷时照发保命这一条。

<details>
<summary>Issues (9)</summary>

1. **缺 `retreat_rooted` 开关，现在始终开着**（高，确认，阻塞）— `decide/trees/shared.py:790-806`，`decide/config.json:2-6`。场景：按 b78af2c 部署后，任何一次撤退里只要有人身上挂着名单里的 debuff，行为就会改变，而 msg_1d63b9bd5104 要求等用户答复前默认关闭。修法：`rooted` 组改为 `when=lambda c: c.setting("retreat_rooted", False) is True and held(c) is not None`，`r_held_end` 加同样的门；在 config 的五个分区加 `"retreat_rooted": false`。测试要证明"关 = 以前"：开关关闭时，同样被定住的场景下，各角色的动作、`by`、日志行都和不挂 debuff 时逐轮相同（仿照 `Outside`），并且仍然出现 `stuck_skip`；现有的 on 用例打开开关后再跑。文档和控制台写明这套行为在开关后面。
2. **主力定住 6 秒，模块 2 以 `stuck` 结束整次撤退**（高，确认，阻塞）— `common/retreat.py:66`、`294-299`，`common/pipeline.py:27`（同一场不会有第二次撤退）。场景：内存模拟（`test_rooted.Scene`）里，撤退开始 2 秒后 Owentank、Owenlight、Owenblade、Owenfrost 都挂上 8 秒冰霜新星，第 7 轮模块 2 记 `{"how": "stuck", "after_s": 8.0}`。定身结束后没人再撤，全队在原地打；17:42 被定住的正是主力 Owentank。修法：`Retreat.step` 在主力自己的 status（采集记录里主力的 `auras` / `status_age_s`，用同样的新鲜度和剩余时间规则）显示定身或昏迷时，用当前位置重置 `main_seen`，不计这段静止时间。名单和判定挪到 `common/`（例如 `common/holds.py`），`decide.trees.shared.held` 改为从那里取，保证只有一份名单。这个改动也要受第 1 条的开关控制（开关放在哪里请 Supervisor 定）。测试：common 里补"主力定住 8 秒撤退不结束"，test_rooted 里补一条端到端用例（定身解除后接着走原来那段）。
3. **撤退在定住期间结束：没有 `rooted_end`，`memory["rooted"]` 残留**（中，确认）— `decide/trees/shared.py:868-880`、`806`（`r_held_end` 只在 `R_retreat` 的 prepare 里跑，而这个组的 `when` 是 `retreat_on`）。场景：在第 2 条的模拟里，Owentank 和 Owenblade 的日志都只有 `leg, leg, rooted`，没有结束行，`memory["rooted"]` 一直是 `{'since': 1013.0, 'kind': 'root', ...}`。控制台上显示一次永远不结束的定身，`after_s` 也丢了。修法：在撤退已经关闭、或 `since` 变了的第一轮记一行 `{"retreat": "rooted_end", "why": "retreat_over", ...}`（可以在树顶层加一个 prepare，或者包一层 `retreat_group` 的 `when`），正常结束记 `why: "free"`。控制台显示这个原因，check.js 加对应检查。
4. **status 中断或滞后时仍会跳点**（中，确认）— `decide/trees/shared.py:827`、`878-880`、`757-773`、`962-966`、`1070`。场景 a（模拟）：Owenblade 定住后，status 年龄从第 3 轮起超过 3 秒，日志依次是 `rooted(3)`、`rooted_end`、`stuck_skip(3)`、`leg(4)`、`rooted(4)`：第 3 段被跳过，还多记了一次定身。如果是坦克并且开着 `stuck_to`，它会在这次撤退剩下的时间里一直朝 Owenheal 走。场景 b：同一段路重发时 `started` 不变（1070），所以走到半路时，只要连续 2 轮位移都小于 1 码就判卡住；如果 debuff 晚 2 轮才出现在 status 里（`decide/README.md:87`），卡住就可能早一轮被判出来。修法：(1) 最后一次 status 即使超过 `HELD_FRESH_S`，只要它列出的定身 / 昏迷还有剩余时间（剩余秒数减去年龄仍大于 0），就继续清 `move` / `move_stuck`，不判卡住，但不跑反击那几行；(2) 定身开始时，撤销这次撤退最近约 3 秒内的 `stuck_skip` / `stuck_to`（跳过前把 `{i, to}` 存进 `retreat_walk`），并记在 `rooted` 行里。两种情况都补测试。
5. **骑士昏迷时照发保命**（中，确认；后果很可能）— `decide/trees/paladin.py:567-583`、`754`，`decide/execute.py:90`、`359-360`。场景（模拟）：Owenlight 挂着 Hammer of Justice，血 12%，这一轮发出 `Owenlight/self_save cast 5573`，违反"昏迷什么都不发"。服务器拒绝的回复会被归为 `other`，Divine Protection 和后备的 Lay on Hands 各被标 2 秒不可用，昏迷一结束保命最多会晚 2 秒，而这时血量低于 20%。修法：`self_save_now` 加条件 `(S.held(c) or (None,))[0] != "stun"`（只在开关打开时生效），补"昏迷低血不发、昏迷结束当轮就发"的测试，写进文档的"已知没做"或行为说明。
6. **定身结束那一轮：读条被打断，攻击命令带人追怪**（低，确认）— `decide/trees/shared.py:796-806`、`651-657`，`decide/trees/healer.py:791-798`，`decide/trees/mage.py:2029-2034`。场景：治疗在定身还剩约 2 秒时开始读 Heal，定身结束后下一轮的 `r_walk` 发 move，打断这条读条，这一轮和这次治疗都白费。近战这边，服务器一解除定身，挂着的 attack 就开始追怪，直到下一轮的 `stop_attack` 才停（至少 1 轮，再加上 status 的滞后）。修法（可选）：用剩余秒数判断，剩余时间不够读完的条不读，改放瞬发；定身剩余时间不到一轮时，近战发 `stop_attack` 而不是 HOLD。
7. **`rooted` 行和控制台文案**（低，确认）— `decide/trees/shared.py:859`，`heal-guard-app/renderer/renderer.js:246`。场景：来路已经走完的成员（`st["i"] == legs`）被定住时，控制台显示"第 13/12 个点"；治疗和法师的定身也写成"原地反击"；坦克在 `stuck_to` 模式下写"不换路"，会误导读日志的人。修法：`leg` 用 `min(i + 1, legs)`，另加 `done` / `to` 字段，文案按这两个字段和角色区分（治疗写"原地治疗"），check.js 补检查。
8. **`stuck_facts` 的 `leg_s` / `moved_yd` 把定住时间算进去**（低，确认）— `decide/trees/shared.py:692-701`、`782`、`729`。场景：坦克在第 3 段被定住 8 秒，之后在同一段上又被判卡住；`stuck_skip` 里的 `leg_s` 约 11 秒，`moved_yd` 很小，`steps` 里还有一步跨过整个定住期（坦克的 `walk_state` 只在 `r_walk` 里跑，定住期间没有读数）。日志会把原因算到走路头上。修法：`r_held_end` 正常结束时设 `retreat_walk["leg"] = None`，下一次 move 就会重新记 `leg` 行，并重置 `leg_t` / `leg_from`，控制台也能看到"接着走第 N 段"。
9. **测试缺口**（低，确认）— `decide/tests/test_rooted.py`。没测到的场景：撤退在定住中结束（第 3 条）；status 中途读不到（第 4 条）；同一次定住里从定身变成昏迷（`kind` 停在 root，`stunned` 行要接管）；已经在 `stuck_to` 模式（`st["to"]` 有值）时被定住，定身结束后应当马上再朝 Owenheal 发 move；骑士昏迷且低血（第 5 条）；主力定住 6 秒以上（第 2 条）；开关关闭 / 打开（第 1 条）；来路走完后被定住（第 7 条）。

</details>

<details>
<summary>Details</summary>

## 定身结束后撤退还在不在（第 2、3 条）

模块 2 的结束条件（`common/retreat.py:294-299`）是：开撤已满 6 秒，并且主力最近 6 秒里移动不到 2 码，就记 `how: "stuck"`，状态变为 `done`。`common/pipeline.py:27` 写明 `done` 一直保持到这场危险结束，不会有第二次撤退。按 `common/lead.py` 的顺序主力是坦克，而坦克站在近战距离里，正是冰霜新星这类范围定身最先打到的人。

```
t=0  模块 2 开撤（since）         各人走来路
t=2  冰霜新星 8 秒 → 4 人被定住    rooted 组接管，记 rooted
t=8  主力 6 秒内移动 < 2 码        模块 2：end how=stuck，state=done
t=8+ R_retreat 的 when 为假        C_fight 接管；rooted_end 不写
t=10 定身结束                      不会再撤（同一场没有第二次）
```

模拟结果和这条时间线一致：`[(1,'retreat') … (6,'retreat'), (7,'done') …]`，结束行是 `{'how': 'stuck', 'after_s': 8.0, 'main_moved_yd': 14.0}`。这个结束条件在改动前就存在，不是回归；但这次要实现的规则后半句在最典型的场景里落空，所以列为阻塞。如果 Supervisor 决定暂时接受，至少要在模块 2 的 `end` 行里记下"主力被定住"，否则以后调阈值时会把这类结束算成真的卡住。

`r_held_end` 只挂在 `R_retreat` 的 prepare 上，撤退一关就不再运行。实现者选择"上一次撤退里没结束的定身，到下一次撤退时不补结束行"，在撤退正常走完时影响不大；但和上面的结束条件叠加后，"定住中撤退结束"成了最常见的结局，`rooted` 行就成了孤行。

## 先于 status 被判卡住（第 4 条）

`walk_state` 判卡住需要 3 次读数、2 步都小于 1 码，并且 `track[1]` 晚于这次 move 的 `started`（shared.py:962）。同一目的地每 3 秒重发时，`learn_common` 保留原来的 `started`（1070），所以走到半路被定住，最快第 2 轮就判卡住。如果读到 debuff 和判卡住发生在同一轮，不会出错：坦克的 `walk_state` 在 `r_walk` 里，排在 `rooted` 组后面，这一轮根本不跑；其他人在 prepare 里判了卡住，`r_held` 同一轮就清掉。只有 status 严格晚于判卡住时才会出错。

status 读不到的模拟（Owenblade，第 1–5 轮（从 0 数）status 年龄依次是 1.2、2.2、3.2、4.2、5.2 秒）：

```
(0..2) rooted/hold    (3) walk move    (4) R_retreat/hold    (5) walk move    (6) rooted/hold
lines: leg 1, leg 2, leg 3, rooted 3, rooted_end, stuck_skip 3, leg 4, rooted 4
```

3 秒的新鲜度限制本身有道理：玩家身上的冰霜新星挨打会提前解除，旧 status 上的剩余秒数不可靠。但"不判卡住"和"原地反击"不必用同一个门槛。只要旧 status 上还有剩余时间，不判卡住是偏安全的一侧，最坏只是晚一两轮才跳过一段真正卡住的路。

## 治疗定住时照常加血

2026-12-07 的规则"撤退时，除非救急，否则不加血"，理由是加血会把追兵引到治疗身上。被定住的治疗本来就跑不掉，最新规则也明确写了"照常读条治疗"，所以接受用 C4 加血。定身结束后治疗可能带着更多仇恨开始跑，这一点值得在日志里观察。

## 实现者自选的做法

单独设一行 `stunned` HOLD：好，控制台能单独显示"昏迷中不动"。`hit_back` 只要攻击命令所在的怪还在 6 码内打自己就不换目标：可以，避免在两只怪之间来回切换。`rooted` 行带 `legs`：可以，但 `leg` 可能超过 `legs`（第 7 条）。上一次撤退的定身悄悄丢弃：不行，见第 3 条。每次定住只记一行 `rooted`：可以；中途从定身变成昏迷时 `stunned` 行仍然接管，只是 `kind` 记的是开头的值，测试没有覆盖（第 9 条）。治疗的 C4 包上 `unfollow_first`：和 `C_fight` 里 C4 前那条 `stop_follow` 等效，定住时放瞬发不先停跟随，因为人本来就走不动，可以。治疗定住时用 C4：见上一节，可以。

三个遗留项的结论：模块 2 的主力卡住要阻塞（第 2 条）；骑士昏迷时的保命只需改一行，这一轮就改（第 5 条）；判卡住先于 debuff 出现的情况，这一轮至少做第 4 条的修法 (1)，修法 (2) 可以随后跟上。

## 与 c4bb020 的交互和合并

合并保留了两边的日志行列表、常量，以及坦克说明和坦克决策树文档的两段内容。test_retreat 里改成 Dazed 是对的：冰霜新星现在会挡住走路，不再产生 `stuck_to`。CRLF 检查（CRLF/LF 行数）：`decide/trees/tank.py` 753/0、`decide/README.md` 550/0、`decide/trees/mage.py` 2086/0、`决策树/通用-决策流程.md` 299/0；LF 文件里也没有混进 CRLF。

已经在 `stuck_to` 模式的坦克被定住时，定身结束那一轮 `memory["move"]` 已经清空，它当轮就会再朝 Owenheal 发 move。这一点读代码可以确认，但没有测试（第 9 条）。按父会话的说明，`stuck_to` 在 tank-near-mob 上已经改成默认关闭；关闭以后，第 4 条的后果从"换路"变成"跳点"，仍然违反规则。

## 测试和文档

`decide/config.json` 里五个角色都开着 `second_action`，第二遍在线上也会跑；`Lines` 组开着它测了"只记一次"，缺口见第 9 条。文档（`decide/README.md:78-88`、`决策树/通用-决策流程.md`、各角色文档、`决策树/README.md`）里"已知没做"写了模块 2 和滞后两项，没写骑士昏迷时照发保命。加上开关以后，这些地方都要注明"默认关闭（`retreat_rooted`）"。check.js 我没有运行（没有建 junction），实现者报告 0 失败；变异测试没有重跑。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：`ROOT_AURAS` / `STUN_AURAS` / `HELD_FRESH_S` / `HIT_BACK_YD`，`retreat_group(rooted=)` 的 `rooted` 组和 `r_held_end`，`held`、`r_held`、`my_attackers`、`r_hit_back`、`HIT_BACK`；合并后还有 c4bb020 的 `stuck_target` / `stuck_facts` / `r_to_member`。
- `decide/trees/healer.py`：`c2_danger` 拆出 `danger_heal` 并加 `no_walk` 分支；`c4_heal` 的 `stay` 加 `no_walk`；新增 `busy`、`ROOTED` 表，树里加 `rooted=`。
- `decide/trees/mage.py`：`ROOTED_NUKES`、`r_rooted_nuke`、`rooted_casting`、`ROOTED` 表，树里加 `rooted=`（CRLF）。
- `decide/trees/tank.py`、`paladin.py`、`rogue.py`：`retreat_group(rooted=(S.HIT_BACK,))` 和模块说明（tank.py 是 CRLF）。
- `decide/tests/test_rooted.py`：新增 34 个用例；`decide/tests/test_retreat.py`：合并时改成 Dazed。
- `heal-guard-app/renderer/renderer.js`：`rooted` / `rooted_end` 文案，节点名 `rooted` / `stunned` / `hit_back` / `nuke`；`heal-guard-app/test/check.js`：对应检查。
- `decide/README.md`（CRLF）、`决策树/通用-决策流程.md`（CRLF）、`决策树/README.md`、五个角色的决策树文档：定身规则、日志行、已知没做。

完整 diff：`git diff 6e3544d..HEAD`；只看本次改动：`git show 92ae330`；合并解决：`git show --cc b78af2c`（都在 `C:\Users\Administrator\Desktop\wow-rooted`）。

</details>

VERDICT: NEEDS_CHANGES
