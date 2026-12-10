# 小批次 2 批准后第二次复审：被拒过以后主力站着也算没带动（244c214..8eb6c37）

审查范围：`git diff 244c214..8eb6c37`，worktree `C:\Users\Administrator\Desktop\wow-small2`，分支 small-2，一个提交 8eb6c37，对应 review-small2-postapproval-20261210 的 Issues 1–3。行号都按 8eb6c37。

8eb6c37 的产品代码只改了 `_stall_goes_on`（`shared.py:1852-1878`），去掉 docstring 后和我上次在副本里试的 `patch_left.py` 按 AST 逐字相同：有 `follow_refused_once` 时和有 `follow_stall` 计数一样生效（不分主力），`again` 只在有计数时带，5 码内照旧不算。复跑结果和提交说明一致：`group_yd` 20–40 的 56 次从 25 次停下变成 0 次，默认 30 码的 28 次从 1 次变成 0 次，600 码跟随在哪都不动 101 秒，跟随正常 86 / 86 / 87 / 88 秒，12-04 两段重放不变，`group_yd=24` 从第 74 秒停下变成 107 秒到达。新加的三个测试在 244c214 上失败，z1、z8 都有测试钉住了，变异 113 / 113。这次有一个新的副作用：新分支没有 `FOLLOW_REACT_S` 的 1 秒余量。

**Watch for:** 被拒过以后，主力从站着起步、服务器跟随正常但晚一轮才动时，起步那一轮就算没带动：停掉跟随，接下来 10 秒改用 move_to（离主力 5 码外每 1.5 秒一次），被拒的记录又重新记下，下一次这样起步还会再来一遍。12-04 两段记录里，主力离开 5 码的起步共 71 次，跟随者那一轮还没动的有 3 次；把被拒的记录注入重放，8eb6c37 在这 3 次都走了过去，244c214 一次也没有（低，confirmed；线上只在同一段脱战里真被拒过一次以后才会出现）。改法只需要一个条件，副本上试过，所有数字不变。

**Verdict**: APPROVED

## High-level view

被拒过以后，跟随发出满 2 秒、角色没走 0.5 码、离主力超过 5 码就算没带动，`refollow` 直接走过去，不再要求先有重发计数。longmove 停下主力等 Owenheal 时不再卡满 40 秒。

副作用：第一条规则（1839-1846 行）要主力在 1 秒前就已经走了 2 码，给正常的服务器跟随留了约 1 秒的反应时间；新分支只看角色自己动没动。主力起步那一轮就离开 5 码、跟随者下一轮才动时，会被当成被拒。上次评审要补的只是主力站着的情形，新分支只管这一种、主力在走时照旧交给第一条规则，问题就没有了。

上次的 z1（C2_danger 的 20 秒上限）和 z8（0.6 码就忘）现在都有测试，对应的变异 a38、b45 被杀掉。

<details>
<summary>Issues (1)</summary>

1. **被拒过以后，主力刚起步那一轮就算没带动**（低，confirmed）：`_stall_goes_on`（`shared.py:1871-1873` 之后）在没有 `follow_stall` 计数、只靠 `follow_refused_once` 时，再要求主力从 `FOLLOW_REACT_S` 那个采样起站着（`dist(b["main"], main["pos"]) < FOLLOW_STILL_YD`，和 1847 行"站着"的定义相同），主力在走的情形交给第一条规则。补测试：被拒的记录还在、跟随正常，角色站在主力 2 码后，主力一轮走 7 码，角色下一轮才动：这一轮没有 follow_stalled 的 move，`follow_refused` 不更新。变异：去掉这个条件。

</details>

<details>
<summary>Details</summary>

### 复测

副本都用 `git archive` + Python tarfile 解开（`%TEMP%\s2pa2\old` = 244c214，`new` = 8eb6c37），探针是上次的 `cycle_sweep.py`、`probe_cycle.py`、`cycle_trace.py`、`replay_follow.py`：

```
                                          244c214       8eb6c37
group_yd 20–40 × k 0.8–1.1，56 次          25 次停下      0 次（95–132 秒到达）
group_yd 30 × 起点差 0–6 码，28 次          1 次停下       0 次
600 码，跟随在哪都不动                      101 秒         101 秒（follow_stalled 发 follow 2 次、走过去 7 次）
跟随正常，晚 0 / 1 / 2 / 3 秒起步            86/86/87/88   86/86/87/88
group_yd 24                               第 74 秒停下    107 秒到达
12-04 重放（rounds-1312 / -1525 副本）       治疗 14 / 7、法师 12 / 6 次 follow，没有 follow_stalled，两边相同
```

`astcmp.py`（去掉 docstring 比较 AST）：244c214 和 8eb6c37 之间产品代码只有 `decide/trees/shared.py` 不同；244c214 打上 `patch_left.py` 以后和 8eb6c37 相比，产品代码完全相同。README 和 `决策树/` 三个文件只加了"被拒过以后主力站着、离它超过 5 码也算没带动"这一句。把 8eb6c37 的 `test_follow_stalled.py`、`test_sight_walk.py` 放到 244c214 上运行，失败的正好是提交说明里说的三个：`test_a_main_who_stands_beyond_5_yd_walks_at_once`（591 行）、`test_the_mage_too`（655 行）、`test_the_follow_never_moves_it_group_yd_24`（721 行）。

### 新分支没有 FOLLOW_REACT_S 的余量

第一条规则要主力在"1 秒前就已经走了 2 码"，原因是服务器跟随正常时，跟随者大约 1 秒内才动起来（README；去掉这个条件时，12-04 的记录里有 3 次误触发）。`_stall_goes_on` 原来只在 `refollow` 重发过、角色还没动时生效，那时已经看到过跟随不动，所以不需要这个余量。8eb6c37 让它在整段脱战里、只要被拒过就生效，主力起步的那一轮也包括在内：

`probe_lat.py`（治疗的 Sim，闭环；跟随前 25 秒不动，之后正常，跟随者朝主力 1 秒前的位置走、停在 2 码外；主力走 21 码、站 6 秒，反复）：

```
8eb6c37，滞后 1 秒
37–40 秒  主力站在 63，治疗在 61（2 码），跟随开着
41 秒     主力 70（9 码），治疗还没动 → follow_stalled move "Owentank 9 yd: it 0.0 yd in 2 s, the follow was refused 18 s ago …"
42–50 秒  follow_main 照"跟随被拒"走：move_to 每 1.5 秒
51 秒     再发 follow；59 秒、77 秒又是一次
244c214   同一轮 b_follow 重发 follow（"9 yd, not moving 6 s"），42 秒起跟着走
```

25 秒以后，滞后 1 秒和 1.5 秒时 8eb6c37 有 3 次误判被拒、b_follow 发 11 次 move_to、follow 4 次；244c214 是 0 次、0 次、7 次。滞后 0 / 0.5 秒时两边都没有误判。

线上频率：`walkoffs.py` 数 12-04 两段记录里主力离开 5 码的起步（双方都脱战），治疗 31 + 1 次、法师 33 + 6 次，共 71 次，其中跟随者那一轮还没动 0.5 码的有 3 次（1312 的第 482 秒两人都是：主力一轮走了 12.3 码；1312 的第 545 秒法师：主力 5.7 码）。`replay_stale.py` 在每一轮前把 `follow_refused_once` 放回记忆，这 3 次在 8eb6c37 上都走了过去，244c214 上 0 次。另外 1525 的第 205 秒，治疗离站着的 Owenlight 11 码、8 秒没动，这是新规则本来要处理的情形，不算误判。

每次误判的代价有限：治疗照样走到主力站的地方，最大距离不比原来大（`probe_lat` 9 码对 14 码）。但跟随正常却被当成被拒，每次误判又会重新记下被拒，所以这段脱战里会一直重复。被拒的记录本来也不容易忘掉：244c214 上在这种滞后的跟随下它一直留到最后，因为起步那一轮 b_follow 的 5–10 码重发换了一次发送，站住的地方跟着作废；只是第一条规则有余量，不会误判。

副本里的改法（`%TEMP%\s2pa2\probes\patch_stand.py`，`fix` 副本）：没有计数、只靠 `follow_refused_once` 时，再要求 `FOLLOW_REACT_S` 那个采样到现在主力没走 `FOLLOW_STILL_YD`。复跑：56 次和 28 次都是 0 次停下，95–132 秒；600 码 101 秒；跟随正常 86–88 秒；`group_yd=24` 107 秒；12-04 重放不变；注入被拒的重放只剩 1525 第 205 秒那一次；`probe_lat` 和 244c214 逐项相同。`test_follow_stalled`、`test_follow_resend`、`test_shared_follow` 61 个测试全部通过。

### 验证

8eb6c37 副本，`PYTHONDONTWRITEBYTECODE=1`、`PYTHONIOENCODING=utf-8`，TMP / TEMP 指向 `%TEMP%\s2pa2\tmp`，依次前台运行：decide 1,303 个测试、longmove 526 个测试全部通过。check.js 用线上 `logs/*.jsonl` 的副本（60,728 行）：136,855 项通过、0 项失败、0 行缺格式。`mutations_small2.py` 在 wow-small2 里运行（只读，副本在 TMP 下）：基线通过，113 / 113 杀掉，副本里 0 个 `__pycache__`。

线上目录 `git -C C:\Users\Administrator\Desktop\wow-formal-control status --short`：10 个修改（route/ 下 9 个和 lootplus/config.json）、15 个未跟踪，和预期一致。wow-small2 里没有 `__pycache__`，除了这份评审没有别的改动。

</details>

<details>
<summary>文件</summary>

- `decide/trees/shared.py`：`_stall_goes_on`（1852-1878 行）认 `follow_refused_once`，`again` 只在有计数时带；`follow_stalled`、`refollow` 的 docstring。
- `decide/tests/test_follow_stalled.py`：`turn`（59 行，让法师的 Sim 也走）、`RefusedBefore` 的三个新用例（574、591、608 行）和重写的 `test_the_mage_too`（655 行）、`A600YdWalk.test_the_follow_never_moves_it_group_yd_24`（721 行）。
- `decide/tests/test_sight_walk.py`：`run_rounds` 加 `hp`，`test_c2_dangers_walks_to_the_main_give_up_after_20_s_too`（441 行）。
- `decide/tests/mutations_small2.py`：b43、b44、b45、a38，b30 跟着改。
- 文档：`decide/README.md`、`决策树/通用-决策流程.md`、`Owenheal-治疗-决策树.md`、`Owenfrost-法师-决策树.md`。

完整 diff：`git -C C:\Users\Administrator\Desktop\wow-small2 diff 244c214..8eb6c37`。探针和结果在 `C:\Users\Administrator\AppData\Local\Temp\2\s2pa2\` 下：`probes\probe_lat.py`、`lat_trace.py`、`replay_stale.py`、`walkoffs.py`、`patch_stand.py`、`astcmp.py`，`suite-*.txt`、`checkjs.txt`、`mut-small2.txt`。

</details>

VERDICT: APPROVED
