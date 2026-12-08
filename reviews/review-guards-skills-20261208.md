# 队伍 buff、骑士应急治疗、暗言术收紧、Heal 读条与药水退避、坦克姿态门（guards-skills）

审查对象是 `guards-skills` 分支在 main `4d609a4` 之上的 5 个提交（171dd8e、3f420e6、e4b42fc、870b888、5165bc4），对照技能审计 `reviews/skills-audit-20261208.md` 的 H1/H2/H3/H6/H7、L1、M1、T1、B1 和用户规则逐条读代码。只读：没有改代码、没有提交、没有启停进程、没有调游戏工具。测试全过（`decide/tests` 499、`common/tests` 88、`collector/tests` 113、`node test\check.js` 49930）。探针脚本在 `C:\Users\Administrator\AppData\Local\Temp\guards_review_probe.py`：在内存里替换规则或函数，看新测试会不会失败，再用测试的 Sim 跑几个场景；不写工作树。

这批改动把审计里五项落进守护。治疗和法师脱战时补缺失的 buff，新代码 `shared.party_buff_*` 照骑士的生效核对来写。治疗的暗言术：痛只在蓝 ≥ 70%、怪血 ≥ 50%、没人低于 Renew 线时放。骑士在救治疗之后加了 `emergency_heal` 组，读条期间 HOLD。Heal 读条改成 2.5 秒；包里没有的药水 10 分钟起翻倍退避。坦克的 Thunder Clap / Mocking Blow 只在战斗姿态放，盗贼的 Backstab 在技能文件里关掉。用户规则（一棵优先树、一个施法带回退、脱战 5 码跟随、救治疗优先、坦克锁定和嘲讽时机）都还成立，例外见下。

Watch for：队友 buff 的生效核对要等"之后读到他的状态"才判断，这个人的状态一直不刷新时，Fortitude 每 10 秒重放一次，不翻倍（确认，模拟 2 分钟放了 13 次；真实日志里这种触发条件 3.7 天没出现过）；Heal 改 2.5 秒后，读条结束到下一个施法只剩约 0.5 秒，治疗挨打、读条被推后时下一个施法可能顶掉 Heal（可能，要看第一场实战）；骑士的 `moving()` 只要攻击命令挂在 5 码外的怪上就当它在走，站着也不读应急治疗（确认，模拟）。

**Verdict**: APPROVED with suggestions

## 高层视图

队伍 buff 是 `B_out_of_combat` 里的一条 Rule，治疗的排在 `heal_below_70` 和 `follow_main` 之间（`healer.py:767`），法师的排在 `follow_main` 前（`mage.py:856`）。一轮一个施法，其余缺的放进 fallback。公共冷却里这条返回 None（`hold=False`），所以跟随最多晚一轮；五个角色都开了第二个动作，瞬发 buff 之后要补的 follow 通常同一轮就发出去。喝水吃东西时不补、有蓝量下限、只补身上没有的，对得上用户的"只在脱战、蓝够、身上没有时补"。补 buff 不走路，30 码内就放，5 码跟随不受影响。漏洞在生效核对：要等之后读到那个人的状态才判断，状态一直不刷新时每 10 秒重放，不退避。

暗言术：痛照审计 H2 加了三个门槛（`healer.py:83`、`healer.py:693`），有人低于 Renew 线时不放，蓝留给治疗。

骑士的应急治疗排在 `rescue` 之后、`buffs` 之前。读条期间 `casting` 在组里和 `T_travel` 里各 HOLD 一次；`CAST_TIME["Owenlight"]` 让第二个动作不会接在 Holy Light 后面。上浮、大撤退、救治疗排在它前面，照样会打断读条，README 写明了这一点。站着才读，"站着"的判断有个漏洞：攻击命令挂在 5 码外的怪上就算在走，哪怕骑士没动。治疗被打时整棵树停在 `rescue/hold`，治疗自己濒危、Lay on Hands 在冷却、身上有 Forbearance 时，骑士不会给他读 Holy Light。这是"救治疗优先"排序的直接结果，要不要改得用户定。

Heal 2.5 秒和 Divine Fury 5/5 对得上。原来的 3.0 秒多等的那段时间碰巧也吸收了受击推后，现在每次只留约 0.5 秒。药水那边，`_ITEM_ABSENT`（`execute.py:67`）匹配服务器的真实回复 `you don't have that item in your bags`（`decide_Owenheal` 日志里 40 次 use_item，每次三瓶都是这句），排在冷却判断之后，按物品计数，用成功一次（`execute.py:341`）或重启才清零；三瓶都被标掉后 `c2_mana_potion` 返回 None，不再占轮。代价是买了药水后最长 1 小时才会再试，README 写了。

坦克姿态门的证据够用。1.12 的数据要求战斗姿态，cmangos 在服务器端检查姿态，MCP 对服务器端失败一向回 "OK queued"（Blessing 不带目标、Slice and Dice 都这样）。4.5 天的日志里没有一次姿态拒绝，快照里坦克身上是 Defensive Stance。30 分钟怒气探针只有 1 次 Mocking Blow 的样本，单看很弱，但结论不靠它。门放在 `castable` 和 `taunt_reach_any`，锁定、先平 A、嘲讽距离、`TAUNT_RETRY_S`、`FAR_LOCK`、`short_gcd` 都没动。Backstab 用技能文件关掉，换匕首后要手动改回并重启。

测试大多是真的：在内存里拿掉 buff 规则、生效核对、翻倍、`party_buff_learn`、姿态门、`moving()`、蓝量线、"包里没有"正则、Heal 2.5、SWP 的门槛和 `c4_order` 条件，对应测试都会失败。拿掉也没有测试失败的只有骑士 `T_travel` 里的 `casting`，只有节点名单测到了它。第 5 个提交是 `guards-tank-rogue` 上 ba3146f 的 cherry-pick，两者 patch-id 相同（`8e9e9e76…`），README 和五份角色文档前后一致；合并时只合 `guards-skills`，再删掉 `guards-tank-rogue`，main 里就不会有两份同样的提交。

<details open>
<summary>Issues (7)</summary>

可信度：确认 = 读代码能指到具体行（模拟 = 用测试的 Sim 跑出来了）；可能 = 依赖还没核实的服务器行为。

1. **[低｜确认｜模拟] 队友 buff 在状态不刷新时每 10 秒重放，不翻倍** — `shared.py:342`（`party_buff_todo` 只看 `wait`，不看 `pending`）、`shared.py:377`（每次施法把 `pending` 的时间盖新）、`shared.py:395-400`（读不到新状态就跳过）。场景：look 正常、status 不更新，治疗每 10 秒给同一个人放 155 蓝的 Fortitude，直到蓝低于 60%。改法：`party_buff_todo` 在 `pending` 里有这个键时跳过（`pending` 60 秒后自己丢掉），或者要求 `status_read_t(c, name)` 晚于上一次施法；加一个 `status_age_s` 不断增长的测试。
2. **[低｜可能] Heal 2.5 秒后只留约 0.5 秒，受击推后会让下一个施法顶掉 Heal** — `healer.py:95`、`decide/skills/Owenheal.json:9`、`healer.py:771`（`C0_casting`）。场景：C2 濒危救治时治疗挨打读 Heal，推后吃掉 0.5 秒，下一轮的施法打断 Heal，或被服务器默默拒掉而守护照样记公共冷却和 Renew 时间。改法：先照审计 H3 看第一场实战；要补就在 `prepare` 里，读条期间每轮被打就把 `busy_until` 往后推 0.5 秒，最多 1 秒。
3. **[低｜确认｜模拟] 骑士 `moving()` 把"攻击命令挂在 5 码外的怪上"一律算在走** — `paladin.py:387-388`。场景：服务器的追击停了，`assist` 在 `idle` / `wait_threat`，骑士站着不动，有人濒危、治疗死了，8 轮都不读 Holy Light。改法：攻击这一半只在上次 attack 之后 `ATTACK_RESEND_S` 内算在走，之后只看位置（`still_since`）。
4. **[低｜确认] 骑士 `T_travel/casting` 没有行为测试** — `paladin.py:517`；只有 `test_paladin.py:573` 的节点名单。场景：Holy Light 受理 1.5 秒后开始赶路不还手，`T_travel/buffs` 放祝福顶掉读条，删掉这条规则时 64 个骑士测试全过（节点名单除外）。改法：加一个测试，读条受理后下一轮 `info["travel"] = {"hold": True}`，断言停在 `Owenlight/T_travel/casting`。
5. **[待用户定｜确认] 治疗被打时骑士不会给治疗读 Holy Light** — `paladin.py:522-527`（`rescue` 最后是 `hold`）。场景：治疗被打到 15% 以下、Lay on Hands 在 60 分钟冷却、身上有 Forbearance，骑士只能 HoJ、攻击、HOLD；其他濒危的人同时也等着。改法：请用户决定要不要在 `save_healer` 之后加"治疗顾不上自己时给他读 Holy Light"。
6. **[很低｜确认] 视线 / 距离被拒的队友只跳过 10 秒，不翻倍** — `shared.py:301`、`shared.py:380-383`。场景：30 码内一直看不到的人（另一层楼），脱战时每 10 秒白占一轮，那一轮的跟随重发晚一轮（不扣蓝）。改法：可选，像生效核对一样连续被拒就翻倍。
7. **[流程] 合并后删掉 `guards-tank-rogue`** — 它上面的 ba3146f 和本分支的 5165bc4 是同一个补丁。改法：只合 `guards-skills`，然后删分支。

</details>

<details>
<summary>Details</summary>

## 队友 buff 的生效核对：状态不刷新时每 10 秒重放

`party_buff_learn`（`shared.py:369-383`）在服务器受理后记下 `party_buff_pending[成员|技能] = t`，并把 `party_buff_wait` 设到 `t + 10`。`party_buff_verify`（`shared.py:386-415`）只在读到那个人的状态晚于 `t + 0.2` 时判断上没上身，没读到新状态就跳过（60 秒后才丢掉）。`party_buff_todo`（`shared.py:321-345`，判断在 342 行）只看 `wait`，不看 `pending`。10 秒一过，`wait` 被清掉，`party_buff_todo` 用的还是施法前那次状态里的光环（`member_auras` 只要求 `ok` 和 `auras` 是列表，不看 `status_age_s`），于是再放一次。`party_buff_learn` 又把 `pending` 的时间盖成新的施法时间，60 秒的丢弃永远到不了。

```
cast t0  -> pending=t0, wait=t0+10
status of him never newer than t0  -> verify: skip (no miss, no doubling)
t0+10: wait expired, auras still the old list -> cast again -> pending=t0+10 ...
```

探针（`guards_review_probe.py stale`，测试的 Sim，Owentank 第一次施法后 `status_age_s` 一直增长）：状态正常时 Fortitude 在 0、11、32、73 秒放（10、20、40 秒的退避）；状态不刷新时在 0、10、20 … 120 秒放，2 分钟 13 次，每次 155 蓝，直到治疗掉到 60% 的蓝量线以下，回蓝后接着放。自身 buff 没有这个洞：`self_buff_todo`（`shared.py:271`）在 `self_buff_pending` 时不放，15 秒没读到新状态才放弃核对。骑士的 `verify_buffs` 是同一个写法，属于原有代码，不在这次范围内。

触发条件是 look 正常、status 不更新。collector 在 status 失败时保留上一次好的 status（`collector/runner.py:322-335`）。`logs\collector.jsonl` 和两份存档（约 5352 分钟）的每分钟汇总里，`status_failed` 大于等于 10 的 18 分钟，`look_failed` 都至少有一半；look 失败时 `ok` 为 False，`member_auras` 返回 None，不会放。所以到现在没有实际触发过，但代码路径确认存在，用户也点名要查"一个目标的状态从不重读"。改法见 Issues 1。

另外两种重复有上限。视线或距离被拒的人跳过 10 秒（`PARTY_BUFF_SKIP_S`），不翻倍，见 Issues 6。光环名和技能名不一致时，退避会把重放压到每 60 秒（队友）或 240 秒（自身）一次；1.12 里这四个 buff 的光环名就是技能名，快照里的 Devotion Aura、Defensive Stance、Drink 也是这样。

## 骑士应急治疗：放在哪，什么会打断它

```
Owenlight
  A_breath / R_retreat               (above: may break a running bar)
  T_travel: stop_attack > casting(HOLD) > buffs > hold
  drop_controlled / stop_chase       (stop_attack only: no move)
  rescue: save_healer > HoJ > attack > hold     (a mob on Owenheal: the round ends here)
  emergency_heal (casting or flags.emergency): casting(HOLD) > heal (GCD: HOLD)
  buffs
  assist
```

拿掉 `emergency_heal/casting`，`test_holds_while_the_cast_bar_runs_then_goes_on` 会失败；拿掉 `T_travel/casting` 的条件，64 个骑士测试全过，只有 `test_tree_order`（`test_paladin.py:573`）的节点名单会在整条规则被删掉时失败。场景：Holy Light 受理 1.5 秒后公共冷却结束，这时模块 2 开始赶路不还手，`T_travel/buffs` 放一个祝福，顶掉还剩 1 秒的读条。

`moving()`（`paladin.py:382-388`）有两半：0.5 秒内挪了 1 码以上（`still_since`，在 `prepare` 里每轮取样），或者攻击命令挂在 5 码外的怪上。第二半不管骑士有没有真的在走。服务器的追击停了（够不着、怪站在高处）而 `assist` 是 `idle` 或 `wait_threat` 时，没有规则会重发或撤掉这个攻击，`r_heal` 每轮返回 None，骑士原地站着不读条。探针（`guards_review_probe.py chase`）：治疗死了，Owenblade 15%，骑士的攻击命令挂在 8 码外一只不动的怪上，骑士自己不动，8 轮全是 `Owenlight/assist/idle`，没有治疗。实战频率不清楚：`assist` 有目标时 `a_attack` 每 4 秒重发 attack，骑士会真的走起来。

治疗被打时 `rescue` 组总会做决定（最后一条是 `hold`，`paladin.py:526`），应急治疗轮不到。治疗自己濒危、Lay on Hands 在 60 分钟冷却里、身上有 Forbearance 不能上 Blessing of Protection 时，骑士只能 Hammer of Justice、攻击、HOLD，不会给治疗读 Holy Light，蓝 < 15% 的治疗也一样，同一时刻其他濒危的人也等着。README 和角色文档都写了"救治疗 > 应急治疗"（v2 的顺序），所以不算缺陷，但这是新行为和旧规则之间最大的空档。

骑士自己的蓝不看：Holy Light 因蓝不够被拒时执行器标 3 秒再试，每 3 秒白占一轮，角色文档写了这一点。

## Heal 2.5 秒：结束后只剩约 0.5 秒

1.12 的 Heal 基础读条 3.0 秒，Divine Fury 5/5 减 0.5 秒，所以 2.5 秒是对的（`healer.py:95`、`decide/skills/Owenheal.json:9`）。`busy_until = t + 2.5`，`t` 是执行器拿到 "OK queued" 之后的时间，比服务器开读晚约 0.1 秒。轮次大约 1 秒一次，Heal 后第二轮（约 2.0 秒）还在 `C0_casting`，第三轮（约 3.0 秒）就放行，离读条结束约 0.5 秒。原来 3.0 秒时，下一个动作多在 Heal 后 3.0 秒或 4.0 秒（审计 H3：139 次 / 163 次），留出 0.5–1.5 秒。

受击会推后读条（pushback），守护不记它，一次推后就可能吃掉这 0.5 秒。这时下一个施法要么打断 Heal，要么被服务器默默拒掉，MCP 照样回 "OK queued"，守护照样记公共冷却和那个目标的 Renew 时间（15 秒内不再给他 Renew）。会在 Heal 读条时挨打的，主要是 C2（濒危救治排在 C3 安全站位之前）和找不到安全点的情况。审计给 H3 的验证方法是看第一场实战，这里同意先上线再看。

## 坦克姿态门和 Backstab：证据够不够、改得是不是最小

Thunder Clap（8198）、Mocking Blow（694）在 1.12 只能在战斗姿态放；服务器天赋表是 1.12 的（Tactical Mastery 在武器系），cmangos 在服务器端按姿态检查施法。MCP 只报它自己预检得出的失败（射程、视线、冷却、能量、目标无效），服务器端的失败一律回 "OK queued"：Blessing of Might 不带目标、Slice and Dice 不带目标都是受理了却没生效。`decide_Owentank` 的三份日志里没有一条错误提到 stance。快照里坦克身上是 Defensive Stance，守护从不切姿态。这几条加起来足够；30 分钟探针里 1 次 Mocking Blow、2 次 Backstab 的怒气 / 能量样本只是印证。判断错了代价也小：服务器要是不查姿态，损失的是 Thunder Clap 的群体仇恨和每 2 分钟一次的 Mocking Blow 后备（冷却 120 秒），删掉 `STANCE_OF` 两项就恢复。想再确认，下一场多怪战斗后用只读的 `events` 看战斗记录里有没有 Thunder Clap 的伤害。

门只加在 `castable`（`tank.py:212`）和 `taunt_reach_any`（`tank.py:475-478`），由 `stance_ok`（`tank.py:220`）判断：光环里有 Battle Stance 才放，读不到光环就不放。`taunt()` 的条件和时机没动：先平 A、`TAUNT_AFTER_ATTACK_S`、射程减 0.5 码、`TAUNT_RETRY_S`。行为上只变了一处：Taunt 冷却时原来会放一个不生效的 Mocking Blow 并记下 `taunt_t`，现在不放，这一轮给 attack / 仇恨技能，Taunt 冷却好了下一轮就能放。这正是"放不出来"的那部分，没碰用户的嘲讽规则。`STANCE_OF`（`tank.py:130`）只列了只能战斗姿态放的两个技能；Taunt、Revenge 只能在防御姿态放，没列进去。守护从不切姿态，现在没有影响；以后加切姿态，或者模型手动 Charge 后把坦克留在战斗姿态，这张表要补全。

Backstab 用 `decide/skills/Owenblade.json:8` 的 `"enabled": false` 关掉，执行器的 `allowed` 不含它，`c.ready` 为假，树里不再列它，连击点计数也不会被不生效的 Backstab 多加。装备读到主手是锤（Skeletal Club），1.12 的 Backstab 要主手匕首，这个证据是决定性的。技能文件只在守护启动时读，换匕首后要手动改回 true 并重启，`skills_sync` 不会替你改，文件里的 note 写了。

## 测试：拿掉功能后哪些会失败

`guards_review_probe.py mutations` / `tree` 在内存里替换函数或规则对象（树在导入时就拿到了函数对象，所以要改 Rule 本身），再跑对应测试。拿掉治疗或法师的 `buffs` 规则，16 个里 11 个、9 个里 6 个失败；`party_buff_verify` 改成空函数，3 个失败；去掉翻倍（上限 10 秒），1 个失败；`party_buff_learn` 改成空函数，4 个失败；`buffs` 在公共冷却里改成 HOLD，`test_in_the_global_cooldown_the_follow_goes_on` 失败；姿态门恒为真，6 个失败；`moving()` 恒为假，2 个失败；治疗的蓝量线改成 0，1 个失败；"包里没有"正则不匹配，2 个失败；Heal 改回 3.0，1 个失败；SWP 改回旧数，3 个失败；去掉 `c4_order` 条件，1 个失败。没测到的是骑士 `T_travel/casting` 的行为和队友状态不刷新的情况。负面测试（打架中、喝水、蓝不够时不放）在功能删掉时也会通过，但每项都有配对的正面测试。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py`：新增 `self_buff_todo`、`party_buff_todo / buff_action / party_buff_learn / party_buff_verify`、`member_auras / has_aura / member_name`；`people / dangers` 从 healer 挪来（未改）。
- `decide/trees/healer.py`：`B_out_of_combat/buffs`（Fortitude、Inner Fire）、prepare / learn 里的核对；SWP 三个门槛；Heal 2.5 秒；`people / dangers` 改成引用 shared。
- `decide/trees/mage.py`：`B_out_of_combat/buffs`（Frost Armor、Arcane Intellect）、prepare / learn 里的核对。
- `decide/trees/paladin.py`：`emergency_heal` 组、`cast_time`、`healer_cannot_help / emergency_target / moving / r_heal`、`T_travel/casting`、prepare 里的 `still_since`。
- `decide/trees/__init__.py`：`CAST_TIME["Owenlight"]`。
- `decide/trees/tank.py`：`STANCE_OF`、`stance_ok`，进 `castable` 和 `taunt_reach_any`；文档。
- `decide/trees/rogue.py`：只改文档。
- `decide/execute.py`：`ITEM_ABSENT_S / ITEM_ABSENT_MAX_S`、`_ITEM_ABSENT`、`item_absent` 计数。
- `decide/skills/Owenheal.json`（Heal 2.5）、`Owenlight.json`（Holy Light 注释、Flash of Light）、`Owenblade.json`（Backstab 关）。
- `heal-guard-app/renderer/renderer.js`：NODE `emergency_heal` / `heal`、危险节点、WHY `absent`、rotation 行带 target；`test/check.js`：对应用例。
- 测试：`test_healer.py`（PartyBuffs、HealCastTime、ShadowWordPainTightened、ManaPotion）、`test_mage.py`（Buffs）、`test_paladin.py`（EmergencyHeal）、`test_tank.py`（Stance）、`test_rogue.py`（BackstabOff）、`test_decide.py`（ItemNotInTheBags）。
- 文档：`decide/README.md`、`决策树/` 下五个角色文档。

完整改动：`git diff 4d609a4..5165bc4`（在 `C:\Users\Administrator\Desktop\wow-guards-skills`）。

</details>

**Verdict**: APPROVED with suggestions
