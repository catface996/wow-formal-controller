# 坦克 G1 15 码修正轮复审：跑过来的怪等它进近战，走不过去的 G1 锁定交回规则 1

评审范围是 d2fadd6（`git diff a2a06fc d2fadd6`，对首轮 `reviews/review-tank-g1-15yd-20261208.md` 8 条的修正），以及变基有没有改变 G1（`git range-diff ccd147c..b31342d 7d9e1f4..a2a06fc`）。变基只换了文档里 G2 那几行的上下文，G1 在代码、测试和控制台里的改动逐行相同。首轮唯一的中等问题（拉怪时坦克走出去迎跑过来的怪）已经修好：在临时副本里重跑首轮的拉怪场景，坦克一直打 A，B 跑进 2 码才接过，只发了一次 attack。新发现都是低：`heal_reach` 打开时第 5 条的修法让 G1 锁定停在原地或来回换，标记还在时 `outranked` 行不重查 `walking_in`，读超时的轮次里 6 码外的 G1 不生效，另有文档残留和没测到的分支。decide 902 条测试通过。

**Watch for**：(1) `heal_reach` 打开时，G1 换来的远处锁定被 `healer_far` 挡在原地，focus 留在它身上；两个开关都开时，A、B 每 3 轮来回换（低，confirmed，Sim 复现；两个开关线上都关着）；(2) attack 还没被受理、标记还在时，`outranked` 行不看 B 是不是改成了朝坦克跑，坦克会迎上去（低，confirmed；频率 possible）；(3) 读超时让采集轮次变成 2.75 / 0.55 秒交替时，6 码外的候选每一轮都算"太新"，G1 一直不接（低，confirmed；错在不走的一侧）。

**Verdict**: APPROVED

## High-level view

变基没有改变 G1 的意思。G2 修正里 `coming()` 的改动对 G1 只有一个影响：G1 换来的锁定落到普通各行时，因为 `take_lock` 给了新的 `t0`，要从头看满 2 秒。

`walking_in` 用 `S.fleeing` 每轮记下的轨迹，量候选 1–2.5 秒前的位置到坦克现在的位置近了多少。跑过来的怪进了近战才接，停下的怪停住两轮后接。读超时让轮距变成 2.75 / 0.55 秒交替时，旧点全被剪掉，候选每轮都"太新"，6 码外的 G1 一直不接，等于回到 6 码版本。

`outranked` 行现在重查受害者、15 码和 `healer_far`，attack 一被受理就清掉标记，首轮第 2 条修好了。剩下的空当在"G1 换过来、attack 还没受理"这一两轮里：B 这时开始朝坦克跑，这一行照样马上 attack，坦克会走出去迎它。

`held` 和新的排序修好了首轮第 3 条：锁定在近战距离内、自己就在打治疗或低血队员时，不为远处的怪放下它；几只同时合格时，先接不用走过去的那只。`held` 只看锁定现在打的是谁：C 被嘲讽到坦克身上、Taunt 冷却过了以后，14 码外打低血法师的 D 照样接过锁定，坦克离开 C。G1 的规则本身就是这样写的，测试没走到这一步。

新行 `outranked_blocked` 修好了首轮第 4 条：走过去会惊怪时，G1 锁定以 `outrank_blocked` 结束（不算击杀），focus 当轮撤掉，下一轮规则 1 先锁坦克攻击命令还挂着的 A；B 的路一通，G1 当轮又接回 B。线上开关设置下，接过又放掉的循环要求每次 attack 都没被受理，不会自己持续下去。

首轮第 5 条的修法去掉了绕过 30 码限制的问题，但换来另一种停住。`outranking` 接过 B 时不看 `healer_far`，只有 `outranked` 行看，所以 `heal_reach` 打开时坦克放下贴身的 A，换来一个它不会走过去的 B，focus 也压在 B 上。再打开 `near_mob_over_far_lock`，`near_mob` 把 A 抢回来，过两轮 G1 又换成 B。副本里 G1 还要看 30 码，G2 却不看，和 README 写的"这是大陆上的规则"不一致。在接过锁定的那一刻就对 6 码外的候选查 `healer_far`，这三种情况都能修好。

文档改掉了首轮指出的旧说法，归属也分开写了，但 `outranking` 的说明、角色文档 G1 段落里排序的写法、FAR_LOCK 表的注释和几处"锁定结束"的列表没跟上。测试钉住了首轮要的三个边界；新代码里 `held` 对低血队员的分支、几个新边界和 `learn` 的目标比对，改掉以后测试照样全过。

<details>
<summary>Issues (5)</summary>

1. **`heal_reach` 打开时 G1 锁定停住或来回换**（低，confirmed；两个开关线上都关）— `decide/trees/tank.py:496-498`（`outranking` 不看 `healer_far`）、`:941-942`（只有这一行看）。场景：大陆上，治疗在坦克身后 25 码，A（精英 25）在 2 码处打坦克，B（精英 29）在 10 码处打 40% 的法师，离治疗 35 码。G1 接过 B，之后是 `coming` 两轮、`healer_far` 一直等，focus 在 B 上，坦克对 A 一个技能也不放（a2a06fc 是直接走过去）；`near_mob_over_far_lock` 也打开时，A→B→A 每 3 轮一次。副本里 G1 先在 `in_instance` 等 2 轮，然后由 G2 走过去，和 README 第 11 条第 9 行"大陆上"不一致。修法：把 `healer_far` 改成能对任意一只怪算（`healer_far(c, x=None)`），`outranking` 对 6 码外的候选加 `not healer_far(c, y)`（副本里跳过，和 G2 一致）；在临时副本里套上后，场景里 A 都留着，test_tank 只有钉住停住结果的 `test_with_heal_reach_on_the_30_yd_hold_applies_to_a_far_g1_lock` 失败，要改成"不接"。
2. **标记还在时 `outranked` 行不重查 `walking_in`**（低，confirmed；频率 possible）— `tank.py:941`。场景：副本，B（精英 29）站在 12 码外的治疗身上，G1 接过 B，当轮 attack 被拒；下一轮治疗往坦克跑，B 跟到 8.5 码，`outranked` 行照样 attack，坦克走出去迎它（用户 12-06："等怪自己过来"）。attack 被拒、或者那一轮被 `drop_sheep` / `stop_chase` 占掉时，标记都会留下来。修法：`outranked_far` 加 `not walking_in(c, x)`；套上后这一场景是 `in_instance`、`in_instance`，等 B 进近战，test_tank 全过；补一条测试。
3. **读超时的轮次里 6 码外的 G1 不生效**（低，confirmed；错在不走的一侧）— `tank.py:514-517`、`decide/trees/shared.py:442`、`:492`。场景：B 站在 10 码外的治疗身上不动，轮距 1 秒时第 2 轮接过；2.75 / 0.55 秒交替时 10 轮（约 16 秒）都不接。2.75 秒那一轮把轨迹剪到只剩当前点，0.55 秒那一轮唯一的旧点不到 `WALK_IN_SEEN_S`。G2 评审第 1 条是同一种轮次（那边错在走的一侧，已给 `coming()` 加了"从上一个点量"）。修法：照 `coming()` 的做法，在坦克自己的记忆里留每只候选最后一个 1 秒以上的点，窗口里没有点时用它；或者在 README 3a 写明读超时期间 6 码外的 G1 暂停。
4. **文档和注释没跟上**（低，confirmed）— `tank.py:489-491` 仍写"several: the highest rank, then level, then the nearest"；`tank.py:1008-1010` FAR_LOCK 表里 `outranked` 行没有注释，它原来的注释接在 `outranked_blocked` 注释后面的同一行（第 1010 行的续行也是它的）；`决策树/Owentank-坦克-决策树.md:53` 先写"几只时品级高的、再等级高的、再近的"，同段后面又写"先接不用走过去的"；`outrank_blocked` 不在 README 第 3 条的锁定结束列表里（`decide/README.md:378`），也不在角色文档的状态图（`:35`）和锁定结束表（`:41-49`）里；锁定结束表的 G1 行（`:48`）没有"没在跑过来"这个条件。修法：照代码改这几处。
5. **新分支和新边界没有测试**（低，confirmed）— `decide/tests/test_tank.py:454-560`。以下改动 test_tank 121 条都能过：`held` 只认治疗（`tank.py:495` 的 `endangered` 换成 `victim(x) == HEALER`）；`held` 的 `<= TAUNT_REACH_YD` 改 `<`；`outranked_far` 的 `<= OUTRANK_YD` 改 `<`（`:941`）；`walking_in` 的 `>=` 改 `>`、`old[0]` 改 `old[-1]`（`:518`，窗口从约 2 秒变成约 1 秒）；`learn` 对任何受理的 attack 都清标记（去掉 `:628` 的目标比对）。修法：补"锁定在近战距离内打 40% 的法师"的 `held` 用例和这几个边界，加上第 1–3 条的场景，以及嘲讽之后 D 接过锁定的那一步。

</details>

<details>
<summary>Details</summary>

### 首轮 8 条的处理情况

1. 已修（原为中）。`outranking` 对 6 码外的候选加了 `walking_in`（`tank.py:498`、`:507-518`），重放结果见下面 `walking_in` 一节。剩下的缺口是第 2、3 条。
2. 已修。`outranked_far`（`:934-942`）重查受害者、15 码和 `healer_far`，`learn`（`:627-629`）在锁定上的 attack 受理后清掉标记，`test_the_outrank_mark_ends_with_an_accepted_attack_and_the_row_rechecks_g1` 两种情况都钉住了。剩下的缺口是不重查 `walking_in`（第 2 条）。
3. 已修。`held`（`:495`）加上先放近战距离内的排序（`:503`）；首轮的场景（C 3 码打治疗，D 14 码打 40% 的法师）现在锁 C，下一轮嘲讽 C。`held` 对低血队员的分支没测到（第 5 条）。
4. 已修走不过去的那条路：`outranked_blocked` / `release_outranked`（`:945-949`、`:993-998`）。同样的停住在 `heal_reach` 打开时会从 `healer_far` 那边再出来（第 1 条）。
5. 部分修好。绕过 30 码限制的问题没有了，换成了停住、来回换，以及副本里 G1 和 G2 规则不一致（第 1 条）。
6. 已修。README 3a（`decide/README.md:379`）和角色文档 `:53` 写明只查直线和 look 里的怪，15 码小于同级怪约 20 码的仇恨半径。
7. 大部分已修。状态图 `:36`、第 6 节（现在是 `:195`）改掉了"分支上准备"；"照原来的取值（用户）"和"Supervisor 同意的（msg_3e4ed61c363e）"分开写了。新的残留见第 4 条。
8. 已修。`test_the_boundaries`（`test_tank.py:533`）钉住了恰好 15 码、恰好 6 码（附近有闲怪）、恰好 50%；这三处各改一次都被抓到。新代码的边界见第 5 条。

### 变基

`git range-diff` 里第 1 个提交是 `=`。第 2 个提交只在 README 第 11 条和角色文档远处目标表的上下文里有差别，差别是 G2 修正改过的那几行（重新看的说明、`healer_far` 只在大陆上）。把两边的 `+` / `-` 行逐行比，tank.py、test_tank.py、renderer.js、check.js 没有差别；`git diff b31342d a2a06fc` 的文件和行数与 `git diff ccd147c 7d9e1f4` 完全一样。G2 修正改的是 `coming()`（`tank.py:547-580`）：上次看它在本次锁定开始之前就从头看，窗口里没有点时从上一个点量。

### `walking_in`：拉怪时等怪自己过来

`prepare` 在规则 1 和 G1 之前跑 `S.fleeing`（`tank.py:591`），它给看得见的每只怪留 `FLEE_TRACK_S` 2.5 秒的位置（`shared.py:492`），这一轮的点也已经加进去。`walking_in` 取 1–2.5 秒前的点里最老的那个，量它到坦克现在的位置比这只怪现在远了多少，满 1.5 码就算在跑过来；没有这样的点就算太新，先不接。量的是坦克现在的位置，所以坦克自己追 A 时，一只站着的 B 不会被当成在跑过来。

首轮的场景（地图 34，治疗在坦克身后 5 码，B 打治疗，每轮跑近 4–6 码）在临时副本里重跑：

```
B 离坦克（码）   20    14    10    6.1    2
锁定             A     A     A     A      B，attack B（A 以 outranked 结束）
```

B 从 25 码跑到 11 码停在治疗身上时，停住两轮后接过并当轮 attack；转身离开坦克的怪当轮就接、走过去，这是 Supervisor 定的"换了当轮过去"。第一次出现的怪、以及轮距 0.95 秒时，都多等一轮。读超时把轮距拉成 2.75 / 0.55 秒交替（G2 评审第 1 条记录过这种轮次）时，结果不一样：

```
轮距              B（站在 10 码外的治疗身上）被接过
1.0 秒            第 2 轮
0.95 秒           第 3 轮
1.6 / 0.6 秒      第 2 轮
2.75 / 0.55 秒    10 轮（约 16 秒）都没有，锁定一直是 A
```

2.75 秒那一轮，`S.fleeing` 把超过 2.5 秒的点剪掉，只剩当前点；0.55 秒那一轮，唯一的旧点是 0.55 秒前的，不到 `WALK_IN_SEEN_S`，所以每一轮都"太新"。这是错在不走的一侧：坦克留在 A 上，B 不是 focus，法师照常解救治疗，和 6 码版本一样。它和 G2 修过的是同一种轮次，修法可以照 `coming()`：在坦克自己的记忆里留每只候选最后一个够老的点（`S.fleeing` 留不住超过 2.5 秒的点），窗口里没有点时用它。

### G1 标记还在的那一两轮

标记在 `outrank()` 里打上，在锁定上的 attack 被受理后由 `learn` 清掉。中间这段时间，远处目标表第 1 行重查受害者、15 码、`walk_clear` 和 `healer_far`，不查 `walking_in`：

```
副本，A（精英 25）2 码打坦克；B（精英 29）站在 12 码外的治疗身上
  G1 接过 B，far_lock/outranked attack B（被拒：ERR can't reach）
  下一轮治疗往坦克跑，B 跟到 8.5 码：far_lock/outranked attack B   坦克迎上去
  outranked_far 加 not walking_in(c, x)：far_lock/in_instance, far_lock/in_instance
```

正常情况下换锁当轮的 attack 会被受理，标记随即清掉，所以这个空当只在 attack 被拒、或者那一轮被更前面的规则（`drop_sheep`、`stop_chase`）占掉时才出现，频率只能算 possible。治疗挨打时会往坦克跑，B 跟着跑过来正是这段时间最可能出现的情形。加上这一条以后 test_tank 全过。

### `held` 和排序

`held`（`tank.py:495`）：锁定在近战距离内、自己就在打治疗或低于 50% 的队员时，6 码外的候选不接；排序（`:503`）把近战距离内的候选放在最前。`held` 只看锁定现在打的是谁。C 被嘲讽到坦克身上以后 `held` 不再成立；Taunt 冷却期间 `taunt_ready` 不成立，G1 不看；冷却一过，D 还在 14 码外打 40% 的法师，就接过锁定：

```
C（精英 27）3 码打治疗，D（精英 29）14 码打 40% 的法师，锁定 A（精英 25）
  第 0 轮     锁 C，taunt C；此后 C 打坦克
  第 1–9 轮   锁 C（Taunt 冷却）
  第 10 轮    锁 D，far_lock/outranked attack D，坦克离开 C
```

C 已经不打受保护的人，D 比 C 更危险，按 G1 的规则就该换。`test_several_one_without_a_walk_first`（`test_tank.py:503`）让 C 一直打治疗，4 轮都锁 C；游戏里 C 第二轮就会被嘲讽走，测试没走到这一步。

### `outranked_blocked` 和 `release_outranked`

这一行在 G1 标记还在、走过去会惊怪时成立：锁定以 `outrank_blocked` 结束，不算击杀，focus 撤掉，这一轮 HOLD。runner 在决策之后才发布标记（`decide/runner.py:257-258`），所以这一轮写出去的标记里已经没有 focus，法师下一次读标记就不再跳过 B。下一轮规则 1 先锁坦克攻击命令还挂着的那只（被拒的 attack 没有替换它，所以是 A），测试钉住了 A 连续 3 轮是锁定。

闲怪 Z 一轮在 B 附近、一轮不在时：第一轮放掉，第二轮规则 1 锁 A，G1 当轮又接回 B 并 attack；这次 attack 被受理，标记清掉，之后 Z 再回来也不再放，和别的已经在追的锁定一样。接过又放掉的循环要求每一轮的 attack 都不被受理。A 在这期间死掉时，规则 1 只能锁 B，B 成了普通锁定，坦克停在 `in_instance` 等，focus 在 B 上；这是规则 1 / G2 已经写明"留给用户定"的空缺。B 某一轮没有目标时，`idle_hostiles` 把它自己算作闲怪，这一行也会放掉它，下一轮 G1 又接回来，多一轮 HOLD 和一条 `outrank_blocked` 记录。

`outrank_blocked` 和 `outranked` 都不算击杀，A 被重新锁定以后死掉照常算一次；B 以后再被规则 1 锁定时按新的 `t0` 从头看，`stall` 也随之重置。

### `heal_reach` 打开时

`outranking` 接过 B 时不看 `healer_far`，只有 `outranked` 行看。`healer_far` 挡住时，`outranked_blocked` 也不成立（路是通的），锁定就掉进普通各行：

```
大陆，治疗在坦克身后 25 码；A（精英 25）2 码打坦克；B（精英 29）10 码打 40% 的法师，离治疗 35 码
  a2a06fc：                   outranked attack B → chase …（绕过 30 码，首轮第 5 条）
  d2fadd6，heal_reach：       coming, coming, healer_far, healer_far, …；focus = B，坦克的攻击命令还在 A 上
  d2fadd6，两个开关都开：     coming, coming, near_mob attack A, coming, coming, near_mob attack A, …
                              12 轮的结束记录：outranked, near_mob, outranked, near_mob, outranked
  副本（地图 34），heal_reach：in_instance, in_instance, instance_on_member attack B
```

只开 `heal_reach` 时，坦克放下贴身的 A，换来一个它不会走过去的 B：服务器上自动攻击还打着 A，但仇恨技能和嘲讽只对锁定放，A 只挨白刀；focus 压在 B 上，法师不羊它。这正是首轮第 4 条要避免的局面，换了一条路出现。两个开关都开时，`near_mob` 把 A 抢回来，下一轮 G1 又接过 B，新的 `t0` 让 B 又是"刚开始看"，于是每 3 轮换一次锁定、发一次 attack。副本里，G1 这一行用 `healer_far` 挡了 2 轮，然后 G2 不看 30 码就走过去了；README 第 11 条第 9 行和角色文档第 9 行说 `healer_far` 只用于大陆上。

修法是在接过的那一刻判断：把 `healer_far` 改成能对任意一只怪算，`outranking` 对 6 码外的候选加 `not healer_far(c, y)`，副本里跳过这一项，和 G2 一致（G2 在副本里看不看 30 码，`heal_reach` 打开前本来就要问用户）。在临时副本里套上以后，大陆上的两个场景 A 都一直是锁定，没有来回换；test_tank 只有 `test_with_heal_reach_on_the_30_yd_hold_applies_to_a_far_g1_lock`（`test_tank.py:545`）失败，它钉住的正是停住的结果。只给 `outranked_blocked` 加上 `healer_far` 不行：G1 下一轮会重新接过，变成放掉、接回的来回换。

### 文档和注释

`outranking` 的说明（`tank.py:489-491`）还写着按品级、等级、距离排序，代码已经先放不用走过去的候选。FAR_LOCK 表（`:1008-1010`）里，`outranked` 行没有注释，它原来的注释"G1 换来的锁定（打治疗或血 <50% 的队员……）在 6-15 码外、走过去不惊动没开打的怪：马上过去"跟在 `outranked_blocked` 的注释后面，挤在同一行，续行也是它的。角色文档 G1 段落（`:53`）前面写"几只时品级高的、再等级高的、再近的"，后面又写"几只同时合格时先接不用走过去的"。`outrank_blocked` 是新的锁定结束原因，模块说明（`tank.py:98`）列了，但 README 第 3 条的结束列表（`decide/README.md:378`）、角色文档的状态图（`:35`）和锁定结束表（`:41-49`，`near_mob` 有单独一行）都没有；锁定结束表的 G1 行（`:48`）也没写"6 码外的还要没在跑过来"。

### 测试

新测试覆盖了跑过来的候选、第一次出现的候选、标记的清除和重查（受害者改成满血骑士、退到 18 码）、走不过去时的放掉和规则 1、近处打治疗的先于远处更高级的、三个边界、`heal_reach` 打开时的 `healer_far`。提交说明列的 14 个变异没有全部重跑；重跑的"`walking_in` 没有'太新'"、"窗口从 0 秒起"和"这一行不看 `healer_far`"都被抓到。

另试的变异里，以下几个 test_tank 121 条都能过：`held` 只认治疗；`held` 的 `<=` 改 `<`；`outranked_far` 的 `<= OUTRANK_YD` 改 `<`；`walking_in` 的 `>=` 改 `>`；`walking_in` 用最新的旧点代替最老的（窗口从约 2 秒变成约 1 秒，门槛从每秒 0.75 码变成 1.5 码）；`learn` 对任何受理的 attack 都清标记。最后一个的目标比对有实际用处：开关 `retreat_rooted`（线上关）打开时，撤退中被定身的坦克由 `HIT_BACK`（`shared.py:984-995`）对贴身打它的怪发 attack，那只不一定是锁定。

Not tested：2.75 / 0.55 秒的轮次；标记还在时候选改成跑过来；`heal_reach` 打开时的副本情形；两个开关都开；锁定在近战距离内打低血队员时的 `held`；C 被嘲讽走以后 D 接过锁定。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py`：`WALK_IN_SEEN_S`；`outranking` 加 `held`、`walking_in`、先放近战距离内的排序；新函数 `walking_in`；`learn` 在锁定上的 attack 受理后清 `outrank`；`g1_far`；`outranked_far` 重查受害者、15 码、`healer_far`；新行 `outranked_blocked` 和 `release_outranked`；模块说明。
- `decide/tests/test_tank.py`：`takes()` 多给一轮；`Outrank` 新增或改名 7 条；`FarLock.test_the_table_order` 加 `outranked_blocked`。
- `decide/README.md`：3a 加 `walking_in`、`held`、排序、`walk_clear` 的边界和归属；第 11 条加第 2 行，重新编号为 1–10。
- `决策树/Owentank-坦克-决策树.md`：状态图、G1 段落、远处目标表第 1–2 行、常量表 `WALK_IN_SEEN_S`、第 6 节。
- `heal-guard-app/renderer/renderer.js`：`outranked_blocked: '换来的怪走不过去：放掉'`。
- `heal-guard-app/test/check.js`：这个节点名的显示检查。

验证：工作区根目录下 `$env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s decide/tests -t .`，902 条 OK。场景、变异和修法探针都在 `%TEMP%\2\g1-followup-scratch`（`git archive d2fadd6` 解出）和 `%TEMP%\2\g1-followup-scratch-a2a`（`git archive a2a06fc`，修正前的对照）里，用测试自带的 `Sim` 跑；每次变异后 tank.py 都恢复了，哈希与工作区相同。check.js 在临时副本里 356 条通过，新加的 `outranked_blocked` 显示检查也通过；3 条失败是因为副本里没有真实日志，与首轮相同。没有改工作区代码，没有提交，没有连游戏服务器。完整差异：`git diff a2a06fc d2fadd6`。

</details>

Verdict: APPROVED
