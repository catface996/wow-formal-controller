# 交水人工演练清单（自动交水上线前，在城里做一次）

- 依据：设计 `docs/design-water-handoff-20261208.md`；Supervisor 替用户批准（msg_91887208d47a）："4) 要演练：上线前在城里人工演练一次（我安排舵手在下次进城时配合），演练通过再开自动交接。"
- 自动交水的开关默认关：`decide/config.json` 里 `"Owenfrost": {"second_action": true, "water_handoff": false}`。**演练期间保持 false。**
- 演练是舵手手动调用工具，不靠守护。下面每一步都把工具回复的**原文**完整抄下来（复制整段 JSON / 文字），交给写代码的人对照。

## 0. 准备

- 地点：城里，不在副本、不在战斗中，附近没有会打人的怪。
- 角色和服务器（`collector/config.json`）：

  | 角色 | MCP 服务器 | 角色 id |
  |---|---|---|
  | Owenfrost（法师，给水） | `wow_owenzd` | `2138` |
  | Owenheal（牧师，收水） | `wow_owenzc` | `2137` |
  | Owenlight（骑士，收水，可选） | `wow_owenza` | `2135` |

- 守护：开关关着时守护不碰交易，可以开着；但法师、牧师的守护会跟随主力，主力一走两人就被拉开、交易窗口会关。所以**主力（Owentank）全程站着不动**；稳妥的做法是在控制台先停掉 Owenfrost、Owenheal（和 Owenlight）三个守护，演练完再开。
- 不要调用 `events`（它会清空别人在读的事件队列）。
- 法师包里先有至少 8 瓶水（不够就先手动 `cast` Conjure Water），牧师包里至少 1 个空格。
- 两人站在一起，相距 8 码以内（`look` 里对方的 `distance`）。

## 1. 包裹和物品 id

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 1.1 | `wow_owenzd` → `inventory {}` | 水那一项的原文（`name`、`count`、`id`、`container`、`slot`），`slots_free` |
| 1.2 | `wow_owenzc` → `inventory {}` | `slots_free`，有没有水 |

看 `id`：Conjured Purified Water 的物品模板 id 在经典数据里是 2136（Hearthstone 是 6948）。法师有两叠同名的水时，两叠的 `id` 是否一样：一样 = 物品模板 id（代码按这个写的）；不一样 = 每叠自己的 id，代码要改（`collector/drinks.py` 的 `stacks()`）。

## 2. 开交易：先只由法师发

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 2.1 | `wow_owenzc` → `trade_status {}` | 还没交易时的原文（应是 `{"trading": false}`） |
| 2.2 | `wow_owenzd` → `interact {"target": "2137"}` | 原文（旧日志里是 `{"p2p": true, "trade": "requested"}`） |
| 2.3 | `wow_owenzd` → `trade_status {}` | **开着窗口时的原文，最重要**：看有没有对方的 id（guid）、名字，双方各放了什么、金币、是否已接受，这些字段叫什么；两边都还没放东西、金币是 0 时，`items`（空列表）和金币这两个键还在不在 |
| 2.4 | `wow_owenzc` → `trade_status {}` | 原文 |

如果 2.3、2.4 都是 `trading: true`，说明**只要法师 interact 就开窗**（2026-11-28 到 12-02 旧 teamfight 换装备时就是这样成交的），跳过第 3 步；否则做第 3 步。

## 3. 只在第 2 步没开窗时：牧师也 interact 回去

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 3.1 | `wow_owenzc` → `interact {"target": "2138"}` | 原文 |
| 3.2 | 两边各 `trade_status {}` | 原文，是否开窗了 |

## 4. 放水（拆叠）

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 4.1 | `wow_owenzd` → `trade_offer_item {"item": <1.1 里水的 id>, "count": 4}` | 原文 |
| 4.2 | `wow_owenzd` → `trade_status {}` | 原文：自己这边的物品列表（字段名：id / name / count），金币字段名 |
| 4.3 | `wow_owenzc` → `trade_status {}` | 原文：对方那边是不是 4 瓶、是什么 id |
| 4.4 | `wow_owenzd` → `inventory {}` | 拆出来的 4 瓶是不是到了一个新格子（`slots_free` 少 1） |

## 5. 接受：牧师先，法师后

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 5.1 | `wow_owenzc` → `trade_accept {}` | 原文 |
| 5.2 | 两边各 `trade_status {}` | 原文：牧师那边的"已接受"是否变成 true，字段叫什么 |
| 5.3 | `wow_owenzd` → `trade_accept {}` | 原文 |
| 5.4 | 紧接着 `wow_owenzd` → `trade_status {}` | 原文：`trading` 是不是马上变 false |
| 5.5 | 1 秒后再 `wow_owenzd` → `trade_status {}` | 原文 |
| 5.6 | `wow_owenzc` → `inventory {}`，`wow_owenzd` → `inventory {}` | 牧师多了 4 瓶、法师少了 4 瓶 |

## 6. 取消

| 步骤 | 工具调用 | 要记的 |
|---|---|---|
| 6.1 | 按第 2 步（必要时第 3 步）再开一次窗口，`wow_owenzd` → `trade_offer_item {"item": <id>, "count": 1}`，再 `wow_owenzc` → `trade_status {}` | 原文：只放了 1 件时，物品里还有没有 `count` 键 |
| 6.2 | `wow_owenzc` → `trade_cancel {}` | 原文 |
| 6.3 | 两边各 `trade_status {}` | 原文（应是 `trading: false`） |
| 6.4 | `wow_owenzd` → `inventory {}` | 那 1 瓶回到法师包里了没有；它是不是单独成了一叠（拆叠被取消后），`slots_free` 是不是少了 1 |
| 6.5 | `wow_owenzd` → `trade_cancel {}`（这时没在交易） | 报错原文 |

## 7. 可选（时间够再做）

| 步骤 | 做法 | 要记的 |
|---|---|---|
| 7.1 交易距离 | 两人相距约 10、12、15 码时法师 `interact {"target": "2137"}` | 多远开始报错，报错原文；开着窗口时走开多远窗口自己关 |
| 7.2 拆叠要空格 | 法师包里 `slots_free` 为 0 时 `trade_offer_item` 带 `count` | 报错原文；不带 `count`（整叠）能不能放 |
| 7.3 已在交易中再 interact | 开着窗口时牧师 `interact {"target": "2138"}` | 原文：报错，还是把窗口关了 |
| 7.4 骑士 | 用 `wow_owenza` / `2135` 对 Owenlight 做一遍第 2、4、5 步 | 和牧师一样就行 |

## 8. 记录表（交给写代码的人）

| 要确认的 | 结果 |
|---|---|
| `interact` 要不要双方都发 | |
| 交易距离：多远报错、报错原文 | |
| `inventory` 的 `id` 是什么（物品模板 id / 每叠自己的 id；同名几叠是否一样） | |
| 拆叠要不要空格；没空格时的报错原文 | |
| `trade_status` 原文：没交易时 / 开窗后 / 放水后 / 一方接受后 / 双方接受后 | |
| `trade_status` 里对方有没有 id（guid），字段名 | |
| 没放东西 / 金币为 0 / 只有 1 件时，`items`、金币、`count` 键会不会省略 | |
| 取消拆叠后，拆出来的那几瓶是不是单独一叠、占了一格 | |
| `interact`、`trade_offer_item`、`trade_accept`、`trade_cancel` 的回复原文（成功和报错） | |
| 法师 `trade_accept` 之后多久 `trading` 变 false | |
| 取消后东西是否都回到原主 | |

## 9. 演练后对照代码（写代码的人做）

- `trade_status` 的格式和 `decide/trade.py` 文档字符串里假设的是否一致：`trading`；`partner`（或 `with` / `trader`）里的 `id`（或 `guid`）和 `name`；自己 `you`（或 `mine` / `self` / `me`）、对方 `them`（或 `theirs` / `other` / `partner_offer`）；每边 `items`（每件 `id` / `item` / `entry`、`name`、`count`）、`gold`（或 `money` / `copper`）、`accepted`。不一致：先改 `trade.py` 的 `view()` 和键名表，用演练原文加一个测试，测试和独立审查通过后再开开关。读不懂的回复代码一律不接受、也不取消（核对结果 `unreadable`）；缺键也算读不懂（物品没有 `count`、一边没有 `items` 列表或金币键），不给默认值，所以格式不对时交水只会失败，不会给错东西。服务器在 0 金币、空列表时省略键的话，要在 `view()` 里按演练原文单独放开，并加测试。
- 对方没有 id 只有名字：设计要求"按 guid 核对"，代码这时一律不接受，要先定怎么核对。
- `inventory` 的 `id` 不是物品模板 id：改 `collector/drinks.py` 的 `stacks()`。
- 只要法师 interact 就开窗：代码不用改（收方的 `trade_open` 先读 `trade_status`，已经开着就不再 interact，日志 `opened` 行的 `how` 是 `already`）。要双方都 interact：也不用改（收方会 interact 回去）。
- 双方接受后 `trading` 要过一会儿才变 false：记下几秒。法师接受后每轮再核对一次，窗口关了就算成交；整笔从法师开始算 20 秒（`TOTAL_S`），一笔正常要 9–10 轮（每一步都要下一轮才被对方看到），所以这里如果要等好几秒，要考虑把 `TOTAL_S` 调长。法师接受之后不管怎么结束都按"已给"记账（日志 `given: "unsure"`），不会因此重复给。

## 10. 开启自动交水

1. 确认第 9 步没有问题（或已改好、测过、审查过、合并了）。
2. 确认在跑的守护和采集器是带交水代码的版本（合并后重启过；采集器重启后包裹记录才有 `drink_stacks`，法师才知道水的物品 id）。
3. **先在城里开一次，看守护自己走完一笔**（人工演练只试了工具，没跑守护的流程）：队伍在城里站定，法师、牧师、骑士三个守护真实运行（不是演练模式：收方的守护没在真实运行时法师不给，skip 原因 `receiver_live`）。让牧师的水少于 2 瓶（把多的喝掉或交给别人），等采集器下一次读他的包（最多 300 秒，控制台「包裹」或 `http://127.0.0.1:8771/api/bags` 里他的 `drinks` 变了）。编辑 `decide/config.json`，把 Owenfrost 那一节改成 `{"second_action": true, "water_handoff": true}`（守护发现文件改了就重读，不用重启）。法师刚重启过的话，还要等它自己的包也被读一次（skip 原因 `after_reset`）。
4. 验证一笔成交：`logs/decide_Owenfrost.jsonl` 出现 `{"trade": "start"}` → `opened` → `offered` → `done`，`logs/decide_Owenheal.jsonl` 出现 `seen` → `opened` → `accepted` → `done`；控制台关键事件「交水」；牧师包里多了 4 瓶，法师少了 4 瓶。没给的原因在 `{"trade": "skip"}` 行（每个原因每分钟一行）。动作行的结果里 `calls` 有每次 `trade_status` 的原文，和第 9 步的格式再对一次。
5. 再验证一笔取消：等牧师的下一次包裹读数后（成交后不会马上再给他），再让他少于 2 瓶，在法师 `start` 之后、`done` 之前让主力走开几码：法师日志 `cancel`（`main_walking` 或 `moved`），窗口关掉，东西都在原主手里。
6. 两笔都对：开关保持 `true`，自动交水上线。不对：改回 `false`，把两边日志交给写代码的人。
7. 以后出问题时：把 `water_handoff` 改回 `false`。进行中的那一笔，法师下一轮就取消（`trade_cancel`，日志 `cancel`，原因 `switch_off`）。
