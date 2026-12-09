# loot+（战后拾取增强版）：纯函数部分

设计：`docs/design-loot-plus-20261209.md`（第 11 节覆盖前文），加上设计审查 `reviews/review-lootplus-design-20261209.md`（另一个 worktree）里和纯函数有关的几条、Supervisor 的决定 msg_3df0b54b540b（铁律上限）和 msg_87c366e22745（审查里待定的几点）。

**现在只有纯函数和测试**：不调游戏、不读写网络、不轮询。`runner.py`（`Looter`）、`http.py`、longmove 宿主还没写，所以 loot+ 现在不会在任何进程里跑。`config.json` 的 `mode` 是 `off`。

## 文件

| 文件 | 内容 |
|---|---|
| `config.py` | 读 `config.json`、默认值（附录 B）、级别 off < dryrun < live 的合成、铁律上限 |
| `items.py` | 物品属性缓存的纯部分：从 orca `item_info_cache.json` 导入（按 id，去掉 `usable_by_you`）、按 id 查、加一条 item_info 回复 |
| `plan.py` | 尸体筛选（3.6）、不惊动活怪（3.7，含路线检查）、第一拾取人三条规则和之后的人（5.2）、喝水、陪走、交水中不派、汇总行 |
| `bags.py` | 空格、禁止名单 N1–N12、允许名单 A1–A3、按售价分档、清理计划、调用前复查 |
| `gear.py` | 能不能用、打分（照搬 orca `gear_optimizer`）、提升、master loot 分配 |
| `materials.json` | A3 的材料 id 表（只有 id、名字、种类；不写售价和顺序） |
| `bag_sizes.json` | 包的格数表（表里没有的包当"不知道大小"，永远不删） |
| `tests/` | stdlib unittest；`tests/fixtures/` 是物品缓存（从 orca 缓存抄的一部分 + 手写的几件）和 `stat_profiles.json` 的一份拷贝 |
| `tests/mutations.py` | 变异检查（不是测试模块） |

## 开关和铁律上限（`config.py`）

- 某部分的级别 = `mode` 和 `parts.<部分>` 里更低的那个（off < dryrun < live；不认识的值当 off）。
- **铁律 `wow:rule:irreversible-ops-human-approval:v1` 没改之前**（Supervisor msg_3df0b54b540b，设计 11.4）：清理（destroy_item）和蓝色及以上拾取绑定物品的分配（loot_assign / loot_roll）**写死为最高 dryrun**，配置写 `live` 也一样。`config.effective(cfg, "clear")` 和 `config.assign_level(cfg, 分配结果)` 返回 `(级别, 原因)`，被压下来时原因是 `铁律 irreversible-ops-human-approval 未改：只演练`。这个上限是代码常量，不是配置键。绿色及以下的分配和普通拾取不受影响。
- 品质或绑定读不到的物品也按上限处理（`gear.capped_item`）。

## 清理（`bags.py`）

- **先查禁止名单 N1–N12**，再看允许名单；只按 id（加上物品缓存里这个 id 的字段），名字只写日志。
- N8：五个人任务日志里所有收集目标的物品（不管做没做满）加 `keep_ids`；任何一个人的任务日志不在，整次不删。
- N9：只删 inventory 背包内容里列出的格子（backpack、bag1–bag4 带 slot），永不碰装备栏。
- N10：缓存里没有这个物品，或者缓存没有售价（分不了档）。
- 允许的三类（A1 灰色、A2 不比身上最小的包大的空包、A3 `materials.json` 里的材料）统一按缓存售价分档：< 100 铜（`valuable_copper`）的从便宜到贵删；≥ 100 铜的是"可以卖"档，只有 `purpose` 是 `quest` 或 `blue`（为任务物品或蓝色及以上腾格子）且便宜档删完还不够时才删，没删的列进 `sell`。
- 每人每轮最多 4 叠、每天 30 叠。
- 任何一个人的任务日志或背包超过 120 秒（`clear_inputs_max_age_s`）：live 不删；演练照算，计划里 `stale_inputs` 列出过期的输入，`ages` 带每份输入的年龄。
- 在交水的人不清理。
- 调用：`destroy_args` 永远给 `{item, from, slot}`；`recheck` 要这一轮刚读的背包（`recheck_max_s` 1.5 秒内）和五个人的任务日志，那一格的 id 和数量都要和计划一样；`check_destroy_reply` 核对回复里的 id。
- `freed(计划, 级别)`：只有 live 真删的叠算进空格，演练的不算。

## 拾取（`plan.py`）

- 输入是采集器记录（members、mobs、corpses，corpses 的格式见设计 3.6）、`data/party_items.json`（第 4 节）、学到的掉落表 `{entry: {物品 id: {"per_person": bool}}}`、守护的 `data/trade/<角色>.json`。
- 第一拾取人：有 loot_owner 就是他；否则某人要的、这种怪只掉一份的任务物品给 have/need 最低的；否则 Owentank / Owenlight / Owenblade 里最近、空格够、没在喝水的，然后才是 Owenheal / Owenfrost。看到尸体但没有 can 的人不选。
- 之后的人：还看到 can、需要非空或不知道的人去；需要为空的人只在剩下的东西属于禁止名单类别时由空格最多的一个人去。剩下的东西里有已知蓝色及以上拾取绑定（或品质 / 绑定读不到）的，谁都不派，只报"待人工分配"。
- 喝水的人排最后，别人都捡完后最多再等 20 秒，只为任务物品打断。
- Owenheal / Owenfrost 去离主力 > 4 码的尸体时主力陪走，主力的路线也要过 3.7 的检查。
- 汇总行：`plan.summary_text`，任务进度写成 `Murloc Head（Q559 4→5/10）`。

## 装备（`gear.py`）

- 能用：护甲类型、职业武器类型**并且**武器技能 value > 0；Owentank 不拿双手武器、不拿只能副手的东西（盾除外）；等级。
- 打分照搬 `gear_optimizer.score`（护甲值乘 armor 权重），权重路径是配置 `stat_profiles`（默认 orca 的文件）。
- 拾取绑定：有人能用且提升 > 0 给提升最大的；提升在大的那个的 10 % 以内时给这个栏位现在分数更低的人；再平按 Owenheal > Owenfrost > Owenlight > Owenblade > Owentank。能用但都没提升：同样的规则选一个，标 `spare`。随机后缀（master_loot 的名字和缓存底子的名字不同）：能用的人里这个栏位现在分数最低的，再按顺序。没人能用 / 读不到数据：Owentank，`unsure`。
- 装备绑定：提升最大的（没有提升也给，标 `spare`）；随机后缀按类型表；没人能用给 Owentank。
- 没人能用的双手武器（任何绑定）、非装备、没人要的任务物品：给空格最多的人（并列按上面的顺序），双手武器标 `for_sale`。
- 蓝色及以上拾取绑定（或品质 / 绑定读不到）的结果 `irreversible: True`，受铁律上限管；`manual_entry` 给"待人工分配：物品、尸体、建议给谁"。

## 测试

    $env:PYTHONIOENCODING='utf-8'; python -m unittest discover -s lootplus/tests -t .
    python lootplus/tests/mutations.py      # 变异检查，在临时副本里改，不碰工作目录

orca 的 `item_info_cache.json` 存在时，`test_bags.Sweep.test_every_orca_item` 把里面全部物品扫一遍；不存在时跳过。其余测试只用 `tests/fixtures/`。
