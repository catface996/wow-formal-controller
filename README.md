# wow-formal-control

五人队控制项目（正式版），按模块拆分。模块之间通过 `data/` 下的 JSON 文件交换数据，不互相调用。每秒跑一轮：

```
游戏 ─→ 模块 1 采集 ─→ data/snapshot.json ─→ 模块 2：基础指标 → 主力 → 位置队列 ─→ data/guards/<角色>.json
     ─→ 模块 3：每个角色一个后台进程，在自己的决策树上做一次决策，最多选出一个动作，并由这个进程自己执行
     ─→ data/decisions/<角色>.json（决策和执行结果）
```

| # | 模块 | 目录 | 说明 |
|---|---|---|---|
| 1 | 数据采集 | `collector/` | 每秒读取五个角色的位置、血量、能量，是否被攻击、攻击者清单，以及周围 100 码内的敌对怪和中立怪，写成一条共享记录 `data/snapshot.json`。见 [collector/README.md](collector/README.md) |
| 2 | 公共信息 | `common/` | 根据采集数据依次算出基础指标和当前主力，并在位置队列里记录轨迹，加工后的数据给 5 个守护进程各写一份 `data/guards/<角色>.json`。见 [common/README.md](common/README.md) |
| 3 | 决策与执行 | `decide/` | 每个角色有自己的决策树，并对应一个后台进程。每一轮做一次决策，最多选出一个动作，由这个进程自己调用游戏执行，结果写到 `data/decisions/<角色>.json`。五个角色都已实现：治疗、法师按 v2，坦克、圣骑士、盗贼按旧 teamfight 守护的行为（v1）移植，规则文档在 `决策树\`。每个角色的技能文件在 `decide/skills/`。见 [decide/README.md](decide/README.md) |

平时用控制台 `heal-guard-app` 一键启动和停止（按采集 → 公共信息 → 五个守护的顺序），它也显示进程、日志和采集间隔的设置。手动运行时在项目根目录启动：`python -m collector`、`python -m common`，以及每个角色一个 `python -m decide <角色名>`；日志在 `logs/`。

其他目录：`heal-guard-app/` 是 Electron 控制台（见 [heal-guard-app/README.md](heal-guard-app/README.md)）；`决策树/` 是五个角色的决策规则文档；`scripts/` 是零散工具脚本。旧项目 `wow\teamfight` 的守护不再使用，旧脚本也不和新模块一起跑：采集和守护在旧脚本（旧 pid 文件或 `teamfight\.lock` 的持有者）活着时拒绝启动（退出码 3），守护运行中发现旧脚本就只观察、不动作，控制台也不启动。

需要 Python 3.12（`C:\Program Files\Python312\python.exe`），只用标准库。
