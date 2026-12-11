# 跟进审查：link 两端不再被判成死点（a2c6594..aaa1cc5）

审查范围：worktree `C:\Users\Administrator\Desktop\wow-routefix`，分支 route-dead-fix，`git diff a2c6594 aaa1cc5`。上一轮是 `reviews/review-route-dead-fix-20261211.md`（NEEDS_CHANGES，中 1：link 端不受保护，铁炉堡矿道地铁入口 `0:-4840,-1330,508` 一直是死点，规划给出 739 秒步行，而不是 247 秒的地铁）。行号按 aaa1cc5。严重程度分 中 / 低 / 细节；把握程度分 confirmed / likely / possible。

aaa1cc5 在 `RouteService.fixed`（`route/service.py:42-44`）的地点种类里加上 `"link"`。这样两个阵营世界里每条连接的两端，都按各自的 `tol`（默认 8 码）进入 `Components.protect`。服务自己的缓存和 `--fresh` 的 `knowledge()`（`service.py:54-61`）用的是同一个列表。其余只改了 docstring、README 和测试，`verify.py` 只动了注释。复跑全部通过：route 42 OK，mutations_routefix 基线通过后 31/31 杀死；换回 a2c6594 的 `service.py` 后，正好是 3 条 link 测试失败。离线复现调用真实的 `longmove.live.make_route`，用线上缓存的副本：从入口 20 码外出发（known [6]）是 247 秒（步行 4 + 地铁 240 + 步行 3），`node:Ironforge` 出发是 276 秒，入口仍是死点时分别是 739 秒和 728 秒。

**Watch for:** 这一批没有阻塞问题。重启 longmove 时，small-10 的 loot+ 代码（e4f8ede；如果那时已经上线，还有 2e5a697 的跟进）会一起生效，重启时间要和 small-10 的上线安排对齐（低，confirmed）。

**Verdict**: APPROVED

## High-level view

保护半径按每个端点自己的 3D 容差计算（`verify.py:145-147` 的 `spared`），所以容差以外的死点不会被保护掩盖。`test_link_ends_are_never_dead`（`test_route.py:574`）把边界钉住了：默认 8 码时 9 码外的点仍是死点，自带 `tol: 3` 的一端 4 码外的点也仍是死点。线上缓存剩下的三个死点离最近的 link 端都在 120 码以上。

生产路径确实会带上 links。`make_route`（`longmove/live.py:278-302`）把 `route/links.json` 和 `longmove/links.json` 合起来，在有 pace 和没有 pace 两个分支里都传给 RouteService。longmove 的 `test_the_planner_gets_route_links_and_the_tram`（`longmove/tests/test_http.py:690-700`）断言其中有 Deeprun Tram，route 的 `live_service`（`test_route.py:462-468`）照同样的方式构造服务，所以从 make_route 传 links 到 links 两端受保护，每一步都有测试。

上一轮的第 3 条（fixture 测试把入口当成应有的死点）也改了：`test_cached_off_entries_of_the_live_cache`（`test_route.py:514`）先断言没加保护的缓存里入口是死点，再断言加上保护后只剩两个真正的死点。上一轮的第 4–9 条按计划留给后续小批，这一批没有动。

<details>
<summary>Issues (1)</summary>

1. **重启会带上 small-10**（低，confirmed）— 重启 longmove 时，loot+ 的 small-10 代码（e4f8ede，可能还有 2e5a697 的跟进）会一起上线。部署前要和 small-10 的上线安排对齐。

</details>

<details>
<summary>Details</summary>

## 保护边界

`Components.note` 和 `protect`（`verify.py:123-143`）只在 `spared` 为真时跳过或删掉死点，判断条件是 `dist(点, 端点) <= 端点的 tol`，是 3D 距离，而且只比较同一张地图上的端点。`world._link`（`world.py:158-171`）用 `float(e.get("tol", tol))` 给每个端点设容差，所以 link 自带的 `tol` 优先于配置里的 `tolerance_yd.link`（8 码）。地铁两端在 `longmove/links.json` 里都写的是 8。线上缓存保护之后剩下的死点和最近 link 端的距离：`-8413,413,100` 离暴风城入口约 121 码；`-4825,-1258,0` 在铁炉堡入口下方约 513 码；`-3500,-1950,80` 离两个入口都有一千多码。所以 link 保护没有掩盖任何已知的死点。

容差以内的真死点，代价和上一轮对飞行点、码头的结论一样：只是不再被缓存挡住，每次请求多一次 `path_plan`，新的 off 结论照样在这次请求里起作用。

## 生产路径复现

做法：在变异工具保留的副本（aaa1cc5 的跟踪文件）里，把 `route.service.RouteService` 换成一个子类。这个子类记下 `make_route` 传进来的 links，换上一个不允许任何游戏调用的 prober 和一份缓存副本，其余照旧，然后调用真实的 `longmove.live.make_route()`，规划时 `verify: False`。`make_route` 传进来的 links 是 `['Deeprun Tram']`，受保护的 link 端是铁炉堡入口和暴风城入口（每个两次）。fixture `verify_cache_tram.json` 和 03:14:36 备份里涉及入口的 11 条记录完全相同。线上缓存（03:14:36 之后没再写过）里也是这 11 条，其中两条 off_side 没有 `actual_end`，所以裸缓存把入口记成死点。

```
到 0:-8340,530,96                       线上缓存，aaa1cc5          入口记为死点（0083aa9 的行为）
0:-4835,-1310,502，known [6]            步行 4 + 地铁 240 = 247 s   直线步行 739 s
node:Ironforge，known [6]               步行 33 + 地铁 240 = 276 s  直线步行 728 s
0:-4930,-1000,502，known [6]            步行 64 + 地铁 240 = 307 s  直线步行 698 s
0:-4835,-1310,502，全部飞行点           地铁 247 s                  飞行 347 s
```

用备份缓存跑，结果相同。保护之后，两份缓存里剩下的死点都是 `-3500,-1950,80`、`-4825,-1258,0`、`-8413,413,100`。最后一个不在 5 条记录的 fixture 里，所以测试里只出现前两个。

## 复跑

每次只跑一个进程，Idle 优先级，TEMP / TMP 指向 `%TEMP%\rdfrev2`，`PYTHONDONTWRITEBYTECODE=1`。route 套件 42 OK（0.80 秒），worktree 里没有生成 `__pycache__`。`mutations_routefix.py --keep`：基线通过，31/31 杀死（32 秒），副本里 0 个 `__pycache__`。2l 被 `test_the_service_keeps_every_node_and_dock_safe` 杀死，2m 被 `test_cached_off_entries_of_the_live_cache` 杀死，2h 的新文本也能套上。在保留的副本里换上 a2c6594 的 `service.py`，结果是 42 条里 3 FAIL：`test_cached_off_entries_of_the_live_cache`、`test_link_ends_are_never_dead`、`test_tram_from_the_backup_cache`。之后换回了原文件。longmove 套件没跑：生产路径已经通过真实的 `make_route` 复现，而且 aaa1cc5 没有改 longmove/。

## 线上树状态

`C:\Users\Administrator\Desktop\wow-formal-control` 用 `git --no-optional-locks` 只读检查，状态和预期一致。HEAD 是 e4f8ede [main]。11 个修改文件：9 个 route/ 文件（`git hash-object --no-filters` 和 `038d18b:<文件>` 逐个相同），以及 `lootplus/config.json`、`common/config.json`。15 个未跟踪文件：`decide/skills/*.json.bak` 5 个，`r1.json`–`r10.json`。route/ 下没有未跟踪文件。`data/route/verify_cache.json` 的修改时间是 03:14:36。2e5a697 在仓库里，但还不在 main 上。它是 e4f8ede 的后代，改的是 lootplus/、docs/、`reviews/review-small10-followup-20261211.md`，和 route-dead-fix（route/、reviews/review-route-dead-fix*）没有重叠的文件，也不碰 `lootplus/config.json`。

## 部署

1. 在单独的 worktree 里，从当时线上 main 的 HEAD 建部署分支：现在是 e4f8ede，如果 small-10 的跟进那时已经上线，就是 2e5a697。在部署分支上 `git merge --no-ff route-dead-fix`，包括 aaa1cc5 和本审查的提交。两边没有重叠的文件，不会冲突。在那里依次跑 route 和 longmove 两个套件，每次一个。
2. 线上树检查：HEAD 仍是部署分支的父提交；9 个 route/ 文件仍与 038d18b 按字节相同；route/ 下没有未跟踪文件；除这 9 个文件以外，合并要改的文件在线上树都没有本地修改。
3. 在控制台上停掉 longmove。选在空闲的时候：没有长途移动，也没有 loot+ 一轮在跑（loot+ 也跑在 longmove 进程里）。
4. 在线上树执行 `git checkout -- route/`，然后 `git merge --ff-only <部署分支>`。WIP 内容在 038d18b 里按字节保存，不会丢。longmove 运行时不要做这一步。
5. `git status`：route/ 干净，`lootplus/config.json`、`common/config.json` 仍是修改状态，15 个未跟踪文件不变。
6. 从控制台启动 longmove。不用清理缓存：加载缓存时，保护会在内存里去掉入口的死点标记。冒烟检查：规划 `0:-4835,-1310,502` → `0:-8340,530,96`（known [6]），应是步行 4 秒 + 地铁 240 秒 + 步行 3 秒，共 247 秒；`node:Menethil Harbor` → `node:Ironforge` 应是一段飞行。

只有 longmove 要重启。重启会同时上线 small-10，见 Issues。

</details>

<details>
<summary>File map</summary>

- `route/service.py`：`self.fixed` 加上 `"link"`；注释和 `knowledge()` 的 docstring。
- `route/verify.py`：`Components`、`protect`、`EdgeCache.protect` 的 docstring，代码没改。
- `route/README.md`：死点规则那一段加上连接两端和 2026-12-11 的地铁入口。
- `route/tests/test_route.py`：`live_service`；`test_cached_off_entries_of_the_live_cache` 改为先断言裸缓存、再断言保护后的缓存；新增 `test_link_ends_are_never_dead`、`test_tram_from_the_backup_cache`。
- `route/tests/verify_cache_tram.json`：03:14:36 备份里涉及入口的 11 条记录。
- `route/tests/mutations_routefix.py`：2h 换新文本，新增 2l、2m，共 31 条。

完整 diff：`git diff a2c6594 aaa1cc5`。

</details>

VERDICT: APPROVED
