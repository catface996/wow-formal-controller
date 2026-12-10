# loot+ 开 1b 之前的小批次：控制台退出按 B 类、拾取方式取配置、FFA 按 can 选第一拾取人、先换人再清理

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 27d8975 34ef969`（一个提交，19 个文件），落实 Supervisor msg_2aae0b91473f、msg_ab00ff1adf06、msg_bba252347100 和复审 review-lootplus-code-followup-20261209 的 4 条。控制台退出、一键停止全部、结束全部改发 `POST /api/longmove/stop {"exit": true}`，walker 处理这个停止时先 `looter.stop("exit", halt=True)`，再停主力。拾取方式不再从 loot_owner 推断，改取 `lootplus/config.json` 的 `loot_method`，live 时用每份 loot 回复核对。FFA 下第一拾取人只从看得到 can 的人里选，按"空格够 → 读不到 → 不够"三档排；到尸体前空格不够先换人，没人能换才清理。复审的 3 条低都改了。铁律上限和各种零调用在这些改动后仍成立；控制台的请求体经真实的 Node 请求到了真实的 `longmove/http.py`；mode off 时退出的调用和事件和改动前逐个相同。

Watch for：没有高、中问题。4 条低：`Walker.start` 不清 `exit_req`，一键停止全部之后紧接着开始的行程，会把这趟里下一次普通停止当成退出（低，confirmed）；回复显示不是 FFA 之后，重选仍把 loot_owner（1a 已证明是"打第一下的人"）当尸体的主人（低，likely）；start 行的 `free` 是记录的读数，计划用的是扣掉 loot+ 让他拿过的东西之后的数（低，confirmed）；FFA 换人时"不按 loot_owner 关尸体"和"换人用 runner 的空格"两条规则没有测试（低，confirmed）。

**Verdict**: APPROVED

## High-level view

控制台退出的停止请求现在带 `exit`。`longmove/http.py` 只收布尔值，别的值回 400；`Walker.request_stop(exit=True)` 记下 `exit_req`，walker 下一个 tick 在 `_stop` 里先停 loot+ 派出去的人（B 类，每人一次 `call_now_once`，一共 1 秒，用上一个 tick 的 view），再停主力；walker 没在走时，下一个 tick 也先这样停 loot+ 自己的一轮。控制台回 stopping 后等 1.5 秒才写 stop 文件、再等 3 秒才杀进程，正常情况下 loot+ 的人和主力都在约 2 秒内停完，`shutdown` 时 loot+ 已经没有在跑的一轮。缺口是 `exit_req` 只在 `_stop` 和空闲的 tick 里清掉，`start()` 不清。

拾取方式一轮开始时按主力的地图从配置取：0 / 1 算 continent（默认 free_for_all），其余算 instance（默认 master）。`_main_reason` 本来就拒绝主力不在 0 / 1 上的轮，所以 instance 这一支现在走不到，master 只会经回复核对出现。核对是单向的：能从 FFA 看出别的方式，看不出"其实是 FFA"。核对出不一致时写 method 行，这一轮改按回复的方式，还没出发的第一拾取人重选；新方式下第一拾取人是 loot_owner，这条前提和 1a 的发现相矛盾。

FFA 下第一拾取人不再看 loot_owner。1a 日志里每具尸体的 can 都列了 4 到 5 个人，所以 STV 场景（Owentank 包满、loot_owner 是他）里，计划直接选空格够的 Owenlight 或 Owenblade，Owentank 不清理。到尸体前空格变得不够时，先换一个看得到 can、不用清理的人；没有就为他演练清理并放弃这具尸体。master 下尸体归 loot_owner，空格不够只为他本人演练清理，然后关闭。

清理和蓝色及以上拾取绑定的分配仍封顶 dryrun；新加的换人、放弃和"等 item_info 时一轮结束"的 manual 都只写本机日志，不发调用。

五套测试、route 和 check.js 在 34ef969 的副本里全过。这一批新增和改写的 50 条变异我全部重跑，都是在跑满目标测试后断言失败被杀的；我另做的 11 条里有 2 条是真的测试缺口。

<details>
<summary>Issues (4)</summary>

1. **一键停止全部后紧接着的 start 留下 exit_req**（低，confirmed）：`longmove/engine.py:1033` 设 `exit_req`，只在 `:1058`（空闲 tick）和 `:1611`（`_stop`）消费；`start()`（`:951-1002`）只清 `stop_req`。场景：walker 空闲、loot+ 在跑自己的一轮时按一键停止全部，下一个 tick 之前执行者发了 start：loot+ 的那一轮按 A 类（"longmove start"）结束，没人被停；这趟移动之后任何一次 `_stop`（普通停止、危险、读不到、死人）都多做一次 `looter.stop("exit", halt=True)`，stop 行写 `how exit`。改法：`start()` 开头 `if self.exit_req: self._lp_exit()`，再照旧 `looter.stop("longmove start")`；补一条"空闲时 exit 请求 → start → 普通停止"的测试，断言 loot+ 只收到一次 exit。
2. **非 FFA 下仍把 loot_owner 当尸体的主人**（低，likely）：`lootplus/plan.py:366-372`、`lootplus/runner.py:1187-1190`、`_repick`（`:1208-1221`）。场景：配置 FFA，Owenlight 捡 c1 的回复带 master_loot，这一轮改按 master；c2 的 loot_owner 是打了第一下的 Owenfrost（包满），c2 重选给他，演练清理后关闭，Owentank 从没被考虑。改法：1b 里回复显示大陆上不是 FFA 时只写 method 行、不再新派第一拾取人，已经在走的照旧；或者 master 下第一拾取人取 master looter（Owentank），不取 loot_owner。第三阶段放开 `_main_reason`（`runner.py:647-656`）的 0 / 1 限制之前，先在服务器上核实 master / round robin 下 look 的 loot_owner 指谁，并重新考虑"地图读不到算 instance"（`config.py:194-198`）。
3. **start 行的空格和计划用的不一致**（低，confirmed）：`runner.py:904` 写记录的 `plan._free(...)`，计划用的是 `_free_all(rec2)`（`:883-884`）。场景：`test_the_plan_counts_what_loot_plus_made_him_take` 的第二轮，start 行写 Owenlight 2 格，任务给了 Owenblade；1b 靠日志复盘选人时会误判。改法：start 行写 `_free_all(rec2)`，或者两个都写（`free` 和 `free_now`）。
4. **FFA 换人的两条规则没有测试**（低，confirmed）：X3 把 `runner.py:1187` 的 FFA 分支也取 loot_owner，X8 把 `:1196` 的 `free=self._free_all(rec)` 改成 None，288 条测试都全过。改法：补两条测试，并加进 `mutations_run.py`：计划时 Owentank 有空格、到尸体前不够换给 Owenlight、Owenlight 的 loot 失败，尸体换给第三个人而不关闭；换人的候选人记录里 2 格、runner 算 1 格时不选他。

</details>

<details>
<summary>Details</summary>

## 1. 控制台退出：exit 标记走到 walker，再到 loot+

```
控制台（main.js:287 一键停止全部 / :334 结束全部 / :440 退出）
  longmoveStop(true)：POST /api/longmove/stop  body {"exit":true}
        │
        ▼
http.py:277-282  exit 必须是 bool（否则 400）→ walker.request_stop(exit=True)
        │                      exit_req = True；moving → stop_req，回 stopping（控制台等 1.5 秒）
        ▼
walker 下一个 tick（≤ 1 秒）
  moving：stop_req → _stop → _lp_exit（engine.py:1609-1611）→ looter.stop("exit", halt=True)：B，1 秒
                          → _halt_main（停主力）→ _end → _lp_end("longmove stop")：loot+ 已经没有一轮
  空闲：tick 的空闲分支（engine.py:1055-1058）→ _lp_exit → 停 loot+ 自己的一轮（api / auto）
        │
        ▼
控制台写 logs/longmove.stop → shutdown：looter.stop("exit") 什么都不发 → stop_or_abort → flush
```

我用真实的 Node `http.request`（照抄 `longmoveStop` 的写法）打真实的 `longmove.http.make_server`（假 walker，127.0.0.1 临时端口）：`req.end('{"exit":true}')` 时 Node 自己带 Content-Length，服务端收到 `("stop", "exit")`；`{}` 和不带参数各收到一次普通的 `("stop",)`。check.js 用假 http，只能证明控制台发了什么，这个探针补上了线上那一段。

时间上，walker 的 tick 最多晚 1 秒，loot+ 的停人正常远小于 1 秒，然后才是 `_halt_main`，都在控制台写 stop 文件（1.5 秒）和 taskkill（再 3 秒）之前。重连的最坏情况（每次 socket 操作各一个剩余时间，README 已写明）下主力的停下可能推到 5 秒左右；这时 walker 正在等 loot+，主力最多还在走一步 10 码的陪走。结束全部的 `CIM_FILTER` 只认 collector / common / decide / teamfight，不杀 longmove 服务，B 类停人不会被 taskkill 截断。

mode off：一趟移动中途分别发 `request_stop(exit=True)` 和 `request_stop()`，再 `shutdown`。没有 loot+、loot+ 为 off 两种情况下，四种组合之后的调用都是 Owentank、Owenheal 各一条 move_to，事件都是 `halt`、`loot_done`、`stop`，`logs/lootplus.jsonl` 只有启动时那一行 config。

`exit_req` 的缺口（Issue 1）：探针里 walker 空闲时 `request_stop(exit=True)`，下一个 tick 之前 `start()`；走了 5 个 tick 标记还在；之后一次普通的 `request_stop()`，loot+ 收到 `('stop', 'longmove start', False)`、`('stop', 'exit', True)`。一键停止全部本来要对 loot+ 自己那一轮做的 B 类停人，被 start 的 A 类顶掉了，之后这趟移动的停止又多了一次退出式停人。触发窗口只有一个 tick（≤ 1 秒），错的方向是多停人，所以是低。

## 2. 拾取方式：配置、回复核对、中途重选

`config.loot_method`（`config.py:194-198`）把 0 / 1 算 continent，排除 True / False，读不到（None）算 instance。`_begin`（`runner.py:812`）按主力这份记录的地图取一次，start 行写 `method`、`method_from: config`、`method_place`。`_refuse` 最后一步的 `_main_reason`（`runner.py:647-656`）拒绝主力不在 0 / 1 上的轮，所以现在每一轮的 place 都是 continent；instance 的 master 和"读不到算 instance"要等第三阶段放开这一条才会用到。

`plan.reply_method`（`plan.py:413-425`）从一份回复看出 master（master_loot）、group（rolling）、round_robin（剩余里有 round_robin）。`method_conflict`（`plan.py:428-436`）不把配置的方式下本来就会出现的算作不一致：round robin 剩余在 group / need_before_greed / master 下（阈值以下），roll 在 need_before_greed 下。这是实现者定的，我同意，也有测试守着（我的 X20 把 need_before_greed 从 group 一栏去掉，被杀）。核对是单向的：配置写别的方式、队伍其实是 FFA 时，FFA 的回复什么都不显示，永远发现不了。现在大陆上配置是 FFA，碰不到这个方向。

不一致时（`runner.py:1580-1592`）写 method 行（`why`、`method`、`config`、`place`，第二次改变时还有 `was`），`run["method"]` 改成回复的，`_repick` 把还在队列里的第一拾取人按新方式重选。已经在走的不收回，也是实现者定的：master 下谁都能打开尸体，round robin 下他的 loot 最多被拒，被拒就按 7.4 换人，我同意。

新方式下的选人有一个前提问题（Issue 2）。`plan.first_looter`（`plan.py:366-372`）和 `_pick_first`（`runner.py:1187-1190`）在非 FFA 下都把记录的 loot_owner 当成尸体的主人，他试过就关尸体。1a 的发现是 loot_owner 是打第一下的人，FFA 下也有；没有理由认为它在 master 下就是 master looter、在 round robin 下就是轮到的人。探针 3b：配置 FFA，Owenlight 捡 c1 的回复带 master_loot，这一轮改按 master；c2 的 loot_owner 是 Owenfrost（打了第一下，包满），c2 重选给 Owenfrost，演练清理后关闭（"包满，清理只演练：尸体归 Owenfrost"），本该当 master looter 的 Owentank 从没被考虑。loot_owner 换成 Owentank（包满）也是关闭。后果是少捡、多一条演练清理记录，不碰铁律，没有多余的调用；1b 里只有队伍在大陆上真的不是 FFA 时才会走到。

## 3. FFA 第一拾取人和"先换人再清理"

`first_looter` 的新排序（`plan.py:375-397`）：在看得到 can、没有 `_looter_reason` 的人里先分三档（读得到且 ≥ `min_free` 为 0，读不到为 1，不够为 2），再比规则（单份任务物品在前，最近的在后），再比坦克一侧在 Owenheal / Owenfrost 之前、距离、队伍顺序。空格用 runner 的 `_free_all`。1a 日志（主工作树 `logs/lootplus.jsonl`，13:07 到 15:15，只读）里 24 次 start 的 method 都是 `not_free_for_all`，33 次 corpse 都是 `rule: owner`，每具尸体的 can 都列了 4 到 5 个人，25 条演练 destroy 是 Owentank 22、Owenfrost 3。12.6 写的"到 14:28 一共 16 轮、19 次 corpse、13 次是包满的 Owentank"按 14:28 截止数是对的；任务描述里的 13 次 / 12 次是更早的快照。

用 `lootplus/tests/world.py` 的假世界、按 1a 的空格（Owentank 0、Owenlight 4、Owenheal 13、Owenfrost 0、Owenblade 9）、loot_owner 都是 Owentank 跑的结果：

```
所有人看得到 can                       → Owenblade（最近的坦克一侧，空格够），一次 loot，没有 destroy 行
只有 Owentank、Owenheal 看得到          → Owenheal，Owentank 陪走（两条 move_to），一次 loot
只有 Owentank 看得到                    → 演练清理（背包读不到：skip），尸体放弃："包满，清理只演练：没有空格够的人能捡"
Owenlight 2 格、Owenblade 0 格，两具尸体 → c1 给 Owenlight（拿了一件新物品，剩 1 格）；c2 到尸体前"包满：换成 Owenheal（先换人再清理）"
配置 continent: master                 → c1 归 Owentank：演练清理后关闭"…：尸体归 Owentank"；c2 归 Owenheal：他捡
```

`Before1b` 的测试也覆盖了 STV 的 live 和 dryrun、master 配置、到尸体前换人、bags_full 只派看得到 can 的人、round robin 回复后的重选。

实现者定的两点我都同意。空格读不到的人排在够的后面、不够的前面：`_room` 对读不到的人本来就直接放行、不清理，算"不用清理"是一致的。清理只演练时直接放弃这具尸体：旧代码演练后 `_refirst`，能选到的只有不用清理的人或另一个空格不够、再演练一次的人；新代码的 `max_tier=1` 换人已经先试了前一种，放弃只是省掉后一种无用的演练。差别只在到尸体时这份记录里没有这具尸体（`x` 为 None）：旧代码等下一份有它的记录，新代码直接放弃。任务只在这个人自己有 corpse_view 的记录里才出队，他又在 30 码内，这种情况很少。

Issue 4 的两条变异都在这一节。X3 让 FFA 下 `_pick_first` 也取 loot_owner：计划时 Owentank 有空格被选上，到尸体前不够换给 Owenlight（Owentank 进了 tried），Owenlight 的 loot 又失败，变异后的代码会以"尸体归 Owentank（free_for_all）"关掉尸体，而不是换给第三个人。X8 让换人和重选用记录的空格，候选人可能是 loot+ 刚让他拿满的人，到尸体前再换一次。

## 4. 铁律上限和零调用

清理的级别仍由 `config.effective(cfg, "clear")` 给出，`IRREVERSIBLE_CAP` 下最高 dryrun，"11.4: clearing capped" 这条变异被杀；蓝色及以上拾取绑定的分配路径没动；所有探针场景里 `destroy_item` 都是 0 条。`_leftover_unjudged`（`runner.py:1656-1668`）在 `_end` 里对 A 类、B 类、超时、exit 都写 manual 并关尸体，只读本机记录、写日志，`_suggest` 只在内存里算建议人。退出走 `_lp_exit` 时，`_end` 仍先看现读记录的 `_a_now`，上一个 tick 之后才开打的照样按 A 类零调用。

## 5. 测试和变异

副本是 `%TEMP%\kiro-rv1b\head`（`git archive 34ef969`），环境变量 `PYTHONIOENCODING=utf-8`、`PYTHONDONTWRITEBYTECODE=1`：lootplus 288、longmove 368、collector 280、common 160、decide 1142、route 16 全部 OK；另一份换上主工作树未提交的 `route/`（只读复制），longmove 368、route 30 全部 OK。check.js 在副本里跑，`heal-guard-app\node_modules` 和 `logs` 用 junction 指向主工作树同名目录，跑完用 `rmdir` 删掉：104,521 条通过，0 失败，真实日志 49,589 行，0 行没有格式。

两张表里这一批新增和改写的 50 条（`mutations.py` 20 条：first looter 7 条、12.6 13 条；`mutations_run.py` 30 条：F1–F5 27 条，加改写的 "closed corpse (what a loot left is capped)"、"11.4: clearing capped"、"12: start: the loot method"），我用自己的驱动 `%TEMP%\kiro-rv1b\mutdrive.py` 重跑：从副本导入两张表，在另一份副本上逐条替换（原文必须正好出现一次），每次删 `__pycache__`，finally 写回原字节。50 条全部被杀，0 条原文对不上，都是跑满目标测试（lp 288、host 26、api 27）后断言失败。实现者自己的全表结果在 `%TEMP%\lp1b\mut-run.txt`（151/151）和 `mut-unit.txt`（157/157），基线和我的一致；其中 21 条以 `errors=` 被杀，都是跑满测试、断言前取值出错，不是语法或导入错误。

我另做的 11 条：X11（`_lp_exit` 挪到 `_halt_main` 之后）、X14（`_repick` 只删不重选）、X20、X30（换人后不放掉原来的任务）被杀；X3、X8 存活，是 Issue 4；X1（`_repick` 的 `busy` 改成空集）、X18（非 FFA 下 can 为空时不选 owner）、X32（非 FFA 也试换人）存活，但在现有路径里和原代码等价；X33（bags_full 用记录的空格）存活，是改动前就有的；X31（未知物品也给建议人）存活，只影响 manual 行的 `suggest`。

## 6. 实现者自己定的其余几点

"结束全部"也带 exit：同意。它紧接着杀采集器和守护，委托轮剩下的人没人看着，而 longmove 服务不在它的 kill 列表里，B 类停人做得完。walker 没在走时也停 loot+ 自己的一轮：同意，一键停止全部不写 longmove 的 stop 文件，`shutdown` 不会跑。这时 stop 行写 `how exit`，Supervisor 已经说会单独改成 `stop_all`。

</details>

<details>
<summary>File map</summary>

- `heal-guard-app/main.js`：`longmoveStop(exit)`，退出、一键停止全部、结束全部发 `{"exit":true}`。
- `heal-guard-app/renderer/renderer.js`：method 行认 `master_loot`。
- `heal-guard-app/test/check.js`：假 http 记请求体；before-quit、stop all、kill all 三处断言 exit；method、skip、manual 新行的用例。
- `longmove/http.py`：`POST /api/longmove/stop` 收 `exit`（布尔，否则 400）。
- `longmove/engine.py`：`exit_req`、`request_stop(exit)`、`_lp_exit`；`_stop` 和空闲 tick 先停 loot+。
- `longmove/README.md`、`lootplus/README.md`：控制台退出、重连耗时、拾取方式、先换人再清理。
- `longmove/tests/test_http.py`、`test_lootplus_host.py`：exit 字段；按控制台顺序（假 looter、真 Looter）的测试。
- `lootplus/config.py`、`config.json`：`loot_method` 的解析、默认值、`loot_method(cfg, map)`。
- `lootplus/plan.py`：`first_looter(method, free, max_tier)` 的三档排序；`reply_method`、`SHOWN_UNDER`、`method_conflict`；`plan_run` 传方式和空格。
- `lootplus/runner.py`：run 的 method 字段；`_pick_first(max_tier)`、`_repick`、`_free_all`；`_room` 先换人再清理、演练时放弃；`_loot` 的回复核对；`_close_capped`、`_leftover_unjudged`；`_bags_full` 只派看得到 can 的人；删掉 `_method_of`。
- `lootplus/tests/*`：`Before1b` 等新测试；两张变异表扩到 157 / 151 条。
- `docs/design-loot-plus-20261209.md`：12.6，2.2 / 3.3 / 7.4 / 附录 A / 第 9 节的退出顺序，3.8 / 5.2 / 5.3 的提示。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff 27d8975 34ef969`。探针在 `%TEMP%\kiro-rv1b\probes\`（`p_node_body.py`、`p_exit.py`、`p_stv.py`），变异输出在 `%TEMP%\kiro-rv1b\mut-table.txt`、`mut-extra.txt`。审查期间没有调游戏服务器、`events` 和 8771 / 8772，没有重启进程；只读了主工作树的 `logs/`、`heal-guard-app/node_modules` 和 `route/`，没有写。

</details>

VERDICT: APPROVED
