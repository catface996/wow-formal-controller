# 慢坡上的卡住次数按"路线变短"重新计数（longmove Walker，2958ca8）

2958ca8 在 `Walker._strike` 里加了一个重新计数的条件。主力这次卡住时，沿当前路线还要走的码数（新函数 `_route_left`）如果比上次卡住、重新规划之后少了 `stuck_progress_yd`（10）以上，这次就算第 1 次。要解决的是 2026-12-07 21:11 湿地陡坡的情况：每次重新规划主力都往上走 11–13 码再停住，而旧逻辑只看离上次卡住点的直线距离（`stuck_reset_yd` 20），连续 3 次就把一趟本来走得到的移动停掉了。新的慢坡测试在旧代码上失败（停在 [42,0,0]），新代码下 176 个测试全部通过。

Watch for：比较的基准只是"上一次重新规划后那条新路线还剩多少"，不是这一段里到过的最近位置。如果重新规划让主力在两个被挡住的点之间来回绕（每次先往旁边走 10 码以上，再撞墙），每次都算"少了 10 码"，计数一直是 1，这趟移动永远不会停（confirmed，模拟：旧代码 48 秒停下，新代码 3000 秒里卡住 230 次还在走）。

**Verdict**: NEEDS_CHANGES

## High-level view

`strike_left` 是在 `_plan_walk` 之后算的，这时 `_carrot` 已经把 `w["i"]` 推进过了。所以主力原地不动时，下次卡住在同一条路线上得到的是同一个值，不会误清零。这个值存在每个步行段新建的 `self.w` 里，不会从上一段或上一趟带过来。没有路线时 `_route_left` 返回 None，不会触发清零；`_plan_walk` 停掉移动以后，存下来的值也不会再被用到。

漏洞在于"变短"这个量在整段里不是单调递减的。新路线开头绕出去的那一段，主力走完也算进展，下一次重新规划又可以绕回来，所以清零次数没有上限。而且没有别的机制兜底：`check_stall` 只看一轮 tick 有没有跑完，`timing()` 按到终点的直线距离算剩余时间，执行者轮询时看到的预计到达时间永远在未来。旧代码里也有这个洞，但只在来回 ≥20 码（`stuck_reset_yd`）时出现，这次把门槛降到了大约 10 码。

修法很小：`strike_left` 改成记录本段卡住时见过的最小剩余路线，只有比这个最低值再少 10 码才清零。这样清零次数不会超过路线总长除以 10。我在临时拷贝里验证过，两个慢坡测试仍然通过，10–16 码的来回在第 3 次停下。24 码的来回还是不停，那是旧的 `stuck_reset_yd` 漏洞，不在这次范围内。

有两次重新规划不会更新 `strike_left`，这时下次卡住是跨路线比较。一次是战斗后的重新规划（`_resumed(replan=True)`）：战斗里主力被带着往前走了 10 码以上，计数也会清零（confirmed，影响小）。另一次是在截断路线的终点重新规划（engine.py 1643–1647）：`_route_left` 量的是到这一截终点的距离，而新的一截通常更长，所以不会清零，结果偏向多算一次卡住，属于 fail-closed。飞行段和坐车段没有 `w`，不受影响。只重启 longmove 是安全的：新键有默认值，仓库里没有 `longmove/config.json`，`w` 只在内存里，stuck 事件新增的 `route_left_yd` / `gained_yd` 也没有代码解析（page.js、live.py、http.py 都不读）。

12 码一次的慢坡测试在旧代码上失败，4 码测试在新旧代码上都通过，起回归保护作用。两个测试都用直线 `path_plan`，`_route_left` 等于到终点的直线距离，所以路点跳过、绕路、换路线这些情况都没测到。也没有测试检查"重新规划让主力来回绕"时会停下。

<details>
<summary>Issues (2)</summary>

1. **来回绕路永远不停**（confirmed）：`strike_left` 改成本段最低值 `min(prev, left, 新路线的 left)`，只在创新低 `stuck_progress_yd` 时清零。
2. **缺来回绕路的测试**（confirmed）：补一个测试，`path_plan` 从 A 绕到 B、从 B 绕回 A（相距 ≥10 码，中间是墙），断言第 3 次卡住时停下。这个测试在当前提交上会失败。

</details>

<details>
<summary>Details</summary>

### 绕路的重新规划让计数一直停在 1

`_strike`（engine.py 1673–1686）拿这次的 `left` 和 `w["strike_left"]` 比，而 `strike_left` 是上次卡住以后，在新路线上从卡住点量出来的长度。新路线如果先横走一段再往前，横走的长度也算在里面。主力走完横走、又被同一道墙挡住时，`left` 少掉的正好是横走那段，可它离终点一点也没近。

```
            墙 x=100.5（导航网格上没有）
  A (100.5, 0)  ── 规划先横走 10 码 ──>  B (100.5, 10)
       ^                                     |
       └──────── 规划先横走 10 码 ───────────┘

  在 A 卡住，从 A 规划：A → (100,10) → (130,10) → 终点     strike_left ≈ 10 + 30 + 270 = 310
  走到 B 被挡住：       left ≈ 29.5 + 270 = 299.5           gained 10.5 → 计数回到 1
  从 B 规划：B → (100,0) → (130,0) → 终点                   strike_left 又是 ≈ 310 …
```

`_carrot`（1741–1756）的跳点规则不会跳过横走的路点，因为 `d(A,(130,10)) = 31.2` 大于 `d((100,10),(130,10)) = 30`，所以这种路线形状不需要什么巧合。我用测试里的 `World` 做了模拟，墙在 `advance` 之后生效，`path_plan` 按主力在哪一侧交替给出路线，脚本只放在 %TEMP%。来回 6 码时，新旧代码都在 44 秒、第 3 次卡住时停下。来回 10、12、16 码时，ca6a52b 在 48–50 秒、第 3 次停下；2958ca8 跑了 3000 秒还在走，卡住 230 次，strike 一直是 1，gained 在 10.2–16.4 之间。来回 24 码时新旧代码都不停，这是旧的漏洞。真实情况下，`path_plan` 要从墙边的点给出"先绕开、再撞同一障碍"的路线，这在导航网格上没有的栅栏、物件旁边可能发生。2026-12-06 暴风城的来回走是同一类问题，那次只来回 2–4 码，靠 `no_progress` 抓到了。

建议的改法在 1685 行：

```python
out = self._plan_walk(mem, mp, seg)
lows = [x for x in (prev, left, self._route_left(mp)) if x is not None]
w["strike_left"] = min(lows) if lows else None   # 本段卡住时见过的最少剩余路线
return out
```

在慢坡上，每次卡住都会创出新低，计数照样重置。两点来回时，最低值一直停在约 299.5，第 3 次就停下。临时拷贝里 engine 测试全过，唯一的错误是 test_http 在临时目录里找不到 `data/coords-1.12.1/...`，属于环境问题。新路线比旧路线长的时候（真的绕路），主力要先补回这段差距才能清零。这不会比旧代码更松，`stuck_reset_yd` 照常起作用。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：`_strike` 按剩余路线重新计数，stuck 事件带 `route_left_yd` / `gained_yd`；新增 `_route_left`（1666–1696）
- `longmove/config.py`：新增 `stuck_progress_yd` (10, 3–100)
- `longmove/tests/test_engine.py`：`Stops.slope` 和两个慢坡测试（724–756）
- `longmove/README.md`：卡住参数表的一行

完整 diff：`git diff ca6a52b 2958ca8 -- longmove`

</details>

**Verdict**: NEEDS_CHANGES
