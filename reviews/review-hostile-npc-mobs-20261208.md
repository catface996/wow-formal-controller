# 敌对 NPC 进守护的怪物列表（hostile-npc-mobs，2b0f45c）

审的是 `git diff da47a0d..HEAD`（一个提交 2b0f45c）。每轮 `look` 的 `kinds` 加上 `npc`，不多发调用；`collector/record.py` 的新函数 `is_mob` 只把活着的敌对 NPC 收成怪，字段和 creature 一样，另带 `kind: "npc"` 和 `roles`，creature 怪也带上 `kind: "creature"`。决策树和 module 2 没有一处读 `kind`，所以打队员或盯着队员的敌对 NPC 直接走普通怪的规则（坦克锁、骑士救治疗、盗贼保护），不打人的就是没开打的敌对怪；`longmove/live.py` 把 `kind`、`roles` 传进长途移动的视图。采集和守护两侧没发现问题：四个测试集 153 / 558 / 88 / 243 全过，我另做的 10 个变异全被杀死，和当前 `main`（276d950，已含 lm-npc-danger）合并没有冲突，合并后的树 153 / 564 / 96 / 266 全过。要改的地方在这次没碰的 longmove 走路检查里：它按名字去重，以前视图里从来没有 NPC，现在有了。

Watch for：
- `longmove/engine.py` 的 `_seen_now` 按名字去掉记忆里的 NPC 位置。视野里只要有一个敌对 NPC（比如一个 Tarren Mill Deathguard），同名其他 NPC 最近 30 秒的位置就全被去掉，走路时前方另一个同名守卫不再让移动停下（confirmed，临时测试在 HEAD 和合并 main 后的树上都复现了）。
- longmove 里还有 7 处写着"敌对 NPC 不进记录"。当初留着是为了不和并行分支冲突，现在 lm-npc-danger 已经进了 main，这个理由不在了（confirmed）。
- 新 `LOOK_ARGS` 下带 NPC 的真实回复还没人看过。如果 NPC 实体不带 `target`，被看见的敌对 NPC 反而会从攻击者清单里消失（缺口 confirmed，后果 possible）。

**Verdict**: NEEDS_CHANGES

## High-level view

采集这边改动很小：`runner.py` 的 `LOOK_ARGS` 多一个 `npc`，`record.py` 用一张 kind → reaction 表（`MOB_REACTIONS`）决定谁是怪，友好和中立的 NPC 只进视野缓存和名录。城里友好 NPC 和怪、队员分最近的 40 个名额，这个代价已经被接受；但现在没有任何日志能看出一次 look 被塞满，README 让"重启后比一下回复大小"也无从比起。

攻击者清单的规则没改，输入变了：有人看得见的敌对 NPC 现在是 `seen: true` 的攻击者，位置取 look 的，不再是 status 来的 `seen: false`。这是"按普通怪处理"的直接结果，不违反需求 4；连带的变化（`hidden`、赶路不还手、大撤退的 `coming`）都和 creature 一致，其中赶路不还手对敌对 NPC 从"马上放开"变成"继续不还手"，README 没写明。

守护侧不读 `kind`，`decide/tests/test_npc_mobs.py` 证明同一个实体当 NPC 和当 creature 时骑士、盗贼、坦克的决策一样。不打人的敌对 NPC 在副本和敌对阵营城镇里会长期限制站位、群攻和坦克选下一个锁，这是 Supervisor 定的行为。中立 NPC 打队员时仍然只出现在 status 里，和 10:51 的失败方式一样；按决定没做，可以交 Supervisor 再看。

longmove 拿到 `kind`、`roles` 以后，main 上的守卫规则（`danger.roles_guard`：敌对、只有 gossip 或没有服务角色）可以直接用记录里的 NPC 判断，两个改动配合得好。但 `_seen_now` 的名字去重是按"一个名字一只"设计的（Samantha Swifthoof）。守卫成群同名，视野里一只会盖掉其余几只的记忆位置，削弱的正是 10:15 之后加的走路检查。

合并：和 lm-npc-danger 原分支、和当前 main 都能干净合并，两边都改的 `longmove/live.py`、`longmove/tests/test_http.py` 改的是不同地方。作者留着 longmove 的旧说法是为了避开冲突，现在那批改动已经在 main 上，应该 rebase 到 main 后和上面的修复一起改掉。

<details>
<summary>Issues (7)</summary>

1. **同名 NPC 的记忆位置被吞掉**（`longmove/engine.py:461`，合并 main 后 `:469`；confirmed，likely）— 视野里一只敌对 NPC 让同名其他 NPC 30 秒内的记忆位置全部失效，走路时前方的同名守卫不再拦。改成按位置去重（只去掉视野里同名那只走得到的位置），加 Deathguard 场景的测试；rebase 到 main 后改。
2. **longmove 的旧说法**（合并后 `danger.py:17`、`:290`，`engine.py:98`、`:430`、`:451-452`，`live.py:353`，`README.md:81`；confirmed）— 还写着敌对 NPC 不进记录。lm-npc-danger 已在 main 上，rebase 后在同一次提交里改掉。
3. **NPC 实体字段没在真实回复里看过**（`collector/record.py:237`；缺口 confirmed，后果 possible）— 若 NPC 实体不带 `target`，被看见的敌对 NPC 会从攻击者清单里消失。上线前查一次活着的缓存 `/api/sightings?category=npc` 里正在打人的敌对 NPC 有没有 `state.target`，重启后再看第一场的记录。
4. **40 个名额塞满看不出来**（`collector/runner.py:531` 起，`collector/README.md:135`；confirmed）— 分钟汇总加"look 正好返回 `limit` 个实体"的次数和其中非怪 NPC 的最多个数，README 的"比一下回复大小"改成看这两项。
5. **"NPC 常常没有 rank"不准**（`collector/README.md:119`，`collector/tests/test_record.py:120`，`decide/tests/test_npc_mobs.py:27`；likely）— look 给 NPC 的 rank 和 creature 一样，空的来自名录。改说法。
6. **赶路不还手的变化没写**（`common/travel.py:182`；confirmed）— 打队伍的敌对 NPC 以前让不还手马上放开，现在按普通怪继续不还手。在 `collector/README.md` "下游怎么看它"里写一句。
7. **中立 NPC 打人仍然看不见**（`collector/record.py:35`；机制 confirmed，可能性低）— 按 Supervisor 的决定不改代码；问 Supervisor 要不要把 look `target` 是队员、又在这个队员 status 攻击者里的中立 NPC 也算怪。

</details>

<details><summary>Details</summary>

## longmove 走路检查：视野里一只同名 NPC，其余几只的记忆位置全被去掉

```python
# longmove/engine.py:448-463（HEAD）/ 450-471（合并 main 后）
def _seen_now(self, v, map_):
    seen = [...]                                    # 视图里的怪（现在包括记录里的敌对 NPC）
    named = {x.get("name") for x in seen if isinstance(x, dict)}
    return seen + [x for x in self.danger.recent(map_, self.deps.clock() - DANGER_RECENT_S)
                   if x["name"] not in named]       # 同名的记忆位置一律不要
```

`_seen_now` 把视野里的怪和记忆里最近 `DANGER_RECENT_S`（30 秒）见过的 NPC 位置合在一起交给 `live_hits`，名字在视野里出现过的记忆位置一律去掉。设计时的假设是一个名字只有一只 NPC：Samantha 在视野里时用她现在的位置，不再用她 20 秒前的位置。改动之前记录里没有 kind npc 的 NPC（`merge_mobs` 只收 `kind == "creature"`），这一行对它们不起作用；现在 `live.py:291` 把记录里的敌对 NPC 放进视图，这一行就按名字吞掉同名的其他 NPC。守卫正是成群同名的。

场景（Hillsbrad，10:15 那类）：长途移动沿路进 Tarren Mill。出发时记忆里没有 Deathguard（10:15 就是这样），出发检查和规划路线的检查都拦不住，只能靠走路时的 `_danger_ahead`（`engine.py:556-576`，合并 main 后 567-588），而它只看 `_seen_now`。守卫 A 站在路边、在视线内、离队员不到 100 码，进了记录和视图，但离前方路线远，本身不命中。守卫 B 在前方路上，NPC-only look 几秒前看到过、进了记忆，这时被房子挡住，不在任何人的每轮 look 里。改动前视图里没有 A，B 的记忆位置让移动停下；现在 A 的名字在 `named` 里，B 的位置被去掉，移动继续朝 B 走。`_danger_path` 还会用 `Memory.hits` 查全部记忆位置，但它只在规划路线时跑，走路途中才发现的守卫只能靠 `_danger_ahead`。

复现：临时测试（没有放进工作区）用 `longmove/tests/test_engine.py` 的 `started(LONG, 5)`：记忆里记一只 55 级 Deathguard 在前方 (x+60, 15)，视图里放另一只同名的在 (x−30, 90)（`kind: "npc"`，`roles: ["gossip"]`），跑两轮。视图里没有那只时 `phase == "stopped"`（"前方有高等级怪：Tarren Mill Deathguard（55 级 NPC，比主力 Owentank 高 27 级）……"）；有那只时 `phase == "moving"`，`why` 为空。HEAD 和 HEAD 合并 main 276d950 后的树结果一样。

可能性：likely，凡是有几只同名敌对 NPC 的地方都会碰到（敌对阵营城镇的守卫）；名字唯一的 NPC 不受影响。置信度：confirmed。

修法：只去掉"视野里那只同名的走得到"的记忆位置，不按整个名字去。`Memory.recent`（`danger.py:229`）给每个位置多带见到的时刻 `q[3]`，`_seen_now` 改成按位置判断：

```python
WALK_YD_S = 3.0    # 走动的 NPC 每秒最多走这么远（巡逻约 2.5 码/秒）

in_view = {}
for x in seen:
    if isinstance(x, dict) and isinstance(x.get("pos"), (list, tuple)):
        in_view.setdefault(x.get("name"), []).append(x["pos"])
now = self.deps.clock()

def same_one(r):   # 视野里同名的一只走得到这个位置：就是它，用它现在的位置
    reach = self.danger.merge_yd + WALK_YD_S * max(0.0, now - r["t"])
    return any(danger_mod.d2(p, r["pos"]) <= reach for p in in_view.get(r["name"], ()))

return seen + [r for r in self.danger.recent(map_, now - DANGER_RECENT_S) if not same_one(r)]
```

测试：上面的场景要停下；Samantha 在视野里、她 10 秒前的位置在她身后 30 码时不重复算（现有 Samantha 的测试照样通过）。这几行在 main 上刚被 lm-npc-danger 改过，应在 rebase 到 main 之后改。

## 有人看见的敌对 NPC 成了 seen: true 的攻击者

`attackers_of`（`record.py:226-245`）没改：有人看得见的怪只按它 look 的 `target` 算攻击者，同一个怪的 status 条目跳过（`record.py:237`）。10:51 的 Deathstalker Adamant 现在会以 look 位置、`seen: true` 出现一次（`test_record.HostileNpcs` 就测这个）。

下游的连带变化：`runner.py:442` 的 `hidden` 不再包含这个队员，但现在 `status_s` 和 `poll_s` 都是 1，status 本来每轮都读。赶路不还手（`common/travel.py:182`）以前把只在 status 里的 NPC 当成"没人看见、rank 未知"，马上放开；现在它有 look 的 rank，就按普通怪继续不还手，直到有人低于 50 %、怪到 3 只或者有精英。一只 55 级守卫追着时继续跑通常是对的，但这是行为变化，README 只写了"赶路不还手按它的 rank 判断精英"。大撤退（`common/retreat.py:149`）现在能把朝队伍走来的敌对 NPC 算成 `coming`：55 级 Deathguard 对 29 级的队伍权重约 1.2^26 ≈ 114，一只就过线，没仇恨的巡逻守卫走近也会触发，和 creature 一样。

缺口（需求 1 的字段）：作者 11:27 的测量在影牙城堡院子里，视野里没有 NPC；测试里的 NPC 实体是手写的，带 `target`、`hp`、`cast`、`facing`。`record.py:237` 让"有人看得见"压过 status。如果真实回复里 NPC 实体不带 `target`，一个正在打 Owenheal 的敌对 NPC 会进 `mobs`，`attacking` 为空，同时它的 status 条目被跳过，Owenheal 就不算被它打了。这比改动前更糟：改动前至少有 `seen: false` 的攻击者，治疗会去安全站位。look 多半对所有单位用同一套字段，所以后果是 possible，缺口本身是 confirmed。核对不用重启：活着的采集进程的视野缓存里已经有 NPC-only look 带回的 NPC，`sightings.state_of`（`sightings.py:155`）会留下 `target`、`hp_pct`、`casting`；在敌对 NPC 打人时查一次 `/api/sightings?category=npc`，看 `state.target` 在不在。重启后第一次和敌对 NPC 打，再看记录里 `kind: "npc"` 的怪有没有 `attacking`。

## 守护把敌对 NPC 当普通怪

`decide/` 和 `common/` 里没有一处读怪的 `kind`（grep `get("kind")` 只命中 route、scripts 里别的东西）。NPC 怪的字典除 `kind`、`roles` 外和同一实体当 creature 时完全相同（`test_npc_mobs.TheRecord`），所以法师和治疗不需要单独的树测试。rank 为空时到处按普通怪算：坦克 `kill_cost`（`tank.py:274`）、盗贼 `LONG_FIGHT_RANKS`、大撤退 `RANK_WEIGHT`、赶路的精英判断、longmove 的 `BIG_RANKS`。变羊（`mage.py:667`）的免疫和"这个名字不再变羊"的学习对 NPC 照样起作用。

不打人的敌对 NPC 在 `mob_spots`（`shared.py:118`）、`idle_near`（`shared.py:151`）、坦克 `stirs` / `idle_hostiles`（`tank.py:281`、`289`）、法师群攻检查（`mage.py:310`、`716`）里都是没开打的敌对怪。队伍现在所在的影牙城堡就有一个候选：名录里 Deathstalker Vincent（敌对，21 级，questgiver）在 (-218.0, 2150.8, 81.1)，离 10:51 那场仗的位置（`common.jsonl` 10:51:17 的 retreat skip：Bleak Worg、Rethilgore、Shadowfang Whitescalp 在 (-254, 2132) 到 (-228, 2146)）10–35 码。他在 look 里是不是活着（可能躺着装死）现在不知道（possible）；如果是，只要队伍在那个院子里打，治疗和法师的站位要离他 15 码，他旁边不放冰霜新星和烈焰风暴，坦克选下一个锁时不选他旁边的怪。这符合定下的行为，重启后看一眼影牙城堡里 spotlog 的 `none` 和法师的 `sheep_or_idle_near` 次数。

中立 NPC：`NPC_REACTIONS`（`record.py:35`）只有 hostile。中立 NPC 打队员时（比如群攻扫到旁边的中立 NPC：`idle_near` 只躲敌对的），它只在那个队员的 status 里，`seen: false`，没有 look 位置，坦克锁、骑士救治疗、盗贼保护都看不到它，就是 10:51 的失败方式。中立 creature 一直是怪，所以这只对中立 NPC 成立。Supervisor 明确定了"只收 reaction=hostile 的"，所以不算缺陷，频率也低（中立 NPC 只有被打才还手）。可以问 Supervisor：look 的 `target` 是队员、又在这个队员 status 攻击者里的中立 NPC，要不要也算怪。

## 每轮 look 多了 NPC：40 个名额和观测

`LOOK_ARGS`（`runner.py:70-75`）的 40 个名额现在 creature、player、npc 共用。一个队员只有在比他更近的单位满 40 个时才会掉出别人的 look；掉出去以后，治疗把 `seen_by` 当视线用，`main_seen` 为 False 时把刚到的安全站位作废、换下一个（`healer.py:154`、`516`），法师的 `heal_anchor` 也读它（`mage.py:267`）。队员平时站得很近，塞满本身少见（possible）。问题是没法验证（confirmed）：分钟汇总（`runner.py:531` 起）只有调用数、`round_ms`、超时，没有每次 look 的实体数，也没有回复大小，`collector/README.md:135` 说的"重启后在城里比一下 round_ms 和回复大小"做不到。修法：分钟汇总里加两项，每轮 look 正好返回 `limit` 个实体的次数（按成员），以及其中不是怪的 NPC 最多有几个。

视野缓存和名录：每轮 look 带回的 NPC 是同一个成员 NPC-only look（最近 40 个 NPC）的子集，缓存不会多出条目，只是更新得更勤。用真实名录（640 条）和名录里最密的一处（Refuge Pointe，40 码内 16 个固定 NPC）量 `add_round`：5 个每轮 look 加一个宽视野、两个 NPC-only look，一轮 1.56 ms，改动前 0.64 ms。

rank 的说法不准（likely）：`collector/README.md:119` 说"NPC 常常没有 rank（null）"，`collector/tests/test_record.py:120` 和 `decide/tests/test_npc_mobs.py:27` 的注释也这么写。线上 `data/longmove/danger.json` 里从视野缓存（也就是 look）学到的 NPC 都有 rank：Tarren Mill Deathguard `normal`、Brumn Winterhoof `normal`、Highlord Mastrogonde `rare_elite`；`longmove.jsonl` 07:40:29 的 Brumn 命中也带 `normal`。rank 为空的几个（Samantha Swifthoof、Braug Dimspirit、Deathstalker Zraedus、Apothecary Faustin）来自名录，而名录不存 rank（`sightings.py:313` 的 `_atlas_item`）。代码不受影响，但这句话会让人以为 NPC 的精英判断不起作用。改成"look 给 NPC 的 rank 和 creature 一样；只有名录来的没有 rank"。

## 和 main（lm-npc-danger）的合并、longmove 的旧说法

审查期间 lm-npc-danger 分支和它的工作区 `wow-lm-npc` 已经删掉，它的提交以 591db57、640ada8 进了 main，后面还有跟进 276d950。`git merge-tree --write-tree HEAD lm-npc-danger`（分支还在时）和 `HEAD main` 都没有冲突。`longmove/live.py` 一边改 `compose`、一边改 `danger_sightings`，`test_http.py` 各加各的测试。合并后的树（导出到临时目录）测试 153 / 564 / 96 / 266 全过，`decide/README.md` 仍然全是 CRLF（453 / 453 行）。

合并后仍写着"敌对 NPC 不进记录"的地方：`longmove/danger.py:17`、`:290`（`recent` 的说明），`longmove/engine.py:98`（`DANGER_RECENT_S` 的注释"NPCs come only that way"）、`:430`、`:451-452`，`longmove/live.py:353`，`longmove/README.md:81`（"敌对 NPC 不在记录的 mobs 里"，说的正是第一节那处去重所在的功能）。HEAD 上对应 `danger.py:10`、`:230`，`engine.py:98`、`:429`、`:449-450`，`live.py:353`，`README.md:79`。分支并行时留着是对的，因为那几行两边都改；现在应该 rebase 到 main，和 `_seen_now` 的修复一起改。`live.py:276-278` 新加的注释已经写了"hostile NPCs are mobs now"，同一个文件 353 行还写着相反的话。

## 测试

QuestLook 里原来断言"记录和 `LOOK_ARGS` 不变"的测试改了名，钉住新的 `LOOK_ARGS`，原来查的东西都还在（NPC-only look 开和关时五轮记录相同、Deathguard 在缓存里的字段、longmove 的查询读得到、记录的 `mobs` 为空）。新测试覆盖了需求 1–3 的每一条。

我在临时副本里做了 10 个变异（每次清 `__pycache__`，`python -B`）：`LOOK_ARGS` 去掉 npc、收中立 NPC、未知 kind 当 creature、收尸体、不给 `roles`、只有 NPC 带 `kind`、不收 NPC、视图不带 `kind`/`roles`、视图只带 `kind`、`roles` 不转文字。全部被杀死，还原后测试通过。

没测到的：longmove 视野里有同名 NPC 时记忆位置怎么算（第一节）；真实 look 回复里 NPC 实体的字段；40 个名额被塞满的情况。

## 需求逐条核对

1. 字段：满足（NPC 怪有 creature 的全部字段加 `kind`、`roles`；creature 怪的 `kind` 没有 reader 读，无害）。字段来自真实回复这一点未验证（Issue 3）。
2. 友好、中立 NPC 和尸体不进：满足（`is_mob`，`LOOK_ARGS` 的 `alive: true`）。
3. 守护：满足，`decide/tests/test_npc_mobs.py` 覆盖骑士救治疗、盗贼保护治疗、坦克锁（大陆和副本）、不打人的 NPC。
4. `party_sightings`、`hostile_aoe` 不变（40 个名额塞满时除外，已接受）；攻击者清单的变化是预期结果。
5. decide、common、控制台的含义不变；longmove 的走路检查变了（Issue 1）。
6. 测试：满足。
7. 文档：collector 和 decide 的 README 写清了什么是怪，行尾不变，还修了 `collector/README.md` 里旧的 `\f`、`\t`、`\n` 控制字符；rank 那句不准（Issue 5）。
8. 合并：干净；旧说法现在该改了（Issue 2）。

</details>

<details><summary>文件</summary>

- `collector/runner.py`：`LOOK_ARGS` 加 `npc`，模块说明。
- `collector/record.py`：`NPC_REACTIONS`、`MOB_REACTIONS`、`is_mob`、`roles_of`，`merge_mobs` 给怪加 `kind`，NPC 加 `roles`。
- `collector/sightings.py`：来源说明。
- `collector/README.md`：新节"敌对 NPC 也是怪"，每轮读什么、记录示例、`mobs` 说明、视野缓存来源、任务 NPC 两处备注，修了旧的控制字符。
- `collector/tests/test_record.py`：`HostileNpcs`，旧的"NPC 不收"用例改成对象。
- `collector/tests/test_runner.py`：`EveryRoundNpcs`，QuestLook 一个测试改名并钉住新 `LOOK_ARGS`。
- `decide/README.md`：`ctx.mobs` 说明（CRLF）。
- `decide/tests/test_npc_mobs.py`：新，骑士、盗贼、坦克的树测试。
- `longmove/live.py`：`MOB_KIND_KEYS`，`compose` 传 `kind`、`roles`。
- `longmove/tests/test_http.py`：视图带 `kind`、`roles`。

完整 diff：`git diff da47a0d..HEAD`。

</details>

结论：NEEDS_CHANGES
