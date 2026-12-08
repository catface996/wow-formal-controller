# 五人队技能审计：技能书、决策树和训练缺口（2026-12-08）

只读审计。没有移动、施法、训练、购买、装备、点天赋，没有重启任何进程，除这份报告外没有改任何文件。

## 0. 范围和数据来源

| 数据 | 来源 |
|---|---|
| 已学技能、天赋、技能值 | 2026-12-08 约 05:50 UTC，五个 MCP 服务器各调用一次 `spellbook`、`talents`、`skills` |
| 战斗中放什么技能 | `decide/trees/tank.py`、`paladin.py`、`healer.py`、`mage.py`、`rogue.py`、`shared.py` |
| 技能名怎么变成 id | `decide/execute.py`（`Executor.load_spellbook` / `spell` / `_cast`）、`decide/context.py`（`Context.spell` / `ranks`） |
| 技能配置 | `decide/skills/<角色>.json`。守护启动时读一次；执行器只放文件里 `enabled` 的技能（`decide/__main__.py:45` `ex.allowed = set(skills.enabled(sk))`），文件里没有的技能一律不放 |
| 实际施放 | `logs/archive/decide_*-20261206-*.jsonl`、`*-20261207-*.jsonl` 和 `logs/decide_*.jsonl`，2026-12-04 13:17 到 2026-12-08 05:55 UTC（约 4.5 天） |
| 当前光环和血蓝 | `data/snapshot.json`（05:49 UTC） |
| 可训练技能 | `train` 工具要站在训练师旁边才能列清单（工具说明：离远了回 "too far from the trainer"），不能远程读。第 2 节按经典 1.12 训练表整理，标为"经典资料"。到训练师处先用 `train` 不带 `spells` 列一次核对，本服务器是定制服务器 |

## 结论速览

1. **五个人的技能书停在约 18 级的训练。** 今天的技能书和 `decide/tests/spellbooks.py` 里 2026-12-04（22 级）抄下的完全一样；各技能的最高等级对应 14–18 级的训练表。到 28 级，每人缺 15–30 个技能或等级。
2. **代码里没有写死低等级的技能 id。** 五棵树都用技能名，执行器取技能书里同名的最高等级（`execute.py` `Executor.spells`）。日志里每个技能只出现一个 id，就是最高等级那个。唯一放低等级的是牧师的降级治疗（`healer.py` `downrank()`），这是有意的。所以训练后，同名技能的新等级最多 10 分钟（`BOOK_FORCE_S`）就自动用上；全新的技能要先进技能文件，再重启守护。
3. **学会了却没人放的 buff：** Power Word: Fortitude、Arcane Intellect、Frost Armor、Inner Fire。快照里五个人身上的队伍 buff 只有 Devotion Aura 和一个 Blessing（另有坦克的 Defensive Stance、法师的 Clearcasting 和 Inspiration）。
4. **圣骑士会 Holy Light，19 点天赋全在神圣系（其中 11 点只对治疗有用），守护从不加血。**
5. **天赋和守护的打法对不上：** 坦克 19 点全在武器系（持盾防御姿态，7 点没用）；法师 19 点全在奥术系，守护却不放奥术法术（8 点没用）；盗贼点了匕首天赋（5 点），用的是锤。
6. **蓝量：** 牧师 31% 的蓝花在 Shadow Word: Pain，4.5 天里治疗类法术因"蓝不够"被拒约 300 次；法师 35% 的蓝花在 Fire Blast（每点蓝伤害最低的那个），因"蓝不够"被拒 537 次；牧师包里没有法力药水（"you don't have that item in your bags" 100 次）。
7. **可能"服务器接受了但没生效"的施放（待验证）：** 防御姿态下的 Thunder Clap（接受 187 次）和 Mocking Blow（184 次），1.12 规则里都要战斗姿态；用锤时的 Backstab（今天 30 次、昨天 162 次），1.12 规则里要主手匕首。服务器回的 "OK queued" 不等于生效（2026-12-05 Slice and Dice 就是这样）。

---

## 1. 每个角色：已学技能和守护的使用

"最高级 (id)"是技能书里这个技能最高的等级。"守护"一栏写哪个函数、什么条件下放它。每个角色后面三项对应任务的三个问题：学会但不用；用的等级低于已学最高级；用了但不会（或当前状态下用不了）。

### 1.1 Owentank（战士，防御姿态，持盾）

| 技能 | 最高级 (id) | 守护（`tank.py`） |
|---|---|---|
| Taunt | 无等级 (355) | `taunt()`：锁定的怪在打别人，坦克自己的普攻已上 0.8 秒，在嘲讽距离内；Taunt → Mocking Blow |
| Mocking Blow | 1 级 (694) | `taunt()` 的后备 |
| Shield Bash | 1 级 (72) | `interrupt()`：只打断锁定目标的可打断读条 |
| Revenge | 1 级 (6572) | `threat()` → `single_threat()` 第一位（身上有 Defensive State） |
| Battle Shout | 2 级 (5242) | `single_threat()`：身上没有、锁定目标在打坦克、怒气 ≥ 25 |
| Heroic Strike | 3 级 (285) | `single_threat()`：怒气 ≥ 45（4.5 天只成功 23 次） |
| Sunder Armor | 1 级 (7386) | `single_threat()` |
| Bloodrage | 无等级 (2687) | `single_threat()` 最后：怒气 < 15、血 ≥ 50% |
| Thunder Clap | 2 级 (8198) | `threat()`：8 码内 2 只以上在打队伍的怪，附近没有羊、没有没开打的怪 |
| Demoralizing Shout | 1 级 (1160) | `threat()` 同上，30 秒内不重复（除非来了新怪） |
| Shield Block | 无等级 (2565) | 不用 |
| Disarm | 无等级 (676) | 不用 |
| Rend | 2 级 (6546) | 不用 |
| Hamstring | 1 级 (1715) | 不用 |
| Overpower | 1 级 (7384) | 不用 |
| Charge | 1 级 (100) | 不用（技能文件："冲锋会拉怪，守护不用"） |
| Battle Stance / Defensive Stance | (2457 / 71) | 不切换，一直防御姿态 |
| Perception（人类种族技能） | (20600) | 不用（`enabled: false`） |
| Elemental Fury | (877) | 服务器给的怪物技能，`enabled: false` |

- **学会但不用：** Shield Block、Disarm、Rend、Hamstring、Overpower、Charge、姿态切换；非职业的 First Aid（6/75）和 Linen Bandage、Blacksmithing 配方。其中 Hamstring、Overpower、Charge 在 1.12 防御姿态下本来就放不了。
- **用的等级低于最高级：** 没有。日志里 Sunder 只有 7386、Thunder Clap 只有 8198 等，都是最高级。
- **用了但不会 / 当前状态用不了：** 没有不会的。待验证：Thunder Clap、Mocking Blow 在 1.12 只能在战斗姿态放，守护从不切姿态，服务器却接受了 187 和 184 次，没有一次姿态相关的拒绝。要确认怒气是否真的扣了（见 3.2 T1）。
- 武器技能：Defense 140/140、Swords 145/145、Maces 120/145、Axes 120/140、Unarmed 122/140。

### 1.2 Owenlight（圣骑士）

| 技能 | 最高级 (id) | 守护（`paladin.py`） |
|---|---|---|
| Lay on Hands | 1 级 (633) | `r_save()` → `healer_saves()`：Owenheal < 15%、40 码内 |
| Blessing of Protection | 1 级 (1022) | `healer_saves()`：Owenheal < 25%、30 码内、没有 Forbearance |
| Hammer of Justice | 1 级 (853) | `r_stun()` / `stun_opts()`：打 Owenheal 的怪在 10 码内、没被控 |
| Judgement | 无等级 (20271) | `a_judgement()`：身上有圣印、10 码内、冷却 + 0.5 秒；也是 `stun_opts()` 的后备 |
| Seal of Righteousness | 3 级 (20288) | `a_seal()`：协助时身上没有圣印 |
| Blessing of Might | 2 级 (19834) | `r_buffs()`：Owentank、Owenlight、Owenblade |
| Blessing of Wisdom | 1 级 (19742) | `r_buffs()`：Owenheal、Owenfrost |
| Devotion Aura | 2 级 (10290) | `r_buffs()`：自己 |
| Holy Light | 3 级 (647) | 不用 |
| Consecration（天赋） | 1 级 (26573) | 不用（技能文件："还没有规则使用它"） |
| Seal of the Crusader | 2 级 (20162) | 不用 |
| Retribution Aura | 1 级 (7294) | 不用 |
| Righteous Fury | 无等级 (25780) | 不用 |
| Divine Protection | 2 级 (5573) | 不用 |
| Purify | 无等级 (1152) | 不用 |
| Blessing of Freedom | 无等级 (1044) | 不用 |
| zzOLDHip Shot III | (1973) | 服务器废弃技能，`enabled: false` |

- **学会但不用：** Holy Light（1–3 级）、Consecration、Seal of the Crusader、Retribution Aura、Righteous Fury、Divine Protection、Purify、Blessing of Freedom。
- **用的等级低于最高级：** 没有（日志：Seal of Righteousness 只有 20288，Blessing of Might 只有 19834）。
- **用了但不会：** 没有。
- 蓝：4.5 天的施法蓝耗里 Seal of Righteousness 57%、Blessing of Might 25%、Blessing of Wisdom 16%。决策树文档统计过出手时蓝量中位数 87%（`决策树/Owenlight-圣骑士-决策树.md` 一.1），有余力加血。
- 武器技能：Two-Handed Maces 145/145、Maces 125/145、Defense 140/140。

### 1.3 Owenheal（牧师，治疗）

| 技能 | 最高级 (id) | 守护（`healer.py`） |
|---|---|---|
| Lesser Heal | 3 级 (2053)；也有 2052、2050 | `b_heal()` 脱战 < 70%（降级）；`c2_danger()`；`c4_heal()`（降级，蓝 < 35% 时排在 Heal 前） |
| Heal | 1 级 (2054) | `c2_danger()`；`c4_heal()`（降级，现在只有 1 级） |
| Renew | 2 级 (6074) | `b_heal()`、`c2_danger()`、`c4_heal()`、`r_heal()`、`t_heal()`；同一人 15 秒一次 |
| Power Word: Shield | 3 级 (600) | `c2_danger()` 第一位（没有 Weakened Soul）、`r_heal()`、`t_heal()` |
| Desperate Prayer（人类种族） | 2 级 (19236) | `c2_danger()` 自己濒危时第一位、`r_heal()` |
| Fade | 1 级 (586) | `c3_safe()`：被打、没有安全点、主力在 10 码内 |
| Shadow Word: Pain | 3 级 (970) | `c5_swp()`：打主力 3 秒以上的怪，蓝 ≥ 50%，怪血 ≥ 25%，同一只 18 秒一次 |
| Power Word: Fortitude | 2 级 (1244) | 不用 |
| Inner Fire | 1 级 (588) | 不用 |
| Resurrection | 1 级 (2006) | 不用 |
| Dispel Magic | 1 级 (527) | 不用 |
| Cure Disease | 无等级 (528) | 不用 |
| Smite | 3 级 (598) | 不用 |
| Mind Blast | 2 级 (8102) | 不用 |
| Holy Nova（天赋） | 1 级 (15237) | 不用（技能文件："还没有规则使用它"） |
| Psychic Scream | 1 级 (8122) | `enabled: false`（用户规则：副本里不用恐惧） |
| Shoot（魔杖） | (5019) | `enabled: false` |

- **学会但不用：** Power Word: Fortitude、Inner Fire、Resurrection、Dispel Magic、Cure Disease、Smite、Mind Blast、Holy Nova；Psychic Scream 和 Shoot 是按规则禁用。
- **用的等级低于最高级：** 只有有意的降级：Lesser Heal 用了 2052（2 级）和 2053（3 级），按 `downrank()` 选"能补上 85% 缺口的最便宜等级"。Renew、Shield、Shadow Word: Pain、Desperate Prayer 都用最高级。
- **用了但不会：** 法术没有。`healer.py` 的 `CAST_TIME_S` 里写了 Flash Heal、Greater Heal 的读条时间，但没有规则放它们（还没学）。`c2_mana_potion()` 用的法力药水包里没有：108 次 `use_item` 里 100 次 "you don't have that item in your bags"。
- **数据错误：** 技能文件 `Heal` 的 `cast_s` 是 3.0，但 Divine Fury 5/5 让 Heal 读条少 0.5 秒，应是 2.5。日志：569 次 Heal 之后，下一个动作最早 3.0 秒才出（139 次 3.0 秒，163 次 4.0 秒），即守护在每次 Heal 后都多等 ≥ 0.5 秒，近三成多等一整轮（见 3.4 H3）。
- 武器技能：Maces 145/145、Wands 76/140。

### 1.4 Owenfrost（法师）

| 技能 | 最高级 (id) | 守护（`mage.py`） |
|---|---|---|
| Fire Blast | 2 级 (2137) | `nukes()` 排第一（技能文件伤害 64 / 1.5 秒公共冷却 = 42.7/秒）；`c4_flee()` 第一；`blast()` 走路时 |
| Fireball | 4 级 (3140) | `nukes()` 第二（111 / 3.0 秒 = 37/秒）；`c4_flee()` 最后 |
| Frostbolt | 3 级 (837) | `nukes()` 第三（54 / 2.2 秒 = 24.5/秒）；`c4_flee()` 第二 |
| Polymorph | 1 级 (118) | `c3_polymorph()`、`c3_refresh()` |
| Frost Nova | 1 级 (122) | `c2_survive()`、`c3_nova()`、`r_nova()` |
| Flamestrike | 1 级 (2120) | `c3_flamestrike()`：主力身边 2 只以上、主力已扛 3 秒、蓝 ≥ 35%、8 秒一次 |
| Arcane Missiles | 2 级 (5144) | 不用（技能文件："引导技能，挪一步就断，不用"） |
| Arcane Explosion | 1 级 (1449) | 不用（"要贴近怪群，v2 不用"） |
| Arcane Intellect | 2 级 (1460) | 不用 |
| Frost Armor | 2 级 (7300) | 不用 |
| Dampen Magic | 1 级 (604) | `enabled: false` |
| Conjure Food / Water | 2 级 (597 / 5505) | `enabled: false` |
| Slow Fall、Detect Magic、Shoot | | `enabled: false` |

- **学会但不用：** Arcane Intellect、Frost Armor、Arcane Missiles、Arcane Explosion；Dampen Magic、造水造面包、Slow Fall、Detect Magic、魔杖是禁用。
- **用的等级低于最高级：** 没有（日志：Fireball 只有 3140，Fire Blast 只有 2137，Frostbolt 只有 837）。
- **用了但不会：** Scorch 写在技能文件里（use nuke，带伤害表），还没学；`nukes()` 跳过不认识的技能，学会后自动进伤害排序，无害。
- 名字叫 frost，实际打法是火：Frostbolt 只占 2% 的蓝，天赋 19 点全在奥术。
- 蓝：Fireball 56%、Fire Blast 35%；"not enough power" 拒绝 537 次（Fireball 244、Frostbolt 169、Fire Blast 124）。快照里脱战蓝 46%。
- 武器技能：Staves 137/140、Wands 53/140。

### 1.5 Owenblade（盗贼，锤 + 枪）

| 技能 | 最高级 (id) | 守护（`rogue.py`） |
|---|---|---|
| Sinister Strike | 3 级 (1758) | `combo()` 的攒点技能 |
| Backstab | 2 级 (2589) | `combo()`：站在怪背后 60° 内时排在 Sinister Strike 前 |
| Eviscerate | 3 级 (6761) | `combo()`：4 点以上，或怪 < 25% 时 2 点以上 |
| Slice and Dice | 1 级 (5171) | `combo()`：精英 / 稀有 / 首领、2–3 点、身上没有；目标是怪的 id（2026-12-05 起，257 次生效、14 次没生效） |
| Kick | 1 级 (1766) | `c2_interrupt()`：近战内可打断读条 |
| Gouge | 2 级 (1777) | `c2_interrupt()` 的后备：读条 1.5 秒内结束、怪没被控 |
| Feint | 1 级 (1966) | `c4_threat()`：有怪在打盗贼、坦克活着 |
| Evasion | 无等级 (5277) | `c1_survive()`：血 < 35%、有怪在打它 |
| Sprint | 1 级 (2983) | 不用 |
| Expose Armor | 1 级 (8647) | 不用（和坦克的 Sunder Armor 冲突） |
| Garrote、Sap | 1 级 (703 / 6770) | 不用（潜行开场技） |
| Stealth | 1 级 (1784) | `enabled: false`（潜行会停掉战斗动作） |
| Throw、Shoot Gun、Pick Pocket、Pick Lock | | 不用 / 禁用 |

- **学会但不用：** Sprint、Expose Armor、Garrote、Sap、Stealth、Throw、Shoot Gun、Pick Pocket、Pick Lock。
- **用的等级低于最高级：** 没有。
- **用了但当前状态用不了（待验证）：** Backstab 在 1.12 要主手匕首。用户说盗贼用锤，日志里 Backstab 仍在被接受（12-07 162 次，12-08 30 次），没有武器类拒绝。若它没生效，除了浪费这一轮，`learn()` 还会给连击点计数 +1（每个被接受的攒点技能 +1），Eviscerate 就会在实际点数更少时放出（见 3.6 B1）。
- 武器技能：Maces 145/145、Daggers 140/140、Dual Wield 140/140、Guns 1/140（Shoot Gun 几乎打不中，守护也不用）、Thrown 58/140。

---

## 2. 训练缺口、训练地点、天赋

### 2.1 训练地点（联盟，经典 1.12 资料）

| 职业 | Darnassus | Stormwind | Ironforge |
|---|---|---|---|
| 战士 Owentank | 有（Warrior's Terrace） | 有（Old Town） | 有（Military Ward） |
| 圣骑士 Owenlight | **没有** | 有（Cathedral of Light） | 有（Mystic Ward） |
| 牧师 Owenheal | 有（Temple of the Moon） | 有（Cathedral of Light） | 有（Mystic Ward） |
| 法师 Owenfrost | **没有** | 有（Mage Quarter） | 有（Mystic Ward） |
| 盗贼 Owenblade | 有（Cenarion Enclave） | 有（Old Town） | 有（Forlorn Cavern） |

- Astranaar（灰谷）和 Auberdine（黑海岸）没有这五个职业的训练师；Astranaar 有猎人训练师 Alenndaar Lapidaar 和专业训练师（[Wowhead Ashenvale NPC 列表](https://www.wowhead.com/tbc/zone=331/ashenvale)）。
- Darnassus 最近（Auberdine 坐船到 Rut'theran Village，再走传送门），但只能训练战士、牧师、盗贼。圣骑士和法师必须去 Stormwind 或 Ironforge。
- 建议全队一次去 Ironforge（或 Stormwind，两城之间有地铁），五个职业都能训练：Auberdine 坐船到 Menethil Harbor（湿地），再飞或走到 Ironforge。
- 法师训练后会有 Teleport: Stormwind / Ironforge（20 级，要传送符文），以后可以自己回城训练。
- 训练费没有查到（要站在训练师旁边才能列）；`train` 的列表会给每项费用和总价。

### 2.2 Owentank：28 级以内没学的、30 级的（经典资料）

| 学习等级 | 技能 / 等级 | 对守护的意义 |
|---|---|---|
| 20 | Cleave 1 级 | 任何姿态；多怪时代替 Heroic Strike 的怒气出口 |
| 20 | Rend 3 级 | 守护不用 Rend |
| 20 | Retaliation | 只能战斗姿态，不用 |
| 22 | ★ Sunder Armor 2 级 | 守护的主力仇恨技能（2093 次），减甲和仇恨更高，不用改代码 |
| 22 | ★ Battle Shout 3 级 | 全队近战攻强更高，不用改代码 |
| 22 | Intimidating Shout | 群体恐惧，和"副本不用恐惧"的规则冲突，不建议 |
| 24 | ★ Revenge 2 级 | 最常放的技能（3135 次），伤害和仇恨更高 |
| 24 | ★ Heroic Strike 4 级、Demoralizing Shout 2 级 | 不用改代码 |
| 24 | Execute 1 级 | 只能战斗 / 狂暴姿态，坦克用不了 |
| 26 | ★ Challenging Shout | 群体嘲讽，应急（3.2 T2） |
| 26 | Mocking Blow 2 级、Charge 2 级 | 都要战斗姿态 |
| 28 | ★ Shield Wall | 减伤 75%，应急（3.2 T2） |
| 28 | Thunder Clap 3 级、Overpower 2 级 | Thunder Clap 要战斗姿态（见 T1） |
| 30 | Berserker Stance（职业任务）、Intercept、Slam、Cleave 2 级、Rend 4 级 | 对坦克价值低 |

训练地点：Darnassus / Stormwind / Ironforge 都可以。

### 2.3 Owenlight

| 学习等级 | 技能 / 等级 | 对守护的意义 |
|---|---|---|
| 12 | ★ Redemption 1 级（24 级 2 级） | 复活队友，现在全队只有牧师会复活 |
| 20 | ★ Flash of Light 1 级（26 级 2 级） | 1.5 秒小治疗，应急治疗的首选（3.3 L1） |
| 20 | ★ Devotion Aura 3 级（30 级 4 级） | 全队护甲，不用改代码 |
| 20 | Exorcism 1 级（28 级 2 级） | 只对亡灵 / 恶魔，瞬发远程伤害 |
| 20 | Sense Undead | 不用 |
| 22 | ★ Holy Light 4 级（30 级 5 级） | 应急治疗 |
| 22 | ★ Blessing of Might 3 级 | 不用改代码 |
| 22 | Seal of the Crusader 3 级、Seal of Justice、Concentration Aura | 守护不用 |
| 24 | ★ Blessing of Wisdom 2 级 | 不用改代码 |
| 24 | ★ Hammer of Justice 2 级（眩晕 3 → 4 秒） | 救治疗；技能文件 `duration_s` 要改成按等级（3.3 L8） |
| 24 | Blessing of Protection 2 级、Turn Undead | |
| 26 | ★ Seal of Righteousness 4 级 | 圣印和审判伤害，不用改代码 |
| 26 | Blessing of Salvation | 降 30% 仇恨，可给法师 / 盗贼（3.3 L5） |
| 26 | Retribution Aura 2 级 | 守护不用 |
| 28 | Shadow Resistance Aura 1 级 | |
| 30 | Consecration 2 级（要天赋）、Lay on Hands 2 级、Divine Intervention、Seal of Light | |

训练地点：Stormwind 或 Ironforge（Darnassus 没有）。

### 2.4 Owenheal

| 学习等级 | 技能 / 等级 | 对守护的意义 |
|---|---|---|
| 20 | ★ Flash Heal 1 级（26 级 2 级） | 1.5 秒急救（3.4 H4） |
| 20 | ★ Renew 3 级（26 级 4 级） | 最常放的法术（2843 次），不用改代码 |
| 20 | Inner Fire 2 级 | 自身护甲（3.4 H6） |
| 20 | Holy Fire 1 级（24 级 2 级） | 治疗不打输出，不用 |
| 20 | Feedback（人类牧师种族）、Mind Soothe、Shackle Undead | 不用 |
| 20 左右 | Fade 2 级 | 等级不确定，到训练师处看 |
| 22 | ★ Heal 2 级（28 级 3 级） | 技能文件已有 460 / 604 的治疗量，降级会自动用上 |
| 22 | Resurrection 2 级 | 复活后血蓝更多 |
| 22 | Smite 4 级、Mind Blast 3 级、Mind Vision | 不用 |
| 24 | ★ Power Word: Fortitude 3 级 | +20 耐力（现在 2 级 +8），要守护补 buff（3.4 H1） |
| 24 | ★ Power Word: Shield 4 级（30 级 5 级） | 不用改代码 |
| 24 | Mana Burn | 不用 |
| 26 | Shadow Word: Pain 4 级、Desperate Prayer 3 级 | 不用改代码 |
| 28 | Holy Nova 2 级、Psychic Scream 2 级、Mind Blast 4 级 | 守护不用 |
| 30 | Prayer of Healing 1 级、Inner Fire 3 级、Smite 5 级、Shadow Protection、Mind Control | Prayer of Healing 可做群体治疗（以后） |

训练地点：Darnassus / Stormwind / Ironforge。

### 2.5 Owenfrost

| 学习等级 | 技能 / 等级 | 对守护的意义 |
|---|---|---|
| 18 | Remove Lesser Curse、Amplify Magic 1 级 | 低 |
| 20 | ★ Frostbolt 4 级（26 级 5 级） | 54 → 78 / 104 伤害（技能文件） |
| 20 | ★ Polymorph 2 级 | 羊 20 → 30 秒，技能文件已有等级表，补羊次数少三分之一 |
| 20 | ★ Evocation | 回蓝（3.5 M4） |
| 20 | Blink、Mana Shield 1 级（28 级 2 级）、Fire Ward 1 级、Frost Armor 3 级、Blizzard 1 级（28 级 2 级）、Conjure Water 3 级、各城传送 | Frost Armor 3 级配合 M1 |
| 22 | ★ Fire Blast 3 级（30 级 4 级） | 64 → 85 / 117 伤害 |
| 22 | ★ Scorch 1 级（28 级 2 级） | 1.5 秒火法术，伤害 62 / 85；技能文件已配好，学会后自动排第一或第二 |
| 22 | Arcane Explosion 2 级、Frost Ward 1 级、Conjure Food 3 级 | 低 |
| 24 | ★ Fireball 5 级（30 级 6 级） | 111 → 163 / 216 伤害（+47% / +95%） |
| 24 | ★ Counterspell | 远程打断（3.5 M3） |
| 24 | Arcane Missiles 3 级、Flamestrike 2 级、Dampen Magic 2 级 | Flamestrike 2 级不用改代码 |
| 26 | ★ Frost Nova 2 级、Cone of Cold 1 级 | Frost Nova 2 级不用改代码；Cone of Cold 要朝向，暂不建议 |
| 28 | ★ Arcane Intellect 3 级（+15 智力）、Conjure Mana Agate | 配合 M1；法力玛瑙是回蓝物品 |
| 30 | Ice Armor 1 级、Arcane Explosion 3 级、Amplify Magic 2 级、Fire Ward 2 级、Conjure Water 4 级 | Ice Armor 代替 Frost Armor |

训练地点：Stormwind 或 Ironforge（Darnassus 没有）。

### 2.6 Owenblade

| 学习等级 | 技能 / 等级 | 对守护的意义 |
|---|---|---|
| 18 | Ambush 1 级（26 级 2 级） | 潜行技，守护不用 |
| 20 | Backstab 3 级（28 级 4 级） | 用锤时没用 |
| 20 | Rupture 1 级（28 级 2 级） | 流血终结技，可选 |
| 20 | Stealth 2 级 | 不用 |
| 20 | ★ 毒药职业任务 → Instant Poison 1 级（28 级 2 级）、Crippling Poison | 武器毒药，伤害提升大；涂毒要物品操作，适合交给模型做 |
| 22 | ★ Sinister Strike 4 级（30 级 5 级） | 主攒点技能（4889 次），不用改代码 |
| 22 | Garrote 2 级、Vanish、Distract | 守护不用 |
| 24 | ★ Eviscerate 4 级 | 主终结技，不用改代码 |
| 24 | Detect Traps、Mind-numbing Poison | |
| 26 | ★ Kick 2 级 | 打断伤害更高 |
| 26 | Cheap Shot、Expose Armor 2 级 | 潜行技 / 和 Sunder 冲突 |
| 28 | ★ Feint 2 级 | 降仇恨更多，不用改代码 |
| 28 | Sap 2 级 | 不用 |
| 30 | ★ Kidney Shot 1 级 | 用连击点的眩晕，可做 Kick 的后备（3.6 B2） |
| 30 | Garrote 3 级、Disarm Trap、Deadly Poison | |

训练地点：Darnassus / Stormwind / Ironforge。

### 2.7 天赋现状（五人都是 19 点已点完，未分配 0 点）

工具的 `tab` 编号：战士 0 武器 / 1 狂暴 / 2 防护；圣骑士 0 神圣 / 1 防护 / 2 惩戒；牧师 0 戒律 / 1 神圣 / 2 暗影；盗贼 0 刺杀 / 1 战斗 / 2 敏锐；法师 0 奥术、2 冰霜，火系天赋也标成了 0（工具的编号问题，按名字分）。

| 角色 | 树 | 已点 | 对现在的守护 |
|---|---|---|---|
| Owentank | 武器 19 / 狂暴 0 / 防护 0 | Improved Heroic Strike 3/3、Improved Rend 3/3、Tactical Mastery 5/5、Deep Wounds 3/3、Improved Overpower 2/2、Anger Management 1/1、Two-Handed Weapon Specialization 2/5 | 有用：Improved Heroic Strike、Anger Management、Deep Wounds；Tactical Mastery 只在切姿态时有用。没用 7 点：Improved Rend（守护不放 Rend）、Improved Overpower（战斗姿态技能）、Two-Handed Weapon Specialization（持盾）。没有任何防护天赋（Defiance、Shield Specialization、Anticipation、Toughness、Last Stand） |
| Owenlight | 神圣 19 / 防护 0 / 惩戒 0 | Divine Intellect 5/5、Spiritual Focus 5/5、Consecration 1/1、Healing Light 3/3、Improved Lay on Hands 2/2、Illumination 3/5 | 有用：Divine Intellect（蓝）、Improved Lay on Hands。只对治疗有用的 11 点：Spiritual Focus、Healing Light、Illumination；Consecration 学了没规则用。下一步（29/30 级）：Illumination 补满，之后 Divine Favor |
| Owenheal | 戒律 0 / 神圣 19 / 暗影 0 | Holy Specialization 5/5、Divine Fury 5/5、Improved Renew 2/3、Inspiration 3/3、Holy Nova 1/1、Improved Healing 2/3、Holy Reach 1/2 | 和打法匹配。白点 2 点：Holy Reach（只加 Smite / Holy Fire 射程）、Holy Nova（没规则用）。下一点：Improved Healing 3/3 或 Improved Renew 3/3；20 点后 Spirit of Redemption / Spiritual Guidance |
| Owenfrost | 奥术 19 / 火 0 / 冰 0 | Arcane Subtlety 2/2、Arcane Focus 3/5、Arcane Concentration 5/5、Magic Absorption 4/5、Improved Arcane Explosion 3/3、Arcane Resilience 1/1、Arcane Meditation 1/3 | 有用：Arcane Concentration（任何法术都能出 Clearcasting，快照里正挂着）、Magic Absorption、Arcane Meditation、Arcane Resilience。没用 8 点：Arcane Subtlety、Arcane Focus、Improved Arcane Explosion 只影响奥术法术，守护不放。下一步：Arcane Meditation 3/3，20 点后 Arcane Mind |
| Owenblade | 刺杀 0 / 战斗 19 / 敏锐 0 | Improved Gouge 3/3、Improved Sinister Strike 2/2、Improved Backstab 3/3、Precision 5/5、Endurance 2/2、Improved Sprint 2/2、Dagger Specialization 2/5 | 有用：Precision、Improved Sinister Strike、Improved Gouge、Endurance（Evasion 冷却短）。用锤时没用 7 点：Improved Backstab、Dagger Specialization、Improved Sprint（守护不放 Sprint）。29 级第 20 点可点 Mace Specialization |

Owentank 和 Owenlight 快到 29 级，会各多 1 点。

---

## 3. 改进建议

### 3.1 总排序（按期望收益）

| # | 建议 | 位置 | 预期效果 | 主要风险 | 前提 |
|---|---|---|---|---|---|
| 1 | 全队去 Ironforge / Stormwind 训练到 28 级 | 不改代码；训练后跑 `skills_sync`（第 4 节） | 新等级自动用上：Fireball +47%、Fire Blast +33%、Frostbolt +93%、Heal 318 → 604、Sunder / Revenge / Renew / Shield / 祝福 / 圣印全部升级；外加 Shield Wall、Flash Heal、Flash of Light、Redemption、Counterspell 等新技能 | 花钱；路上的风险；新技能要进技能文件并重启守护 | 无 |
| 2 | 牧师补 Power Word: Fortitude | `healer.py` B_out_of_combat 和 travel_group 新规则 | 每人 +80 血（2 级）；训练 3 级后 +200 血（Owenheal 525 → 约 725） | 每次 155 蓝；补 buff 那几轮不跟随 | 无 |
| 3 | 法师补 Arcane Intellect（Owenheal、Owenlight、自己）和 Frost Armor | `mage.py` B_out_of_combat 新规则 | 三个施法者每人约 +105 蓝（2 级）/ +225 蓝（3 级）；法师挨打时护甲更高、近战攻击者被减速 | 法师的蓝本来就紧 | 无 |
| 4 | 收紧牧师的 Shadow Word: Pain | `healer.py` `c5_swp()`、`SWP_*` 常数 | 它现在吃 31% 的蓝；砍一半约省 15% 的蓝给治疗，少"蓝不够"的治疗拒绝 | 杀怪略慢；dot 标记少了，法师可能羊到原本有 dot 的怪 | 用户确认（这是 v2 的 C5） |
| 5 | 圣骑士应急治疗 Holy Light / Flash of Light | `paladin.py` 新 Group；`trees/__init__.py` `CAST_TIME` | 治疗死了 / 没蓝 / 够不着时有第二个治疗；11 点神圣天赋开始有用 | 2.5 秒读条停手；治疗仇恨 | 用户确认（v2 §7 第一项） |
| 6 | 验证 Thunder Clap、Mocking Blow、Backstab 是否生效，没生效就从列表里拿掉 | `tank.py` `TAUNTS` / `threat()`；`rogue.py` `BUILDERS` / `combo()` | 坦克每次省 20 / 10 怒给 Revenge / Sunder；盗贼连击点计数准确 | 验证要一场战斗的只读快照 | 先验证 |
| 7 | Heal 读条 3.0 → 2.5 秒 | `decide/skills/Owenheal.json`；`healer.py` `CAST_TIME_S` | 每次 Heal 后早 0.5 秒出手，近三成的情况早一整轮 | 服务器若不算 Divine Fury，下个施法会顶掉读条 | 第一场战斗看日志 |
| 8 | 法师按蓝量选法术；Clearcasting 时放最贵的 | `mage.py` `nukes()` / `hit()` | 少 537 次那种"蓝不够"；蓝撑得更久 | 爆发略低 | 无 |
| 9 | 坦克 Shield Wall、Challenging Shout 应急 | `tank.py` 新 case table `EMERGENCY` | 少团灭 | 长冷却；Challenging Shout 会拉没开打的怪 | 训练（26 / 28 级） |
| 10 | 牧师危急时用 Flash Heal | `healer.py` `c2_danger()`；`Owenheal.json` | 急救早 1 秒落地 | 每点蓝治疗量比 Heal 低 | 训练（20 / 26 级） |
| 11 | 脱战复活：牧师 Resurrection，训练后圣骑士 Redemption | `healer.py` B_out_of_combat；`paladin.py` | 死一个人不用跑尸 | 10 秒读条；巡逻怪 | 验证死人 id 能当目标 |
| 12 | 法师 Counterspell | `mage.py` 新规则；`shared.py` 共用读条列表 | 打断盗贼够不着的远程读条 | 蓝；和盗贼重复打断 | 训练（24 级） |
| 13 | 坦克 Shield Block 喂 Revenge | `tank.py` `single_threat()` | 更多格挡 → 更多 Revenge、少掉血 | 和 Sunder 抢怒气 | 无 |
| 14 | 天赋：坦克转防护；法师转火或冰（或继续奥术到 Arcane Mind）；盗贼 29 级点 Mace Specialization | 天赋 | 坦克仇恨和减伤、法师伤害明显提高 | 洗点要金币，打法要用户定 | 用户决定 |
| 15 | 小项：Inner Fire、Divine Protection、Blessing of Salvation、Righteous Fury、Consecration、驱散、HoJ 眩晕时间表 | 各文件 | 小 | 见各节 | 见各节 |

### 3.2 tank.py（Owentank）

**T1 验证 Thunder Clap、Mocking Blow 是否生效（期望收益：中；成本低）**
- 原因：1.12 规则里两者只能在战斗姿态放；坦克一直在防御姿态（快照光环有 Defensive Stance），守护不切姿态。服务器接受了 187 / 184 次，没有姿态拒绝，但 "OK queued" 不等于生效。
- 验证：一场多怪战斗中，用一个只读的临时脚本每 0.5 秒读 `data/snapshot.json` 里 Owentank 的怒气，和 `logs/decide_Owentank.jsonl` 里 Thunder Clap / Mocking Blow 被接受的时刻对比（2026-12-05 验 Slice and Dice 用的就是这个办法）：被接受后怒气应分别少约 20 / 10。也可以事后用 `events` 看战斗记录有没有 Thunder Clap 的伤害。
- 没生效时：`TAUNTS = (TAUNT,)`；`threat()` 里 `aoe_names` 去掉 `THUNDER_CLAP`，只留 `DEMO_SHOUT`。效果：这些轮次改放 Revenge / Sunder Armor；Taunt 冷却时不会再以为"刚嘲讽过"（`taunt_t` 不会被一次假嘲讽占住 2.5 秒）。测试改 `decide/tests/test_tank.py` 里涉及 Mocking Blow / Thunder Clap 的用例。
- 服务器不查姿态时：不改。
- 不建议为它们切战斗姿态：切姿态占公共冷却，Tactical Mastery 5/5 只留 25 怒，战斗姿态没有减伤，放不了 Taunt、Revenge、Shield Block。

**T2 Shield Wall、Challenging Shout 应急（训练后；期望收益：中高）**
- 位置：`tank.py` 新增 case table `EMERGENCY`，写法照 `FAR_LOCK`（一行 = 名字、条件函数、then 函数，每行一句中文"为什么 + 谁的规则"，每行一个测试，外加"子节点顺序等于表的顺序"的测试），做成 `Group("emergency", *(Rule(n, w, t) for n, w, t in EMERGENCY), when=...)`，放在 `C_fight` 里 `stop_chase` 之后、`lock_out_of_view` 之前。
  - `shield_wall`：坦克血 < 25%，在打坦克的怪 ≥ 2 只或有精英 / 首领，身上没有 Shield Wall 光环，技能就绪、不在公共冷却 → 放 Shield Wall（防御姿态，不耗怒，30 分钟冷却，10 秒减伤 75%）。
  - `challenging_shout`：10 码内在打队伍的怪 ≥ 3 只，其中 ≥ 2 只的目标不是坦克（或 ≥ 2 只在打 Owenheal）；`aoe_clear()` 通过（半径 + 2 码内没有没开打的怪）；10 码内没有羊 / 凿击 → 放 Challenging Shout（10 分钟冷却，怪被迫打坦克 6 秒）。
- 风险：都是长冷却，条件要严。Challenging Shout 会把范围内没开打的怪也拉进来，必须带 `aoe_clear()`。6 秒后怪按仇恨回去，期间要靠 Demoralizing Shout / Sunder 补仇恨。技能文件要加这两个条目（`skills_sync --write` 之后把 use 改成 defensive / taunt）。

**T3 Shield Block 喂 Revenge（期望收益：中低）**
- 位置：`single_threat()`，Revenge 之后：`revenge_open()` 为假、锁定目标在打坦克、怒气 ≥ 250（Shield Block 10 + Sunder 15）→ 加 `"Shield Block"`。射程 0，执行器不带目标。
- 效果：1.12 的 Shield Block 5 秒内格挡 +75%（没有 Improved Shield Block 时只挡一次）；格挡就开 Defensive State → Revenge（5 怒，每点怒气仇恨最高）。
- 风险：怒气常在 1–20，会挤掉 Sunder；5 秒冷却。技能文件已有条目（use defensive）。

**T4 其他（低）**
- Cleave（20 级训练后）：怒气 ≥ 45 且 5 码内 2 只以上时代替 Heroic Strike；会砍到旁边的羊，要带 `sheep_near` 检查。怒气很少到 45，收益低。
- Disarm：锁定目标是精英 / 首领、在打坦克、怒气 ≥ 35 → Disarm（60 秒冷却）；不少怪免疫。
- Rend（Improved Rend 3/3 白点）：精英锁定目标、血 > 50% 时放；只打锁定目标，不碍羊。
- `castable()` 用技能书原价：Heroic Strike 书上 15 怒，Improved Heroic Strike 3/3 后实际 12 怒，守护多等 3 怒。

### 3.3 paladin.py（Owenlight）

**L1 应急治疗（v2 的 C3，`决策树/Owenlight-圣骑士-决策树.md` 一.4 已画好，等你确认；期望收益：高）**
- 位置：`TREE` 里 `rescue` 之后、`buffs` 之前加 `Group("emergency_heal", Rule("casting", ..., HOLD), Rule("heal", lambda c: not gcd(c), r_heal), when=...)`。
- 条件：有人濒危（血 < 20%，或按掉血速度 3 秒后 < 20%；把 `healer.py` 的 `dangers()` 挪到 `shared.py` 共用），并且治疗顾不上（Owenheal 死了 / 不在附近 / 蓝 < 15%，或濒危的人离 Owenheal > 40 码），他在骑士 40 码内，骑士没在走。
- 动作：训练后 Flash of Light 优先（1.5 秒），Holy Light 最高级作后备；技能文件 `Holy Light` 已有 `cast_s` 2.5，可加 `heal` 表以后按 `healer.downrank()` 的办法降级。
- 配套：`decide/trees/__init__.py` 的 `CAST_TIME` 加 `"Owenlight"`；`learn()` 改调 `S.learn_common(c, last, cast_time)` 才会记 `busy_until`；`pairing.BAR_NAMES` 已含 Holy Light、Flash of Light。
- 效果：治疗被控、死掉或没蓝时还有人加血；Healing Light 3/3（+12% 治疗量）、Illumination、Spiritual Focus 5/5（读条被打不推后）开始有用；骑士蓝量充足。
- 风险：读条时不近战、不放 Judgement；目标跑出 40 码或骑士移动会断读条；治疗仇恨分给所有在战斗的怪，骑士可能被怪盯上（板甲，可接受）。

**L2 Redemption（训练 12 / 24 级后）：** 脱战规则，和牧师的 Resurrection 一样（H5）。两人同时能复活时要分工（一个"复活中"标记，`decide/marks.py` 新类型），避免两个人复活同一个。

**L3 Divine Protection（v2 的 C1；中低）：** 自己血 < 20%、有怪在打自己、没有 Forbearance → Divine Protection 2 级（5 分钟冷却）。会给自己挂 Forbearance，1 分钟内不能对自己用 Blessing of Protection。

**L4 Righteous Fury（v2 的 C4；待定）：** 坦克死了、骑士是主力时开。没有取消 buff 的工具，坦克复活后骑士会抢仇恨。

**L5 Blessing of Salvation（26 级训练后；用户决定）：** `BLESSING_FOR` 里 Owenfrost 从 Wisdom 改 Salvation（降 30% 仇恨），或 Owenblade 从 Might 改 Salvation。代价：法师回蓝少 / 盗贼攻强少。

**L6 Consecration（已学；低）：** 只在骑士是主力，或救治疗时 8 码内 ≥ 2 只怪在打 Owenheal、`aoe_clear` 通过、附近没有羊时放（135 蓝，8 秒冷却）。坦克平时怒气低，Consecration 的仇恨算骑士的，平时放会抢走坦克的怪。

**L7 祝福省蓝（v2 已写）：** 祝福占骑士 41% 的蓝。战斗中只补缺失的、只补主力 / Owenheal / 自己的光环，脱战补"剩 60 秒以内"的。

**L8 Hammer of Justice 眩晕时间（训练后）：** `Owenlight.json` 的 `duration_s` 是一个数 3，2 级起眩晕 4 秒（3 级 5、4 级 6）。改成 `{"1": 3, "2": 4, "3": 5, "4": 6}`，否则眩晕标记仍按 3 秒算（偏保守，不出错，只是少用 1 秒）。

其他新等级（Blessing of Might 3、Blessing of Wisdom 2、Seal of Righteousness 4、Devotion Aura 3 / 4）不用改代码。

### 3.4 healer.py（Owenheal）

**H1 Power Word: Fortitude（期望收益：高）**
- 位置：`B_out_of_combat` 里 `heal_below_70` 之后、`follow_main` 之前加 `Rule("fortitude", ..., S.no_cast_in_gcd(b_fortitude))`；`travel_group` 里 `instant_heal` 之后也加一条（它是瞬发）。
- `b_fortitude(c)`：按 Owentank、Owenheal、Owenlight、Owenfrost、Owenblade 的顺序，第一个活着、30 码内、身上没有 Power Word: Fortitude 或剩 < 60 秒、不在等生效核对的人 → 对他放（目标给他的 id；给自己也要给自己的 id：射程 > 0 的 buff 不带目标会"接受了但不生效"，2026-12-03 Blessing of Might 的教训）。条件：蓝 ≥ 60%、没在喝水、不在战斗。一轮一个人，其余作同一个施法的后备（照 `paladin.r_buffs()`）。
- 生效核对：照 `paladin.verify_buffs()`（下一次读到那个人的状态时判断，没上就等 10 秒、翻倍到 60 秒）。更好的做法是把骑士的 `buff_needs` / `verify_buffs` 提成 `shared.party_buff_group(...)`，骑士、牧师、法师共用（见 3.7 S1）。
- 效果：2 级 +8 耐力（每人约 +80 血），训练 3 级 +20 耐力（每人约 +200 血），持续 30 分钟。
- 风险：2 级每次 155 蓝，五个人 775 蓝（Owenheal 满蓝 1444），开打前蓝少了；补 buff 的几轮不跟随主力。测试：`test_healer.py` 里缺 buff → 对那个人放；有 buff 且剩 > 60 秒 → 不放；喝水 / 战斗中 → 不放；没生效 → 退避。

**H2 收紧 Shadow Word: Pain（期望收益：高；要你确认）**
- 数据：4.5 天治疗的施法蓝耗里 Renew 34%、Shadow Word: Pain 31%、Heal 24%；Heal、Lesser Heal、Shield、Renew 因"蓝不够"被拒约 300 次；包里没有法力药水。
- 改：`SWP_MANA` 50 → 70；`SWP_MOB_HP` 25 → 50（快死的怪 dot 跳不完）；`c5_swp()` 再加一个条件：`c4_order(c)` 为空（没人在 Renew 线下）。
- 效果：估计 Shadow Word: Pain 少一半，省下约 15% 的总蓝给治疗。
- 风险：杀怪稍慢；它发的 `dot` 标记让法师不羊这只怪，少放之后法师可能去羊原来有 dot 的怪（标记逻辑本身不用改）。

**H3 Heal 读条 3.0 → 2.5 秒（期望收益：中；改动最小）**
- 改：`decide/skills/Owenheal.json` 的 `"Heal"` `cast_s` 3.0 → 2.5；`healer.py` `CAST_TIME_S["Heal"]` 3.0 → 2.5（只在技能文件读不到时用）。Divine Fury 5/5 让 Heal 读条少 0.5 秒（也作用于 Smite、Holy Fire、Greater Heal；Lesser Heal 不受影响）。
- 证据：569 次 Heal 之后下一个动作最早 3.0 秒，139 次在 3.0 秒、163 次在 4.0 秒，即每次 Heal 守护都多等 ≥ 0.5 秒（`learn_common` 按 `cast_time` 写 `busy_until`，`C0_casting` 在这之前一直 HOLD）。
- 风险：若服务器不算这个天赋，2.5 秒后发出的施法会顶掉还在读的 Heal。改完看第一场战斗：Heal 被接受后 2.5–2.9 秒内的下一个施法有没有被拒、Heal 有没有落地。

**H4 Flash Heal（训练 20 / 26 级后；期望收益：高）**
- 技能文件加 `"Flash Heal": {"use": "heal", "target": "ally", "cast_s": 1.5, "heal": {"1": 215, "2": 286, "3": 360}}`（经典 1.12 平均值，要核对）。不加的话执行器不放它。
- `c2_danger()`：`bars` 改成 `[Flash Heal, Heal, Lesser Heal]`（都用 `top()` 或 `downrank()`）；`c4_heal()` 里掉血很快（`p["loss"]` 大）且蓝 ≥ 50% 时 Flash Heal 排在 Heal 前。`HEAL_AMOUNT` 加同样的表。
- 效果：急救读条 1.5 秒而不是 2.5 秒，目标在读条中死掉的情况少。
- 风险：每点蓝治疗量低于 Heal（只给急救和快速掉血用）。

**H5 Resurrection（期望收益：中）**
- 位置：`B_out_of_combat` 第一条（在 `casting` 之后）：有队友 `state == "dead"`（不是 `ghost`，ghost 已释放灵魂，尸体 id 不知道）、在 30 码内、附近没有在打队伍的怪、蓝 ≥ 20% → 对他的 id 放 Resurrection（读条 10 秒；1 级复活后血蓝很少，2 级更多）。读条中 `casting` HOLD。
- `CAST_TIME_S` 加 `"Resurrection": 10.0`，技能文件加 `cast_s` 10。
- 风险：10 秒读条可能被巡逻怪打断；要先验证这个服务器能不能用死人的 unit id 当目标。

**H6 Inner Fire（低）：** 脱战时身上没有就放（射程 0，不带目标），用 `shared.self_buff_cast / self_buff_check / self_buff_off` 判断生效。1 级很弱，训练 2 级后值得。

**H7 法力药水（不改代码）：** `c2_mana_potion()` 已经写好，但包里没有药水。买 Lesser Mana Potion（14 级）或 Mana Potion（22 级），规则就会生效。

**H8 驱散（低）：** Dispel Magic、Cure Disease 要知道哪些光环是魔法 / 疾病。快照里光环只有 `type: buff / debuff`，没有驱散类型，只能维护一份副本常见减益的名单，先不做。

**不建议：** Holy Nova（要站进怪堆，会打醒羊、拉到没开打的怪）、Smite、Mind Blast（治疗不打输出）、Psychic Scream（用户规则）。

### 3.5 mage.py（Owenfrost）

**M1 Arcane Intellect 和 Frost Armor（期望收益：中高）**
- 位置：`B_out_of_combat` 里 `follow_main` 之前加 `Rule("buffs", ...)`：先 Frost Armor（自己；射程 0 不带目标；`shared.self_buff_*` 判断生效），再 Arcane Intellect 给 Owenheal、Owenlight、Owenfrost（只给用蓝的人；给自己也要传自己的 id）。条件：蓝 ≥ 70%、没喝水、30 码内、身上没有或剩 < 60 秒。
- 效果：2 级 +7 智力（约 +105 蓝 + 少量法术暴击），训练 3 级后 +15 智力（约 +225 蓝），持续 30 分钟。Frost Armor 加护甲、减速打法师的近战怪，配合 `c2_survive()`。
- 风险：Arcane Intellect 2 级每次 185 蓝，三次 555 蓝，加 Frost Armor 110，法师满蓝 1476；脱战补，喝水时不补。

**M2 按蓝量选法术，Clearcasting 时放最贵的（期望收益：中）**
- 数据：技能文件伤害 / 技能书蓝耗：Fireball 4 级 111/95 = 1.17，Frostbolt 3 级 54/50 = 1.08，Fire Blast 2 级 64/75 = 0.85。现在 `nukes()` 只按每秒伤害排，Fire Blast 每 8 秒必放一次。
- 改：`nukes()`（或 `hit()` 排序前）在蓝 < 40% 时改按"每点蓝伤害"排；Fire Blast 只留给 `c4_flee()`、走路时的 `blast()` 和怪血 ≤ 15% 的补刀。身上有 Clearcasting 光环时（Arcane Concentration 5/5，下一个法术不耗蓝，快照里正挂着）优先放蓝耗最高的那个（Fireball，或满足条件时的 Flamestrike）。
- 效果：少 "not enough power"（537 次）；同样的蓝打出更多伤害。训练 Scorch 后它每点蓝伤害也高，会自然排前面。
- 风险：蓝多时不变；蓝少时爆发略低。测试：`test_mage.py` 蓝 30% → 先 Fireball；有 Clearcasting → 先最贵的。

**M3 Counterspell（训练 24 级后；期望收益：中）**
- 位置：`C2_survive` 之后加 `Rule("C3_counterspell", ..., casts(c3_counterspell))`：一只怪在读可打断的法术，目标是队员（Owenheal 优先），在 30 码内，剩余读条 > 0.5 秒，盗贼不在它 5 码内（或盗贼的 Kick 在冷却）→ Counterspell。
- 共用：把 `rogue.casters()` 挪到 `shared.py`；`decide/marks.py` 加"interrupt"标记，谁打断谁发标记，另一个看到就不重复打断。
- 风险：耗蓝、30 秒冷却；和盗贼同时打断浪费一个。

**M4 Evocation（训练 20 级后；中低）：** 战斗中蓝 < 15%、没有怪在打法师、不在 `C2_survive` 状态 → Evocation（引导 8 秒，挪一步就断，所以只在站定时）；也可以脱战蓝 < 30% 时代替喝水。

**不用改代码，训练就有：** Fireball 5 / 6 级、Fire Blast 3 / 4 级、Frostbolt 4 / 5 级、Scorch（技能文件已配，学会后按伤害排序进来）、Polymorph 2 级（30 秒，技能文件已有等级表）、Frost Nova 2 级、Flamestrike 2 级（技能文件伤害表只有 1 级，现在没有规则读它的伤害，不影响）。

**暂不建议：** Cone of Cold（要朝向）、Blizzard / Arcane Missiles（引导，挪一步就断）、Blink（方向不受控）。

### 3.6 rogue.py（Owenblade）

**B1 验证 Backstab，用锤就拿掉（期望收益：中）**
- 验证：和 T1 一样用只读快照：Backstab 被接受后能量应少 60。或者读一次装备（`equipment`）确认主手是锤。
- 用锤时：`BUILDERS = (SS,)`，或者在 `combo()` 里只在主手是匕首时把 Backstab 放进去（启动时读一次装备）。
- 效果：那些轮次变成真的 Sinister Strike；`learn()` 的连击点计数不再被不生效的 Backstab 多加，Eviscerate 在真正 4 点时才放。

**B2 Kidney Shot（训练 30 级后；中）：** `c2_interrupt()` 的后备：Kick 冷却时、连击点 ≥ 1、怪没被控 → Kidney Shot（眩晕会打断读条），排在 Gouge 前。连击点会清零。

**B3 能量价格（低）：** `affordable()` 用技能书原价，Sinister Strike 书上 45，Improved Sinister Strike 2/2 后实际 40，守护多等 5 点能量才放。可以对这个技能扣掉天赋的减免。

**B4 毒药（训练后；交给模型）：** 20 级职业任务后能学 Instant Poison，涂毒是物品操作、脱战一次，适合模型做，不适合守护脚本。

**不用改代码，训练就有：** Sinister Strike 4 / 5 级、Eviscerate 4 级、Kick 2 级、Feint 2 级。

**不建议：** Expose Armor（和 Sunder 冲突）、Stealth / Sap / Garrote / Ambush / Cheap Shot / Vanish（潜行会停掉战斗动作）、Sprint。

### 3.7 shared.py 和技能文件

- **S1 共用队伍 buff：** 把 `paladin.py` 的 `buff_needs()` / `r_buffs()` / `verify_buffs()` 提成 `shared.party_buff_group(spec)`（spec = 每个队员要什么 buff、刷新线、蓝量下限），骑士、牧师（H1）、法师（M1）共用；骑士的行为保持不变，用现有测试证明。这是重构，可以先在牧师、法师里各抄一份，以后再合并。
- **S2 共用 `dangers()`：** 从 `healer.py` 挪到 `shared.py`，骑士 L1 用。
- **S3 共用读条列表和打断标记：** `rogue.casters()` 挪到 `shared.py`，`decide/marks.py` 加"interrupt"标记（M3）。
- **技能文件：** `Owenheal.json` Heal `cast_s` 2.5（H3）；`Owenlight.json` Hammer of Justice `duration_s` 改等级表（L8）；新技能（Flash Heal、Flash of Light、Redemption、Shield Wall、Challenging Shout、Counterspell、Evocation 等）训练后由 `skills_sync --write` 加进来，再手工填 use / target / cast_s / heal 表。

---

## 4. 训练之后的步骤

1. 在训练师处先用 `train` 不带 `spells` 列一次，按第 2 节的 ★ 项排优先级学（钱不够时 `train` 按给的顺序学到钱用完）。
2. 跑 `python -m decide.skills_sync`（只报告），再 `python -m decide.skills_sync --write`：新技能以 `use: unconfigured, enabled: true` 加进技能文件，旧条目不动，原文件留 `.json.bak`。按第 3 节补 use、target、cast_s、heal / damage 表；不想让守护放的设 `enabled: false`。
3. 重启五个守护（技能文件只在启动时读）。同名技能的新等级不用重启，10 分钟内自动用上；全新的技能要重启后才会被执行器放行。
4. `decide/tests/spellbooks.py` 是 22 级的技能书快照，训练后换成新的，再跑 `decide/tests`。
5. 天赋：Owentank 和 Owenlight 到 29 级各多 1 点；洗点（`reset_talents`）要金币，要你决定方案。

---

## 附录 A：4.5 天的施法统计（2026-12-04 13:17 – 12-08 05:55 UTC）

"发出"包括一个施法动作里的后备技能；"拒绝"列前几种原因。"not ready" 多数是公共冷却。

| 角色 | 技能 | 发出 | 成功 | 主要拒绝 |
|---|---|---|---|---|
| Owentank | Revenge | 3656 | 3135 | 目标无效 226、not ready 221、视线 46、距离 28 |
| | Sunder Armor | 2463 | 2093 | 目标无效 251、视线 56、距离 34 |
| | Taunt | 2088 | 1736 | 距离 251、not ready 56、目标无效 39 |
| | Bloodrage | 1238 | 1214 | not ready 24 |
| | Shield Bash | 693 | 589 | 目标无效 63、not ready 24、视线 12 |
| | Demoralizing Shout | 422 | 414 | |
| | Mocking Blow | 201 | 184 | not ready 17 |
| | Thunder Clap | 190 | 187 | |
| | Battle Shout | 184 | 184 | （生效 182、没生效 2） |
| | Heroic Strike | 75 | 23 | 视线 38、目标无效 14 |
| Owenlight | Seal of Righteousness | 3920 | 3840 | not ready 49、蓝 31 |
| | Blessing of Might | 3587 | 3344 | not ready 169、视线 47、目标无效 26 |
| | Judgement | 2913 | 2601 | 目标无效 173、not ready 78、视线 47 |
| | Blessing of Wisdom | 2498 | 2206 | not ready 163、视线 79、目标无效 49 |
| | Hammer of Justice | 329 | 316 | |
| | Devotion Aura | 37 | 29 | |
| | Blessing of Protection / Lay on Hands | 4 / 2 | 3 / 1 | |
| Owenheal | Renew | 3404 | 2843 | 视线 317、not ready 189、蓝 53 |
| | Shadow Word: Pain | 2099 | 1765 | 视线 145、not ready 116、目标无效 72 |
| | Heal | 1180 | 845 | 视线 129、蓝 110、not ready 96 |
| | Lesser Heal | 719 | 458 | 视线 154、蓝 71、not ready 35 |
| | Power Word: Shield | 282 | 143 | 蓝 70、视线 45、not ready 24 |
| | Fade / Desperate Prayer | 78 / 41 | 74 / 30 | |
| | 法力药水（use_item） | 108 | 8 | 包里没有 100 |
| Owenfrost | Fireball | 6483 | 4539 | not ready 759、视线 474、目标无效 466、蓝 244 |
| | Fire Blast | 4397 | 3581 | not ready 288、视线 277、蓝 124、目标无效 123 |
| | Frostbolt | 1476 | 319 | 目标无效 466、视线 451、蓝 169 |
| | Polymorph | 808 | 566 | 目标无效 117、视线 57、not ready 44 |
| | Frost Nova | 194 | 179 | |
| | Flamestrike | 70 | 52 | 对地点没视线 14 |
| Owenblade | Sinister Strike | 6689 | 4889 | not ready 1105、目标无效 477、能量 88、距离 66 |
| | Slice and Dice | 1838 | 1129 | not ready 709（生效 257、没生效 14） |
| | Backstab | 1000 | 752 | 能量 78、目标无效 71、not ready 54 |
| | Eviscerate | 918 | 668 | not ready 240 |
| | Feint | 677 | 571 | not ready 64、距离 32 |
| | Kick | 392 | 339 | not ready 24、目标无效 14 |
| | Gouge | 149 | 122 | not ready 17 |
| | Evasion | 30 | 30 | |

## 附录 B：蓝耗分布（成功施法次数 × 今天技能书的蓝耗，没算天赋减免）

| 角色 | 分布 |
|---|---|
| Owenheal | Renew 34%、Shadow Word: Pain 31%、Heal 24%、Lesser Heal 6%、Power Word: Shield 3%、Fade 1% |
| Owenfrost | Fireball 56%、Fire Blast 35%、Polymorph 4%、Frostbolt 2%、Flamestrike 1%、Frost Nova 1% |
| Owenlight | Seal of Righteousness 57%、Blessing of Might 25%、Blessing of Wisdom 16%、Hammer of Justice 2% |
