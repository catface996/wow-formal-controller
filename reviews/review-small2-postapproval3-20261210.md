# 小批次 2 批准后第三次复审：被拒过以后，主力刚起步那一轮不算没带动（4d7c533..ad58008）

审查范围：`git diff 4d7c533 ad58008`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，一个提交 ad58008，对应 review-small2-postapproval2-20261210 的 Issues 1。行号都按 ad58008。

ad58008 在 `_stall_goes_on`（`shared.py:1879-1882`）里加了一个条件：没有 `follow_stall` 计数、只靠 `follow_refused_once` 时，主力还要从 `FOLLOW_REACT_S` 那个采样起没走满 `FOLLOW_STILL_YD`。主力刚起步的那一轮交给第一条规则，它的 1 秒余量让晚一轮才动的正常跟随不被当成被拒。去掉 docstring 后，产品代码和 4d7c533 打上 `patch_stand.py` 的结果按 AST 相同；四个新测试在 4d7c533 上失败、在 ad58008 上通过，decide、longmove 和变异都通过。

**Watch for:** worker 提的时间点属实（低，confirmed）：被拒过以后、跟随确实不动时，主力站满约 3 秒再起步，b_follow 在起步那一轮重发 follow，这次发送让 2 秒窗口重新开始，走过去在起步后第 2 轮，比最早能判断的第 1 轮晚 1 秒。12-04 记录里起步那一轮重发的是 71 次里的 5 次，但跟随真不动时，被拒以后的起步基本都会这样。副本上试过一个加 3 行、改 2 行的改法，其他数字都不变。

**Verdict**: APPROVED

## High-level view

修复只动了这一处。Supervisor 的几条规则都没变：被拒过以后直接走过去（refollow 的 `before` 分支），C2_danger 走向主力的 20 秒上限（`healer.py` 不在 diff 里），B 要求主力 1 秒前就已经走了 2 码，被拒从站住 2 秒的地方算（`follow_moved_again`），主力站着时 5 码内不发（1877 行，在新条件之前）。注入被拒的 12-04 重放里，起步那一轮的误判从 3 次变成 0 次；1525 第 205 秒那次还在（治疗离站着的 Owenlight 11 码、8 秒没动），这个分支本来就是为它加的。

起步后第 2 轮的来历：跟随开着、离主力 5–10 码、站满 3 秒（或超过 10 码）时，b_follow 每 3 秒重发一次（2004-2010 行），每次受理后 `follow["sent"]` 都更新（1339 行）。B 的两条规则都要求 1.5 秒前那个采样不早于发送时间（1841、1873 行），所以起步那一轮重发以后，第 1 轮还没有有效窗口。这不算违反规则 (b)：(b) 去掉的是 follow_stalled 的两次重发，这里一次也没有，时间和已批准的 244c214 一样。8eb6c37 在起步当轮就走，但那一轮分不出跟随是不动还是只晚一轮，这正是上次报的误判，不能留。剩下的 1 秒可以去掉，因为对同一主力重发并不能说明跟随动没动。

<details>
<summary>Issues (1)</summary>

1. **被拒过以后，起步那一轮 b_follow 的重发让走过去晚 1 秒**（低，confirmed）：重发更新 `follow["sent"]`，B 的窗口重新开始，所以走过去在起步后第 2 轮而不是第 1 轮。可选改法：被拒过以后，同一主力的重发保留第一次发送的时间作窗口起点（`shared.py:1339`、1841、1873；测试 b' 改成第 25 轮，`group_yd=24` 改成 102 秒）。不改的话，把这个时间写进 README 和两份决策树，并修正 `_stall_goes_on` docstring 里的 "the first rule walks at once all the same"。

</details>

<details>
<summary>Details</summary>

### 复测

diff 改了 6 个文件：`shared.py` 加了 4 行代码，改了 docstring；README、`通用-决策流程.md`、`Owenheal-治疗-决策树.md` 各改一行；`test_follow_stalled.py` 加了 `set_off` 和四个测试；`mutations_small2.py` 加了 b46、b47，b44 的上下文跟着改。行尾逐个核对过：README 和 `通用-决策流程.md` 两边都是 CRLF（628 / 321 行），其余四个文件两边都是 LF，都没有 BOM。`astcmp.py` 比较的结果：4d7c533 打上 `patch_stand.py` 后，和 ad58008 只有两个测试文件不同。

把 ad58008 的 `test_follow_stalled.py` 放到 4d7c533 的副本上跑，四个新测试共 6 个失败（c 的三个 subTest 都失败）：a 和 b' 是第 24 轮没有 b_follow 的重发（4d7c533 那一轮已经走过去了），b 是第 18 轮就走了，c 是 482 秒治疗、482 秒法师、545 秒法师三处都出现了 follow_stalled。在 ad58008 上，这四个测试和整个 `test_follow_stalled`（49 个）都通过。

### 起步那一轮的重发

测试 b'（`set_off()`）的过程：第 16 轮发出 follow，主力在 2 码外站到第 23 轮，第 24 轮起每轮走 7 码，跟随始终不动。

```
版本        第 24 轮（起步）                  第 25 轮                第 26 轮
8eb6c37    follow_stalled 走过去             -                       -
ad58008    follow_main 重发                  -                       follow_stalled 走过去
F3         follow_main 重发                  follow_stalled 走过去    -
```

follow 在起步前不到 2.5 秒发出时（测试 b：第 16 轮发出，第 18 轮起步），b_follow 不重发，ad58008 在第 19 轮就走，也就是起步后第 1 轮。

12-04 记录（`start_resend.py`：replay_stale 的开环重放，每轮放回 `follow_refused_once`，起步的定义和 `walkoffs.py` 相同）：71 次起步里，b_follow 在起步那一轮重发的有 5 次（1312：治疗 482、587、598 秒，法师 482、545 秒），其中 482 秒两人和 545 秒法师就是上次的 3 次误判。另外 66 次没重发，因为记录里的跟随是正常的，角色 3 秒内走过。不注入被拒也是 5 次。这个数偏低：68 次有跟随记忆的起步里，跟随都已经发出至少 4.9 秒，如果跟随真不动、角色一直站着，每一次都会重发。闭环的 `start_delay.py`（跟随始终不动，主力走 21 码、站 N 秒，重复 10 次）只统计被拒以后的起步，数字是起步后第几轮走过去：

```
站的时间    8eb6c37       ad58008                       F3 / F1
20 秒      9 次第 0 轮    9 次第 2 轮（都先重发）          全部第 1 轮
6 秒       3 次第 0 轮    3 次第 2 轮、1 次第 1 轮         全部第 1 轮
10 秒      8 次第 0 轮    1 次第 2 轮、6 次第 1 轮         全部第 1 轮
```

站 10 秒时第 2 轮少，是因为 FOLLOW_REFUSED_S 到点重发的 follow 离起步不到 2.5 秒。longmove 里影响小：600 码 ad58008、F3、F1 都是 101 秒；`group_yd=24` ad58008 107 秒，F3 102 秒。

### 改法试验

F3（`patch_window.py`，ad58008 的副本，只改 `shared.py`）：

```python
        if r.get("ok"):
            old = m.get("follow")
            m["follow"] = {"id": a.get("target"), "sent": t}
            if old and old.get("id") == a.get("target") and m.get("follow_refused_once"):
                m["follow"]["window"] = old.get("window", old["sent"])
# follow_stalled 1841 行、_stall_goes_on 1873 行：f["sent"] -> f.get("window", f["sent"])
```

结果：`cycle_sweep` 的 56 次和 28 次都是 0 次停下；600 码 101 秒；跟随正常、晚 0 / 1 / 2 / 3 秒起步分别是 86 / 86 / 87 / 88 秒；12-04 重放治疗 14 / 7 次、法师 12 / 6 次 follow，没有 follow_stalled；注入被拒的重放只剩 1525 第 205 秒那一次。`probe_lat` 滞后 1 / 1.5 秒时和 ad58008 相同（follow 7 次，误判 0 次）；滞后 0 / 0.5 秒时多了 4 次 move_to、1 次 follow，因为探针里的跟随在起步后整 1 秒才开始工作，F3 在第 1 轮看到人没动就走了，那时跟随确实不动。decide 全套 1,307 个测试失败 2 个，就是 Issues 里那两个预期。

F3 的代价：被拒过以后，如果服务器跟随其实已经悄悄断了、这次重发让它恢复，F3 等 1 秒就判断，ad58008 等 2 秒，8eb6c37 不等。判错的代价最多是一次走过去、10 秒 move_to。

F1（`patch_hold.py`）是另一种做法：被拒过以后，主力刚起步（1.5 秒前到 0.5 秒前站着，之后走了 2 码）那一轮 b_follow 不重发。时间和 F3 一样都在第 1 轮，`group_yd=24` 还是 107 秒。还有一个附带变化：正常跟随下站住的地方不再被重发作废，`probe_lat` 滞后 1 / 1.5 秒时被拒的记录最后被忘掉（ad58008 一直留着）。F1 要改约 10 行，测试 a 第 24 轮"只有 b_follow 重发"的预期也要改。

### 验证

在 worktree 里，`PYTHONDONTWRITEBYTECODE=1`，TMP / TEMP 指向私有临时目录，依次前台运行：decide 1,307 个测试通过，longmove 526 个测试通过（`python -m unittest discover -s longmove/tests -t .`）。`mutations_small2.py`：基线通过（7 个模块），115 / 115 杀掉，副本里 0 个 `__pycache__`；b46、b47 都被测试 a 杀掉。check.js 这次没有重跑。

线上目录 `git -C C:\Users\Administrator\Desktop\wow-formal-control status --short`：10 个修改（route/ 下 9 个和 lootplus/config.json）、15 个未跟踪，和预期一致。wow-small2 里 0 个 `__pycache__`，除了这份评审没有别的改动。副本和探针放在 `C:\Users\Administrator\AppData\Local\Temp\2\s2pa3\`，已删除；上次评审的 `s2pa2\` 没有动。

</details>

<details>
<summary>文件</summary>

- `decide/trees/shared.py`：`_stall_goes_on` 的新条件（1879-1882 行）和 docstring。
- `decide/tests/test_follow_stalled.py`：`RefusedBefore.set_off`（672 行），测试 a（696 行）、b（714 行）、b'（730 行）、c（759 行），辅助函数 `recorded_start`、`no_stall`。
- `decide/tests/mutations_small2.py`：b46、b47，b44 的上下文。
- 文档：`decide/README.md`、`决策树/通用-决策流程.md`、`决策树/Owenheal-治疗-决策树.md` 各加了一句"主力要 1 秒前起就站着"。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 4d7c533 ad58008`。

</details>

VERDICT: APPROVED
