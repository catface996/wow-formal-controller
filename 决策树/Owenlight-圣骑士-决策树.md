# Owenlight（圣骑士）决策树

本文件分三部分：

- **〇、当前决策流程**：按 2026-12-06 的代码 `decide\trees\paladin.py` 整理。现在的行为以这一节为准。
- **一、目标决策（v2 建议版，待你确认）**：历史记录，留作对照。按你之前定的骑士规则、2026-12-04 的日志和技能书整理的建议，没有确认，也没有实现。
- **二、当前代码的决策过程**：历史记录，留作对照。旧 teamfight 守护的行为（标题里的"当前代码"指 2026-12-04 移植之前）。移植到 `decide\trees\paladin.py` 时的差别见 `decide\README.md` 的"圣骑士决策树"一节。

---

## 〇、当前决策流程（按 2026-12-06 代码整理，`decide\trees\paladin.py`）

这里只写骑士自己的部分。每轮外层和决策树之前的免动作检查（数据过期、旧脚本在跑、死亡 / 灵魂、读不到、坐飞行点、在交通工具上、读不到自己的位置，任一条成立这一轮就不动作）、决策引擎、上浮换气 / 大撤退 / 赶路不还手三组的通用做法、逃跑的怪、死怪过滤、等仇恨 `threat_wait`、公共冷却、标记文件，见 [通用-决策流程.md](通用-决策流程.md)。一轮最多发一个动作。

骑士的树没有"脱战 / 战斗"两组，也不跑 `fight_clock`：救治疗、补 buff、协助主力在战斗中和脱战时都按同一个顺序看。脱战时主力的目标不在打队伍，协助这一组就是"待命"。

### 1. 每轮准备

树根的 `prepare`：

1. 上一个动作有新结果就记账（`learn`）：`shared.learn_common` 记攻击命令、公共冷却 1.5 秒、死怪、读条到什么时候（`busy_until`：Holy Light / Flash of Light 被受理时，读条时间取技能文件的 `cast_s`，缺了用 2.5 / 1.5 秒；2026-12-08）等。buff、Devotion Aura、圣印被受理：记下待核对（`buff_pending`），同一人同一 buff 10 秒内不再放（`buff_wait`）。Hammer of Justice 被受理：写眩晕标记，到期 = 受理时间 + 持续时间（技能文件 `duration_s`，缺省 3 秒）− 0.5 秒。Judgement 被受理：记 `judged_t`（它用掉圣印）。补 buff 的动作因目标问题（视线、距离、朝向、目标无效）失败：这个人跳过一段时间（`buff_skip`），第一次 10 秒，连着失败翻倍，最多 60 秒（次数 `buff_skip_n`，对他的 buff 被受理一次就清零；2026-12-08 Supervisor）。读条中自己又有施法被服务器受理（自救、救治疗的瞬发，公共冷却过后才会受理）：读条已被服务器打断，等待到此结束（`cut`）。
   - 读条等待跟着服务器的读条（`shared.follow_cast_bar`，2026-12-09，改动 A，在 `undo_failed_cast` 和 `cast_failed_marks` 之后）：队友 look 里看到它的 Holy Light / Flash of Light 被推迟，就等到那时（最多施法时间 + 2 秒）；连续两轮看到读完，提前结束；谁都看不到它，按自己的计时。见 [通用-决策流程.md](通用-决策流程.md) 四、"读条等待"。
2. `drop_dead`、`fight_clock`；交水（`handoff.take_prepare`，2026-12-08）：Owenfrost 的文件里有给自己的新单子 → 记 `seen`，写一行；单子结束了 → `done` 或 `end`；`fleeing`（每轮都跑，怪的轨迹才连续）。
3. `check_stuns`：自己的眩晕标记到期就去掉；被晕的怪在读条，或离被晕时的位置超过 3 码，提前撤（宁短勿长，审查问题 1）。
4. `verify_buffs`：施法之后第一次读到那个人的状态（读到的时间晚于施法 0.2 秒以上）还没有这个 buff，或剩 ≤ 30 秒（圣印 ≤ 1 秒），算没生效：等 10 秒再试，连续没生效每次翻倍，最多 60 秒；记进 `memory["buff_not_landed"]`（最近 20 条）。60 秒都没读到那个人的状态就不再核对。
5. 清掉到期的 `buff_wait`、`buff_skip`；找打治疗的怪，放进 `flags["rescue"]`（见下）。
6. 记站着不动从什么时候起（`shared.still_since`）；找要应急治疗的人，放进 `flags["emergency"]`（见下，2026-12-08）。

`assist` 组自己的 `prepare`（`assist_target`）选协助目标，放进 `flags["tgt"]` 和 `flags["tgt_hold"]`。

### 2. 决策树

```mermaid
flowchart TD
    G(["免动作检查通过（见 通用-决策流程.md）"]) --> P["prepare：记账、眩晕标记核对、buff 生效核对、找打治疗的怪"]
    P --> SS{"self_save：自己现在或 3 秒后 < 20%、被打（10 码内有攻击者或 2 秒内掉血）或在撤退、没有 Forbearance、气不是只剩 10 秒以内；不在撤退、赶路不还手、上浮时 Owenheal 不需要保命技能？"}
    SS -- 是 --> SSY["Divine Protection，回退对自己 Lay on Hands（瞬发，走路 / 上浮的移动同一轮照发）"]
    SS -- 否 --> A1{"A_breath 上浮换气：在水下、气只剩 20 秒以内？（脱战时 10 秒没动 1 码：30 秒以内）"}
    A1 -- 是 --> A1Y["上浮 move"]
    A1 -- 否 --> R{"R_retreat：模块 2 要大撤退？"}
    R -- 是 --> RY["stop_attack（一次） → walk 沿来路 → hold"]
    R -- 否 --> T{"T_travel：赶路不还手？"}
    T -- 是 --> TY["stop_attack（一次） → casting 读条中不动 → buffs 只补 buff → hold"]
    T -- 否 --> D1{"drop_controlled：自动攻击挂在羊或被 Gouge 的怪上？"}
    D1 -- 是 --> D1Y["stop_attack"]
    D1 -- 否 --> D2{"stop_chase：攻击的怪在逃、前方有怪、已在 5 码外？"}
    D2 -- 是 --> D2Y["stop_attack"]
    D2 -- 否 --> RS{"rescue：有怪在打 Owenheal，Owenheal 活着？"}
    RS -- 是 --> RS1{"save_healer：Owenheal 低于 15% 或 25%，保命技能可放？"}
    RS1 -- 是 --> RS1Y["Lay on Hands 或 Blessing of Protection，回退骑士自己的 Divine Protection（自救该放时）、Hammer of Justice、Judgement"]
    RS1 -- 否 --> RSC{"casting：自己的治疗读条中？"}
    RSC -- 是 --> RSCY["hold：等读条完（保命技能仍可打断）"]
    RSC -- 否 --> RS2{"hammer_of_justice：10 码内，怪没被控？"}
    RS2 -- 是 --> RS2Y["Hammer of Justice，回退 Judgement"]
    RS2 -- 否 --> RS3{"attack：还没打它，或在 5 码外、4 秒没重发？"}
    RS3 -- 是 --> RS3Y["attack 这只怪"]
    RS3 -- 否 --> RSH{"heal_healer：Owenheal < 50%，Lay on Hands 冷却或有 Forbearance，骑士站得住、蓝够？"}
    RSH -- 是 --> RSHY["Flash of Light（学会后）/ Holy Light：Owenheal"]
    RSH -- 否 --> RS4["hold：不做别的"]
    RS -- 否 --> EH{"emergency_heal：在读应急治疗，或有人濒危而治疗顾不上？"}
    EH -- 是 --> EH1{"casting：读条中？"}
    EH1 -- 是 --> EH1Y["不动"]
    EH1 -- 否 --> EH2{"heal：骑士站着，有治疗法术？"}
    EH2 -- 是 --> EH2Y["Flash of Light（学会了才有）→ Holy Light，目标是他；公共冷却里不动"]
    EH2 -- 否 --> BF
    EH -- 否 --> WH{"W_handoff：脱战，Owenfrost 的文件里有给我的水，还没结束？"}
    WH -- 是 --> WHY["open 对法师 interact 回去（已开就不发）→ accept 法师放好了：核对后接受，对不上就取消 → wait 等（不补 buff）"]
    WH -- 否 --> BF{"buffs：有人缺 buff 或只剩 30 秒，蓝够，不在公共冷却？"}
    BF -- 是 --> BFY["补 buff：一个施法，其余要补的作回退"]
    BF -- 否 --> AS{"assist：有可以打的目标？"}
    AS -- 否 --> ASN["idle：不动"]
    AS -- 是 --> AW{"wait_threat：主力是坦克，还在等仇恨？"}
    AW -- 是 --> AWY["不动"]
    AW -- 否 --> AA{"attack：还没打它，或在 5 码外、4 秒没重发？"}
    AA -- 是 --> AAY["attack 目标"]
    AA -- 否 --> SE{"seal：身上没有 Seal of Righteousness？"}
    SE -- 是 --> SEY["Seal of Righteousness"]
    SE -- 否 --> JU{"judgement：有圣印，10 码内？"}
    JU -- 是 --> JUY["Judgement"]
    JU -- 否 --> HO["hold：不动"]
```

带"不在公共冷却"的规则（`save_healer`、`hammer_of_justice`、`buffs`、`seal`、`judgement`）在公共冷却里直接跳过，往下看；attack 不受公共冷却限制。

| 顺序 | 节点 | 什么时候 | 做什么 | 依据 |
|---|---|---|---|---|
| 0a | `self_save` | 不在公共冷却里；自己现在 < 20% 或按掉血速度 3 秒后 < 20%；被打（10 码内有攻击者，或 2 秒内掉血）或队伍在大撤退；自己身上没有 Forbearance、也不在自己 Divine Protection 后的 60 秒里；气不是只剩 10 秒以内；不在大撤退、赶路不还手、上浮（气 ≤ 20 秒）时 Owenheal 正需要保命技能就让给救治疗（救治疗的施法里在他的保命技能后面带上自己的 Divine Protection；Divine Protection 冷却时等，自己的 Lay on Hands 留给他）；上浮时只放 Divine Protection | Divine Protection，回退对自己 Lay on Hands（自己的 id）；瞬发，走路 / 上浮的移动同一轮作为第二个动作照发 | Supervisor 替用户 2026-12-08（09:17 撤退中骑士掉到 12% 死了；条件 msg_67d193f88234）；审查 review-paladin-self-save-20261208 |
| 1 | `A_breath` | 在水下，气剩 20 秒以内；脱战或赶路不还手时 10 秒没动 1 码：30 秒以内，开关 `breath_main_above` 打开时（默认关），主力在它上面的水面能呼吸就不等 30 秒（W6a 第 4 条）（2026-12-09；站着打架时不算卡住，复审低 2） | 先停跟随，再上浮（通用；骑士的保命排在它前面，气只剩 10 秒以内时上浮优先） | 用户 2026-12-05 |
| 2 | `R_retreat` | 模块 2 要撤退、有自己的来路 | 被定住时先 `rooted`（开关 `retreat_rooted`，默认关）：昏迷什么都不发；定身 `hit_back`，普通攻击 6 码内最近的、在打自己的怪（已经在打就不换，不放圣印、审判、制裁之锤），没有就不动；这段路不判卡住、不跳点，定身结束先 `stop_attack` 一次再接着走。没被定住：`stop_attack`（每次撤退一次）→ `walk` → `hold`（保命在树的第一个节点 `self_save`，见 0a，定住时照样放；开关打开时撤退中昏迷不放，昏迷一结束当轮就放） | 用户 2026-12-06；定身：Supervisor 代用户 2026-12-08（msg_1f58903c6869） |
| 3 | `T_travel` | 赶路不还手 | `stop_attack`（攻击命令挂在不在打队伍的怪上，一次）→ `casting`（应急治疗的读条没完：不动，2026-12-08）→ `buffs`（同第 7 行，瞬发，跑着也能放）→ `hold`：不攻击 | 用户 2026-12-06 |
| 4 | `drop_controlled` | 自动攻击挂在羊或被 Gouge 的怪上 | `stop_attack` | v1 |
| 5 | `stop_chase` | 攻击命令挂在逃跑的怪上、它前方有怪、它已在 5 码外（`shared.b_stop_chase`） | `stop_attack`；前方没怪照常追 | 用户 2026-12-05："所有近战，都要是一样的逻辑，追的前提是前方没有更多的怪" |
| 6 | `rescue` | Owenheal 活着；有怪的目标是 Owenheal 或在打 Owenheal，不是羊或被 Gouge（被眩晕的也算） | 只管离 Owenheal 最近的那只；这一组里总会做出决定，不往下看 | 用户 2026-12-04："骑士照旧救治疗"；只救 Owenheal："怪在打法师，血量不低的时候，不需要tank或者骑士救" |
| 6.1 | 　`save_healer` | 不在公共冷却里；Owenheal < 15% 且 40 码内（Lay on Hands），或 < 25%、30 码内、身上没有 Forbearance（Blessing of Protection） | 一个施法：保命技能；骑士自救该放时接上自己的 Divine Protection（不带自己的 Lay on Hands，2026-12-08）；Hammer of Justice、Judgement 作回退 | v1 |
| 6.1a | 　`casting` | 自己给 Owenheal 的 Holy Light / Flash of Light 读条没完（`busy_until`，读条目标 `bar_on`） | 不动：Hammer of Justice、attack 的走动会打断读条；上面的保命技能仍可打断；给别人的读条（应急治疗）不在这里等，照旧被救治疗打断 | 2026-12-08，审查 review-paladin-rescue-heal 第 1 条 |
| 6.2 | 　`hammer_of_justice` | 不在公共冷却里；那只怪在 10 码内，没有羊、Gouge、眩晕标记 | Hammer of Justice；有圣印、10 码内时 Judgement 作回退 | v1 |
| 6.3 | 　`attack` | 还没在打它；或在打它、它在 5 码外、离上次 attack ≥ 4 秒 | attack，服务器带骑士走进近战 | 审查问题 15 |
| 6.4 | 　`heal_healer` | Owenheal < 50%；Lay on Hands 在冷却（没学会、执行器标着不可用、受理或被拒为冷却后 60 分钟内）或 Owenheal 身上有 Forbearance；他在 40 码内，8 秒内对他视线失败不到 2 次；骑士站着（0.5 秒内没动 1 码，攻击命令没在带它走），自己没在读条；Owenheal 和打他的怪从上一轮起都没动 1 码；没有没被眩晕 / 羊 / Gouge 控住的怪在近战打骑士；蓝付得起；不在公共冷却里（在就等） | 学会 Flash of Light 先放它，否则 Holy Light（最高级），目标是 Owenheal 的 id | Supervisor 替用户定（2026-12-08，审查第 5 条）："Lay on Hands 冷却中或有 Forbearance 时，如果治疗血量低于 50%，骑士蓝够、站得住（不在被打断的近战里或已经 Hammer of Justice 控住），就给治疗读 Holy Light（训练后有 Flash of Light 就优先用 Flash of Light）" |
| 6.5 | 　`hold` | 其他 | 不动：救治疗时不做别的 | v1 |
| 6a | `emergency_heal` | 应急治疗的读条没完；或有人濒危（血 < 20%，或血量 − 每秒掉血 × 3 < 20%，`shared.dangers`，和治疗的 C2 一样；主力 → 自己 → 队友），治疗顾不上（Owenheal 死了 / 不在附近 / 读不到、蓝 < 15%，或他离 Owenheal > 40 码），他在骑士 40 码内，8 秒内对他视线失败不到 2 次 | | Supervisor 替用户定（2026-12-08，审计 L1；v2 的 C3） |
| 6a.1 | 　`casting` | 读条没完（`busy_until`） | 不动：下面的补 buff、圣印、攻击都会打断读条 | |
| 6a.2 | 　`heal` | 骑士站着（0.5 秒内移动不到 1 码，攻击命令没挂在 5 码外的怪上）；在动就往下看 | 一个施法：Flash of Light（学会了才有，1.5 秒）→ Holy Light（最高级，2.5 秒），目标是他的 id（给自己也带自己的 id）；公共冷却里不动 | |
| 6b | `W_handoff` | 脱战；Owenfrost 的文件里有给自己的单子（新、开始后 25 秒内、是水、1–4 瓶）还没结束 | 规则表 `handoff.RECEIVE`：`open`（`trade_open` 对法师，已开就不发）→ `accept`（法师放好了：`trade_accept_if` 核对后接受，对不上就取消）→ `wait`（不动，不补 buff）；同治疗 | Supervisor 2026-12-08 替用户定（msg_d1a875f0464e），设计批准 msg_91887208d47a："先牧师后骑士" |
| 7 | `buffs` | 不在公共冷却里；蓝 ≥ 15% | 按下面的顺序列出要补的，一个施法动作，其余放进回退，每个带自己的目标 | v1；2026-12-03 Blessing of Might 没上身 |
| 8 | `assist` | 总是看（`prepare` 先选目标） | | |
| 8.1 | 　`idle` | 没有目标 | 不动 | |
| 8.2 | 　`wait_threat` | 主力是坦克，`threat_wait` 还要等 | 不动 | 用户规则"等坦克拉住仇恨 2-2.5 秒，每只怪只等一次" |
| 8.3 | 　`attack` | 同 6.3 | attack 目标 | 审查问题 15 |
| 8.4 | 　`seal` | 不在公共冷却里；身上没有 Seal of Righteousness（Judgement 之前读到的状态不算）；不在等圣印的生效核对 | Seal of Righteousness | v1 |
| 8.5 | 　`judgement` | 不在公共冷却里；有圣印，目标在 10 码内；离上一次 Judgement 至少冷却 + 0.5 秒（`JUDGE_MARGIN_S`，2026-12-06：服务器的 10 秒冷却实际略长，10.0–10.05 秒时放被拒过） | Judgement | v1 |
| 8.6 | 　`hold` | 其他 | 不动 | |

**补 buff**：

| 顺序 | 队员 | buff |
|---|---|---|
| 1 | Owentank | Blessing of Might |
| 2 | Owenheal | Blessing of Wisdom |
| 3 | Owenlight（自己） | Devotion Aura（不带目标），然后 Blessing of Might（目标是自己） |
| 4 | Owenfrost | Blessing of Wisdom |
| 5 | Owenblade | Blessing of Might |

不补的：没学会的；身上有、剩 > 30 秒或永久的；从没读到过状态的人、不在这里（死亡、离开 100 码）的人、30 码外的人（自己除外）；因距离或视线失败过、还在跳过期里的人（第一次 10 秒，连着失败翻倍，最多 60 秒；对他放成功一次就重新从 10 秒算；2026-12-08 Supervisor："按人退避 ... 10 秒起，翻倍到 60 秒"）；在等生效核对或没生效后等待期里的；没就绪的。剩余时间 = 状态里的 `remaining_sec` 减去这份状态读到现在过了的秒数。

**协助目标**（`assist_target`）：

- 没有主力 → 没有目标。
- 自己是主力（坦克死了）→ 自己挑，立刻打：当前在打的那只（还在打队伍时）→ 打 Owenheal 的 → 最近的在打队伍的；羊和被 Gouge 的不挑。
- 否则打主力的目标：要在打队伍、不是羊或被 Gouge、有位置，否则没有目标。主力是坦克时 `threat_wait`：从这只怪第一次成为坦克的目标算起满 2 秒、而且它在打坦克才打，每只怪只等一次；30 秒没再是坦克的目标就忘掉。

### 3. 关键数值

| 名字 | 值 | 含义 |
|---|---|---|
| `REFRESH_S` / `SEAL_FRESH_S` | 30 秒 / 1 秒 | buff 剩这么多以内就补 / 圣印剩这么多以内算没有 |
| `BUFF_RANGE_YD` | 30 码 | 补 buff 的距离 |
| `BUFF_VERIFY_S` / `BUFF_BACKOFF_MAX_S` | 10 秒 / 60 秒 | 受理后不重放、没生效后的等待（翻倍，封顶） |
| `VERIFY_MARGIN_S` | 0.2 秒 | 施法后这么快读到的状态不算 |
| `BUFF_LOS_SKIP_S` / `BUFF_LOS_MAX_S` | 10 秒 / 60 秒 | 补 buff 因目标问题失败的人第一次跳过多久 / 连着失败翻倍到最多多久 |
| `BUFF_MIN_MANA_PCT` | 15% | 蓝低于这个不补 buff |
| `LOH_HP` / `LOH_YD` | 15% / 40 码 | Lay on Hands |
| `BOP_HP` / `BOP_YD` | 25% / 30 码 | Blessing of Protection |
| `HOJ_YD` / `JUDGE_YD` | 10 码 / 10 码 | Hammer of Justice / Judgement |
| `STUN_DEFAULT_S` / `STUN_MARGIN_S` / `STUN_MOVED_YD` | 3 秒 / 0.5 秒 / 3 码 | 眩晕持续（技能文件优先）/ 标记提前结束 / 移动这么远就撤标记 |
| `ASSIST_HOLD_S` | 2 秒 | 等坦克仇恨 |
| `MELEE_YD` / `ATTACK_RESEND_S` | 5 码 / 4 秒（按轮约 3.5 秒） | 超出近战多久重发 attack |
| `NOTES_KEEP` | 20 | 没生效记录保留条数 |
| `EMERGENCY_YD` / `HEALER_REACH_YD` / `HEALER_OOM_PCT` | 40 码 / 40 码 / 15% | 应急治疗：他离骑士 / 他离 Owenheal 超过就算治疗够不着 / Owenheal 的蓝低于就算顾不上 |
| `STILL_S` / `EMERGENCY_LOS_FAILS` | 0.5 秒 / 2 次 | 站着多久才读条 / 8 秒内视线失败几次就不给他读 |
| `CAST_S` | Holy Light 2.5 秒、Flash of Light 1.5 秒 | 技能文件没有 `cast_s` 时的读条时间 |
| 公共冷却 | 1.5 秒 | |

### 4. 和其他角色的联动

- **写 `stun` 标记**（`data\marks\Owenlight.json`）：法师算它被控（不羊、12 码内有它就不放 Frost Nova、Flamestrike 落点 11 码内有它就不放）；盗贼不在它身上叠 Gouge；治疗不把它算作打自己的怪。骑士自己也不对有眩晕标记的怪放 Hammer of Justice。坦克不看这个标记。
- **读别人的标记**：`sheep`、`gouge` 的怪不打、不救，自动攻击挂在上面就停。
- **主力链**：坦克活着时协助坦克的目标，等仇恨 2 秒；坦克死了骑士自己是主力，自己挑目标，立刻打；这时治疗、法师跟着骑士走，盗贼打骑士的目标。
- **救治疗**：只救 Owenheal。同一只怪，法师也会立刻打（不羊它），盗贼也会直接打它；如果它是坦克的锁定，坦克嘲讽。
- **补 buff**：给全队五个人。
- **交水**（2026-12-08，默认关）：读 `data\trade\Owenfrost.json`（只认这个文件里给自己的单子），写 `data\trade\Owenlight.json`；法师先给 Owenheal，再给骑士；开关只在法师那边。
- 脱战不跟随任何人，也从不发 move（大撤退除外）：服务器的 attack 带它走进近战。

### 5. 日志行和控制台

| 日志行 | 什么时候写 | 控制台显示 |
|---|---|---|
| `action` | 每个动作 | 「动作」，标签：不打被控的怪、不追逃跑的怪、保治疗、制裁之锤、攻击、加血（应急治疗）、加 buff、圣印、审判、停止攻击；`save_healer`、`emergency_heal` 进关键事件「濒危救治」 |
| `trade` `seen` / `opened` / `accepted` / `declined` / `done` / `end` | 交水（2026-12-08），同治疗 | 「交水」 |
| `hold` | 停住的节点变了 | 「等待」，如「解围治疗 › 保持：本轮不动作」、「协助主力 › 待命」、「协助主力 › 等坦克仇恨」 |
| `flee` | 骑士的 `prepare` 跑 `fleeing` | 「逃跑」；`stop_chase` 的停止攻击进关键事件「逃跑的怪」 |
| `retreat` `leg` / `stuck_skip` / `done` / `rooted` / `rooted_end` | 大撤退中 | 「大撤退」 |
| `breath` | 水下 | 「呼吸」 |

buff 没生效不单独写日志，只记在 `memory["buff_not_landed"]`，下次再补这个 buff 时写进动作的 `why`。骑士不选点，没有 `spot` 行；也没有 `rotation` 行。

动作的 `why`：`emergency heal 名字 N% (3 s: N%): Owenheal dead / Owenheal mana N% / Owenheal N yd from him`、`target 怪id is a sheep / gouged`、`save Owenheal (N %) from 怪`、`stun 怪 on Owenheal`、`rescue Owenheal from 怪`、`buff Blessing of Might -> Owentank (missing)`（或 `expiring`，没生效过时加 `, did not land Nx before`；还有要补的加 `; then 队员:buff, ...`）、`assist Owentank: 怪`、`seal up`、`judgement 怪`。

### 6. 和原来设计（第一部分 v2 建议版）的不同

第一部分没有确认，代码是旧守护（第二部分）的移植，所以 v2 里新增的几项都没有：

- 保命（Divine Protection）2026-12-08 做了（`self_save`，见上表 0a，Supervisor 替用户定）；当主力时开 Righteous Fury 没做。
- 应急治疗（v2 的 C3）2026-12-08 做了（Supervisor 替用户定，审计 L1），条件按 v2：有人濒危、治疗顾不上、40 码内、骑士没在走；排在救治疗之后（v2 是"救治疗 > 应急治疗"），不看骑士自己的蓝（Holy Light 蓝不够时服务器拒绝，3 秒内不再试）；学会 Flash of Light 后它优先。
- buff：战斗中和脱战都是剩 30 秒以内就补、五个人都补；v2 建议的"脱战 60 秒、战斗中只补主力、Owenheal 和自己的光环"没做。
- 等仇恨：仍要求怪在打坦克；v2 建议的"目标在打骑士自己时不用等"没做。
- 不单独移动到怪前 2 码，靠 attack 让服务器走过去，5 码外 4 秒重发。
- 脱战不跟随（v2 第 7 节的问题没有答复）。
- v2 之后加的：不追逃跑的怪（2026-12-05）、大撤退和赶路不还手（2026-12-06，赶路时只补 buff）、眩晕标记提前 0.5 秒结束并在怪读条或移动时撤掉、不打死怪、收法师的水（2026-12-08，默认关）。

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
| Judgement | 10 码，冷却 10 秒（守护按 10.5 秒算），身上有 Seal of Righteousness 才放 |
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
    Q4 -- 否 --> Q5{"对他视线失败后还在跳过期（10 秒起翻倍到 60 秒），或这个 buff 还在等生效？"}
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
| BUFF_LOS_SKIP_S / BUFF_LOS_MAX_S | 10 秒 / 60 秒 | 视线失败的队员第一次跳过时间 / 连着失败翻倍的上限 |
| ASSIST_HOLD_S | 2 秒 | 等坦克仇恨 |
