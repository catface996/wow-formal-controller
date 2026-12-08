# 骑士救治疗时给 Owenheal 读 Holy Light（5e7b548）

审查对象是 `guards-rescue-heal` 分支的一个提交 5e7b548（父提交 44cfcdb 即 main），对照 Supervisor 替用户定的那句话和用户规则读代码。只读：没改代码、没提交、没启停进程、没调游戏工具。测试全过（`decide/tests` 514，`node test\check.js` 50724）。探针在 `C:\Users\ADMINI~1\AppData\Local\Temp\2\rescue-mut`（decide / common / collector 的副本，工作树没动）：`mutate.py` 每次拿掉新代码的一部分，跑 `test_paladin` 和 `test_travel`；`probe.py`、`probe_p1_base.py`、`probe_bar.py`、`probe_verify.py` 用测试的 Sim 跑场景。

这个提交在 `rescue` 组里加了两条规则。`heal_healer` 排在 `attack` 之后、`hold` 之前：Owenheal 低于 50%，Lay on Hands 在冷却或他身上有 Forbearance，他在 40 码内、8 秒内视线失败不到 2 次，骑士站着、没有没被控住的怪在近战打它、蓝付得起，就放 Flash of Light（学会后）或 Holy Light，目标是他的 id。`casting` 排在 `save_healer` 之后，读条期间挡住 Hammer of Justice 和 attack。一轮一个动作、施法带回退、第二个动作不接在读条后面、新节点有 NODE 和 check.js，这些规则都还成立；"救治疗最高优先"有一个例外，见下。

Watch for：`rescue/casting` 只看 `busy_until`，不分读条是给谁的；应急治疗正在给别人读 Holy Light 时开始救治疗，Hammer of Justice 晚一轮、attack 晚两轮，README 2a 还写着救治疗"照常会打断读条"（确认，模拟）。守护重启后，Lay on Hands 其实在冷却也被当成可用；只有在 15% 以下被服务器拒掉后的 15 秒里才算冷却，15-50% 这一段只能靠 Forbearance 触发（确认，模拟）。拿掉距离判断、默认冷却、自己的眩晕标记这三处，没有测试失败，和提交说明"each fails when its part is taken out"不符（确认）。

**Verdict**: NEEDS_CHANGES

## 高层视图

`heal_healer` 只在前面三条都不出手时才轮到：攻击命令已经挂在这只怪上，骑士在它近战里，Hammer of Justice 在冷却或怪已被眩晕。

`casting` 挡的是骑士自己的任何一个 Holy Light / Flash of Light 读条。对救治疗自己读的那一发，代价很小。问题出在应急治疗的读条上：它也写 `busy_until`，于是救治疗不再打断给坦克或盗贼的读条。这和 README 2a、和用户"救治疗最高优先"的规则都对不上，也不是提交说明里"its own heal bar"的意思。

Lay on Hands 是否在冷却有三个来源。真实技能书里它的 `cooldown_ms` 是 3600000，执行器受理后自己就把它标成 1 小时不可用，所以 `loh_t` 只在技能书没有 `cooldown_ms` 时才起作用，而这条路径没有测试。两者都只在进程内存里，重启全丢；之后服务器拒一次只标 15 秒。

"站得住"用的是 `moving()` 加 `melee_on_me()`。漏的情况是：治疗挨打会走去安全点，怪跟着他，骑士的自动攻击又跟着怪。骑士在静止的那一轮开读，下一秒就被追击打断。

测试大多是真的：拿掉蓝量、移动、近战、Forbearance、`c.ready`、`casting` 规则、公共冷却包装，各有测试失败。漏掉的是距离、默认冷却、自己的眩晕标记三处；"读条挡住眩晕"那条测试只在公共冷却还没过的那一轮断言节点名，而那一轮本来就不会放 Hammer of Justice。

<details>
<summary>Issues (5)</summary>

可信度：确认 = 读代码能指到具体行（模拟 = 用测试的 Sim 跑出来了）；很可能 = 从代码和服务器的已知行为推出来，Sim 没法跑。

1. **[中｜确认｜模拟] 救治疗被应急治疗的读条挡住** — `paladin.py:587`（`rescue/casting` 只看 `busy_until`）、`shared.py:834`（任何受理的 Holy Light / Flash of Light 都写它）。场景：Owenheal 蓝 10%，应急 Holy Light 给 Owenblade，下一轮怪开始打 Owenheal、Hammer of Justice 可用：t+1、t+2 都 HOLD，t+3 才放 Hammer of Justice（44cfcdb 是 t+1 attack、t+2 Hammer of Justice）；`decide/README.md:256` 还写着救治疗会打断读条。改法：`learn` 里记下读条目标，`rescue` 组的 `casting` 只在目标是 Owenheal 时 HOLD，加一个测试；或者请 Supervisor 确认保留现在的行为，改 README 2a 和角色文档 6.1a / 6a.1。
2. **[低｜确认｜模拟] 重启后 Lay on Hands 的冷却没人知道** — `paladin.py:359-366`、`paladin.py:262-263`、`execute.py:312`、`execute.py:300`。场景：一小时内放过 Lay on Hands 后重启守护，Owenheal 在 15-50%、没有 Forbearance 时不读 Holy Light；15% 以下被拒一次只开 15 秒（2.6 秒内刚有施法被受理时只开 0.5 秒）。改法：Lay on Hands 被拒为 cooldown 时也写 `loh_t = t`（宁可算在冷却，`healer_saves` 不看它），或者把 `loh_t` 写进文件。
3. **[低｜很可能] 追击打断给治疗的读条** — `paladin.py:395`、`paladin.py:442-451`、`healer.py:496`。场景：骑士在近战里静止一轮后开读，Owenheal 走去安全点（仍被打 6 秒就重选），怪跟着走，自动攻击带着骑士追，读条断，`casting` 白挡到 `busy_until`。改法：再要求救援目标那只怪（`memory["flee"]["track"]`）和 Owenheal 上一轮到这一轮都没动 `FOLLOW_STILL_YD`。
4. **[低｜确认] 三处新代码没有测试，读条测试断言的时机不对** — `paladin.py:393`（40 码）、`paladin.py:365`（`LOH_COOLDOWN_DEFAULT_S`）、`paladin.py:372-373`（自己的眩晕标记）；`test_paladin.py:698` 只在公共冷却内的 t+1 s 断言。改法：加 41 码、没有 `cooldown_ms` 的技能书、骑士自己的 Hammer of Justice 标记三个用例；读条测试改成断言 t+2 s 没发 Hammer of Justice；第 1、2 条的场景也写成测试。
5. **[很低｜确认] 学会 Flash of Light 后一轮视线失败记两次** — `shared.py:836-837`、`paladin.py:393`。场景：Flash of Light 和回退的 Holy Light 同一轮都因视线被拒，一轮就到"8 秒 2 次"的门槛，给治疗加血停 8 秒。e4b42fc 的应急治疗就有这个问题；现在还没学 Flash of Light。改法：`learn_common` 同一轮同一目标只记一次。

</details>

<details>
<summary>Details</summary>

### `rescue/casting` 也替应急治疗的读条挡住救援

`casting()`（`paladin.py:409-411`）只比较 `memory["busy_until"]`。这个值由 `shared.learn_common` 在任何一次受理的 Holy Light / Flash of Light 之后写入（`shared.py:834`），不管这一发是 `heal_healer` 给 Owenheal 的，还是 `emergency_heal` 给别人的。规则放进 `rescue` 组（`paladin.py:587`）之后，应急治疗读条期间开始的救援，除了保命技能什么都不做。用 Sim 跑的场景（`probe.py` P1 和 `probe_p1_base.py`）：

```
Owenheal 蓝 10%（顾不上），Owenblade 15% -> emergency_heal: Holy Light on 2139（t）
之后怪 W 开始打 Owenheal，离骑士 3.2 码，Hammer of Justice 可用

            44cfcdb（没有 rescue/casting）   5e7b548
t+1 s       rescue/attack                   rescue/casting（HOLD）
t+2 s       rescue/hammer_of_justice        rescue/casting（HOLD）
t+3 s       rescue/hold                     rescue/hammer_of_justice
```

Hammer of Justice 晚一轮，攻击命令晚两轮。怪在 5 码外时，原来那一发 attack 的走动会立刻打断给 Owenblade 的读条，现在骑士站着等读完。README 第 2a 条（`decide/README.md:256`）还写着"救治疗、大撤退、上浮在它前面，照常会打断读条"，角色文档 6.1a（`决策树/Owenlight-圣骑士-决策树.md:89`）写的是"自己的 Holy Light / Flash of Light 读条"，都没说应急治疗的读条也会挡住救援。

救治疗自己那一发挡得便宜，原因不明显：读条开始时 Hammer of Justice 本来就不可用（否则 `hammer_of_justice` 会先出手）；读条前 1.5 秒是公共冷却，`hammer_of_justice` 和 `save_healer` 本来就被 `not gcd(c)` 挡着；`casting` 只多挡最后约 1 秒。被拒的 Holy Light 不写 `busy_until`（`learn_common` 只在受理时写），被打断的最多挡到 `cast_s` 结束。

改法：读条时记下目标，`rescue` 组里的 `casting` 只在读条目标是 Owenheal 时 HOLD；`emergency_heal` 组和 `T_travel` 里的 `casting` 不变。

```python
# learn()，learn_common 之后
if ok and cast_time(c, entry) > 0:
    m["bar_on"] = str(tid)
# TREE，rescue 组
Rule("casting", lambda c: casting(c) and c.memory.get("bar_on") == member_id(c, HEALER), lambda c: HOLD),
```

再加一个测试：应急 Holy Light 给 Owenblade，下一轮怪开始打 Owenheal、Hammer of Justice 可用，t+2 s 那一轮是 `rescue/hammer_of_justice`。如果 Supervisor 想保留现在的行为，就改 README 2a 和角色文档 6.1a / 6a.1，写明救治疗的 Hammer of Justice 和 attack 会等应急治疗读完。

### Lay on Hands 冷却：`loh_t`、执行器的标记和重启

`loh_cooling()`（`paladin.py:359-366`）认三种情况：没学会，被拒后标为不可用（这两种都走 `c.ready`），或者 `loh_t` 距今不到技能书的冷却。真实技能书（`decide/tests/spellbooks.py:24`，2026-12-04 从游戏里读的）给 Lay on Hands 的 `cooldown_ms` 是 3600000。执行器受理时把冷却超过 1.5 秒的技能直接标成不可用（`execute.py:289-290`），所以受理后的一小时里 `not c.ready(LOH)` 已经是真。`loh_t`（`paladin.py:262-263`）和它重复，只在技能书没有 `cooldown_ms` 时有用：那时执行器不标，冷却被拒还会被当成公共冷却，只挡 0.5 秒（`execute.py:300`），全靠 `loh_t` 和 `LOH_COOLDOWN_DEFAULT_S`。这条路径没有测试。`test_an_accepted_lay_on_hands_starts_its_cooldown` 拿掉 `loh_t` 那行会失败，只是因为它直接读 `memory["loh_t"]`；之后那发 Holy Light 照样会来，靠的是执行器的标记（`probe_verify.py`：没有 `loh_t`，Lay on Hands 还标着 3596 秒）。

两份记录都只在进程内存里。合并后要重启守护才生效，重启后，一小时内放过的 Lay on Hands 没人知道。Owenheal 在 15-50% 时，`heal_healer` 只在他身上有 Forbearance 时才放。掉到 15% 以下时，`save_healer` 照样先试 Lay on Hands（`healer_saves` 用的是 `top()`，`paladin.py:319`），服务器回 "not ready"；执行器没记过这次施法的时间，只标 `min(15, max(2, 3600 / 2))` = 15 秒（`execute.py:312`）。如果 2.6 秒内刚有别的施法被受理，这次拒绝还会被当成公共冷却，只标 0.5 秒（`execute.py:300`）。`probe_verify.py` 跑出来的：10% 时 Lay on Hands 被拒、Blessing of Protection 作回退放出；回到 40% 后，前 16 秒每 3 秒一发 Holy Light，第 17 秒起每轮都是 `rescue/hold`，`loh_t` 一直没写。游戏里那发 Blessing of Protection 带来的 Forbearance 还能再撑 60 秒，过了这 60 秒，15-50% 这一段又没有治疗了。

改法：在 `learn` 里，Lay on Hands 的 `tried` 条目 `why == "cooldown"` 时也写 `m["loh_t"] = t`，宁可算成在冷却。往这边错是安全的：`healer_saves` 不看 `loh_t`，Lay on Hands 真的好了时，15% 以下照样先试它，受理后 `loh_t` 自然更新；代价只是 Lay on Hands 其实可用时多读几发 Holy Light。要更准，就把 `loh_t` 写进文件（像 `data/marks` 那样），重启后读回来。

### 站得住、够得着：追击和视线计数

`heal_healer` 用 `moving()`（`paladin.py:442-451`）判断骑士在不在动：上一轮到这一轮的位置变化，或者攻击命令挂在 5 码外的怪上、发出不到 4 秒。它不看骑士正在打的那只怪会不会动。救治疗的场景里，Owenheal 被打时 C3 会走去安全点，仍被打 6 秒后重选一个（`healer.py:496`，`SAFE_REPICK_S`）。怪跟着他走，骑士开着的自动攻击又让服务器带着它追。骑士在静止的那一轮开读 2.5 秒的 Holy Light，Owenheal 一起步，追击就把读条打断。经典版被打断的读条不扣蓝，损失是时间：`casting` 一直挡到 `busy_until`，这期间 Hammer of Justice 在冷却，attack 的重发会晚。这是从代码推出来的（很可能），Sim 不模拟服务器追击。

改法：`r_heal_healer` 再要求救援目标那只怪和 Owenheal 上一轮到这一轮都没动 `FOLLOW_STILL_YD`。怪每一轮的位置已经在 `memory["flee"]["track"]` 里（`shared.fleeing` 每轮都在 `prepare` 里跑）；Owenheal 的位置可以在 `prepare` 里记一份上一轮的。

视线：`heal_healer` 沿用应急治疗"8 秒内视线失败 2 次就不放"的门槛（`paladin.py:393`）。`learn_common` 按 `tried` 里的每一条记一次失败（`shared.py:836-837`）。学会 Flash of Light 之后，它和作回退的 Holy Light 同一轮都因视线被拒，就记两次，一轮就到门槛，给治疗加血停 8 秒。这是 e4b42fc 应急治疗留下的，Flash of Light 现在还没学；要改就在 `learn_common` 里同一轮同一目标只记一次。

### 测试：拿掉后没有失败的部分

`mutate.py` 每次改 `paladin.py` 一处，跑 `test_paladin` 和 `test_travel`。拿掉蓝量判断、`moving()`、`melee_on_me()`、Forbearance 分支、`c.ready(LOH)`、`loh_t` 比较、`loh_t` 写入、`rescue/casting` 规则、`no_cast_in_gcd` 包装，都有测试失败。没有测试失败的三处：

`r_heal_healer` 的 40 码判断（`paladin.py:393` 前半句）。`test_out_of_range_or_sight_no_heal`（`test_paladin.py:686`）名字里有距离，只测了视线。

`LOH_COOLDOWN_DEFAULT_S`（`paladin.py:365`，把 `or LOH_COOLDOWN_DEFAULT_S` 换成 `or 0.0`）。所有用例都用真实技能书，Lay on Hands 带 `cooldown_ms` 3600000，`test_lay_on_hands_cooling` 里"3601 秒后结束"的 3600 来自技能书，不是这个常量。

`melee_on_me` 里骑士自己的眩晕标记（`paladin.py:372-373` 的后半句）。`test_not_while_a_mob_hits_it_in_melee_unless_stunned` 只写了 Owenblade 的标记文件。

`test_its_bar_holds_the_stun_but_not_the_saves`（`test_paladin.py:698`）在 Holy Light 之后的 t+1 s 断言 `rescue/casting`。那一轮还在 1.5 秒公共冷却里，没有这条规则时也不会放 Hammer of Justice，只是节点名变成 `rescue/heal_healer`（`probe_bar.py`）。规则真正起作用的是 t+2 s：公共冷却过了、读条还没完、Hammer of Justice 可用；没有这条规则时那一轮会放 Hammer of Justice，测试没断言这一轮。

改法：加一个 Owenheal 在 41 码外的用例；一本 Lay on Hands 没有 `cooldown_ms` 的技能书，受理后 3599 秒仍在冷却、3601 秒结束；一个打骑士的怪带着骑士自己 `memory["marks"]["stun"]` 的用例；读条测试的断言挪到 t+2 s，断言没有发 Hammer of Justice。上面两节的场景（应急治疗读条中开始救援、重启后 Lay on Hands 被拒 15 秒之后）也没有测试。

</details>

<details>
<summary>File map</summary>

`decide/trees/paladin.py`：`RESCUE_HEAL_HP`、`LOH_COOLDOWN_DEFAULT_S`，`learn` 记 `loh_t`，新增 `loh_cooling`、`melee_on_me`、`r_heal_healer`，`rescue` 组加 `casting` 和 `heal_healer`，模块说明。`decide/tests/test_paladin.py`：新类 `RescueHeal`（12 个用例）。`heal-guard-app/renderer/renderer.js`：`NODE.heal_healer`"给治疗加血"，`DANGER_NODES` 加 `heal_healer`。`heal-guard-app/test/check.js`：两条检查（节点名和危险键、`rescue/casting` 的"施法中"）。`decide/README.md`：第 2 条救治疗的顺序。`决策树/Owenlight-圣骑士-决策树.md`：流程图和表格 6.1a、6.4、6.5。

完整改动：`git show 5e7b548`。

</details>

**Verdict**: NEEDS_CHANGES
