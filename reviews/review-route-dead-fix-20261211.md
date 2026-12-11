# 审查：route 死点误判修复（038d18b..0083aa9）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-routefix`，分支 route-dead-fix，`git diff 038d18b..0083aa9`：88365a4（第 1 条）、ad8838f（第 2 条）、e83bd79（第 3 条）、0083aa9（`route/tests/mutations_routefix.py`）。基线 038d18b = 4470f00 + `wip-route-snapshot`（线上未提交的 route/ WIP，按字节提交，本次不审）。依据：Supervisor msg_1a611ef148a4 b；msg_9604d878589e（"no_path 落在点上记为 unknown"已确认，不再讨论；WIP 问题要分级，10 码合并要给出修法）。行号按 0083aa9。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

这次修复让一次停在点上的 no_path 不再把点判成"不在可行走的地面上"（死点）：新判定返回 unknown，缓存里 `actual_end` 离点 2 码以内的旧条目什么也不记。飞行点和码头（双方阵营、各自容差以内）不会成为死点，同一地图上不到 1 码的步行不受任何结论阻挡。三条都在实现者说的位置做到了，没有越界。复跑全部通过：route 40（新增 10 条在 038d18b 上 9 FAIL、1 ERROR，旧 30 条没改），longmove 700，mutations_routefix 基线通过后 29/29 杀死。离线复现用 03:14 之前的备份缓存：038d18b 上米奈希尔港 → 铁炉堡是"没有找到路线"，HEAD 上是飞行 104 秒（1分44秒），回程 144 秒（2分24秒）。

**Watch for:** 留下来的 4 个死点里，`0:-4840,-1330,508` 是铁炉堡的矿道地铁入口，也就是 `longmove/links.json` 里 Deeprun Tram 的 a 端（相距 0.6 码）。线上缓存现在还有这两条记录，时间戳 1796768205，和飞行点那条误判是同一次（2026-12-08 22:16，Owentank 在 `-4928,651,249`）。同一份缓存里，Owentank 实测过一条走到入口的 12 码步行，入口和铁炉堡飞行点之间也记着连通。两条记录都没有 `actual_end`，第 1 条的旧条目规则判不了；第 2 条只保护飞行点和码头，不管 link 端。所以从铁炉堡出发的规划用不上地铁（中，confirmed）。探针：从入口 20 码外到暴风城入口 20 码外，只认识铁炉堡飞行点时，线上缓存给出 739 秒的直线步行；去掉这两条记录后是步行 4 秒 + 地铁 240 秒 + 步行 3 秒，共 247 秒。另外，线上 main 在 03:45:27 快进到了 e4f8ede（small-10），route-dead-fix 不能再直接快进，要先合并；重启 longmove 时 small-10 的 loot+ 代码也会一起上线。

**Verdict**: NEEDS_CHANGES

## High-level view

第 1 条的新判定在 `reached()`（`verify.py:68-74`）：no_path 的 `actual_end` 在点的 3D 容差以内时返回 unknown，没有 `actual_end` 或更远时才是 off。旧条目由 `Components.note`（`verify.py:123-134`）用 `on_point`（`verify.py:159-165`，`ON_POINT_YD = 2.0`）判断。缓存键取整到整码，最多偏 0.87 码，而所有地点的容差至少 5 码，所以旧条目规则不会放过一个新检查仍会判成 off 的点。unknown 不进缓存：规划按估算接受这段步行，答案里带"没能确认可达"的警告，过了 `RECENT_S`（120 秒）再问一次。铁炉堡这条路线成功不靠 unknown。米奈希尔港 → 铁炉堡没有步行段（0 码步行在 `planner.py:102` 被去掉），离线复现成功靠的是 `on_point` 和保护半径。

第 2 条的保护半径就是每个地点自己的 3D 容差：飞行点 10 码，有实测栈桥点的码头 10 码，海上停靠点 40 码。半径内一个真正的死点只失去缓存里的阻挡，每次请求会多一次 `path_plan`。新结论仍是 off 时，起点 / 终点照样报"不在可行走的地面上"，中间点照样在这次请求里绕开，所以越界的代价只是调用次数。飞行点正下方 30 码的点仍是死点（`test_route.py:523-541`）。缺的是 link 端，见上。

第 3 条（`EdgeCache.blocked`，`verify.py:200-206`）用的是规划器自己的 `SAME_SPOT_YD`（1 码）。规划器本来就把这么短的步行从答案里去掉，它们从不验证、也从不走，所以放行它们藏不住任何真实的隔断：楼层、电梯两端的高差都远大于 1 码。

测试和变异钉住了三条规则的每一行和每个阈值，没有存活的变异。`test_cached_off_entries_of_the_live_cache`（`test_route.py:502-510`）断言地铁入口还是死点，注释只说"没有 actual_end，无从判断"，没指出它是 link 端。

WIP 问题里，最要紧的是 `_route` 把 3D 10 码内的角色并成一片（`service.py:183-188`），中，应单独开后续小批，不用卡住这一批。没存 `actual_end` 是这次地铁入口清不掉的原因，低，适合和 10 码合并放在一起修。其余是低或细节。

部署：线上树的 9 个 route/ 文件仍与 038d18b 按字节相同，缓存在 03:14:36 清理后没再写过。在单独的 worktree 里把 route-dead-fix 合进 e4f8ede；先停 longmove，再在线上树执行 `git checkout -- route/` 和快进，然后启动 longmove。只有 longmove 要重启，没有别的进程导入 route。

<details>
<summary>Issues (9)</summary>

1. **地铁入口（link 端）不受保护**（中，confirmed）— `service.py:41-42` 只保护 flight / dock，线上缓存里铁炉堡地铁入口 `0:-4840,-1330,508` 是死点（两条没有 `actual_end` 的 off_side，和飞行点同一次误判），从铁炉堡出发的规划用不上地铁。加上 `"link"`，补一个服务级测试和一个去掉 `"link"` 的变异；退一步，至少在部署时备份缓存后删掉这两条。
2. **线上 main 已到 e4f8ede**（低，confirmed）— route-dead-fix 不能再快进。在单独的 worktree 里合并，longmove 停着时再快进线上树；重启 longmove 会同时上线 small-10，要和它的上线安排对齐。
3. **fixture 测试把地铁入口当成应有的死点**（细节，confirmed）— `test_route.py:505` 的注释没说这是 link 端。修第 1 条时加一个带 longmove links 的服务级断言（它不再是死点），并改注释。
4. **3D 10 码站位合并**（中，likely）— `service.py:183-188` 允许近 10 码高差，合并后经 `learn()` 落盘成永久连通；线上缓存已有 2 对"分属两片"被合并压过（来源查不出）。加高差条件（≤ 3 码），并且不把只靠 `kb.joined` 得来的结论写盘。放后续小批，测试和变异见 Details。
5. **连通检查不存 `actual_end`**（低，confirmed）— `verify.py:412` 和 `:486` 记 off 时不带落点，以后的规则判不了这些条目。加上 `actual_end=end_of(r)`，和第 4 条同批。
6. **`learn()` 命中缓存也重写**（低，confirmed）— 时间戳被刷新，每次 `put` 整份重写 175 KB 文件，两个进程同时写会丢条目。命中缓存的结论不再 `put`（推断结论不落盘并入第 4 条）。
7. **no_path 没有 z 放宽**（低，confirmed）— 用猜测 z 给出的起点 / 终点直接报"换坐标"，`partial` / `truncated` 却有 `Z_GUESS_YD` 放宽。可选：给 start / end 的 no_path 加同样的平面 + 高差判断，结论记 unknown。
8. **`Components.blocked` 慢**（低，confirmed）— 失败的规划要 0.65–3.89 秒。可选：按根给"分属两片"建索引。
9. **`self.recent` 从不清理**（细节，confirmed）— 写入时顺手删掉超过 `RECENT_S` 的项。

</details>

<details>
<summary>Details</summary>

## unknown 的后果

unknown 的代价是一段可能走不通的步行会被当成估算接受。这份缓存里，`-4928,651,249`、`-4999,713,261`、`-5163,928,257` 这几个探针位置和铁炉堡之间有实测的"分属两片"记录，它们多半在诺莫瑞根入口那片与地面隔开的区域（likely）。从那里规划到铁炉堡，以前会把目标判死，现在得到一段未确认的步行，要等 longmove 走到时才发现。Supervisor 已确认用 unknown，这里只记下后果，不算问题。

## 没被保护的地铁入口

longmove 的 `make_route`（`longmove/live.py:277-302`）把 `longmove/links.json` 的地铁两端作为 link 地点传进 RouteService，`self.fixed` 却只取 flight 和 dock：

```python
self.fixed = [p for f in ("alliance", "horde") for p in self.world(f).places.values()
              if p.kind in ("flight", "dock")]
```

线上缓存里地铁入口的几条记录：

```
0:-4840,-1318,502>-4840,-1330,508  verified 12.0 yd   Owentank  ts 1796735083
0:-4822,-1155,502>-4840,-1330,508  connected 311.8    Owentank  ts 1796734498
0:-4928,651,249>-4840,-1330,508    unreachable off_side b (无 actual_end)  ts 1796768205
0:-4840,-1330,508>-5017,-831,497   unreachable off_side a (无 actual_end)  ts 1796768205
```

`Components.blocked` 先查死点、后查连通，所以后两条压过了前两条实测。用线上缓存的副本、带上 longmove 的 links、关掉 verify 跑了三个请求：

```
                                         线上缓存                    去掉两条地铁记录
-4835,-1310,502 → -8340,530,96           飞行 347 s                  地铁 247 s
同上，known [6]                          直线步行 739 s              地铁 247 s
-4930,-1000,502 → -8340,530,96，[6]      直线步行 698 s              步行 64 s + 地铁 240 s，共 307 s
```

只有从入口 1 码以内出发时，第 3 条的同点规则才让地铁走得通。修法是在 `service.py:42` 加上 `"link"`。links.json 的约定本来就是"只加有人真正站过的点"，这个入口 2026-12-06 实地坐过。如果 Supervisor 不想扩大这一批，最低限度是部署时先备份线上缓存，再删掉这两条，和 03:14 那次清理一样。但只要再有一条没有 `actual_end` 的 off 结论，它又会被判死。

另外两个没有 `actual_end` 的死点是 `-8413,413,100`（两条），12 码内没有任何地点，不影响路线网。

## 复跑

每次只跑一个进程，Idle 优先级，TEMP / TMP 指向 `%TEMP%\rdfrev`。route 40 OK（0.76 秒）。longmove 700 OK（41.7 秒，留下的 73 个临时目录已删除）。mutations_routefix：基线通过，29/29 杀死（29 秒），拷贝里 0 个 `__pycache__`。新测试在 038d18b 上的检查：把 038d18b 的 route/ 和 coords.json 拷到私有目录，换上新的 `test_route.py`，9 FAIL、1 ERROR（`test_flight_nodes_and_docks_are_never_dead`：`'Components' object has no attribute 'protect'`），旧 30 条全过；`test_route.py` 的 diff 只有新增行。离线复现时，038d18b 上失败的规划耗时 0.65 秒（16 个已知飞行点）和 3.89 秒（全部飞行点），就是 WIP 里 `Components.blocked` 慢的那一条。

## WIP 问题分级

`_route` 把 10 码内的角色并成一片（`service.py:183-188`）：中，likely。`dist` 是 3D 的，10 码以内允许近 10 码的高差。这次合并写进共享缓存的 `Components`，在 longmove 进程的整个生命周期里都有效。之后经 `kb.joined` 得到的"连通"结论又被 `learn()` 写进磁盘（`service.py:229` → `learn` → `kb.put`），只留 `state` 和 `ts`，重启后在 `note()` 里重新合并，所以一次错误的合并会变成永久的。线上缓存里这样的推断"连通"有 87 条。还有 3 条"分属两片"记录（2 对）的两端已经在同一个连通区里，例如 `0:-1090,-360,-2` 和米奈希尔港飞行点 `0:-3792,-783,9`。`blocked` 先比较根，所以合并压过了实测的"分属两片"。推断条目没有 probe，也没有依据，这些矛盾从缓存里查不出来源（possible）。

最小修法分两步，都在 `service.py`：

```python
TOGETHER_DZ_YD = 3.0   # 站在一起：平面 10 码以内，并且高差不超过这个（上下楼层、电梯两端不算）
...
if p1["map"] == p2["map"] and flat(p1["pos"], p2["pos"]) <= TOGETHER_YD \
        and abs(p1["pos"][2] - p2["pos"][2]) <= TOGETHER_DZ_YD:
```

第二步，`learn()` 不把只靠 `kb.joined` 得来的结论（`service.py:229` 那一支）写进 `self.cache`。它们随时可以从实测条目重新推出来，不存也不丢信息。这样站位合并只活在内存里，只合并同一高度的人，由它推出的东西不落盘。改成"站位合并只对本次规划有效"也行，但要给每个请求一份独立的并查集，并让 `put` 同时写两边，改动大得多。测试：平面 8 码、同高的两人仍合并；同 x、y、高差 8 码的两人不合并，两人各自区域之间的步行要调 `path_plan`（数 FakeProber 的调用）；用到合并推断的请求结束后，重新加载缓存文件，那一对不连通，文件里也没有新条目。变异：去掉高差条件、高差 ×2、恢复推断落盘。建议单独开后续小批：它和死点规则无关，改的是 WIP 代码，需要自己的审查。

没存 `actual_end`（`fact()`，`verify.py:405-413`；两头分别规划的 off，`verify.py:486`）：低，confirmed。第 1 条之后，新的 off 只在 `actual_end` 远或缺失时产生，判断本身没错，但证据丢了，这次地铁入口和 `-8413,413,100` 的旧记录就判不了。在两处加上 `actual_end=end_of(r)`（哪一边 off 就取 ra 或 rb）。工作量很小，可以和 10 码合并同批。

no_path 时没有 z 放宽：低。`partial` / `truncated` 对起点 / 终点有 `Z_GUESS_YD`（60 码）的放宽，no_path 没有，所以用猜测 z 给出的点会直接报"换坐标"。这份缓存里的 `-4825,-1258,0`（地面在 722.9 码高的山顶）被拒绝是对的。可选。

探针自己不在网格上（或在隔开的区域）时 no_path 被算到目标头上：低，不用单独处理。第 1 条已经把落在点上的 no_path 变成 unknown，剩下的 off 都是目标 z 本身离地面超过容差，判 off 没错。

`learn()` 命中缓存时也重写：低。时间戳被刷新，每个 `put` 都整份重写 175 KB 文件。longmove 和命令行 `python -m route plan` 同时写时，后写的覆盖先写的。推断"连通"落盘的部分并到 10 码合并的修法里。

`Components.blocked` 慢：低，只是性能。不同根的两点要遍历全部 331 条"分属两片"记录，只在规划失败、要搜遍全图时明显（0.65–3.89 秒），成功的规划是 0.00–0.01 秒。

`self.recent` 从不清理：细节。只有判不了的步行才进去，每次请求最多几条。

route/ 文件的修改时间是 2026-12-05：不用处理。线上 route/ 的文件最后修改在 2026-12-05 04:33–07:13，早于 longmove 这次启动（2026-12-11 03:14:40），所以正在运行的 longmove 加载的就是 038d18b 的 route 代码。038d18b 提交说明里的"2026-12-10 起在线上运行"说晚了，2026-12-06 和 12-09 的审查已经提到这批未提交改动。

## 部署

线上树（`C:\Users\Administrator\Desktop\wow-formal-control`）的状态和预期一致，只有 HEAD 变了：HEAD 是 e4f8ede [main]（03:45:27 快进了 small-10）。11 个修改文件：9 个 route/ 文件（`git hash-object --no-filters` 和 `038d18b:<文件>` 逐个相同），`lootplus/config.json`，`common/config.json`。15 个未跟踪文件：`decide/skills/*.json.bak` 5 个，`r1.json`–`r10.json`。route/ 下没有未跟踪文件。`data/route/verify_cache.json` 被 .gitignore 忽略，1222 条边、6 条 off_side，修改时间 03:14:36。

e4f8ede 改的是 lootplus/、docs/、heal-guard-app/ 和 reviews/review-small10，route-dead-fix 只改 route/ 和本审查文件，两边没有重叠的文件，合并不会冲突。步骤：

1. 在单独的 worktree 里，从当时的 main 建部署分支，`git merge --no-ff route-dead-fix`（包含 link 端的修复和本审查提交），在那里跑 route 和 longmove 两个套件。
2. 线上树检查：HEAD 还是部署分支的父提交；9 个 route/ 文件仍与 038d18b 按字节相同；route/ 下没有未跟踪文件；除这 9 个文件以外，合并要改的文件在线上树都没有本地修改。
3. 在控制台（longmove 的父进程 25188）上停掉 longmove。选在没有长途移动、也没有 loot+ 一轮在跑的时候，因为 loot+ 也跑在 longmove 进程里。
4. 在线上树执行 `git checkout -- route/ && git merge --ff-only <部署分支>`。第一条命令让 route/ 短暂回到 e4f8ede 的旧版本；WIP 内容在 038d18b 里按字节保存，不会丢。不要在 longmove 运行时做这一步：它的 RouteService 在第一次规划时才建，可能正好在间隙里导入旧代码。
5. `git status`：route/ 干净，`lootplus/config.json`、`common/config.json` 仍是修改状态，15 个未跟踪文件不变。
6. 如果 link 端的修复没进这一批：先备份 `verify_cache.json`，再删掉含 `-4840,-1330,508` 且有 `off_side` 的两条。
7. 从控制台启动 longmove。新代码加载缓存时会自己重判旧条目，不需要再清理别的。冒烟检查：规划 `node:Menethil Harbor` → `node:Ironforge`，应是一段飞行。

只有 longmove 要重启。collector、common、decide 不导入 route，现在也没有单独运行的 `python -m route serve`。longmove 是 03:14:40 启动的，早于 small-10 的快进（03:45:27），所以重启后 small-10 的 loot+ 代码（`lootplus/runner.py` 等）也会同时上线。small-10 的开关默认关，但这次重启要和 small-10 的上线安排对一下。

</details>

<details>
<summary>File map</summary>

- `route/verify.py`：`ON_POINT_YD`；`reached()` 的落点判断；`Components` 的 `safe` / `protect` / `spared`，`note()` 用 `on_point` 和 `spared` 过滤；`coords()`、`on_point()`；`EdgeCache.blocked` 的同点规则、`protect()`、`clear()` 保留保护列表。
- `route/service.py`：`self.fixed`（两个阵营的 flight / dock）和保护；`knowledge(fresh)`。
- `route/README.md`：第 4 条规则，"飞行点、码头不会成死点、0 码步行不被阻挡"的说明。
- `route/tests/test_route.py`：`DeadPointTests` 10 条。
- `route/tests/verify_cache_ironforge.json`：线上缓存清理前的 5 条 off_side 记录。
- `route/tests/mutations_routefix.py`：29 条变异。

完整 diff：`git diff 038d18b..0083aa9`。

</details>

VERDICT: NEEDS_CHANGES
