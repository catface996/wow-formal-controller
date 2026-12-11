# Batch 1：攻击类决策至少两个技能（执行器失败分类 A1–A4、盗贼打断链、坦克嘲讽链、技能文件）

范围 4ddba5c..07db346（分支 skill-fallback，7 个提交：0a67ae2 技能文件、191aae1 执行器、933d68c 盗贼、fb0bca4 坦克、b63b110 文档、283ef42 变异测试、07db346 A2 视线计数）。用户规则（Supervisor msg_cd025e1c1652）："攻击敌方的决策至少两个技能，第一个失败就放第二个"；Supervisor 对 batch 1 的决定见 msg_01d4ec619ba4，审查中途的更新见 msg_d716e54a6961。

执行器按服务器回复多分了三类：正在施法（busy：链停、不锁技能、按 left_ms 整轮等，最多 2 秒）、法术系被锁（school：这个技能按回复的毫秒数锁）、服务器忙（server_busy：不锁，试下一个）；视线或目标无效之后，链上对同一目标的其余技能不再发。盗贼打断改成一个施法 Kick → Kidney Shot（这只怪身上有连击点）→ Gouge（怪面朝盗贼），连击点在建点技能事后失败时退回，被拒"needs combo points"时清零。坦克嘲讽改成 Taunt → Sunder Armor（≥ 15 怒）→ Heroic Strike。技能文件补了训练后缺的等级行，新学会的技能以 enabled false 列入，只有 Kidney Shot 启用。

Watch for：use_item 遇到"正在施法"或"服务器忙"仍把物品锁 5 分钟（low，confirmed，旧路径，今天 0 次）；Kidney Shot 打出后不写 stun 标记（low，confirmed）；修复轮的"目标无效"改动里，按怪名学习只能用于有类型限制的技能：这台服务器对刚死的怪也回 "invalid target for that spell"，按法师"两只同名怪"的规则，今天的日志会误禁 47 组普通怪身上的伤害技能（confirmed，见"修复轮须覆盖"）。

**Verdict**: APPROVED

## High-level view

执行器的三类新回复按 Supervisor 的 A1、A3、A4 实现。正在施法的保持和"服务器报了公共冷却剩多少"走同一套：树里是 `learn_common` 的 `gcd_until` / `gcd_kept`，执行器里是兜底 `gcd_hold_until`，`ready()` 没动。全天日志里换了类别的回复原来都是 other，别的类别一条没变。

A2 的同目标跳过只管本次动作的链，射程 0 的自身技能、地面技能、别的目标照试，距离和朝向不在里面。视线之后被跳过的项照样记一次视线失败，"视线失败 2 次就走过去"的时机不变；今天视线失败后对同一目标又发出的技能没有一个成功，跳过没有损失。"目标无效也跳过"已被 Supervisor 否决，修复轮改，本文只列修复要覆盖的点。

盗贼的 Kidney Shot 只在这只怪身上有自己记的连击点时进链，打出后清零；Gouge 多了朝向条件（朝向未知不放，Supervisor 已接受）。剩下的缺口是 Kidney Shot 不写 stun 标记，以及 Gouge 给的 1 点没计（旧问题，但现在 Kidney Shot 的门槛依赖这个计数）。

坦克的后备只在至少有一个嘲讽技能能放时才挂上，Sunder / Heroic Strike 不会单独当嘲讽发。受理的是后备时 `taunt_t` 退回，嘲讽因距离 / 视线被拒时照旧记 `taunt_far`。

技能文件只加不改，运行时真正起作用的只有 Kidney Shot 启用。不在 batch 1 范围的（骑士 Exorcism、牧师 Mind Blast、Challenging Shout、Shield Bash 加仇恨链、仇恨链单发）没有混进来：paladin.py、healer.py、mage.py、pairing.py 没改，坦克的 `interrupt()` / `threat()` / `single_threat()` 没改。

<details>
<summary>Issues (7)</summary>

1. **use_item 的忙 / 服务器忙锁 5 分钟**（low，confirmed；`decide/execute.py:564-579`）：`_use_item` 里 busy、server_busy、school 都落到最后一行 `ITEM_MISSING_S`（300 秒）。场景：别的手正在用这个角色读条，或服务器连接数满了，治疗的法力药水 / 法师的水 5 分钟不再试。修：busy 像 gcd 那样停链、短锁（`GCD_WAIT_S`）或不锁；server_busy 不锁、试下一个物品。
2. **Kidney Shot 不写 stun 标记**（low，confirmed；`decide/trees/rogue.py:381-385`，对照 `paladin.py:331`、`paladin.py:418`、`mage.py:253-255`）：场景：盗贼 Kidney Shot 了打 Owenheal 的施法怪，骑士救治疗时不知道它在晕，照样放 60 秒冷却的 Hammer of Justice；法师的 `controlled` 也看不到。修：受理的 Kidney Shot 按当时的连击点（1 级每点 1 秒）减 `STUN_MARGIN_S` 写 stun 标记，事后失败时撤回；或在文档里写明为什么不写。
3. **Gouge 给的连击点没计**（low，likely；`decide/trees/rogue.py:374-385`，旧问题）：1.12 的 Gouge 给 1 个连击点（本服未验证）。场景：打断用的 Gouge 受理后，服务器上这只怪有 1 点，盗贼记 0，下一次对它的打断不带 Kidney Shot，Eviscerate 晚一个建点技能。修：受理的 Gouge 按建点技能记（换目标清零、写 `cp_gain`），或等 Supervisor 确认本服规则再定。
4. **系锁时同系的后备仍各发一次**（nit，confirmed；`decide/execute.py:522-526`）：火系被锁时，Fire Blast 被拒后 Scorch、Fireball 还会各被拒一次才轮到 Frostbolt，多 2 次调用（约 120 毫秒）。技能书没有法术系字段，要分组得加表；按 A3 的决定可以不改，在 README 写一句即可。
5. **打断链不看能量**（nit，confirmed；`decide/trees/rogue.py:444-450`）：能量 < 25 时 Kick、Kidney Shot、Gouge 都发、都被拒、各锁 3 秒，比以前多一次调用。Kick 和 Gouge 本来就不看能量；要改就用 `affordable()` 过滤。
6. **怒气读不到时放 Sunder 没有测试**（nit，confirmed；`decide/trees/tank.py:830-838`）：`taunt_backup` 的 `r is None` 分支没有测试。修：在 `TauntFallback` 加一条 power 没有 cur 的用例。
7. **文档小处**（nit，confirmed）：README"视线、目标无效、目标已死"一行列了 4 种文本，`classify` 认 5 种（还有 "no target"，`execute.py:232-234`）；`execute.py:59-60` 写 "381 of 385 second spells after a sight refusal failed the same way"，按同一目标算今天是 1057 个里 0 个成功（那 4 次成功是别的目标或自身技能）；坦克文档只写"视线被拒时跳过"，现在的代码目标无效也跳过（修复轮之后文档就对了）。

</details>

<details>
<summary>Details</summary>

### 正在施法（busy）的保持：树和执行器两层，都不进 ready()

`classify`（`execute.py:209-235`）先认 `spell_in_progress` 或带引号的 `'casting':` 键，再认 server_busy、school，然后才是旧类别。正在施法的回复里写着读条技能的名字，先认它，Bloodrage、Mana Shield 这类名字就不会被当成缺怒 / 缺蓝。用当前的 `classify` 和 4ddba5c 的旧版本把全天五份 decide 日志的拒绝文本各分一遍，换了类别的只有 231 条正在施法、19 条系锁、6 条服务器忙，全部原来是 other。

busy 分支（`execute.py:486-494`）不锁技能、停链，有 left_ms 时 `_hold` 设执行器兜底，后面的跳过项带 `hold: busy`。`learn_common`（`shared.py:1333-1340`）按 tried 里的 `left_ms` 设 `gcd_until` 和 `gcd_kept`，上限 2 秒（`REPORTED_GCD_MAX_S`），`undo_failed_cast` 不撤它。今天 231 条的 left_ms 中位 1193 毫秒，26 条超过 2 秒被截断，没有引导法术。没有 left_ms 时只停链，下一轮再试一次。

这些"正在施法"大多不是守护自己的读条。Owenfrost 被报在读 Frostbolt 837（3 级），守护今天发的 2401 次 Frostbolt 都是 8406 / 8407；Owenlight 被报 Holy Light 635（1 级）43 次，守护今天没有受理过 635；Owenheal 被报 Lesser Heal 2050，守护没发过 2050。有别的手在用这些角色施法。以前每个技能各锁 2 秒，读条结束后一两轮无技能可用；现在整轮等到读条结束，最多 2 秒。服务器忙（A4）什么都不标、接着试下一个，连接数满时链上每个技能各花一次调用，按 A4 的决定接受。

### 视线后跳过同目标：计数保持，今天零损失

跳过判断（`execute.py:450-456`）在就绪检查之后，被跳过的正是以前会真的发出去的技能；未就绪、禁用、未学会的照旧记成各自的 skip。键是 `_target` 之后的字符串 id，射程 0 的技能不带目标，不受影响。

`learn_common`（`shared.py:1317-1324`）把"视线之后跳过"的项也记进 `memory["los"]`。治疗和骑士的 `S.los_fails` 按条数计（`shared.py:1697`），法师的 `refused_since` 按不同的轮计（`mage.py:392-393`），两种计法都和以前整条链都发出去、都被拒时一样。变异"a2 a skip after sight not counted as a sight failure"被治疗测试杀掉，和工人说的"24 个测试晚一轮"对得上。

按目标回放全天日志：视线失败之后对同一目标又发出的技能共 1057 个（法师 879、坦克 97、牧师 79、骑士 2），全部又因视线被拒。

### 修复轮须覆盖："invalid target" 不再跳过同目标（Supervisor msg_d716e54a6961，不计为本次发现）

Supervisor 已决定：目标无效只把这个技能对这只怪标成不可用（带按怪名学习，像法师的羊），链继续；只有视线和目标已死才跳过同目标的其余技能。按今天的日志，修复要注意下面几点。

这台服务器对刚死的怪施法也回 "invalid target for that spell"。今天 225 条施法的"目标无效"拒绝全是这一句，没有一条 "already dead"；其中 190 条之后再也没有对这只怪受理过任何施法（法师 C4_flee 那几行的怪血量在 0–5 %）。按文本认"已死"在施法上基本不会触发，链上对刚死的怪的其余技能会再发出去。这部分代价小：今天这样的调用 105 次（法师 97、坦克 7、盗贼 1），全部被拒，约 6 秒。

真正的风险在按怪名学习。把法师的 `NO_SHEEP_NAME_AFTER = 2`（两只不同的同名怪被拒就不再对这个名字放）套到所有技能上，今天的日志里有 50 组"角色、技能、怪名"达到门槛，只有 3 组是 Polymorph（Mechanized Sentry、Mechanized Guardian、Cursed Marine），其余 47 组是普通怪身上的伤害或近战技能，例如盗贼对 Leprous Assistant 的 Sinister Strike（8 只）、法师对 Mechanized Sentry 和 Leprous Assistant 的 Frostbolt / Fireball / Scorch（各 5 只）、坦克对 Leprous Assistant 的 Sunder Armor（5 只）。这些怪打得动，只是被拒时已经死了。名字学习只能用于有类型限制的技能（Polymorph，以后的 Exorcism、Shackle Undead），或者要求同一只怪之后又被别的技能打中才算数。

按怪标记的"这个技能对这只怪不可用"必须让各树的过滤看得到：坦克的 `castable(TAUNTS)` 和 `taunt_backup`、盗贼的 `c2_interrupt`、法师的 `nuke_options`、骑士的 Judgement。否则在坦克这边，Taunt 被拒 invalid、Sunder 受理后 `taunt_t` 会退回（`tank.py:775-781`），下一轮又是 Taunt（invalid）加 Sunder，每轮一次，盖过仇恨技能的节奏。

法师的羊学习（`mage.py:827`）认的是 `detail == "invalid"`。修复如果把 `classify` 的 detail 拆开，这里要跟着改，否则 `no_sheep_names` 不再学习。

Supervisor 要的测试"Polymorph 回 invalid 之后同一轮还会试伤害技能"应写成执行器层的链测试。法师树不能在 Polymorph 后面挂伤害技能：变羊的目标是还没人打的怪，打它会把它拉过来（审计报告 2.4 节）。

文档和变异行要一起改：README"视线、目标无效、目标已死"一行，盗贼文档"Kick 因视线、目标无效被拒时……不再发"，`mutations_fallback.py` 的 "a2 invalid / dead not skipped" 等行。

### use_item 的忙 / 服务器忙仍锁 5 分钟（工人解读 6）

`_use_item`（`execute.py:536-580`）只分 gcd、cooldown、包里没有三种，其余都锁 `ITEM_MISSING_S` 300 秒。batch 1 没改这条路径，正在施法和系锁以前就落在这里；不同的是 A1、A4 的理由（读条结束就能用；服务器根本没执行）对物品同样成立，而这两类现在已经认得出来。今天 use_item 的失败只有"包里没有"，没有实例，所以是 low（Issue 1）。

### 盗贼：Kidney Shot 的门槛、连击点记账与 stun 标记

`cp_on`（`rogue.py:208-211`）只在连击点记在这只怪身上时返回点数。Kidney Shot 不需要控制检查：被羊、被晕的怪不会读条，进不了 `casters()`；1.12 的 Kidney Shot 不造成伤害，不会打醒羊。

`learn`（`rogue.py:366-391`）先处理"needs combo points"（tried 里任何一项这样被拒就清零），再处理受理的技能，所以同一链里后面受理的建点技能照样 +1。`give_back_cp`（`rogue.py:394-407`）只退那次施法自己加的点（5 点封顶时是 0），并要求时间和目标都对上；建点技能的失败报回来之前又受理了新的建点技能，就不退。这是偏保守的少退，计数可能仍偏高一点，下一次"needs combo points"会把它清零。

Kidney Shot 受理后只清零，不写 stun 标记（Issue 2）。骑士写 stun 标记（`paladin.py:331`）是为了"别人不在它身上再叠晕"，骑士救治疗时跳过有 stun 标记的怪（`paladin.py:418`），法师的 `controlled` 也读它（`mage.py:253-255`）。1–2 点的 Kidney Shot 只晕 1–2 秒，影响小。

### 坦克：嘲讽链与 taunt_t / taunt_far（工人解读 9）

`learn`（`tank.py:773-787`）：受理的是嘲讽技能，`taunt_t` 照旧；受理的是后备，`taunt_t` 退回 `taunt_before`。整条链都被拒时 `taunt_t` 保留，和以前一样（`taunt_t` 从 v1 起就是在选中时打的），所以 Taunt 被拒"服务器忙"、后备也都被拒时，下一次嘲讽仍要等 2.5 秒。嘲讽因距离 / 视线被拒而后备受理时，仍记 `taunt_far`：Taunt 够不着这件事没变，接下来 3 秒先重发 attack，和以前一致。Mocking Blow 受理算嘲讽，它只在战斗姿态进列表。怒气读不到时 `castable` 对所有技能都放行，和仇恨技能一致，只是没有测试（Issue 6）。

### 技能文件：只加不改

用 git 取 4ddba5c 和 07db346 两版逐字段比较：没有删除、没有改值、没有新字段、顺序不变，只有新增条目、新增等级行和 `updated` 日期。等级行和技能书最高级对得上：Fireball 8401 R6、Frostbolt 8407 R6、Frost Nova 865 R2、Flamestrike 8422 R3、Arcane Explosion 8438 R3、Consecration 20116 R2。`skills.compare` 对五个角色的 not_learned、unconfigured、rank_missing 都是空列表（改前法师 8 项、骑士 1 项缺等级行，五个角色共 35 个技能没列入）。五个文件都和 `skills.dump` 的输出一致，CRLF 保持。

技能文件没列的技能本来就不在 `allowed` 里（`decide/__main__.py:47`），加成 enabled false 不改变行为。规则只读 nuke 的伤害（`mage.py:192-206`）、Polymorph 和 Hammer of Justice 的持续时间和几个半径；Fireball / Frostbolt 6 级读条 3.5 / 3.0 秒，等于以前回退到的 5 级值。Frost Nova、Flamestrike、Arcane Explosion 的伤害行和 Consecration 的持续时间行没有规则读。技能书里 Exorcism、Mind Blast、Challenging Shout 原来就是 enabled、unconfigured，这次没动，也没有规则放它们。

### 工人解读逐条判断

1. 视线之后的跳过算视线失败：fine。保住了以前的计数；今天 1057 个同目标后续技能全部又被视线拒绝，等价成立。目标无效后的跳过不计，修复后也不会再有这种跳过。
2. Lay on Hands 视线被拒后跳过 Blessing of Protection：Supervisor 已接受。补充：视线是两点之间的几何，和射程无关；技能书里 BoP 30 码、LoH 40 码，BoP 只会更短。
3. invalid 可能只对某个技能无效：Supervisor 已否决，修复要覆盖的点见上。现在的代码在今天的数据上没有损失：目标无效后对同一目标又发出的 105 个技能全部被拒；唯一真正"只对这个技能无效"的是 Polymorph（12 次，这 12 只怪之后都被别的技能打中过），而 Polymorph 在法师树里没有后备。
4. 骑士 buff 跳过计数：fine。`buff_needs`（`paladin.py:690-714`）每个队员只有一个祝福，只有 Owenlight 自己有两项（不带目标的光环加给自己的祝福），对自己不会有视线失败，实际没有变化。
5. busy 兜底保持、没有 left_ms 就只停链：fine，和 gcd 的保持同一机制，`ready()` 不变（变异 "a1 the busy hold in ready()" 被杀）。
6. use_item 不变：risky（low），见 Issue 1。
7. Gouge 朝向：Supervisor 已接受。补充：朝向来自最近那个观察者 look 里的实体（`collector/record.py:240`），12:11 的 snapshot 里 7 只怪全有 facing；`casters()` 要求怪有位置，没有 look 实体的怪到不了 Gouge 判断。mobtrace 不记 facing，没法从它统计全天缺失率。`faces` 和 `is_behind` 用同一种角度读法，后者今天受理约 100 次 Backstab。
8. Kidney Shot 不看能量、不做控制检查，Kick 冷却时先花点：fine。能量见 Issue 5；控制检查不需要（见盗贼一节）；Kick 冷却时先花点符合"打断优先于伤害"。Gouge 的 1 点见 Issue 3。
9. 坦克四条：fine，见坦克一节，只缺怒气读不到的测试（Issue 6）。
10. 控制台显示保持类型：fine。`TRIED_HOLD`、`skipText`、`failText`（`renderer.js:138-147`）和 check.js 新增的 6 条对得上。

### 其他核对

执行器每个回复类别的处理（标记多久、停链还是继续、是否跳过同目标）和 README 的表逐行一致。gcd、gcd_stuck、传输错误三条路径没变：gcd 分支只是改用 `_hold`，取较晚值和 2 秒上限的语义和原来的 `max(...)` 一样。

`decide/pairing.py` 没改。新后备 Sunder Armor、Heroic Strike、Kidney Shot 都是瞬发，`moving_breaks_cast_bar`（`pairing.py:91`）看整个后备列表也不会多拒；"坦克、盗贼的第二动作不能是法术"（`pairing.py:89`）不受影响；`test_second.py` 加了这几种配对。

标记：骑士的 stun 标记只在受理的是 Hammer of Justice 时写（`paladin.py:331`），后备 Judgement 打出不会误写；Polymorph 不在任何链的后备里，被拒（包括 busy）时 `sheep_back` 按 tried 撤待定标记（`mage.py:822-826`）。

### 验证

全部在工作树里跑，一次一个进程，Idle 优先级，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指到 `rv_fb1` 下的私有目录，跑完删掉；每次开跑前确认没有别的 unittest / mutations_ 进程。

- decide：`python -m unittest discover -s decide/tests -t .`，1504 个测试 OK（155 秒）。
- collector：318 OK。common：179 OK。
- `decide/tests/mutations_fallback.py`：baseline passed（test_decide、test_tank、test_rogue、test_healer、test_sight_walk），62 行全部 killed（62 of 62 applied），副本里 0 个 `__pycache__`。
- `node heal-guard-app/test/check.js`：708 passed，3 failed，正是已知的 logs/ 缺失三条（real log lines read / fold real logs / full pane rows）。
- 日志统计用的是复制出来的 `logs/decide_*.jsonl`、`logs/mobtrace.jsonl`、`data/snapshot.json`（12:11 UTC），脚本和输出在 `C:\Users\Administrator\AppData\Local\Temp\rv_fb1\`。

</details>

## 部署说明

改动在 decide（执行器、shared、盗贼和坦克的树、技能文件）和控制台渲染。要重启五个 decide 守护：执行器和 shared 五个都用，技能文件只在启动时读，Owenblade 的 Kidney Shot 重启后才可用。控制台重新加载一次（renderer.js）。collector 和 common 不用动。

现在部署是安全的：目标无效时的同目标跳过在今天的数据上没有丢掉任何能成功的后备（105 个里 0 个），修复轮可以随后再上。部署后看：`scripts/check_issues.py` 的 [E] 段里法师"正在施法"那几行（以前每个技能 other、各锁 2 秒）应该变成一条 busy；盗贼"needs combo points"被拒（今天 14 次）应下降；坦克嘲讽行里 Sunder Armor 受理之后，下一次嘲讽不再等 2.5 秒。

<details>
<summary>File map</summary>

- `decide/execute.py`：classify 新类别 busy / server_busy / school；`_hold`；`_cast` 的同目标跳过、busy 停链、系锁按毫秒；文档字符串。
- `decide/trees/shared.py`：`learn_common` 视线后跳过算视线失败、busy 的 left_ms 保持。
- `decide/trees/rogue.py`：Kick → Kidney Shot → Gouge，`faces`、`cp_on`、`give_back_cp`，"needs combo points" 清零，FINISHERS 加 Kidney Shot。
- `decide/trees/tank.py`：`taunt_backup`（Sunder ≥ 15 怒、Heroic Strike），`taunt_before` / `taunt_t` 退回，`taunt_far` 在后备受理时也记。
- `decide/skills/*.json`：新学会的技能 enabled false，Kidney Shot 启用，补等级行。
- `heal-guard-app/renderer/renderer.js`：新类别、同目标跳过、保持类型、系锁秒数、combo_point 的文字。
- `decide/README.md`、`决策树/Owenblade-盗贼-决策树.md`、`决策树/Owentank-坦克-决策树.md`：失败分类表、嘲讽链、打断链、连击点。
- 测试：`test_decide.py`（每个回复类别）、`test_rogue.py`（InterruptChain、ComboPointFixes）、`test_tank.py`（TauntFallback）、`test_paladin.py`（救治疗链的跳过）、`test_second.py`（配对）、`spellbooks.py`（Kidney Shot）、`mutations_fallback.py`（62 行）、`check.js`（6 条）。
- 完整 diff：`git diff 4ddba5c..07db346`。

</details>

VERDICT: APPROVED
