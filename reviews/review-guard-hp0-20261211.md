# 审查：读成 0 % 的怪算活怪、没目标日志、坦克锁定只在 status 里的攻击者（66b3d1a..203905d）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-hp0`，分支 guard-hp0，`git diff 66b3d1a 203905d`（afebd9a F1、7098481 F2、081e864 F3、203905d 变异）。基线 66b3d1a 就是 live main。先读了只读分析 `%TEMP%\nofight\report.md`，决定以 Supervisor msg_a988fd77cfd8 为准。行号按 203905d。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

这批改动修的是诺莫瑞根 03:55:28–03:57:03 那次"不反击"。F1 让 `drop_dead`（`decide/trees/shared.py:187-202`）只删服务器回过"target is (already) dead"的怪，读成 0 % 的怪按活怪处理。F2 新加 `decide/notarget.py`：守护自己在战斗中、停在树里"没有可打的"节点满 5 秒时写一行 `no_target`。F3 让坦克在记录里没有怪打队伍时，锁定只出现在队员 status 里的攻击者（`tank.py:464 status_only`、`:496 hidden_lock`），没有坐标时走 FAR_LOCK 新的第一行 `unseen`，按 id attack。复跑 decide 1411 OK，`mutations_hp0` 46/46 杀死。

**Watch for:** F3 有两处会让坦克在被看得见的怪打的时候，去追或者干等一只谁都看不见的怪。第一处：隐藏锁定一旦拿到就按规则 1 一直保留，后来出现的、记录里在打队伍的怪换不掉它（中，confirmed，探针复现）。第二处：`unseen` 行排在副本等待、G2 和 30 码限制前面，没有坐标就当轮按 id attack；有坐标时，G2 的 `walk_clear` 也看不见它周围同样被挡住的怪（中，confirmed；真实环境里有多常见不清楚）。另外，status 滞后时刚死的怪会被重新锁一轮（低，confirmed，探针复现）。

**Verdict**: NEEDS_CHANGES

## High-level view

F1 是安全的，尸体到不了守护。采集器每轮 look 都带 `alive: True`（`collector/runner.py:125`），`is_mob` 不收 `alive: false`（`collector/record.py:179`），尸体窗口里的 look 也先过 `alive_only`。服务器确实给生物尸体标 `alive: false`：loot+ 找尸体靠的就是这个字段，今天的日志里有 132 次尸体拾取。decide 不读视野缓存。status 里 `seen: false` 的攻击者不进 `c.mobs`，只有 F3 会读它们（见低 1）。`memory["dead"]` 保留 60 秒，只对 F3 里滞后的 status 有用，而 status 最多用 3 秒前的，所以够用。decide 里其他读怪物血量的地方都核对过，结论和 worker 一致。common 的撤退评分、loot+ 和采集器都直接读记录，这批没有改它们，也没有依赖 `drop_dead` 的 hp 0 规则。

F2 确实不改动作。`no_target`（`decide/runner.py:382`、`:394`）在动作执行完、记录写完以后才调用，只读 ctx，出错时清掉计时、什么也不写。每个守护每 10 秒最多一行，只看四个守护。它有一个盲区：坦克卡在隐藏锁定上时 `lock` 标志不为空，所以坦克这边不会写行（见中 1）。

F3 的问题都在隐藏锁定的寿命和走过去的规则上。"只在记录里没有怪打队伍时才锁"只在选锁定的那一轮检查；锁上以后，它按规则 1 保留到死、或者 3 秒没出现在任何 status 和 look 里为止。没有坐标的隐藏锁定不经过副本等待、G2 检查、30 码限制和 4 秒等待，当轮就按 id attack，以后每 4 秒再发一次。

部署要重启五个守护、重新加载控制台窗口；collector、common、longmove、loot+ 不用动。建议修完中 1、中 2 再上线。

<details>
<summary>Issues (4)</summary>

1. **隐藏锁定不让位**（中，confirmed）— 坦克拿到只在 status 里的锁定以后，记录里在打队伍的怪出现了也换不掉它。坦克会干等（服务器拒绝 attack 时）或者去追看不见的怪；盗贼和法师也不打看得见的那只（likely）。修法：记录里一有在打队伍的怪，就结束 `status_only` 锁定（不算击杀），改从记录的怪里选。至少在隐藏锁定够不着或没有坐标时这样做。再加一个测试：没有坐标的 W 加上打坦克的 A，当轮锁 A。
2. **`unseen` 行越过副本和距离规则**（中，confirmed）— 没有坐标时当轮就按 id attack，不管在不在副本、离治疗多远、目标到底在哪里。有坐标时，G2 的 `walk_clear` 只看得见可见的怪。这要 Supervisor 定。建议：副本里不走 `unseen` 行，除非 status 里的 `distance` 显示它在近战范围内，而且它打的队员就在坦克身边；副本里有坐标的隐藏锁定也不走 G2。
3. **status 滞后时刚死的怪被重新锁定**（低，confirmed）— 刚死的锁定如果还在一份 ≤3 秒前的 status 里，会被锁回来一轮，多花一个动作，击杀也记两次（只读 `> 0`，行为不变）。修法：`status_only` 跳过最近 `keep_s` + 1 秒内以 `dead` 结束的锁定 id。
4. **why 里的 "inf yd"**（细节，confirmed，worker 已列出）— 没有坐标的隐藏锁定，追击时的 why 写成 `chase Wall Mob inf yd`。修法：没有坐标时写 "no position"。

</details>

<details>
<summary>Details</summary>

## 隐藏锁定一旦拿到就不让位（中 1）

`update_lock` 里，`status_only` 锁定只要还出现在某个队员的 status 里，就会在 `tank.py:414-415` 被找回来，然后走普通的保留分支（`:438 return x, "kept"`）。`hidden_lock` 只在 `cands` 为空时调用（`:443`），所以"记录里的怪优先"只在选锁定那一轮成立。worker 的测试 `test_kept_while_a_status_lists_it_a_look_showing_it_makes_it_a_plain_lock`（`test_tank.py:1776`）专门断言：A 在 2 码外打坦克时，坦克保留 W。那个测试里 W 在 3 码、够得着，所以没出问题；W 够不着时就出问题了。离线探针（Sim，`hidden()` 和 `mob()` 用测试里的写法）的结果：

```
P1 map 33: W 没有坐标、打 Owenheal，attack 被拒 (not in line of sight)；r2 起 A 在 2 码外打坦克
  r0 far_lock/unseen attack W | r1-r3 far_lock/unseen HOLD | r4 attack W | r5-r7 HOLD
  r8 (不再拒绝) attack W | r9-r11 chase，lock=W，一直没打 A
P1b map 33: W 在 20 码、有坐标；r2 起 A 在 2 码外打坦克
  r0-r1 far_lock/in_instance | r2 far_lock/instance_on_member attack W | r3-r8 chase W，没打 A
```

P1 在大陆上（map 0）结果一样。盗贼的 `assist_pick`（`rogue.py:439-452`）和法师的 `pick_target`（`mage.py:319-335`）只在坦克的目标出现在自己的怪物列表里时才协助。坦克的游戏内目标这时要么是 W，要么什么都没有，反正不是 A，所以盗贼会停在 `C5_assist/no_target`，法师只打 `on_me`（likely，取决于坦克在游戏里选中了什么）。效果和 03:55 一样：一只看得见的怪打坦克，整个队伍不还手。不同的是这次由 F3 引起，基线里坦克当轮就会锁 A。F2 的计时也帮不上坦克：`lock` 标志不为空，`has_target` 为真，所以坦克这边不写行，只有盗贼会在 5 秒后写一行。

最直接的修法，是把隐藏锁定当成每一轮都要重新判断的后备选项：只要 `cands` 不为空，就结束 `status_only` 锁定（结束原因写一个新的，比如 `hidden_yield`，不加 `kills`），然后正常选锁。G1 只接走打治疗或血量低于 50 % 队员、而且级别更高的怪，普通怪打坦克或法师的情况它管不到。

## `unseen` 行和副本规则（中 2）

`unseen` 是 FAR_LOCK 的第一行（`tank.py:1101`），排在 `instance_on_member`（`:1106`）和 `in_instance`（`:1108`）前面。没有坐标的隐藏锁定一出现，当轮就 attack，被拒后每 4 秒再发一次。用户 2026-12-06 的"副本里等怪自己过来"管不到它，G2 的 `walk_clear`、开着 `heal_reach` 时的 30 码限制和 4 秒等待也管不到。测试 `test_without_a_position_attacked_by_id_never_walked_to`（`test_tank.py:1742`）把"大陆和副本一样"写成了预期。"不往猜的点 move_to"做到了，但服务器接受 attack 以后会自己寻路把坦克带过去，效果就是走到目标的真实位置，只是这个位置谁都不知道。worker 也写了：服务器会不会把坦克带向一只它自己的 look 看不见的怪，还没有在实际游戏里验证过。诺莫瑞根是多层的，`shared.dist` 算 3D 距离，一只在正下方 15 码、在另一层的怪，坦克也会去打，寻路可能要绕很远。

有坐标的隐藏锁定走普通的行，但 G2 的 `walk_clear` 只用 `c.mobs` 里看得见的怪判断会不会惊怪。被墙挡住的怪，周围的怪通常也被挡住，于是 `walk_clear` 总是为真。探针 P1b 里，坦克在副本里等了 2 秒，就按 G2 朝 20 码外看不见的 W 去了。基线里坦克从来不会走向一只看不见的怪。

关于"打的是 100 码外的人"：离坦克超过 `AREA_YD` 100 码的队员算 away，他们的攻击者会被排除（有测试）。但只要被打的队员在 100 码以内，代码就不看攻击者离坦克多远。`attackers_of` 保留了 status 里的 `distance`（离被打队员的距离），`status_only` 没有用它，其实可以拿它来限制没有坐标的情况。服务器至少有时会给坐标：collector 测试里照 10:51 实际情况写的 Deathstalker Adamant 例子就带坐标（`collector/tests/test_record.py`）。12-11 的 common 日志里有 3 行评估带着只有 status 才有的攻击者（rank、yd 都是 null，比如 00:19:09、00:42:18 的 Scarlet Diviner），每次旁边都有看得见的怪。没有坐标的情况多常见，现在没有数据。

## status 滞后时刚死的怪（低 1）

`attackers_of`（`collector/record.py:324`）会采用最多 `keep_s` = 2 × poll_s + 1 = 3 秒前的 status（`collector/runner.py:807`）。某个队员的读取还没回来、status 读失败或者在退避时，用的就是上一份 status。刚被打死的怪会从所有 look 里消失（`alive: true` 把它滤掉），却还留在那份旧 status 里，变成 `seen: false`。探针 P3：坦克的锁定 A 在 2 码外死掉，坦克自己的 status 多列了它一轮：

```
r3 lock=A ended=['dead'] kills=1，threat 对 A 放 Sunder Armor（服务器回 already dead）
r4 no_target ended=['dead','dead'] kills=2
```

A 打的是 Owenheal 时（P3b），那一轮是 `hit` HOLD。每次最多浪费一个动作，服务器回"已死"后 `memory["dead"]` 就把它挡住。即使服务器接受了对尸体的 attack，最多也就是 3 秒的 status 加 3 秒的 `LOCK_GONE_S`。`kills` 记两次不影响行为，因为 `next_in_fight` 只看 `> 0`，但 `lock_ended` 会多一条 `dead`。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py` — `drop_dead` 只按 `memory["dead"]` 删怪；docstring。
- `decide/trees/tank.py` — `update_lock` 里的 `status_only` 锁定、`status_only`、`hidden_lock`，FAR_LOCK 的 `unseen` / `go_unseen` 行；docstring。
- `decide/trees/rogue.py`、`decide/trees/paladin.py` — 只改 docstring。
- `decide/notarget.py` — 新文件，没目标计时器。
- `decide/runner.py` — 每个守护一个 `notarget.Watch`，`no_target()` 在动作之后调用。
- `decide/tests/test_shared.py`、`test_second.py`、`test_tank.py`（Marks、FarLock 表顺序、新的 StatusOnly）、`test_party.py`（DeadMobs 换成 03:55 回放）、`test_flee.py`（ZeroHp）、`test_notarget.py`（新文件）。
- `decide/tests/mutations_hp0.py` — 46 条变异。
- `heal-guard-app/renderer/renderer.js` — 节点名 `unseen`、`no_target` 行的格式（「没目标」）；`heal-guard-app/test/check.js` 加了对应检查。
- `decide/README.md`、`决策树/Owentank-坦克-决策树.md`、`决策树/通用-决策流程.md` — 文档。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-hp0 diff 66b3d1a 203905d`。

</details>

## 复跑、live 工作树和部署说明

复跑都是一次一个进程，空闲优先级，TEMP/TMP 指向私有目录，`PYTHONDONTWRITEBYTECODE=1`：

- decide 全套：`python -m unittest discover -s decide/tests -t .`，1411 OK，106 秒。
- `mutations_hp0.py`：基线通过（8 个测试模块），46/46 杀死，复制出来的目录里没有 `__pycache__`。
- `check.js`：690 通过；3 条失败都因为 worktree 没有 `logs/`，读不到真实日志，属于环境问题，新加的合成检查全部通过。worker 报的真实日志 47,372 行没有复现。
- 离线探针：用 `decide/tests/test_tank.py` 的 Sim 复现了中 1（P1、P1b）和低 1（P3、P3b），脚本放在私有 TEMP 里，审查结束时已删除。
- `mutations_small2` 和 breath 没有复跑，不在这次的要求里。

live 工作树 `C:\Users\Administrator\Desktop\wow-formal-control`：HEAD 66b3d1a。2 个已修改：`common/config.json`、`lootplus/config.json`。15 个未跟踪：`decide/skills/*.json.bak` 5 个，`r1.json`–`r10.json` 10 个。和预期一致。没有在 live 工作树里创建文件，只读了它的日志和 `data/snapshot.json`。读的时候（05:00:27 UTC）队伍正在诺莫瑞根战斗。

部署（修完中 1、中 2 以后）：合并进 live main 之后，在两场战斗之间重启五个守护，因为 `shared.py` 和 `runner.py` 五个守护都加载。collector、common、longmove、loot+ 没有改，不用重启。控制台只改了 `renderer/renderer.js`（`main.js` 没动），重新加载控制台窗口就能看到「没目标」标签和 `unseen` 节点名。如果整个重启控制台应用，它的子进程守护也会跟着重启。`decide/config.json` 没有新开关，F1–F3 重启后当场生效。

VERDICT: NEEDS_CHANGES
