# loot+ 1b 批准后第四轮：skip 行写出"跳过他这份"

审查对象是 `git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff d413962..5b5c03d`（一个提交 5b5c03d），对应 `reviews/review-lootplus-1b-postapproval3-20261210.md` 的 Issue 1。`_room` 把剩下的东西再派出去时，任务的 rule 不是 `rest`（也就是他自己那份带着 `left`）就在 why 前面加"跳过他这份，"：变成"包满：跳过他这份，剩下的东西换成 X"，没人能捡时是"包满：跳过他这份，留在尸体上的东西没有空格够的人能捡"。rule 为 `rest` 的任务文字不变。

改法正确（confirmed）。两个分支的文字都对，行为没有别的变化，渲染器能格式化新文字，两条 PA3 变异都被杀，lootplus 283 条、longmove 488 条测试全过。

Watch for：两条低，不阻塞。"没人能捡"加"他自己那份"的文字没有测试钉住，只把这个分支改坏的变异能存活（confirmed）。README、设计文档和 `_room` 的 docstring 里还没有写这两句新文字（confirmed）。

**Verdict**: APPROVED

## High-level view

代码只改了 `lootplus/runner.py:1400-1402`：`own = t.get("rule") != "rest"`，`own` 时 why 去掉"包满："前缀，接到"包满：跳过他这份，"后面。返回值、`_vendor` 的调用和 `done=False` 都没动，所以只有文字变了。汇总（`run["skipped"]`）和 skip 行用同一个 why。

测试 `PostApproval2.test_a_share_given_to_one_already_going_there_is_passed_on_without_room`（`test_runner.py:2576-2608`）钉住"换成 X"这一支：queued（rule `can`）要"包满：跳过他这份，剩下的东西换成 Owenheal"，new（rule `rest`）要"包满：剩下的东西换成 Owenheal"。"没人能捡"这一支只由探针验证过，没有测试。

<details>
<summary>Issues (2)</summary>

1. **"没人能捡"加"他自己那份"没有测试**（低，confirmed）：把 `runner.py:1402` 的 `if own` 改成 `if own and k` 后，lootplus 283 条全过，这时 queued 场景写出的是 `LEFT_NOBODY_WHY`，不带"跳过他这份"。改法：在上面那条测试里加一个"Owenheal 也没空格"的情况，断言"包满：跳过他这份，留在尸体上的东西没有空格够的人能捡"。可以再加一条 PA3 变异（`if own and k`）。
2. **文档没写新文字**（低，confirmed）：`lootplus/README.md:83`、`docs/design-loot-plus-20261209.md:311` 和 `:521`（skip 文字列表）、`runner.py:1371` 的 docstring 仍然只写"包满：剩下的东西换成 X"和 `LEFT_NOBODY_WHY`。改法：补上两句"包满：跳过他这份，…"，并写明只在 rule 不是 `rest` 时出现。

</details>

<details>
<summary>Details</summary>

## 两个分支的文字（探针 `p_pa4_nobody.py`）

探针用的是上面那条测试的场景，只改一处：Owenlight 包满的同时，其他人的空格也设为 0，这样 `_give_left` 选不出人。

```
queued  task [('can', [2589])]   skip [Owenlight 包满：跳过他这份，留在尸体上的东西没有空格够的人能捡]  done, need_vendor 1, 无 destroy
new     task [('rest', [2589])]  skip [Owenlight 包满：留在尸体上的东西没有空格够的人能捡]              done, need_vendor 1, 无 destroy
```

"换成 X"这一支由测试本身覆盖。探针在临时目录里，用完已删。

## 渲染器

`main.js:512` 和 `renderer/renderer.js:853` 只要 why 里有"包满"，就把 skip 行归到 `bags`，文字是"who：corpse why"，所以两句新文字都能格式化。check.js 新加的例子（`heal-guard-app/test/check.js:363-365`）只用了"换成"那一句。check.js 用现场 `logs/*.jsonl` 的拷贝（9 个文件，45,533 行）跑：103,132 条通过，0 失败，0 行没有格式。

## 变异

`mutations_run.py` 只跑了 7 条：四个 target 的基线都 OK。PA3 "never names his own share"（`own = False`）被杀，1 条失败；PA3 "names his own share for a rest task too"（`own = True`）被杀，4 条失败。抽样的 L3 room ×2、P1 room、Y6、"A: a fight ends the run"也都被杀。

</details>

<details>
<summary>File map</summary>

- `lootplus/runner.py`：`_room` 的再派出分支，`own` 时 why 前加"跳过他这份，"（`:1400-1402`）。
- `lootplus/tests/test_runner.py`：docstring 和 queued / new 两种情况的 skip 断言（`:2581-2583`、`:2606-2607`）。
- `lootplus/tests/mutations_run.py`：PA3 两条（`:596-602`）。
- `heal-guard-app/test/check.js`：例子"skip own share and leftover passed on"（`:363-365`）。

完整改动：`git -C C:\Users\Administrator\Desktop\wow-lootplus-1b diff d413962..5b5c03d`。测试在 `%TEMP%\kiro-rvpa4\` 下用 `git archive` 导出的树里跑，`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TEMP / TMP 指向私有目录，用完已删。现场工作树只读、只拷贝了 `logs/*.jsonl`，状态是 route/ 下 9 个修改、15 个未跟踪文件，和预期一致。没有调游戏服务器、MCP wow 工具、`events`，没碰 8771 / 8772。

</details>

VERDICT: APPROVED
