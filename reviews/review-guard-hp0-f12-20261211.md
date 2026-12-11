# 审查：只上线 F1（读成 0 % 的怪算活怪）和 F2（没目标日志）（66b3d1a..9e17e2f）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-hp0f12`，分支 guard-hp0-f12，`git diff 66b3d1a 9e17e2f`。afebd9a F1 和 7098481 F2 在 guard-hp0 审查（`wow-hp0\reviews\review-guard-hp0-20261211.md`）里已经看过，那次的结论是 F1、F2 都没有问题，四条发现全在 F3。这次只核对两件事：拆分是否干净，F1 + F2 不带 F3 单独上线是否安全。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

这个分支在 live main 66b3d1a 上面只有三个提交：F1、F2，加上 9e17e2f（从 203905d 拿出的 F1、F2 变异和测试）。分支里没有 F3 的代码或测试，F1、F2 也都不依赖 F3。复跑：decide 1402 OK，`mutations_hp0` 基线通过，31/31 杀死。

**Watch for:** 没有阻塞问题。在 F3 上线前，一只只出现在 status 里的攻击者（`seen: false`）打队伍时，坦克照旧打不到它（和基线一样）。F2 会在 5 秒后记一行「没目标」，攻击者后面标着"只在 status 里"。这是预期行为，正好可以用来统计 F3 那种情况有多常见。以后合并 F3 时，`mutations_hp0.py` 会出现 add/add 冲突（细节，confirmed）。

**Verdict**: APPROVED

## High-level view

拆分是干净的。afebd9a 和 7098481 是 guard-hp0 上同样的提交（都是 203905d 的祖先），所以 F1、F2 的代码和审查过的完全一样。`git diff 7098481 9e17e2f` 只碰两个测试文件。`test_notarget.py` 和 203905d 里的逐字相同。`mutations_hp0.py` 是 203905d 的表去掉 15 行 f3、`F3` 模块列表和 `tank.py` 路径，剩下 31 行（f1 5、f2 26），每行和 203905d 一样。在 diff 里搜 `status_only` / `hidden_lock` / `StatusOnly` / `unseen`，唯一的命中是 `mutations_hp0.py` 说明里"F3 以后再上"的那句。整个树里 `unseen` 的命中数和 66b3d1a 相同（113 行，都是原有的读条、longmove 和 collector 代码）。控制台这边只有 F2 的 `formatNoTarget`（`renderer.js:806`），没有 F3 的 `unseen` 节点名。

F1 不靠 F3 也安全。F1 的前提是"记录里没有尸体"（look 带 `alive: true`，`is_mob` 不收 `alive: false`，尸体窗口过 `alive_only`），和 F3 无关。坦克的锁定候选里现在会留着 0 % 的怪，`kill_cost` 先选它；它死后从记录里消失，走 `update_lock` 原有的消失规则（最后一次看到时 ≤ 20 %，结束原因 `dead`）。不带 F3 时，`seen: false` 的攻击者照旧进不了 `c.mobs`，F1 没有引入新的选锁来源。`memory["dead"]` 的 60 秒照旧挡住服务器说过已死的怪。03:55 的回放 `test_party.DeadMobs` 在这个分支上通过（坦克当轮锁定、攻击 0 % 的 Burrower，盗贼、法师、骑士跟着打），所以单靠 F1 就能修好这次的事故。

F2 也不依赖 F3。`notarget.attackers` 直接读记录里队员的攻击者（look 和 status 都算），`dead` 来自 `drop_dead` 的标志和 `memory["dead"]`。上次说的 F2 盲区（坦克卡在隐藏锁定上，`lock` 不为空，不写行）和低 1（status 滞后时刚死的怪被重新锁定）都只在有 F3 时出现，这个分支里没有。

<details>
<summary>Issues (1)</summary>

1. **以后合并 F3 时 `mutations_hp0.py` 会冲突**（细节，confirmed）：203905d 和 9e17e2f 都从 7098481 出发新加了 `decide/tests/mutations_hp0.py`，内容不同，所以先合这个分支、再合 guard-hp0 时会有 add/add 冲突（`test_notarget.py` 两边相同，不会冲突）。修法：F3 改完以后在 guard-hp0-f12 上 rebase，或者解决冲突时用 203905d 的表加上 F3 新改动的行，再跑一次 46+ 行的变异。

</details>

<details>
<summary>File map</summary>

- `decide/trees/shared.py` — `drop_dead`（`:187`）只按 `memory["dead"]` 删怪（F1）；docstring。
- `decide/trees/tank.py`、`rogue.py`、`paladin.py` — 只改 docstring（F1）。
- `decide/notarget.py` — 新文件，没目标计时器（F2）。
- `decide/runner.py` — `Guard.notarget`，`no_target()` 在动作之后调用（`:382`、`:394`）（F2）。
- `heal-guard-app/renderer/renderer.js`、`test/check.js` — `no_target` 行的格式「没目标」和三条检查（F2）。
- `decide/tests/test_shared.py`、`test_second.py`、`test_tank.py`（Marks）、`test_party.py`（DeadMobs）、`test_flee.py`（ZeroHp）（F1）；`test_notarget.py`（F2，9e17e2f 补了 203905d 的三个测试）。
- `decide/tests/mutations_hp0.py` — 31 条变异（9e17e2f）。
- `decide/README.md`、`决策树/Owentank-坦克-决策树.md`、`决策树/通用-决策流程.md` — 文档。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-hp0f12 diff 66b3d1a 9e17e2f`。

</details>

## 复跑、live 工作树和部署说明

复跑都是一次一个进程，空闲优先级，TEMP/TMP 指向 `%LOCALAPPDATA%\Temp\hp0f12rev`（结束时已清空、删除），`PYTHONDONTWRITEBYTECODE=1`：

- decide 全套：`python -m unittest discover -s decide/tests -t .`，1402 OK，113 秒。也就是 203905d 的 1411 减去 9 个 F3 坦克测试。
- `python decide/tests/mutations_hp0.py`：先跑基线，通过；31/31 杀死，33 秒；复制出来的目录和 worktree 里都没有 `__pycache__`。
- `check.js` 没有复跑，这次不要求。

live 工作树 `C:\Users\Administrator\Desktop\wow-formal-control`：HEAD 66b3d1a。2 个已修改：`common/config.json`、`lootplus/config.json`。15 个未跟踪：`decide/skills/*.json.bak` 5 个，`r1.json`–`r10.json` 10 个。和预期一致。只用 `git --no-optional-locks status` 读过，没有在里面创建文件。

部署：这个分支建在 66b3d1a 上，可以直接快进合并进 live main。合并后在两场战斗之间只重启五个守护，因为五个守护都会加载 `shared.py` 和 `runner.py`。collector、common、longmove、loot+ 都没改，不用重启。控制台只改了 `renderer/renderer.js`，重新加载控制台窗口就能看到「没目标」标签，不用重启整个应用。`decide/config.json` 没有新开关，F1、F2 重启后当场生效。

VERDICT: APPROVED
