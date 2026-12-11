# Batch 1 修复轮复审："目标无效"方案 B、同系跳过、use_item 回复、Kidney Shot 眩晕标记、Gouge 连击点

范围 fd58c22..67f6705（分支 skill-fallback，8 个提交：8afa495 技能文件字段、0bccd1c 方案 B 和同系跳过、a7ee805 use_item、72ceadc 盗贼、72d9083 坦克测试、57c04de 控制台、e95c945 文档、67f6705 变异测试）。这一轮按 Supervisor msg_dd11195372cd（方案 B）修第一次审查 reviews/review-skill-fallback-batch1-20261211.md 留下的问题。

技能文件多了两个可选字段：`type_restricted`（技能只对某些种类的怪有效）和 `school`。标了 `type_restricted` 的技能被回 "invalid target for that spell" 时，执行器把它对这只怪标成不可用；被这样拒过的同名怪满 2 只（按下一轮还活着的怪数）后，整个名字不可用；链接着往下试，同一目标也试。没标的技能保留 batch 1 的同目标跳过。系锁时，链里同系的其余技能不发、锁一样久。use_item 的正在施法、服务器忙、系锁改成和技能一样处理。盗贼受理的 Kidney Shot 写眩晕标记，受理的 Gouge 计 1 个连击点，打断链按能量过滤。坦克补了怒气读不到时的测试。

Watch for：Kidney Shot 的眩晕标记没有骑士 Hammer of Justice 那种"怪还在读条或走动就撤"的检查。被躲闪、招架、未命中的 Kidney Shot 在 events 里不报失败，标记会留到受理后最多 4.5 秒，这期间骑士不对打治疗的这只怪放 Hammer of Justice（low，代码路径 confirmed，发生频率 likely 很低）。Gouge 算成建点技能后，对另一只怪的 Gouge 受理后又失败时，原目标的连击点在计数里丢了（low，likely）。方案 B 用 12-04 到 12-11 的日志回放过：会被按名字禁掉的 27 个怪名，没有一个在这段时间里变羊成功过。

**Verdict**: APPROVED

## High-level view

方案 B 的标记放在执行器里，只认 "invalid target" 这串文字，只对技能文件标了的技能生效。怪名在下一轮的 `see_mobs` 里查，刚死的怪不在活怪记录里，不算数。法师选羊通过 `ctx.usable_on` 读同一份标记，法师树里 Polymorph 后面仍然不挂伤害技能。标记要守护重启才清空，id 标记永不过期。这台服务器上怪重生或副本重置后 id 会原样回来，但 id 里带着模板号，种类不变，所以类型标记照样对；只有刚死的怪留下的 id 标记在重生后是错的，Polymorph 在这段日志里没出现过这种情况（Issue 3）。

同系跳过只在一次链里有效，法术系从技能文件读，文件没写的技能照发。写上的 46 个法术系和 1.12 一致；1.12 没有多系法术，所以写对的法术系不会挡住能放的技能。

use_item 的三类新回复按技能的规则走。树只读 use_item 的成功和"包里没有"，不需要树层的整轮保持。

盗贼的 Kidney Shot 标记在下一轮记账时写，只有 3 点及以上的标记能被别的守护读到；缺的是撤销检查（Issue 1）。Gouge 计点修正了"打断用的 Gouge 落地后计数偏高"，但 Gouge 落空时会带来反方向的偏差（Issue 2）。打断链按能量过滤后一个都付不起就不动，和 v1 Kick 没就绪时一样。

batch 1 已接受的行为没有变：tank.py、shared.py、pairing.py 不在这次的 diff 里，视线跳过、射程不跳过、Gouge 朝向、坦克嘲讽链的代码都没动。新的两种跳过（`invalid_on`、`school`）不会被算成视线失败。

<details>
<summary>Issues (3)</summary>

1. **Kidney Shot 标记没有撤销检查**（low；代码 confirmed，频率 likely 低；`decide/trees/rogue.py:397-403`、`rogue.py:431-442`，对照 `paladin.py:270-284`）：没打中的 Kidney Shot 在 events 里不报失败，标记留到受理后最多 4.5 秒，骑士救治疗时跳过 Hammer of Justice（`paladin.py:414-420`），治疗的 `attackers()`、法师的 `fighting()` 也把这只怪当成被控，盗贼自己的打断链也不再带 Gouge（`rogue.py:482`）。修：在 `rogue.prepare` 里像 `paladin.check_stuns` 那样，怪还在读条或离开原位超过 `STUN_MOVED_YD` 就撤掉自己的 stun 标记；加一条"受理后下一轮怪仍在读条，标记撤掉"的测试。
2. **落空的 Gouge 抹掉原目标的连击点**（low，likely；`rogue.py:386-393`、`rogue.py:414-428`）：对另一只怪受理的 Gouge 把 `cp_target` 换过去并清零，Gouge 事后报失败时只退它自己那 1 点，原目标的点数回不来，而服务器上原目标的点数还在。今天 49 次受理的 Gouge 里，29 次打在另一只怪上而原目标有计数，其中 11 次事后报 facing 失败。修：建点技能换目标时在 `cp_gain` 里存原来的 `cp_target` 和 `cp`，`give_back_cp` 退回时一并恢复。
3. **id 标记不过期，而 id 会重复**（nit，confirmed；`decide/execute.py:615`）：1084 只刚死的怪里有 398 只在 10 分钟以后又以同一个 id 被打（中位 6.4 小时）。刚死的怪对标了的技能也回 "invalid target"，这个 id 在守护重启前一直被跳过。Polymorph 在这段日志里没有这种实例；以后加 Exorcism 这类打正在被打的怪的规则时会有。修：`see_mobs` 里像怪名一样确认 id 标记（下一轮不在活怪里就去掉），或在 README 写明，留给 Exorcism 规则处理。

</details>

<details>
<summary>Details</summary>

### 方案 B：执行器按怪、按名标记，日志回放

只有四个条件同时成立才走方案 B（`execute.py:610-619`）：类别是 target、detail 是 invalid、技能在 `type_restricted` 里、回复文本含 "invalid target"。这时不设 `refused_on`，链对同一目标接着试；tried 项保留 `detail: invalid` 并加 `marked: "type"`，所以法师自己的羊学习（`mage.py:827-837`）照旧触发。名字在下一轮 `see_mobs`（`execute.py:404-414`）里按活怪查，查到才计入。Supervisor 要的执行器层测试是 `test_decide.py` 的 `TypeRestricted`：[Polymorph X, Frostbolt X]，Polymorph 回 invalid，Frostbolt 照发。

只认文字这一点用 12-04 到 12-11 的 decide 日志（archive 五份加今天一份）核对过：施法被拒的文本里，含 invalid target、no such target、dead、no target 的只有两种，"invalid target for that spell"（法师 2682、盗贼 826、坦克 52、骑士 13 条）和 "no such target (use an id from look)"（6 条）。`_TYPE_REFUSAL`（`execute.py:167`）没有锚定 "for that spell"，在这些数据上和"只认这一句"等价。

按名禁的回放：Polymorph 被回 "invalid target" 共 191 条，涉及 49 个怪名。用"拒绝 1.5 秒之后还被谁的施法打中过"近似 `see_mobs` 的"下一轮还活着"，满 2 只不同 id 的怪名有 27 个（Remote-Controlled Golem 14 只、Mechanized Sentry 8 只、Skeletal Horror 5 只、Cursed Marine 5 只等，都是服务器在怪活着时拒过的），其中没有一个名字在这段时间里有过受理的 Polymorph。按现在的规则，没有一个能变的怪名会被禁。

名字被误禁，要两只同名怪各自在 Polymorph 被拒时刚好死掉，又都还出现在下一轮的记录里。记录来自 collector 只要活单位的 look，runner 只在有新的守护文件时才跑一轮（`runner.py:175-178`）；剩下的窗口是下一轮记录的 look 早于这次拒绝（possible，没有实例）。法师记忆里的学习用的是同样的检查，而且更松（数拒绝次数，同一只怪拒两次也算）。变羊的目标本来就排除了被队伍打着的怪（`mage.py:1150`），很少在那一刻死掉。

id 的格式：`collector/sightings.py:69-77` 的 `entry_of` 取第 24–47 位作模板号。工人说"重生可能拿到新的计数"，这台服务器上不是这样：被没标的技能回 "invalid target"、之后 60 秒内再没被打中的怪（刚死）有 1084 只，其中 398 只在 10 分钟以后又以同一个 id 被受理的施法打中（中位 384 分钟，最长 7872 分钟），也就是重生或副本重置后 id 原样回来。同一个 id 是同一个模板，种类不变，所以类型标记照样对。例外是标记本来就来自刚死的怪：Polymorph 有 22 条拒绝之后这只怪再没被打中过（刚死或幻象），这些 id 之后都没有受理过 Polymorph，所以今天没有损失（Issue 3）。

### school 字段的取值

文件里写上的：Owenfrost 12 个（火：Fireball、Fire Blast、Scorch、Flamestrike；冰：Frostbolt、Frost Nova、Frost Armor；奥术：Polymorph、Arcane Explosion、Arcane Missiles、Arcane Intellect、Conjure Water），Owenlight 18 个全是 holy，Owenheal 16 个（Fade、Shadow Word: Pain、Mind Blast 是 shadow，其余 holy）。这些和我知道的 1.12 法术系一致（这次审查没有联网逐条查 classicdb）。1.12 的玩家法术没有双系，系锁锁的是被打断那个法术的系，所以写对的法术系不会挡住能放的技能；写错的会被跳过并锁最多 10 秒（`SCHOOL_LOCK_MAX_S`，跳过和上锁在 `execute.py:529-534`）。没写的（Turn Undead、Dampen Magic、Psychic Scream、Mind Soothe、Shackle Undead 等）照旧发。坦克、盗贼的技能是物理的，系锁管不到。

`validate` 能抓到坏字段（`SkillFileFlags` 测试和两条变异行）。抓到时整份技能文件作废，守护退回"所有技能可用、内置数值表"（`runner.py:543-544`，所有校验错误本来都这样）；这些测试会加载五份文件，笔误会先让测试失败。

### Kidney Shot 眩晕标记：没有撤销检查（Issue 1）

`learn`（`rogue.py:397-403`）在下一轮记账时写 `stun[怪] = t + max(1, 花掉的点) × 1 − 0.5`，t 是受理时间。记账时已过去约 1 秒，所以 1 点的标记写下时就过期了（发布时被 `marks.clean` 丢掉），2 点的只剩约 0.5 秒，3 点以上才可能被别的守护在它们下一轮读到。过期的标记没用，也无害。

stun 标记的读者：骑士救治疗时的 `stun_opts`（`paladin.py:414-420`）遇到它就既不放 Hammer of Justice，也不放后备 Judgement；治疗的 `attackers()`（`healer.py:179-186`）把这只怪从"打我的怪"里去掉，影响躲到坦克身边和"被几只怪打"的判断；法师的 `fighting()`（`mage.py:263-266`）和盗贼自己的 `on_me()` 也不数它。盗贼每轮读五个标记文件，包括自己的，所以发布后的下一轮起，它自己打断链里的 Gouge 也因为"怪被控"（`rogue.py:482`）不再进链。

骑士自己的 Hammer of Justice 标记有两道撤销：events 报失败（`cast_failed_marks`），以及 `check_stuns`（`paladin.py:270-284`），怪在读条或离原位超过 `STUN_MOVED_YD` 3 码就撤。盗贼只有第一道（`kidney_failed`，`rogue.py:431-442`）。12-04 到 12-11 Owenblade 的 `cast_failed` 原因有 Gouge facing 32、Sinister Strike PREVENTED_BY_MECHANIC 29、Backstab not_behind 16 等，没有一条是躲闪、招架、未命中或免疫，所以没打中的 Kidney Shot 撤不掉。

场景：Kick 在冷却，盗贼对一只正在给 Owenheal 读条的施法怪（打断优先级 0）放 5 点的 Kidney Shot，被招架。怪接着读条，标记到受理后 4.5 秒；盗贼下一轮写标记，骑士再下一轮读到，之后约 2.5–3.5 秒里骑士的 `r_save` 和 `r_stun` 都不带 Hammer of Justice，治疗也不把这只怪算作在打自己。怪的下一次读条到来时，盗贼的 Kick 还在冷却、计数是 0 点、Gouge 被自己的标记挡掉，打断链为空，这一轮按 v1 不动。打断的目标本来就是施法怪，Kidney Shot 落空时下一份记录里它的读条还在，正是 `check_stuns` 用的证据。频率不高：Kidney Shot 只在 Kick 放不了时进链，按 1.12 对同级怪估计，未命中、躲闪、招架合计一成多。

### Gouge 连击点：落空时原目标的点数没回来（Issue 2）

Gouge 进了 `CP_BUILDERS`（`rogue.py:103`）。受理的建点技能目标和 `cp_target` 不同时，`cp_target` 换成新目标、计数清零再加 1（`rogue.py:386-393`），`cp_gain` 只记这 1 点。Gouge 落地时这和服务器一致：1.12 在新目标上得点，旧目标的点就没了。Gouge 事后报失败（facing）时，`give_back_cp`（`rogue.py:414-428`）退掉新目标上那 1 点，计数成了"新目标 0 点"；服务器上这次施法没有生效，旧目标的点数还在。

今天的日志：受理的 Gouge 49 次，其中 29 次打在另一只怪上而原目标有计数；这 29 次里 11 次事后报 facing 失败，另外 18 次落地，新代码把这 18 次算对了（以前计数偏高，Eviscerate 会被拒"没有连击点"）。batch 1 加的朝向条件上线后 facing 失败会少很多（今天打断用的 Gouge 受理 44 次、19 次 facing 失败，那时还没有这个条件）。剩下的落空会让盗贼回到原目标后从 0 数起：服务器 5 点封顶，Eviscerate 晚两三个建点技能，Kidney Shot 也暂时进不了对原目标的打断链。这是少算，不会多出被拒的调用。

### 其他核对

batch 1 已接受的行为：`decide/trees/tank.py`、`shared.py`、`decide/pairing.py` 在 fd58c22..67f6705 里没有改动；`_cast` 里视线、射程、朝向、busy、gcd、server_busy 的分支除了系锁记 `locked` 那一行之外没变，`SAME_TARGET_DETAILS` 仍是 sight / invalid；Gouge 的朝向条件还在（`rogue.py:482`）。

视线失败计数：`learn_common`（`shared.py:1321-1324`）只把 `why: target, detail: sight` 和 `skip: same_target, after: sight` 记进 `memory["los"]`。`invalid_on` 的跳过项没有 `after`，`school` 的跳过项没有 `target`，都不会被算成视线失败；树里读 skip 项的只有这一处。

`see_mobs` 在 runner 里（`runner.py:292-294`）不在 try 里，但它只对记录的怪列表做一次字典推导，跳过不是 dict、缺 id 或缺名字的项，按 collector 的记录形状不会抛异常。它只在闸门放行的轮次调用；闸门停着时 pending 留到下一次放行，那时死掉的怪更不会在记录里，只会少学。配对的第二动作用同一个执行器，标记照样生效，`locked` 每条链各一份。dry run 的跳过判断都在 dry-run 返回之前，dry run 不调用服务器，不会产生标记。

文档和代码：README 的类型限制一行、同系跳过一行、use_item 一段、`ctx.usable_on` 一行，盗贼文档的 1 / 1a / 1b，法师、坦克文档的新句子都和代码一致。盗贼文档说 Kidney Shot 标记和 Hammer of Justice"同一种记法"：写法相同，撤销不同（Issue 1）。控制台的 `failText` / `skipText` 和 check.js 新增的 2 条对得上。改动的文件行尾没有混用（README、技能文件、mage.py 是 CRLF，其余 LF，和改前一样）。

### 工人解读逐条判断

1. 标记只在执行器、法师记忆那份照留、只有法师选羊读 `ctx.usable_on`：fine。id 标记永不过期：可以接受，但前提不对：这台服务器上重生后 id 原样回来（398 / 1084），标记仍然对是因为 id 里带模板号；只有来自刚死的怪的 id 标记会在重生后误伤，Polymorph 没有这种实例（Issue 3，nit）。按名误禁：要两只同名怪各自在被拒那一刻死掉又出现在下一轮记录里，回放里会禁的 27 个名字都不能变羊：fine。
2. 只认 "invalid target"：fine。日志里含 "invalid target" 的只有这一种文本。
3. 七个标记和 1.12 对照：Polymorph（野兽、人形、小动物）、Exorcism（亡灵、恶魔）、Turn Undead 和 Shackle Undead（亡灵）、Mind Soothe、Mind Control、Sap（1.12 只对人形），都对。`decide/trees` 里没有放后六个的规则，今天没有行为变化：fine。
4. `school` 字段：fine，见"school 字段的取值"。跳过的技能锁一样久是对的，它们发出去也会被同样拒绝。Turn Undead 不写只是让它照旧发。
5. use_item busy 不做树层保持：fine。busy 停链、物品标 0.5 秒（`execute.py:654-661`）；治疗只在成功时记 `potion_t`（`healer.py:478`），法师只读"包里没有"和成功（`mage.py:1692-1702`），树不读失败类别。
6. Kidney Shot 标记：risky（low，Issue 1）。1 点的标记写下就过期，没用但无害；2 点的约 0.5 秒，基本到不了别人那里。错误的 4.5 秒标记确实会让骑士跳过对打治疗的怪的 Hammer of Justice：`stun_opts` 一看到 stun 标记就返回空。失败的 Kidney Shot 不退连击点只会少算，和失败的 Eviscerate 一样：fine。
7. 打断链一个都付不起就不动：fine。和 v1"Kick 没就绪就不动、近身施法怪占住这一轮"一致；能量低于 25 时盗贼本来什么技能都放不了，以前那次被拒的调用和 3 秒锁省掉了。

### 验证

全部在工作树里跑，一次一个进程，Idle 优先级，`PYTHONDONTWRITEBYTECODE=1`，TEMP / TMP 指到 `C:\Users\Administrator\AppData\Local\Temp\rv_fb1b\` 下每次新建的目录，跑完删掉；每次开跑前等到没有别的命令行含 unittest 或 mutations_ 的 python 进程（collector 那一次等了另一位审查的变异测试约 5 分钟）。

- decide：`python -m unittest discover -s decide/tests -t .`，1531 个测试 OK（128 秒）。
- collector：318 OK（39 秒）。common：179 OK（23 秒）。
- `decide/tests/mutations_fallback.py`（一次，全部行）：baseline 通过（test_decide、test_tank、test_rogue、test_healer、test_sight_walk、test_mage），104 行全部 killed（104 of 104 applied），副本里 0 个 `__pycache__`（223 秒）。
- `node heal-guard-app/test/check.js`：710 passed，3 failed，正是已知的 logs/ 缺失三条（real log lines read / fold real logs / full pane rows）。
- 跑完后工作树里 0 个 `__pycache__`。
- 日志统计用的是复制到 `rv_fb1b\logs` 的 decide 日志（archive 五份加今天一份，12-04 到 12-11），脚本 `an1.py`–`an5.py` 和输出在 `rv_fb1b\` 下。

</details>

## 部署说明

改动在 decide（执行器、runner、context、skills.py 和技能文件、盗贼和法师的树）和控制台渲染。要重启五个 decide 守护：执行器和 runner 五个都用，技能文件的两个新字段只在启动时读。控制台重新加载一次（renderer.js）。collector 和 common 不用动。部署后看：法师对机械、亡灵怪的 Polymorph 在守护重启前每只只被拒一次，同名第三只起不再发；系锁时法师的 [E] 行里同系后备显示「同系被锁，跳过」；盗贼的 `cast_failed` 行里落空的 Gouge 带 `combo_point`。

<details>
<summary>File map</summary>

- `decide/execute.py`：方案 B（`type_restricted`、`invalid_on`、`invalid_names`、`invalid_pending`、`see_mobs`、`usable_on` / `usable_why`），同系跳过（`locked`、`schools`），`_use_item` 的 busy / server_busy / school，文档字符串。
- `decide/skills.py`、`decide/skills/*.json`：`type_restricted` 和 `school` 两个字段，`validate`、`type_restricted()`、`schools()`。
- `decide/__main__.py`、`decide/tests/party.py`：从技能文件设执行器的 `type_restricted` / `schools`。
- `decide/runner.py`：每轮在树之前调用 `see_mobs`。
- `decide/context.py`：`ctx.usable_on`。
- `decide/trees/mage.py`：`sheep_candidate` 读 `ctx.usable_on`。
- `decide/trees/rogue.py`：Kidney Shot 眩晕标记和 `kidney_failed`，`CP_BUILDERS`（Gouge），打断链的 `affordable` 过滤。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：类型限制、`invalid_on`、`school` 跳过的文字。
- `decide/README.md`、`决策树/Owenblade-盗贼-决策树.md`、`决策树/Owenfrost-法师-决策树.md`、`决策树/Owentank-坦克-决策树.md`：上述行为。
- 测试：`test_decide.py`（`TypeRestricted`、`SkillFileFlags`、`ItemReplyClasses`、同系跳过）、`test_mage.py`（执行器标记比法师记忆活得久）、`test_rogue.py`（`KidneyShotStun`、`GougeComboPoint`、打断链能量和目标无效）、`test_tank.py`（怒气读不到）、`mutations_fallback.py`（新增 42 行）。
- 完整 diff：`git diff fd58c22..67f6705`。

</details>

VERDICT: APPROVED
