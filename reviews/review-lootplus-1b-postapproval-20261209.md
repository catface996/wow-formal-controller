# loot+ 1b 批准之后的两个提交：stop_all / kill_all、master looter、"没东西可拾"、walker 刚拾取的尸体、清理前现读

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff e2f1d02..11a7be9`（632efab、11a7be9，20 个文件），e2f1d02 是 34ef969 的批准审查（4 条低）。632efab 把那 4 条低改了：一键停止全部 / 结束全部带 `how`（`stop_all` / `kill_all`），loot+ 照退出那样停人，`stop` 行写是哪一个；`Walker.start()` 先处理残留的退出请求；master 下第一拾取人取配置的 `master_looter`（默认 Owentank）；start 行的 `free` 取计划用的数；X3 / X8 补了测试。11a7be9 落实 Supervisor msg_37f4bd51eda8 的三条：loot 回答"没东西可拾"时这具尸体对所有人关闭、不算错误；walker 10 秒内拾取过的尸体不进计划；清理前现读那个人的背包，再读 `quest_fresh_s` 内没读过的任务日志，铁律上限下的演练清理也读。

Watch for：一条中：别人回答"没东西可拾"后，尸体对所有人关闭，另一个人只有自己看得到的任务物品就丢了。同一个场景在 e2f1d02 上 Owenheal 会去捡到 Murloc Fin（中，代码和探针 confirmed，游戏里出现 likely）。四条低：自动轮在 walker 刚拾取的尸体上开出空计划，这场战斗唯一的自动轮就用掉了（低，confirmed）；四个人的任务日志在同一个 tick 回忙，就把 3 次重发额度用光，当场 fail closed（低，confirmed）；背包回复解析不出格子数时，演练清理悄悄退回 `party_items.json` 的旧背包（低，confirmed）；我自己做的 15 条变异有 12 条存活，其中 8 条是真缺口（低，confirmed）。

合并：lootplus-1b 合进 2d0ffcb 有一处冲突（`longmove/engine.py` 的 `_stop`，纯文本，两行就能解决）。按这个解决之后的临时合并上，五套测试和 check.js 全过。

**Verdict**: NEEDS_CHANGES

## High-level view

632efab 把 e2f1d02 的 4 条低都改了，我没找到新问题。三种退出走同一个 B 类停人（每人一次 `call_now_once`，一共 1 秒，用上一个 tick 的 view），只是 `stop` 行的 how 不同；只有 `exit` 会立刻写出还在等的 summary。master 下尸体归 `master_looter`，不再归 loot_owner。

第 1 条让一个人的回答关掉整具尸体。"nothing to loot" 只说明这一个人的拾取窗口空了，而 1.12 的任务物品只给接了任务的人看。改动前，同样的回复会照 5.2 派还看得到 can、有任务需要的人去捡；现在他们不再被派。

第 2 条只在计划时排除，`_auto_ok` 不排除，所以自动轮照样开。开出来计划是空的，而自动轮一场战斗只开一次，10 秒过后这具尸体不会再自动计划。尸体没有被永远藏起来：done 集合里没有它，按请求的轮次照样会捡。

第 3 条的读取不会让 tick 等待，也不会在战斗中或 longmove 走路时发出去。fail closed 有两个口子：忙的计数按整次清理共用，同一个 tick 里几个人都回忙就当场用光；背包读得到、解析不出时也没拦。两种情况的结果都偏保守（放弃尸体、零删除）。

实现者自己定的几点里，只有"10 秒只在计划时排除"我不同意，就是第 2 条。演练清理只在 live 轮里现读、mode dryrun 照旧零调用，这个窄读法对 1b 没有损失，因为 1b 是 mode live。

<details>
<summary>Issues (5)</summary>

1. **"没东西可拾"让另一个人的任务那份丢了**（中，confirmed）：`lootplus/runner.py:1659-1662`、`:1712-1724`（`_nothing` → `_close`），测试 `test_runner.py:1877` 把这条行为钉住了。改法请 Supervisor 定。我建议这样改：这种回答只算回答的人完了；第一拾取人的回答按空回复办（`first_done`，不写错误，不换人），之后照 5.2 派下一份记录里还看得到 can、有任务需要的人；之后的人的回答只结束他自己那份。要是保留"对所有人关闭"，就把丢掉任务那份写进设计 5.2，并补探针 P1 这条测试。
2. **自动轮被 walker 刚拾取的尸体用掉**（低，confirmed）：`runner.py:757` 的 `filter_corpses` 只给了 `self.done_ids`，`_begin`（`:819`）把这场战斗的自动轮记成已开。改法：`_auto_ok` 用 `set(self.done_ids) | set(self._walker_loots())`，让自动轮等这 10 秒过去再开；补"walker 4 秒前拾取过、Owenlight 还看得到 can，10 秒后自动轮计划它"的测试。README:86 那句"10 秒后的新一轮照常计划"才对自动轮也成立。
3. **同一个 tick 的几次忙用光 CLEAR_BUSY_TRIES**（低，confirmed）：`runner.py:1372-1374` 回 "wait" 后，任务日志循环（`:1422-1440`）接着读下一个人，忙的计数又是共用的。改法：一次忙就结束这个 tick 的读取（`return`），让 3 次真的落在之后的 tick；补两个人在同一个 tick 都回忙的测试。
4. **背包回复解析不出时没有 fail closed**（低，confirmed）：`runner.py:1420` 不检查 `pitems.inventory` 是否返回 None，`_clear_dry`（`:1341`）就把 None 当成"没读"，改用 `party_items.json` 的旧背包做计划，destroy 行写 `read: null`。改法：`:1420` 之后加 `if cl["inv"] is None: return end("背包读不到", "inv_unread")`；补 inventory 回 GameError（变异 Y1）和回复没有格子数两条测试。
5. **新路径的测试缺口**（低，confirmed）：我的变异里存活的 Y1（背包读失败就不做）、Y2 / Y3（回复有物品或剩余时不算"没东西"）、Y4（walker 出错的 loot 也记下）、Y7（自己那份的演练清理不关尸体）、Y8（每人每轮只做一次演练清理，不重读）、Y9（200 秒前的任务日志要重读）、Y14（非忙的任务日志错误当场 fail closed）。改法：各补一条测试，并加进 `mutations_run.py`。

</details>

<details>
<summary>Details</summary>

## 1. "没东西可拾"关掉整具尸体

`_loot` 有两处会走到 `_nothing`：错误文字匹配 `NOTHING_RE`（`runner.py:1645`），或者回复没有钱、物品、剩余、master_loot、roll，而 note 匹配（`:1660-1662`）。`_nothing` 不看这是第一拾取人还是之后的人，都会 `_close`（`:1724`）。`_close` 清空 `after`，删掉所有人排着的和正在做的这具尸体的任务，再把它放进 done 集合。

探针 P1（`%TEMP%\kiro-rv1bpa\probes\p_items.py`，假世界）的设置是：FFA，五个人都看得到 c1 的 can（1a 的常态）；只有 Owenheal 接了要 2000（Murloc Fin）的任务，第一次 loot 之后也只有他还看得到 can。第一拾取人按"最近的坦克一侧"选到 Owenlight，他的 loot 回 `note: "nothing to loot"`：

```
11a7be9  calls [('Owenlight','loot')]
         corpse [('Owenlight', nothing=True)]   run_done "没捡到东西"
e2f1d02  calls [('Owenlight','loot'), ('Owenheal','move_to'), ('Owenheal','loot')]
         Owenheal Murloc Fin（Q1 1→2/5）
```

之后的人也一样：`test_a_later_looter_s_nothing_to_loot_closes_the_corpse_to_the_rest`（`test_runner.py:1877`）直接断言，Owenheal 回答"没东西"之后，还看得到 can（"their own share"）的 Owenfrost 不再派。

这为什么会在游戏里出现（likely）：1.12 的拾取窗口按人给，任务物品只给接了任务的人看，所以一个人的窗口空了，说明不了别人的。第一拾取人在 FFA 下按 can 和"最近"选，而 can 分不出谁有任务那份：主工作树 `logs/lootplus.jsonl` 的 start 行一共列了 63 具尸体，62 具的 can 有 4 到 5 个人（54 具是 5 个人）。只有在掉落表已经学到这种怪单掉一份任务物品时，`drops` 规则才会把它给需要的人。证据那一侧，三天的 longmove 日志里 7 次 "nothing to loot" 都是 walker 一个人捡，其中 Bluegill Murloc、Dragonmaw Raider（12-07）和 Highland Strider（12-08）都是 Owentank 自己 5 到 6 分钟前捡过的；Cursed 尸体是五个人都空。这几次都没有"别人还有一份"的情况，证明不了"一个人空就是大家空"。

round robin 和 "already looted" 那一支：日志里 loot 的错误只有 6 次 `bag_full`，从没出现过 "already looted" / "been looted"。唯一一份 round robin 回复（Dragonmaw Raider，12-07 23:20:07）把留给轮到的人的物品放在 `remaining` 里（`Silk Cloth x2 (round_robin)`），而边界条件排除了带 remaining 的回复。round robin 下误关要一份既没有 remaining、又带这种 note 的回复，日志里没见过，我不列为问题。

建议的改法保住了 Supervisor 要的两点：不算错误，不换第一拾取人。对 Cursed 那种五人都空的尸体，多出来的调用只落在下一份记录里还看得到 can、有任务需要（`after_looters` 的 `nd`）的人身上。

## 2. walker 刚拾取的尸体：只在计划时排除

`_plan`（`runner.py:910-914`）把 `_walker_loots()` 并进 `done_ids`。walker 一侧（`engine.py:1475` 的 `finally`、`recent_loots`）只保留 60 秒，读到的 id 也不进 loot+ 自己的 done 集合，所以尸体不会被永远藏起来。缺口在自动轮：`_auto_ok`（`:757`）用的是不排除的 `filter_corpses`，`_begin`（`:819`）一开轮就把 `auto_seq` 设成 `fight_seq`，而自动轮一场战斗只开一次（`:741`）。

探针 P5 的设置：auto 开，walker 在脱战第 4 秒拾取 c1（Owentank 包满，Owenlight 还看得到 can）。

```
start  [(1, 'auto', tasks [], longmove_looted ['c1'])]
stop   [(1, 'done', '没有尸体')]
之后 40 秒：没有第二次自动轮，零调用；c1 的 can 仍是 ['Owenlight']
按请求开一轮：Owenlight loot c1
```

e2f1d02 上，同一个场景是自动轮直接派 Owenlight 去捡，这正是 1a 第 1 轮的重复计划问题。Supervisor 要的排除是对的，只是该放在自动轮开始之前。README:86 写的是"10 秒后的新一轮照常计划（walker 包满留下的东西 loot+ 可以派别人捡）"，对按请求的轮次和下一场战斗成立，对这场战斗的自动轮不成立。

## 3. 清理前现读

先回答 tick 和时机的问题。读取都走 `_call`（tick 预算 `tick_budget_s` 1.5，pace，`call_once`），Deferred、held、超预算都留到下一个 tick（`_clear_read`，`runner.py:1362-1375`）。探针 P9 里每次调用 0.5 秒：一个 tick 读 3 次，别人这个 tick 的动作 3 次超预算，顺延一个 tick，读取两个 tick 读完，不会卡住。P10：读取中途有人开打，下一个 tick 先按 A 类结束这一轮，之后零调用。loot+ 自己的轮次在 walker 出发时按 A 类结束（"longmove start"），委托轮读取时 walker 停在拾取阶段等它，所以不会在 longmove 走路时读。

**忙的计数**（Issue 3）。`cl["busy"]` 是整次清理共用的，任务日志循环收到 "wait" 后接着读下一个人。探针 P6：五个人的任务日志都超过 120 秒，服务器对前四个人的 quest_log 回 `server busy`：

```
tick 1: inventory(Owenlight), quest_log ×4（Owentank 1、Owenlight 2、Owenheal 3、Owenfrost → 第 4 次 fail）
skip   ('Owenlight', 'quests_unread', 'Owenfrost 的任务日志读不到：quest_log: server busy (sidecar)')
```

一次重发都没有，同一个 tick 就 fail closed 了。忙是整个服务器的状态，多半成片出现。结果和退避那条路一样（不出演练计划，尸体放弃），所以是低。但 docstring 和 commit 写的"busy 在之后的 tick 再发，最多 3 次"，在多人读取时不成立。现有测试（`test_runner.py:1999`）只让一个人回忙。

**背包读得到、解析不出**（Issue 4）。`pitems.inventory` 在回复不是 dict 或者没有 `slots_free` / `slots_total` 时返回 None（`collector/party_items.py:52-58`）。`_clear_step` 只对 "fail" 写 `inv_unread`，None 照样存进 `cl["inv"]`，演练计划时 `_clear_dry` 把它当"整轮演练、没读"。探针 P7：回复 `{"items": []}` 和一段纯文字时，destroy 行都从 `party_items.json` 的旧背包出（slot 4，`read: null`），没有 `inv_unread`。任务日志那一侧对 None 是 fail closed 的（`quests_unread`），两边不一致。live 清理（现在封顶走不到）在 `bags.clear_plan` 里会因为"背包读不到"停下，不受影响。

**变异暴露的其余缺口**（Issue 5）。Y7 把每次清理的 `first` 都设成 True：之后的人包满时，演练清理会关掉整具尸体，而不是只跳过他自己那份，没有测试发现。Y8 去掉 `_room` 里的 `dry_cleared` 判断：同一个人这一轮第二个任务又读一遍背包和任务日志（`_clear_dry` 自己的判断让第二次不出计划），也没有测试发现。Y14 让任何错误都按忙重发：非忙的 quest_log 错误要过 3 个 tick 才 fail closed，同样没被发现。

## 4. 实现者自己定的几点

kill_all 单独一个 how：同意。停人一样，日志能分清是哪个按钮。结束全部也会杀模块 2，等模块 2 放开的 summary 最多再等 `ESCORT_WATCH_S`（15 秒）就写出。

master_looter 只查非空字符串：1b 可以接受。master 在大陆上只能经回复核对出现，写错名字的后果（每具尸体"拾取者 X 不在队伍里"，`plan.py:371`）README 也写明了。第三阶段放开副本之前，可以顺手在 `config.parse`（`config.py:168-172`）里限制成五人之一。

master_checked 为 false 只记日志：同意。它是设计 8.1 给 1b 列的观察项，改判断之前要先看数据。

"演练也读"只用于 live 轮里铁律封顶的演练清理，mode dryrun 仍然零调用：对 1b 没有损失。1b 是 mode live，1b 里所有的清理都是这种封顶的演练清理，都会现读；整轮演练 `read: null` 有测试（`test_runner.py:2023`）钉住。要提醒的是另一件事：有了"先换人再清理"，这种清理只在没有别人能捡时才出现，所以 1b 攒 Supervisor 要的 30 条 counted 演练计划会很慢。这是换人规则带来的，和这里对"读"的窄读法无关。

退避中跳过演练清理、不用旧数据计划：同意。这是 fail closed，`skip` 行带 `key: backoff`、`dry_run: true`，次数还数得出来。

一次只清理一个人：同意。等着的人不受 `corpse_s` 限制（`_room` 在那个检查之前就返回），只受 `run_max_s`（60 秒）限制，一次清理要 2 到 3 个 tick。

背包每次都现读：同意，这就是 Supervisor 的原话。

10 秒只在计划时排除：不同意，见第 2 节。

## 5. 合并到 2d0ffcb

`git merge-tree --write-tree 2d0ffcb lootplus-1b` 退出码 1，树 `4365d805`，只有一处冲突：`longmove/engine.py` 的 `_stop`。2d0ffcb（W5）把签名改成 `_stop(self, why, split=False, halt_at=None, air_from=None)`，加了一行 docstring；lootplus-1b 在函数开头加了 `if self.exit_req: self._lp_exit()`，这两行来自 34ef969，不在这次审查的范围里。解决方法是保留 2d0ffcb 的签名和 docstring，后面接 lootplus-1b 的两行，`_lp_exit` 仍在 `_halt_main` 之前。heal-guard-app 的 renderer.js、check.js 和 longmove 的 README、http.py、test_http.py 都自动合并成功。

## 6. 测试和变异

环境变量 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，副本都在 `%TEMP%\kiro-rv1bpa`。11a7be9（`head`）：lootplus 305、longmove 372、collector 280、decide 1142、common 160，全部 OK。临时合并（`merge`）：lootplus 305、longmove 440、collector 280、decide 1187、common 160，全部 OK。check.js 跑的时候，`logs` 用 junction 临时指向主工作树的 `logs`（只读），跑完就 `rmdir`。head 是 127,026 条通过、0 失败，真实日志 59,392 行、0 行没有格式；merge 是 127,066 条通过、0 失败（59,398 行）。

真错误的自动 off（探针 `p_autooff.py`）：`_tick` 连续 3 次抛异常，或者 `_loot` 抛异常，在 e2f1d02 和 11a7be9 上都在第 3 次变 off，各写一行 `auto_off`；"auto off after 3" 这条变异也被杀了。`test_such_answers_never_turn_loot_plus_off`（`test_runner.py:1908`）里关于错误数和 auto_off 的断言在 e2f1d02 上也成立，因为 loot 的错误本来就只写 `corpse ok:false`，从来不算 tick 出错。第 1 条真正改变的是"不换第一拾取人、不写失败行"，这一点由 S1 的变异守着。

两张表都全量跑了。`mutations_run.py` 196 条全部被杀：15 条以 `errors=` 被杀，都跑满了目标测试（lp 305、host 29、live 23）；"_send: the wait outside the lock" 超时，按驱动的规则算被杀，是之前就有的那条。`mutations.py` 162 条全部被杀。输出在 `%TEMP%\kiro-rv1bpa\mut-run.txt`、`mut-unit.txt`。我自己的 15 条（`probes\mut_extra.py`，用 `mutations_run.py` 同一套临时副本）里 3 条被杀（Y6 master_checked 为 false、Y12 start 行只列记录里的尸体、Y13 how 默认是 exit），12 条存活。存活的 Y1、Y2、Y3、Y4、Y7、Y8、Y9、Y14 是 Issue 5；Y5（两份新鲜任务日志取较新的）、Y10（大小写）、Y11（`_nothing` 里的 `first_done`）、Y15（`_short` 对已关闭尸体的判断）在现有路径里和原代码等价，或者只差日志。

</details>

<details>
<summary>File map</summary>

- `heal-guard-app/main.js`：`longmoveStop(how)`，退出 / 一键停止全部 / 结束全部分别发 exit、stop_all、kill_all。
- `heal-guard-app/renderer/renderer.js`：`LOOT_HOW` 加 stop_all、kill_all。
- `heal-guard-app/test/check.js`：两种请求体和三种 stop 行的用例。
- `longmove/http.py`：stop 的 `how`（`EXIT_HOWS`，必须和 exit true 一起）。
- `longmove/engine.py`：`EXIT_HOWS`、`exit_req` 存 how、`start()` 先 `_lp_exit`、`loot_seen` / `recent_loots`。
- `longmove/README.md`、`lootplus/README.md`、`docs/design-loot-plus-20261209.md`：how、master looter、第 1 到 3 条、8.1 的 1b 观察项、附录 B。
- `longmove/tests/test_http.py`、`test_lootplus_host.py`：how 的 400、start 先停、真 walker 带真 Looter 的 1a 重现。
- `lootplus/config.py`、`config.json`：`master_looter`。
- `lootplus/plan.py`：`corpse_owner`、`MASTER`、`rule: master`。
- `lootplus/runner.py`：`EXIT_HOWS` 的停人、`NOTHING_RE` / `_nothing`、`_walker_loots`、清理的 inv → quests → plan 流程（`_clear_read`、`_fresh_quests`、`_short`）、`master_checked`、`dry_reads`。
- `lootplus/tests/*`：`Supervisor37f4`、X3 / X8、R1b、G1–G4、S1–S3；`world.py` 的 inventory / quest_log 回复。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff e2f1d02..11a7be9`。探针在 `%TEMP%\kiro-rv1bpa\probes\`（`p_items.py` 的 P1、P1b、P5、P6、P6b、P7、P9、P10，`p_autooff.py`，`mut_extra.py`），副本有 `base`（e2f1d02）、`head`（11a7be9）、`merge`（4365d805 加上冲突解决，只改这一处）。审查期间没有调游戏服务器、MCP wow 工具、`events`，也没碰 8771 / 8772；只读了主工作树的 `logs/`，没有写，也没有动任何工作树。

</details>

VERDICT: NEEDS_CHANGES
