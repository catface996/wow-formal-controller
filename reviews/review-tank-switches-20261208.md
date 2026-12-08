# 坦克 30 码治疗距离放到开关后面、走近 Owenheal 的上前放行、贴身怪替换远锁定（开关）

审查对象：worktree `wow-near-mob`，分支 `tank-near-mob`，只看 `git diff b7d6a33..ef95c45`（已审的 tank-healer-reach 分支之上的一个提交）。"以前的打法"指 877da51（heal-reach 分支之前的 main）。

这次提交把 877da51..b7d6a33 加的 30 码治疗距离限制放到 `decide/config.json` Owentank 的 `heal_reach` 开关后面，默认关（Supervisor msg_5b8a89fba339：用户答复第 1 条之前不上线）。开关只接在两个源头上：开关关时 `healer_far` 恒为假，`end_lock` 不再记旧命令 `attack_stale`，其余改动都从这两处派生。按 msg_88da2633cd91 第 3 条，走过去会比坦克现在更靠近 Owenheal 的上前不再拦。按第 1 条加了 `near_mob` 行，放在第二个开关 `near_mob_over_far_lock`（默认关）后面：`healer_far` 要拦时，坦克 6 码内在打队伍的怪（先挑打坦克的，不挑睡着的）替换远处锁定，并被 attack。`decide/tests` 682 个全过；控制台 `check.js` 279 过、3 个不过，不过的 3 个要读真实日志，worktree 里没有，和上一轮一样。

Watch for：开关关着、从没打开过时，坦克的打法和 877da51 一致，内存模拟里没找到偏差。唯一的例外是开关开着时留下的 `attack_stale`：战斗中把开关关掉，它要到下一次 attack 被受理或战斗结束才失效（确认，模拟：同一场景开关一直关着时当轮就 chase attack，中途关掉要等 7 轮）。`decide/README.md:330` 的"见第 5 条"现在指向 near_mob（确认）；坦克决策树文档有三处还把 30 码限制和旧命令写成一直生效（确认）。near_mob 只在坦克还没打上远锁定时起作用，坦克已经在追一只走远的锁定时，贴身打它的怪照旧没人管（确认，供用户答第 1 条时参考）。这些都不阻塞。

**Verdict**: APPROVED

## High-level view

开关的读取在实际运行的两遍里都通。第一遍和第二遍都用 `settings.of(self.name)` 建 Context（`decide/runner.py:238`、`runner.py:325`），树里读 `Context.setting`（`decide/context.py:84-85`）。`settings.of` 每轮按文件的 mtime 和大小决定要不要重读：文件不在时返回 `{}`，即关；读到写了一半的文件时用上次的好值。`reach_on` 用 `is True` 比较，`"true"` 字符串或 `1` 都算关。测试 patch 的是 `decide.runner.settings.of`，两遍走同一条路。

开关关着时，877da51..b7d6a33 对坦克打法的改动全都退回原来的条件：`healer_far` 恒假，所以 next_in_fight、healer_far 行、near_mob 行都不起作用；`attack_stale` 从不写入，所以 on_lock、首个锁定、taunt、attack 和以前一样。Owenheal 读不到的记账照记，但只有 `healer_far` 读它；撤退卡住朝 Owenheal 走按约定不受开关控制。例外只有开关从开改成关时残留的旧命令。

第 3 条的放行在 `healer_far` 最后一行（`tank.py:677`）：锁定离 Owenheal 超过 30 码、并且不比坦克现在离 Owenheal 更近，才拦；距离相等时仍然拦。

`near_mob` 的 6 码和 `in_reach` 用同一个 `TAUNT_REACH_YD`，换过去以后新锁定下一轮就在近战距离里，不再进远处目标表，所以不会在远锁定和贴身怪之间来回换。嘲讽没有被挤掉，旧锁定的攻击命令没有错留，`take_near` 写的锁定记录和 `update_lock` 的字段一样，第二遍从不发出 near_mob 的 attack。它的范围只是 `far_lock` 组：坦克已经打上、正在追的远锁定不经过这张表。"追击不看 30 码"第一轮审查（第 62 行）已经交给 Supervisor，用户答第 1 条时应该知道这个范围。

`decide/README.md` 仍是全部 CRLF（478 行 CRLF、0 行 LF），决策树文档仍是 LF。内容上一处交叉引用错位，决策树文档和 tank.py 模块说明有几处没跟上开关，`settings.py` 提到了本分支没有的 water_handoff。测试断言了每一条要求，"关 = 以前"的两个核心场景去掉任一 `reach_on` 都会失败；几种关着时的组合和 near_mob 的挑选顺序没测。

<details>
<summary>Issues (6)</summary>

1. **中途关掉 heal_reach 后旧命令还在生效**（低，确认）— `decide/trees/tank.py:281、381、491、507` 读 `attack_stale` 不看开关，只有写入处 `tank.py:299-300` 看。场景：开关开时 A 以 `gone` 结束、留下 `attack_stale = "A"`，战斗中把 `heal_reach` 改成 false，A 回到 40 码外打 Owenfrost：坦克 coming×2、other_wait×4，第 7 轮才 attack；开关一直关着时第 1 轮就 chase attack。同时有 B 贴身打坦克时，首个锁定也不是 877da51 的选法。修法：在 `prepare` 里（`tank.py:429` 附近）加 `if not reach_on(c): m.pop("attack_stale", None)`，补一条战斗中关开关的测试。
2. **README 里 next_in_fight 的交叉引用错位**（低，确认）— `decide/README.md:330`。场景：读者按"见第 5 条"找到的是 near_mob，而且这条 30 码条件在开关关时不成立。修法：改成"（只在 `heal_reach` 打开时，见第 6 条）"。
3. **坦克决策树文档和 tank.py 模块说明没跟上开关**（低，确认）— `决策树/Owentank-坦克-决策树.md:48`（旧命令、旧命令不抢首个锁定）、`:108`（next_in_fight 的 30 码）、`:151`（`HEALER_REACH_YD`），结束原因表 `:40-46`；`decide/trees/tank.py:31-42`（表缩写仍是六行）、`tank.py:72-80`（结束列表）。场景：用户读这份文档答第 1 条，会以为 30 码限制和旧命令已经上线，也找不到 `near_mob` 这种结束原因。修法：前三处加"`heal_reach` 打开时"；两份结束原因列表加 `near_mob`（不算击杀）；tank.py 表缩写加 near_mob 行，并给 healer_far 标上开关。
4. **near_mob 的范围没写明**（低，确认，供用户决定）— `decide/trees/tank.py:797-798`（`chase` 在 `far_lock` 组前面）。场景：两个开关都开，坦克对 A 的 attack 已受理，A 走到离 Owenheal 约 55 码处，B 在 3 码打坦克：坦克 chase、chase、再 attack A，near_mob 一次都不进。修法：在 `decide/README.md:333` 和 `决策树/Owentank-坦克-决策树.md:111` 写明 near_mob 只管"还没打上的远锁定"；问用户第 1 条时一并说明，追击时要不要也换锁定由用户 / Supervisor 定（第一轮审查第 62 行的同一问题）。
5. **settings.py 写了本分支没有的 water_handoff，合并 main 时冲突**（低，确认）— `decide/settings.py:1-5`。场景：本分支没有读 water_handoff 的代码，它只在 main（27371e5）上；`git merge-tree 877da51 main ef95c45` 只在这段说明里出冲突标记，`config.json` 能自动合并。修法：合并时用 main 的说明，再补上 Owentank 两个开关那一句（或者先 rebase 到 main）。
6. **"关 = 以前"和 near_mob 的测试缺口**（低，确认）— `decide/tests/test_tank.py:946-1015`。场景：下面 Not tested 列的组合没有断言，以后改动其中一处不会有测试失败。修法：补开关关时的 next_in_fight（Owenheal 很远仍当轮上前）、开关关时的首个锁定（旧锁定 A 回来、B 贴身，仍锁 A）、只开 `near_mob_over_far_lock`、战斗中关开关、near_mob 的挑选顺序、`second_action` 开着的 near_mob 场景；可选再断言仓库里的 `decide/config.json` 两个开关不是 true（代价是用户改文件试开关时这条会失败）。

</details>

<details>
<summary>Details</summary>

## 开关接在哪里，关着时为什么等于 877da51

```
decide/config.json  Owentank.heal_reach ──► reach_on(c)  tank.py:652-654
   │
   ├─► end_lock：记 attack_stale（tank.py:299-300）
   │       └─► 读它的地方：on_lock 281 / update_lock 首个锁定 381 / taunt 491 / attack 507
   │           清它的地方：战斗结束 436 / attack 或 stop_attack 被受理 452
   │
   └─► healer_far（tank.py:665-666 关时恒假）
           ├─► next_in_fight 的 not healer_far（tank.py:731-737）
           ├─► near_mob 行（还要 near_mob_over_far_lock，tank.py:683）
           └─► healer_far 行 → hold_count_wait

prepare 的 healer_check_t / healer_unread_t（tank.py:420-428）：照记，只有 healer_far 读
retreat_group(stuck_to=Owenheal)（tank.py:783）：不受开关（按约定）
```

两个源头之外，877da51..b7d6a33 对坦克打法的改动都只是"读 `attack_stale`"或"调 `healer_far`"。我在内存里用测试的 `Sim` 跑了开关全关、只开 `near_mob_over_far_lock` 两种情况：A 停在 40 码外打 Owenfrost，第 5 轮起 B 在 3 码打坦克，两种都是 coming×2、other_wait×4，然后 attack A，和 877da51 一样（near_mob 要 `healer_far` 为真才进）。

## 中途关开关后残留的旧命令

读 `attack_stale` 的四处（`tank.py:281`、`381`、`491`、`507`）都不看开关，只有写入处看。开关开着时留下的 `attack_stale`，开关关掉以后照样起作用，直到下一次 attack / stop_attack 被受理，或者战斗结束。

模拟（确认）：开关开，A 在 3 码被攻击，退到 12 码后从视野消失 5 轮，以 `gone` 结束，`attack_stale = "A"`；这时把设置改成 `{}`，A 回到 40 码外打 Owenfrost。结果是 coming×2、other_wait×4，第 7 轮才 attack。同一场景开关一直关着时，第 1 轮就是 `Owentank/C_fight/attack` 的 chase attack。如果同时有 B 贴身打坦克，`update_lock:381` 不先锁 A，交给 `pick_lock`，这也不是 877da51 的选法。

影响只持续几秒，而且只在用户战斗中改文件时出现。但设置文件不重启就生效，开关本来就是为随时开、随时关设计的，关掉以后应该马上回到以前的打法。在 `prepare` 里加一行 `if not reach_on(c): m.pop("attack_stale", None)`，比在四个读取处各加一次判断简单。

## near_mob 行：换锁定、来回换、嘲讽、旧命令、第二遍

`near_mob`（`tank.py:680-688`）的候选过滤和 `update_lock` 一样（在打队员、有位置、`usable`），再去掉当前锁定，只留坦克 6 码内的；排序先打坦克的，再按距离，再按 id。`take_near`（`tank.py:691-702`）把远锁定结束为 `near_mob`（不加击杀），写新锁定和 focus 标记，attack 新锁定。

来回换：新锁定 B 在 6 码内，下一轮 `in_reach` 成立（`tank.py:274-275`），远处目标表不再跑；attack 被受理以后 `on_lock` 也成立。attack 被服务器拒绝、B 又退到 7 码时，B 保留为锁定，走 coming / other_wait，不换回 A（模拟）。B 死了以后可能又选回 A，再由 `healer_far` / `near_mob` 判断，这是一只接一只地打，不是来回换。

嘲讽：near_mob 行在 taunt / attack 规则之后，只在当前锁定够不着时才跑。B 打 Owenfrost 时，第一轮 near_mob attack B，下一轮 Taunt B，再下一轮 Sunder Armor（模拟）。"先挑打坦克的"会让 6 码内另一只打 Owenfrost 的怪排在后面，这是 Supervisor 定的顺序，按一次只锁一只的规则它本来也要等。

旧锁定的攻击命令：`end_lock(..., "near_mob")` 只在坦克攻击挂在 A 上时记 `attack_stale = A`。进远处目标表时 `on_lock` 不成立，所以这时 A 必定已经是旧命令，再记一次没有副作用。attack B 被受理后 `learn:452` 清掉 `attack_stale`，`attacking` 变成 B。

锁定记录：`take_near` 写的 `{"id", "name", "t0", "seen", "hp", "yd"}`（`tank.py:699`）和 `update_lock` 写的（`tank.py:386-387`）字段相同；`away` 本来就是下一轮看不见时才加。

第二遍：坦克第二遍里排在 attack 后面的只可能是仇恨技能（`short_gcd` 拒）或另一个移动（`two_movements` 拒）。打开 `second_action` 跑 near_mob 场景，结果和不开一样，`second_skip` 是 `short_gcd: 1, nothing: 1`，内存复原到第一遍之后，锁定 B 和 `lock_ended` 里的 `near_mob` 都保留。第一遍是 stop_attack（drop_sheep / stop_chase）时，第二遍的 near_mob attack 被 `two_movements` 拒，换锁定晚一轮。

## near_mob 不管已经在追的远锁定

```
C_fight: … taunt → attack(engaged) → … → hit(in_reach) → chase(on_lock) → far_lock(far)
                                                                         └─ near_mob 只在这里
```

模拟（确认）：两个开关都开，坦克对 A 的 attack 已被受理，A 走到 40 码外（离 Owenheal 约 55 码），B 在 3 码打坦克。结果是 chase、chase、`attack` A（每 4 秒重发的追击），near_mob 一次都没进。这是规则 1 和追击的既有行为，第一轮审查第 62 行已经把"追击不看 30 码"交给 Supervisor。near_mob 解决的是"站着不动、远锁定被 30 码拦住"，不解决"正在追远锁定"，文档和给用户的问题里都应该写明。

## 文档

`decide/README.md:330`（next_in_fight）写"它离 Owenheal 不超过 30 码（见第 5 条）"。第 5 条现在是 near_mob，healer_far 是第 6 条；这个条件也只在 `heal_reach` 开时成立。

`决策树/Owentank-坦克-决策树.md` 有三处没写开关：`:48` 把旧命令和"旧命令不抢首个锁定"写成一直生效；`:108` 的 next_in_fight 行写"它离 Owenheal 不超过 30 码"；`:151` 的 `HEALER_REACH_YD` 写"大陆上只走到离 Owenheal 这么近的锁定"。锁定结束原因表（`:40-46`）和 `tank.py:72-80` 的结束列表都没有新的 `near_mob`。`tank.py:31-42` 模块说明开头的远处目标表缩写仍是六行，没有 near_mob，也没说 healer_far 要开关。

`decide/settings.py:3` 写了"Owenfrost water_handoff"，这个设置在本分支没有，只在 main（27371e5，water-handoff 分支）上。`git merge-tree 877da51 main ef95c45` 显示合并 main 时唯一的冲突标记在 `decide/settings.py` 的说明里，`config.json` 能自动合并。

## 测试

`test_with_heal_reach_off_the_tank_fights_as_before`（`decide/tests/test_tank.py:946-962`）覆盖了"关 = 以前"的两个核心场景（30 码外照 coming / other_wait 走；`gone` 以后不留 `attack_stale`、A 回来当轮 chase attack），去掉任一 `reach_on` 都会失败。

Not tested：开关关、已经杀过一只、Owenheal 很远时 next_in_fight 照样当轮上前；开关关时旧锁定 A 回来、B 贴身打坦克，首个锁定仍是 A（877da51 的选法）；只开 `near_mob_over_far_lock`；战斗中关开关；near_mob 的挑选顺序（5 码外打坦克的怪排在 2 码外打 Owenfrost 的怪前面）；打开 `second_action` 的 near_mob 场景（`Sim.settings` 整个替换设置，这些测试里第二遍从来不跑，而实际 config 里坦克开着 `second_action`）；仓库里的 `decide/config.json` 两个开关是 false。

</details>

<details>
<summary>文件清单</summary>

- `decide/trees/tank.py`：`reach_on`；`healer_far` 加开关和第 3 条；`end_lock` 只在开关开时记旧命令；新行 `near_mob` / `take_near`；说明和表注释。
- `decide/config.json`：Owentank 加 `heal_reach: false`、`near_mob_over_far_lock: false`。
- `decide/settings.py`：说明里列出新设置（还写了本分支没有的 water_handoff）。
- `decide/tests/test_tank.py`：`Sim.settings`；FarLock 的 `sim(reach=True)`；关 = 以前、第 3 条、near_mob 的测试；表顺序。
- `decide/README.md`：远处目标表加 near_mob，healer_far 写开关和第 3 条，旧命令段落写开关（CRLF 保持）。
- `决策树/Owentank-坦克-决策树.md`：远处目标表加 near_mob，healer_far 写开关和第 3 条。
- `heal-guard-app/renderer/renderer.js`、`heal-guard-app/test/check.js`：`near_mob` 的中文名和检查。

完整改动：`git diff b7d6a33..ef95c45`。

</details>

**Verdict**: APPROVED
