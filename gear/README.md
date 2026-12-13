# gear：只读装备对比

回答“包裹里的装备是否比身上的更好、能不能换”。**只读**：只调用 `inventory`、`equipment`、`item_info`、`skills`、`status`
这五个读取工具，不做决策，不装备、不卖、不移动任何物品。结果是给人看的建议清单。

由操作员运行（它会向五个人的游戏服务器发这些读取调用；按用户规则，蜥蜴脑自己不运行它）。

## 用法

在仓库根目录：

```
python3 -m gear compare                    # 所有成员（默认 all）
python3 -m gear compare --member Owenfrost # 只显示一个人（所有人的包仍会读，用于互相推荐）
python3 -m gear compare --json             # JSON 输出
python3 -m gear compare --refresh          # 忽略 item_info 缓存，重新读取
```

退出码：0 = 至少读到一个成员（--member 时为该成员读到）；1 = 没读到。

输出内容（每人一节）：

- **建议更换（自己包里）**：槽位、旧 → 新、分差（旧分→新分）、新旧关键属性。同一槽位只给最好的一件，其余比现在好的列为“备选”。
- **队友包里对你更好的（可交易）**：别人包里、非拾取绑定、对你是升级的装备，注明在谁的哪个格子。
- **包里对队友有用的**：自己包里对别的成员是升级的装备。
- **无法读取**：服务器连不上或返回无法解析的成员，写明错误，其他成员照常比较。
- **可卖**：所有人包里的装备中，“无人可用”（护甲类型/武器技能不符，或拾取绑定而持有人用不了）或“对谁都不是升级”的，附卖价。
  非装备（材料、任务物品、消耗品）不在列表里。
- **等级不够，先留着**：只因等级不够（含战士/骑士 40 级前的板甲）而暂时不能用的装备，不算可卖。

## 打分

分数 = Σ 属性值 × 职业权重 + 武器 DPS × 用法系数。权重在 `gear/core.py` 的 `WEIGHTS` 字典里，可直接调整：

| 职业 | 属性权重 | DPS 系数（主手/双手、副手武器、远程、魔杖） |
|---|---|---|
| 战士 | 力量 1.0、耐力 1.0、敏捷 0.5、护甲 0.1（10 护甲≈1 分）、格挡值 0.2、防御 1.0、攻强 0.5 | 3.0 / 1.5 / 0.5 / 0 |
| 骑士 | 力量 1.0、耐力 1.0、智力 0.4、敏捷 0.3、精神 0.1、护甲 0.1、格挡值 0.2、防御 0.8、攻强 0.5、法伤 0.5、神圣法伤 0.5、治疗 0.3 | 3.0 / 0 / 0 / 0 |
| 盗贼 | 敏捷 1.0、力量 0.6、耐力 0.4、护甲 0.02、攻强 0.5 | 3.0 / 1.5 / 0.5 / 0 |
| 法师 | 智力 1.0、精神 0.6、耐力 0.6、法伤 1.0、冰法伤 1.0、火/奥法伤 0.4 | 0 / 0 / 0 / 0.5 |
| 牧师 | 智力 1.0、精神 1.0、耐力 0.6、治疗 0.6、法伤 0.6、神圣/暗影法伤 0.4 | 0 / 0 / 0 / 0.5 |

- 分差至少 `MIN_DELTA`（1.0）才算升级。
- 属性来源：item_info 的 `stats`、`armor`、`block`，`spells` 里的装备效果（如 `Increase Frost Dam 10`、`Increase Healing 11`、
  `Attack Power 10`），以及背包/装备条目里的随机后缀 `suffix`（“of the Bear” 等，其属性只在背包/装备条目里有，item_info 里没有）。
  击中触发类效果（如 Poison Cloud）不计分。抗性不计分。
- 法师/牧师的近战武器、法杖只按属性算；魔杖 DPS 有少量权重。

## 比较规则

- 与同部位已装备的比较；空槽位按 0 分。
- 戒指、饰品：与两个槽位中较弱的那个比；包里两件都更好时分别占两个槽位。
- 单手武器：可比主手；有“双持”技能、且副手是武器或空着时也可比副手（副手 DPS 系数）。
- 双手武器：与主手 + 副手之和比。主手拿着双手武器时，副手类物品（盾、副手物品、副手武器）不比较。
- 身上某件装备的 item_info 没读到时，该槽位不比较（否则任何东西都会显得更好），并在该成员下提示。

## 过滤

- 等级：`required_level` > 成员等级（来自 `status.level_num`）则不可用。等级读不到时不按等级过滤。
- 护甲类型：按 `skills` 里第 8 类（Cloth/Leather/Mail/Plate Mail/Shield）。披风、项链、戒指、饰品、副手物品不受护甲类型限制。
- 武器：按 `skills` 里第 6 类的武器技能（Swords、Daggers…）。职业能学但还没学的标为“未学 X（可找训练师学）”，不算可用。
- `skills` 读不到时按经典职业规则（`CLASS_RULES`）：战士/骑士锁甲+盾（40 级起板甲），盗贼皮甲，法师/牧师布甲；武器按经典职业可用表。
- 交易：`bind` 为 `on_pickup` 或 `quest` 的只考虑持有人自己；`on_equip` 视为可交易（无法知道是否已装备过而绑定）。

## 缓存

item_info 回复缓存在 `data/gear/items.json`（只存成功回复），已有的物品不再问。目录里会自动生成内容为 `*` 的 `.gitignore`，
运行数据不会被提交。缓存不含任何凭证。

## 返回结构（实测，备注）

- `inventory`：`items` 是扁平列表（含 `container`/`slot`），`containers` 里也各有 `items`；随机后缀物品带 `suffix`（`full_name`、`stats`、`bonuses`）。
- `equipment`：`slots` 是槽位名 → 物品（`head`、`neck`、`shoulders`、`back`、`chest`、`waist`、`legs`、`feet`、`wrists`、`hands`、
  `finger1/2`、`main_hand`、`off_hand`、`ranged`；饰品按 `trinket1/2` 处理），空槽位不出现。
- `item_info`：`class`（armor/weapon/…）、`slot`（`finger`、`two_hand`、`one_hand`、`off_hand_shield`、`held_in_off_hand`、`ranged`、`thrown`…）、
  `subclass_id`（数字，没有名字）、`required_level`、`armor`、`block`、`stats`、`dps`、`spells`、`bind`、`sell_price`。
  `usable_by_you` 只看等级，不看职业/护甲类型（战士查魔杖也是 true），本工具不用它。随机后缀物品的 item_info 没有后缀属性。
  不存在的物品 id 返回 ToolError（`no such item`）。
- `skills`：`skills` 列表，`category` 6 = 武器技能（含 Defense、Dual Wield、Unarmed），7 = 职业天赋系（Arms、Frost…），8 = 护甲熟练。
- `status`：`level_num`（整数），`level` 为文本 “level 35 xp …”。

## 测试

```
python3 -m unittest discover -s gear/tests -t .
```

全部使用假数据，不连接游戏。包含一个源码扫描测试：gear 包里任何 `.call(` 只能出现在 `_call` 里、且只能用五个读取工具名，
源码里出现 equip/sell 等改变游戏状态的工具名会失败。
