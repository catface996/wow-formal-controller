# loot+ 1b 修正轮："没东西可拾"只结束回答的人、自动轮等过 walker 的 10 秒、清理读取的忙按每份读取计、背包回复没有格子数时 fail closed

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff f200389..13c6e5e`。fc26b59 把 main 2d0ffcb 合进 lootplus-1b；13c6e5e 是 review-lootplus-1b-postapproval-20261209（1 条中、4 条低）的修正轮，按 Supervisor msg_a8e7402cd2e4 改。上一轮的 5 条都改了：第一拾取人回答"没东西可拾"按空回复办，之后的人照 5.2 去捡；`_auto_ok` 也排除 walker 10 秒内拾取过的尸体；清理读取的忙按（谁, 哪种调用）各自最多重发 3 次；背包回复没有格子数时写 `inv_unread`；Y1–Y4、Y7–Y9、Y14 有了测试，也进了 `mutations_run.py`。fc26b59 的冲突解决和 commit 说明一致，和两个父提交的 trial merge 只差 `_stop` 那一处。

Watch for：一条中，来自 Supervisor msg_59bd0d12fb76（Q1387 的 Centaur Ear 每具尸体只掉一个，只给第一个拾取的人）。5.2 的"之后的人"假设每个还看得到 can 的人都有自己那份：五个人现在各有 20 到 22 条没完成的收集目标，"需要非空"这个条件从来拦不住人，单掉的知识也不用来拦人，所以派不派只看 can，之后的人的空回复也不进掉落表（代码和探针 confirmed）。Ear 被拿走以后别人的 can 还亮不亮没有实测；亮着的话，另外四个人每具 Kolkar 尸体都要走过去 loot 一次（possible，1b 先量）。修正轮让第一拾取人回答"没东西可拾"之后也这样派。三条低：单掉物品让之后的人的清理按 `quest` 目的算，演练计划写成 counted（confirmed，同样要 can 还亮）；have/need 用一份快照，一轮里同一种怪的单掉物品全给同一个人（confirmed）；我加的变异有 3 条真缺口存活，其中 Z9 在 can 不消失的世界里会让一具尸体被派 175 次 loot，直到 60 秒超时（confirmed）。

合并：lootplus-1b 合进 b14080a 有两处冲突，都在 `longmove/engine.py`（常量块、`_stop` 的签名），都是纯文本冲突。按下面的做法解决后，六套测试和 check.js 全过。

**Verdict**: NEEDS_CHANGES

## High-level view

"没东西可拾"现在和空回复走同一条路。FFA、master、group、round robin 四种方式下，有任务需要、还看得到 can 的人都会去捡（探针 confirmed），别人的一句"没东西"不再让他丢掉自己的任务物品。没有循环：之后的人的集合只减不加，can 一直亮着时每人也只 loot 一次；但这条性质没有测试钉住（Issue 4）。同一个人 loot 同一具尸体两次，只发生在他作为第一拾取人那次 loot 出错或丢了回答之后，空回复的路上以前就是这样，最多一次。

单掉物品的问题出在 5.2 的前提。`after_looters` 认为"之后还看得到 can 的人身上有他自己那份"，"需要"只看他任务日志里有没有没完成的收集目标，不看这种怪掉不掉；五个人的"需要"从来不空，所以派不派人只看 can。can 准的话，13c6e5e 对 Centaur Ear 只发 2 次调用；can 还亮的话，一具尸体多出 4 次走路和 4 次 loot，每具都重复，因为之后的人的空回复不进掉落表。can 在物品拿走之后亮不亮，现在的日志定不下来，1b 要先量。修正轮把同样的派法扩到了第一拾取人回答"没东西可拾"的尸体（Cursed 那种：fc26b59 上 1 次 loot，13c6e5e 上 5 次）。

第一拾取人是不是任务最缺的人：掉落表已经把这件物品记成单掉（`per_person: false`，一次 loot 就学到）时是，在空格够的人里取 have/need 最低的；最低的人背包满了或者读数超过 300 秒，就给下一个最低的（"先换人再清理"的排序，设计如此）。1b 的第一具 Kolkar 尸体还没有表，按最近的人选。两个缺口：一轮里的几具同种尸体用同一份 have/need，全给同一个人，采集器 600 秒才重读一次任务日志，下一轮也还是他；单掉物品还被当成之后的人"有任务份额"的证据，背包满的人会为一份已经没了的东西做一次 `quest` 目的的演练清理，计入 Supervisor 要的 30 条。

清理读取的忙现在每份读取各自最多重发 3 次，一次清理最多 24 次发送，计数跟着这次清理一起丢掉，不会泄漏，也不会无限重发。

实现者的三点说明我都同意。1a 复现测试改成"只有 walker 的尸体时演练不开"，正是第 2 条要的（mode dryrun 的演练也走 `_auto_ok`；上一轮的探针 P5 在 13c6e5e 上是 10 秒后自动轮开、Owenlight loot c1）。忙按每份读取计是 Supervisor 定的，比我上一轮建议的"一次忙就结束这个 tick"更宽，但有上限。Cursed 那种尸体多出来的调用符合 msg_a8e7402cd2e4 的规则，和 Centaur Ear 是同一个原因，算进 Issue 1。

<details>
<summary>Issues (4)</summary>

1. **之后的人只凭 can 派，单掉物品和五人都空的尸体每具可能多派 4 人**（中；依赖"每人一份"confirmed，现场多派多少取决于 can，possible）：`lootplus/plan.py:519-531`（`if nd is None or nd:`，"需要"不看这种怪），`lootplus/runner.py:1736-1739`（第一拾取人的"没东西可拾"重开之后的人），`runner.py:1804-1825`（`_learn` 只从物品学）。改法请 Supervisor 定，我建议：掉落表按 entry 记之后的人的结果（空 / 拿到东西），一种怪连着 3 具尸体的之后的人全是空回复、没人拿到东西以后，"需要"已知的人只为这种怪按人掉的物品（`per_person: true`）或第一拾取人 remaining 里的东西去捡，每 10 具这种尸体放一个人去重新试一次；1b 先给之后的人的 `corpse` 行加上派他时的 can 和结果，把 can 的问题定下来。同时改 `plan.py:5-8` 的模块说明和设计 5.2"之后的人"。补测试：Centaur Ear 单掉、四人 can 一直亮，第 4 具起只有第一拾取人 loot。
2. **单掉物品算作之后的人有任务份额的证据**（低，confirmed；和第 1 条一样，只在他的 can 还亮时发生）：`plan.py:517`、`:530` 的 `proof` 含 `per_person: false` 的物品，背包满的之后的人得到 `purpose: quest`，演练清理读背包、写 `counted: true` 的 destroy 行；上限去掉以后 `quest` 目的允许删 sell 档（`bags.py:415`）。改法：`proof = (drop_ids − single) | set(left)`；"需要"里这种怪只掉单掉物品、又不在 remaining 里的人不按自己那份派。补"Owentank 包满、Centaur Ear 已被 Owenheal 拿走"的测试：没有 destroy 行。
3. **have/need 用一份快照**（低，confirmed）：`plan.py:607-610` 一次计划只算一次"需要"，`runner.py:1037` 之后也只读 `party_items.json`（采集器 `quests_s` 600 秒）。三具 Kolkar 尸体全给 Owenheal。改法：`plan_run` 按 drops 规则选了谁，就在本地那份"需要"里给他这件物品的 have 加 1 再算下一具；runner 记下 loot+ 自己给出的任务物品（`run["got"]` 里带 quest 的），在比这次拾取更新的任务日志读数到来之前加进 `needs_of`。补"三具尸体、have 1/2/3"的测试。
4. **"不会循环"和两条读取规则没有测试钉住**（低，confirmed）：我的变异 Z9（之后的人的"没东西可拾"重开之后的人）在 can 不消失的世界里让一具尸体被 loot 175 次，60 秒超时后 B 类停人；Z13（sightings 来源时第一拾取人的回答也开之后的人）让这一轮挂到 60 秒超时；Z5（忙按人计、不分调用）。三条都在全量测试下存活，因为测试世界在 loot 之后就把这个人的 can 去掉（`lootplus/tests/world.py:170-175`）。改法：`World` 加一个"can 不消失"的开关，补三条测试（五人都回"没东西"、can 一直亮：每人一次、轮正常结束；sightings 来源第一拾取人回"没东西"：轮当场结束；Owenlight 的 inventory 忙 3 次后他自己的 quest_log 再忙一次：照样读到），把 Z5、Z9、Z13 加进 `mutations_run.py`。

</details>

<details>
<summary>Details</summary>

## 1. "没东西可拾"之后谁去捡：四种拾取方式、两次拾取、循环

探针 `methods`（`%TEMP%\kiro-rvfix\probes\p_fix.py`，假世界，Owenheal 接了要 Murloc Fin 的任务、之后只有他还看得到 can，尸体主人回答"没东西可拾"）：

```
             13c6e5e                                              fc26b59
master       Owentank loot → Owenheal move_to, loot（Murloc Fin）      只有 Owentank loot
group        Owenlight loot → Owenheal move_to, loot                   只有 Owenlight loot
round robin  Owenblade loot → Owenheal move_to, loot                   只有 Owenblade loot
```

两次拾取（探针 `twice`）：Owenlight 作为第一拾取人的 loot 丢了回答，`_refirst` 换成 Owenblade，Owenblade 回答"没东西可拾"，`after`（`runner.py:1739`）是除 Owenblade 以外的四个人，Owenlight 也在里面，他会再 loot 一次。`_loot` 的空回复那段在 fc26b59 上就是这样，修正轮只是让"没东西"也走到这里；第二次相当于一次重试，最多一次，我不列为问题。

缺口在测试。can 一直亮、五人都回"没东西"时，13c6e5e 上每人 loot 一次、轮正常结束；可是测试世界在一个人 loot 之后就把他从 can 里去掉（`world.py:170-175`），所以"之后的人只减不加"没有测试守着。变异 Z9 让之后的人的回答也把 `after` 重设成其余四人：全量 314 条测试都过，而在 can 不消失的世界里同一具尸体被 loot 175 次（Owentank 58、Owenheal 57、Owenfrost 30、Owenblade 29），60 秒后按超时 B 类停人。Z13 去掉 sightings 来源时的 `else set()`：老采集器或 `loot_window_s` 0 时，第一拾取人回答"没东西"以后，之后的人永远等不到 corpse_view 记录，这一轮挂到 60 秒超时再 B 类停人；同样没有测试发现。这是 Issue 4。

## 2. 单掉的任务物品（Supervisor msg_59bd0d12fb76）

13c6e5e 在 Centaur Ear 这种尸体上的做法分三步。第一步选第一拾取人：`first_looter`（`plan.py:378-399`）只在掉落表把这件物品记成 `per_person: false` 时用 have/need，规则 `drops`；没有表时按最近的人。第二步学表：`_learn`（`runner.py:1804-1825`）从一个人的一次 loot 就记 `per_person: false`，要两个人从同一具尸体拿到同一个 id 才改成 true，所以 Centaur Ear 第一次 loot 之后就记对了。主工作树的 `data/lootplus/` 现在只有 `items.json`，1b 的第一具 Kolkar 尸体会按最近的人选。第三步派之后的人：`after_looters`（`plan.py:519-531`）对还看得到 can 的人，只要"需要"不知道或非空就派，"需要"是他所有没完成的收集目标，不看这种怪掉什么。`single` 在这里只用来算 `partial`，不影响派不派。

主工作树 `data/party_items.json`（审查时读）里五个人没完成的收集目标是 Owentank 21、Owenlight 20、Owenheal 22、Owenfrost 22、Owenblade 22 条，Q1387 都是 2/15。所以派不派只看 can。探针 `ear_a` / `ear_c`（FFA，五人都接了 Q1387，第一次 loot 拿走唯一的 Centaur Ear 和钱，其余人 loot 回 ok、items 空，和现场报告一样）：

```
没有掉落表，之后四人 can 还亮          第一拾取人 Owenblade（nearest）；5 次 move_to + 5 次 loot
同上，四人回 "nothing to loot"         同上（fc26b59：5 次 move_to、2 次 loot，第一个之后的人回"没东西"就关掉尸体）
没有掉落表，can 准（之后谁都不亮）     1 次 move_to + 1 次 loot
掉落表已学到，两具尸体，can 还亮       两具都给 Owenheal（drops）；另外四人各 loot 两具，多 8 次 loot
掉落表已学到，之后只有 Owenblade 亮    Owenblade 照样 move_to + loot（他的"需要"里这种怪只掉 Ear）
```

五人都空的尸体（探针 `cursed`，五人都看得到 can、loot 都回"nothing to loot"）：五人的"需要"不知道或各有一个任务时，13c6e5e 上 5 次 move_to + 5 次 loot，fc26b59 上各 1 次；"需要"已知为空时 1 次。这是实现者说明里的代价，符合 msg_a8e7402cd2e4 的规则，但"需要"在 1b 里从来不空，所以第二种情况才是常态。

can 在拿走单掉物品之后还亮不亮，日志里定不下来，所以现场的多派我只按 possible 算。现场快照（`data/snapshot.json`，21:17）里 Kolkar Centaur 17379391039734835572 的 can 是空的、五人都 `looted`，和"五个人都 loot 过"一致，但看不出另外四个人 loot 之前 can 是不是亮着；还没被拾取的 Kolkar 尸体 can 都是五个人。现场报告里那四次 loot 回的是 ok、items 空，不是错误，说明服务器给他们开了拾取窗口；orca 的 Cursed 报告也只记了五人都回"nothing to loot"，没记 can。1a 是整轮演练，loot+ 没有真捡过，也没有"之后的人"的记录。代码一侧是确定的：can 是唯一的门，亮着就派，而且每具尸体都重复。Owenheal / Owenfrost 去的尸体离主力超过 `escort_yd`（4 码）时，主力要陪走（`ear_d` 里的 Owentank move_to）。

建议的改法（Issue 1）要保住的是 Supervisor 在 msg_a8e7402cd2e4 里要的那个场景：只有 Owenheal 接了任务、按人掉的 Murloc Fin 只给他看，他一定要被派去。所以不能简单地按掉落表拦人：Owenheal 如果从没当过这种怪的第一拾取人，表里就永远没有 Murloc Fin。按 entry 记之后的人的结果、攒够空回复再收紧、定期放一个人去试，能同时保住这一点和砍掉 Centaur Ear 的浪费。门槛和试的频率请 Supervisor 定。

## 3. 单掉物品被当成"有任务份额"的证据

`after_looters` 给之后的人的 `purpose`：`quest = any(i in proof for i in nd)`，`proof = drop_ids(entry) | set(left)`（`plan.py:517`、`:530`）。`drop_ids` 包括 `per_person: false` 的物品，所以 Centaur Ear 被第一拾取人拿走以后，别人的任务还是按 `quest` 派。背包满的人会在 `_room` 里清理。探针 `p_ear2.py`（Owentank 空格 0，现场快照里他就是 0；Owenheal 先拿走 Ear）：

```
destroy  ('Owentank', purpose 'quest', tier 'cheap', dry_run True, counted True, read True)
skip     ('Owentank', '包满，清理只演练')        dry_counted 1
calls    Owentank inventory 1（演练清理的现读）
```

一份已经没了的东西换来一次现读、一条计入 30 条的演练计划。`quest` 目的在上限去掉以后允许删 sell 档（`bags.py:415`），那时就是真的删东西。物品还在 remaining 里（第一拾取人包满没拿走）时它确实在尸体上，所以改法保留 `left`，只从 `drop_ids` 里去掉单掉的。

## 4. have/need 的快照

`plan_run`（`plan.py:607-610`）一次计划只算一次 `needs`，所有尸体都用它；`_corpses_seen`（`runner.py:1037`）和 `_pick_first` 也只读 `party_items.json`，loot+ 自己在这一轮、上一轮给出的任务物品不算进去。采集器的任务日志每 600 秒读一次（`logs/collector.jsonl` summary 的 `quests_s`）。探针 `ear_b`（掉落表已学到，have 是 Owentank 5、Owenlight 3、Owenheal 1、Owenfrost 7、Owenblade 9，都是 /15）：

```
一具尸体                        Owenheal（drops）
三具尸体                        三具都是 Owenheal
Owenheal 背包读数 400 秒前      Owenlight（drops，Owenheal 的 free 是 None）
Owenheal 空格 0                 Owenlight（drops）
```

后两行是"先换人再清理"的排序，设计如此。前两行和 Supervisor 早先的规则（单掉物品给 have/need 最低的人，五个人要一起交）不完全一致：多怪的一轮全给一个人，下一次任务日志读数之前的几轮也还是他。总数不受影响，影响的是一起交的进度。现在五人都是 2/15，平局按距离分，所以一开始看不出来。

## 5. 清理读取的忙和上限

探针 `busy`：Owenlight 的 inventory 前 3 次回忙，第 4 次读到；之后五份任务日志每次都回忙。tick 1–3 的 inventory 都回忙，tick 4 读到背包并发出五份 quest_log，tick 5、6 各重发五份，tick 7 Owentank 的第 4 次忙变成 fail，写 `quests_unread`，演练放弃尸体。一共 inventory 4 次、quest_log 16 次。每份读取最多 4 次发送，一次清理最多 6 份读取（他的背包、五份任务日志），上限是 24 次；`busy` 字典放在 `run["clear"]` 里，清理结束就没了，键最多 6 个。同一个 tick 里五份任务日志照旧一起发，服务器成片回忙时每个 tick 发五次，这和 11a7be9 一样；采集器那边进了退避，下一个 tick `_clear_step` 就按"退避中不清理"结束。

背包回复没有格子数时（`runner.py:1426-1430`），上一轮的探针 P7 在 13c6e5e 上两种回复都写 `inv_unread`、没有 destroy 行，也不再读任务日志。

## 6. 合并到 b14080a

fc26b59 先核对过：`git merge-tree --write-tree f200389 2d0ffcb` 得到的树和 fc26b59 只差 `longmove/engine.py` 的 `_stop` 那一处，解决方法和 commit 说明一致（main 的签名和 docstring，后面接 `if self.exit_req: self._lp_exit()`）。

`git merge-tree --write-tree b14080a lootplus-1b` 退出码 1，树 `0d086b11`，只有 `longmove/engine.py` 冲突，两处：

```
engine.py:162-181   常量块：b14080a 加了 SURFACE_LOG_YD … SWIM_QUIET（W6a），lootplus-1b 加了 EXIT_HOWS、LOOT_SEEN_KEEP_S
engine.py:1902-1911 _stop：b14080a 的签名多了 floor=False、docstring 提到 W6a floor；lootplus-1b 在开头加了 exit_req 那两行
```

解决时要保留 b14080a 的整个 W6a 常量块、`_stop(self, why, split=False, halt_at=None, air_from=None, floor=False)` 的签名和 docstring，以及函数体里的 `self._halt_main(halt_at, air_from=..., floor=bool(halt_at) and floor)`；要保留 lootplus-1b 的 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S` 两个常量，以及 `_stop` 开头的 `if self.exit_req: self._lp_exit()`，它必须在 `_halt_main` 之前（先 B 类停 loot+ 的人，再停主力）。W6a 新加的 `_deep_end` 和改过的"等了 water_max_s 秒还没浮上来"都经过 `_stop`，所以退出请求在这些路上也会先停 loot+。`heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`、`longmove/README.md` 自动合并成功。我在副本里按这个做法解决（`%TEMP%\kiro-rvfix\merge`），解决后的 `engine.py` 和 b14080a 相比只多 lootplus-1b 自己在 2d0ffcb 之后加的那些行。

## 7. 测试、check.js、变异

环境变量 `PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，副本都在 `%TEMP%\kiro-rvfix`（`head` = 13c6e5e，`pre` = fc26b59，`main` = b14080a，`merge` = 0d086b11 加上冲突解决）。

```
            lootplus  longmove  collector  decide  common  route
head        314       441       280        1187    160     16     全部 OK
merge       314       488       280        1203    160     16     全部 OK（main 自己的 longmove 是 479）
```

第一次把十二套测试并行跑时，collector 有 4 条、longmove 有 2 条、decide 有 4 条失败，都是查进程和 outbox 锁的测试（`test_deadline.Legacy`、`test_runner.Loop.test_running_pid`、`Service` 的 outbox 锁、`test_infra.LegacyPause`），head 和 merge 同时跑时互相看到了对方；逐套顺序重跑全部通过。

check.js：`logs` 用 junction 临时指向主工作树的 `logs`（只读），跑完就 `rmdir`。head 142,175 条通过、0 失败；merge 142,180 条通过、0 失败；真实日志 66,614 行，0 行没有格式。

变异：两张表都全量跑了。`mutations_run.py` 209 条全部被杀：26 条以 `errors=` 被杀，都跑满了目标测试（lp 314、host 30、live 23、api 28）；"_send: the wait outside the lock" 超时，按驱动的规则算被杀，是之前就有的那条；修正轮新加的 P1 三条、P2–P4、Y1–Y4、Y7–Y9、Y14 都被杀。`mutations.py` 162 条全部被杀。输出在 `%TEMP%\kiro-rvfix\out\mut-run.txt`、`mut-unit.txt`。我自己的 5 条（`probes\mut_fix.py`，用 `mutations_run.py` 同一套临时副本）全部存活：Z5、Z9、Z13 是 Issue 4；Z2（第一拾取人的"没东西"之后 `after` 也含他自己）和原代码等价，`after_looters` 本来就跳过 `cs["first"]`；Z3（`_nothing` 不 `_mark_done`）也等价，`_end` 会把 `first_done` 的尸体放进 done 集合。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`_nothing` 只结束回答的人（第一拾取人按空回复办）；`_auto_ok` 排除 walker 10 秒内的拾取；`_clear_read` 的忙按（人, 调用）计；背包回复没有格子数时 `inv_unread`。
- `lootplus/tests/test_runner.py`：`Supervisor37f4` 的"没东西可拾"测试改写，加 P1、Y2/Y3、自动轮等 10 秒、四人同 tick 回忙、背包回复没有格子数、Y7、Y8、Y9、Y14；1a 复现测试加"只有 walker 的尸体"一组；`AgingWalker`。
- `lootplus/tests/mutations_run.py`：S1 的关尸体变异换成 P1 三条，S3 跟着改，加 P2–P4、Y1–Y4、Y7–Y9、Y14。
- `longmove/tests/test_lootplus_host.py`：walker 的 loot 出错也记进 `recent_loots`（Y4）。
- `lootplus/README.md`、`longmove/README.md`、`docs/design-loot-plus-20261209.md`：第 1 到 4 条的说明。
- fc26b59：合并 2d0ffcb（W1–W5、W-D），`longmove/engine.py` 的 `_stop` 一处冲突。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff f200389..13c6e5e`（只看修正轮：`fc26b59..13c6e5e`）。探针在 `%TEMP%\kiro-rvfix\probes\`（`p_fix.py` 的 ear_a–ear_d、cursed、twice、methods、busy，`p_ear2.py`，`p_mut.py`，`mut_fix.py`）。审查期间没有调游戏服务器、MCP wow 工具、`events`，也没碰 8771 / 8772；只读了主工作树的 `logs/`、`data/party_items.json`、`data/snapshot.json`，没有写，也没有动任何工作树。

</details>

VERDICT: NEEDS_CHANGES
