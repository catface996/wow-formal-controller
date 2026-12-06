# 赶路不还手：主力赶路时被怪打，五个守护统一先不还手

审查范围：`git diff b06aa5a 06f4a99`（2026-12-06）。严重程度分 必须修 / 建议修 / 小问题；把握程度分 已确认（读代码或模拟复现）/ 很可能 / 可能。

这次提交在模块 2 里加了状态机 `common/travel.py`：脱战时主力 2 秒内的平面速度 ≥3 码/秒算“在赶路”，这时开始的战斗进入 hold。只要被打的人都不低于 50%、打队伍的怪少于 3 只、没有精英、主力还在走（≥1.5 码/秒，停满 3 秒算到）、不在副本，五个守护就都不还手；任一条不满足就放开，这场打完前不再回到 hold。判断结果写进每个守护文件的 `travel` 字段，五棵树在上浮换气和读不到位置之后各加了一组 `T_travel`：近战停一次攻击命令，骑士只补 buff，法师和治疗继续跟随，治疗只放真言术：盾和恢复。用户的六条细化和“副本里默认不启用”都实现了，common 47、decide 394、collector 89 个测试和 `node test/check.js` 全部通过。

**Watch for:**
- 主力自己走去接怪也算赶路（很可能）：agent 把坦克走到任务怪旁边或给坦克下 `attack`，怪在坦克还在走时仇恨，全队 hold 5 轮；坦克还会因为上一场残留的 `memory["attacking"]` 在 hold 第一轮发 `stop_attack`，把 agent 的攻击命令取消（已确认）。
- hold 的起点不看当前速度（已确认）：主力停下 1–4 秒后才开始的战斗也进 hold，持续 4–1 轮，日志写“每秒 0.0 码”。
- 速度窗口写死 2.5 秒（已确认）：采集 `poll_s` ≥2.5（配置允许 1–60）时速度永远算不出来，功能悄悄失效。
- 治疗的跟随会被公共冷却卡住（已确认）：hold 开始时没在跟随、又有人缺恢复，模拟里 8 轮没发过一次 follow。
- hold 期间有队员死亡不会放开（已确认），这场还会被记成“甩掉了”，下一只怪又开始新的 hold。

**Verdict**: NEEDS_CHANGES（需要修改）

## High-level view

模块 2 只用主力的平面速度区分“赶路”和“站着”，战斗开始那一轮只要上一轮还是 travelling 就进 hold。主力为了接怪而走（agent 走向任务怪、`attack` 让服务器带着追）和为了赶路而走因此分不开；travelling 又会在主力停下后保持 3–4 秒，起点不再看主力现在动没动。速度窗口固定 2.5 秒，采集周期一长就再也算不出速度。

攻击者计数、精英判断和只看被打的人血量都符合用户的细化。问题在边界上一律偏向继续不还手：死亡和读不到的队员直接从统计里掉出去，hp 为 None、攻击者品级未知、主力 map 未知都不放开，hold 也没有时长上限。

守护这边，五个 `T_travel` 组里都没有攻击、嘲讽、变羊或走位。`stop_attack` 每次 hold 只发一次，但它判断的 `memory["attacking"]` 在战斗结束后不清，所以多数时候是在给上一场的死怪发停止，agent 的攻击命令反而会被它误伤。治疗组在公共冷却内整轮 HOLD，挡住了下面的跟随。

测试覆盖了用户列出的每一条需求，但主力换人、读不到、换地图、轮询周期、hp 为 None、队员死亡、治疗没在跟随、主力去接怪都没有用例；decide 层“放开后全队开打”的测试只验证了坦克。旧测试加的 4 轮站立是必需的，没有掩盖旧逻辑的回归，但“走着被打 → hold → 治疗掉到 50% 以下放开 → 找安全点”这条路径没有测试。

控制台在同一轮 hold 又 release 时连出两行，release / end 行没有 `main`；文档有几处和代码不一致。

<details>
<summary>Issues (14)</summary>

1. **主力接怪被当成赶路**（必须修，很可能）— `common/travel.py:106-120`：agent 把坦克走到任务怪旁或下 `attack`，怪在坦克还在走时仇恨，模拟里 r04 进 hold，坦克站定后 r05–r08 仍 hold，r09 才放开，头 5 轮没人还手。修：主力自己的目标（`rec["members"][main]["target"]`）是 attackers 之一时记为 `fight`，不进 hold。
2. **`stop_attack` 依赖不会清掉的攻击记忆**（建议修，已确认）— `decide/trees/shared.py:426-432`、`:613`、`:617`：打完 A 后坦克记忆仍是 `attacking: "A"`，下一次 hold 第一轮发 `stop_attack`，agent 刚下的 attack 会被取消，没有 agent 时三个近战也各浪费一轮。修：`fight_clock` 报 `ended` 时清掉 `memory["attacking"]`，只停不属于这场 attackers 的攻击命令。
3. **hold 起点不看当前速度**（建议修，已确认）— `common/travel.py:106-108`、`:116`：主力停下后第 1/2/3/4 秒开始的战斗分别 hold 4/3/2/1 轮，日志写 0.0 码/秒。修：进 hold 时要求这一轮 `v >= TRAVEL_KEEP_YD_S`。
4. **速度窗口固定 2.5 秒**（建议修，已确认）— `common/travel.py:71-76`：`poll_s` 为 2.6 或 3 时速度一直是 None，从不进 hold；`poll_s` 为 1 时主力连续 3 轮读不到位置也会以 `stopped` 放开。修：窗口按 `poll_s` 放宽（如 `max(2, 2 * poll_s) + 0.5`），算不准时记一条日志。
5. **队员死亡不放开**（建议修，已确认）— `common/travel.py:88-95`、`:127-128`：盗贼 55% 被一轮打死后 hold 继续 2 轮，被记成 `outran`，怪转打坦克又开始新的 hold。修：hold 开始时记下活人，有人变成 dead / ghost / unreadable 就放开，`end` 增加 `died`。
6. **治疗跟随被公共冷却卡住**（建议修，已确认）— `decide/trees/healer.py:717-720`：hold 开始时没在跟随、坦克 60% 另三人 70%，8 轮没发 follow，主力拉开 56 码。修：改用 `S.no_cast_in_gcd(t_heal, hold=False)`。
7. **hold 没有时长上限**（建议修，可能，需用户决定）— `common/travel.py:124-145`：一只怪靠眩晕一直贴着时 hold 会持续到目的地，治疗每 15 秒补一次盾和恢复，到了以后怪仍是满血。修：先看 `held_s` 的实际最大值，再考虑加 `travel_max_hold_s`（如 20 秒）。
8. **decide 层放开测试只验证坦克**（建议修，已确认）— `decide/tests/test_travel.py:92-103`：模拟里坦克没有目标，骑士、盗贼、法师放开后都闲着，测试照样通过。修：给坦克设目标，断言其余四人放开后出手；再补“治疗掉到 50% 以下放开后走 C2 / C3”的用例。
9. **缺少场景测试**（建议修，已确认）— `common/tests/test_travel.py`：没测主力换人、读不到、换地图 / 传送、`poll_s` 不是 1、hp 为 None、队员死亡、停下几秒后被打、主力接怪；`test_an_attack_order_is_stopped_once` 覆盖不到残留记忆。修：按 1–5 条各补一个用例。
10. **数据缺失时继续 hold**（小问题，已确认）— `common/travel.py:115`、`:127`、`:129`：被打的人 hp 为 None、攻击者只在 status 里（品级未知）、主力 map 为 None 时都不放开。修：这三种未知时不进 hold 或直接放开。
11. **被打的人自己没在走也 hold**（小问题，可能，需用户确认）— `common/travel.py:113-120`：agent 只让坦克走、骑士没开跟随时，站着的骑士被打也要挨到 50% 以下。修：被打的人离主力超过 30 码或 2 秒内没移动时放开。
12. **非 agent 的移动也算赶路**（小问题，可能）— `common/travel.py:106-107`：breath 的 “air” 方式游回呼吸点（约 4.7 码/秒）、飞行点和船落地后 4 秒内、跟随护送 NPC、追脱离的怪，都会让随后的战斗先 hold。修：主力 `flying` / `transport` 时不刷新 `moving_t`，其余靠第 1 条的“主力在打”排除。
13. **控制台日志**（小问题，已确认）— `common/travel.py:118-145`、`heal-guard-app/renderer/renderer.js:148`：精英、≥3 只或 `travel_max_attackers = 1` 时同一轮连出 hold 和 release；release / end 没有 `main`，按队员过滤看不到；“甩掉了”的 `held_s` 含 3 秒平静期。修：同一轮放开只写 release，release / end 带上 `main`。
14. **文档和代码不一致**（小问题，已确认）— `common/travel.py:1` 写 Stage 5（其他地方是 ④）；`decide/README.md:74-75` 没写恢复线、漏了“没有主力”；`common/README.md:72` 的“持续移动”实际是一条读数；`decide/trees/shared.py:404-409` 说 “no ... walk”。修：按代码改文档。

</details>

<details><summary>Details</summary>

### 主力走去接怪也被当成赶路（必须修，很可能）

`common/travel.py:106-120`：travelling 只看主力脱战时的速度，战斗开始那一轮只看上一轮是不是 travelling。用户细化 1 是“子 agent 的 move_to 算赶路，守护自己上前接怪不算”。除了上浮换气（见本节末），守护脱战时不会移动主力，这半边不会误判；但 agent 自己“走过去打”和“走过去赶路”分不开，而做任务时前者是常态：agent 把坦克 move_to 到任务怪旁边，或者直接给坦克下 `attack`（服务器带着坦克以跑速追过去），怪在坦克还在走时就仇恨了。

模拟（1 秒一轮）：r00–r03 以 7 码/秒走；r04 还在走时被怪打，进 hold（7.0 码/秒）；r05 起坦克站在怪旁边，速度 3.5、0、0、0，一直 hold；r09 才以 `Owentank stopped (4 s without walking)` 放开。接怪的头 5 轮里坦克不锁定、不嘲讽，骑士、盗贼、法师不打，治疗只放瞬发。如果 agent 下的是 `attack`，下一节的 `stop_attack` 会在 hold 第一轮把它取消（坦克每场都 attack，残留记忆几乎总是非空），坦克于是站着挨打直到放开。

修法建议：在 `travel.step` 里排除“主力自己在打”。主力自己的目标（`rec["members"][main]["target"]["id"]`，别人 look 里看到的）是 attackers 之一时记为 `fight`，不进 hold；被怪追着跑的主力没有理由把追它的怪选成目标，cmangos 也不会因为挨打替玩家换目标。

同类的非赶路移动还有几种（小问题，可能），都只是多 hold 几轮：护送任务里主力跟着 NPC 走；`decide/trees/breath.py` 的 “air” 方式水平游回最后能呼吸的点（游泳约 4.7 码/秒，超过 3；“up” 方式是垂直的，平面速度不受影响）；飞行点和船（阶段 ③ 排除了 `flying` / `transport`，阶段 ④ 没排除，落地或下船 4 秒内被打就会 hold）；怪脱离战斗回家时服务器带着近战追它。主力 `flying` / `transport` 时不刷新 `moving_t` 可以挡掉一部分。

### `stop_attack` 靠的是不会清掉的攻击记忆（建议修，已确认）

`decide/trees/shared.py:426-432` 的 `t_stop_attack` 在 `memory["attacking"]` 非空、且这次 hold 还没发过时发一次 `stop_attack`。`memory["attacking"]` 在 `shared.py:613` 随 attack 设置，只在 `stop_attack` 被受理时清掉（`:617`），战斗结束、目标死亡都不清（坦克在 `tank.py:353` 只结束锁定）。模拟：站着打完 A（坦克 attack A，A 死），脱战 5 轮后坦克记忆里仍是 `attacking: "A"`；接着赶路、被 B 打，hold 第一轮坦克发出 `stop_attack`（`Owentank/T_travel/stop_attack`）。

hold 开始的那一轮是这场战斗的第一轮，守护在这场里还没下过 attack，所以这条规则发出的停止几乎都针对上一场的死怪：每次 hold 三个近战各浪费一轮（骑士补 buff 被推迟一轮），控制台多三条关键事件。这时真正挂着的攻击命令只可能来自 agent，正好是不该停的那个。设计想处理的情况（上一场的怪脱离后服务器还带着近战追）不需要依赖这份残留记忆。

修法建议：在 `fight_clock` 报 `ended` 时清掉 `memory["attacking"]`；`t_stop_attack` 只停目标仍在 `c.mobs` 里、而且不在这次 attackers 里的攻击命令。

### hold 的起点不看当前速度：停下几秒后被打也算赶路（建议修，已确认）

`common/travel.py:106-108` 让主力停下后 3 秒内仍是 travelling，`:116` 进 hold 时只要求 `ts - moving_t <= 3`，不看这一轮的 `v`；2 秒窗口又让停下后第一轮的速度仍有 3.5 码/秒，`moving_t` 再被刷新一次。实测（主力最后一次移动在 r03）：

```
停下后第 1 秒开始的战斗 → hold 4 轮
停下后第 2 秒          → hold 3 轮
停下后第 3 秒          → hold 2 轮
停下后第 4 秒          → hold 1 轮
停下后第 5 秒及以后     → fight，正常打
```

放开总在停下后第 5 秒，原因写 `stopped`。用户说的是“在运动中就不发起攻击”：到了任务怪营地或 NPC 旁边，怪在 1–4 秒内围上来很常见，这时主力已经站着，全队却先不还手，近战还会发 stop_attack。日志自相矛盾：`Owentank attacked while travelling (0.0 yd/s)`，控制台显示“赶路中被怪打，全队不还手：主力 Owentank 每秒 0.0 码”。

修法建议：进 hold 时再要求这一轮 `v is not None and v >= TRAVEL_KEEP_YD_S`，否则记 `fight`。代价是 agent 两次 move_to 之间停顿超过约 1 秒时被打不会 hold；想保留对短暂停顿的容忍，可以改成要求“最近 1 秒内有过 ≥1.5 码/秒的读数”。

### 速度窗口写死 2.5 秒，轮询周期一变功能就悄悄关掉（建议修，已确认）

`common/travel.py:71-76` 只保留 2.5 秒内的读数，窗口里只剩当前一条时返回 None。采集 `poll_s` 的允许范围是 1–60（`collector/config.py:12`），现在配的是 1。实测以 7 码/秒跑 5 轮再被打：

```
poll_s 2.0 → travelling → hold
poll_s 2.6 → 速度一直是 None，从不 travelling，被打直接 fight
poll_s 3.0 → 同上
```

`poll_s` 为 1 时也有同样的边：主力读不到一轮，`speed()` 会清空 `seen`，恢复后的第一轮仍没有速度；hold 里主力连续 3 轮读不到位置，就会以 `stopped` 放开，而主力其实一直在走（1–2 轮读不到时模拟里 hold 保持）。周期变了也没有任何报错，用户只会觉得“不还手不灵了”。

修法建议：窗口按记录里的 `poll_s` 放宽，比如 `max(TRAVEL_WINDOW_S, 2 * poll_s) + 0.5`；`poll_s` 大到速度算不准时在 `common.jsonl` 里记一条“赶路不还手停用”。

### 队员死亡和读不到不会放开（建议修，已确认）

`common/travel.py:88-95` 只统计 `state == "alive"` 的人，`:127-128` 的低血检查也只看这些人。被打的人在一轮里从 ≥50% 掉到 0（暴击、两只怪同时打中），或者读不到了，他就从 `attacked` 里消失，hold 不放开。模拟：盗贼 55% 被打，下一轮死亡；r01、r02 继续 hold；r03 没有活人被打，记成 `end`、`how: "outran"`（控制台“甩掉了”）；怪转去打坦克，又开始一次新的 hold。主力死亡同理：主力换成骑士后，只要骑士还在动，hold 继续。1 秒一轮时从 50% 以上一轮打死的情况不多，但发生时正是最该停下来打的时候。

修法建议：hold 开始时记下活着的人，任何一个变成 dead / ghost / unreadable 就以 “X died” 放开，`end` 的 `how` 增加 `died`。

### 治疗的跟随被公共冷却卡住（建议修，已确认）

`decide/trees/healer.py:717-720`：`T_travel` 里的 `instant_heal` 用 `S.no_cast_in_gcd(t_heal)`，默认 `hold=True`，公共冷却内 `t_heal` 想施法时整轮 HOLD（`shared.py:745-754`），下面的 `follow_main` 轮不到。服务器跟随本来开着时没影响；没开着时就会出问题，比如上一场放开后治疗停了跟随，脱战那几轮先忙着 `heal_below_70`，紧接着又被怪追上。模拟：hold 开始时 `memory["follow"] = None`，坦克 60%、另外三人 70%，8 轮里治疗依次是盾、HOLD、恢复、HOLD、恢复、HOLD、恢复、HOLD，一次 follow 都没发。主力以 7 码/秒跑，8 秒就拉开 56 码，超出 40 码施法距离，治疗被一个人留在后面。

修法建议：改成 `S.no_cast_in_gcd(t_heal, hold=False)`，公共冷却内落到 `follow_main`；已经在跟随时 `b_follow` 返回 HOLD，不会多发。

### hold 没有时长上限，也不看被打的人自己动没动（可能，需要用户决定）

没有时长上限（建议修）：一只怪靠眩晕一直贴着主力，每次命中都会重置它的追击计时，hold 可以一直持续到目的地。这段时间治疗每 15 秒给主力补一次恢复、补一次盾，hold 越长花的蓝越多，到了目的地开打时那只怪还是满血。要确认实际影响，可以在跑几次任务后看 `common.jsonl` 里 `release` / `end` 行的 `held_s` 最大值，再决定要不要加 `travel_max_hold_s`（比如 20 秒，超时以 “held N s” 放开）。

被打的人自己没在走也会 hold（小问题）：判断只看主力的速度。骑士和盗贼脱战时不跟随（v1），agent 如果只让坦克走、没给他们开跟随，站着的骑士被怪打，只能站着挨到 50% 以下。这超出了用户细化的范围，建议先问用户；要做的话可以加一条：被打的人离主力超过 30 码或自己 2 秒内没移动，就放开。

### 数据缺失时偏向继续不还手（小问题，已确认）

被打的人 `hp_pct` 为 None 时不算低血（`common/travel.py:127`）；只出现在自己 status 里、没人看得见的攻击者（`collector/record.py` 里 `seen: false` 的那种）不在 `rec["mobs"]`，品级查不到，精英认不出来（`:129`）；主力 `map` 为 None（status 还没读到）时不算副本（`:115`）。三种情况都很少见，但都是在不知道的时候选了更危险的一边。修法建议：被打的人 hp 未知、攻击者品级未知、主力 map 未知时都不进 hold 或直接放开。

### 测试：需求覆盖和 `walk_in` 的 stand 参数（建议修，已确认）

`common/tests/test_travel.py` 逐条覆盖了用户的需求，`Party.round` 每轮断言五个守护文件里的 `travel` 完全一样，能防止五个守护各判各的。没覆盖的场景：主力换人（换成另一个人，不是 None）、主力读不到一两轮、换地图和传送、`poll_s` 不是 1、被打的人 hp 为 None、队员死亡、停下几秒后被打、主力去接怪。

`decide/tests/test_travel.py:92-103` 的 `test_the_tank_below_50_the_party_fights` 只断言坦克打了 A、没人走 `T_travel`。那个模拟里坦克没有目标，放开后骑士停在 `assist/idle`，盗贼停在 `C5_assist/no_target`，法师是 `C6_nothing`，测试名说的“全队开打”没有被验证。我在临时脚本里给坦克加上目标 A 补测了一次：放开后第 0 轮坦克 attack、法师先停跟随，第 1 轮法师输出，第 2 轮骑士、第 3 轮盗贼等完仇恨开打。逻辑接得上，只是测试没有锁住它。`test_an_attack_order_is_stopped_once` 用的是手工塞进去的 `attacking`，覆盖不到上面的残留记忆。

`walk_in` 加的 `stand=4`（`decide/tests/test_healer.py:109-118`），以及 `test_mage.py`、`test_spotlog.py` 各加的 4 轮站立：把 stand 改回 0，`test_healer` 和 `test_spotlog` 里有 16 个旧测试失败，都是被打后找安全点、走位日志一类。这些测试原来测的就是“开打时队伍站着或刚到”的走位规则，加站立后测的还是同一套规则，不算掩盖回归，只是 `FightStart.test_attacked_while_following_moves_at_once` 这类名字现在描述的是“到了以后被打”。新出现的路径（走着被打 → hold → 治疗被打到 50% 以下放开 → C2 / C3 接手）在 decide 层没有测试，这是放开时最危险的一步，建议补一个用例。

### 控制台与文档（小问题，已确认）

控制台：精英、≥3 只怪或 `travel_max_attackers = 1` 时，同一轮先写 hold 再写 release（`common/travel.py:118-145`），控制台连出“全队不还手”和“恢复开打”两行；同一轮放开时只写一条 release（`held_s: 0`）更清楚。release / end 行没有 `main`，`renderer.js:148` 里 `who` 是 null，关键事件按队员过滤时看不到这两类行，建议把 `main` 写进去。“甩掉了”那行的 `held_s` 包含最后 3 秒平静期（测试里被追 2 轮 + 平静 3 轮记为 5 秒）。

文档：`common/travel.py:1` 自称 “Stage 5”，`pipeline.py` 和 `common/README.md` 都是 ④；`decide/README.md:74` 没写治疗只给低于恢复线（主力 90%、自己 85%、队友 80%，`c4_order`）的人补恢复；`decide/README.md:75` 的放开原因漏了“没有主力”；`common/README.md:72` 说“持续移动”，代码里一条 ≥3 码/秒的读数（1 秒跑 6 码）就算；`decide/trees/shared.py:404-409` 的注释说 `T_travel` 里 “no ... walk”，而治疗和法师在跟随。

</details>

<details><summary>文件清单</summary>

- `common/travel.py`（新）：赶路不还手的状态机、主力速度窗口、放开条件、日志行
- `common/pipeline.py`：阶段 ④ 调用 `Travel.step`，输出加 `travel`，返回 `travel_changes`
- `common/runner.py`：把 `travel_changes` 写进 `logs/common.jsonl`
- `common/config.py`、`common/config.json`：`travel_hold_hp_pct`、`travel_max_attackers`、`travel_hold_in_instances`
- `decide/trees/shared.py`：`travel` / `travel_hold` / `travel_why` / `t_stop_attack` / `travel_group`
- `decide/trees/tank.py`、`rogue.py`：空的 `T_travel` 组；`paladin.py`：组里补 buff；`mage.py`：组里跟随；`healer.py`：新的 `t_heal`，组里瞬发治疗和跟随
- `heal-guard-app/renderer/renderer.js`、`styles.css`：关键事件“赶路不还手”、节点名、common 日志格式化
- `heal-guard-app/test/check.js`：hold / release / end 和守护动作的格式检查
- `common/tests/test_travel.py`（新）、`decide/tests/test_travel.py`（新）；`common/tests/test_common.py`：配置默认值
- `decide/tests/test_healer.py`（`walk_in` 加 `stand`）、`test_mage.py`、`test_spotlog.py`：开打前站 4 轮
- `common/README.md`、`decide/README.md`、`决策树/README.md`：新规则说明

完整改动：`git diff b06aa5a 06f4a99`

</details>

结论：需要修改。主力接怪被当成赶路（连带 `stop_attack` 取消 agent 的攻击）会在做任务最常见的场景里拖慢每一次接怪，必须先修；其余建议修的几条（起点不看速度、速度窗口、队员死亡、治疗跟随、放开测试）改动都很小，建议同一轮一起处理。
