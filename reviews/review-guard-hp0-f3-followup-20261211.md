# 复审：F3 隐藏锁定的修复轮（52876a1..8a0aa29）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-hp0`，分支 guard-hp0，`git diff 52876a1 8a0aa29`：220fd05（第 1 条，让位）、e02cfea（第 2 条，远处目标表）、a3b01b2（低 1，尸体）、b73bb8a（细节 4，"inf yd"）、51483da（变异行）、合并提交 8a0aa29。规则以 Supervisor msg_172a340b7198 方案 A 为准。worker 的五条解读 Supervisor 已在 msg_444c7f2509e4 全部接受，这里只看它们是否照描述实现、有没有害处。行号按 8a0aa29。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

上一轮（`reviews/review-guard-hp0-20261211.md`）的四条都修了。隐藏锁定（只在队员 status 里的锁定）现在每一轮都重新判断：记录里一有在打队伍、可打的怪，它当轮就以 `hidden_yield` 结束（不算击杀），坦克照常从记录里选（`tank.py:440`、`:453`、`:460`、`:484`）。远处目标表里，隐藏锁定不再走 G2。副本里由新行 `hidden_on_member`（`:1119-1129`）判断：status 说它离所打队员不超过 8 码、走到那里不惊怪，才按 id attack，否则在 `in_instance` 等。大陆上没有坐标的隐藏锁定由挪到 `in_instance` 后面的 `unseen` 行处理（`:1181-1192`）：不超过 30 码时等 4 秒再按 id attack，更远或不知道多远就不发命令。坦克看着死掉的锁定，不会被读取时间不晚于死亡那一轮的 status 再锁回来（`read_before_kill`，`:536-549`）。why 里没坐标时写 "no position"。复跑：decide 1429 OK，`mutations_hp0` 77/77 杀死。

**Watch for:** 有一条路绕过了新的 8 码 / 30 码 / 4 秒规则。坦克上一个被受理的 attack 就在这只怪身上时，它变成隐藏锁定后算"已经打上"，由攻击规则的追击每 4 秒按 id attack 一次，远处目标表不看（低，confirmed，探针 Q1：副本里 status 距离 20 码或没给距离、大陆上 50 码，都是每 4 秒一次）。live 的 `heal_reach` 关着，没有 `attack_stale` 挡这条路。另外，`status_age_s` 只保留一位小数，死亡那一轮读的 status 在下一轮被沿用时，大约一半会被算成"死后读的"，刚死的锁定又被锁回来一轮（低，confirmed，探针 Q2）。两条都不挡上线。

**Verdict**: APPROVED

## High-level view

让位（第 1 条）：`cands` 挪到保留分支前面算（`:440`），隐藏锁定不管还在不在 status 里，只要 `cands` 不空就当轮结束，之后选锁和从没锁过隐藏怪时一样。`cands` 只收 `usable` 的怪，被羊住或被 Gouge 的记录怪不会触发让位。上一轮的 P1 / P1b 由测试 `same_as_never_hidden` 逐轮和"从没有 W"的队伍比对。

远处目标表（第 2 条）的副本分支不会对 8 码以外的怪按 id attack。大陆上超过 30 码或没给距离时什么都不发。这些行都不发 move_to。漏洞在表外面：上一个被受理的 attack 就在这只怪身上时，它变成隐藏锁定后直接走攻击规则的 4 秒追击，表里的条件都不看。

尸体规则（低 1）最多挡 3 秒，不会无限期挡住墙后的活怪。它用"记录 ts 减 `status_age_s`"算 status 的读取时间，而 `status_age_s` 只保留一位小数，误差可能正好跨过死亡那一轮的 ts。

五条解读都照描述实现了，没有一条有害。代价最大的是第 3 条：大陆上没有坐标、正在打 Owenheal 的隐藏怪，现在要等 4 秒才 attack，而盗贼和法师本来就不打这种怪。合并 8a0aa29 只带进了 `reviews/review-guard-hp0-f12-20261211.md`。

<details>
<summary>Issues (2)</summary>

1. **已在打的怪绕过隐藏锁定的距离规则**（低，confirmed）— 坦克上一个被受理的 attack 就在这只怪身上时，它变成隐藏锁定后由攻击规则每 4 秒按 id attack，不看 8 码 / 30 码 / 4 秒（`decide/trees/tank.py:568`、`:361`、`:826`）。修法：隐藏锁定在它自己的 attack 被受理以前不算 `on_lock`（仿照 G1 的 `outrank` 标记，`learn` 受理后去掉），再加一个 Q1 那样的测试。
2. **`status_age_s` 取整让尸体规则偶尔失效**（低，confirmed）— 0.1 秒取整后，死亡那一轮读的 status 被沿用时可能被算成死后读的，刚死的锁定被锁回一轮（`decide/trees/tank.py:548`、`collector/record.py:427`）。修法：比较时留半轮余量（比如 `< k["src"] + 0.5`），再加一个"真实 age 1.04、写成 1.0"的测试。

</details>

<details>
<summary>Details</summary>

## 已在打的怪变成隐藏锁定，绕过远处目标表（低）

`hidden_lock` 先选坦克已经在打的那只（`tank.py:568`）。`memory["attacking"]` 只在 attack 被受理、stop_attack 或战斗结束时才变（`shared.py:1365`、`:1369`、`:1266`）。`heal_reach` 关着时，`prepare` 每轮清掉 `attack_stale`（`tank.py:727`）。所以一只先被看见、被锁、attack 被受理，后来离开所有 look、只留在 status 里的怪，3 秒 `gone` 以后会被 `hidden_lock` 锁回来，而且马上算 `on_lock`（`:361`）。树里 `attack` 规则（`:1253`）排在 `far_lock` 前面，`attack()` 看到 `d` 是无穷大、离上次 attack 已过 4 秒，就发 `chase ... no position: attack again`（`:826`）。离线探针 Q1（测试里的 Sim，A 在 12 码打 Owenheal，坦克打上 A 以后，A 只在 Owenheal 的 status 里，没有坐标）：

```
Q1 map 33，status 距离 20 码（规则：等）
  r2 far_lock/instance_on_member attack A | r3 chase | r4-r6 lock_out_of_view
  r7 attack attack A ended=['gone'] why=chase Mob A no position: attack again
  r8-r10 chase | r11 attack A | r12-r14 chase | r15 attack A
Q1 map 33，status 没给距离：同上，r7 / r11 / r15 各一次 attack
Q1 map 0，status 距离 50 码（规则：不发命令）：r2 由 far_lock/on_healer 打上，之后同上
```

基线里这时坦克没有锁定，什么都不发。实际影响不大：坦克本来就在打这只怪，服务器受理第一次 attack 后已经在追它，这几次重发多数只是刷新同一个追击。但如果服务器那边的追击已经停了（比如视线断了），重发会把坦克重新带向一只离队员 20 码、可能在另一层的怪。上一轮中 2 要防的就是这种情况，Supervisor 定的规则也是"副本里超过 8 码就等"。修法：隐藏锁定在它自己的 attack 被受理以前不算 `on_lock`。比如 `hidden_lock` 给锁定加一个标记，`learn` 看到对它的 attack 被受理就去掉（和 G1 的 `outrank` 标记一样），`on_lock` 在标记还在时返回假，这样第一次 attack 一定经过 `hidden_on_member` / `unseen`。另外加一个 Q1 那样的测试。经 `hidden_on_member` / `unseen` 被受理以后的 4 秒追击和 G2 的 `go` 一样，不在这一条里。

## `status_age_s` 的 0.1 秒取整（低）

采集器写 `status_age_s=round(age, 1)`（`collector/record.py:427`），`age` 是本轮 t0 减上次读到 status 的那一轮 t0（`collector/runner.py:800`），记录的 `ts` 是 `round(t0, 3)`（`:841`）。`read_before_kill` 用 `record_ts(c) - age <= k["src"]` 判断（`tank.py:548`）。死亡那一轮读到的 status（当轮 age 0.0）如果下一轮没重读、被沿用，下一轮算出的读取时间是"下一轮 t0 减取整后的 age"，最多比真实读取时间晚 0.05 秒，可能大于死亡那一轮的 ts，于是被当成"死后读的"。探针 Q2：

```
死亡那一轮 ts 1001.00，status age 0.0 -> lock None, ended ['dead'], kills 1
下一轮 ts 1002.04，status 沿用，status_age_s 1.0（真实 1.04）-> lock=A，threat 对 A 放技能
下一轮 ts 1002.06，status_age_s 1.1（真实 1.06）-> 不锁
下一轮 ts 1002.00，status_age_s 1.0 -> 不锁
```

`status_s` 是 1 秒，status 每轮都读，只有读失败、读超时或退避时才沿用旧的，沿用时大约一半向上取整。代价和原来的低 1 一样：多一个动作，服务器回"已死"后由 `memory["dead"]` 挡住，`kills` 多记一次。修法：比较时留出比取整误差大、比一轮间隔小的余量，比如 `record_ts(c) - float(age) < k["src"] + 0.5`（死后读的 status 至少晚一轮，大约 1 秒），再加一个"真实 age 1.04、写成 1.0"的测试。测试里的 Sim 每轮正好隔 1.0 秒，测不到这种情况。

## 要求核对的几项

副本分支不会对超过 8 码的怪按 id attack：表内成立，`hidden_on_member` 的距离条件在 `:1129`，测试 `test_instance_farther_than_8_yd_or_no_distance_waits_for_it` 覆盖 9、30、None、True、-1；表外的例外见第一条。大陆上超过 30 码或没给距离时什么都不发，4 秒计时在回到 30 码内时从头算（`:1188-1190`，测试 `test_continent_the_4_s_start_again_once_it_is_within_30_yd`）。这些行只发 attack，测试 `far_rounds` 每次都断言没有 move。被羊住或被 Gouge 的记录怪不触发让位，因为 `cands` 经过 `usable`（`:300-304`、`:440`）；羊最后 2 秒又算可打，那时让位和普通锁定一致。尸体规则最多挡 3 秒（采集器的 `keep_s` 和 `STATUS_LAG_S`），死后才读的 status 照常算（测试 `test_a_status_read_before_the_kill_does_not_lock_the_corpse_again` 第三步、`test_a_lock_gone_out_of_view_is_taken_back_from_a_status`）；精度问题见第二条。`heal-guard-app/renderer/renderer.js:60` 的 `unseen`、`hidden_on_member` 和 `FAR_LOCK` 的行名一致；`hidden_yield` 只记在 `memory["lock_ended"]`，不进日志，不需要标签。

## worker 的五条解读

第 1 条（大陆上 30 码比的是 status 距离，不看 `heal_reach`）：照描述实现，`wait_unseen` 不读开关（`:1188`）。无害：live 关着 `heal_reach`，看得见的锁定在大陆上没有 30 码限制，这一条反而更严。它只管没有坐标的隐藏锁定；有坐标的照第 3 条走普通行，`heal_reach` 关着时没有 30 码限制。文档写明了（README 第 11 条 4a），测试 `test_continent_with_a_position_the_far_lock_rows_as_for_any_lock` 也这么断言。

第 2 条（副本里所有隐藏锁定都按 8 码，加 G2 的 `walk_clear`）：照描述实现。`walk_clear` 查到达点 15 码内和直线上的闲怪；到达点离某个队员不超过 8 码，那一带在这个队员的 look 里，上一轮"看不见旁边被挡住的怪"的顾虑在这里基本不存在。队员位置读不到时等（有测试）。无害。

第 3 条（大陆上没有坐标时打 Owenheal 也等 4 秒，`coming` / `on_healer` / `next_in_fight` 不看）：照描述实现（测试里 2 码打 Owenheal：4 轮 HOLD 后 attack）。代价是 Owenheal 多挨 4 秒，这只怪别的守护也不打。这是 Supervisor 明确接受的取舍，不算有害。

第 4 条（只管坦克自己锁定的击杀）：照描述实现。别人打死、还留在旧 status 里的非锁定怪，只在记录里没有怪打队伍时才会被锁一轮，attack 被服务器回"已死"后由 `memory["dead"]` 挡住，最多一个动作。无害。

第 5 条（等隐藏锁定时不写"没目标"）：照描述实现，`lock` 不为空。坦克这时的节点是 `far_lock/in_instance` 或 `far_lock/unseen`，控制台看得出它在等什么。无害。

## 合并 8a0aa29

合并基点是 7098481（F2）。`git diff 51483da 8a0aa29` 只有 `reviews/review-guard-hp0-f12-20261211.md`（+54 行）。f12 那份 `mutations_hp0.py`（9e17e2f）和保留下来的 guard-hp0 版相比，少的 5 行是 docstring 4 行和 `S, N, R = ...` 常量行，F1 / F2 的变异行一条不少，这次 77 条里都跑了。确实是超集。

</details>

<details>
<summary>File map</summary>

- `decide/trees/tank.py` — `update_lock` 的 `hidden_yield`（`:440-489`），`end_lock` 记 `killed`、`record_ts`（`:377-394`），`status_only` 的 `member_yd`，`read_before_kill`、`yards`（`:501-555`），远处目标表的 `hidden_on_member`、`hidden_spot`、`wait_unseen`，`unseen` 挪到 `in_instance` 后面（`:1096-1229`），`yd_text`（`:835`），docstring。
- `decide/tests/test_tank.py` — FarLock 表顺序；StatusOnly 新增副本 8 码、大陆 30 码 / 4 秒、让位、尸体、"inf yd" 的测试。
- `decide/tests/mutations_hp0.py` — F3 部分扩到 46 条（f3y / f3u / f3k / f3d），共 77 条。
- `heal-guard-app/renderer/renderer.js` — `unseen` 新标签、`hidden_on_member` 标签；`heal-guard-app/test/check.js` 对应检查。
- `decide/README.md`、`决策树/Owentank-坦克-决策树.md` — 文档。
- `reviews/review-guard-hp0-f12-20261211.md` — 合并带进来的 f12 审查。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-hp0 diff 52876a1 8a0aa29`。

</details>

## 复跑和部署说明

复跑都是一次一个进程，空闲优先级，`PYTHONDONTWRITEBYTECODE=1`，TEMP/TMP 指向私有目录 `%LOCALAPPDATA%\Temp\rv_hp0f3`，结束后已删除：

- decide 全套：`python -m unittest discover -s decide/tests -t .`，1429 OK，118 秒。
- `mutations_hp0.py`：基线通过（8 个测试模块），77/77 杀死，复制出来的目录里 0 个 `__pycache__`，worktree 里也没有新的。
- `check.js`：691 通过；3 条失败都因为 worktree 没有 `logs/`，和已知情况一致。
- 离线探针 Q1、Q2 用 `decide/tests/test_tank.py` 的 Sim，脚本只放在私有 TEMP 里。

live 工作树只用 `git --no-optional-locks` 读过：HEAD 66b3d1a，`decide/config.json` 里 Owentank 的 `heal_reach` 是 false。部署和上一轮一样：合并进 live main 后，在两场战斗之间重启五个守护，重新加载控制台窗口；collector、common、longmove、loot+ 不用动。两条低可以上线后再修。

发现：
- 低：已在打的怪变成隐藏锁定时，由攻击规则的 4 秒追击按 id attack，绕过 8 码 / 30 码 / 4 秒 — `decide/trees/tank.py:568`、`:361`、`:826`（`:727` 在 heal_reach 关着时清掉 attack_stale）
- 低：`status_age_s` 取整到 0.1 秒，死亡那一轮读的 status 被沿用时可能被算成死后读的，刚死的锁定再被锁一轮 — `decide/trees/tank.py:548`、`collector/record.py:427`

VERDICT: APPROVED
