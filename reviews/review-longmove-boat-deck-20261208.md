# 码头阶段处理"提前走上甲板"的队员（longmove 813030f，基于 6d27fe7）

2026-12-08 04:15 米奈希尔港事故中，主力和跟随它的治疗、法师在全队上船之前自己走上了甲板。码头阶段没有察觉，船带着三个人开到黑海岸又开了回来。这个提交让码头阶段每一轮检查每个人的 transport 标志。船停着且全员就绪时，已在船上的人算作上船，其余人 board_transport；没就绪时，船上的人 leave_transport 回岸上等下一班；五人都在船上就直接坐；船开了而只有部分人在船上就以 split 停下。其余人的集合点从"主力当前位置"改成了"主力最后站在岸上的位置，离船不到 12 码就推到 12 码"。220 个测试全部通过。

Watch for：`_early_aboard` 两条"已处理"的路径都返回 None，所以 `_ride` 会接着跑码头逻辑。五人都在甲板、离开船不到 11 秒时，会被全部 leave_transport 下船，然后误报分队（confirmed，已复现）。transport 标志晚一轮显示，刚 leave_transport 的人下一轮仍被算作"已在船上"，结果只有另外两人上了船，船载着他们开走（confirmed，已复现）。"离船 12 码"按船的坐标量，而实地日志里甲板上最后一步的点离码头点约 32 码，所以"岸上点"可能还在甲板上（likely）。远端下船阶段只看 leave_transport 的回复，不核对 transport.on（confirmed）。

**Verdict**: NEEDS_CHANGES

## High-level view

用 transport 标志找出"提前上船"的人，再按船的状态和就绪情况分流，这个思路能处理事故的情形。严格服务器测试（已在船上的人不能再 board）锁住了"不重复上船"。问题在接口约定：`_early_aboard` 声明"返回 None 表示交给常规上船逻辑"，可它自己"已处理"的两条路径同样返回 None。停下之后、转入 ride 之后，码头逻辑还会在同一轮继续执行。

这个系统里 transport 标志本来就晚一轮左右：ride 阶段为此留了 2+2×status_s 秒的 settle，下船阶段要等 2+status_s 轮。新分支完全没有 settle，两个方向都会出错。刚下船的人仍被当成在船上，于是不给他发 board_transport，还会误判"船载着部分人开了"。刚走上甲板的人仍被当成在岸上，会收到走回岸上点的 move_to。

岸上点用离船坐标 12 码来判断"不在甲板上"，而实地的船身远不止 12 码。主力已在甲板上但标志还没显示的那一轮，`jetty` 会记下甲板上的位置。这个位置随后既是其余人的集合点，也是提前上船者下船后要走回去的点，又回到了事故当时的情形。

远端下船阶段没有改，不能保证 Supervisor 的第一点。每个人的 leave_transport 都回复 OK 就算下完，不看标志，回复过 OK 的人也不再重发。如果有人实际还在船上，下一段步行会进入没有时限的 transport 暂停。split 停下时，船上的人没人管，会像事故那样来回坐船。

码头阶段仍会被战斗和休息暂停，暂停期间不执行 off_deck，船可能载着提前上船的人开走，事后变成 split 停下。停下本身不给任何人发 move_to（坐船段里 `self.r` 不为空，`_stop` 不 halt），但返回值 bug 会让停下后还发出 leave_transport。电车路径没有改到：tram 时 `early` 恒为空，集合点代码只在坐船时运行。

测试世界的甲板只是一个点（船的坐标），leave 后人落在离船 3 码处，transport 标志没有跨轮延迟，守护也不会自己走上甲板，所以上面三个问题都测不到。"全员已在船上"那个测试离开船还有约 30 秒，恰好绕过了返回值 bug。

<details>
<summary>Issues (12)</summary>

1. **`_early_aboard` 返回 None** — `_stop`、`_wait` 没有返回值，停下或转入 ride 后码头逻辑继续跑：五人都在甲板且离开船不到 11 秒时会被全部带下船并误报分队，split 停下后还会发 leave_transport 并写回 wait。两条路径改为返回 True（或调用后检查 `self.phase` / `r["stage"]`），并补这两个测试。
2. **leave 后的旧标志被算作已上船** — 就绪路径把刚 leave_transport、标志还没消失的人计入 boarded，只给其余人发 board_transport，结果两人被船带走。leave 后 settle（2+2×status_s）秒内不算 early，就绪路径等 settle 过去再上船。
3. **leave 后立刻判"船开了"** — 开船前 1-2 秒 off_deck 成功，下一轮的旧标志让它误报 split。"部分人在船上"的判断同样要等 settle。
4. **刚上甲板者收到走回岸上的 move_to** — 集合循环用的是旧标志；船停着时 move_to 能把人带下甲板，之后旧标志又把他算作已在船上。标志刚变化的人暂缓发 move_to。
5. **12 码岸上点落在甲板上** — `SHIP_CLEAR_YD` 按船坐标量，实地甲板点离码头点约 32 码，`jetty` 会记下甲板上的位置。岸上点改用步行结束时的位置，只接受离船更远的更新；"下了船"改为看标志连续为 false；距离改成配置项，并在米奈希尔港实测。
6. **下船阶段只认回复** — 回复 OK 就算下完，不看 transport.on，也不重发。完成条件改为全员标志连续 2+status_s 轮为 false，船停着时对仍在船上的人重发 leave_transport；同时更正提交说明里的说法。
7. **split 后船上的人无人处理** — 停下原因里写明谁在船上、到对岸需要 leave_transport，或者由 longmove 继续把他们带下船。
8. **码头暂停期间不执行 off_deck** — 战斗或休息暂停时，船可能载着提前上船的人开走。暂停期间也执行 off_deck，或在 README 写明这个限制。
9. **全员在船但看不到船** — `car` 为 None 时会以 `r["car"] = None` 进入 ride，之后既找不到船，也不会进入下船阶段。这种情况改为等待。
10. **同一条船无法核对** — status 只提供 `transport.on` 布尔值，五人都在船上的路径不知道他们上的是否是 `car`。如果 status 的 transport 带 id，记下来并核对。
11. **测试世界的点状甲板与无延迟标志** — 增加跨轮标志延迟、离船坐标 ≥ 12 码的甲板点、守护自己走上甲板的建模，覆盖上面 1-6 项。
12. **常量注释错位** — `engine.py:99-100` 把 `START_AT_MAIN_YD` 的注释接到了 `SHIP_CLEAR_YD` 那一行后面，`START_AT_MAIN_YD` 没有注释了。

</details>

<details>
<summary>Details</summary>

### `_early_aboard` 的返回值让码头逻辑继续执行（confirmed）

`engine.py:2152-2172`：docstring 写的是 "-> an answer, or None"，调用方 `engine.py:2261-2263` 只在 `ans is not None` 时 return。两条"已处理"路径是 `return self._stop(...)`（2165）和 `return self._wait("ride", ...)`（2172），而 `_wait`（1254）和 `_stop`（1297）都不返回值。

```python
ans = self._early_aboard(alive, early, car, cars, mp, now)
if ans is not None:          # 永远是 None
    return ans
...
if car.get("state") != "docked" or far or (left is not None and left < need):
    if early:
        self._off_deck(early, car, now)      # 停下之后 / 刚转入 ride 之后仍会执行
```

两种后果都用临时脚本复现过（`C:\Users\Administrator\AppData\Local\Temp\lm_boat_probe.py`，在仓库外，用测试里的 World 和 Shuttle）。

第一种后果在"五人都在船上"这条路径。船停着，离开船只剩 9 秒（少于 need = 10 + 0.2×5 = 11 秒），五人都在甲板上。`_early_aboard` 记下 board（walked_on 是五个人），把 stage 设成 ride，返回 None。接着 `_ride` 走到"没就绪"分支，`_off_deck` 给五个人都发了 leave_transport。之后 ride 阶段看到五人都不在船上，split 停下："Owentank、Owenlight、Owenheal、Owenfrost、Owenblade 不在船上，队伍分开了"。不加标志延迟的原版 World 也是这样。时间够的时候会走到 `_board`，不发调用，只多记一条 board 事件，所以 `test_everyone_on_deck_early_rides`（dock_s=40）能通过。

第二种后果在 split 停下。船已开动但仍在码头 60 码内，`_stop` 之后同一轮又走到 `_off_deck`，给船上三个人发了 leave_transport（测试世界以 still moving 拒绝）。然后 `_wait("car", "...先下来，等下一班")` 把 `self.wait` 写回停下后的状态，事件流里 stop 后面跟着一条 wait。真实服务器如果接受航行中的 leave_transport，人就会掉进海里。船已离开码头范围时（`car is None`），停下之后会走到 `wait_max` 检查。提前上船的分支一直跳过这项检查，`r["t0"]` 可能早已超时，这时会第二次 `_stop`，产生第二条 stop 事件和第二次 notify。

修法：两条路径改成 `self._stop(...); return True` 和 `self._wait(...); return True`，或者在调用后检查 `self.phase != "moving" or r["stage"] != "dock"`。

同一个函数里还有一个小缺口。五人都在船上但 `car` 为 None，主力 60 码内也找不到船时（例如这一轮所有人的 look.transports 都是空的），会以 `r["car"] = None` 进入 ride。ride 阶段只在 `r["car"]` 不为空时才按距离找船，所以会一直显示"坐船（看不到它）"直到 ride_max，没有下船阶段。

### transport 标志晚一轮：两个方向都会拆散队伍

**刚下船的人被算作已上船（confirmed，已复现）。** `_off_deck` 发出 leave_transport 后，`early_left` 只用来限制重发频率，就绪路径（2290 `r["boarded"] |= set(early)`）不看它。复现：主力和两个跟随者在甲板上，Owenlight 和 Owenblade 还在 40 码外，于是 off_deck。下一轮这两人走进 40 码，前三人的标志仍是旧值 true。前三人被算作已上船，只有后两人收到 board_transport，stage 转入 ride。几秒后 ride 阶段发现前三人不在船上，split 停下。此时 Owenlight 和 Owenblade 在停着的船上，没有人带他们下来，船开走，正好是事故的镜像。

**刚下船就被判"船开了"（confirmed，已复现）。** 开船前约 2 秒有人走上甲板，off_deck 成功。下一轮船已开动，标志还是旧值，`_early_aboard` 判定"Owentank、Owenheal、Owenfrost 走上了船，船开了"并 split 停下，而五个人其实都在码头上。结果安全，报告错误。

**刚走上甲板的人收到走回岸上的 move_to（likely）。** 集合循环（2254-2258）用 `not mem[n].get("transport")` 排除船上的人，用的也是旧标志。复现中，Owenheal 上甲板的下一轮就收到了走向岸上点的 move_to。服务器报错原文（`wow-formal-control/logs/longmove.jsonl` seq 1150）是 "wait until it stops ... then leave_transport or move_to off it"，说明船停着时 move_to 能把人带下甲板。这个人会被带下船，而下一轮旧标志又把他算作 early，就绪时不给他发 board_transport。

ride 阶段已有现成的做法：`settle = 2.0 + 2.0 * status_s`。码头阶段需要同样处理：leave_transport 后 settle 秒内，这个人既不算 early，也不能作为"船载着部分人开了"的依据，就绪路径要等 settle 过去再上船。集合循环对标志刚变化的人也需要类似的过渡。

### 岸上点与实地几何（likely）

`SHIP_CLEAR_YD = 12.0` 按船的坐标（transport 原点）量距离，在两处被当作"不在甲板上"的判据。一处是 `jetty` 的更新（2250-2252）：主力标志为 false 且离船 ≥ 12 码，就把当前位置记为岸上点。另一处是 `_land_point`：离船不到 12 码时，沿"船到岸上点"的方向推到 12 码。

实地数据和这个尺度对不上。`wow-formal-control/logs/longmove.jsonl` 里，这次步行的终点（码头点，seq 1127 actual_end）是 (-3709.5, -575.1)，最后一步（seq 1146）是 (-3696.7, -604.8)，相距约 32 码，而 Supervisor 说最后一步落在甲板上。README 写明码头点大多就是船停靠的位置，所以船身远不止 12 码。按这个几何，主力走上甲板后、标志显示之前的那一轮，它离船约 30 码，满足"≥ 12 码且标志为 false"，`jetty` 就记下了甲板上的点。标志显示后 `jetty` 不再更新，这个点成为其余人的集合点，也是主力 leave_transport 后要走回去的点，也就是它正站着的地方。结果和事故里"其余人被叫到甲板上"一样。leave_transport 后主力还在甲板上往回走时，标志已经是 false，同样会把甲板上的点记为岸上点。

几何上有一个矛盾需要作者权衡：上船的够得着距离（ship_board_yd 38 码，far 判定 40 码）和甲板范围（≥ 30 码）几乎重叠，"能上船又不在甲板上"的窗口很窄。原地 halt 被否掉，就是因为人会离船 44 码。可选方向：岸上点固定为步行结束时的位置（段开始时记下的 `jetty`），只接受离船更远的更新；用"标志连续 settle 秒为 false"判断真的下了船；距离改成配置项，并在米奈希尔港实测停靠时的船坐标和甲板大小。

### 远端下船阶段与 Supervisor 的第一点（confirmed）

```python
done = set(alive) <= r["left"] or (not on and r["off_ticks"] >= 2 + float(v.get("status_s") or 1))
```

`engine.py:2343`：每个人的 leave_transport 都回复 OK 就算下完，不看 transport.on。循环（2356-2362）跳过已在 `left` 里的人，回复过 OK 的人不会再收到 leave_transport。提交说明里"一直发 leave_transport 直到每人的标志都关掉"和代码不符。复现：让 Owenblade 的 leave_transport 回复 OK 但人仍在船上。下船阶段一轮就结束，下一段步行进入 `transport` 暂停（"Owenblade 在飞行 / 交通工具上"），这个暂停没有时限（`_pause_reason` 1102-1104）。longmove 不会再发 leave_transport，船载着他开走。暂停事件会唤醒 `/api/longmove/wait`，代理能看到，但 longmove 自己不处理。

回复 OK 后人是否可能仍在船上取决于服务器：如果 leave 只解除挂靠而人还站在甲板上，可能像上船时那样被重新挂上。要满足"到岸确认每人 transport.on 为 false"，完成条件应改为全员标志连续 2+status_s 轮为 false；船还停着时，对仍显示在船上的人每 resend_s 重发一次 leave_transport，不管之前是否回复过 OK。

split 停下这条路径根本不经过下船阶段，船上的人会被带到黑海岸再带回来，和事故一样。停下原因里至少应写明"X 在船上，到对岸需要 leave_transport"，方便代理接手。

### 码头阶段的暂停与"同一条船"

`tick` 只对 board、ride、leave、exit 免暂停（1018），码头阶段不在其中。战斗暂停和休息（最长 rest_max_s 120 秒）期间不会调用 `_ride`，off_deck 也不会执行（confirmed）。有人在甲板上时码头附近打起来，船可能载着他开走，暂停结束后变成 split 停下。这不满足"只在五人都在同一条船上时开船"。战斗暂停开始时 `_halt_main` 给主力发的 move_to 是原有行为，主力在航行的船上时会被服务器拒绝。

status 只提供 `transport.on` 布尔值（`collector/record.py:_aboard`），五人都在船上的路径没法核对他们上的是不是 `car` 那条船。米奈希尔港两条航线的船停在不同栈桥，风险低。

### 测试

`strict_board` 和 `no_leave` 两个开关加得好，分别锁住了"不重复 board"和"下船失败就 split"。

`deck_world` 的局限让它测不到上面的问题。甲板是一个点：船上的人每轮被钉在船的坐标上，leave 后落在船坐标 +3 码，所以 12 码规则在测试里总是成立。第 1 个测试"不在 8 码内"的断言也建立在同一假设上。没有跨轮的标志延迟：新测试都没开 `wd.lag`，而 `World.lag` 只模拟同一轮内的延迟（`transport_seen` 在 advance 开头复制），调用结果下一轮照样可见，模拟不出这个系统要容忍的"晚一轮"。没有守护自己走上甲板的建模：`GUARD_FOLLOW` 在主力上船后就停止跟随，挂靠只能靠钩子直接设置，等船期间反复走上甲板的循环没有覆盖。`test_everyone_on_deck_early_rides` 只检查 `boards[0]`，时间又留得够，发现不了返回值 bug。`test_a_ship_sailing...` 没有断言停下后不再发出调用。

没有测试的情况：五人都在甲板、离开船不到 need 秒；split 停下后不再发出调用；一轮延迟下"off_deck 后下一轮其余人就绪"和"开船前 2 秒 off_deck"；甲板点离船 ≥ 12 码时 `jetty` 和岸上点的取值；下船阶段 leave 回复 OK 但标志仍为 true；码头阶段暂停期间有人在甲板上。

</details>

<details>
<summary>File map</summary>

- `longmove/engine.py`：新增 `SHIP_CLEAR_YD`；坐船段开始时记下 `jetty`、`early_left`；新增 `_early_aboard`、`_land_point`、`_off_deck`；码头阶段集合点改为岸上点，增加提前上船分支；就绪时已在船上的人计入 boarded。
- `longmove/tests/test_engine.py`：World 增加 `strict_board`、`no_leave`；新增 `deck_world` 和四个测试（1384-1474）。
- `longmove/README.md`：坐船一节说明提前上船的四种处理。

完整 diff：`git diff 6d27fe7 813030f`（工作区 `C:\Users\Administrator\Desktop\wow-lm-boat`）。

</details>

Verdict: NEEDS_CHANGES
