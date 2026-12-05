# 坐标数据（1.12.1 客户端 DBC）

数据从本地客户端 `~/Documents/game-data/Data` 的 MPQ 提取，同名文件按 `patch-2.MPQ` > `patch.MPQ` > `dbc.MPQ` 取最新的一份，原始文件在 `dbc/`。重新生成：`python3 -I coords/build_coords.py`。

坐标系：世界坐标 x 向北、y 向西、z 向上，和 WoW MCP 的 `status.pos`、`move_to` 一致。`map_x_pct` / `map_y_pct` 是游戏内地图的百分比坐标（0–100），由 `zone_bounds` 换算得到。

| 文件 | 内容 |
| --- | --- |
| `out/coords.json` | 下面全部表合在一个文件里，`flight_paths` 带完整途经点 |
| `out/maps.csv` | 地图和副本：id、内部名、名称、类型（world / dungeon / raid / battleground） |
| `out/areas.csv` | 区域和子区域：id、所属地图、上级区域、名称、阵营归属 |
| `out/zone_bounds.csv` | 各区域地图的世界坐标边界，用来换算地图百分比 |
| `out/flight_nodes.csv` | 飞行点：坐标、所在区域、地图百分比、阵营（none = 未启用的测试或运输节点）。阵营按 TaxiNodes 第 14 列（部落坐骑：2224 双足飞龙、3574 蝙蝠）和第 15 列（联盟坐骑：541 狮鹫、3837 角鹰兽）判断（2026-12-05 修正：原来只认 541 / 2224，卡利姆多联盟和幽暗城一带的飞行点被误标为 none） |
| `out/flight_paths.csv` | 飞行航线：起点、终点、价格（铜币）、航程长度（码）、途经点数 |
| `out/flight_path_waypoints.csv` | 每条航线的逐点坐标 |
| `out/graveyards.csv` | 墓地（复活点）坐标 |
| `out/area_triggers.csv` | 区域触发器：副本入口、传送点、任务探索点，带半径或包围盒 |

## 使用注意

- 区域地图的矩形互相重叠，只看坐标判断不出所在区域。`zone_source` 说明区域是怎么定的：`name` = 名称里写明了区域（可靠）；`bounds` = 只落在一个区域矩形里（可靠）；`bounds_guess` = 落在多个重叠矩形里，取了最小的一个，可能错，候选见 `zone_candidates`；`none` = 不在任何区域地图内。
- `flight_paths.kind`：`flight` 是真实飞行航线，可以用于规划；`transport` 是船和飞艇的航线；`special` 是测试或未启用的航线（端点是未启用节点，或没有途经点）。规划时只用 `flight`。
- `areas.team` 取的是 DBC 原值（2 = 联盟、4 = 部落、0 = 争夺中或子区域），和游戏里的阵营归属可能不完全一致。
- 1.12.1 的 DBC 里没有区域等级，所以没有这一列。

## 核查记录

- 字段顺序和客户端源码 `benilla/crates/benilla-formats/src/` 里各表的定义逐一比对过，WorldSafeLocs 客户端不读，按 cmangos 的布局解析。
- 和实时游戏比对：队伍在黑海岸时游戏报 Darkshore，本数据定位 Darkshore；炉石点区域 40 / 子区域 108 对应 Westfall / Sentinel Hill。
- 已知飞行管理员位置：奥伯丁 36.4, 45.6，十字路口 51.5, 30.4，奥格瑞玛 45.3, 63.7，哨兵岭 56.6, 52.7，和游戏内一致。
- 完整性：航线端点都能在飞行点表里找到，途经点序号连续，`flight` 航线的第一个途经点都在起点 150 码以内。

不包含：NPC、怪物刷新点、任务数据。这些在服务器的世界数据库里，可以用 cmangos 的 `classic-db`。
