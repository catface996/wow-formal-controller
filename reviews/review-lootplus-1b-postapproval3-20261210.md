# loot+ 1b 批准后第三轮：排着队的人带上剩下的东西、改派按 `_looter_reason` 判、记账测试、"按名字拿不到"

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff d20eed6..fa4b059`（一个提交 fa4b059），对应 `reviews/review-lootplus-1b-postapproval2-20261210.md` 的四条低。低 1：`_give_left` 选中的人如果已经排着这具尸体（或正在走过去），剩下的东西挂到他那个任务的 `left` 上；里面有他需要的任务物品时，任务的 `quest` 也设上。他到尸体前空格不够时，`_room` 按同一条规则把这些东西再派出去。低 2：`_give_left` 判"能去"改用 `plan._looter_reason`，用的是带交水状态的记录（`with_trades`）。低 3：新加 `PostApproval2` 测试类，其中一条防循环测试跑 24 种组合；`mutations_run.py` 新加 12 条变异。低 4：docstring、README、设计文档改成"按名字拿不到"。

四条都做到了（confirmed）。探针 Q 里 Linen 由 Owenheal 捡走；探针 G 里 Owenblade 不再被派去；p_y34 里每人每具尸体只捡一次，这一轮自己结束。我另写了一个随机防循环探针，2000 轮没有违规；把 Y3、Y4 变异放回去，它在 300 轮里分别查出 125 和 49 次违规。never-destroy 的探针 D、C、A、H 输出和上一轮逐字相同。改动只涉及 5 个文件，代码只改了 `_room` 的一个条件和 `_give_left`。六套测试和 check.js 在 fa4b059 和三棵合并树上都全过。`mutations.py` 143 条、`mutations_run.py` 228 条全部被杀。和 main、small-2、small-4 合并没有冲突；和 small-3 有一处冲突，还是 `longmove/engine.py` 的常量块。

Watch for：只有一条低，不阻塞。自己那份任务带着 `left` 的人，到尸体前包满时，skip 行只写"包满：剩下的东西换成 X"（或者"留在尸体上的东西没有空格够的人能捡"），不再写他自己那份被跳过了（confirmed）。

**Verdict**: APPROVED

## High-level view

低 1 的改法和上一轮建议的不一样：它没有把 rule 改成 `rest`，而是给任务加 `left`，`_room` 的条件改成 `rule == "rest" or left`。任务原来的 rule（`can`）因此保留了下来。正在走过去的人（`run["cur"]`）也会带上 `left`，但他已经过了 `_room` 的检查，这些东西要等他 loot 的回复（`_bags_full`）再处理。日志的缺口就出在这条新路径上（Issue 1）。

低 2 传的参数和 `after_looters` 那条路一样：`with_trades(rec)`、`run["main"]`、`_cfg_run()`、`run["recent"]`。所以第一拾取人、之后的人、改派的人现在按同一套判法。

防"一人捡两次"的记账现在有测试钉住：上一轮存活的 Y1–Y7 都进了 `mutations_run.py`，全部被杀。

低 4 只改了文字。上一轮建议顺带扩大源码扫描（禁止 `.deps`、`__self__`、`_NeverDestroy__`、`__closure__`），这次没做。现在 `lootplus/*.py` 里没有这几种写法（confirmed），对 walker 只用了 `getattr(self.walker, "phase")` 和 `"recent_loots"`（`runner.py:645`、`:831`、`:896`、`:978`）。

<details>
<summary>Issues (1)</summary>

1. **带 `left` 的自己那份被跳过时，日志没写出来**（低，confirmed）：`_room` 在 `runner.py:1393-1402` 对 rule 为 `can`、带着 `left` 的任务只写一行 skip，内容是"包满：剩下的东西换成 X"或 `LEFT_NOBODY_WHY`。他自己那份（探针 Q 里 Owenlight 的 Murloc Fin）也没捡，但 skip 行和汇总都看不出来（`p_pa3_text.py`）。改 fa4b059 之前，同样的场景写的是"包满：跳过他这份（loot 不销毁物品）"。东西不会丢，还留在尸体上，只是日志少说了一件事。改法：`t.get("rule") != "rest"` 时，why 前面加上"跳过他这份，"，例如"包满：跳过他这份，剩下的东西换成 X"，并在 check.js 的 skip 例子（`heal-guard-app/test/check.js:346-362`）里加一条。

</details>

<details>
<summary>Details</summary>

## 1. 探针 Q、G、p_y34

这三个探针原样在 fa4b059 上重跑（`%TEMP%\kiro-rvpa3\probes\`）：

```
Q（不打补丁那一档）：  c1 Owentank → Owenblade → Owenheal，c2 Owenlight；skip [Owenlight 包满：剩下的东西换成 Owenheal]；done
                        （483189e 上：Owenlight "跳过他这份"，Owenheal 没人派）
G  _give_left：         c1 只有 Owentank；Owenblade 没有 move_to；skip [Owentank 包满：留在尸体上的东西没有空格够的人能捡]；done
                        （483189e 上：Owenblade 发了 move_to 去捡）
   after_looters：      同上，Owenblade 不去
p_y34 Y3 场景：         c1 Owentank、Owenblade、Owenlight，各一次；done
p_y34 Y4 场景：         c1 Owentank、Owenblade、Owenlight、Owenheal，各一次；skip [Owenheal 留在尸体上…]；done
```

## 2. 随机防循环探针

`p_pa3_loop.py` 每轮随机生成场景：1–3 具尸体，每人每具尸体随机留下 `[]` / Linen / 任务物品 / 两样都有，每人空格 0–13，can 保留或不保留，Owenheal、Owenfrost 随机 have/need，0–3 次中途包满，30% 概率有一只活着的敌人，30% 概率有成员离得较远。每轮检查四件事：有没有人对同一具尸体 loot 两次，这一轮是不是在 `run_max_s` 之前结束、结果是 `done`，有没有 `error` 行，有没有发出 destroy。

```
fa4b059          2000 轮：done 2000；包满 skip 行 3825，"剩下的东西换成" 288；违规 0
fa4b059 + Y3      300 轮：违规 125（种子 2：Owenfrost 57 次、Owentank 56 次 loot c0，超时）
fa4b059 + Y4      300 轮：违规 49（同一人同一具尸体 loot 2 次）
```

## 3. never-destroy

`NeverDestroy` 只改了 docstring 和一行注释，SENDS、READS、READ_PATHS 和 `__getattr__` 都没动。重跑探针 D、C、A（`p_pa2.py`）和真实宿主探针 H（`p_host.py`），输出和 483189e 上逐字相同。宿主探针里，被问到的名字只有 `record`、`view`、`sent_t`、`pace_wait`、`call_once`、`mono`、`call_now`、`call_now_once`、`_get /api/sightings`；没有问到关着的名字，没有发出 destroy，服务没有 `error`。`PostApproval2.test_y7_*` 钉住了 `_get` 会把查询参数传下去。

## 4. 变异

`mutations_run.py` 228 条全部被杀，用时 47 分钟，一个进程跑完整张表。"_send: the wait outside the lock"照旧以超时算被杀。新加的 P1 三条、P2 两条、Y1–Y7（postapproval2）每条都被杀，改过的"L3 room"也被杀。`mutations.py` 143 条全部被杀，用时 24 分钟。

## 5. 合并（`git merge-tree --write-tree`，各分支当前的 head）

```
lootplus-1b + main 8d24529      退出码 0  5eaff1f22c697062d47a40e977adf8a691e00d7b
lootplus-1b + small-2 6104c14   退出码 0  b3dd313e24f2b5545c553ee6511d955a43d5654a
lootplus-1b + small-3 eb98e0c   退出码 1  b213e9a0f0462bf4f3cfc3299001e488b04efe88  CONFLICT (content) longmove/engine.py
lootplus-1b + small-4 8d24529   退出码 0  5eaff1f22c697062d47a40e977adf8a691e00d7b（small-4 就是 main，没有自己的提交）
```

small-3 的冲突还在 `SWIM_QUIET` 后面。lootplus-1b 这边是 `EXIT_HOWS`、`LOOT_SEEN_KEEP_S`；small-3 这边现在是 `SHIP_WAIT_TOL_YD, DRY_DZ_YD`、`DRY_MAX_YD, SWIM_YD_S`、`DECK_LOW_YD, DECK_FIX_S`、`DECK_MOVE_MARGIN_S`、`ALL_OFF_S`，比上一轮多了几个。两边都保留，lootplus-1b 的在前（`resolve_small3.py`），没有剩下冲突标记，每个常量只出现一次。

## 6. 测试和 check.js

运行环境：`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，`TEMP` / `TMP` 指向私有目录。每棵树都是 `git archive` 导出的，六套测试逐个顺序跑：

```
                          lootplus  longmove  collector  decide  common  route
fa4b059                   283       488       280        1203    160     16     全部 OK
+ main / small-4（5eaff1f） 283       498       282        1232    179     16     全部 OK
+ small-2（b3dd313）        283       535       282        1285    179     16     全部 OK
+ small-3（解决后）          283       540       282        1235    179     16     全部 OK
```

check.js 用的是现场 `logs/*.jsonl` 的拷贝（09:03 拷的，9 个文件，41,387 行，拷贝而不是 junction）。fa4b059 上 93,422 条通过；main 合并树 93,427 条，small-2 合并树 93,435 条，small-3 合并树 93,443 条。全部 0 失败，0 行没有格式。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`_room` 的改派条件改成 `rule == "rest" or left`；`_give_left` 判"能去"改用 `plan._looter_reason`（带 `with_trades`、`_cfg_run()`）；选中的人已经排着这具尸体时，把 `left` 和 `quest` 并到他那个任务上；`NeverDestroy` 的 docstring 和注释（低 4）。
- `lootplus/tests/test_runner.py`：`PostApproval2`（`:2557` 起，9 条，含 24 种组合的防循环测试 `:2802`）。
- `lootplus/tests/mutations_run.py`：P1 ×3、P2 ×2、Y1–Y7；L3 room 跟着改（共 228 条）。
- `lootplus/README.md`、`docs/design-loot-plus-20261209.md`：硬保证改成"按名字拿不到"；5.3 的 bags_full 第 2 条和第 3 条写了低 1、低 2。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff d20eed6..fa4b059`。探针在 `%TEMP%\kiro-rvpa3\probes\`：上一轮的 `p_pa2.py`、`p_pa2_qg.py`、`p_host.py`、`p_y34.py`、`mut_pa2.py`、`apply_mut.py`、`resolve_small3.py`，这一轮新写的 `p_pa3_loop.py`、`p_pa3_text.py`、`p_pa3_text_new.py`。审查期间没有调游戏服务器、MCP wow 工具、`events`，没碰 8771 / 8772。现场工作树只读了 `logs/`，没有写。导出的树、合并树、日志拷贝和临时目录用完已删。

</details>

VERDICT: APPROVED
