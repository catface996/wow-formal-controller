# Owenlight（圣骑士）决策树

本文件分两部分：

- **一、目标决策（v2 建议版，待你确认）**：你还没给骑士定首要任务。这一版是我按你之前定的骑士规则、今天的日志和技能书整理的，并和治疗、法师 v2 对齐（主力、濒危、救治疗）。
- **二、当前代码的决策过程**：旧 teamfight 守护的行为。2026-12-04 已原样移植到新项目 `wow-formal-control\decide\trees\paladin.py`（一轮一个动作），和旧代码的差别见 `wow-formal-control\decide\README.md` 的"圣骑士决策树"一节。

---

## 一、目标决策（v2 建议版，待你确认）

优先级：保命 > 救治疗 > 应急治疗 > 当主力 > 补 buff > 协助主力。

### 1. 今天的日志说明了什么（2026-12-04 0 点到 9 点多）

| 数据 | 值 | 说明 |
|---|---|---|
| 各类决定的轮数 | 协助 1327，空闲 1116，补 buff 698，等仇恨 471，救治疗 359 | 等仇恨轮数不少，见第 5 节"等仇恨" |
| 放出的 buff | Blessing of Might 324，Blessing of Wisdom 206，没生效被记下 49 次 | 战斗中也在补"快到期"的 buff，占公共冷却 |
| 救治疗用的技能 | Hammer of Justice 72，Blessing of Protection 2，Lay on Hands 1 | |
| 蓝量（出手时） | p10 48%，中位数 87% | 蓝很宽裕，有余力加血 |
| 加血 | 0 次 | 骑士会 Holy Light（3 级，40 码），现在从来不用 |

### 2. 定义

| 名称 | 定义 |
|---|---|
| 主力 | Owentank → Owenlight → Owenblade，取第一个活着且在视野内的。坦克死了，骑士自己就是主力 |
| 濒危 | 和治疗 v2 相同：血量 < 20%，或按最近 4 秒的掉血速度，3 秒后会低于 20% |
| 治疗顾不上 | Owenheal 死了，或蓝 < 15%，或濒危的人在 Owenheal 40 码外 |
| 被控的怪 | 在 `sheep.json`（羊、Gouge）或 `cc.json`（Hammer of Justice）里的怪 |
| 战斗中 / 脱战 | 和其他角色相同：连续 3 秒全队没人在战斗、没有怪打队伍，才算脱战 |

### 3. 数值

| 项目 | 数值 |
|---|---|
| 保命 | 自己血量 < 20% 且有怪在打自己：Divine Protection（冷却 5 分钟） |
| Lay on Hands | Owenheal < 15%，40 码内（冷却 60 分钟） |
| Blessing of Protection | Owenheal < 25%，30 码内，它身上没有 Forbearance（冷却 5 分钟） |
| Hammer of Justice | 10 码内，怪没被控（冷却 60 秒） |
| 近战距离 / 移动重发 | 5 码，走到怪前 2 码 / 每 1.5 秒 |
| Holy Light | 最高级（3 级），40 码，读条 2.5 秒；只在"有人濒危且治疗顾不上"时用 |
| Judgement | 10 码，冷却 10 秒，身上有 Seal of Righteousness 才放 |
| 等坦克仇恨 | 主力是坦克时，每只怪从第一次成为坦克目标起等 2 秒，只等一次 |
| buff 距离 | 30 码 |
| buff 刷新线 | 脱战时剩 < 60 秒就补；战斗中只补"缺失"的，不补快到期的 |
| 战斗中补 buff 的范围 | 只补主力、Owenheal 和自己的 Devotion Aura；其他人留到脱战 |
| buff 蓝量下限 | 15%（救治疗和应急治疗不受限） |
| buff 没生效 | 记 buff_not_landed，同一人同一 buff 等 10 秒再试，每次翻倍，最多 60 秒（沿用） |

### 4. 决策树

每轮一次（拿到新快照后，现在是 1 秒）。从上往下看，第一个满足的分支就是本轮的决定；叶子 `【动作：目标】` 是本轮要发的动作。骑士一轮可以同时发一个施法、一次移动、一次攻击，所以"救治疗"和"协助"里的几步会在同一轮一起发。

```text
每轮决策
│
├─ [A] Owenlight 死亡 / 不可读 / 没坐标
│   └─ 【不动】
│
├─ [B] 脱战
│   ├─ 正在自动攻击羊 / 被控的怪 ──→ 【停止攻击】
│   ├─ 有人缺 buff 或 buff 剩 < 60 秒（30 码内、活着、读到过状态、没在等生效）
│   │   └─ 【补 buff：按顺序第一个】（顺序见第 5 节；失败就同轮试下一个）
│   └─ 其他 ──→ 【不动】
│
└─ [C] 战斗中
    │
    ├─ [C0] 正在自动攻击羊 / 被控的怪
    │   └─ 【停止攻击】，继续往下看（不占槽）
    │
    ├─ [C1] ① 保命：自己 < 20%，有怪在打自己，Divine Protection 可用，自己没有 Forbearance
    │   └─ 【Divine Protection：自己】
    │
    ├─ [C2] ② 救治疗：有怪在打 Owenheal（羊不算），Owenheal 活着
    │   │   目标怪 = 打 Owenheal 的怪里离 Owenheal 最近的
    │   │   （2026-12-04 你定的：骑士照旧救治疗；怪在打法师等其他人、血量不低时不救。法师同时也会立刻打这只怪，
    │   │    它不再被羊，所以两边不会抢同一只羊）
    │   ├─ 施法（没在公共冷却时，按顺序第一个能放的）
    │   │   ├─ Owenheal < 15%，40 码内 ──────────────→ 【Lay on Hands：Owenheal】
    │   │   ├─ Owenheal < 25%，30 码内，没有 Forbearance ──→ 【Blessing of Protection：Owenheal】
    │   │   └─ 离目标怪 ≤ 10 码，它没被控 ──────────→ 【Hammer of Justice：目标怪】
    │   ├─ 移动：离目标怪 > 5 码 ──→ 【移动：目标怪前 2 码】（每 1.5 秒）
    │   └─ 攻击：还没在打它 ──→ 【攻击：目标怪】
    │
    ├─ [C3] ③ 应急治疗：有人濒危，且治疗顾不上
    │   ├─ 他在 40 码内，自己没在移动，蓝够 ──→ 【Holy Light：他】
    │   └─ 其他 ──→ 往下看 [C4]
    │
    ├─ [C4] ④ 当主力：坦克死了，骑士自己是主力，身上没有 Righteous Fury
    │   └─ 【Righteous Fury：自己】（提高神圣伤害的仇恨，让怪留在骑士身上）
    │
    ├─ [C5] ⑤ 补 buff（战斗中）：主力或 Owenheal 缺 buff，或自己缺 Devotion Aura；没在公共冷却，蓝 ≥ 15%
    │   └─ 【补 buff：按顺序第一个】
    │
    ├─ [C6] ⑥ 协助主力
    │   ├─ 目标：主力的目标（要在打队伍、没被控）；骑士自己是主力时自己挑
    │   │   （自己挑：当前目标 → 打 Owenheal 的怪 → 最近的在打队伍的怪）
    │   ├─ 没有目标 ──→ 【不动】
    │   ├─ 主力是坦克，等仇恨不满 2 秒，且目标没在打骑士自己 ──→ 【不动】
    │   ├─ 移动：离目标 > 5 码 ──→ 【移动：目标前 2 码】（每 1.5 秒）
    │   ├─ 施法（没在公共冷却时）
    │   │   ├─ 身上没有 Seal of Righteousness ──→ 【Seal of Righteousness：自己】
    │   │   └─ 有圣印，10 码内，Judgement 就绪 ──→ 【Judgement：目标】
    │   └─ 攻击：还没在打它 ──→ 【攻击：目标】
    │
    └─ [C7] 其他
        └─ 【不动】
```

### 5. buff 的顺序和分配

| 顺序 | 队员 | buff |
|---|---|---|
| 1 | Owentank | Blessing of Might |
| 2 | Owenheal | Blessing of Wisdom |
| 3 | Owenlight（自己） | Devotion Aura，然后 Blessing of Might |
| 4 | Owenfrost | Blessing of Wisdom |
| 5 | Owenblade | Blessing of Might |

（沿用你之前定的顺序和分配。战斗中只看第 1、2 行和自己的 Devotion Aura。）

### 6. 和当前代码的差别

**沿用**（不改）：外层检查、救治疗的整套动作（Lay on Hands、Blessing of Protection、Hammer of Justice、冲过去打）、buff 顺序和分配、buff 生效核对和退避、协助主力的目标规则、圣印和 Judgement、不打被控的怪。

**新增或修改**：

| 当前代码 | v2 |
|---|---|
| 没有保命 | 自己 < 20% 且被打：Divine Protection |
| 从不加血 | 有人濒危且治疗顾不上：Holy Light |
| 坦克死后骑士当主力，但不开 Righteous Fury | 当主力时开 Righteous Fury |
| 战斗中也补"剩 < 30 秒"的 buff，所有人都补 | 战斗中只补缺失的，只补主力、Owenheal 和自己的光环；其他留到脱战 |
| 脱战刷新线 30 秒 | 60 秒（脱战时多补一点，战斗中少占公共冷却） |
| 等仇恨时要求目标正在打坦克，否则一直等 | 目标在打骑士自己时不用等（它已经在骑士身上了，打它不会抢坦克的仇恨） |

### 7. 要你确认的事

| 项目 | 说明 |
|---|---|
| 应急治疗的条件 | 我定的是"有人濒危，且治疗死了、蓝 < 15%、或他在治疗 40 码外"。要不要放宽到"有人濒危就加"？放宽后骑士会更常停下近战去读条 |
| 战斗中补 buff 的范围 | 只补主力、Owenheal 和自己的光环。法师、盗贼的 buff 掉了要等脱战，可以接受吗？ |
| Righteous Fury | 一开 30 分钟，现在没有取消 buff 的工具。坦克复活后骑士身上还有它，会和坦克抢仇恨。要么接受，要么只在坦克死后、离战斗结束还远时开 |
| 脱战跟随 | 现在骑士脱战时不跟随任何人。要不要像治疗、法师一样跟着主力（坦克），离 5 码以内？ |
| 你自己的首要任务 | 这一版是我整理的。你如果有自己的骑士首要任务，写给我，我按你的改 |

---

## 二、当前代码的决策过程（改之前，按 2026-12-04 代码整理）

来源代码：`wow\teamfight\lib\paladinguard.py`（决策）、`wow\teamfight\watch\paladin_guard.py`（外壳，验证 buff 是否生效）、`lib\targeting.py`（打谁）。按 2026-12-04 的代码整理。

优先级：救治疗 > 补 buff > 协助主力。骑士没有脱战跟随，也没有开打后退后。

### 0. 每轮外层检查（所有守护共用，`lib\guardkit.py`）

```mermaid
flowchart TD
    S["收到轮询器的新快照（默认每 1 秒）"] --> A{"有新快照？"}
    A -- 否 --> W["等待"]
    A -- 是 --> B{"存在 SOLO_MODE 文件，或战斗脚本占着队伍锁？"}
    B -- 是 --> X["本轮不动"]
    B -- 否 --> C{"Owenlight 活着、可读、有坐标？"}
    C -- 否 --> O["只观察，不发任何动作"]
    C -- 是 --> V["先核对上轮施放的 buff 是否生效（第 3 节），再进入决策 decide()"]
```

施法统一走"失败回退"：一组技能按顺序试，冷却/没蓝就标记并试下一个，距离/视线问题不标记技能，同轮继续试下一个。

### 1. 行为优先级链

```mermaid
flowchart TD
    Z{"死亡或没有坐标？"} -- 是 --> Z1["跳过"]
    Z -- 否 --> B1{"① drop_controlled：正在自动攻击的怪是羊/被 Gouge？"}
    B1 -- 是 --> B1A["stop_attack（不终止，继续往下）"] --> B2
    B1 -- 否 --> B2{"② rescue：有怪在打 Owenheal（不算羊），且 Owenheal 活着？"}
    B2 -- 是 --> R["救治疗（第 1.1 节），本轮到此为止"]
    B2 -- 否 --> B3{"③ buffs：有缺失或快到期的 buff，没在公共冷却，蓝 ≥ 15%？"}
    B3 -- 是 --> BF["按顺序补 buff（第 2 节），本轮到此为止"]
    B3 -- 否 --> B4["④ assist：协助主力（第 1.2 节）"]
```

#### 1.1 救治疗（② rescue）

选离 Owenheal 最近的那只打它的怪。

```mermaid
flowchart TD
    R0{"没在公共冷却？"} -- 是 --> R1{"Owenheal < 15% 且在 40 码内？"}
    R1 -- 是 --> R1A["加入 Lay on Hands"]
    R1 -- 否 --> R2
    R1A --> R2{"Owenheal < 25%，没有 Forbearance，在 30 码内？"}
    R2 -- 是 --> R2A["加入 Blessing of Protection"]
    R2 -- 否 --> R3
    R2A --> R3["按顺序放加入的保命技能（第一个成功就停）"]
    R0 -- 否 --> M
    R3 --> M{"离那只怪 > 5 码，且离上次移动 ≥ 1.5 秒？"}
    M -- 是 --> MA["跑到怪前 2 码"] --> H
    M -- 否 --> H{"没在公共冷却，离怪 ≤ 10 码，它没被盗贼 Gouge？"}
    H -- 是 --> HA["Hammer of Justice（有圣印时回退 Judgement）"] --> AT
    H -- 否 --> AT["attack 这只怪"]
```

Hammer of Justice 成功后写进 `logs\cc.json`，3 秒有效，其他角色不会再叠控制。

#### 1.2 协助主力（④ assist）

```mermaid
flowchart TD
    A0{"主力是谁？"}
    A0 -- "骑士自己（坦克死了）" --> A1["自己挑：当前目标 → 打 Owenheal 的怪 → 最近的在打队伍的怪（不挑羊）"]
    A0 -- "坦克 / 盗贼" --> A2["主力的目标，需要它在打队伍、不是羊/Gouge"]
    A1 --> A3{"有目标？"}
    A2 --> A3
    A3 -- 否 --> A3A["idle"]
    A3 -- 是 --> A4{"主力是坦克？"}
    A4 -- 是 --> A5{"这只怪在打坦克，且已过了 2 秒仇恨等待（每只怪只等一次）？"}
    A5 -- 否 --> A5A["wait_threat"]
    A5 -- 是 --> A6
    A4 -- 否 --> A6{"离怪 > 5 码，且离上次移动 ≥ 1.5 秒？"}
    A6 -- 是 --> A6A["跑进近战"] --> A7
    A6 -- 否 --> A7{"没在公共冷却？"}
    A7 -- 是 --> A8{"身上有 Seal of Righteousness？"}
    A8 -- "没有，且没在等它生效" --> A8A["Seal of Righteousness"]
    A8 -- "有，且离怪 ≤ 10 码" --> A8B["Judgement"]
    A8A --> A9
    A8B --> A9
    A8 -- 其他 --> A9
    A7 -- 否 --> A9["attack 这只怪"]
```

### 2. 补 buff 顺序（③ buffs）

按下表从上到下检查，生成一份"要补的"列表，一次交给施法回退：第一个失败就同轮试下一个。

| 顺序 | 队员 | 要的 buff |
|---|---|---|
| 1 | Owentank | Blessing of Might |
| 2 | Owenheal | Blessing of Wisdom |
| 3 | Owenlight（自己） | Devotion Aura，然后 Blessing of Might |
| 4 | Owenfrost | Blessing of Wisdom |
| 5 | Owenblade | Blessing of Might |

每个队员每个 buff 的判断：

```mermaid
flowchart TD
    Q0{"技能书里有这个技能？"} -- 否 --> QS["不管"]
    Q0 -- 是 --> Q1{"轮询器读到过这个队员的状态？"}
    Q1 -- 否 --> QS1["记 skip_not_read"]
    Q1 -- 是 --> Q2{"身上已有，且剩余 > 30 秒（或永久）？"}
    Q2 -- 是 --> QS
    Q2 -- 否 --> Q3{"队员死了？"}
    Q3 -- 是 --> QS2["记 skip_dead"]
    Q3 -- 否 --> Q4{"别人，且超过 30 码或没坐标？"}
    Q4 -- 是 --> QS3["记 skip_out_of_range"]
    Q4 -- 否 --> Q5{"10 秒内对他视线失败过，或这个 buff 还在等生效？"}
    Q5 -- 是 --> QS4["本轮先不补"]
    Q5 -- 否 --> Q6["加入要补的列表（missing / expiring）"]
```

### 3. buff 生效核对（外壳，每轮决策前）

```mermaid
flowchart TD
    V0["buff / 光环 / 圣印被服务器受理"] --> V1["记为待核对；同一队员同一 buff 至少 10 秒内不再补，并请轮询器下一轮读该队员状态"]
    V1 --> V2{"施放之后读到了该队员的新状态？"}
    V2 -- 否 --> V2A{"已过 60 秒？"}
    V2A -- 是 --> V2B["放弃核对"]
    V2 -- 是 --> V3{"状态里有这个 buff 且时间足够？"}
    V3 -- 是 --> V3A["生效，清除等待"]
    V3 -- 否 --> V4["写关键事件 buff_not_landed；等待 10 秒，之后每次不生效翻倍，最多 60 秒"]
```

### 关键参数

| 参数 | 值 | 含义 |
|---|---|---|
| LOH_HP | 15% | Owenheal 低于此放 Lay on Hands |
| BOP_HP | 25% | Owenheal 低于此放 Blessing of Protection |
| HOJ_YD | 10 码 | Hammer of Justice 距离 |
| MELEE_YD | 5 码 | 近战距离 |
| JUDGE_YD | 10 码 | Judgement 距离 |
| REFRESH_S | 30 秒 | buff 剩余少于此就补 |
| BUFF_RANGE_YD | 30 码 | buff 距离 |
| BUFF_MIN_MANA_PCT | 15% | 低于此不补 buff（救人照常） |
| BUFF_VERIFY_S / BUFF_BACKOFF_MAX_S | 10 / 60 秒 | 等 buff 生效 / 最长退避 |
| BUFF_LOS_SKIP_S | 10 秒 | 视线失败的队员跳过时间 |
| ASSIST_HOLD_S | 2 秒 | 等坦克仇恨 |
